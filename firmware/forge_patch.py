"""Patch the official SamplePad Pro v1.1.00 firmware with the 0.2G changes.

EXPERIMENTAL. Unofficial, not affiliated with or endorsed by Alesis or inMusic.
Flashing modified firmware is at your own risk.

Usage:
    python3 forge_patch.py alesis_samplepadpro_firmware1.1.00.zip OUT_DIR

The zip is the official download from Alesis; its two update files are checked
against known SHA-256 sums before anything is patched. OUT_DIR receives patched
LDSP_UPD.DAT and LDSP2UPD.DAT. Copy both to the SD card root and update as with
the official firmware (hold Up + Left while switching on). Flashing the official
files the same way undoes it: the updater lives in a bootloader the update
never rewrites.

What 0.2G adds (details in docs/firmware.md):
- Card kits ordered by KITS/ORDER.TXT (NAME=PRIORITY lines), then by name.
- A debug log sent as SysEx over USB MIDI; decode it with spadlog.py.
- Start-up screen: "LDSP V1.1.00 FORGE0.2G".

0.2B sorts from the main loop once the kit list is complete (0.2A sorted
from the card-mount hook, where the list was still empty and the read failed),
and logs the ORDER.TXT read result as an E message. 0.2C retries the read
on later passes while the card layer is busy (result 10), as 0.2B's log
showed it was. 0.2D is diagnostic: it logs the two card state bytes when a
read is refused (G) and around every kit file read the firmware makes (K).
0.2D's log showed the card was not busy at all: the read refused a chunk
(512) larger than the total it was given (the file size, 97). 0.2E passes a
total of 512, as the kit loader passes 0x2300 for an 0x2280-byte file.
0.2F is 0.2E without the K hooks on the firmware's own kit reads (the
kread routine stays in the code, unused).
0.2G is diagnostic: the home screen's input handler (0x2B9DA, registered
through the pointer at 0x28054) is wrapped to log the first bytes of every
input event (I, J), to learn the button codes for a view-switch combo.

The app is linked at 0xA000; the new code goes into the zero padding from
0x38F00. Every hook site is checked against the official bytes first.
"""
import hashlib, io, os, struct, sys, zipfile
import keystone, capstone
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sppack

OFFICIAL = {  # v1.1.00, alesis_samplepadpro_firmware1.1.00.zip
    'LDSP_UPD.DAT': '86b2f2c7543c3391169fc05c3002c5cef09ebff61abe8a2b395e01814830e162',
    'LDSP2UPD.DAT': '1f7f9c165b4ee1350242783f69811952114e62fc2e585bd74d2e6c8d385e4a54',
}

BASE = 0xA000
CODE = 0x38F00
VER = 0x0207
BANNER = b'FORGE0.2G '

LS = 0x1000FE20           # log state: magic, wr, rd, seq, drops, flags; CAP at +0x0C
LMAGIC = 0x32474F4C       # 'LOG2'
SENDBUF = LS + 0x20       # 64 bytes
RING = 0x1000FE80         # N packets of 4 bytes, to 0x10010000
N = 96
BUF = 0xA00D1300          # transient ORDER.TXT read buffer (kit scratch, used only inside one flush)
LOADER = 0x10002AA0       # kit loader state (+4 step byte)
BUSY_RC = 10              # file command refused: card layer busy (0x248f2 / 0x22738)
MAX_TRIES = 60000         # main-loop passes to wait for the card layer
DRVSTATE = 0x100070FD     # card drive state byte: 0x248F2 lets a read through only at 2
FSSTATE = 0x100070E9      # file system state byte (0x10006C58+0x491): 0x22738 refuses at 2, 3, 6, 8
IDX = BUF + 0x400
PRI = BUF + 0x600
MAGIC = 0x5244524F        # 'ORDR'
DIRCTX = 0x10005DEC
READ = 0x1E8B0
OPENKITS = 0x1EE58
SKIP_TO = 0x22D1C
INSERT = 0x227D6
PKTICK = 0x2DA96
IRQOFF, IRQON = 0x2DE6A, 0x2DE54
EPWRITE = 0xF2F4
BUSY = 0x10000B38
EVHANDLER = 0x2B9DA       # home-screen input handler
EVPTR = 0x28054           # literal holding EVHANDLER|1, passed to the handler registration 0x27D64
ABS = (READ, OPENKITS, INSERT, PKTICK, IRQOFF, IRQON, EPWRITE)

