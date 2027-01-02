"""Drawing into the picture buffer (DB): fills, outlines, bitmaps, text in the 5x7 font; and the picture from there to the
framebuffer, which the stock's PUSH sends to the LCD. No routine here knows what it draws."""
from .asm import mov32
from .stock import DIRTY, FB, FB_SIZE
from .state import DB
from .layout import CW, KX

OUTLINES = f"""
frame:
    @ (x, y, w, h): a 1 px rectangle outline: top, bottom, left, right. r0..r3 kept
    push {{r0, r1, r2, r3, r4, lr}}
    mov r4, r3
    movs r3, #1
    bl fill
    add r1, r4
    subs r1, #1
    bl fill
    ldr r1, [sp, #4]
    mov r3, r4
    mov r4, r2
    movs r2, #1
    bl fill
    add r0, r4
    subs r0, #1
    bl fill
    pop {{r0, r1, r2, r3, r4, pc}}

tbar:
    @ (x, y, fill width, outline width): a tile's bar: 7 rows outlined, filled from the left
    push {{r4, lr}}
    mov r4, r2
    mov r2, r3
    movs r3, #7
    bl frame
    adds r0, #2
    adds r1, #2
    mov r2, r4
    movs r3, #3
    bl fill
    pop {{r4, pc}}
"""

SCREEN = f"""
dbclear:
    @ the picture buffer white. r0..r2 change
    {mov32('r0', DB)}
    b fc_go
fbclear:
    @ the whole framebuffer white, nothing marked to be sent: a page about to be opened clears it again and sends it all.
    @ r0..r2 change
    {mov32('r0', FB)}
fc_go:
    movs r1, #0
    movw r2, #{FB_SIZE // 4}
fc_loop:
    str r1, [r0], #4
    subs r2, #1
    bne fc_loop
    bx lr

dirtyall:
    @ every strip (band of 8 rows) is to be sent to the LCD. r0..r2 change
    movw r2, #0x7fff
dirtyor:
    @ the strips of r2 (bit n: band n) as well. r0, r1 change
    {mov32('r0', DIRTY)}
    ldrh r1, [r0]
    orrs r1, r2
    strh r1, [r0]
    bx lr

dbload:
    @ the framebuffer into the picture buffer, to draw on top of what the stock drew. r0..r3 change
    {mov32('r0', FB)}
    {mov32('r1', DB)}
    movw r2, #{FB_SIZE}
dl_l:
    subs r2, #4
    ldr r3, [r0, r2]
    str r3, [r1, r2]
    bne dl_l
    bx lr

dbsame:
    @ -> r0 0 when the framebuffer still holds the picture last shown, else all strips (0x7FFF): something else drew there.
    @ r1..r3, ip change
    push {{r4, r5, lr}}
    {mov32('r0', FB)}
    {mov32('r1', DB)}
    movw ip, #{FB_SIZE // 8}
dq_l:
    ldm r0!, {{r2, r3}}
    ldm r1!, {{r4, r5}}
    cmp r2, r4
    it eq
    cmpeq r3, r5
    bne dq_no
    subs.w ip, ip, #1
    bne dq_l
    movs r0, #0
    pop {{r4, r5, pc}}
dq_no:
    movw r0, #0x7fff
    pop {{r4, r5, pc}}

dbshow:
    @ (r2 = strips to send in any case) the picture drawn goes into the framebuffer, two words at a time and only where it
    @ differs; the strips that changed are to be sent too. The LCD then shows the picture after the next PUSH, given that it showed
    @ the framebuffer before or that r2 has every strip (vdraw sees to that). r0..r3, ip change
    push {{r4, r5, r6, r7, lr}}
    {mov32('r0', FB)}
    {mov32('r1', DB)}
    movs r3, #1
dw_b:
    movs r7, #30
dw_l:
    ldm r1!, {{r4, r5}}
    ldm.w r0!, {{r6, ip}}
    cmp r4, r6
    it eq
    cmpeq r5, ip
    beq dw_s
    strd r4, r5, [r0, #-8]
    orrs r2, r3
dw_s:
    subs r7, #1
    bne dw_l
    lsls r3, r3, #1
    lsrs r4, r3, #15
    beq dw_b
    bl dirtyor
    pop {{r4, r5, r6, r7, pc}}
"""

