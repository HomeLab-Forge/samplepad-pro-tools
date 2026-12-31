"""The play view: when it must be drawn again, and its tiles."""
from .asm import mov32, table, text32, udiv
from .stock import FB, HHTHR, KITP, METRO, NIN, SENS, TEMPO
from .state import EXM, EXTV, HHMODE, MBEAT, RIMV, SBON, S_NOTES, TR, T_MODE, VC, VS, VS2
from .layout import (
    BY, CH, CW, EZ, EZY, GRIDLINES, GY, ICON13_X, ICON13_Y, KAL, KAR, KAY, KBAR, KH, KX, KY, L1, L2, N13, PBAR, PDR,
    PDW, PDX, border_segments)
from .icons import CIRCLES, I13C, I13USED, ICONS_BIN

BORDERS_BIN = b''.join(bytes(0xFF if c == 'k' else c for c in (a, b)) + bytes((x, y, w, h)) for a, b, x, y, w, h in border_segments())
GRIDLINES_BIN = b''.join(bytes(r) for r in GRIDLINES)
HWORDS = ('OPEN', 'HALF', 'CLOSED')   # the pedal's state
PDSTR_BIN = b'Hi-Hat Pedal\0Kick Pedal\0' + b''.join(w.encode().ljust(5, b'\0') for w in HWORDS) + b'\0'
PDSTR_BIN += bytes(len(PDSTR_BIN) % 2)

# what vsig reads by address: (address, 1 a halfword or 0 a byte): the pedal's rest and thresholds, the tempo, the metronome, the
# beat of the last beat click, S+, the velocity curve, the rim's velocity and the Ext 1 zones
VSIGTAB = [(VS2 + 62, 0), (HHTHR, 1), (TEMPO, 1), (METRO, 0), (MBEAT, 0), (SBON, 0), (TR + VC, 0), (TR + RIMV, 0), (TR + EXM, 0)]

HIT_VALUES = f"""
bpmof:
    @ (group) -> r0 the value its first line shows on the right (0.4A: a count and surplus as stored; a mean interval becomes
    @ 120000 / mean BPM, 0 outside 30..300), r1 its flags (bit 0 clear: show '0')
    @ 0.19: a pad showing a chick: the chick's (its velocity, or the offset with flag 4)
    cmp r0, #8
    bhs bo_own
    push {{r0, lr}}
    mov r1, r0
    bl chget
    ldrb r2, [r0, #5]
    lsrs r2, r1
    lsls r2, r2, #31
    beq bo_no
    ldrb r1, [r0, #4]
    ldrh r0, [r0]
    add sp, #4
    pop {{pc}}
bo_no:
    pop.w {{r0, lr}}
bo_own:
    {mov32('r2', VS2)}
    add.w r3, r2, #44
    ldrb r1, [r3, r0]
    tst r1, #1
    beq bo_none
    adds r2, #22
    tst r1, #4
    beq bo_bpm
    ldrh.w r0, [r2, r0, lsl #1]
    bx lr
bo_bpm:
    ldrh.w r0, [r2, r0, lsl #1]
    cbz r0, bo_none
    {mov32('r2', 120000)}
    {udiv('r0', 'r2', 'r0')}
    cmp r0, #30
    blo bo_none
    movw r2, #300
    cmp r0, r2
    bhi bo_none
    bx lr
bo_none:
    movs r0, #0
    movs r1, #0
    bx lr

pvel:
    @ 0.12A: (value 0..999, right x, y) the number right-aligned as pbpm draws it
    push {{r2, r3, r4, r5, r6, lr}}
    mov r5, r1
    mov r6, r2
    mov r1, sp
    b pb_num
pbpm:
    @ (group, right x, y): its hit tempo (or, 0.4A, its count and surplus) right-aligned to the right x; '0' when it has
    @ none (0.3P). 0.19A: the text goes over the pushed r2 and r3; r1 its end
    push {{r2, r3, r4, r5, r6, lr}}
    mov r5, r1
    mov r6, r2
    mov r4, r0
    bl bpmof
    lsls r1, r1, #29
    mov r1, sp
    bpl pb_num
    @ 0.4A: the count and the surplus: '2& +6', '1 -3', '3e +41', '4a 0'. 0.19: a pad's the signed surplus alone, '+6',
    @ '-3', '+0' (its title has a prefix now; the count stays in the value and the stream)
    lsrs r2, r0, #10
    sbfx r0, r0, #0, #10
    cmp r4, #8
    blo pb_sg
    and r3, r2, #3
    lsrs r2, r2, #2
    adds r2, #0x31
    strb r2, [r1], #1
    cbz r3, pb_sp
    lsls r3, r3, #3
    {mov32('r2', 0x61266500)}
    lsrs r2, r3
    strb r2, [r1], #1
pb_sp:
    movs r2, #0x20
    strb r2, [r1], #1
    cbz r0, pb_num
pb_sg:
    movs r2, #0x2b
    cmp r0, #0
    itt lt
    movlt r2, #0x2d
    rsblt r0, r0, #0
    strb r2, [r1], #1
pb_num:
    bl trdec
    movs r1, #0
    strb r1, [r0]
    mov r2, sp
    bl pwid
    subs r0, r5, r0
    adds r0, #1
    mov r1, r6
    bl ptext
    pop {{r2, r3, r4, r5, r6, pc}}
"""

