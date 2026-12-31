"""S+, the sensitivity boost: the table the trigger scan reads, and the home screen's SENS field."""
from .asm import mov32
from .stock import FONTST, SENSTAB, SMAX, TEXT
from .state import SARR, SBON
from .tuning import SBOOST

SCAN_TABLE = f"""
sbsync:
    @ 0.3V: SARR[channel] = the table's sensitivity (SENSTAB + 8 x channel + 1), plus SBOOST at most SMAX while
    @ the boost is on and the value is a level (14..28); the scan reads SARR, the stock screens and the
    @ save path the table, which is never written here
    push {{r4, lr}}
    {mov32('r0', SENSTAB + 1)}
    {mov32('r1', SARR)}
    {mov32('r2', SBON)}
    ldrb r4, [r2]
    movs r2, #0
sb_l:
    ldrb.w r3, [r0, r2, lsl #3]
    cbz r4, sb_st
    cmp r3, #14
    blo sb_st
    cmp r3, #{SMAX}
    bhi sb_st
    adds r3, #{SBOOST}
    cmp r3, #{SMAX}
    it hi
    movhi r3, #{SMAX}
sb_st:
    strb r3, [r1, r2]
    adds r2, #1
    cmp r2, #17
    blo sb_l
    pop {{r4, pc}}
"""

HOME_FIELD = f"""
senstext:
    @ 0.3Z: replaces the 'bl 0x10D0A' of the home screen's SENS field (SENSTEXT in 0x11590: x, right edge, y, r3 =
    @ 'SENS: 0n' on the caller's stack, n = (table - 12) / 2). While the boost is on and n is a level (1..8) it
    @ draws n + 3 at most 8 and a '+' after it; the table, the edits (0x17A64 and its siblings) and the save read
    @ the table and never this text. Otherwise the cell after the number is drawn blank, not inverted, so a '+'
    @ from before goes
    push {{r4, r5, r6, r7, r8, lr}}
    mov r4, r0
    mov r5, r1
    mov r6, r2
    mov r7, r3
    ldrb r0, [r7, #7]
    subs r0, #0x30
    {mov32('r1', SBON)}
    ldrb r1, [r1]
    cbz r1, st_plain
    subs r1, r0, #1
    cmp r1, #8
    bhs st_plain
    adds r0, #{SBOOST // 2}
    cmp r0, #8
    it hi
    movhi r0, #8
    adds r0, #0x30
    strb r0, [r7, #7]
    movs r0, #0x2B
    strb r0, [r7, #8]
    movs r0, #0
    strb r0, [r7, #9]
    b st_draw
st_plain:
    {mov32('r8', FONTST)}
    ldrb r0, [r8, #4]
    movs r1, #0x20
    push {{r0, r1}}
    movs r0, #0
    strb r0, [r8, #4]
    add.w r0, r4, #64
    mov r1, r5
    mov r2, r6
    add r3, sp, #4
    bl #{TEXT:#x}
    ldr r0, [sp]
    strb r0, [r8, #4]
    add sp, #8
st_draw:
    mov r0, r4
    mov r1, r5
    mov r2, r6
    mov r3, r7
    bl #{TEXT:#x}
    pop {{r4, r5, r6, r7, r8, pc}}
"""
