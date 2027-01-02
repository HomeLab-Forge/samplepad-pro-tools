"""Start-up: the version screen, ORDER.TXT found and read, the start-up kit of its @LOCK line."""
from .asm import mov32, table
from .version import PATCHNAME, SRC
from .stock import (
    BUF, BUSY_RC, DIRCTX, FONTST, INSERT, KITLIST, KITP, KIT_LOAD, KIT_NUM, LIST_HEAD, LIST_N, LIST_RECS, MAXKIT,
    OPENKITS, READ, REC_NAME, REC_NEXT, SECS, SKIP_TO, TEXT)
from .state import H_REST, MAGIC, MX, PM, SK, TCMAGIC, TR, T_TCM, VS, VS2, V_UNUSED, X10
from .tuning import MAX_TRIES, SKWAIT
from .protocol import TAG_CARD, TAG_ORDER, TAG_REBUILD, TAG_SCAN, TAG_SCANNED, TAG_STARTED, TAG_STARTKIT

SRCX = 2 + 4 * 8 + 8        # the last line's text: after 'Src:' in the stock font and one stock space
assert SRCX + 6 * len(SRC) - 2 <= 239

CARD_SCAN = f"""
capture:
    @ in place of the kit scan's test of a folder entry's type (r5; r4 = the entry): KITS/ORDER.TXT's first cluster and size
    @ kept for orderread. With 3 and up the scan goes on past the entry (SKIP_TO); below 3 back after the test, a folder
    @ looked at first
    cmp r5, #3
    blt cap_dir
    push {{r0, r1, r2, r3, lr}}
    adr r0, ordname
    movs r1, #0
cap_loop:
    ldrb r2, [r4, r1]
    ldrb r3, [r0, r1]
    cmp r2, r3
    bne cap_done
    adds r1, #1
    cmp r1, #11
    blt cap_loop
    bl lsget
    adds r0, #0x0c
    {mov32('r1', MAGIC)}
    str r1, [r0]
    ldrh r1, [r4, #0x1a]
    ldrh r2, [r4, #0x14]
    orr r1, r1, r2, lsl #16
    str r1, [r0, #4]
    ldr r2, [r4, #0x1c]
    str r2, [r0, #8]
    movs r3, #0x30
    strb r3, [r0, #12]
    movs r3, #0
    strh r3, [r0, #0x0e]
    movs r0, #{TAG_CARD}
    bl log
cap_done:
    pop {{r0, r1, r2, r3}}
    add sp, #4
    {mov32('lr', SKIP_TO | 1)}
cap_known:
    bx lr
cap_dir:
    @ a folder (type 0) named TRAIN: its first cluster, for the lesson list (trscan)
    cmp r5, #0
    bne cap_known
    push {{r0, r1, r2, r3, lr}}
    adr r0, trname
    movs r1, #0
cd_loop:
    ldrb r2, [r4, r1]
    ldrb r3, [r0, r1]
    cmp r2, r3
    bne cd_out
    adds r1, #1
    cmp r1, #11
    blo cd_loop
    {mov32('r0', TR + T_TCM)}
    {mov32('r1', TCMAGIC)}
    str r1, [r0]
    ldrh r1, [r4, #0x1a]
    ldrh r2, [r4, #0x14]
    orr r1, r1, r2, lsl #16
    str r1, [r0, #4]
cd_out:
    pop {{r0, r1, r2, r3, pc}}

    .align 2
ordname:
    .ascii "ORDER   TXT"
    .byte 0
    .align 2
trname:
    .ascii "TRAIN      "
    .byte 0

post:
    @ in place of bl OPENKITS (the KITS folder opened and scanned): the scan, logged before and after, then ORDER.TXT may
    @ be read
    push {{r4, lr}}
    @ the TRAIN folder is looked for again in this scan
    {mov32('r0', TR + T_TCM)}
    movs r1, #0
    str r1, [r0]
    bl lsget
    ldrb r1, [r0, #0x18]
    bl l2count
    movs r0, #{TAG_SCAN}
    bl log
    bl #{OPENKITS:#x}
    mov r4, r0
    bl lsget
    ldrb r1, [r0, #0x18]
    bl l2count
    movs r0, #{TAG_SCANNED}
    bl log
    bl lsget
    ldrb r1, [r0, #10]
    orr r1, r1, #2
    strb r1, [r0, #10]
    mov r0, r4
    pop {{r4, pc}}

inshook:
    @ in place of the scan's bl INSERT (r0 the list, r1 its record): the first insert into the card kits' list says that the
    @ list was rebuilt, and ORDER.TXT may be read again
    push {{r0, r1, r4, lr}}
    mov r4, r0
    bl #{INSERT:#x}
    str r0, [sp]
    cmp r4, #2
    bne ih_out
    ldr r1, [sp, #4]
    ldrh.w r2, [r1, #{LIST_N}]
    cmp r2, #1
    bne ih_out
    ldrh.w r2, [r1, #{LIST_HEAD}]
    movs r1, #1
    movs r0, #{TAG_REBUILD}
    bl log
    bl lsget
    ldrb r1, [r0, #10]
    orr r1, r1, #2
    strb r1, [r0, #10]
ih_out:
    pop {{r0, r1, r4, pc}}
"""