CHANGES = f"""
vsig:
    @ -> r0 a signature of all the play view shows: vdraw draws again when it changes. 0.19A: the bytes and halfwords that
    @ have only an address each come from a table (VSIGTAB); the signature is 0.19's, value for value
    push {{r4, r5, lr}}
    bl trget
    {mov32('r0', VS)}
    ldr r4, [r0, #8]
    ldr r1, [r0, #12]
    eor.w r4, r4, r1, ror #11
    ldr r1, [r0, #40]
    eor.w r4, r4, r1, ror #7
    ldr r1, [r0, #44]
    eor.w r4, r4, r1, ror #13
    adds r0, #33
    bl vs_h1
    bl hhptr
    bl vs_h1
    {mov32('r2', HHMODE)}
    ldrb r1, [r2]
    tst r1, #0x1F
    it ne
    movne r1, #1
    add.w r4, r1, r4, ror #27
    adr r5, dat_vstab
vs_t:
    ldr r1, [r5], #4
    cbz r1, vs_td
    lsrs r1, r1, #1
    ite hs
    ldrhhs r1, [r1]
    ldrblo r1, [r1]
    add.w r4, r1, r4, ror #27
    b vs_t
vs_td:
    bl lklocked
    add.w r4, r0, r4, ror #27
    bl pmon
    add.w r4, r0, r4, ror #27
    {mov32('r0', SENS)}
    movs r3, #8
    bl vs_h
    {mov32('r0', KITP)}
    ldr r0, [r0]
    eors r4, r0
    cbz r0, vs_fb
    movw r3, #0x7ec4
    ldrb r1, [r0, r3]
    add.w r4, r1, r4, ror #27
    subs r3, #1
    ldrb r1, [r0, r3]
    add.w r4, r1, r4, ror #27
vs_fb:
    movs r5, #0
vs_name:
    mov r0, r5
    bl sname
    cbz r0, vs_nnext
    movs r3, #9
    bl vs_h
vs_nnext:
    mov r0, r5
    bl lstate
    lsrs r0, r0, #2
    add.w r0, r0, r1, lsl #8
    add.w r4, r0, r4, ror #27
    adds r5, #1
    cmp r5, #{NIN}
    blo vs_name
    bl kitprog
    add.w r4, r0, r4, ror #27
    @ 0.3T: the progress dots, and while the kit loads the waiting dot's step
    bl ldots
    add.w r4, r0, r4, ror #27
    bl kloading
    cbz r0, vs_nw
    bl wphase
    add.w r4, r0, r4, ror #27
vs_nw:
    movs r5, #0
vs_bpm:
    mov r0, r5
    bl bpmof
    add.w r4, r0, r4, ror #27
    add.w r4, r1, r4, ror #27
    adds r5, #1
    cmp r5, #11
    blo vs_bpm
    {mov32('r2', FB)}
    movw r3, #900
vs_loop:
    ldr r1, [r2], #4
    eor.w r4, r1, r4, ror #29
    subs r3, #1
    bne vs_loop
    mov r0, r4
    pop {{r4, r5, pc}}
vs_h1:
    movs r3, #1
vs_h:
    @ (r0 bytes, r3 how many, 1..) into the signature r4. r0, r1, r3 change
    ldrb r1, [r0], #1
    add.w r4, r1, r4, ror #27
    subs r3, #1
    bne vs_h
    bx lr
    .align 2
dat_vstab:
{''.join(f'    .word {a << 1 | h:#x}' + chr(10) for a, h in VSIGTAB)}    .word 0
end_of_dat_vstab:

vborders:
    @ the segments of borders (border_seg): each is inverted when both its cells are (a flag-2 group, or the kit
    @ cell, 0xFF, whenever a kit is there)
    push {{r5, r6, r7, lr}}
    {mov32('r5', KITP)}
    ldr r5, [r5]
    adr r6, borders
    movs r7, #{len(BORDERS_BIN) // 6}
vb_l:
    ldrb r0, [r6]
    bl vbcell
    cbz r0, vb_n
    ldrb r0, [r6, #1]
    bl vbcell
    cbz r0, vb_n
    ldrb r0, [r6, #2]
    ldrb r1, [r6, #3]
    ldrb r2, [r6, #4]
    ldrb r3, [r6, #5]
    bl xfill
vb_n:
    adds r6, #6
    subs r7, #1
    bne vb_l
    pop {{r5, r6, r7, pc}}
vbcell:
    @ (cell) -> r0 non-zero when it is inverted (r5 = the kit). 0.16: a group's flag through oot; 0.19: as shown (pflag)
    cmp r0, #0xFF
    beq vbc_kit
    push {{lr}}
    bl pflag
    bl oot
    pop {{pc}}
vbc_kit:
    mov r0, r5
    bx lr

oot:
    @ 0.16: (a group's hit flags) -> r0 its out-of-time flag (2) for the screen: 0 while a lesson runs (training
    @ mode 4), so no cell or strip is inverted for a hit off the beat there (the scorer counts it; the metrics and
    @ the hit stream still read the flag itself). Only r0 changes
    push {{r1, lr}}
    and r1, r0, #2
    bl trget
    ldrb r0, [r0, #{T_MODE}]
    cmp r0, #4
    ite eq
    moveq r0, #0
    movne r0, r1
    pop {{r1, pc}}
"""

