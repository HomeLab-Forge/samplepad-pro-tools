"""The metronome: its clicks (accent, drop-out, beat times), the beat, the timing window, the drift."""
from .asm import mov32, sdiv, udiv
from .stock import MCLICK, METRO, MSEQ, MSTATE, MTINIT, TEMPO, TMAX, TMIN
from .state import MBEAT, S_DROP, S_NOACC, S_NOPULSE, S_WIN, T_BAR, T_BEAT, T_DR, T_FR, T_MODE, VS, VS2
from .tuning import ACCENT, EASY_A, EASY_MIN, MGAP, PULSE0, PULSE1, PULSE_T, TOL_MAX_MS, TOL_PCT, W_GENTLE

TIMER_START = f"""
mtinit:
    @ 0.19: replaces bl MTINIT where start-up starts the metronome's timer with a fixed 120 BPM whatever tempo the
    @ settings gave (0xDD76, and 0x2F706 in 0x2F61E): with the tempo shown, 30..280, else 120 for both
    push {{r0, r2, r3, lr}}
    {mov32('r2', TEMPO)}
    ldrh r1, [r2]
    sub.w r3, r1, #{TMIN}
    cmp r3, #{TMAX - TMIN}
    bls mi_ok
    movs r1, #120
    strh r1, [r2]
mi_ok:
    pop {{r0, r2, r3}}
    bl #{MTINIT:#x}
    pop {{pc}}
"""

CLICK_ENTRY = f"""
mclick:
    @ 0.3P: entered by b.w from MCLICK, the metronome's sequencer callback (r0, r1 = its slot); notes a click,
    @ then runs the callback's own first instruction and goes on
    push {{r0, r1, r2, r3, r4, lr}}
    bl mcheck
    pop {{r0, r1, r2, r3, r4, lr}}
    push.w {{r4, r5, r6, r7, r8, lr}}
    {mov32('ip', (MCLICK + 4) | 1)}
    bx ip
"""

CLICK = f"""
mcheck:
    @ (slot, sequencer slot): does this call send the click? As the callback decides: with the first-click flag
    @ (+0x13), when MSTATE + 4 is clear; otherwise when the position (+0xC x +0xE + +8) is a multiple of the
    @ ticks per click (MSEQ + 4). Every click counts in VS2 + 60. 0.4A: only a beat click sets the grid: its time
    @ into VS2 + 56 and its beat in the bar into MBEAT. The first-click flag is beat 0 (the callback resets MSEQ);
    @ with the accent (MSTATE + 3 clear) a click while MSEQ < MSEQ + 2 is one between the beats, any other is
    @ beat MSEQ + 1 + 1; without it every click is a beat, counted on from the last
    push {{r4, r5, r6, lr}}
    mov r6, r1
    {mov32('r5', MSTATE)}
    {mov32('r4', MSEQ)}
    ldrb r0, [r6, #0x13]
    cbz r0, mc_pos
    ldrb r0, [r5, #4]
    cbnz r0, mc_out
    movs r3, #0
    b mc_hit
mc_pos:
    ldrb r0, [r6, #0xc]
    ldrh r1, [r6, #0xe]
    ldr r2, [r6, #8]
    mla r0, r0, r1, r2
    ldrh r1, [r4, #4]
    cbz r1, mc_out
    {udiv('r2', 'r0', 'r1')}
    mls r0, r2, r1, r0
    cbnz r0, mc_out
    ldrb r0, [r5, #3]
    cbz r0, mc_acc
    {mov32('r3', MBEAT)}
    ldrb r3, [r3]
    adds r3, #1
    and r3, r3, #3
    b mc_hit
mc_acc:
    ldrb r0, [r4]
    ldrb r1, [r4, #2]
    cmp r0, r1
    blt mc_sub
    ldrb r3, [r4, #1]
    adds r3, #1
mc_hit:
    {mov32('r0', MBEAT)}
    strb r3, [r0]
    bl now
    bl mbar
    {mov32('r4', VS2)}
    str r0, [r4, #56]
    b mc_cnt
mc_sub:
    {mov32('r4', VS2)}
mc_cnt:
    ldrb r1, [r4, #60]
    adds r1, #1
    strb r1, [r4, #60]
mc_out:
    pop {{r4, r5, r6, pc}}
"""