ORDER_TXT = f"""
orderread:
    @ after a rebuild, reads KITS/ORDER.TXT for its @LOCK line (skparse, on the list in the stock order), once a boot:
    @ with the start-up kit settled (SK state not 0) the record is dropped unread. The read asks for a total of 512 bytes
    @ whatever the file's size, as READ refuses a chunk larger than the total. -> r0 1 while the card layer is busy: again
    @ on the next pass
    push {{r4, r5, r6, r7, r8, r9, r10, r11, lr}}
    sub sp, #12
    bl lsget
    adds r0, #0x0c
    ldr r1, [r0]
    {mov32('r2', MAGIC)}
    cmp r1, r2
    bne s_out
    {mov32('r2', SK)}
    ldrb r2, [r2]
    cbz r2, s_rec
    movs r1, #0
    str r1, [r0]
    b s_out
s_rec:
    movs r1, #0x31
    strb r1, [r0, #12]
    ldr r6, [r0, #8]
    cbnz r6, s_have
    movs r1, #0
    str r1, [r0]
    b s_out
s_have:
    mov.w r1, #512
    str r1, [sp]
    ldr r0, [r0, #4]
    movs r1, #0
    {mov32('r2', BUF)}
    mov.w r3, #512
    bl #{READ:#x}
    mov r9, r0
    bl lsget
    ldrh r2, [r0, #0x1a]
    cmp r9, #{BUSY_RC}
    bne s_tried
    adds r2, #1
    strh r2, [r0, #0x1a]
    movw r1, #{MAX_TRIES}
    cmp r2, r1
    blo s_pend
s_tried:
    movs r1, #0
    str r1, [r0, #0x0c]
    strh r1, [r0, #0x1a]
    movs r1, #0x32
    strb r1, [r0, #0x18]
    mov r1, r9
    movs r0, #{TAG_ORDER}
    bl log
    cmp r9, #0
    bne s_out
    bl lsget
    movs r2, #0x33
    strb r2, [r0, #0x18]
    movw r1, #511
    cmp r6, r1
    it hi
    movhi r6, r1
    {mov32('r0', BUF)}
    movs r1, #0
    strb r1, [r0, r6]
    {mov32('r0', DIRCTX)}
    ldr.w r4, [r0, #{KITLIST}]
    cbz r4, s_out
    ldrh.w r5, [r4, #{LIST_N}]
    cbz r5, s_out
    cmp r5, #256
    bhi s_out
    bl lsget
    movs r2, #0x34
    strb r2, [r0, #0x18]
    bl skparse
s_out:
    movs r0, #0
s_ret:
    add sp, #12
    pop {{r4, r5, r6, r7, r8, r9, r10, r11, pc}}
s_pend:
    movs r0, #1
    b s_ret
"""