EXT1_ZONES = f"""
e1dual:
    @ 0.18: (0 for Ext 1 once loaded: tile number | loading) -> r0 non-zero when Ext 1 is a dual-zone input, its rim (input 9)
    @ playing a sample as rolep reads it (a name; for a card input a layer present), else 0
    push {{lr}}
    cbnz r0, ed_0
    movs r0, #9
    bl sname
    cbz r0, ed_out
    ldrb r0, [r0]
    cbz r0, ed_out
    movs r0, #9
    bl inrec
    ldrb r2, [r0, #0xd]
    cbz r2, ed_out
    movs r0, #9
    bl lweight
    pop {{pc}}
ed_0:
    movs r0, #0
ed_out:
    pop {{pc}}

e1zones:
    @ 0.18: a dual-zone Ext 1's line 2 (the user's design): 'H' and 'R' at EZ[0] + 1 and EZ[1] + 1, each in an
    @ inverted box (x - 1 .. x + 6, rows EZY .. EZY + 8) when that zone was hit last (TR + EXM; a rimshot both); two
    @ bars EZ[2] .. EZ[3], each 4 rows outlined with a 2-row fill, 1 row apart: the head's (VS + 40) at rows EZY ..
    @ EZY + 3, the rim's (TR + RIMV) at EZY + 5 .. EZY + 8, (v x inside width) / 127 from the left
    push {{r4, r5, r6, r7, lr}}
    bl trget
    mov r6, r0
    ldrb.w r4, [r6, #{EXM}]
    movs r7, #{EZ[0] + 1}
ez_l:
    @ the zone at x r7: dat_ezhr + 1 'H', + 3 'R'
    adr r2, dat_ezhr
    lsrs r3, r7, #2
    add r2, r3
    mov r0, r7
    movs r1, #{L2}
    bl ptext
    lsrs r4, r4, #1
    bcc ez_n
    subs r0, r7, #2
    movs r1, #{EZY}
    movs r2, #8
    movs r3, #9
    bl xfill
ez_n:
    adds r7, #{EZ[1] - EZ[0]}
    cmp r7, #{EZ[1] + 1}
    bls ez_l
    {mov32('r0', VS + 40)}
    ldrb r4, [r0]
    movs r5, #{EZY}
    ldrb.w r7, [r6, #{RIMV}]
ez_b:
    movs r0, #{EZ[2]}
    mov r1, r5
    movs r2, #{EZ[3] - EZ[2] + 1}
    movs r3, #4
    bl frame
    subs r2, #2
    muls r2, r4
    movs r3, #127
    {udiv('r2', 'r2', 'r3')}
    adds r0, #1
    adds r1, #1
    movs r3, #2
    bl fill
    mov r4, r7
    adds r5, #5
    cmp r5, #{EZY + 10}
    blo ez_b
    pop {{r4, r5, r6, r7, pc}}
    .align 2
dat_ezhr:
    .byte 0, {ord('H')}, 0, {ord('R')}, 0, 0
end_of_dat_ezhr:
"""