def mov32(reg, v):
    return f'movw {reg}, #{v & 0xffff}\n    movt {reg}, #{v >> 16}\n'

ASM = f"""
    b.w capture
    b.w post
    b.w inshook
    b.w flush
    b.w kread
    b.w evlog

capture:
    cmp r5, #3
    blt cap_known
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
    movs r0, #0x43
    bl log
cap_done:
    pop {{r0, r1, r2, r3}}
    add sp, #4
    {mov32('lr', SKIP_TO | 1)}
cap_known:
    bx lr

post:
    push {{r4, lr}}
    bl lsget
    ldrb r1, [r0, #0x18]
    bl l2count
    movs r0, #0x50
    bl log
    bl #{OPENKITS:#x}
    mov r4, r0
    bl lsget
    ldrb r1, [r0, #0x18]
    bl l2count
    movs r0, #0x53
    bl log
    bl lsget
    ldrb r1, [r0, #10]
    orr r1, r1, #2
    strb r1, [r0, #10]
    mov r0, r4
    pop {{r4, pc}}

inshook:
    push {{r0, r1, r4, lr}}
    mov r4, r0
    bl #{INSERT:#x}
    str r0, [sp]
    cmp r4, #2
    bne ih_out
    ldr r1, [sp, #4]
    ldrh.w r2, [r1, #0x108]
    cmp r2, #1
    bne ih_out
    ldrh.w r2, [r1, #0x10e]
    movs r1, #1
    movs r0, #0x52
    bl log
    bl lsget
    ldrb r1, [r0, #10]
    orr r1, r1, #2
    strb r1, [r0, #10]
ih_out:
    pop {{r0, r1, r4, pc}}

flush:
    push {{r4, r5, r6, r7, lr}}
    bl #{PKTICK:#x}
    bl lsget
    mov r7, r0
    ldrb r0, [r7, #10]
    tst r0, #1
    bne fl_booted
    orr r0, r0, #1
    strb r0, [r7, #10]
    movs r0, #0x42
    movw r1, #{VER}
    ldrb r2, [r7, #9]
    bl log
fl_booted:
    {mov32('r0', BUSY)}
    ldrb r0, [r0]
    cmp r0, #0
    bne fl_out
    ldrh r4, [r7, #6]
    ldrh r5, [r7, #4]
    cmp r4, r5
    bne fl_send
    ldrb r0, [r7, #10]
    tst r0, #2
    beq fl_out
    bl sortkits
    cmp r0, #0
    bne fl_out
    ldrb r0, [r7, #10]
    bic r0, r0, #2
    strb r0, [r7, #10]
    bl dump
    ldrh r5, [r7, #4]
    cmp r4, r5
    beq fl_out
fl_send:
    {mov32('r6', SENDBUF)}
    movs r3, #0
fl_copy:
    cmp r4, r5
    beq fl_go
    cmp r3, #64
    bhs fl_go
    {mov32('r0', RING)}
    ldr.w r0, [r0, r4, lsl #2]
    str r0, [r6, r3]
    adds r3, #4
    adds r4, #1
    cmp r4, #{N}
    it hs
    movhs r4, #0
    b fl_copy
fl_go:
    strh r4, [r7, #6]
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
    pop {{r4, r5, r6, r7, pc}}

dump:
    push {{r3, r4, r5, r6, lr}}
    {mov32('r0', DIRCTX)}
    ldr.w r4, [r0, #0x218]
    cmp r4, #0
    beq d_out
    ldrh.w r1, [r4, #0x108]
    ldrh.w r2, [r4, #0x10e]
    movs r0, #0x44
    bl log
    ldrh.w r5, [r4, #0x108]
    ldrh.w r0, [r4, #0x10e]
    movs r6, #0
d_loop:
    cmp r6, #16
    bhs d_out
    cmp r6, r5
    bhs d_out
    cmp r0, #1024
    bhs d_out
    bl entry
    mov r3, r0
    mov r0, r6
    add.w r1, r3, #0xd
    bl lognm
    ldrh.w r0, [r3, #0x2a]
    adds r6, #1
    b d_loop
d_out:
    pop {{r3, r4, r5, r6, pc}}

l2count:
    push {{r0, r1, lr}}
    {mov32('r0', DIRCTX)}
    ldr.w r0, [r0, #0x218]
    movw r2, #0xffff
    cbz r0, l2_out
    ldrh.w r2, [r0, #0x108]
l2_out:
    pop {{r0, r1, pc}}

lsget:
    {mov32('r0', LS)}
    ldr r1, [r0]
    {mov32('r2', LMAGIC)}
    cmp r1, r2
    bne ls_init
    ldrh r1, [r0, #4]
    cmp r1, #{N}
    bhs ls_init
    ldrh r1, [r0, #6]
    cmp r1, #{N}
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
    movs r0, #0xf0
    strb r0, [sp]
    movs r0, #0x7d
    strb r0, [sp, #1]
    movs r0, #0x53
    strb r0, [sp, #2]
    strb r3, [sp, #3]
    and r0, r4, #0x7f
    strb r0, [sp, #4]
    ubfx r0, r5, #14, #2
    strb r0, [sp, #5]
    ubfx r0, r5, #7, #7
    strb r0, [sp, #6]
    and r0, r5, #0x7f
    strb r0, [sp, #7]
    ubfx r0, r6, #14, #2
    strb r0, [sp, #8]
    ubfx r0, r6, #7, #7
    strb r0, [sp, #9]
    and r0, r6, #0x7f
    strb r0, [sp, #10]
    movs r0, #0xf7
    strb r0, [sp, #11]
    mov r0, sp
    movs r1, #12
    bl emit
    add sp, #16
    pop {{r0, r1, r2, r3, r4, r5, r6, r7, pc}}

lognm:
    push {{r0, r1, r2, r3, r4, r5, r6, r7, lr}}
    sub sp, #16
    mov r4, r0
    mov r5, r1
    bl lsget
    ldrb r3, [r0, #8]
    adds r3, #1
    and r3, r3, #0x7f
    strb r3, [r0, #8]
    movs r0, #0xf0
    strb r0, [sp]
    movs r0, #0x7d
    strb r0, [sp, #1]
    movs r0, #0x53
    strb r0, [sp, #2]
    strb r3, [sp, #3]
    movs r0, #0x4e
    strb r0, [sp, #4]
    and r0, r4, #0x7f
    strb r0, [sp, #5]
    movs r6, #0
    add r2, sp, #6
nm_loop:
    ldrb r0, [r5, r6]
    and r0, r0, #0x7f
    strb r0, [r2, r6]
    adds r6, #1
    cmp r6, #8
    blo nm_loop
    movs r0, #0xf7
    strb r0, [sp, #14]
    mov r0, sp
    movs r1, #15
    bl emit
    add sp, #16
    pop {{r0, r1, r2, r3, r4, r5, r6, r7, pc}}

emit:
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
    addmi r1, #{N}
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
    cmp r5, #0
    beq em_done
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
    blo em_pk
    ldrb r0, [r4, #1]
    orr r2, r2, r0, lsl #16
    cmp r3, #3
    blo em_pk
    ldrb r0, [r4, #2]
    orr r2, r2, r0, lsl #24
em_pk:
    {mov32('r0', RING)}
    str.w r2, [r0, r6, lsl #2]
    adds r6, #1
    cmp r6, #{N}
    it hs
    movhs r6, #0
    add r4, r3
    subs r5, r5, r3
    b em_loop
em_done:
    strh r6, [r7, #4]
em_out:
    pop {{r4, r5, r6, r7, pc}}

sortkits:
    push {{r4, r5, r6, r7, r8, r9, r10, r11, lr}}
    sub sp, #12
    bl lsget
    adds r0, #0x0c
    ldr r1, [r0]
    {mov32('r2', MAGIC)}
    cmp r1, r2
    bne s_out
    movs r1, #0x31
    strb r1, [r0, #12]
    ldr r6, [r0, #8]
    cmp r6, #0
    bne s_have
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
    cmp r2, #1
    bne s_nog
    push {{r0, r2}}
    bl states
    movs r0, #0x47
    bl log
    pop {{r0, r2}}
s_nog:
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
    movs r0, #0x45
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
    ldr.w r4, [r0, #0x218]
    cmp r4, #0
    beq s_out
    ldrh.w r5, [r4, #0x108]
    cmp r5, #0
    beq s_out
    cmp r5, #256
    bhi s_out
    bl lsget
    movs r2, #0x34
    strb r2, [r0, #0x18]
    {mov32('r7', IDX)}
    {mov32('r8', PRI)}
    ldrh.w r0, [r4, #0x10e]
    movs r9, #0
s_walk:
    movw r1, #0xffff
    cmp r0, r1
    beq s_walked
    cmp r9, r5
    bhs s_out
    strh.w r0, [r7, r9, lsl #1]
    bl entry
    mov r10, r0
    add.w r0, r0, #0xd
    bl prio
    strb.w r0, [r8, r9]
    ldrh.w r0, [r10, #0x2a]
    add.w r9, r9, #1
    b s_walk
s_walked:
    cmp r9, r5
    bne s_out
    bl lsget
    movs r2, #0x39
    strb r2, [r0, #0x18]
    movw r10, #0xffff
    movs r6, #1
s_pass:
    movs r11, #0
s_scan:
    cmp r11, r5
    bhs s_next_p
    ldrb.w r0, [r8, r11]
    cmp r0, r6
    bne s_skip
    ldrh.w r0, [r7, r11, lsl #1]
    mov r9, r0
    bl entry
    strh.w r10, [r0, #0x28]
    movw r1, #0xffff
    cmp r10, r1
    bne s_link
    strh.w r9, [r4, #0x10e]
    b s_linked
s_link:
    mov r0, r10
    bl entry
    strh.w r9, [r0, #0x2a]
s_linked:
    mov r10, r9
s_skip:
    add.w r11, r11, #1
    b s_scan
s_next_p:
    adds r6, #1
    cmp r6, #256
    blo s_pass
    mov r0, r10
    bl entry
    movw r1, #0xffff
    strh.w r1, [r0, #0x2a]
    strh.w r10, [r4, #0x114]
s_out:
    movs r0, #0
s_ret:
    add sp, #12
    pop {{r4, r5, r6, r7, r8, r9, r10, r11, pc}}
s_pend:
    movs r0, #1
    b s_ret

kread:
    push {{r4, r5, lr}}
    sub sp, #4
    ldr r4, [sp, #16]
    str r4, [sp]
    bl #{READ:#x}
    mov r4, r0
    bl states
    mov r2, r1
    lsl r2, r2, #8
    orr r2, r2, r0
    mov r1, r4
    movs r0, #0x4b
    bl log
    mov r0, r4
    add sp, #4
    pop {{r4, r5, pc}}

evlog:
    push {{r4, lr}}
    mov r4, r0
    ldrb r1, [r4]
    ldrb r2, [r4, #1]
    orr r1, r1, r2, lsl #8
    ldrb r2, [r4, #2]
    ldrb r3, [r4, #3]
    orr r2, r2, r3, lsl #8
    movs r0, #0x49
    bl log
    ldrb r1, [r4, #0x12]
    ldrb r2, [r4, #0x19]
    orr r1, r1, r2, lsl #8
    ldrb r2, [r4, #4]
    ldrb r3, [r4, #5]
    orr r2, r2, r3, lsl #8
    movs r0, #0x4a
    bl log
    mov r0, r4
    pop.w {{r4, lr}}
    {mov32('ip', EVHANDLER | 1)}
    bx ip

states:
    {mov32('r2', DRVSTATE)}
    ldrb r1, [r2]
    {mov32('r2', FSSTATE)}
    ldrb r2, [r2]
    mov r0, r2
    bx lr

entry:
    add.w r1, r0, r0, lsl #1
    add.w r1, r1, r0, lsl #3
    add.w r0, r4, #0x158
    add.w r0, r0, r1, lsl #2
    bx lr

prio:
    push {{r4, r5, r6, r7, lr}}
    mov r7, r0
    {mov32('r4', BUF)}
p_line:
    ldrb r1, [r4]
    cmp r1, #0
    beq p_none
    cmp r1, #32
    bhi p_name
    adds r4, #1
    b p_line
p_name:
    movs r5, #0
p_cmp:
    ldrb r2, [r7, r5]
    cmp r5, #12
    bhs p_nameend
    cmp r2, #0
    beq p_nameend
    cmp r2, #0x2e
    beq p_nameend
    ldrb r1, [r4, r5]
    sub.w r3, r1, #0x61
    cmp r3, #25
    it ls
    subls r1, #0x20
    sub.w r3, r2, #0x61
    cmp r3, #25
    it ls
    subls r2, #0x20
    cmp r1, r2
    bne p_skipline
    adds r5, #1
    b p_cmp
p_nameend:
    add r4, r5
p_sp1:
    ldrb r1, [r4]
    cmp r1, #32
    bne p_eq
    adds r4, #1
    b p_sp1
p_eq:
    cmp r1, #0x3d
    bne p_skipline
    adds r4, #1
p_sp2:
    ldrb r1, [r4]
    cmp r1, #32
    bne p_num
    adds r4, #1
    b p_sp2
p_num:
    movs r6, #0
    movs r5, #0
p_dig:
    ldrb r1, [r4]
    sub.w r1, r1, #0x30
    cmp r1, #9
    bhi p_numend
    movs r2, #10
    mla r6, r6, r2, r1
    adds r4, #1
    adds r5, #1
    cmp r5, #4
    bhs p_none
    b p_dig
p_numend:
    cmp r5, #0
    beq p_none
    cmp r6, #1
    blo p_none
    cmp r6, #254
    bhi p_none
    mov r0, r6
    pop {{r4, r5, r6, r7, pc}}
p_skipline:
    ldrb r1, [r4]
    cmp r1, #0
    beq p_none
    adds r4, #1
    cmp r1, #10
    bne p_skipline
    b p_line
p_none:
    movs r0, #255
    pop {{r4, r5, r6, r7, pc}}

    .align 2
ordname:
    .ascii "ORDER   TXT"
    .byte 0
"""