BEATS = f"""
nbeats:
    @ 0.11: -> r0 the beats in the metronome's bar as 0.4A reads them: MSTATE + 6 when it accents (MSTATE + 3 clear)
    @ and is 1..9, else 4. Only r0 and r2 change
    {mov32('r0', MSTATE)}
    ldrb r2, [r0, #3]
    ldrb r0, [r0, #6]
    cbnz r2, nb_4
    subs r2, r0, #1
    cmp r2, #9
    it lo
    bxlo lr
nb_4:
    movs r0, #4
    bx lr

mbeat1:
    @ 0.11: -> r0 1 when the last beat click (MBEAT) is the bar's first beat, else 0. Only r0..r2 change
    push {{lr}}
    bl nbeats
    {mov32('r2', MBEAT)}
    ldrb r2, [r2]
    {udiv('r1', 'r2', 'r0')}
    mls r1, r1, r0, r2
    movs r0, #0
    cmp r1, #0
    it eq
    moveq r0, #1
    pop {{pc}}

tolms:
    @ 0.11: (BPM) -> r0 the timing window in ms by the setting (S_WIN): NORMAL min(TOL_MAX_MS, TOL_PCT % of a 16th),
    @ rounded, as 0.4A; TIGHT half of that; EASY (EASY_A - 2 x BPM) / 3, at least EASY_MIN. 0.16: GENTLE twice EASY.
    @ r1..r3 kept
    push {{r1, r2, r3, lr}}
    mov r1, r0
    bl trget
    ldrb.w r2, [r0, #{S_WIN}]
    movw r0, #{TOL_PCT * 150}
    add.w r0, r0, r1, lsr #1
    {udiv('r0', 'r0', 'r1')}
    cmp r0, #{TOL_MAX_MS}
    it hi
    movhi r0, #{TOL_MAX_MS}
    cmp r2, #1
    beq tl_out
    cmp r2, #2
    beq tl_half
    movs r0, #{EASY_MIN}
    cmp r1, #{(EASY_A - 3 * EASY_MIN) // 2}
    bhs tl_easy
    movw r0, #{EASY_A}
    sub.w r0, r0, r1, lsl #1
    movs r3, #3
    {udiv('r0', 'r0', 'r3')}
tl_easy:
    cmp r2, #{W_GENTLE}
    it eq
    lsleq r0, r0, #1
    b tl_out
tl_half:
    lsrs r0, r0, #1
tl_out:
    pop {{r1, r2, r3, pc}}

msil:
    @ 0.11: (TR) -> r0 1 when the metronome's bar is a silent one of the drop-out (S_DROP): bars 2, 4, 6 ... (T_BAR),
    @ else 0. r1 changes
    ldrb.w r1, [r0, #{S_DROP}]
    cbz r1, ms_no
    ldrb.w r1, [r0, #{T_BAR}]
    cbz r1, ms_no
    mvns r0, r1
    and r0, r0, #1
    bx lr
ms_no:
    movs r0, #0
    bx lr

moutb:
    @ 0.11: in place of the stock's `ldr r3, [r3]; blx r3` at the metronome callback's six beat sends (r0 0x91, r1 the
    @ note, r2 the velocity, r3 the synth input's pointer; lr back after the blx): nothing in a silent bar of the
    @ drop-out; with the accent on (S_NOACC clear), the bar's first beat ACCENT louder (at most 127) and every other
    @ click at most 127 - ACCENT. A velocity of 0 (level 0) stays 0
    push {{r0, r1, r2, r3, r4, lr}}
    bl mbeat1
    mov r4, r0
    b mo_go
mouts:
    @ 0.11: the same at its two sends of a click between the beats
    push {{r0, r1, r2, r3, r4, lr}}
    movs r4, #0
mo_go:
    bl trget
    bl msil
    cbz r0, mo_snd
    pop {{r0, r1, r2, r3, r4, pc}}
mo_snd:
    bl trget
    ldrb.w r1, [r0, #{S_NOACC}]
    ldr r2, [sp, #8]
    cbnz r1, mo_send
    cbz r2, mo_send
    cbz r4, mo_low
    adds r2, #{ACCENT}
    cmp r2, #127
    it hi
    movhi r2, #127
    b mo_set
mo_low:
    cmp r2, #{127 - ACCENT}
    it hi
    movhi r2, #{127 - ACCENT}
mo_set:
    str r2, [sp, #8]
mo_send:
    pop {{r0, r1, r2, r3, r4, lr}}
    ldr r3, [r3]
    bx r3

mpulse:
    @ 0.11: -> r0 the beat pulse's level for a pad nothing else lights: PULSE1 on the bar's first beat, PULSE0 on the
    @ others, for PULSE_T ticks after the beat click, while the metronome runs, the pulse is on and the bar is not a
    @ silent one of the drop-out; else 0
    push {{r4, lr}}
    bl trget
    mov r4, r0
    ldrb.w r0, [r4, #{S_NOPULSE}]
    cbnz r0, mp_zero
    {mov32('r0', METRO)}
    ldrb r0, [r0]
    cmp r0, #1
    bne mp_zero
    mov r0, r4
    bl msil
    cbnz r0, mp_zero
    bl now
    {mov32('r1', VS2 + 56)}
    ldr r1, [r1]
    subs r0, r0, r1
    cmp r0, #{PULSE_T}
    bhs mp_zero
    bl mbeat1
    cmp r0, #0
    ite ne
    movne r0, #{PULSE1}
    moveq r0, #{PULSE0}
    pop {{r4, pc}}
mp_zero:
    movs r0, #0
    pop {{r4, pc}}

mbar:
    @ 0.11: (now, r3 the beat) from mcheck at a beat click, before its time is noted. On the bar's first beat: the bar
    @ count (T_BAR + 1, or 0 when the last beat click is MGAP ticks old: the metronome was off), free play's drift of
    @ the bar that ended (drclose T_FR), and a redraw. r0 kept
    push {{r0, r4, r5, lr}}
    mov r5, r0
    bl nbeats
    {udiv('r1', 'r3', 'r0')}
    mls r1, r1, r0, r3
    cbnz r1, mbr_out
    bl trget
    mov r4, r0
    {mov32('r1', VS2 + 56)}
    ldr r1, [r1]
    subs r1, r5, r1
    ldrb.w r0, [r4, #{T_BAR}]
    adds r0, #1
    cmp r1, #{MGAP}
    it hs
    movhs r0, #0
    strb.w r0, [r4, #{T_BAR}]
    add.w r0, r4, #{T_FR}
    bl drclose
    {mov32('r0', VS + 7)}
    movs r1, #1
    strb r1, [r0]
mbr_out:
    pop {{r0, r4, r5, pc}}

frdrift:
    @ 0.11: (ip the hit's surplus in ms) from hitbpm: into free play's drift record. r0..r3 kept
    push {{r0, r1, r2, r3, r4, lr}}
    bl trget
    add.w r0, r0, #{T_FR}
    mov r1, ip
    bl dradd
    pop {{r0, r1, r2, r3, r4, pc}}

trdrift:
    @ 0.11: from trtick, a hit on a note: its offset from the step (r7, ticks x steps per beat r9) into the run's
    @ drift record in ms (r7 / 2 r9, toward 0). r0..r3 kept
    push {{r0, r1, r2, r3, r4, lr}}
    lsl.w r1, r9, #1
    {sdiv('r1', 'r7', 'r1')}
    bl trget
    add.w r0, r0, #{T_DR}
    bl dradd
    pop {{r0, r1, r2, r3, r4, pc}}

dradd:
    @ 0.11: (drift record, ms) the sum + ms, its hits + 1 (at most 255), with interrupts held off (cpsid: no caller
    @ runs with them off). r2 changes
    cpsid i
    ldr r2, [r0]
    add r2, r1
    str r2, [r0]
    ldrb r2, [r0, #4]
    cmp r2, #255
    it lo
    addlo r2, #1
    strb r2, [r0, #4]
    cpsie i
    bx lr

drclose:
    @ 0.11: (drift record) a bar's end: its hits into +5 and their mean error (sum / hits, rounded half away from 0)
    @ into +6, then the sum and hits from 0, with interrupts held off. r1, r2 change
    cpsid i
    ldr r1, [r0]
    ldrb r2, [r0, #4]
    strb r2, [r0, #5]
    cbz r2, dc_set
    lsls r1, r1, #1
    cmp r1, #0
    ite lt
    sublt r1, r1, r2
    addge r1, r1, r2
    lsls r2, r2, #1
    {sdiv('r1', 'r1', 'r2')}
dc_set:
    strh r1, [r0, #6]
    movs r1, #0
    str r1, [r0]
    strb r1, [r0, #4]
    cpsie i
    bx lr

trcnt:
    push {{lr}}
    @ 0.11: -> r0 during a lesson's count-in (the run on, T_BEAT below 0 after its first click) its beat, else 0. 0.12:
    @ the metronome's beat, 1 .. its beats (nbeats; 0.11 counted the lesson's); the stat line reads 'COUNT n' (0.11 drew it big)
    bl trget
    ldrb r1, [r0, #{T_MODE}]
    cmp r1, #4
    bne tc_no
    ldrsh.w r1, [r0, #{T_BEAT}]
    cmp r1, #0
    bge tc_no
    cmn.w r1, #32768
    beq tc_no
    bl nbeats
    adds.w r1, r1, r0, lsl #1
    bmi tc_no
    {udiv('r3', 'r1', 'r0')}
    mls r1, r3, r0, r1
    adds r0, r1, #1
    pop {{pc}}
tc_no:
    movs r0, #0
    pop {{pc}}
"""
