"""The debug log: messages into a ring, the ring out over USB MIDI when the endpoint is free (spadlog.py decodes it)."""
from .asm import mov32
from .version import VER
from .stock import BUSY, DIRCTX, EPWRITE, IRQOFF, IRQON, KITLIST, LIST_N, PKTICK
from .state import LMAGIC, LOGPKTS, LS, RING, SENDBUF, SENDN, SK
from .protocol import TAG_BOOT

USB_LOG = f"""
flush:
    @ in place of the main loop's bl PKTICK (the USB step), after it: the once-a-boot work, ORDER.TXT when it is due, then
    @ up to SENDN bytes of the rings to USB when the last transfer is done
    push {{r4, r5, r6, r7, r8, lr}}
    bl #{PKTICK:#x}
    bl lsget
    mov r7, r0
    ldrb r0, [r7, #10]
    tst r0, #1
    bne fl_booted
    orr r0, r0, #1
    strb r0, [r7, #10]
    @ the start-up kit state, on the first main-loop pass (before any ORDER.TXT read)
    {mov32('r1', SK)}
    movs r0, #0
    str r0, [r1]
    movs r0, #{TAG_BOOT}
    movw r1, #{VER}
    ldrb r2, [r7, #9]
    bl log
fl_booted:
    @ the ORDER.TXT read does not wait for the log: with no host reading the USB port the busy flag never clears
    ldrb r0, [r7, #10]
    tst r0, #2
    beq fl_log
    bl orderread
    cbnz r0, fl_log
    ldrb r0, [r7, #10]
    bic r0, r0, #2
    strb r0, [r7, #10]
fl_log:
    {mov32('r0', BUSY)}
    ldrb r0, [r0]
    cbnz r0, fl_out
    ldrh r4, [r7, #6]
    ldrh r5, [r7, #4]
fl_send:
    @ a reply-ring message left open by the last transfer is finished first; then the log ring; then, once
    @ that is empty, the reply ring. So messages of the two never interleave
    {mov32('r6', SENDBUF)}
    movs r3, #0
    bl mxget
    mov r8, r0
    ldrb r0, [r8, #0x3e]
    cbz r0, fl_copy
    movs r0, #1
    bl rrcopy
    ldrb r0, [r8, #0x3e]
    cbnz r0, fl_go
fl_copy:
    cmp r4, r5
    beq fl_rr
    cmp r3, #{SENDN}
    bhs fl_go
    {mov32('r0', RING)}
    ldr.w r0, [r0, r4, lsl #2]
    str r0, [r6, r3]
    adds r3, #4
    adds r4, #1
    cmp r4, #{LOGPKTS}
    it hs
    movhs r4, #0
    b fl_copy
fl_rr:
    movs r0, #0
    bl rrcopy
fl_go:
    strh r4, [r7, #6]
    cbz r3, fl_out
    mov r5, r3
    {mov32('r0', BUSY)}
    movs r1, #1
    strb r1, [r0]
    movs r0, #0x18
    bl #{IRQOFF:#x}
    movs r0, #0x81
    mov r1, r6
    mov r2, r5
    bl #{EPWRITE:#x}
    movs r0, #0x18
    bl #{IRQON:#x}
fl_out:
    pop {{r4, r5, r6, r7, r8, pc}}

l2count:
    @ -> r2 the kits in the card list, 0xFFFF without one. The others kept
    push {{r0, r1, lr}}
    {mov32('r0', DIRCTX)}
    ldr.w r0, [r0, #{KITLIST}]
    movw r2, #0xffff
    cbz r0, l2_out
    ldrh.w r2, [r0, #{LIST_N}]
l2_out:
    pop {{r0, r1, pc}}

lsget:
    @ -> r0 = LS; a state without LMAGIC or with an index out of the ring is started afresh: empty, ORDER.TXT to be read
    @ (flag 2). r1, r2 change
    {mov32('r0', LS)}
    ldr r1, [r0]
    {mov32('r2', LMAGIC)}
    cmp r1, r2
    bne ls_init
    ldrh r1, [r0, #4]
    cmp r1, #{LOGPKTS}
    bhs ls_init
    ldrh r1, [r0, #6]
    cmp r1, #{LOGPKTS}
    bhs ls_init
    bx lr
ls_init:
    str r2, [r0]
    movs r1, #0
    str r1, [r0, #4]
    str r1, [r0, #8]
    str r1, [r0, #0x0c]
    strh r1, [r0, #0x1a]
    movs r1, #2
    strb r1, [r0, #10]
    bx lr

log:
    @ (tag, a, b): a message with two values (16 bits each) into the ring. All registers kept
    push {{r0, r1, r2, r3, r4, r5, r6, r7, lr}}
    sub sp, #16
    mov r4, r0
    mov r5, r1
    mov r6, r2
    bl lsget
    ldrb r3, [r0, #8]
    adds r3, #1
    and r3, r3, #0x7f
    strb r3, [r0, #8]
    @ F0 7D 53 count, the tag, the two values as 2, 7 and 7 bits, F7
    lsls r3, r3, #24
    {mov32('r0', 0x537DF0)}
    orrs r0, r3
    mov r7, sp
    str r0, [r7]
    lsls r4, r4, #25
    lsrs r4, r4, #25
    strb r4, [r7, #4]
    movs r4, #2
lg_v:
    ubfx r0, r5, #14, #2
    strb r0, [r7, #5]
    ubfx r0, r5, #7, #7
    strb r0, [r7, #6]
    lsls r5, r5, #25
    lsrs r5, r5, #25
    strb r5, [r7, #7]
    mov r5, r6
    adds r7, #3
    subs r4, #1
    bne lg_v
    movs r0, #0xf7
    strb r0, [r7, #5]
    mov r0, sp
    movs r1, #12
    bl emit
    add sp, #16
    pop {{r0, r1, r2, r3, r4, r5, r6, r7, pc}}

emit:
    @ (bytes, n): one whole SysEx message into the ring as USB-MIDI packets, or, when they do not fit, one more drop counted
    push {{r4, r5, r6, r7, lr}}
    mov r4, r0
    mov r5, r1
    bl lsget
    mov r7, r0
    adds r0, r5, #2
    movs r1, #171
    mul r6, r0, r1
    lsrs r6, r6, #9
    ldrh r0, [r7, #4]
    ldrh r1, [r7, #6]
    subs r1, r1, r0
    subs r1, #1
    it mi
    addmi r1, #{LOGPKTS}
    cmp r1, r6
    bhs em_go
    ldrb r0, [r7, #9]
    cmp r0, #255
    it lo
    addlo r0, #1
    strb r0, [r7, #9]
    b em_out
em_go:
    ldrh r6, [r7, #4]
em_loop:
    cbz r5, em_done
    bl mkpk
    {mov32('r0', RING)}
    str.w r2, [r0, r6, lsl #2]
    adds r6, #1
    cmp r6, #{LOGPKTS}
    it hs
    movhs r6, #0
    add r4, r3
    subs r5, r5, r3
    b em_loop
em_done:
    strh r6, [r7, #4]
em_out:
    pop {{r4, r5, r6, r7, pc}}

mkpk:
    @ (r4 = the bytes, r5 = how many are left, 1 or more) -> r2 the next USB-MIDI packet (code index 4: three bytes of a
    @ message that goes on, 5..7: its last one to three), r3 the bytes it takes; r0 changes
    movs r3, #3
    cmp r5, #3
    it lo
    movlo r3, r5
    movs r2, #4
    cmp r5, #3
    it ls
    addls r2, r2, r3
    ldrb r0, [r4]
    orr r2, r2, r0, lsl #8
    cmp r3, #2
    blo mk_out
    ldrb r0, [r4, #1]
    orr r2, r2, r0, lsl #16
    cmp r3, #3
    blo mk_out
    ldrb r0, [r4, #2]
    orr r2, r2, r0, lsl #24
mk_out:
    bx lr
"""
