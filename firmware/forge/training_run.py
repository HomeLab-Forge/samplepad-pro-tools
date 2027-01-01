"""Training: what a run does as time passes: the clock, scoring, graduation, the demo, the guide lights."""
from .asm import mov32, udiv
from .stock import IRQOFF, IRQON, LDBUSY, LDSTATE, LEDMAP, LEDSET, MIDIFN, NIN, TEMPO, TIMER1, VOICETAB
from .state import (
    H_CLICK, MAXR, MAXS, MBEAT, S_CUR, S_NOTES, S_WIN, TR, TRMAGIC, T_BEA, T_BEAT, T_BEATS, T_BLA, T_BM, T_BPMHI,
    T_BWR, T_CELLS, T_CLK, T_CUR, T_DBLF, T_DOFF, T_DR, T_DSIG, T_ERR, T_FM, T_FT, T_FV, T_FVN, T_FVT, T_GRID,
    T_GUIDE, T_HITS, T_HQ, T_HR, T_HW, T_LASTP, T_LES, T_MCUR, T_MODE, T_N, T_NBARS, T_NHIT, T_NSTEPS, T_PASS, T_RE,
    T_RM, T_RT, T_SPB, T_STRK, T_TAKEN, T_TOT, T_WAIT, T_WMASK, T_WPOS, VS2, V_REDRAW)
from .tuning import (
    DBL_MS, DEMO_BARS, GRAD_PASS, GRAD_PASS_G, GRAD_STEP, GRAD_UP, GRAD_UP_G, GRAD_WRONG_G, GUIDE, TRFLT, TRRES, TRVERD,
    W_GENTLE)
from .lessondata import K_FREE, K_GRAD, K_WAIT
from .protocol import TAG_TRAIN