START_KIT = f"""
entry:
    @ (slot): r0 = its record, 44 bytes each, in the kit list r4
    add.w r1, r0, r0, lsl #1
    add.w r1, r1, r0, lsl #3
    add.w r0, r4, #{LIST_RECS}
    add.w r0, r0, r1, lsl #2
    bx lr

skparse:
    @ once a boot, after the first read of ORDER.TXT (r4 = the kit list, BUF its text): a line '@LOCK=NAME'
    @ (any case, spaces around '='; NAME as the kit file name, without .KIT) gives the start-up kit: its number
    @ is 10 + its place in the card list (the stock order, by file name). '@' logged; SK state 1 (the request, from vloop) or 5
    push {{r4, r5, r6, r7, lr}}
    {mov32('r0', SK)}
    ldrb r1, [r0]
    cmp r1, #0
    bne skp_out
    {mov32('r5', BUF)}
skp_line:
    ldrb r1, [r5]
    cmp r1, #0
    beq skp_none
    cmp r1, #32
    bhi skp_at
    adds r5, #1
    b skp_line
skp_at:
    adr r6, skp_key
    movs r3, #0
skp_k:
    ldrb r1, [r5, r3]
    bl upc
    ldrb r2, [r6, r3]
    cmp r1, r2
    bne skp_skip
    adds r3, #1
    cmp r3, #5
    blo skp_k
    adds r5, #5
skp_sp1:
    ldrb r1, [r5]
    cmp r1, #32
    bne skp_eq
    adds r5, #1
    b skp_sp1
skp_eq:
    cmp r1, #0x3d
    bne skp_skip
    adds r5, #1
skp_sp2:
    ldrb r1, [r5]
    cmp r1, #32
    bne skp_name
    adds r5, #1
    b skp_sp2
skp_name:
    ldrh.w r6, [r4, #{LIST_HEAD}]
    movs r7, #0
skp_walk:
    movw r1, #0xffff
    cmp r6, r1
    beq skp_miss
    cmp r7, #{MAXKIT - 10}
    bhs skp_miss
    mov r0, r6
    bl entry
    adds r0, #{REC_NAME}
    movs r3, #0
skp_cmp:
    ldrb r1, [r0, r3]
    ldrb r2, [r5, r3]
    cmp r3, #12
    beq skp_kend
    cbz r1, skp_kend
    cmp r1, #0x2e
    beq skp_kend
    bl upc
    mov r6, r1
    mov r1, r2
    bl upc
    cmp r1, r6
    bne skp_next
    adds r3, #1
    b skp_cmp
skp_kend:
    cmp r2, #32
    bls skp_hit
    cmp r2, #0x2e
    beq skp_hit
skp_next:
    ldrh r6, [r0, #{REC_NEXT - REC_NAME}]
    adds r7, #1
    b skp_walk
skp_hit:
    adds r7, #10
    {mov32('r0', SK)}
    movs r1, #1
    strb r1, [r0]
    strb r7, [r0, #1]
    {mov32('r1', SECS)}
    ldrb r1, [r1]
    strb r1, [r0, #2]
    movs r1, #1
    adds r2, r7, #1
    b skp_log
skp_miss:
    movs r1, #2
    {mov32('r0', SK)}
    movs r2, #5
    strb r2, [r0]
    movs r2, #0
skp_log:
    movs r0, #{TAG_STARTKIT}
    bl log
skp_out:
    pop {{r4, r5, r6, r7, pc}}
skp_skip:
    ldrb r1, [r5]
    cmp r1, #0
    beq skp_none
    adds r5, #1
    cmp r1, #10
    bne skp_skip
    b skp_line
skp_none:
    @ no '@LOCK' line: nothing logged
    {mov32('r0', SK)}
    movs r2, #5
    strb r2, [r0]
    pop {{r4, r5, r6, r7, pc}}
    .align 2
{table('skp_key', b'@LOCK')}
    .align 1

upc:
    @ r1 in upper case; nothing else changes
    cmp r1, #0x61
    blo up_out
    cmp r1, #0x7a
    bhi up_out
    subs r1, #0x20
up_out:
    bx lr

skpoll:
    @ once a vloop pass while the start-up kit is on its way (SK state 1..3). 1: ask the stock for the kit
    @ (KITREQ) until it takes the request (KREQ = 1, 2, number); 1 and 2 give up after SKWAIT SECS steps, and move
    @ to 3 once the kit number is the one asked for. 3: once that kit has loaded (flag 3) the lock goes on (so the
    @ gates never stand in the request's way); a kit change before that gives up. '#' logs the outcome
    push {{r4, r5, r6, lr}}
    {mov32('r4', SK)}
    ldrb r0, [r4]
    cmp r0, #1
    blo sk_out
    cmp r0, #3
    bhi sk_out
    {mov32('r6', KITP)}
    ldr r6, [r6]
    cmp r6, #0
    beq sk_out
    add.w r5, r6, #0x7000
    ldrb.w r1, [r5, #{KIT_NUM - 0x7000}]
    ldrb r2, [r4, #1]
    cmp r0, #3
    beq sk_load
    cmp r1, r2
    beq sk_sel
    {mov32('r1', SECS)}
    ldrb r1, [r1]
    ldrb r3, [r4, #2]
    subs r1, r1, r3
    and r1, r1, #0xff
    cmp r1, #{SKWAIT}
    bhs sk_give
    cmp r0, #2
    beq sk_out
    mov r0, r2
    bl kitask
    bne sk_out
    movs r0, #2
    strb r0, [r4]
    b sk_out
sk_sel:
    movs r0, #3
    strb r0, [r4]
    b sk_out
sk_load:
    cmp r1, r2
    bne sk_abort
    ldrb r0, [r6, #{KIT_LOAD}]
    cmp r0, #3
    bne sk_out
    bl lkget
    ldrb r1, [r0]
    orr r1, r1, #1
    strb r1, [r0]
    movs r0, #4
    strb r0, [r4]
    movs r1, #1
    b sk_log
sk_abort:
    movs r1, #2
    b sk_end
sk_give:
    movs r1, #0
sk_end:
    movs r0, #5
    strb r0, [r4]
sk_log:
    ldrb r2, [r4, #1]
    adds r2, #1
    movs r0, #{TAG_STARTED}
    bl log
    ldrb r0, [r4]
    cmp r0, #4
    bne sk_out
    @ locked: the stock kit line again with the view off on home (its 'L')
    bl homeln
sk_out:
    pop {{r4, r5, r6, pc}}
"""

