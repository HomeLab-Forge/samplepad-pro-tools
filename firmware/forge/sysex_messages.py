"""SysEx, the outgoing side: the state block, the reply ring, building and sending a message."""
from .asm import mov32
from .stock import DINOUT, DINOW
from .state import MX, MXCLR, MXMAGIC, MXRBUF, MXRING, MXRLEN, MXSRC, RBMAX, SENDN
from .protocol import ST_ITEM, ST_OK

MESSAGES = f"""
mxget:
    @ 0.6: r0 = MX; a state without MXMAGIC (power-on garbage, or cleared by the banner) is cleared: events on,
    @ everything else off and empty. Only r0 changes
    push {{r1, r2, r3, lr}}
    {mov32('r0', MX)}
    ldr r1, [r0]
    {mov32('r2', MXMAGIC)}
    cmp r1, r2
    beq mg_out
    movs r1, #0
    movw r3, #{MXCLR}
mg_z:
    subs r3, #4
    str r1, [r0, r3]
    bne mg_z
    str r2, [r0]
    movs r1, #2
    strb r1, [r0, #4]
mg_out:
    pop {{r1, r2, r3, pc}}

rrfree:
    @ 0.6: r0 = packets free in the reply ring (r1, r2 change)
    push {{r4, lr}}
    bl mxget
    ldrh r1, [r0, #8]
    ldrh r2, [r0, #10]
    subs r0, r2, r1
    subs r0, #1
    ubfx r0, r0, #0, #9
    pop {{r4, pc}}

remit:
    @ 0.6: (bytes, n): one whole message into the reply ring as USB-MIDI packets (as emit does for the log ring),
    @ or nothing and the drop counted when it does not fit. r0 = 1 queued, 0 dropped
    push {{r4, r5, r6, r7, lr}}
    mov r4, r0
    mov r5, r1
    bl mxget
    mov r7, r0
    adds r0, r5, #2
    movs r1, #171
    muls r0, r1
    lsrs r6, r0, #9
    bl rrfree
    cmp r0, r6
    bhs re_go
    ldrh r0, [r7, #0x1e]
    adds r0, #1
    strh r0, [r7, #0x1e]
    movs r0, #0
    b re_out
re_go:
    ldrh r6, [r7, #8]
re_loop:
    cbz r5, re_done
    bl mkpk
    add.w r0, r7, #{MXRING - MX}
    str.w r2, [r0, r6, lsl #2]
    adds r6, #1
    ubfx r6, r6, #0, #9
    add r4, r3
    subs r5, r5, r3
    b re_loop
re_done:
    strh r6, [r7, #8]
    movs r0, #1
re_out:
    pop {{r4, r5, r6, r7, pc}}

rrcopy:
    @ 0.6, from flush: reply-ring packets into the send buffer (r6, r3 bytes so far, r8 = MX) until it holds
    @ SENDN bytes or the ring is empty, or (r0 = 1) a message ends. MX + 0x3E: the last packet sent left a message open
    push {{r4, r5, r6, lr}}
    mov r5, r0
    ldrh r1, [r8, #10]
    ldrh r2, [r8, #8]
rc_l:
    cmp r1, r2
    beq rc_end
    cmp r3, #{SENDN}
    bhs rc_end
    add.w r0, r8, #{MXRING - MX}
    ldr.w r0, [r0, r1, lsl #2]
    str r0, [r6, r3]
    adds r3, #4
    adds r1, #1
    ubfx r1, r1, #0, #9
    and r0, r0, #0xf
    cmp r0, #4
    ite eq
    moveq r4, #1
    movne r4, #0
    strb.w r4, [r8, #0x3e]
    cmp r5, #0
    beq rc_l
    cmp r4, #0
    bne rc_l
rc_end:
    strh r1, [r8, #10]
    pop {{r4, r5, r6, pc}}

dinfree:
    @ 0.19A: r0 = bytes free in the stock 5-pin MIDI Out queue, r2 = DINOW, r3 the write index
    {mov32('r2', DINOW)}
    ldr r3, [r2]
    ldr r0, [r2, #4]
    subs r0, r0, r3
    subs r0, #1
    ubfx r0, r0, #0, #10
    bx lr

dinout:
    @ 0.6: (bytes, n) into the stock 5-pin MIDI Out queue, whole or not at all (r0..r3 change)
    push {{r4, r5, r6, lr}}
    mov r5, r0
    bl dinfree
    cmp r0, r1
    blo do_out
    {mov32('r4', DINOUT)}
do_l:
    cbz r1, do_st
    ldrb r0, [r5]
    adds r5, #1
    strb r0, [r4, r3]
    adds r3, #1
    ubfx r3, r3, #0, #10
    subs r1, #1
    b do_l
do_st:
    str r3, [r2]
do_out:
    pop {{r4, r5, r6, pc}}

rhead:
    @ 0.19A: r0 = a message's first four bytes, F0 7D 53 seq, seq the replies' own (1..127, wrapping to 0). r1..r3 change
    push {{lr}}
    bl mxget
    ldrb r3, [r0, #0x3f]
    adds r3, #1
    lsls r3, r3, #25
    lsrs r2, r3, #25
    strb r2, [r0, #0x3f]
    {mov32('r0', 0x537DF0)}
    lsrs r3, r3, #1
    orrs r0, r3
    pop {{pc}}

rstart:
    @ 0.6: (tag) starts a message in MXRBUF: rhead's bytes, then the tag
    push {{r4, lr}}
    mov r4, r0
    bl rhead
    {mov32('r1', MXRBUF)}
    str r0, [r1]
    strb r4, [r1, #4]
    movs r0, #5
    strb.w r0, [r1, #{MXRLEN - MXRBUF}]
    pop {{r4, pc}}

rbat:
    @ 0.19A: (address): rbyte of the byte there
    ldrb r0, [r0]
rbyte:
    @ 0.6: (v): appends v & 0x7F (r0..r2 change)
    {mov32('r1', MXRBUF)}
    ldrb.w r2, [r1, #{MXRLEN - MXRBUF}]
    cmp r2, #{RBMAX}
    bhs rb_out
    and r0, r0, #0x7f
    strb r0, [r1, r2]
    adds r2, #1
    strb.w r2, [r1, #{MXRLEN - MXRBUF}]
rb_out:
    bx lr

evbyte:
    @ 0.10B: (field) its value (evval) as one reply byte
    push {{lr}}
    bl evval
    bl rbyte
    pop {{pc}}

r28:
    @ 0.6: (v): 28, 21 or 14 bits as 7-bit bytes, the highest first
    movs r1, #21
    b rk
r21:
    movs r1, #14
    b rk
r14:
    movs r1, #7
rk:
    @ 0.19A: (v, the first byte's shift: 21, 14, 7 or 0)
    push {{r4, r5, r6, lr}}
    mov r4, r0
    mov r5, r1
rk_l:
    mov r0, r4
    lsrs r0, r5
    bl rbyte
    subs r5, #7
    bpl rk_l
    pop {{r4, r5, r6, pc}}

rfmt:
    @ 0.19A: (r6 a base, r5 a list of halfwords) -> r5 past the list: fields appended in turn. Bits 0..7 the offset,
    @ 8..12 rk's shift, 13 the list's last, 14 a halfword, 15 a word, else a byte (RF)
    push {{r4, lr}}
rf_l:
    ldrh r4, [r5]
    adds r5, #2
    uxtb r0, r4
    lsls r1, r4, #17
    bcs rf_w
    bmi rf_h
    ldrb r0, [r6, r0]
    b rf_o
rf_h:
    ldrh r0, [r6, r0]
    b rf_o
rf_w:
    ldr r0, [r6, r0]
rf_o:
    ubfx r1, r4, #8, #5
    bl rk
    lsls r4, r4, #18
    bpl rf_l
    pop {{r4, pc}}

rname:
    @ 0.6: (string or 0): 12 bytes, the name up to its NUL, then zeros
    movs r1, #12
rnamen:
    @ 0.9: (string or 0, length) the same with that many bytes
    push {{r4, r5, r6, lr}}
    mov r4, r0
    mov r5, r1
rn_l:
    movs r0, #0
    cbz r4, rn_b
    ldrb r0, [r4]
    adds r4, #1
    cbnz r0, rn_b
    movs r4, #0
rn_b:
    bl rbyte
    subs r5, #1
    bne rn_l
    pop {{r4, r5, r6, pc}}

rsend:
    @ 0.6: ends the message (F7) and sends it where the command came from: the reply ring (USB), or the 5-pin out
    movs r0, #0xf7
    {mov32('r1', MXRBUF)}
    ldrb.w r2, [r1, #{MXRLEN - MXRBUF}]
    strb r0, [r1, r2]
    adds r2, #1
    strb.w r2, [r1, #{MXRLEN - MXRBUF}]
    {mov32('r3', MXSRC)}
    ldrb r3, [r3]
    mov r0, r1
    mov r1, r2
rout:
    @ 0.19A: (bytes, n, r3 the source 0 USB / 1 5-pin)
    cmp r3, #1
    beq dinout
    b remit

xitem:
    @ 0.19A: rack(r8, ITEM), for the command handlers (r8 the command)
    movs r1, #{ST_ITEM}
    b ra_cmd
rackok:
    @ 0.10B: rack(r8, OK), for the command handlers (r8 the command)
    movs r1, #{ST_OK}
ra_cmd:
    mov r0, r8
rack:
    @ 0.6: (command, status): starts the reply 'r' command status; a status other than OK or ITEM counts as a NAK
    push {{r4, r5, r6, lr}}
    mov r4, r0
    mov r5, r1
    movs r0, #0x72
    bl rstart
    mov r0, r4
    bl rbyte
    mov r0, r5
    bl rbyte
    cbz r5, ra_out
    cmp r5, #{ST_ITEM}
    beq ra_out
    bl mxget
    ldrh r1, [r0, #0x1c]
    adds r1, #1
    strh r1, [r0, #0x1c]
ra_out:
    pop {{r4, r5, r6, pc}}

nakmsg:
    @ 0.6: (command, status): the whole reply, nothing after the status
    push {{r4, lr}}
    bl rack
    bl rsend
    pop {{r4, pc}}
"""
