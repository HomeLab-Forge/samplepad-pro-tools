"""Training: entering, leaving, its keys, choosing a lesson and starting a run."""
from .asm import mov32, udiv
from .stock import KEYS, K_DOWN, K_LEFT, K_RIGHT, METRO, METROSTART, METROSTOP, TEMPO
from .state import (
    CHK, S_CUR, S_NOACC, S_NOPULSE, S_NOTES, S_WIN, TR, TRCLR, TRCLR11, TRMAGIC, T_BAR, T_BEAT, T_BEATS, T_BM,
    T_BPMLO, T_CLK, T_CUR, T_DR, T_ELINE, T_ERR, T_FM, T_FVN, T_FVT, T_GRID, T_GUIDE, T_HOLD, T_HQ, T_HR, T_HW,
    T_LASTP, T_LES, T_MCUR, T_MODE, T_N, T_NAME, T_NBARS, T_NSTEPS, T_PASS, T_RE, T_SMET, T_SPB, T_STEMPO, T_STRK,
    T_TOT, T_TPRESS, T_WAIT, T_WMASK, T_WPOS, VS2, W_GRID)
from .tuning import LKLONG, WINS, W_GENTLE
from .layout import MNOTES
from .lessondata import MDEMO, MHELP, MSET
from .protocol import TAG_TRAIN