BANNER = f"""
banner:
    @ in place of the start-up screen's bl TEXT for the version line (string in r3): three left-aligned lines, labels at
    @ x 2 and values at x 54 (8 px per character). RAM may hold the last session's state here, so all that must not
    @ outlive it goes: S+ and the kit lock off (sbinit), and the magic of each block below, which its get routine takes
    @ as garbage and clears
    push {{r4, r5, lr}}
    mov r4, r3
    bl sbinit
    {mov32('r0', VS2 + H_REST)}
    strb r1, [r0]
    {mov32('r0', VS + V_UNUSED)}
    strb r1, [r0]
    @ the SysEx state starts fresh (events on, everything else off, metrics zero)
    {mov32('r0', MX)}
    str r1, [r0]
    @ the pan mirror starts off
    {mov32('r0', PM)}
    str r1, [r0]
    @ training off
    {mov32('r0', TR)}
    str r1, [r0]
    @ no keys injected, no hit velocity pending, the frame counter at 0
    {mov32('r0', X10)}
    str r1, [r0]
    str r1, [r0, #4]
    bl sbsync
    {mov32('r5', FONTST)}
    movs r1, #0
    strb r1, [r5, #5]
    adr r3, bn_base
    movs r2, #0x30
    bl bn_l
    mov r3, r4
    movs r2, #0x30
    bl bn_v
    adr r3, bn_patch
    movs r2, #0x44
    bl bn_l
    adr r3, bn_name
    movs r2, #0x44
    bl bn_v
    adr r3, bn_src
    movs r2, #0x58
    bl bn_l
    movs r1, #1
    strb r1, [r5, #5]
    @ the route is 33 characters: in the 5x7 font (6 px a character) from x 42 to 238, centred on the 16 px line
    @ The 5x7 font draws in the picture buffer: the screen so far into it, and back
    bl dbload
    movs r0, #{SRCX}
    movs r1, #0x58 + 4
    adr r4, bn_route
    movs r5, #{len(SRC)}
bn_r:
    ldrb r2, [r4], #1
    subs r2, #0x20
    add.w r2, r2, r2, lsl #2
    adr r3, font
    add r2, r3
    movs r3, #5
    bl bmp
    adds r0, #1
    subs r5, #1
    bne bn_r
    movs r2, #0
    bl dbshow
    pop {{r4, r5, pc}}
bn_v:
    @ (y in r2, string in r3) a value at x 54; bn_l: a label at x 2
    movs r0, #54
    b bn_t
bn_l:
    movs r0, #2
bn_t:
    push {{lr}}
    movs r1, #0xef
    bl #{TEXT:#x}
    pop {{pc}}
    .align 2
bn_base:
    .ascii "Base:"
    .byte 0
    .align 2
bn_patch:
    .ascii "Patch:"
    .byte 0
    .align 2
bn_name:
    .ascii "{PATCHNAME}"
    .byte 0
    .align 2
bn_src:
    .ascii "Src:"
    .byte 0
    .align 2
bn_route:
    .ascii "{SRC}"
    .byte 0
    .align 2
"""
