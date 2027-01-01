"""The test hooks behind SysEx 70..72: keys injected into the key scanner, the framebuffer dumped in bands."""
from .asm import mov32
from .stock import KEYPTR, KEYSCAN
from .state import X10, X10MAGIC, XBAND, XSNAP, X_DB, X_DL, X_DLON, X_DN, X_DSRC, X_INJ, X_KEYB, X_MSG, X_SFR
from .protocol import C_SCREEN, XRING

TEST_HOOKS = f"""
xget:
    @ r0 = X10; a state without X10MAGIC (power-on garbage, or cleared by the banner) is cleared: no keys
    @ injected, no velocity pending, no screen dump. Only r0 changes
    push {{r1, r2, r3, lr}}
    {mov32('r0', X10)}
    ldr r1, [r0]
    {mov32('r2', X10MAGIC)}
    cmp r1, r2
    beq xz_out
    movs r1, #0
    movs r3, #{X_KEYB}
xz_l:
    subs r3, #4
    str r1, [r0, r3]
    bne xz_l
    str r2, [r0]
xz_out:
    pop {{r1, r2, r3, pc}}

keyscan:
    @ in place of the key scanner's call (0x14F2E; the main, USB storage and factory test loops). With keys injected the
    @ scanner reads the raw byte OR them: KEYPTR points at a copy for the call. A timed injection ends here, so it
    @ ends in any loop. Nothing injected: the stock call alone. A USB storage stay started by command ends here too (udleave)
    push {{r4, r5, r6, lr}}
    bl udleave
    cbnz r0, kj_out
    bl xget
    mov r4, r0
    ldrb r0, [r4, #{X_INJ}]
    cbz r0, kj_plain
    ldrb r0, [r4, #{X_DLON}]
    cbz r0, kj_inj
    bl now
    ldr r1, [r4, #{X_DL}]
    subs r0, r0, r1
    bmi kj_inj
    movs r0, #0
    strb r0, [r4, #{X_INJ}]
    strb r0, [r4, #{X_DLON}]
kj_plain:
    bl #{KEYSCAN:#x}
kj_out:
    pop {{r4, r5, r6, pc}}
kj_inj:
    {mov32('r5', KEYPTR)}
    ldr r6, [r5]
    ldrb r0, [r6]
    ldrb r1, [r4, #{X_INJ}]
    orrs r0, r1
    strb r0, [r4, #{X_KEYB}]
    add.w r0, r4, #{X_KEYB}
    str r0, [r5]
    bl #{KEYSCAN:#x}
    str r6, [r5]
    pop {{r4, r5, r6, pc}}

xpack:
    @ (bytes, out, n) -> r0 past the last byte written: 7 bytes at a time as their top bits (bit i = byte i's
    @ bit 7), then the 7 bytes' low 7 bits; the last group shorter
    push {{r4, r5, r6, lr}}
xpk_g:
    cbz r2, xpk_out
    mov r4, r1
    adds r1, #1
    movs r5, #0
    movs r6, #0
xpk_b:
    ldrb r3, [r0], #1
    lsr.w r12, r3, #7
    lsl.w r12, r12, r6
    orr.w r5, r5, r12
    and r3, r3, #0x7f
    strb r3, [r1], #1
    adds r6, #1
    subs r2, #1
    beq xpk_e
    cmp r6, #7
    blo xpk_b
xpk_e:
    strb r5, [r4]
    b xpk_g
xpk_out:
    mov r0, r1
    pop {{r4, r5, r6, pc}}

xband:
    @ (band 0..14) -> r0 1 sent, 0 no room yet: F0 7D 53 seq 'r' 72 00 band, the frame counter u14, the band's
    @ 240 framebuffer bytes packed (xpack), F7, to where the dump was asked from. Room: XRING reply-ring packets (an
    @ event's kept free), or the whole message in the 5-pin out queue
    push {{r4, r5, r6, lr}}
    mov r5, r0
    bl xget
    mov r4, r0
    ldrb r0, [r4, #{X_DSRC}]
    cmp r0, #1
    beq xb_din
    bl rrfree
    cmp r0, #{XRING}
    blo xb_no
    b xb_go
xb_din:
    bl dinfree
    cmp r0, #{XBAND}
    blo xb_no
xb_go:
    bl rhead
    add.w r6, r4, #{X_MSG}
    str r0, [r6]
    movw r0, #{0x72 | C_SCREEN << 8}
    orr r0, r0, r5, lsl #24
    str r0, [r6, #4]
    ldrh r0, [r4, #{X_SFR}]
    ubfx r1, r0, #7, #7
    strb r1, [r6, #8]
    and r0, r0, #0x7f
    strb r0, [r6, #9]
    {mov32('r0', XSNAP)}
    movs r2, #240
    muls r5, r2
    add r0, r5
    add.w r1, r6, #10
    bl xpack
    movs r1, #0xf7
    strb r1, [r0]
    subs r1, r0, r6
    adds r1, #1
    mov r0, r6
    ldrb r3, [r4, #{X_DSRC}]
    bl rout
    movs r0, #1
    pop {{r4, r5, r6, pc}}
xb_no:
    movs r0, #0
    pop {{r4, r5, r6, pc}}

xpoll:
    @ from mxpoll and the screen command: the screen dump's next band, when there is room for it
    push {{r4, lr}}
    bl xget
    mov r4, r0
    ldrb r0, [r4, #{X_DN}]
    cbz r0, xq_out
    ldrb r0, [r4, #{X_DB}]
    bl xband
    cbz r0, xq_out
    ldrb r0, [r4, #{X_DB}]
    adds r0, #1
    strb r0, [r4, #{X_DB}]
    ldrb r0, [r4, #{X_DN}]
    subs r0, #1
    strb r0, [r4, #{X_DN}]
xq_out:
    pop {{r4, pc}}
"""