CONTROL = f"""
trget:
    @ 0.9: r0 = TR; a state without TRMAGIC (power-on garbage, or the banner's clear) is cleared: training off,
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
    @ 0.13: the beat pulse and the louder 1 off at power-on (their off flags set), as the drop-out. 0.16: the window
    @ GENTLE (0.11 to 0.15: EASY)
    movs r1, #1
    strb.w r1, [r0, #{S_NOPULSE}]
    strb.w r1, [r0, #{S_NOACC}]
    movs r1, #{W_GENTLE}
    strb.w r1, [r0, #{S_WIN}]
    @ 0.19: no chick shown
    {mov32('r2', CHK)}
    movs r1, #0
    str r1, [r2]
    str r1, [r2, #4]
t9g_out:
    pop {{r1, r2, pc}}

trpoll:
    @ 0.9: once a vloop pass. Left + Down physically down (KEYS bits 3 and 1), after they were seen not both down:
    @ a press begins (now() in T_TPRESS); held LKLONG ticks, training starts or stops, once per press
    push {{r4, lr}}
    bl trget
    mov r4, r0
    ldrb r1, [r4, #{T_HOLD}]
    {mov32('r2', KEYS)}
    ldrb r2, [r2]
    and r2, r2, #0x0A
    cmp r2, #0x0A
    beq t9p_both
    movs r1, #1
    strb r1, [r4, #{T_HOLD}]
    b t9p_out
t9p_both:
    tst r1, #1
    beq t9p_out
    tst r1, #2
    bne t9p_held
    orr r1, r1, #2
    strb r1, [r4, #{T_HOLD}]
    bl now
    str r0, [r4, #{T_TPRESS}]
    b t9p_out
t9p_held:
    tst r1, #4
    bne t9p_out
    bl now
    ldr r1, [r4, #{T_TPRESS}]
    subs r0, r0, r1
    movw r1, #{LKLONG}
    cmp r0, r1
    blo t9p_out
    ldrb r1, [r4, #{T_HOLD}]
    orr r1, r1, #4
    strb r1, [r4, #{T_HOLD}]
    ldrb r0, [r4, #{T_MODE}]
    cbz r0, t9p_in
    bl trexit
    b t9p_out
t9p_in:
    bl trenter
t9p_out:
    pop {{r4, pc}}

trview:
    @ 0.9: the play view on, redrawn, and the latch set so the keys still held do nothing until they are let go
    push {{lr}}
    bl vsget
    movs r1, #1
    strb r1, [r0, #4]
    strb r1, [r0, #5]
    strb r1, [r0, #7]
    pop {{pc}}

trmet:
    @ 0.9: (0 / 1) the metronome off or on, through its page's SWITCH routines, when it is not already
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
    @ 0.9: training starts: the metronome and tempo kept to put back, the lesson list read, the list screen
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
    @ 0.9A: its fields after the list (not in the cleared state) from zero (0.11: up to its own, which stay)
    add.w r1, r4, #{T_STRK}
    movs r0, #0
    movs r2, #{(T_DR - T_STRK) // 4}
t9e_z:
    str r0, [r1], #4
    subs r2, #1
    bne t9e_z
    bl trscan
    ldrb r0, [r4, #{T_CUR}]
    ldrb r1, [r4, #{T_N}]
    cmp r0, r1
    itt hs
    movhs r0, #0
    strbhs r0, [r4, #{T_CUR}]
    bl trview
    ldrb r2, [r4, #{T_N}]
    movs r1, #1
    movs r0, #{TAG_TRAIN}
    bl log
    pop {{r4, pc}}

trexit:
    @ 0.9: training stops: guide off, the tempo and the metronome as they were before, the normal play view
    @ (0.9A: the demo's notes off)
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
    @ 0.9: from vkey (r1 type, r2 key, r3 key held; r1..r3 kept) -> r0 1: the event is ours, swallow it. On the list,
    @ demo and mode screens every event is ours and a click (or repeat) acts; while a lesson runs only Left + Down
    @ (no grid toggle during training)
    push {{r1, r2, r3, r4, r5, lr}}
    bl trget
    mov r4, r0
    ldrb r5, [r4, #{T_MODE}]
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
    @ 0.9A: the mode screen (2 while the demo plays, 3): Left back to the list (the demo stops, the metronome as it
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
    @ 0.17: NOTES: the next value (as written, 1/4, 1/8, 1/16, as written), the demo again in it (trdemo, trnotes)
    cmp r0, #{MNOTES}
    bne t9k_nh
    ldrb.w r0, [r4, #{S_NOTES}]
    adds r0, #1
    and r0, r0, #3
    strb.w r0, [r4, #{S_NOTES}]
    b t9k_dm
t9k_nh:
    @ 0.11: METRONOME HELP: the settings screen (the demo stops, the metronome stays off)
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
    @ 0.11: the settings screen: Up / Down the row (S_CUR), Right its next value (the window EASY, NORMAL, TIGHT;
    @ the others off and on), Left back to the mode screen. 0.16: the window cycles 0..3, so GENTLE (3) to EASY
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
    @ 0.9: Right on the list: the lesson is read; good, the mode screen and its demo (0.9A), else its error shows
    push {{r4, lr}}
    bl trget
    mov r4, r0
    ldrb r0, [r4, #{T_CUR}]
    ldrb r1, [r4, #{T_N}]
    cmp r0, r1
    bhs t9pk_out
    bl trload
    cbnz r0, t9pk_err
    bl trdemo
    ldrb r2, [r4, #{T_CUR}]
    adds r2, #1
    movs r1, #3
    b t9pk_log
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
    @ 0.9A: the demo from its first step, on the mode screen (2): the demo's notes off, the metronome off, its own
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
    @ 0.9: (the kind: 0 guided, 1 wait for me; 0.9A: 2 graduation, 3 free) the run of the lesson read: the grid with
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
    @ 0.9: the lesson's start tempo, the metronome on, the clock and counters from the start. 0.17: the steps as
    @ NOTES has them (trnotes)
    push {{r4, lr}}
    bl trnotes
    bl trget
    mov r4, r0
    ldrh.w r0, [r4, #{T_BPMLO}]
    bl settempo
    movs r0, #1
    bl trmet
    {mov32('r0', VS2 + 56)}
    ldr r0, [r0]
    str r0, [r4, #{T_CLK}]
    movw r0, #0x8000
    strh r0, [r4, #{T_BEAT}]
    strh r0, [r4, #{T_LASTP}]
    movs r0, #0
    str r0, [r4, #{T_BM}]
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
    @ 0.11: the bar count from the next bar (the count-in's bar is 0, the lesson's first 1)
    strb.w r0, [r4, #{T_BAR}]
    ldrb r0, [r4, #{T_HW}]
    strb r0, [r4, #{T_HR}]
    pop {{r4, pc}}

trnotes:
    @ 0.17: the lesson's steps as the NOTES setting (S_NOTES) has them: as written (0) its GRID (W_GRID) a bar; 1/4,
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
    @ 0.17: (bar, 0-based) -> r0 the notes it expects: the roles with a note on each of its T_GRID steps, the lesson
    @ looped (tridx). 0.9 to 0.16 counted them at load into T_BEXP, which a bar of another length cannot use.
    @ r1..r3 change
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