LINES = f"""
{table('borders', BORDERS_BIN)}
    .ascii "GRDL"
{table('gridlines', GRIDLINES_BIN)}
    .align 1
"""

PEDAL_TILE = f"""
pdtile:
    @ 0.19: (x0: 0 the hi-hat's tile, 120 the kick's; bar width): the bar's outline and its fill, 'Hi-Hat Pedal' / 'Kick Pedal'
    push {{r4, lr}}
    mov r4, r1
    adds r0, #{PDX - 1}
    movs r1, #{BY + L2}
    movs r2, #{PDW + 2}
    movs r3, #6
    bl frame
    adds r0, #1
    adds r1, #1
    mov r2, r4
    movs r3, #4
    bl fill
    subs r0, #1
    adr r2, pdstr
    cmp r0, #{PDX - 1}
    beq ph_t
    adds r2, #13
ph_t:
    movs r1, #{BY + L1}
    bl ptext
    pop {{r4, pc}}

pdmark:
    @ 0.19: (fill width m): the bar's mark where the pedal's state changes: 2 px wide, 2 px past the bar above and below, a
    @ clear column either side of it inside the bar, so it shows on the fill as well
    push {{lr}}
    adds r0, #{PDX - 1}
    movs r1, #{BY + L2 + 1}
    movs r2, #4
    movs r3, #4
    bl fill
    bl xfill
    adds r0, #1
    movs r1, #{BY + L2 - 2}
    movs r2, #2
    movs r3, #10
    bl fill
    pop {{pc}}

pdword:
    @ 0.19: (state 0 open, 1 half, 2 closed; non-zero: inverted) its word right-aligned to x {PDR}
    push {{r1, r4, lr}}
    add.w r0, r0, r0, lsl #2
    adr r2, pdstr
    adds r2, #24
    add r2, r0
    bl pwid
    mov r4, r0
    rsb r0, r4, #{PDR + 1}
    movs r1, #{BY + L1}
    bl ptext
    ldr r0, [sp]
    cbz r0, pw_out
    rsb r0, r4, #{PDR - 1}
    subs r1, #1
    adds r2, r4, #4
    movs r3, #9
    bl xfill
pw_out:
    pop {{r1, r4, pc}}

{table('pdstr', PDSTR_BIN)}
    .align 1
"""

