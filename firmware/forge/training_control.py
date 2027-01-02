"""Training: entering, leaving, its keys, choosing a lesson and starting a run."""
from .asm import mov32, udiv
from .stock import HELD, K_DOWN, K_LEFT, K_RIGHT, LEFTDOWN, METRO, METROSTART, METROSTOP, PAGE, TEMPO
from .state import (
    CHK, H_CLICK, S_CUR, S_NOACC, S_NOPULSE, S_NOTES, S_WIN, TR, TRCLR, TRCLR11, TRMAGIC, T_BAR, T_BEAT, T_BEATS,
    T_BM, T_BPMLO, T_CLK, T_CUR, T_DR, T_ELINE, T_ERR, T_FM, T_FVN, T_FVT, T_GRID, T_GUIDE, T_HOLD, T_HQ, T_HR,
    T_HW, T_LASTP, T_LES, T_MCUR, T_MODE, T_N, T_NAME, T_NBARS, T_NSTEPS, T_PASS, T_RE, T_SMET, T_SPB, T_STEMPO,
    T_STRK, T_TAKEN, T_TOT, T_WAIT, T_WMASK, T_WPOS, VS2, V_LATCH, V_ON, V_REDRAW, W_GRID)
from .tuning import WINS, W_GENTLE
from .layout import MNOTES
from .lessondata import E_KIT, MDEMO, MHELP, MSET
from .protocol import TAG_TRAIN