def bl(src, dst):
    """Thumb-2 BL encoded by hand (keystone gets absolute targets wrong)."""
    off = dst - (src + 4)
    assert -(1 << 24) <= off < (1 << 24) and off % 2 == 0
    s = (off >> 24) & 1
    i1, i2 = (off >> 23) & 1, (off >> 22) & 1
    imm10, imm11 = (off >> 12) & 0x3ff, (off >> 1) & 0x7ff
    j1, j2 = (~i1 ^ s) & 1, (~i2 ^ s) & 1
    return struct.pack('<HH', 0xF000 | (s << 10) | imm10, 0xD000 | (j1 << 13) | (j2 << 11) | imm11)

def fix_abs_calls(code, base):
    code = bytearray(code)
    md = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_THUMB)
    for i in md.disasm(bytes(code), base):
        if i.mnemonic == 'bl':
            t = int(i.op_str.lstrip('#'), 0)
            for w in ABS:
                if t != w and abs(t - w) <= 16:
                    code[i.address - base:i.address - base + 4] = bl(i.address, w)
    return bytes(code)

ENTRY = {'capture': CODE, 'post': CODE + 4, 'inshook': CODE + 8, 'flush': CODE + 12, 'kread': CODE + 16, 'evlog': CODE + 20}

def assemble():
    ks = keystone.Ks(keystone.KS_ARCH_ARM, keystone.KS_MODE_THUMB)
    enc, _ = ks.asm(ASM, CODE)
    code = fix_abs_calls(bytes(enc), CODE)
    md = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_THUMB)
    md.skipdata = True
    ins = list(md.disasm(code, CODE))
    addrs = {i.address: i for i in ins}
    # veneers land on the right first instructions
    first = {}
    for name, v in ENTRY.items():
        i = addrs[v]
        assert i.mnemonic == 'b.w', (name, i.mnemonic)
        first[name] = int(i.op_str.lstrip('#'), 0)
    assert addrs[first['capture']].op_str == 'r5, #3'
    for n in ('post', 'inshook', 'flush', 'kread', 'evlog'):
        assert addrs[first[n]].mnemonic.startswith('push'), n
    # every bl goes to a known absolute routine or to an internal routine start
    starts = {first[n] for n in first}
    for i in ins:
        if i.mnemonic == 'bl':
            t = int(i.op_str.lstrip('#'), 0)
            if t in ABS:
                continue
            assert t in addrs and addrs[t].mnemonic in ('push', 'push.w', 'movw', 'add.w'), ('bad call', hex(i.address), hex(t))
    return code, first