GRID = f"""
vgrid:
    push {{r4, r5, r6, r7, lr}}
    sub sp, #20
    adr r4, gridlines
    movs r5, #{len(GRIDLINES)}
vg_gl:
    ldrb r0, [r4]
    ldrb r1, [r4, #1]
    ldrb r2, [r4, #2]
    ldrb r3, [r4, #3]
    bl fill
    adds r4, #4
    subs r5, #1
    bne vg_gl
    @ Ext1, Ext2 (0.15A: one loop): r4 = g (0 Ext1, 1 Ext2), r5 = x0 (0, 160), r6 = the first input (8, 10),
    @ its inputs 2 - g
    movs r4, #0
vg_ext:
    movs r5, #160
    muls r5, r4, r5
    lsls r6, r4, #1
    adds r6, #8
    @ 0.3S: the same two lines loading or loaded: r7 = the bar (the group's load progress while any of it is
    @ still to load, else the velocity), sp + 16: non-zero while loading
    mov r0, r6
    rsb r1, r4, #2
    {mov32('r2', VS + 40)}
    ldrb r2, [r2, r4]
    movs r3, #{PBAR}
    bl sidelvl
    mov r7, r0
    str r1, [sp, #16]
    @ line 1: 'E1' / 'E2' and the role (title; Ext 1's is its head's, whichever zone was hit), right-aligned the last
    @ velocity (0.12A; 0.3S: while loading 'A...' / 'B...' / '...'); line 2 (0.12, no 'V:'): the bar, the velocity or
    @ while loading the group's progress, then free play's verdict
    cbnz r1, vg_el
    {mov32('r0', TR + EXTV)}
    ldrb r0, [r0, r4]
    add.w r1, r5, #77
    movs r2, #{L1}
    bl pvel
    b vg_er
vg_el:
    mov r0, r6
    rsb r1, r4, #2
    add.w r2, r5, #77
    movs r3, #{L1}
    bl ldfld
vg_er:
    mov r0, r6
    adds r1, r5, #3
    movs r2, #{L1}
    bl title
    @ 0.18: a dual-zone Ext 1: the H / R markers and the split bar (e1zones), free play's verdict over the bar
    ldr r0, [sp, #16]
    orrs r0, r4
    bl e1dual
    cbz r0, vg_e1b
    bl e1zones
    movs r1, #{EZ[2] + 2}
    b vg_evd
vg_e1b:
    adds r0, r5, #3
    movs r1, #{L2}
    mov r2, r7
    movs r3, #{PBAR + 4}
    bl tbar
    adds r1, r5, #5
vg_evd:
    @ 0.9A: free play's verdict (trvtxt), over the bar's left end
    add.w r0, r4, #8
    movs r2, #{L2}
    bl trvtxt
    @ 0.9: out of time, or a training hit due (trflash): the tile inverted, 79 wide (Ext2: 78, the right border)
    mov r0, r4
    bl trflash
    cbz r0, vg_enf
    adds r0, r5, #1
    movs r1, #1
    rsb r2, r4, #79
    movs r3, #{CH - 1}
    bl xfill
vg_enf:
    adds r4, #1
    cmp r4, #2
    blo vg_ext
    @ Kick (0.19): 'Kick Pedal', the hit tempo (metronome on: the count and offset) or while loading the load field,
    @ the bar: the last velocity, or the load progress; free play's verdict over its left end; inverted by trflash
    movs r0, #11
    movs r1, #1
    {mov32('r2', VS + 40)}
    ldrb r2, [r2, #2]
    movs r3, #{PDW}
    bl sidelvl
    mov r4, r0
    cbnz r1, vg_kl
    movs r0, #10
    movs r1, #{120 + PDR}
    movs r2, #{BY + L1}
    bl pbpm
    b vg_kb
vg_kl:
    movs r0, #11
    movs r1, #1
    movs r2, #{120 + PDR}
    movs r3, #{BY + L1}
    bl ldfld
vg_kb:
    movs r0, #120
    mov r1, r4
    bl pdtile
    movs r0, #10
    movs r1, #125
    movs r2, #{BY + L2}
    bl trvtxt
    movs r0, #2
    bl trflash
    cbz r0, vg_knf
    movs r0, #121
    movs r1, #{BY + 1}
    movs r2, #118
    movs r3, #{CH - 1}
    bl xfill
vg_knf:
    @ the hi-hat pedal (0.19): 'Hi-Hat Pedal', the stock's state in a word (what a hat hit plays), the bar filled as far as
    @ the pedal is pressed (pfill) and, on VARIABLE, a mark (pdmark) at each raw threshold the stock switches at:
    @ HHTHR + 0 (open / half), + 1 (half / closed). The marks are kept in the bar (r5, r6; r5 = 0: none) and the fill (r4) on the
    @ state's side of them, so the word, the fill and the marks agree whatever the calibration. While loading the load field and bar
    movs r5, #0
    movs r0, #12
    movs r1, #5
    movs r2, #0
    movs r3, #{PDW}
    bl sidelvl
    mov r4, r0
    cbz r1, vg_hs
    movs r0, #12
    movs r1, #5
    movs r2, #{PDR}
    movs r3, #{BY + L1}
    bl ldfld
    b vg_hb
vg_hs:
    bl hhptr
    ldrb r7, [r0]
    @ 0.9: the hi-hat state a training note needs: its word, inverted, half of the time (trhh)
    bl trhh
    movs r1, #1
    cmp r0, #3
    itt hs
    movhs r0, r7
    movhs r1, #0
    bl pdword
    {mov32('r0', HHMODE)}
    ldrb r0, [r0]
    lsls r0, r0, #27
    bne vg_hv
    @ SWITCH: open or closed only: the bar empty (r4 is 0) or full, no marks (the thresholds are not used)
    cbz r7, vg_hb
    movs r4, #{PDW}
    b vg_hb
vg_hv:
    {mov32('r4', HHTHR)}
    ldrb r0, [r4]
    bl pfill
    cmp r0, #2
    it lo
    movlo r0, #2
    cmp r0, #{PDW - 14}
    it hi
    movhi r0, #{PDW - 14}
    mov r5, r0
    ldrb r0, [r4, #1]
    bl pfill
    add.w r6, r5, #8
    cmp r0, #{PDW - 6}
    it hi
    movhi r0, #{PDW - 6}
    cmp r0, r6
    it hi
    movhi r6, r0
    {mov32('r0', VS + 33)}
    ldrb r0, [r0]
    bl pfill
    mov r4, r0
    @ r1 .. r2: the widths the state allows
    movs r1, #0
    subs r2, r5, #1
    cbz r7, vg_hc
    adds r1, r5, #4
    subs r2, r6, #1
    cmp r7, #1
    beq vg_hc
    adds r1, r6, #4
    movs r2, #{PDW}
vg_hc:
    cmp r4, r1
    it lo
    movlo r4, r1
    cmp r4, r2
    it hi
    movhi r4, r2
vg_hb:
    movs r0, #0
    mov r1, r4
    bl pdtile
    cbz r5, vg_hz
    mov r0, r5
    bl pdmark
    mov r0, r6
    bl pdmark
vg_hz:
    movs r4, #0
vg_pad:
    @ cell: pad 1 top left, the kit in the middle of the top row, pads 2..8 after it
    movs r0, r4
    it ne
    addne r0, #1
    movs r1, #3
    {udiv('r2', 'r0', 'r1')}
    mls r3, r2, r1, r0
    movs r5, #{CW}
    muls r5, r3
    movs r6, #{CH}
    muls r6, r2
    adds r6, #{GY}
    @ 0.3S: one layout loading or loaded. r7 = the bar's width: lstate's while loading, else the velocity's; the
    @ right field is the hit tempo, or while loading 'A...' / 'B...' (the loader on it) / '...' (waiting)
    mov r0, r4
    bl lstate
    mov r7, r0
    adds r0, #1
    mov r0, r4
    beq vg_norm
    movs r1, #1
    add.w r2, r5, #77
    adds r3, r6, #{L1}
    bl ldfld
    b vg_role
vg_norm:
    @ the hit tempo (metronome on: the offset) right-aligned to x + 77 on the first line, the bar on the second
    add.w r1, r5, #77
    adds r2, r6, #{L1}
    bl pbpm
    {mov32('r0', VS + 8)}
    ldrb r7, [r0, r4]
    movs r0, #{PBAR}
    muls r7, r0
    movs r0, #127
    {udiv('r7', 'r7', 'r0')}
    cmp r7, #{PBAR}
    it hi
    movhi r7, #{PBAR}
vg_role:
    @ 0.19: 'P1 ' .. 'P8 ' and the role (title), the same whatever was hit
    mov r0, r4
    adds r1, r5, #3
    adds r2, r6, #{L1}
    bl title
    @ 0.12: no 'V:', the bar across the tile
    adds r0, r5, #3
    add.w r1, r6, #{L2}
    mov r2, r7
    movs r3, #{PBAR + 4}
    bl tbar
    @ 0.9A: free play's verdict (trvtxt), over the bar's left end
    mov r0, r4
    adds r1, r5, #5
    add.w r2, r6, #{L2}
    bl trvtxt
    @ 0.3P: a hit out of time inverts the cell for FLASH ticks (0.16: not while a lesson runs, oot)
    mov r0, r4
    bl vbcell
    cbz r0, vg_nofl
    adds r0, r5, #1
    adds r1, r6, #1
    movs r2, #79
    cmp r5, #160
    it hs
    movhs r2, #78
    movs r3, #{CH - 1}
    bl xfill
vg_nofl:
    adds r4, #1
    cmp r4, #8
    blo vg_pad
    @ the kit tile (0.12: two rows tall), five lines: at KY + 3 the number (with the Left / Right arrows once loaded),
    @ at 11 the name, at 20 the stat line ('120 BPM' while the metronome is on, a lesson's bar result right-aligned,
    @ or (0.3S) the kit-wide load bar while the kit loads), at 29 a circle per beat of the bar, at 39 the four icons
    bl kitprog
    mov r5, r0
    {mov32('r0', KITP)}
    ldr r7, [r0]
    cmp r7, #0
    beq vg_out
    @ r6 the kit's name: a card kit's at + 0x7EC6, a built-in's from its settings
    movw r1, #0x7ec3
    ldrb r0, [r7, r1]
    adds r1, #3
    adds r6, r7, r1
    cbnz r0, vg_nm
    ldr r6, [r7]
    cbz r6, vg_nm
    ldr r6, [r6, #4]
vg_nm:
    @ 0.15: the number and the name on one line, '15 SALAMNDR' (one 3 px space), centred, rows KY + 3..9
    movw r1, #0x7ec4
    ldrb r4, [r7, r1]
    adds r0, r4, #1
    mov r1, sp
    bl trdec
    movs r1, #0x20
    strb r1, [r0], #1
    @ 0.15A: up to 8 letters of the name (r6, none when 0) copied until its NUL, in one loop (0.15 measured it first)
    movs r2, #0
    cbz r6, vg_ncd
vg_nc:
    ldrb r3, [r6, r2]
    cbz r3, vg_ncd
    strb r3, [r0, r2]
    adds r2, #1
    cmp r2, #8
    blo vg_nc
vg_ncd:
    movs r3, #0
    strb r3, [r0, r2]
    mov r2, sp
    movs r1, #{KY + 3}
    bl pcentre
    cmp r5, #0
    bge vg_kbar
    @ 0.14: locked: no arrows (the lock icon shows it; 0.4 to 0.13 pointed them in, >12<)
    bl lklocked
    cbnz r0, vg_nor
    @ arrows where Left / Right can switch, at the tile's sides (0.14) level with the number and the name: Left while
    @ the number is above 1, Right while a later kit exists (built-in 1..10, then the card's kits when a card is in: 0x157C0's
    @ handlers; 0.19A: from kitcount)
    cbz r4, vg_nol
    movs r0, #{KAL}
    movs r1, #{KAY - 3}
    adr.w r2, font + {(0x80 - 0x20) * 5}
    movs r3, #4
    bl bmp
vg_nol:
    bl kitcount
    subs r0, #1
    cmp r4, r0
    bhs vg_nor
    movs r0, #{KAR - 3}
    movs r1, #{KAY - 3}
    adr.w r2, font + {(0x81 - 0x20) * 5}
    movs r3, #4
    bl bmp
vg_nor:
    {mov32('r0', METRO)}
    ldrb r0, [r0]
    cmp r0, #1
    bne vg_out
    @ metronome on: '120 BPM' (0.12, was 'BPM: 120')
    {mov32('r0', TEMPO)}
    ldrh r0, [r0]
    mov r1, sp
    bl trdec
    mov r6, r0
    {text32('r1', ' BPM')}
    str r1, [r0]
    movs r1, #0
    strb r1, [r0, #4]
    bl trget
    ldrb r1, [r0, #{T_MODE}]
    cmp r1, #4
    beq vg_les
    @ 0.15: centred, no up / down arrows, rows KY + 14..20
    mov r2, sp
    movs r1, #{KY + 14}
    bl pcentre
    b vg_beats
vg_kbar:
    @ 0.3S: loading: the kit-wide bar on the stat line
    movs r0, #{KX + 4}
    movs r1, #{KY + 14}
    mov r2, r5
    movs r3, #{KBAR + 4}
    bl tbar
    b vg_out
vg_les:
    @ a lesson runs: the tempo at the left, the bar's result (bpmpre: 'matched/expected', PASS, GOAL, COUNT n) right-aligned;
    @ ' BPM' is left out when the two would come closer than a space (only past 99 notes a bar or at 280 BPM in the count-in).
    @ 0.17: with NOTES set, ' 1/4', ' 1/8' or ' 1/16' in place of ' BPM' (left out the same way); bpmpre's text at sp + 12
    ldrb.w r1, [r0, #{S_NOTES}]
    cbz r1, vg_lb
    {text32('r2', ' 1/')}
    str r2, [r6]
    movs r0, #2
    lsls r0, r1
    adds r1, r6, #3
    bl trdec
    movs r1, #0
    strb r1, [r0]
vg_lb:
    add r0, sp, #12
    bl bpmpre
    add r2, sp, #12
    bl pwid
    rsb r4, r0, #{KX + CW - 2}
    mov r2, sp
    bl pwid
    adds r0, #{KX + 3 + 3}
    cmp r0, r4
    bls vg_lbt
    movs r1, #0
    strb r1, [r6]
vg_lbt:
    movs r0, #{KX + 3}
    movs r1, #{KY + 14}
    bl ptext
    mov r0, r4
    add r2, sp, #12
    bl ptext
vg_beats:
    @ 0.12: a circle per beat of the metronome's bar (nbeats: the stock time signature, 1..9), the beat of the last
    @ beat click filled; 0.15: always 6 px circles 8 px apart, centred as 5 px ones (1..9: 5..69 px), rows KY + 24..29
    bl mbeat1
    mov r7, r1
    bl nbeats
    mov r6, r0
    lsls r0, r6, #2
    rsb r0, r0, #{KX + 40 + 2}
    movs r1, #{KY + 24}
vg_bl:
    adr.w r2, circles
    cmp r7, #0
    it eq
    addeq r2, #6
    movs r3, #6
    bl bmp
    adds r0, #2
    subs r7, #1
    subs r6, #1
    bne vg_bl
vg_out:
    @ 0.18: five 13x13 icons along the bottom (rows KY + 33..45; 0.15 to 0.17: four 11x11), each from its own on or off
    @ bitmap (I13USED): the pan mirror (0.8), S+ (0.3V), the lock (0.4), the training target (0.9), the velocity curve
    @ (0.18: one bitmap a curve). pmon, lklocked and SBON give 0 or 1
    bl pmon
    mov r1, r0
    movs r0, #{ICON13_X[0]}
    bl icon13
    {mov32('r1', SBON)}
    ldrb r1, [r1]
    adds r1, #{I13USED.index(('splus', 0))}
    movs r0, #{ICON13_X[1]}
    bl icon13
    bl lklocked
    adds r1, r0, #{I13USED.index(('lock', 0))}
    movs r0, #{ICON13_X[2]}
    bl icon13
    bl trget
    ldrb r0, [r0, #{T_MODE}]
    movs r1, #{I13USED.index(('target', 0))}
    cmp r0, #4
    it eq
    addeq r1, #1
    movs r0, #{ICON13_X[3]}
    bl icon13
    bl vcget
    add.w r1, r0, #{I13C}
    movs r0, #{ICON13_X[4]}
    bl icon13
    movs r0, #{KX + 1}
    movs r1, #{KY + 1}
    movs r2, #{CW - 1}
    movs r3, #{KH - 1}
    bl xfill
    add sp, #20
    pop {{r4, r5, r6, r7, pc}}
"""

