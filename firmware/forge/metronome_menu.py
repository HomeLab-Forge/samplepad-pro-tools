"""The four metronome help settings as items of the stock metronome page, on a second screen of it."""
from .asm import mov32, table
from .stock import (
    CLRBANDS, DIRTY, FONTSET, FONTST, MMCUR, MMCUR0, MMFIELDS, MMFULL0, MMSET, MMTITLE, PAGEST, QUEUE, TEXT)
from .state import S_DROP, S_NOACC, S_NOPULSE, S_WIN
from .tuning import WINS

MMLABELS = ['DROPOUT:', 'PULSE:', 'ACCENT:', 'WINDOW:']
MMLW = 9                  # bytes a label: the longest and its NUL (mmrows multiplies by it)
MMVALS = ['OFF', 'ON', 'GENTLE', 'EASY', 'NORMAL', 'TIGHT']
# (the byte at TR + 1000 + n, k, max): the value shown is (byte + k) & max, so the off flags (k 1) show ON for 0, and the window
# (k 1) shows GENTLE (3) first, then EASY, NORMAL, TIGHT (0..2)
MMITEMS = [(S_DROP - 1000, 0, 1), (S_NOPULSE - 1000, 1, 1), (S_NOACC - 1000, 1, 1), (S_WIN - 1000, 1, 3)]
assert max(len(t) for t in MMLABELS) < MMLW
assert all(mx in (1, 3) and k in (0, 1) for _, k, mx in MMITEMS) and len(MMVALS) == 2 + len(WINS)
MMITEMS_BIN = bytes(b for n, k, mx in MMITEMS for b in (n | k << 4, mx))
MMLABELS_BIN = b''.join(t.encode().ljust(MMLW, b'\0') for t in MMLABELS)
MMVALS_BIN = b''.join(t.encode().ljust(6).ljust(8, b'\0') for t in MMVALS)