TEXT_5X7 = f"""
ptext:
    @ proportional text: (x, y, NUL-terminated string) -> r0 = x after the last inked column (r1..r3 kept);
    @ blank columns around each glyph dropped, 1 px between glyphs, 3 px for a space; y >= 120 measures only (col)
    push {{r1, r2, r3, r4, r5, r6, r7, lr}}
    mov r6, r2
    mov r4, r0
pt_ch:
    ldrb r5, [r6], #1
    cbz r5, pt_out
    subs r5, #0x20
    bne pt_g
    adds r0, #3
    b pt_ch
pt_g:
    cmp r5, #0x62
    it hs
    movhs r5, #0x1f
    add.w r5, r5, r5, lsl #2
    adr r7, font
    add r7, r5
    movs r5, #5
    movs r3, #0
pt_col:
    @ r3 the glyph's bits so far (0: a blank column in front of it), r4 x after the last inked column
    ldrb r2, [r7], #1
    orrs r3, r2
    beq pt_skip
    cbz r2, pt_adv
    bl col
    adds r4, r0, #1
pt_adv:
    adds r0, #1
pt_skip:
    subs r5, #1
    bne pt_col
    adds r0, r4, #1
    b pt_ch
pt_out:
    mov r0, r4
    pop {{r1, r2, r3, r4, r5, r6, r7, pc}}

pwid:
    @ (r2 the string) -> r0 its width in ptext. r1..r3 kept
    push {{r1, lr}}
    movs r1, #200
    movs r0, #0
    bl ptext
    pop {{r1, pc}}

pcentre:
    @ (r1 y, r2 NUL-terminated string) centred in the kit tile
    push {{lr}}
    bl pwid
    rsb r0, r0, #{CW - 1}
    asrs r0, r0, #1
    adds r0, #{KX + 1}
    bl ptext
    pop {{pc}}
"""

FILL = f"""
xfill:
    @ (x, y, w, h): fill sets the rectangle, xfill inverts it. r0..r3 kept
    push {{r0, r1, r2, r3, r4, r5, r6, r7, lr}}
    movs r7, #0
    b f_go
fill:
    push {{r0, r1, r2, r3, r4, r5, r6, r7, lr}}
    movs r7, #1
f_go:
    @ r0 the band's first byte, r1 y, r2 w, r3 the end row, r7 1 to set, 0 to invert
    adds r3, r1, r3
    cmp r3, #120
    it hi
    movhi r3, #120
    {mov32('r4', DB)}
    add r0, r4
    lsrs r4, r1, #3
    movs r5, #240
    muls r4, r5
    add r0, r4
f_band:
    cmp r1, r3
    bhs f_out
    @ r5 the rows to change in this band: (1 << rows left) - 1, from bit y & 7 (strb drops what is past bit 7)
    and r4, r1, #7
    subs r6, r3, r1
    movs r5, #1
    lsls r5, r6
    subs r5, #1
    lsls r5, r4
    subs r1, r1, r4
    adds r1, #8
    mov r4, r2
f_x:
    subs r4, #1
    blo f_next
    ldrb r6, [r0, r4]
    cbz r7, f_inv
    bics r6, r5
f_inv:
    eors r6, r5
    strb r6, [r0, r4]
    b f_x
f_next:
    adds r0, #240
    b f_band
f_out:
    pop {{r0, r1, r2, r3, r4, r5, r6, r7, pc}}

col:
    @ (x, y, column bits, bit 0 the top row): r0, r1, r3 kept
    push {{r3, r4, r5, lr}}
    and r3, r1, #7
    lsls r2, r3
    lsrs r3, r1, #3
    movs r5, #240
    muls r5, r3
    {mov32('r4', DB)}
    add r4, r5
    add r4, r0
c_loop:
    cbz r2, c_out
    cmp r3, #15
    bhs c_out
    ldrb r5, [r4]
    orrs r5, r2
    strb r5, [r4]
    lsrs r2, r2, #8
    adds r3, #1
    adds r4, #240
    b c_loop
c_out:
    pop {{r3, r4, r5, pc}}
"""