CONTROL = f"""
trget:
    @ r0 = TR; a state without TRMAGIC (power-on garbage, or the banner's clear) is cleared: training off,
    @ no lesson, no press. Only r0 changes
    push {{r1, r2, lr}}
    {mov32('r0', TR)}
    ldr r1, [r0]
    {mov32('r2', TRMAGIC)}
    cmp r1, r2
    beq t9g_out
    str r2, [r0]
    movs r1, #0
    movs r2, #4
t9g_z:
    str r1, [r0, r2]
    adds r2, #4
    cmp r2, #{TRCLR}
    it eq
    moveq r2, #{T_DR}
    cmp r2, #{TRCLR11}
    blo t9g_z
    movs r1, #0xFF
    strb r1, [r0, #{T_LES}]
    @ the beat pulse and the louder 1 off at power-on (their off flags set), as the drop-out; the window
    @ GENTLE
    movs r1, #1
    strb.w r1, [r0, #{S_NOPULSE}]
    strb.w r1, [r0, #{S_NOACC}]
    movs r1, #{W_GENTLE}
    strb.w r1, [r0, #{S_WIN}]
    @ no chick shown
    {mov32('r2', CHK)}
    movs r1, #0
    str r1, [r2]
    str r1, [r2, #4]
t9g_out:
    pop {{r1, r2, pc}}

trpoll:
    @ once a vloop pass: Left + Down (chord). Held LKLONG, training starts, on the home page or play view only, or stops,
    @ whatever page is shown; while a kit loads the start waits (flag bit 5) for the load to end with the keys still down.
    @ Let go before that, the play view
    @ switches, unless a training screen or a run is on (theirs to ignore). Off home the view switches only with Left down
    @ first (flag bit 4: not so)
    push {{r4, lr}}
    bl trget
    mov r4, r0
    adds r0, #{T_HOLD}
    movs r1, #{LEFTDOWN}
    bl chord
    cmp r0, #2
    beq t9p_held
    bhi t9p_new
    cbz r0, t9p_out
    ldrb r0, [r4, #{T_MODE}]
    cbnz r0, t9p_out
    tst r1, #0x30
    bne t9p_out
    bl vtoggle
    b t9p_out
t9p_new:
    {mov32('r0', PAGE)}
    ldrb r0, [r0]
    cbz r0, t9p_out
    {mov32('r0', HELD)}
    ldrb r0, [r0]
    cmp r0, #{K_LEFT}
    beq t9p_out
    movs r1, #0x13
    strb r1, [r4, #{T_HOLD}]
    b t9p_out
t9p_held:
    ldrb r1, [r4, #{T_HOLD}]
    orr r1, r1, #4
    strb r1, [r4, #{T_HOLD}]
    ldrb r0, [r4, #{T_MODE}]
    cbz r0, t9p_in
    bl trexit
    b t9p_out
t9p_in:
    {mov32('r0', PAGE)}
    ldrb r0, [r0]
    cbnz r0, t9p_out
    bl kbusy
    cbnz r0, t9p_wait
    bl trenter
    b t9p_out
t9p_wait:
    @ not done yet (bit 2 off again), so chord says held on the next pass too
    subs r1, #4
    orr r1, r1, #0x20
    strb r1, [r4, #{T_HOLD}]
t9p_out:
    pop {{r4, pc}}

trview:
    @ the play view on, redrawn, and the latch set so the keys still held do nothing until they are let go
    push {{lr}}
    bl vsget
    movs r1, #1
    strb r1, [r0, #{V_ON}]
    strb r1, [r0, #{V_LATCH}]
    strb r1, [r0, #{V_REDRAW}]
    pop {{pc}}

trmet:
    @ (0 / 1) the metronome off or on, through its page's SWITCH routines, when it is not already
    push {{r4, lr}}
    mov r4, r0
    {mov32('r0', METRO)}
    ldrb r0, [r0]
    cmp r0, #1
    ite eq
    moveq r0, #1
    movne r0, #0
    cmp r0, r4
    beq t9m_out
    cbz r4, t9m_stop
    bl #{METROSTART:#x}
    b t9m_out
t9m_stop:
    bl #{METROSTOP:#x}
t9m_out:
    pop {{r4, pc}}

trenter:
    @ training starts from the keys: the lesson list read, its cursor kept inside it, then tron
    push {{r4, lr}}
    bl trscan
    bl trget
    ldrb r1, [r0, #{T_CUR}]
    ldrb r2, [r0, #{T_N}]
    cmp r1, r2
    itt hs
    movhs r1, #0
    strbhs r1, [r0, #{T_CUR}]
    pop.w {{r4, lr}}
    @ and on into tron

tron:
    @ training on, the lessons read: the metronome and tempo kept to put back, the list screen
    push {{r4, lr}}
    bl trget
    mov r4, r0
    {mov32('r0', METRO)}
    ldrb r0, [r0]
    cmp r0, #1
    ite eq
    moveq r0, #1
    movne r0, #0
    strb r0, [r4, #{T_SMET}]
    {mov32('r0', TEMPO)}
    ldrh r0, [r0]
    strh r0, [r4, #{T_STEMPO}]
    movs r0, #1
    strb r0, [r4, #{T_MODE}]
    @ its fields after the list (not in the cleared state) from zero, up to the settings, which stay
    add.w r1, r4, #{T_STRK}
    movs r0, #0
    movs r2, #{(T_DR - T_STRK) // 4}
t9e_z:
    str r0, [r1], #4
    subs r2, #1
    bne t9e_z
    bl trview
    ldrb r2, [r4, #{T_N}]
    movs r1, #1
    movs r0, #{TAG_TRAIN}
    bl log
    pop {{r4, pc}}

trexit:
    @ training stops: guide off, the tempo and the metronome as they were before, the normal play view,
    @ the demo's notes off
    push {{r4, lr}}
    bl troff
    bl trget
    mov r4, r0
    movs r0, #0
    strb r0, [r4, #{T_MODE}]
    str r0, [r4, #{T_GUIDE}]
    str r0, [r4, #{T_GUIDE + 4}]
    strb r0, [r4, #{T_FM}]
    strb r0, [r4, #{T_HQ}]
    ldrh r0, [r4, #{T_STEMPO}]
    bl settempo
    ldrb r0, [r4, #{T_SMET}]
    bl trmet
    bl trview
    movs r2, #0
    movs r1, #2
    movs r0, #{TAG_TRAIN}
    bl log
    pop {{r4, pc}}

trkey:
    @ from vkey (r1 type, r2 key, r3 key held; r1..r3 kept) -> r0 1: the event is ours, swallow it. On the list,
    @ demo and mode screens every event is ours and a click (or repeat) acts; while a lesson runs only Left + Down
    @ (no grid toggle during training). Off home the keys are the page's
    push {{r1, r2, r3, r4, r5, lr}}
    bl trget
    mov r4, r0
    ldrb r5, [r4, #{T_MODE}]
    {mov32('r0', PAGE)}
    ldrb r0, [r0]
    cmp r0, #0
    it ne
    movne r5, #0
    movs r0, #0
    cmp r5, #0
    beq t9k_out
    cmp r5, #4
    bne t9k_ui
    cmp r2, #{K_DOWN}
    bne t9k_out
    cmp r3, #{K_LEFT}
    bne t9k_out
    b t9k_sw
t9k_ui:
    cmp r1, #1
    bne t9k_sw
    cmp r5, #{MSET}
    beq t9k_set
    cmp r5, #1
    bne t9k_m2
    ldrb r0, [r4, #{T_CUR}]
    cbnz r2, t9k_l1
    cmp r0, #0
    beq t9k_sw
    subs r0, #1
    b t9k_lset
t9k_l1:
    cmp r2, #{K_DOWN}
    bne t9k_l2
    adds r0, #1
    ldrb r1, [r4, #{T_N}]
    cmp r0, r1
    bhs t9k_sw
t9k_lset:
    strb r0, [r4, #{T_CUR}]
    movs r0, #0
    strb r0, [r4, #{T_ERR}]
    b t9k_sw
t9k_l2:
    cmp r2, #{K_RIGHT}
    bne t9k_sw
    bl trpick
    b t9k_sw
t9k_m2:
    @ the mode screen (2 while the demo plays, 3): Left back to the list (the demo stops, the metronome as it
    @ was), Up / Down the entry, Right starts it (DEMO: the demo again)
    cmp r2, #{K_LEFT}
    bne t9k_m2r
    bl troff
    movs r0, #1
    strb r0, [r4, #{T_MODE}]
    ldrb r0, [r4, #{T_SMET}]
    bl trmet
    b t9k_sw
t9k_m2r:
    ldrb r0, [r4, #{T_MCUR}]
    cmp r2, #{K_RIGHT}
    bne t9k_m3u
    cmp r0, #{MDEMO}
    beq t9k_dm
    @ NOTES: the next value (as written, 1/4, 1/8, 1/16, as written), the demo again in it (trdemo, trnotes)
    cmp r0, #{MNOTES}
    bne t9k_nh
    ldrb.w r0, [r4, #{S_NOTES}]
    adds r0, #1
    and r0, r0, #3
    strb.w r0, [r4, #{S_NOTES}]
    b t9k_dm
t9k_nh:
    @ METRONOME HELP: the settings screen (the demo stops, the metronome stays off)
    cmp r0, #{MHELP}
    bne t9k_st
    bl troff
    movs r0, #{MSET}
    strb r0, [r4, #{T_MODE}]
    b t9k_sw
t9k_dm:
    bl trdemo
    b t9k_sw
t9k_st:
    bl trstart
    b t9k_sw
t9k_m3u:
    cbnz r2, t9k_m3d
    cmp r0, #0
    beq t9k_sw
    subs r0, #1
    b t9k_mset
t9k_m3d:
    cmp r2, #{K_DOWN}
    bne t9k_sw
    cmp r0, #{MNOTES}
    bhs t9k_sw
    adds r0, #1
t9k_mset:
    strb r0, [r4, #{T_MCUR}]
t9k_sw:
    movs r0, #1
t9k_out:
    pop {{r1, r2, r3, r4, r5, pc}}
t9k_set:
    @ the settings screen: Up / Down the row (S_CUR), Right its next value (the window EASY, NORMAL, TIGHT;
    @ the others off and on), Left back to the mode screen. The window cycles 0..3, so GENTLE (3) to EASY
    add.w r3, r4, #{S_WIN}
    ldrb r0, [r3, #{S_CUR - S_WIN}]
    cmp r2, #{K_LEFT}
    beq t9k_sbk
    cbnz r2, t9k_s1
    cmp r0, #0
    beq t9k_sw
    subs r0, #1
    b t9k_scur
t9k_s1:
    cmp r2, #{K_DOWN}
    bne t9k_s2
    cmp r0, #3
    bhs t9k_sw
    adds r0, #1
t9k_scur:
    strb r0, [r3, #{S_CUR - S_WIN}]
    b t9k_sw
t9k_s2:
    cmp r2, #{K_RIGHT}
    bne t9k_sw
    ldrb r1, [r3, r0]
    adds r1, #1
    cmp r0, #0
    ite eq
    moveq r2, #{len(WINS)}
    movne r2, #2
    cmp r1, r2
    it hs
    movhs r1, #0
    strb r1, [r3, r0]
    b t9k_sw
t9k_sbk:
    movs r0, #3
    strb r0, [r4, #{T_MODE}]
    b t9k_sw

trpick:
    @ Right on the list: the lesson is read; good, the mode screen and its demo, else its error shows. While a kit loads
    @ nothing is read and that is the error
    push {{r4, lr}}
    bl trget
    mov r4, r0
    ldrb r0, [r4, #{T_CUR}]
    ldrb r1, [r4, #{T_N}]
    cmp r0, r1
    bhs t9pk_out
    bl kbusy
    cbnz r0, t9pk_kit
    ldrb r0, [r4, #{T_CUR}]
    bl trload
    cbnz r0, t9pk_err
    bl trdemo
    ldrb r2, [r4, #{T_CUR}]
    adds r2, #1
    movs r1, #3
    b t9pk_log
t9pk_kit:
    movs r0, #0
    strh r0, [r4, #{T_ELINE}]
    movs r0, #{E_KIT}
    strb r0, [r4, #{T_ERR}]
t9pk_err:
    ldrh r2, [r4, #{T_ELINE}]
    orr r2, r0, r2, lsl #8
    movs r1, #6
t9pk_log:
    movs r0, #{TAG_TRAIN}
    bl log
t9pk_out:
    pop {{r4, pc}}

trdemo:
    @ the demo from its first step, on the mode screen (2): the demo's notes off, the metronome off, its own
    @ clock from now (trtick)
    push {{r4, lr}}
    bl troff
    bl trnotes
    bl trget
    mov r4, r0
    movs r0, #0
    bl trmet
    bl now
    str r0, [r4, #{T_CLK}]
    movw r0, #0x8000
    strh r0, [r4, #{T_LASTP}]
    movs r0, #2
    strb r0, [r4, #{T_MODE}]
    pop {{r4, pc}}

trstart:
    @ (the kind: 0 guided, 1 wait for me, 2 graduation, 3 free) the run of the lesson read: the grid with
    @ the target mark, the guide, the counters
    push {{r4, lr}}
    mov r4, r0
    bl troff
    mov r1, r4
    bl trget
    mov r4, r0
    strb r1, [r4, #{T_WAIT}]
    movs r0, #4
    strb r0, [r4, #{T_MODE}]
    bl trgo
    ldrb r2, [r4, #{T_CUR}]
    adds r2, #1
    ldrb r0, [r4, #{T_WAIT}]
    orr r2, r2, r0, lsl #8
    movs r1, #4
    movs r0, #{TAG_TRAIN}
    bl log
    pop {{r4, pc}}

trgo:
    @ the lesson's start tempo, the metronome on, the clock and counters from the start, the steps as
    @ NOTES has them (trnotes)
    push {{r4, lr}}
    bl trnotes
    bl trget
    mov r4, r0
    ldrh.w r0, [r4, #{T_BPMLO}]
    bl settempo
    movs r0, #1
    bl trmet
    {mov32('r0', VS2 + H_CLICK)}
    ldr r0, [r0]
    str r0, [r4, #{T_CLK}]
    movw r0, #0x8000
    strh r0, [r4, #{T_BEAT}]
    strh r0, [r4, #{T_LASTP}]
    movs r0, #0
    str r0, [r4, #{T_BM}]
    str.w r0, [r4, #{T_TAKEN}]
    str.w r0, [r4, #{T_TAKEN + 4}]
    str.w r0, [r4, #{T_TAKEN + 8}]
    str r0, [r4, #{T_TOT}]
    str r0, [r4, #{T_TOT + 4}]
    str r0, [r4, #{T_TOT + 8}]
    strb r0, [r4, #{T_RE}]
    strb r0, [r4, #{T_FM}]
    strh r0, [r4, #{T_WMASK}]
    str r0, [r4, #{T_GUIDE}]
    str r0, [r4, #{T_GUIDE + 4}]
    strb.w r0, [r4, #{T_PASS}]
    add.w r1, r4, #{T_STRK}
    str r0, [r1]
    str r0, [r1, #{T_FVT - T_STRK}]
    str r0, [r1, #{T_FVN - T_STRK}]
    str r0, [r1, #{T_FVN + 4 - T_STRK}]
    str r0, [r1, #{T_FVN + 8 - T_STRK}]
    str r0, [r1, #{T_DR - T_STRK}]
    str r0, [r1, #{T_DR + 4 - T_STRK}]
    movs r0, #255
    strb r0, [r4, #{T_WPOS}]
    @ the bar count from the next bar (the count-in's bar is 0, the lesson's first 1)
    strb.w r0, [r4, #{T_BAR}]
    ldrb r0, [r4, #{T_HW}]
    strb r0, [r4, #{T_HR}]
    pop {{r4, pc}}

trnotes:
    @ the lesson's steps as the NOTES setting (S_NOTES) has them: as written (0) its GRID (W_GRID) a bar; 1/4,
    @ 1/8, 1/16 (1..3) 1, 2, 4 steps a beat, so beats << (n - 1) a bar. T_GRID and T_SPB from that; T_NBARS the bars
    @ until the lesson and the bar line start together again: T_NSTEPS / gcd(T_NSTEPS, T_GRID) (as written: the
    @ lesson's bars). Nothing without a lesson. r0..r3 change
    push {{r4, lr}}
    bl trget
    mov r4, r0
    adds r4, #{T_NAME}
    ldrb r0, [r4, #{T_NSTEPS - T_NAME}]
    cbz r0, t9q_out
    ldrb.w r1, [r4, #{W_GRID - T_NAME}]
    ldrb r2, [r4, #{T_BEATS - T_NAME}]
    ldrb.w r3, [r4, #{S_NOTES - T_NAME}]
    cbz r3, t9n_g
    subs r3, #1
    lsl.w r1, r2, r3
t9n_g:
    strb r1, [r4, #{T_GRID - T_NAME}]
    {udiv('r3', 'r1', 'r2')}
    strb r3, [r4, #{T_SPB - T_NAME}]
    mov r3, r0
t9n_gcd:
    {udiv('r2', 'r3', 'r1')}
    mls r2, r2, r1, r3
    mov r3, r1
    movs r1, r2
    bne t9n_gcd
    {udiv('r0', 'r0', 'r3')}
    strb r0, [r4, #{T_NBARS - T_NAME}]
t9q_out:
    pop {{r4, pc}}

trexp:
    @ (bar, 0-based) -> r0 the notes it expects: the roles with a note on each of its T_GRID steps, the lesson
    @ looped (tridx). r1..r3 change
    push {{r4, r5, r6, r7, lr}}
    {mov32('r4', TR)}
    ldrb.w r5, [r4, #{T_GRID}]
    mul r6, r0, r5
    add r5, r6
    movs r7, #0
t9x_l:
    mov r0, r6
    bl tridx
    bl trmsk
t9x_c:
    lsrs r0, r0, #1
    adc r7, r7, #0
    bne t9x_c
    adds r6, #1
    cmp r6, r5
    blo t9x_l
    mov r0, r7
    pop {{r4, r5, r6, r7, pc}}
"""