MENU = f"""
mmenter:
    @ 0.13: (in place of the metronome page entry's draw request) our Up / Down, and the cursor back to the first
    @ item when it was left on one of ours; then the request
    push {{r0, r1, r2, lr}}
    {mov32('r3', PAGEST)}
    adr.w r0, mmup
    adds r0, #1
    str r0, [r3, #0x30]
    adr.w r0, mmdown
    adds r0, #1
    str r0, [r3, #0x34]
    {mov32('r3', MMCUR)}
    ldrb r0, [r3]
    cmp r0, #6
    blo mme_go
    movs r0, #0
    strb r0, [r3]
    strb r0, [r3, #1]
    bl #{MMSET:#x}
mme_go:
    pop {{r0, r1, r2}}
    bl #{QUEUE:#x}
    pop {{pc}}

mmdown:
    @ 0.13: Down: the next item, 0..5 the stock's, 6..9 ours, after 9 the first
    push {{r4, lr}}
    {mov32('r1', MMCUR)}
    ldrb r0, [r1]
    strb r0, [r1, #1]
    adds r0, #1
    cmp r0, #9
    it hi
    movhi r0, #0
    b mm_mv
mmup:
    @ 0.13: Up: the item before, before the first our last
    push {{r4, lr}}
    {mov32('r1', MMCUR)}
    ldrb r0, [r1]
    strb r0, [r1, #1]
    subs r0, #1
    it mi
    movmi r0, #9
mm_mv:
    strb r0, [r1]
    bl mmkeys
    movs r0, #2
    movs r1, #1
    movs r2, #0
    bl #{QUEUE:#x}
    pop {{r4, pc}}

mmkeys:
    @ 0.13: the cursor item's Left / Right: the stock's (MMSET), or ours
    push {{lr}}
    {mov32('r1', MMCUR)}
    ldrb r0, [r1]
    cmp r0, #6
    bhs mk_ours
    bl #{MMSET:#x}
    pop {{pc}}
mk_ours:
    {mov32('r3', PAGEST)}
    adr.w r0, mminc
    adds r0, #1
    str r0, [r3, #0x20]
    adr.w r0, mmdec
    adds r0, #1
    str r0, [r3, #0x24]
    pop {{pc}}

mminc:
    @ 0.13: Right on one of ours: its next value (ON after OFF, NORMAL after EASY ...), Left the one before; they stop at
    @ the ends, as the stock items do (0.16: the window GENTLE, EASY, NORMAL, TIGHT, in the order shown: mmitems' k). The same bytes as the METRONOME HELP screen and SysEx globals 18..21
    movs r3, #1
    b mm_step
mmdec:
    mov.w r3, #-1
mm_step:
    push {{r4, r5, lr}}
    mov r5, r3
    bl trget
    {mov32('r1', MMCUR)}
    ldrb r1, [r1]
    subs r1, #6
    adr.w r2, mmitems
    add.w r2, r2, r1, lsl #1
    ldrb r3, [r2]
    ldrb r2, [r2, #1]
    and r1, r3, #15
    addw r1, r1, #1000
    add r1, r0
    ldrb r0, [r1]
    add.w r0, r0, r3, lsr #4
    ands r0, r2
    adds r0, r0, r5
    it mi
    movmi r0, #0
    cmp r0, r2
    it gt
    movgt r0, r2
    sub.w r0, r0, r3, lsr #4
    ands r0, r2
    strb r0, [r1]
    movs r0, #2
    movs r1, #1
    movs r2, #0
    bl #{QUEUE:#x}
    pop {{r4, r5, pc}}

mmrows:
    @ 0.13: our four rows, as the stock's: the label at x 0, the value at x 160, inverted under the cursor
    push {{r4, r5, r6, lr}}
    movs r4, #0
    {mov32('r5', FONTST)}
mr_l:
    movs r0, #1
    strb r0, [r5]
    bl #{FONTSET:#x}
    movs r0, #0
    strb r0, [r5, #4]
    strb r0, [r5, #5]
    adr.w r3, mmlab
    add.w r3, r3, r4, lsl #3
    add r3, r4
    lsls r2, r4, #4
    adds r2, #40
    movs r1, #0xef
    movs r0, #0
    bl #{TEXT:#x}
    {mov32('r1', MMCUR)}
    ldrb r1, [r1]
    subs r1, #6
    cmp r1, r4
    ite eq
    moveq r0, #1
    movne r0, #0
    strb r0, [r5, #4]
    bl trget
    adr.w r2, mmitems
    add.w r2, r2, r4, lsl #1
    ldrb r3, [r2]
    ldrb r2, [r2, #1]
    and r1, r3, #15
    addw r1, r1, #1000
    ldrb r1, [r0, r1]
    add.w r1, r1, r3, lsr #4
    ands r1, r2
    cmp r4, #3
    it eq
    addeq r1, #2
    lsls r1, r1, #3
    adr.w r3, mmvals
    add r3, r1
    lsls r2, r4, #4
    adds r2, #40
    movs r1, #0xef
    movs r0, #0xa0
    bl #{TEXT:#x}
    adds r4, #1
    cmp r4, #4
    blo mr_l
    {mov32('r0', DIRTY)}
    ldrh r1, [r0]
    orr r1, r1, #0x1FE0
    strh r1, [r0]
    pop {{r4, r5, r6, pc}}

mmfull:
    @ 0.13: the whole page (screen 2, kind 0): the stock's, or with the cursor on ours, the title as the stock draws
    @ it and our rows
    push {{r4, lr}}
    {mov32('r0', MMCUR)}
    ldrb r0, [r0]
    cmp r0, #6
    bhs mf_ours
    bl #{MMFULL0:#x}
    pop {{r4, pc}}
mf_ours:
    {mov32('r4', FONTST)}
    movs r0, #2
    strb r0, [r4]
    bl #{FONTSET:#x}
    movs r0, #0
    strb r0, [r4, #4]
    movs r0, #1
    strb r0, [r4, #5]
    {mov32('r3', MMTITLE)}
    movs r2, #8
    movs r1, #0xef
    movs r0, #0
    bl #{TEXT:#x}
    {mov32('r0', DIRTY)}
    ldrh r1, [r0]
    orr r1, r1, #3
    strh r1, [r0]
    bl mmrows
    pop {{r4, pc}}

mmcur:
    @ 0.13: the cursor moved (screen 2, kind 1): within the stock's items the stock's two rows; within ours our rows;
    @ across, the rows' bands cleared and the other screen's rows drawn
    push {{r4, lr}}
    {mov32('r1', MMCUR)}
    ldrb r0, [r1]
    ldrb r2, [r1, #1]
    cmp r0, #6
    ite hs
    movhs r3, #1
    movlo r3, #0
    cmp r2, #6
    it hs
    eorhs r3, r3, #1
    cbnz r3, mc_page
    cmp r0, #6
    bhs mc_ours
    bl #{MMCUR0:#x}
    pop {{r4, pc}}
mc_page:
    movs r0, #5
    movs r1, #15
    bl #{CLRBANDS:#x}
    {mov32('r0', DIRTY)}
    ldrh r1, [r0]
    movw r2, #0x7FE0
    orrs r1, r2
    strh r1, [r0]
    {mov32('r0', MMCUR)}
    ldrb r0, [r0]
    cmp r0, #6
    blo mc_stock
mc_ours:
    bl mmrows
    pop {{r4, pc}}
mc_stock:
{''.join(f'    bl #{a:#x}\n' for a in MMFIELDS)}    pop {{r4, pc}}

    .align 2
{table('mmitems', MMITEMS_BIN)}
{table('mmlab', MMLABELS_BIN)}
{table('mmvals', MMVALS_BIN)}
    .align 1
"""
