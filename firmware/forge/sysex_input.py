"""SysEx, the incoming side: bytes from USB and the 5-pin MIDI In assembled into commands."""
from .asm import mov32
from .stock import DINPARSE, DINRING, METRO, METROSTART, METROSTOP, MPAGE, PAGE, USBPARSE
from .state import MX, MXP, PMAX, PSZ
from .protocol import ST_LEN

INPUT = f"""
usbrx:
    @ 0.6: in place of the bl of the stock USB MIDI parser (r0 its record, r1 the byte ring, r2 the write index, r3
    @ the read index): every byte it is about to take goes to mxbyte first (the main loop fills and drains this ring,
    @ so it holds still), then the stock parser takes them as before
    push {{r0, r1, r2, r3, r4, r5, r6, lr}}
    mov r4, r1
    mov r5, r2
    mov r6, r3
ur_l:
    cmp r6, r5
    beq ur_go
    ldrb r1, [r4, r6]
    movs r0, #0
    bl mxbyte
    adds r6, #1
    ubfx r6, r6, #0, #11
    b ur_l
ur_go:
    pop {{r0, r1, r2, r3}}
    bl #{USBPARSE:#x}
    pop {{r4, r5, r6, pc}}

dinrx:
    @ 0.6: in place of the bl of the stock 5-pin MIDI In parser (it runs until the UART ring is empty, while the UART
    @ interrupt may still add to it): after it, the bytes it took (read index before to after) go to mxbyte
    push {{r4, r5, r6, lr}}
    {mov32('r4', DINRING)}
    ldr r4, [r4]
    ldr r5, [r4, #0x18]
    bl #{DINPARSE:#x}
    ldr r6, [r4, #0x18]
dr_l:
    cmp r5, r6
    beq dr_out
    ldr r0, [r4, #0x1c]
    ldrb r1, [r0, r5]
    movs r0, #1
    bl mxbyte
    adds r5, #1
    ubfx r5, r5, #0, #11
    b dr_l
dr_out:
    pop {{r4, r5, r6, pc}}

mxbyte:
    @ 0.6: (source 0 USB / 1 5-pin, byte), main loop. F0 starts a message; the next two must be 7D 43 or it is not
    @ ours and is ignored; F7 ends it and mxexec runs it. Another status byte drops it. More than PMAX bytes: the reply is
    @ a NAK (length) at its F7. Realtime bytes (F8..FF) pass through a message; with the transport flag on, FA and FB
    @ start the metronome and FC stops it
    push {{r4, r5, r6, r7, lr}}
    mov r7, r0
    mov r5, r1
    bl mxget
    mov r6, r0
    cmp r5, #0xf8
    blo mb_nrt
    ldrb r1, [r6, #4]
    tst r1, #4
    beq mb_out
    {mov32('r1', PAGE)}
    ldrb r1, [r1]
    cbz r1, mb_tp
    cmp r1, #{MPAGE}
    bne mb_out
mb_tp:
    {mov32('r1', METRO)}
    ldrb r1, [r1]
    cmp r5, #0xfc
    beq mb_stop
    cmp r5, #0xfa
    beq mb_start
    cmp r5, #0xfb
    bne mb_out
mb_start:
    cmp r1, #1
    beq mb_out
    bl #{METROSTART:#x}
    b mb_out
mb_stop:
    cmp r1, #1
    bne mb_out
    bl #{METROSTOP:#x}
    b mb_out
mb_nrt:
    movs r0, #{PSZ}
    mla r4, r7, r0, r6
    adds r4, #{MXP - MX}
    ldrb r0, [r4]
    cmp r5, #0xf0
    bne mb_nf0
    movs r1, #1
    strb r1, [r4]
    movs r1, #0
    strb r1, [r4, #1]
    b mb_out
mb_nf0:
    cbz r0, mb_out
    cmp r5, #0xf7
    beq mb_end
    tst r5, #0x80
    bne mb_abort
    cmp r0, #2
    beq mb_out
    ldrb r1, [r4, #1]
    cmp r1, #{PMAX}
    bhs mb_long
    adds r2, r4, #4
    strb r5, [r2, r1]
    adds r1, #1
    strb r1, [r4, #1]
    cmp r1, #1
    bne mb_n1
    cmp r5, #0x7d
    bne mb_abort
    b mb_out
mb_n1:
    cmp r1, #2
    bne mb_out
    cmp r5, #0x43
    bne mb_abort
    b mb_out
mb_long:
    movs r0, #2
    strb r0, [r4]
    b mb_out
mb_end:
    movs r1, #0
    strb r1, [r4]
    ldrb r1, [r4, #1]
    cmp r1, #2
    blo mb_out
    strb r7, [r6, #6]
    ldrh r2, [r6, #0x1a]
    adds r2, #1
    strh r2, [r6, #0x1a]
    cmp r0, #2
    beq mb_toolong
    cmp r1, #3
    blo mb_none
    mov r0, r4
    bl mxexec
    b mb_src
mb_none:
    movs r0, #0
    movs r1, #{ST_LEN}
    bl nakmsg
    b mb_src
mb_toolong:
    ldrb r0, [r4, #6]
    movs r1, #{ST_LEN}
    bl nakmsg
mb_src:
    movs r0, #0
    strb r0, [r6, #6]
    b mb_out
mb_abort:
    movs r1, #0
    strb r1, [r4]
mb_out:
    pop {{r4, r5, r6, r7, pc}}
"""