RUN = f"""
trhit:
    @ from velhook in the timer 1 interrupt (input, velocity): while a lesson runs, the hit and its time go into
    @ the ring trtick reads (8 entries; a full ring drops it)
    push {{r4, r5, lr}}
    mov r5, r0
    {mov32('r4', TR)}
    ldr r0, [r4]
    {mov32('r1', TRMAGIC)}
    cmp r0, r1
    bne t9h_out
    ldrb r0, [r4, #{T_MODE}]
    cmp r0, #4
    bne t9h_out
    bl now
    ldrb r2, [r4, #{T_HW}]
    add.w r3, r4, #{T_HITS}
    add.w r3, r3, r2, lsl #3
    str r0, [r3]
    strb r5, [r3, #4]
    adds r2, #1
    and r2, r2, #7
    ldrb r1, [r4, #{T_HR}]
    cmp r2, r1
    beq t9h_out
    strb r2, [r4, #{T_HW}]
t9h_out:
    pop {{r4, r5, pc}}

tridx:
    @ (step, 0 or more) -> r0 the step in the lesson (mod its steps). r1, r2 change
    {mov32('r1', TR)}
    ldrb.w r1, [r1, #{T_NSTEPS}]
    {udiv('r2', 'r0', 'r1')}
    mls r0, r2, r1, r0
    bx lr

trmsk:
    @ (step in the lesson) -> r0 the roles with a note there (bit = role), r1 the HH cell. r2, r3 kept
    push {{r2, r3, r4, lr}}
    {mov32('r4', TR + T_CELLS)}
    add r4, r0
    movs r0, #0
    movs r3, #0
t9mk_l:
    ldrb r1, [r4]
    cbz r1, t9mk_n
    movs r1, #1
    lsls r1, r3
    orrs r0, r1
t9mk_n:
    adds r4, #{MAXS}
    adds r3, #1
    cmp r3, #{MAXR}
    blo t9mk_l
    sub.w r4, r4, #{(MAXR - 7) * MAXS}
    ldrb r1, [r4]
    pop {{r2, r3, r4, pc}}

trfmap:
    @ (roles) -> r0 the strips they flash: bit 0 Ext1 (E1A, E1B), bit 1 Ext2, bit 2 Kick (KP). r1 changes
    lsrs r0, r0, #8
    orr r1, r0, r0, lsr #1
    and r1, r1, #1
    ubfx r0, r0, #1, #3
    and r0, r0, #6
    orrs r0, r1
    bx lr

trguide:
    @ (roles, HH cell) the guide level for the pads among the roles, 0 for the others; the hi-hat state the tile
    @ shows (T_HQ = pedal state + 1) for a cell marked so; open and half-open pulse pad 8's guide
    push {{r4, r5, r6, lr}}
    mov r5, r0
    mov r6, r1
    bl trget
    mov r4, r0
    movs r3, #0
t9gd_l:
    lsr.w r0, r5, r3
    ands r0, r0, #1
    it ne
    movne r0, #{GUIDE}
    adds r1, r4, r3
    strb.w r0, [r1, #{T_GUIDE}]
    adds r3, #1
    cmp r3, #8
    blo t9gd_l
    movs r0, #0
    tst r5, #0x80
    beq t9gd_hq
    tst r6, #16
    beq t9gd_hq
    ubfx r0, r6, #2, #2
    cmp r0, #3
    beq t9gd_hq
    push {{r0}}
    bl now
    tst r0, #0x200
    pop {{r0}}
    beq t9gd_hq
    movs r1, #0
    strb.w r1, [r4, #{T_GUIDE + 7}]
t9gd_hq:
    strb r0, [r4, #{T_HQ}]
    pop {{r4, r5, r6, pc}}

trsnd:
    @ (status, input, velocity) to the input's voice (0x34663) through the stock MIDI-in note callback
    @ (*MIDIFN, 0x1AF2C: into the sound engine's queue), as 0x1C5E4 sends a note in; timer 1 held off around it
    push {{r4, r5, r6, lr}}
    mov r4, r0
    mov r5, r1
    mov r6, r2
    movs r0, #{TIMER1}
    bl #{IRQOFF:#x}
    {mov32('r1', VOICETAB)}
    ldrb r1, [r1, r5]
    mov r0, r4
    mov r2, r6
    {mov32('r3', MIDIFN)}
    ldr r3, [r3]
    blx r3
    movs r0, #{TIMER1}
    bl #{IRQON:#x}
    pop {{r4, r5, r6, pc}}

troff:
    @ a note off for each input the demo played since the last call (T_DOFF)
    push {{r4, r5, lr}}
    bl trget
    ldr.w r5, [r0, #{T_DOFF}]
    movs r1, #0
    str.w r1, [r0, #{T_DOFF}]
    movs r4, #0
t9o_l:
    lsr.w r0, r5, r4
    tst r0, #1
    beq t9o_n
    movs r0, #0x80
    mov r1, r4
    movs r2, #64
    bl trsnd
t9o_n:
    adds r4, #1
    cmp r4, #{NIN}
    blo t9o_l
    pop {{r4, r5, pc}}

trnote:
    @ (input, velocity) plays it as a MIDI note in does (0x1C5E4): note on
    @ to the input's voice (trsnd), and the pad lit as 0x1C5E4 lights it (the hi-hat lights pad 8); the input
    @ noted for its note off (troff). Nothing while anything loads
    push {{r4, r5, lr}}
    mov r4, r0
    mov r5, r1
    {mov32('r0', LDSTATE)}
    ldrb r0, [r0]
    cbnz r0, t9n_out
    bl kloading
    cbnz r0, t9n_out
    {mov32('r0', LDBUSY)}
    ldrb r0, [r0]
    cbnz r0, t9n_out
    bl trget
    ldr.w r1, [r0, #{T_DOFF}]
    movs r2, #1
    lsls r2, r4
    orrs r1, r2
    str.w r1, [r0, #{T_DOFF}]
    movs r0, #0x90
    mov r1, r4
    mov r2, r5
    bl trsnd
    mov r0, r4
    cmp r0, #8
    blo t9n_led
    subs r0, #12
    cmp r0, #3
    bhs t9n_out
    movs r0, #7
t9n_led:
    {mov32('r1', LEDMAP)}
    ldrb r0, [r1, r0]
    movs r1, #8
    movs r2, #1
    bl #{LEDSET:#x}
t9n_out:
    pop {{r4, r5, pc}}

trplay:
    @ (step in the lesson) the demo plays every note of it: the role's input (HH: 12 + its pedal state), the
    @ velocity of its dynamic, the last step's notes off first
    push {{r4, r5, r6, lr}}
    {mov32('r4', TR + T_CELLS)}
    add r4, r0
    bl troff
    movs r5, #0
t9pl_l:
    ldrb r6, [r4]
    cbz r6, t9pl_n
    mov r0, r5
    cmp r5, #7
    bne t9pl_v
    ubfx r0, r6, #2, #2
    adds r0, #11
t9pl_v:
    and r1, r6, #3
    adr r2, t9vel
    ldrb r1, [r2, r1]
    bl trnote
t9pl_n:
    adds r4, #{MAXS}
    adds r5, #1
    cmp r5, #{MAXR}
    blo t9pl_l
    pop {{r4, r5, r6, pc}}

trbar:
    @ (the bar just ended, 0-based) its result into T_RM / T_RE for the kit cell (on time, capped at the notes
    @ expected), the totals, t(5, matched | expected << 8); the bar counters start again, and no step is taken
    @ (T_TAKEN). Not in wait for me.
    @ graduation's tempo steps (trgrad)
    push {{r4, r5, r6, lr}}
    mov r5, r0
    bl trget
    mov r4, r0
    ldrb r0, [r4, #{T_WAIT}]
    cmp r0, #{K_WAIT}
    beq t9b_clr
    mov r0, r5
    bl trexp
    mov r1, r0
    ldrb r0, [r4, #{T_BM}]
    cmp r0, r1
    it hi
    movhi r0, r1
    strb r0, [r4, #{T_RM}]
    strb r1, [r4, #{T_RE}]
    add.w r6, r4, #{T_TOT}
    ldrh r2, [r6]
    adds r2, #1
    strh r2, [r6]
    ldrh r2, [r6, #2]
    add r2, r0
    strh r2, [r6, #2]
    ldrh r2, [r6, #10]
    add r2, r1
    strh r2, [r6, #10]
    movs r3, #0
t9b_t:
    adds r2, r4, r3
    ldrb.w r2, [r2, #{T_BEA}]
    add.w ip, r6, r3, lsl #1
    ldrh.w r5, [ip, #4]
    add r5, r2
    strh.w r5, [ip, #4]
    adds r3, #1
    cmp r3, #3
    blo t9b_t
    orr r5, r0, r1, lsl #8
    bl now
    str r0, [r4, #{T_RT}]
    mov r2, r5
    movs r1, #5
    movs r0, #{TAG_TRAIN}
    bl log
    @ the bar's drift for the kit cell
    add.w r0, r4, #{T_DR}
    bl drclose
    bl trgrad
t9b_clr:
    movs r0, #0
    str r0, [r4, #{T_BM}]
    str.w r0, [r4, #{T_TAKEN}]
    str.w r0, [r4, #{T_TAKEN + 4}]
    str.w r0, [r4, #{T_TAKEN + 8}]
    pop {{r4, r5, r6, pc}}

trgrad:
    @ graduation (kind 2), at a bar's end (its result in T_RM / T_RE, its wrong hits in T_BWR): the bar passes
    @ with at least GRAD_PASS % of its notes on time and wrong hits at most GRAD_WRONG % of them (GENTLE
    @ GRAD_PASS_G %, GRAD_WRONG_G %). GRAD_UP passing bars in a row (GENTLE GRAD_UP_G): the tempo GRAD_STEP up, to
    @ the goal; there, the lesson passed (T_PASS, t(7, lesson)). A tempo step logs t(8, tempo). A bar that fails
    @ only starts the count again: the tempo never goes down, T_LOW stays 0
    push {{r4, r5, r6, lr}}
    bl trget
    mov r4, r0
    ldrb r0, [r4, #{T_WAIT}]
    cmp r0, #{K_GRAD}
    bne t9r_out
    ldrb r5, [r4, #{T_RE}]
    ldrb r6, [r4, #{T_RM}]
    movs r0, #10
    muls r6, r6, r0
    ldrb r1, [r4, #{T_BWR}]
    ldrb.w r2, [r4, #{S_WIN}]
    movs r3, #{GRAD_PASS // 10}
    cmp r2, #{W_GENTLE}
    itt eq
    moveq r0, #{100 // GRAD_WRONG_G}
    moveq r3, #{GRAD_PASS_G // 10}
    muls r1, r1, r0
    cmp r1, r5
    bhi t9r_fail
    muls r3, r5, r3
    cmp r6, r3
    blo t9r_fail
    ldrb.w r0, [r4, #{T_STRK}]
    adds r0, #1
    strb.w r0, [r4, #{T_STRK}]
    cmp r2, #{W_GENTLE}
    ite eq
    moveq r1, #{GRAD_UP_G}
    movne r1, #{GRAD_UP}
    cmp r0, r1
    blo t9r_out
    movs r0, #0
    strb.w r0, [r4, #{T_STRK}]
    {mov32('r0', TEMPO)}
    ldrh r0, [r0]
    ldrh.w r1, [r4, #{T_BPMHI}]
    cmp r0, r1
    blo t9r_up
    @ passed (1) with the window NORMAL or TIGHT, t(7, lesson); the goal reached in EASY (2), t(9, lesson).
    @ GENTLE as EASY
    ldrb.w r0, [r4, #{T_PASS}]
    cmp r0, #1
    beq t9r_out
    ldrb.w r1, [r4, #{S_WIN}]
    subs r1, #1
    movs r2, #1
    cmp r1, #2
    it hs
    movhs r2, #2
    cmp r0, r2
    beq t9r_out
    strb.w r2, [r4, #{T_PASS}]
    lsls r1, r2, #1
    adds r1, #5
    ldrb r2, [r4, #{T_CUR}]
    adds r2, #1
    b t9r_log
t9r_up:
    adds r0, #{GRAD_STEP}
    cmp r0, r1
    it hi
    movhi r0, r1
t9r_set:
    mov r5, r0
    bl settempo
    mov r2, r5
    movs r1, #8
t9r_log:
    movs r0, #{TAG_TRAIN}
    bl log
    b t9r_out
t9r_fail:
    movs r0, #0
    strb.w r0, [r4, #{T_STRK}]
t9r_out:
    pop {{r4, r5, r6, pc}}

trtick:
    @ once a vloop pass while training. The demo and the guided run follow the metronome's beat clicks (H_CLICK):
    @ the first click sets the beat from the metronome's (MBEAT) so the lesson's bar starts on its bar, a
    @ count-in first; each click is the next beat, looping the lesson. The step is the beat x steps per beat plus the
    @ part of a beat since the click. A new step: the demo plays it; the guided run flashes the Kick / Ext tiles of
    @ its notes. Hits from the ring are matched to the nearest step; the guide shows the next step with notes, up to a
    @ beat ahead (wait for me: the step waiting for its hits). Then the redraw signature
    push {{r4, r5, r6, r7, r8, r9, r10, r11, lr}}
    bl trget
    mov r4, r0
    ldrb r5, [r4, #{T_MODE}]
    cmp r5, #0
    beq t9t_out
    cmp r5, #2
    beq t9t_go
    cmp r5, #4
    bne t9t_disp
t9t_go:
    ldrb r0, [r4, #{T_LES}]
    cmp r0, #0xFF
    beq t9t_disp
    ldrsh.w r6, [r4, #{T_BEAT}]
    ldrb.w r8, [r4, #{T_BEATS}]
    ldrb.w r9, [r4, #{T_SPB}]
    cmp r5, #2
    bne t9t_clk
    @ the demo keeps its own clock at the lesson's goal tempo (the metronome is off): the step is the time since
    @ it began x steps per beat / the beat's ticks; at least DEMO_BARS bars and twice through the lesson, then its
    @ notes off and the mode screen stays (3)
    ldrh.w r0, [r4, #{T_BPMHI}]
    {mov32('r1', 120000)}
    {udiv('r11', 'r1', 'r0')}
    bl now
    ldr r1, [r4, #{T_CLK}]
    subs r0, r0, r1
    mul r0, r0, r9
    {udiv('r10', 'r0', 'r11')}
    ldrb.w r0, [r4, #{T_NSTEPS}]
    lsls r0, r0, #1
    ldrb.w r1, [r4, #{T_GRID}]
    movs r2, #{DEMO_BARS}
    muls r1, r2, r1
    cmp r0, r1
    it lo
    movlo r0, r1
    cmp r10, r0
    blo t9t_dgo
    bl troff
    movs r0, #3
    strb r0, [r4, #{T_MODE}]
    b t9t_disp
t9t_dgo:
    movs r6, #0
    b t9t_hits
t9t_clk:
    {mov32('r0', VS2 + H_CLICK)}
    ldr r0, [r0]
    ldr r1, [r4, #{T_CLK}]
    cmp r0, r1
    beq t9t_nc
    str r0, [r4, #{T_CLK}]
    add.w r0, r6, #0x8000
    cbnz r0, t9t_inc
    @ the first click: the metronome's beat in its bar (its beats when it accents and is 1..9, else 4), the beat
    @ that many before the lesson's first (a count-in to the metronome's next bar); off the bar's first beat, a
    @ whole bar more, so the count-in has a full bar. In the metronome's beats, not the lesson's: with another time
    @ signature the lesson must still start on the metronome's 1
    bl nbeats
    {mov32('r2', MBEAT)}
    ldrb r2, [r2]
    {udiv('r1', 'r2', 'r0')}
    mls r2, r1, r0, r2
    subs r6, r2, r0
    cbz r2, t9t_setb
    subs r6, r6, r0
    b t9t_setb
t9t_inc:
    adds r0, r6, #1
    ldrb.w r1, [r4, #{T_NBARS}]
    mul r1, r1, r8
    cmp r0, r1
    it ge
    movge r0, #0
    mov r1, r6
    mov r6, r0
    cmp r1, #0
    blt t9t_setb
    {udiv('r1', 'r0', 'r8')}
    mls r1, r1, r8, r0
    cbnz r1, t9t_setb
    ldrsh.w r0, [r4, #{T_BEAT}]
    {udiv('r0', 'r0', 'r8')}
    bl trbar
t9t_setb:
    strh r6, [r4, #{T_BEAT}]
t9t_nc:
    @ beat ticks, 120000 / tempo; the step: beat x steps per beat + the steps since the click (at most the beat's last)
    {mov32('r0', TEMPO)}
    ldrh r0, [r0]
    {mov32('r1', 120000)}
    {udiv('r11', 'r1', 'r0')}
    add.w r0, r6, #0x8000
    cbz r0, t9t_hits
    bl now
    ldr r1, [r4, #{T_CLK}]
    subs r0, r0, r1
    mul r0, r0, r9
    {udiv('r0', 'r0', 'r11')}
    cmp r0, r9
    it hs
    subhs r0, r9, #1
    mla r10, r6, r9, r0
t9t_hits:
    @ the hits: a role (HH for the hi-hat locations 12..14, pedal and splash none)
    ldrb r0, [r4, #{T_HR}]
    ldrb r1, [r4, #{T_HW}]
    cmp r0, r1
    beq t9t_step
    add.w r2, r4, #{T_HITS}
    add.w r2, r2, r0, lsl #3
    adds r0, #1
    and r0, r0, #7
    strb r0, [r4, #{T_HR}]
    cmp r5, #4
    bne t9t_hits
    @ hits the scorer took (train state)
    ldrh.w r1, [r4, #{T_NHIT}]
    adds r1, #1
    strh.w r1, [r4, #{T_NHIT}]
    ldr r7, [r2]
    ldrb r0, [r2, #4]
    cmp r0, #12
    blo t9t_role
    cmp r0, #15
    bhs t9t_hits
    movs r0, #7
t9t_role:
    mov r8, r0
    @ a double hit (trdbl) is taken, not scored: no wrong, no extra note, no verdict, no drift
    mov r0, r2
    mov r1, r11
    mov r2, r9
    bl trdbl
    cmp r0, #0
    bne t9t_hits
    ldrb r1, [r4, #{T_WAIT}]
    cmp r1, #{K_WAIT}
    beq t9t_hwait
    add.w r1, r6, #0x8000
    cmp r1, #0
    beq t9t_hits
    @ x = (hit - click) x spb + 2 spb x bt; the nearest step n = (2x + bt) / 2bt - 2 spb; its offset x - (n + 2 spb) bt
    ldr r1, [r4, #{T_CLK}]
    subs r7, r7, r1
    mul r7, r7, r9
    lsls r0, r9, #1
    mla r7, r0, r11, r7
    cmp r7, #0
    blt t9t_hits
    lsls r1, r7, #1
    add r1, r11
    lsl.w r2, r11, #1
    {udiv('r1', 'r1', 'r2')}
    mls r7, r1, r11, r7
    subs r1, r1, r0
    @ a hit nearest the next bar's first step, before that bar's first click (early, by up to half a step),
    @ waits in the ring for the click, so it counts in its own bar, not capped in the bar before (else a bar whose
    @ first notes are played early loses them, and graduation never steps). Not past 2 beats after the last click (the
    @ metronome stopped)
    cmp r1, r9
    blt t9t_nd
    cmp r6, #0
    blt t9t_nd
    push {{r1}}
    adds r0, r6, #1
    ldrb.w r1, [r4, #{T_BEATS}]
    {udiv('r2', 'r0', 'r1')}
    mls r0, r2, r1, r0
    cbnz r0, t9t_ndp
    bl now
    ldr r1, [r4, #{T_CLK}]
    subs r0, r0, r1
    cmp.w r0, r11, lsl #1
    bhs t9t_ndp
    pop {{r1}}
    ldrb r0, [r4, #{T_HR}]
    subs r0, #1
    and r0, r0, #7
    strb r0, [r4, #{T_HR}]
    ldrh.w r0, [r4, #{T_NHIT}]
    subs r0, #1
    strh.w r0, [r4, #{T_NHIT}]
    b t9t_step
t9t_ndp:
    pop {{r1}}
t9t_nd:
    mla r0, r6, r9, r1
    cmp r0, #0
    blt t9t_hits
    orr r3, r0, #0x80
    bl tridx
    add.w r0, r0, r8, lsl #7
    add r0, r4
    ldrb.w r0, [r0, #{T_CELLS}]
    cbz r0, t9t_wrong
    @ one scored hit a note: the step its role's last one took (T_TAKEN) again is an extra stroke, wrong. A role's hits
    @ come in time order, so their steps never go back and the last one is enough; the clicks' trbar clears it before
    @ the next bar's hits are read, so a lesson of one bar takes its steps again
    uxtb r3, r3
    add.w r0, r4, r8
    ldrb.w r1, [r0, #{T_TAKEN}]
    cmp r1, r3
    beq t9t_wrong
    strb.w r3, [r0, #{T_TAKEN}]
    @ in time within the window (tolms); else early or late. And into the drift
    {mov32('r0', TEMPO)}
    ldrh r0, [r0]
    bl tolms
    lsls r2, r0, #1
    mul r2, r2, r9
    bl trdrift
    cmp r7, #0
    ite lt
    rsblt r0, r7, #0
    movge r0, r7
    movs r1, #{T_BM}
    cmp r0, r2
    bls t9t_cnt
    movs r1, #{T_BEA}
    cmp r7, #0
    it gt
    movgt r1, #{T_BLA}
    b t9t_cnt
t9t_hwait:
    ldrh r0, [r4, #{T_WMASK}]
    movs r1, #1
    lsl.w r1, r1, r8
    tst r0, r1
    beq t9t_wrong
    bic.w r0, r0, r1
    strh r0, [r4, #{T_WMASK}]
    movs r1, #{T_BM}
    b t9t_cnt
t9t_wrong:
    movs r1, #{T_BWR}
t9t_cnt:
    ldrb r0, [r4, r1]
    adds r0, #1
    strb r0, [r4, r1]
    @ free play: the verdict (1 in time, 2 early, 3 late, 4 wrong) for the hit's slot: the pad of its role, Ext1
    @ (E1A, E1B), Ext2, Kick
    ldrb r0, [r4, #{T_WAIT}]
    cmp r0, #{K_FREE}
    bne t9t_hits
    subs r1, #{T_BM - 1}
    mov r0, r8
    cmp r0, #9
    it hs
    subhs r0, #1
    add r0, r4
    strb.w r1, [r0, #{T_FV}]
    ldrb.w r0, [r4, #{T_FVN}]
    adds r0, #1
    strb.w r0, [r4, #{T_FVN}]
    bl now
    str.w r0, [r4, #{T_FVT}]
    b t9t_hits
t9t_step:
    add.w r0, r6, #0x8000
    cbz r0, t9t_guide
    ldrsh.w r0, [r4, #{T_LASTP}]
    cmp r0, r10
    beq t9t_guide
    strh r10, [r4, #{T_LASTP}]
    cmp r10, #0
    blt t9t_guide
    mov r0, r10
    bl tridx
    cmp r5, #2
    bne t9t_fl
    bl trplay
    b t9t_disp
t9t_fl:
    ldrb r1, [r4, #{T_WAIT}]
    cmp r1, #{K_GRAD}
    bhs t9t_disp
    bl trmsk
    bl trfmap
    cbz r0, t9t_guide
    strb r0, [r4, #{T_FM}]
    bl now
    str r0, [r4, #{T_FT}]
t9t_guide:
    cmp r5, #4
    bne t9t_disp
    ldrb r0, [r4, #{T_WAIT}]
    cmp r0, #{K_WAIT}
    beq t9t_wait
    bhi t9t_disp
    @ timed: the first step with notes after this one, up to a beat ahead
    add.w r0, r6, #0x8000
    cbz r0, t9t_g0
    movs r7, #1
t9t_la:
    add.w r0, r10, r7
    cmp r0, #0
    blt t9t_lan
    bl tridx
    bl trmsk
    cbnz r0, t9t_gset
t9t_lan:
    adds r7, #1
    cmp r7, r9
    bls t9t_la
t9t_g0:
    movs r0, #0
    movs r1, #0
t9t_gset:
    bl trguide
    @ a due Kick / Ext tile stays inverted TRFLT ticks
    ldrb r0, [r4, #{T_FM}]
    cbz r0, t9t_disp
    bl now
    ldr r1, [r4, #{T_FT}]
    subs r0, r0, r1
    cmp r0, #{TRFLT}
    blo t9t_disp
    movs r0, #0
    strb r0, [r4, #{T_FM}]
    b t9t_disp
t9t_wait:
    @ wait for me: the step whose hits are all in moves on to the next step with notes
    ldrh r0, [r4, #{T_WMASK}]
    cbnz r0, t9t_wg
    ldrb r7, [r4, #{T_WPOS}]
    ldrb.w r8, [r4, #{T_NSTEPS}]
    mov r6, r8
t9t_wn:
    adds r7, #1
    cmp r7, r8
    it hs
    movhs r7, #0
    mov r0, r7
    bl trmsk
    cbnz r0, t9t_wset
    subs r6, #1
    bne t9t_wn
t9t_wset:
    strb r7, [r4, #{T_WPOS}]
    strh r0, [r4, #{T_WMASK}]
t9t_wg:
    ldrb r0, [r4, #{T_WPOS}]
    bl trmsk
    ldrh r0, [r4, #{T_WMASK}]
    push {{r0}}
    bl trguide
    pop {{r0}}
    @ the Kick / Ext tiles of the waiting step blink
    bl trfmap
    mov r6, r0
    bl now
    tst r0, #0x200
    it ne
    movne r6, #0
    strb r6, [r4, #{T_FM}]
t9t_disp:
    @ the redraw signature: what the training screens and the grid's training parts show
    ldrb r0, [r4, #{T_MODE}]
    ldrb r1, [r4, #{T_CUR}]
    orr r0, r0, r1, lsl #3
    ldrb r1, [r4, #{T_MCUR}]
    orr r0, r0, r1, lsl #8
    ldrb r1, [r4, #{T_ERR}]
    orr r0, r0, r1, lsl #11
    ldrb.w r1, [r4, #{T_PASS}]
    orr r0, r0, r1, lsl #15
    ldrb r1, [r4, #{T_FM}]
    orr r0, r0, r1, lsl #16
    ldrb r1, [r4, #{T_HQ}]
    orr r0, r0, r1, lsl #19
    ldrb r1, [r4, #{T_N}]
    orr r0, r0, r1, lsl #21
    mov r6, r0
    bl now
    mov r7, r0
    @ free play: the verdicts (a count of them) and whether they still show
    cmp r5, #4
    bne t9t_nofv
    ldrb r1, [r4, #{T_WAIT}]
    cmp r1, #{K_FREE}
    bne t9t_nofv
    ldrb.w r1, [r4, #{T_FVN}]
    and r1, r1, #3
    orr r6, r6, r1, lsl #28
    ldr.w r1, [r4, #{T_FVT}]
    subs r1, r7, r1
    cmp.w r1, #{TRVERD}
    it lo
    orrlo r6, r6, #0x80000000
t9t_nofv:
    ldrb r1, [r4, #{T_HQ}]
    cbz r1, t9t_noph
t9t_ph:
    and r1, r7, #0x200
    orr r6, r6, r1, lsl #18
t9t_noph:
    ldrb r1, [r4, #{T_RE}]
    cbz r1, t9t_nores
    ldr r1, [r4, #{T_RT}]
    subs r1, r7, r1
    cmp r1, #{TRRES}
    it lo
    orrlo r6, r6, #0x40000000
t9t_nores:
    @ the count-in's beat, the settings and the settings screen's row
    ldrsh.w r1, [r4, #{T_BEAT}]
    cmp r1, #0
    it lt
    eorlt r6, r6, r1, lsl #22
    ldr.w r1, [r4, #{S_WIN}]
    eors r6, r1
    ldrb.w r1, [r4, #{S_NOTES}]
    eor r6, r6, r1, lsl #13
    ldrb.w r1, [r4, #{S_CUR}]
    eor r6, r6, r1, lsl #5
    ldr r1, [r4, #{T_DSIG}]
    cmp r1, r6
    beq t9t_out
    str r6, [r4, #{T_DSIG}]
    bl vsget
    movs r1, #1
    strb r1, [r0, #{V_REDRAW}]
t9t_out:
    pop {{r4, r5, r6, r7, r8, r9, r10, r11, pc}}

trdbl:
    @ (the ring entry being scored, beat ticks, steps per beat) -> r0 1 when it is a double: another entry the
    @ scorer took and scored (T_DBLF clear) on the same role, at most min(DBL_MS, a third of the lesson's step)
    @ before it. The entry's T_DBLF is set to the answer. Entries not read yet are later (the difference wraps past
    @ the limit), and the ring writer (trhit) never writes T_DBLF. r1..r3 change
    push {{r4, r5, r6, r7, lr}}
    mov r4, r0
    add.w r2, r2, r2, lsl #1
    {udiv('r6', 'r1', 'r2')}
    cmp r6, #{2 * DBL_MS}
    it hi
    movhi r6, #{2 * DBL_MS}
    ldrb r0, [r4, #4]
    bl trrole
    mov r7, r0
    {mov32('r5', TR + T_HITS)}
    add.w r3, r5, #64
    movs r1, #0
t9d_l:
    cmp r5, r4
    beq t9d_n
    ldrb r0, [r5, #{T_DBLF}]
    cbnz r0, t9d_n
    ldrb r0, [r5, #4]
    bl trrole
    cmp r0, r7
    bne t9d_n
    ldr r0, [r4]
    ldr r2, [r5]
    subs r0, r0, r2
    cmp r0, r6
    it ls
    movls r1, #1
t9d_n:
    adds r5, #8
    cmp r5, r3
    blo t9d_l
    strb r1, [r4, #{T_DBLF}]
    mov r0, r1
    pop {{r4, r5, r6, r7, pc}}

trrole:
    @ (input) -> r0 its training role as trtick takes it: inputs 0..11 themselves, the hi-hat 12..14 HH (7),
    @ the pedal and the splash 0xFF. Only r0 changes
    cmp r0, #12
    blo t9o_out
    cmp r0, #15
    ite lo
    movlo r0, #7
    movhs r0, #0xFF
t9o_out:
    bx lr

trglev:
    @ from ledtick (level r0, pad r3) -> r0 the larger of it and the pad's guide level. r1..r3 kept
    push {{r1, r2, r3, lr}}
    mov r1, r0
    bl trget
    add r0, r3
    ldrb.w r0, [r0, #{T_GUIDE}]
    cmp r0, r1
    it lo
    movlo r0, r1
    @ a pad neither a hit nor the guide lights: the beat pulse
    cbnz r0, t9gl_out
    bl mpulse
t9gl_out:
    pop {{r1, r2, r3, pc}}
"""