ICONS = f"""
    .align 2
{table('circles', CIRCLES)}
{table('icons13', ICONS_BIN)}
    .align 1

icon13:
    @ 0.18: (x, bitmap, I13USED) a 13x13 icon at rows ICON13_Y..: a halfword a column (i13cols; 0.15: icon11)
    push {{r4, r5, lr}}
    adr.w r4, icons13
    movs r2, #{2 * N13}
    mla r4, r1, r2, r4
    movs r1, #{ICON13_Y}
    movs r5, #{N13}
ic_l:
    ldrh r2, [r4], #2
    bl col
    adds r0, #1
    subs r5, #1
    bne ic_l
    pop {{r4, r5, pc}}

bmp:
    @ 0.12: (x, y, columns, width 1..) a bitmap of byte columns (bit 0 the top row) through col -> r0 x after it, r1 kept.
    @ 0.15A: no dotted flag (0x100; its last callers, the 7x7 and 9x7 icons, went in 0.15). The kit arrows (0.15A) are the
    @ font's 0x80 / 0x81 glyphs drawn here, the same pixels as 0.15's arrow routine
    push {{r4, lr}}
    mov r4, r2
bm_l:
    ldrb r2, [r4], #1
    bl col
    adds r0, #1
    subs r3, #1
    bne bm_l
    pop {{r4, pc}}
"""
