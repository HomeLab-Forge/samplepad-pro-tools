"""Training: what it draws: the lesson list, the mode and settings screens, its parts of the play view."""
from .asm import mov32, table, text32, udiv
from .stock import TEMPO
from .state import (
    S_CUR, S_NOTES, S_WIN, T_BEATS, T_BPMHI, T_BPMLO, T_CUR, T_ELINE, T_ERR, T_FM, T_FV, T_FVT, T_GRID, T_HQ,
    T_LIST, T_MCUR, T_MODE, T_N, T_NAME, T_NBARS, T_PASS, T_RE, T_RM, T_RT, T_WAIT, VS2)
from .tuning import TRRES, TRVERD, VEL9, WINS
from .layout import MDY, MNOTES, MY0, NOTEX, TRROWS
from .lessondata import CELLCH, CELLCODE, K_FREE, MSET, TRSTR, TRWORDS_BIN, VLAB_BIN

NL = '\n'

SCREENS = f"""
trflash:
    @ 0.9: (strip 0 Ext1, 1 Ext2, 2 Kick) -> r0 non-zero when its tile is inverted: out of time (VS2 + 44 + 8 + strip,
    @ flag 2; 0.16: not in a lesson, oot) or a training hit due (T_FM)
    push {{r4, lr}}
    mov r4, r0
    {mov32('r1', VS2 + 52)}
    ldrb r0, [r1, r0]
    bl oot
    mov r1, r0
    bl trget
    ldrb r0, [r0, #{T_FM}]
    lsrs r0, r4
    and r0, r0, #1
    orrs r0, r1
    pop {{r4, pc}}

trhh:
    @ 0.9: -> r0 the hi-hat state (0 open, 1 mid, 2 closed) the tile flashes now, 3 none (blinking: none half the time)
    push {{r4, lr}}
    bl trget
    ldrb r4, [r0, #{T_HQ}]
    movs r0, #3
    cbz r4, t9hh_out
    bl now
    tst r0, #0x200
    ite eq
    subeq r0, r4, #1
    movne r0, #3
t9hh_out:
    pop {{r4, pc}}

trdec:
    @ 0.9: (value 0..999, buffer) -> r0 the buffer after its digits (no NUL)
    push {{r4, lr}}
    movs r4, #0
    movs r3, #100
    bl td_d
    movs r3, #10
    bl td_d
    adds r0, #0x30
    strb r0, [r1], #1
    mov r0, r1
    pop {{r4, pc}}
td_d:
    @ 0.19A: the digit of r3's place, unless it and those before it are 0
    {udiv('r2', 'r0', 'r3')}
    mls r0, r2, r3, r0
    orrs r4, r2
    beq td_x
    adds r2, #0x30
    strb r2, [r1], #1
td_x:
    bx lr

trpnum:
    @ 0.9: (x, y, value) the value in 5x7 -> r0 x after it, 3 px on (a space). r1 kept
    push {{r0, r1, r2, r3, lr}}
    mov r0, r2
    add r1, sp, #8
    bl trdec
    movs r2, #0
    strb r2, [r0]
    pop {{r0, r1}}
    mov r2, sp
    bl ptext
    adds r0, #4
    pop {{r2, r3, pc}}

trvtxt:
    @ 0.9A: (slot, x, y) for a pad cell (slot = pad) or an Ext / Kick strip (8, 9, 10), in free play, for TRVERD
    @ ticks after the scorer's last verdict, the slot's last verdict, inverted (9 x 9): G in time,
    @ E early, L late, X wrong. 0.12: no 'V:' when there is none; its box is cleared first, as it sits over the bar
    push {{r4, r5, r6, lr}}
    mov r6, r0
    mov r4, r1
    mov r5, r2
    bl trget
    ldrb r1, [r0, #{T_MODE}]
    cmp r1, #4
    bne t9v_out
    ldrb r1, [r0, #{T_WAIT}]
    cmp r1, #{K_FREE}
    bne t9v_out
    add r6, r0
    ldrb.w r6, [r6, #{T_FV}]
    cbz r6, t9v_out
    ldr.w r3, [r0, #{T_FVT}]
    bl now
    subs r0, r0, r3
    cmp.w r0, #{TRVERD}
    bhs t9v_out
    subs r0, r4, #2
    subs r1, r5, #1
    movs r2, #9
    movs r3, #9
    bl fill
    bl xfill
    adr r2, t9vlab
    add.w r2, r2, r6, lsl #2
    mov r0, r4
    mov r1, r5
    bl ptext
    subs r0, r4, #2
    subs r1, #1
    movs r2, #9
    bl xfill
t9v_out:
    pop {{r4, r5, r6, pc}}

trtxt:
    @ 0.9: (x, y, string) ptext -> r0 x after it, 3 px on (a space)
    push {{lr}}
    bl ptext
    adds r0, #4
    pop {{pc}}

trrat:
    @ 0.19A: (value, buffer, second value): 'a/b', NUL-terminated
    push {{r2, lr}}
    bl trdec
    movs r1, #0x2F
    strb r1, [r0], #1
    mov r1, r0
    ldr r0, [sp]
    bl trdec
    movs r1, #0
    strb r1, [r0]
    pop {{r2, pc}}

bpmpre:
    @ 0.9: (buffer) the right part of the kit tile's stat line while a lesson runs, NUL-terminated: 0.12: 'COUNT n' in
    @ the count-in (trcnt); once a bar has ended, its result 'matched/expected' (0.10C: until the next one); 'PASS' once
    @ graduation passed the lesson (0.11: 'GOAL' when it got there in EASY), after TRRES ticks of the bar that passed;
    @ else nothing. 0.12: no drift (0.11 drew the bar's drift after the result, and free play's in place of 'BPM: ')
    push {{r4, r5, lr}}
    mov r4, r0
    bl trcnt
    cbz r0, t9bp_nc
    {text32('r1', 'COUN')}
    str r1, [r4]
    lsls r0, r0, #16
    {text32('r1', 'T 0')}
    add r1, r0
    str r1, [r4, #4]
    pop {{r4, r5, pc}}
t9bp_nc:
    bl trget
    mov r5, r0
    ldrb r0, [r5, #{T_RE}]
    cbz r0, t9bp_std
    ldrb.w r0, [r5, #{T_PASS}]
    cbz r0, t9bp_res
    bl now
    ldr r1, [r5, #{T_RT}]
    subs r0, r0, r1
    cmp r0, #{TRRES}
    bhs t9bp_std
t9bp_res:
    ldrb r0, [r5, #{T_RM}]
    mov r1, r4
    ldrb r2, [r5, #{T_RE}]
    bl trrat
    pop {{r4, r5, pc}}
t9bp_std:
    movs r0, #0
    ldrb.w r1, [r5, #{T_PASS}]
    cbz r1, t9bp_w
    {text32('r0', 'PASS')}
    cmp r1, #1
    beq t9bp_w
    {text32('r0', 'GOAL')}
t9bp_w:
    str r0, [r4]
    movs r0, #0
    strb r0, [r4, #4]
    pop {{r4, r5, pc}}

strn:
    @ 0.19A: (r2 NUL-terminated strings, r0 n) -> r2 the string n further on. r0, r3 change
    subs r0, #1
    bmi sn_x
sn_c:
    ldrb r3, [r2], #1
    cmp r3, #0
    bne sn_c
    b strn
sn_x:
    bx lr

trscr:
    @ 0.9: in vdraw in place of the grid -> r0 1 when it drew a training screen: the list (mode 1; 2 the demo, the
    @ picked lesson flashing) or the mode screen (3). 0.19A: y stays in r1 along a line (the text routines keep it)
    push {{r4, r5, r6, r7, lr}}
    sub sp, #20
    bl trget
    mov r4, r0
    ldrb r5, [r4, #{T_MODE}]
    subs r0, r5, #1
    cmp r0, #{MSET}
    bhs t9s_no
    cmp r0, #3
    beq t9s_no
    movs r0, #0
    movs r1, #11
    movs r2, #240
    movs r3, #1
    bl fill
    movs r1, #107
    bl fill
    cmp r5, #{MSET}
    beq t9s_set
    cmp r5, #2
    bhs t9s_mode
    adr r2, t9z_title
    movs r0, #3
    movs r1, #2
    bl trtxt
    ldrb r6, [r4, #{T_N}]
    cbz r6, t9s_none
    mov r5, r0
    ldrb r7, [r4, #{T_CUR}]
    adds r0, r7, #1
    mov r1, sp
    mov r2, r6
    bl trrat
    mov r0, r5
    movs r1, #2
    mov r2, sp
    bl ptext
    @ the rows (r5): from the cursor (r7) - 4, kept inside the list
    subs r5, r7, #4
    it lt
    movlt r5, #0
    subs r0, r6, #{TRROWS}
    it lt
    movlt r0, #0
    cmp r5, r0
    it gt
    movgt r5, r0
    movs r1, #14
t9s_row:
    cmp r5, r6
    bhs t9s_hint
    cmp r1, #{14 + 10 * TRROWS}
    bhs t9s_hint
    add.w r2, r4, r5, lsl #5
    adds r2, #{T_LIST}
    ldrb r0, [r2, #31]
    cbz r0, t9s_ok
    @ a lesson the parser rejects: '!' before its name
    mov r3, r2
    movs r0, #0x21
    str r0, [sp, #16]
    add r2, sp, #16
    movs r0, #3
    bl ptext
    mov r2, r3
t9s_ok:
    movs r0, #10
    bl ptext
    cmp r5, r7
    bne t9s_nx
    movs r0, #0
    subs r1, #2
    movs r2, #240
    movs r3, #10
    bl xfill
    adds r1, #2
t9s_nx:
    adds r5, #1
    adds r1, #10
    b t9s_row
t9s_none:
    adr r2, t9z_none
    movs r0, #3
    movs r1, #30
    bl ptext
t9s_hint:
    @ the bottom line: an error (code, name, line), or what the keys do
    ldrb r6, [r4, #{T_ERR}]
    cbz r6, t9s_h
    adr r2, t9z_err
    movs r0, #3
    movs r1, #110
    bl trtxt
    mov r2, r6
    bl trpnum
    mov r5, r0
    adr r2, t9z_errs
    subs r0, r6, #1
    bl strn
    mov r0, r5
    bl trtxt
    ldrh r5, [r4, #{T_ELINE}]
    cmp r5, #0
    beq t9s_yes
    adr r2, t9z_line
    bl trtxt
    mov r2, r5
    bl trpnum
    b t9s_yes
t9s_h:
    adr r2, t9z_h1
    b t9s_ht
t9s_mode:
    @ the mode screen: the lesson's name, its tempo, metre and length, then the modes
    add.w r2, r4, #{T_NAME}
    movs r0, #3
    movs r1, #2
    bl ptext
    ldrh.w r2, [r4, #{T_BPMLO}]
    movs r0, #3
    movs r1, #16
    bl trpnum
    subs r0, #3
    adr r2, t9z_dash
    bl ptext
    adds r0, #2
    ldrh.w r2, [r4, #{T_BPMHI}]
    bl trpnum
    adr r2, t9z_bpm
    bl trtxt
    adds r0, #6
    ldrb.w r2, [r4, #{T_BEATS}]
    bl trpnum
    subs r0, #3
    adr r2, t9z_q
    bl trtxt
    adds r0, #6
    ldrb.w r2, [r4, #{T_NBARS}]
    bl trpnum
    adr r2, t9z_bars
    bl trtxt
    ldrb.w r2, [r4, #{T_GRID}]
    bl trpnum
    @ 0.9A: the entries (GUIDED, WAIT FOR ME, GRADUATION, FREE, DEMO) 13 px apart from y 30, the chosen one inverted.
    @ 0.17: seven (NOTES last, its value at NOTEX), MDY px apart from MY0
    adr r2, t9z_g1
    movs r1, #{MY0}
t9s_me:
    movs r0, #10
    bl ptext
    movs r0, #1
    bl strn
    adds r1, #{MDY}
    cmp r1, #{MY0 + MDY * (MNOTES + 1)}
    blo t9s_me
    @ r2 is at t9z_nv, the NOTES values, now: they follow the entries
    ldrb.w r0, [r4, #{S_NOTES}]
    bl strn
    movs r0, #{NOTEX}
    subs r1, #{MDY}
    bl ptext
    ldrb r0, [r4, #{T_MCUR}]
    movs r1, #{MDY}
    muls r1, r0, r1
    adds r1, #{MY0 - 2}
    movs r0, #0
    movs r2, #240
    movs r3, #11
    bl xfill
    adr r2, t9z_h3
    cmp r5, #2
    bne t9s_ht
    adr r2, t9z_h2
t9s_ht:
    movs r0, #3
    movs r1, #110
    bl ptext
t9s_yes:
    movs r0, #1
    b t9s_out
t9s_set:
    @ 0.11: the settings screen: the title, four rows 13 px apart from y 30 (the name at x 10, the value at x 150),
    @ the chosen one inverted, the window in ms at the tempo, the keys
    adr r2, t9z_g6
    movs r0, #3
    movs r1, #2
    bl trtxt
    adr r6, t9z_s1
    movs r7, #0
    movs r1, #30
t9s_sr:
    mov r2, r6
    movs r0, #10
    bl ptext
    movs r0, #1
    bl strn
    mov r6, r2
    @ the value's string: the window 0..3 (0.16: GENTLE 3); the pulse and the accent (kept as off) ON, OFF; the
    @ drop-out OFF, ON
    add.w r0, r4, #{S_WIN}
    ldrb r0, [r0, r7]
    cbz r7, t9s_sv
    adds r0, #{len(WINS)}
    cmp r7, #3
    it eq
    rsbeq r0, r0, #{2 * len(WINS) + 1}
t9s_sv:
    adr r2, t9z_vals
    bl strn
    movs r0, #150
    bl ptext
    adds r1, #13
    adds r7, #1
    cmp r7, #4
    blo t9s_sr
    ldrb.w r0, [r4, #{S_CUR}]
    movs r1, #13
    muls r1, r0, r1
    adds r1, #28
    movs r0, #0
    movs r2, #240
    movs r3, #11
    bl xfill
    @ 'WINDOW AT 96 BPM: +-77 MS'
    adr r2, t9z_wat
    movs r0, #10
    movs r1, #84
    bl trtxt
    {mov32('r2', TEMPO)}
    ldrh r5, [r2]
    mov r2, r5
    bl trpnum
    adr r2, t9z_wbpm
    bl trtxt
    mov r6, r0
    mov r0, r5
    bl tolms
    mov r2, r0
    mov r0, r6
    bl trpnum
    adr r2, t9z_ms
    bl ptext
    adr r2, t9z_h4
    b t9s_ht
t9s_no:
    movs r0, #0
t9s_out:
    add sp, #20
    pop {{r4, r5, r6, r7, pc}}
"""

WORDS = f"""
    .align 2
{table('t9words', TRWORDS_BIN)}
{table('t9vlab', VLAB_BIN)}
{table('t9cell', CELLCH.encode() + bytes(CELLCODE))}
{table('t9vel', VEL9)}
{NL.join(table(label, text.encode() + bytes(1)) for label, text in TRSTR)}
    .align 2
"""