HOOKS = [  # site, original target (None = the scanner type test), our entry
    (0x22CF6, None, 'capture'),
    (0x1F038, OPENKITS, 'post'),
    (0x21662, OPENKITS, 'post'),
    (0x22C54, INSERT, 'inshook'),
    (0xDDCE, PKTICK, 'flush'),
]

def load_official(path):
    """The two update files from the official zip (or a folder holding them), checked."""
    files = {}
    if os.path.isdir(path):
        for name in OFFICIAL:
            files[name] = open(os.path.join(path, name), 'rb').read()
    else:
        z = zipfile.ZipFile(path)
        for n in z.namelist():
            base = os.path.basename(n)
            if base in OFFICIAL:
                files[base] = z.read(n)
    for name, want in OFFICIAL.items():
        if name not in files:
            sys.exit(f'{name} not found in {path}')
        got = hashlib.sha256(files[name]).hexdigest()
        if got != want:
            sys.exit(f'{name}: sha256 {got} is not the official v1.1.00 file')
    return files

def build(official):
    code, first = assemble()
    out = {}
    for name in ('LDSP_UPD.DAT', 'LDSP2UPD.DAT'):
        hdr, app, data, tail = sppack.split(official[name])
        app = bytearray(app)
        o = CODE - BASE
        assert not any(app[o:o + len(code)]) and o + len(code) < len(app), 'code area'
        app[o:o + len(code)] = code
        for site, orig, ent in HOOKS:
            s = site - BASE
            want = bytes.fromhex('032d10da') if orig is None else bl(site, orig)
            assert bytes(app[s:s + 4]) == want, (hex(site), app[s:s + 4].hex())
            app[s:s + 4] = bl(site, ENTRY[ent])
            md = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_THUMB)
            i = next(md.disasm(bytes(app[s:s + 4]), site))
            assert i.mnemonic == 'bl' and int(i.op_str.lstrip('#'), 0) == ENTRY[ent]
        s = EVPTR - BASE
        assert bytes(app[s:s + 4]) == struct.pack('<I', EVHANDLER | 1), ('evptr', app[s:s + 4].hex())
        app[s:s + 4] = struct.pack('<I', ENTRY['evlog'] | 1)
        old = b'LDSP V1.1.00 2025-02-27'
        assert app.count(old) == 2 and len(BANNER) == 10
        app = bytearray(bytes(app).replace(old, b'LDSP V1.1.00 ' + BANNER))
        b = sppack.pack(hdr, bytes(app), data, tail)
        assert sppack.pack(*sppack.split(b)) == b
        out[name] = b
    return out, code, first

if __name__ == '__main__':
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    out, code, first = build(load_official(sys.argv[1]))
    os.makedirs(sys.argv[2], exist_ok=True)
    for n, b in out.items():
        open(os.path.join(sys.argv[2], n), 'wb').write(b)
        print(n, hashlib.sha256(b).hexdigest())
    print(f'{len(code)} bytes of new code at {CODE:#x}..{CODE + len(code):#x}')
