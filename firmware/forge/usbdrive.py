"""USB storage mode entered by command, and the ways out of it that need no key.

The stock's own mode (Options, USB) is a loop inside its page's entry: the card is the computer's disk until its page's exit
routine runs, and only the keys run that. The unit answers a write once the sector is on the card and the whole of mass
storage runs in the USB interrupt, so leaving from the main loop never cuts a sector and never loses a write the computer was
told is done. What it can cut is the computer's own unwritten cache, so the computer ejects the disk first.
"""
from .asm import mov32
from .stock import BUSY, CARDIN, CBW, FREETICK, LDBUSY, MSCB, MSOUT, MSCSTAGE, MSIN, PAGE, USBDISK, USBPAGE
from .state import (
    MX, T_MODE, UDMAGIC, UDV, UDV_EJ, UDV_END, UDV_IO, UDV_M, UDV_T, UDV_TEJ, UDV_WHY, UDV_SECS, UDVSIZE, V_PAGE)
from .protocol import ST_BUSY, ST_NOTFOUND, ST_OK
from .tuning import UDDROP, UDEJECT, UDHARD, UDIDLE, UDQUIET, UDSTART

DRIVE = f"""
udget:
    @ r0 = UDV; a state without UDMAGIC (power-on garbage) is cleared. Only r0 changes (the USB interrupt calls it too)
    push {{r1, r2, r3, lr}}
    {mov32('r0', UDV)}
    ldr r1, [r0]
    {mov32('r2', UDMAGIC)}
    cmp r1, r2
    beq ug_out
    movs r1, #0
    movs r3, #{UDVSIZE}
ug_z:
    subs r3, #4
    str r1, [r0, r3]
    bne ug_z
    str r2, [r0]
ug_out:
    pop {{r1, r2, r3, pc}}

udready:
    @ -> r0 OK when storage mode may start: home, no kit loading, training off (else BUSY), a card (else NOTFOUND)
    push {{lr}}
    {mov32('r0', PAGE)}
    ldrb r0, [r0]
    cbnz r0, uy_busy
    bl kloading
    cbnz r0, uy_busy
    {mov32('r0', LDBUSY)}
    ldrb r0, [r0]
    cbnz r0, uy_busy
    bl trget
    ldrb r0, [r0, #{T_MODE}]
    cbnz r0, uy_busy
    {mov32('r1', CARDIN)}
    ldrb r1, [r1]
    movs r0, #{ST_OK}
    cbnz r1, uy_out
    movs r0, #{ST_NOTFOUND}
    b uy_out
uy_busy:
    movs r0, #{ST_BUSY}
uy_out:
    pop {{pc}}

udpoll:
    @ every vloop pass: a confirmed start, once its reply has gone out (given up when that takes UDDROP ticks). The stock page's
    @ entry returns when the mode has ended
    push {{r4, lr}}
    bl udget
    mov r4, r0
    ldrb r0, [r4, #{UDV_M}]
    cmp r0, #2
    bne uo_out
    {mov32('r0', FREETICK)}
    ldr r0, [r0]
    ldr r1, [r4, #{UDV_T}]
    subs r0, r0, r1
    cmp.w r0, #{UDSTART}
    blo uo_out
    cmp.w r0, #{UDDROP}
    bhs uo_drop
    {mov32('r0', BUSY)}
    ldrb r0, [r0]
    cbnz r0, uo_out
    bl mxget
    ldrh r1, [r0, #8]
    ldrh r0, [r0, #10]
    cmp r0, r1
    bne uo_out
    bl udready
    cbnz r0, uo_drop
    strb r0, [r4, #{UDV_EJ}]
    strb r0, [r4, #{UDV_WHY}]
    {mov32('r0', FREETICK)}
    ldr r0, [r0]
    str r0, [r4, #{UDV_IO}]
    ldrh r1, [r4, #{UDV_SECS}]
    movw r2, #2000
    mla r0, r1, r2, r0
    str r0, [r4, #{UDV_END}]
    movs r0, #3
    strb r0, [r4, #{UDV_M}]
    bl #{MSIN:#x}
    ldrb r0, [r4, #{UDV_WHY}]
    cbnz r0, uo_why
    movs r0, #5
    strb r0, [r4, #{UDV_WHY}]
uo_why:
    @ the view is drawn in full, as when any page is left
    bl vsget
    movs r1, #{USBPAGE}
    strb r1, [r0, #{V_PAGE}]
uo_drop:
    movs r0, #0
    strb r0, [r4, #{UDV_M}]
uo_out:
    pop {{r4, pc}}

udleave:
    @ from the key scanner's call, every 10 ms, in the storage loop too -> r0 1 when a stay we started ended here. Why: 1 the
    @ computer ejected the disk; 2 no read or write for UDIDLE; 3 the time is up and it has been quiet for UDQUIET;
    @ 4 UDHARD past the time, whatever is going on. (5, the keys, udpoll finds out.) The stamps are read before the clock: the USB
    @ interrupt may set them in between, and a stamp after the clock would look very old
    push {{r4, r5, r6, lr}}
    bl udget
    mov r4, r0
    ldrb r0, [r4, #{UDV_M}]
    cmp r0, #3
    bne ul_no
    {mov32('r0', USBDISK)}
    ldrb r0, [r0]
    cbz r0, ul_no
    {mov32('r5', FREETICK)}
    movs r6, #1
    ldrb r0, [r4, #{UDV_EJ}]
    cbz r0, ul_io
    ldr r0, [r4, #{UDV_TEJ}]
    ldr r1, [r5]
    subs r1, r1, r0
    cmp.w r1, #{UDEJECT}
    bhs ul_go
ul_io:
    ldr r0, [r4, #{UDV_IO}]
    ldr r1, [r5]
    subs r2, r1, r0
    @ a command under way counts as a read or write now
    {mov32('r0', MSCSTAGE)}
    ldrb r0, [r0]
    cbz r0, ul_idle
    str r1, [r4, #{UDV_IO}]
    movs r2, #0
ul_idle:
    movs r6, #2
    {mov32('r0', UDIDLE)}
    cmp r2, r0
    bhs ul_go
    ldr r0, [r4, #{UDV_END}]
    subs r1, r1, r0
    bmi ul_no
    movs r6, #4
    {mov32('r0', UDHARD)}
    cmp r1, r0
    bhs ul_go
    movs r6, #3
    movw r0, #{UDQUIET}
    cmp r2, r0
    blo ul_no
ul_go:
    strb r6, [r4, #{UDV_WHY}]
    bl #{MSOUT:#x}
    movs r0, #1
    pop {{r4, r5, r6, pc}}
ul_no:
    movs r0, #0
    pop {{r4, r5, r6, pc}}

mscbw:
    @ in place of the mass storage code's bl CBW (the USB interrupt: a command block has come in): when the last read or
    @ write came, and whether the disk was ejected (START STOP UNIT, stop). The unit answers that one with a failure, as ever
    push {{r4, lr}}
    bl #{CBW:#x}
    bl udget
    ldrb r1, [r0, #{UDV_M}]
    cmp r1, #3
    bne uw_out
    {mov32('r3', FREETICK)}
    ldr r3, [r3]
    {mov32('r2', MSCB)}
    ldrb r1, [r2, #15]
    cmp r1, #0x28
    beq uw_io
    cmp r1, #0x2a
    beq uw_wr
    cmp r1, #0x1b
    bne uw_out
    ldrb r1, [r2, #19]
    tst.w r1, #0xf1
    bne uw_out
    str r3, [r0, #{UDV_TEJ}]
    movs r1, #1
    strb r1, [r0, #{UDV_EJ}]
    b uw_out
uw_wr:
    movs r1, #0
    strb r1, [r0, #{UDV_EJ}]
uw_io:
    str r3, [r0, #{UDV_IO}]
uw_out:
    pop {{r4, pc}}
"""
