"""Training: the KITS/TRAIN folder and the lesson file parser (docs/lessons.md)."""
from .asm import mov32, udiv
from .stock import BUF, READ, TMAX, TMIN
from .state import (
    MAXBARS, MAXL, MAXR, MAXS, TCMAGIC, T_BEATS, T_BPMHI, T_BPMLO, T_CELLS, T_CNT, T_ELINE, T_ERR, T_GRID, T_LES,
    T_LIST, T_N, T_NAME, T_NBARS, T_NSTEPS, T_SPB, T_TCL, T_TCM, W_GRID)
from .lessondata import (
    CELLCH, E_CELL, E_EMPTY, E_LONG, E_NAME, E_NOLES, E_READ, E_ROWS, E_SYNTAX, E_VALUE, TRDIRB, TRMAXF)

LESSONS = f"""
trrd:
    @ 0.19A: (first cluster, bytes): a file into BUF, 512 bytes at a time -> r0 0 or the read error, r1 the bytes read
    push {{r4, r5, r6, lr}}
    sub sp, #8
    mov r5, r0
    mov r6, r1
    movs r4, #0
t9rd_l:
    movs r0, #0
    cmp r4, r6
    bhs t9rd_out
    add.w r0, r4, #512
    str r0, [sp]
    mov r0, r5
    mov r1, r4
    {mov32('r2', BUF)}
    add r2, r4
    mov.w r3, #512
    bl #{READ:#x}
    cbnz r0, t9rd_out
    add.w r4, r4, #512
    b t9rd_l
t9rd_out:
    mov r1, r4
    add sp, #8
    pop {{r4, r5, r6, pc}}

trscan:
    @ 0.9: the lesson list: the KITS/TRAIN folder (its cluster from the KITS scan, capture) read as a file, up to
    @ TRDIRB bytes; each .TXT file (not deleted, not a folder, label or long-name entry) up to MAXL, sorted by
    @ its 8.3 name, then each one read and checked (trload) for its name and whether it is good. T_ERR = E_NOLES
    @ when there is none. r4 = TR + T_TCM: the folder, then T_LIST at + 8
    push {{r4, r5, r6, r7, lr}}
    bl trget
    mov r4, r0
    adds r4, #{T_TCM}
    movs r5, #0
    ldr r1, [r4]
    {mov32('r2', TCMAGIC)}
    cmp r1, r2
    bne t9c_sorted
    ldr r0, [r4, #{T_TCL - T_TCM}]
    mov.w r1, #{TRDIRB}
    bl trrd
    {mov32('r7', BUF)}
    adds r6, r7, r1
t9c_ent:
    cmp r7, r6
    bhs t9c_sort
    ldrb r0, [r7]
    cbz r0, t9c_sort
    cmp r0, #0xE5
    beq t9c_next
    ldrb r0, [r7, #11]
    tst r0, #0x18
    bne t9c_next
    ldr r0, [r7, #8]
    lsls r0, r0, #8
    {mov32('r1', 0x54585400)}
    cmp r0, r1
    bne t9c_next
    cmp r5, #{MAXL}
    bhs t9c_sort
    lsls r3, r5, #5
    adds r3, r3, r4
    adds r3, #{T_LIST - T_TCM + 16}
    ldr r0, [r7]
    str r0, [r3]
    ldr r0, [r7, #4]
    str r0, [r3, #4]
    ldrh r0, [r7, #0x1a]
    ldrh r1, [r7, #0x14]
    lsls r1, r1, #16
    orrs r0, r1
    str r0, [r3, #8]
    ldr r0, [r7, #0x1c]
    lsls r0, r0, #8
    lsrs r0, r0, #8
    str r0, [r3, #12]
    adds r5, #1
t9c_next:
    adds r7, #32
    b t9c_ent
t9c_sort:
    @ insertion sort by the 8.3 name (bytes 16..23, compared as big-endian words)
    movs r6, #1
t9c_i:
    cmp r6, r5
    bhs t9c_sorted
    mov r7, r6
t9c_j:
    cbz r7, t9c_in
    lsls r0, r7, #5
    adds r0, r0, r4
    adds r0, #{T_LIST - T_TCM}
    mov r1, r0
    subs r1, #32
    ldr r2, [r1, #16]
    rev r2, r2
    ldr r3, [r0, #16]
    rev r3, r3
    cmp r2, r3
    bhi t9c_sw
    bne t9c_in
    ldr r2, [r1, #20]
    rev r2, r2
    ldr r3, [r0, #20]
    rev r3, r3
    cmp r2, r3
    bls t9c_in
t9c_sw:
    movs r2, #0
t9c_w:
    ldr r3, [r0, r2]
    ldr.w ip, [r1, r2]
    str.w ip, [r0, r2]
    str r3, [r1, r2]
    adds r2, #4
    cmp r2, #32
    blo t9c_w
    subs r7, #1
    b t9c_j
t9c_in:
    adds r6, #1
    b t9c_i
t9c_sorted:
    strb r5, [r4, #{T_N - T_TCM}]
    @ each lesson read: its name (NAME= or the file name) and a bad mark
    mov r7, r4
    adds r7, #{T_LIST - T_TCM}
    movs r6, #0
t9c_nm:
    cmp r6, r5
    bhs t9c_done
    mov r0, r6
    bl trload
    cbz r0, t9c_ok
    movs r0, #1
t9c_ok:
    strb r0, [r7, #31]
    mov r1, r4
    subs r1, #{T_TCM - T_NAME}
    movs r2, #0
t9c_cp:
    ldr r3, [r1, r2]
    str r3, [r7, r2]
    adds r2, #4
    cmp r2, #16
    blo t9c_cp
    adds r7, #32
    adds r6, #1
    b t9c_nm
t9c_done:
    subs r4, #{T_TCM}
    movs r0, #0xFF
    strb.w r0, [r4, #{T_LES}]
    movs r0, #0
    strh r0, [r4, #{T_ELINE}]
    cbnz r5, t9c_les
    movs r0, #{E_NOLES}
t9c_les:
    strb r0, [r4, #{T_ERR}]
    pop {{r4, r5, r6, r7, pc}}
trsp:
    @ 0.9: r7 past spaces and tabs (r0 the next character)
    ldrb r0, [r7]
    cmp r0, #0x20
    beq t9sp_1
    cmp r0, #9
    bne t9sp_out
t9sp_1:
    adds r7, #1
    b trsp
t9sp_out:
    bx lr

trtok:
    @ 0.9: r7 -> r0 the word of up to 4 letters and digits there, letters upper case, packed little-endian; a longer
    @ one is -1, none 0. r7 past it; r1..r3 kept
    push {{r1, r2, r3, lr}}
    movs r0, #0
    movs r1, #0
t9tk_l:
    ldrb r2, [r7]
    sub.w r3, r2, #0x30
    cmp r3, #10
    blo t9tk_ok
    bic r2, r2, #0x20
    sub.w r3, r2, #0x41
    cmp r3, #26
    bhs t9tk_out
t9tk_ok:
    adds r7, #1
    cmp r1, #32
    bhs t9tk_bad
    lsls r2, r1
    orrs r0, r2
    adds r1, #8
    b t9tk_l
t9tk_bad:
    mov.w r0, #-1
    b t9tk_l
t9tk_out:
    pop {{r1, r2, r3, pc}}

trnum:
    @ 0.9: r7 -> r0 the decimal number there, r1 its digits; r7 past it
    push {{r2, r3, lr}}
    movs r0, #0
    movs r1, #0
    movs r3, #10
t9nm_l:
    ldrb r2, [r7]
    subs r2, #0x30
    cmp r2, #10
    bhs t9nm_out
    mla r0, r0, r3, r2
    adds r1, #1
    adds r7, #1
    b t9nm_l
t9nm_out:
    pop {{r2, r3, pc}}

trload:
    @ 0.9: (lesson index) -> r0 0, or the error (T_ERR, its line T_ELINE). Reads the file into BUF (at most TRMAXF - 1
    @ bytes) and parses it (docs/lessons.md): header lines KEY=VALUE (NAME, BPM, SIG, GRID, more than one per line),
    @ rows ROLE: cells (a role again goes on where it ended), '#' comments; then the checks. T_LES = index when good
    @ 0.19A: r4 = TR + T_NAME, r5 the line, r6 the word or role, r7 the text; the index at [sp]
    push {{r0, r4, r5, r6, r7, lr}}
    mov r5, r0
    bl trget
    movs r1, #0xFF
    strb.w r1, [r0, #{T_LES}]
    add.w r7, r0, r5, lsl #5
    adds r7, #{T_LIST}
    mov r4, r0
    adds r4, #{T_NAME}
    movs r5, #0
    ldr r6, [r7, #28]
    lsls r6, r6, #8
    lsrs r6, r6, #8
    movw r0, #{TRMAXF - 1}
    cmp r6, r0
    bls t9l_sz
    mov r6, r0
t9l_sz:
    ldr r0, [r7, #24]
    mov r1, r6
    bl trrd
    cbz r0, t9l_rok
    movs r0, #{E_READ}
    b t9l_err
t9l_rok:
    {mov32('r1', BUF)}
    strb r0, [r1, r6]
    @ defaults: the file name, 60 BPM, 4/4, 16 steps a bar; no cells
    movs r2, #0
t9l_fn:
    adds r3, r7, r2
    ldrb r3, [r3, #16]
    cmp r3, #0x20
    beq t9l_fne
    strb r3, [r4, r2]
    adds r2, #1
    cmp r2, #8
    blo t9l_fn
t9l_fne:
    strb r0, [r4, r2]
    mov r7, r1
    movs r1, #60
    strh r1, [r4, #{T_BPMLO - T_NAME}]
    strh r0, [r4, #{T_BPMHI - T_NAME}]
    movs r1, #4
    strb r1, [r4, #{T_BEATS - T_NAME}]
    movs r1, #16
    strb r1, [r4, #{T_GRID - T_NAME}]
    mov r1, r4
    adds r1, #{T_CNT - T_NAME}
    str r0, [r1]
    str r0, [r1, #4]
    str r0, [r1, #8]
    add.w r1, r4, #{T_CELLS - T_NAME}
    mov.w r2, #{MAXR * MAXS}
t9l_cz:
    subs r2, #4
    str r0, [r1, r2]
    bne t9l_cz
    movs r5, #1
t9l_line:
    bl trsp
    cmp r0, #0
    beq t9l_end
    cmp r0, #13
    beq t9l_eol
    cmp r0, #10
    beq t9l_eol
    cmp r0, #0x23
    beq t9l_skip
t9l_kv:
    bl trtok
    mov r6, r0
    bl trsp
    cbz r6, t9l_syn
    cmp r0, #0x3D
    beq t9l_key
    cmp r0, #0x3A
    beq t9l_row
t9l_syn:
    movs r0, #{E_SYNTAX}
    b t9l_err
t9l_key:
    adds r7, #1
    bl trfind
    cmp r0, #{MAXR}
    beq t9l_name
    cmp r0, #{MAXR + 1}
    beq t9l_bpm
    cmp r0, #{MAXR + 2}
    beq t9l_sig
    cmp r0, #{MAXR + 3}
    beq t9l_grid
t9l_bad:
    movs r0, #{E_NAME}
    b t9l_err
t9l_name:
    bl trsp
    movs r2, #0
    movs r3, #0
t9l_nc:
    ldrb r0, [r7]
    cmp r0, #0x20
    blo t9l_ne
    adds r7, #1
    cmp r2, #15
    bhs t9l_nc
    strb r0, [r4, r2]
    adds r2, #1
    cmp r0, #0x20
    beq t9l_nc
    mov r3, r2
    b t9l_nc
t9l_ne:
    movs r0, #0
    strb r0, [r4, r3]
    b t9l_skip
t9l_bpm:
    bl trnum
    cbz r1, t9l_val
    strh r0, [r4, #{T_BPMLO - T_NAME}]
    ldrb r0, [r7]
    cmp r0, #0x2D
    bne t9l_more
    adds r7, #1
    bl trnum
    cbz r1, t9l_val
    strh r0, [r4, #{T_BPMHI - T_NAME}]
    b t9l_more
t9l_sig:
    bl trnum
    strb r0, [r4, #{T_BEATS - T_NAME}]
    ldrb r0, [r7]
    cmp r0, #0x2F
    bne t9l_val
    adds r7, #1
    bl trnum
    cmp r0, #4
    bne t9l_val
    b t9l_more
t9l_grid:
    bl trnum
    cbz r1, t9l_val
    strb r0, [r4, #{T_GRID - T_NAME}]
t9l_more:
    bl trsp
    cmp r0, #0x20
    bhs t9l_kv
    b t9l_line
t9l_val:
    movs r0, #{E_VALUE}
    b t9l_err
t9l_row:
    adds r7, #1
    bl trfind
    cmp r0, #{MAXR}
    bhs t9l_bad
    mov r6, r0
t9l_cell:
    ldrb r0, [r7]
    cmp r0, #0x20
    beq t9l_csp
    cmp r0, #9
    beq t9l_csp
    cmp r0, #0x7C
    beq t9l_csp
    cmp r0, #0x20
    blo t9l_line
    adr r2, t9cell
    movs r1, #0
t9l_cf:
    ldrb r3, [r2, r1]
    cmp r3, r0
    beq t9l_cok
    adds r1, #1
    cmp r1, #{len(CELLCH)}
    blo t9l_cf
t9l_cbad:
    movs r0, #{E_CELL}
    b t9l_err
t9l_cok:
    cmp r6, #7
    beq t9l_chh
    cmp r1, #5
    bhs t9l_cbad
t9l_chh:
    add r2, r1
    ldrb r3, [r2, #{len(CELLCH)}]
    mov r2, r4
    adds r2, #{T_CNT - T_NAME}
    ldrb r1, [r2, r6]
    cmp r1, #{MAXS}
    bhs t9l_long
    lsls r0, r6, #7
    adds r0, r0, r1
    add r0, r4
    strb.w r3, [r0, #{T_CELLS - T_NAME}]
    adds r1, #1
    strb r1, [r2, r6]
t9l_csp:
    adds r7, #1
    b t9l_cell
t9l_skip:
    ldrb r0, [r7]
    cmp r0, #0
    beq t9l_end
    cmp r0, #10
    beq t9l_eol
    adds r7, #1
    b t9l_skip
t9l_eol:
    ldrb r0, [r7]
    cmp r0, #0
    beq t9l_end
    adds r7, #1
    cmp r0, #10
    bne t9l_line
    adds r5, #1
    b t9l_line
t9l_long:
    movs r0, #{E_LONG}
    b t9l_err
t9l_end:
    @ the checks: SIG 1..9 beats, GRID 1..32 a multiple of them; BPM 30..280, the goal (0: none) not below the start;
    @ every row the same length, whole bars, at most MAXBARS
    movs r5, #0
    ldrb r0, [r4, #{T_BEATS - T_NAME}]
    subs r1, r0, #1
    cmp r1, #9
    bhs t9l_val
    ldrb r1, [r4, #{T_GRID - T_NAME}]
    subs r2, r1, #1
    cmp r2, #32
    bhs t9l_val
    {udiv('r2', 'r1', 'r0')}
    mls r3, r2, r0, r1
    cmp r3, #0
    bne t9l_val
    strb r2, [r4, #{T_SPB - T_NAME}]
    ldrh r0, [r4, #{T_BPMLO - T_NAME}]
    subs r2, r0, #{TMIN}
    cmp r2, #{TMAX - TMIN + 1}
    bhs t9l_val
    ldrh r2, [r4, #{T_BPMHI - T_NAME}]
    cbnz r2, t9l_goal
    mov r2, r0
t9l_goal:
    cmp r2, r0
    blo t9l_val
    cmp r2, #{TMAX}
    bhi t9l_val
    strh r2, [r4, #{T_BPMHI - T_NAME}]
    mov r2, r4
    adds r2, #{T_CNT - T_NAME}
    movs r3, #0
    movs r0, #0
t9l_rl:
    ldrb r6, [r2, r3]
    cbz r6, t9l_rn
    cbnz r0, t9l_rc
    mov r0, r6
t9l_rc:
    cmp r0, r6
    bne t9l_rows
t9l_rn:
    adds r3, #1
    cmp r3, #{MAXR}
    blo t9l_rl
    cbnz r0, t9l_have
    movs r0, #{E_EMPTY}
    b t9l_err
t9l_have:
    {udiv('r2', 'r0', 'r1')}
    mls r3, r2, r1, r0
    cbnz r3, t9l_rows
    cmp r2, #{MAXBARS}
    bhi t9l_long
    strb r0, [r4, #{T_NSTEPS - T_NAME}]
    strb r2, [r4, #{T_NBARS - T_NAME}]
    @ 0.17: the lesson's own GRID, for trnotes (the notes each bar expects: trexp at the bar's end; 0.9 to 0.16
    @ counted them here into T_BEXP)
    strb.w r1, [r4, #{W_GRID - T_NAME}]
    ldr r0, [sp]
    strb r0, [r4, #{T_LES - T_NAME}]
    movs r0, #0
    b t9l_err
t9l_rows:
    movs r0, #{E_ROWS}
t9l_err:
    subs r4, #{T_NAME}
    strb r0, [r4, #{T_ERR}]
    strh r5, [r4, #{T_ELINE}]
    pop {{r1, r4, r5, r6, r7, pc}}

trfind:
    @ 0.9: (word r6) -> r0 its index in t9words (roles 0..11, then NAME BPM SIG GRID), 16 when none. r1, r2 change
    adr r1, t9words
    movs r0, #0
t9f_l:
    ldm r1!, {{r2}}
    cmp r2, r6
    beq t9f_out
    adds r0, #1
    cmp r0, #16
    blo t9f_l
t9f_out:
    bx lr
"""
