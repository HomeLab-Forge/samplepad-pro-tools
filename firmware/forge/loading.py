"""How far a kit is loaded: load fields and bars, and which layers an input has."""
from .asm import mov32, udiv
from .stock import (
    INTNAMES, KITP, LAYERS, LAYER_B, LAYER_ON, LAYER_REC, LDDONE, LDSTATE, LDTOTAL, NIN, NINT, PADP, PAD_NOW)
from .tuning import WSTEP
from .layout import KBAR, PBAR
from .font import LFW

LOAD_FIELDS = f"""
sidelvl:
    @ (first input, inputs, last velocity, full width) -> r0 bar width, r1 non-zero while loading: while any of
    @ them is still to load, the group's load progress over its present layers (an input's own percent
    @ from lstate, 100 once loaded, weighted by its layers), else the velocity
    push {{r1, r2, r3, r4, r5, r6, r7, lr}}
    mov r4, r0
    adds r5, r0, r1
    movs r6, #0
    movs r7, #0
    str r6, [sp]
sl_in:
    @ r6 the layers, r7 their percents, [sp] non-zero (r5) once one is loading
    mov r0, r4
    bl lstate
    movs r3, #100
    adds r0, #1
    beq sl_acc
    mov r3, r2
    str r5, [sp]
sl_acc:
    mov r0, r4
    bl lweight
    add r6, r0
    muls r0, r3
    add r7, r0
    adds r4, #1
    cmp r4, r5
    blo sl_in
    pop {{r1, r2, r3}}
    @ r7 / r0 of the full width: the percents of 100 x layers, or the velocity of 127
    movs r0, #100
    muls r0, r6
    cbnz r1, sl_w
    mov r7, r2
    movs r0, #127
sl_w:
    cbz r0, sl_out
    muls r7, r3
    {udiv('r0', 'r7', 'r0')}
    cmp r0, r3
    it hi
    movhi r0, r3
sl_out:
    pop {{r4, r5, r6, r7, pc}}

lweight:
    @ input -> layers present (0..2), +0x1D of its two records at *(kit + 4) + 0x6C + 0x88 x input. r3 kept
    {mov32('r1', KITP)}
    ldr r1, [r1]
    cbz r1, lw_none
    ldr r1, [r1, #4]
    cbz r1, lw_none
    movs r2, #{LAYER_REC}
    mla r1, r0, r2, r1
    ldrb.w r0, [r1, #{LAYERS + LAYER_ON}]
    cmp r0, #0
    it ne
    movne r0, #1
    ldrb.w r1, [r1, #{LAYERS + LAYER_B + LAYER_ON}]
    cbz r1, lw_out
    adds r0, #1
lw_out:
    bx lr
lw_none:
    movs r0, #0
    bx lr

ldfld:
    @ (first input, inputs, right x, y): a fixed field LFW wide
    @ (the width of 'B.....') ending at the right x, like the tempo. The loader on one of them: its layer
    @ letter at the field's left edge and a dot per 20 % of that layer's file after it ('A', 'A.' ..
    @ 'A.....'); otherwise (waiting) one 2x2 dot stepping over three places across the field (left edge,
    @ middle, right edge), one step per WSTEP ticks, the phase offset by the first input so neighbours differ
    push {{r2, r3, r4, r5, r6, r7, lr}}
    mov r5, r2
    subs r5, #{LFW - 1}
    mov r6, r3
    mov r7, r0
    {mov32('r3', PADP)}
    ldr r3, [r3]
    cbz r3, lf_wait
    ldrb.w r4, [r3, #{PAD_NOW}]
    subs r4, r4, r0
    cmp r4, r1
    bhs lf_wait
    ldrb.w r4, [r3, #0x20d]
    cmp r4, #1
    ite ls
    addls r4, #0x41
    movhi r4, #0x3f
    bl ldots
    @ the letter, r0 dots and the NUL, over the pushed r2 and r3
    mov r3, sp
    strb r4, [r3]
    movs r2, #0x2e
lf_dot:
    adds r3, #1
    subs r0, #1
    bmi lf_end
    strb r2, [r3]
    b lf_dot
lf_end:
    adds r0, #1
    strb r0, [r3]
    mov r0, r5
    mov r1, r6
    mov r2, sp
    bl ptext
    b lf_out
lf_wait:
    bl wphase
    add r0, r7
    movs r1, #3
    {udiv('r2', 'r0', 'r1')}
    mls r0, r2, r1, r0
    movs r1, #{(LFW - 2) // 2}
    muls r0, r1
    add r0, r5
    adds r1, r6, #5
    movs r2, #2
    movs r3, #2
    bl fill
lf_out:
    pop {{r2, r3, r4, r5, r6, r7, pc}}

ldots:
    @ () -> 0..5: a dot per 20 % of the file the loader streams (ldchunk). r0..r2 change
    push {{lr}}
    bl ldchunk
    add.w r0, r1, r1, lsl #2
    {udiv('r0', 'r0', 'r2')}
    pop {{pc}}

ldchunk:
    @ -> r1 the chunks of the streaming file read (LDDONE, 0 unless
    @ LDSTATE is 4, at most the total), r2 its chunks (LDTOTAL; 1, and r1 0, when that is 0). r0 changes
    {mov32('r0', LDTOTAL)}
    ldr r2, [r0]
    {mov32('r0', LDDONE)}
    ldr r1, [r0]
    {mov32('r0', LDSTATE)}
    ldrb r0, [r0]
    cmp r0, #4
    it ne
    movne r1, #0
    cmp r2, #0
    itt eq
    moveq r2, #1
    moveq r1, #0
    cmp r1, r2
    it hi
    movhi r1, r2
    bx lr

wphase:
    @ () -> now() / WSTEP, the waiting dot's step
    push {{lr}}
    bl now
    movw r1, #{WSTEP}
    {udiv('r0', 'r0', 'r1')}
    pop {{pc}}
"""

KIT_BAR = f"""
kitprog:
    @ r0 = width (0..KBAR) of the kit-wide load bar while the kit loads, else -1. Only layers that
    @ exist count (present byte +0x1D of each input's layer record at *(kit + 4) + 0x6C + 0x88 x input
    @ + 0x44 x layer): (layers done + the current layer's chunks done / total) / layers present
    @ one loop over the {2 * NIN} layers, layer n = 2 x input + layer
    push {{r4, r5, r6, r7, lr}}
    bl kloading
    cbz r0, kp_none
    {mov32('r0', PADP)}
    ldr r0, [r0]
    cbz r0, kp_none
    ldrb.w r4, [r0, #{PAD_NOW}]
    ldrb.w r6, [r0, #0x20d]
    cmp r4, #{NIN}
    bhs kp_full
    {mov32('r5', KITP)}
    ldr r5, [r5]
    ldr r5, [r5, #4]
    cbz r5, kp_full
    @ r6 the layer being loaded, r5 at layer 0's present byte, r7 layers present, r4 layers done
    cmp r6, #2
    it hi
    movhi r6, #2
    add.w r6, r6, r4, lsl #1
    adds r5, #{LAYERS + LAYER_ON}
    movs r7, #0
    movs r4, #0
    movs r0, #0
kp_ly:
    ldrb r1, [r5]
    cbz r1, kp_next
    adds r7, #1
    cmp r0, r6
    bhs kp_next
    adds r4, #1
kp_next:
    adds r5, #0x44
    adds r0, #1
    cmp r0, #{2 * NIN}
    blo kp_ly
    cbz r7, kp_full
    @ the current layer's part: chunks done / total while the file streams
    @ (done x total + chunks) x KBAR / (present x total)
    bl ldchunk
    mla r0, r4, r2, r1
    movs r3, #{KBAR}
    muls r0, r3
    muls r2, r7
    {udiv('r0', 'r0', 'r2')}
    cmp r0, #{KBAR}
    bls kp_out
kp_full:
    movs r0, #{KBAR}
kp_out:
    pop {{r4, r5, r6, r7, pc}}
kp_none:
    @ r0 = 0 here
    subs r0, #1
    pop {{r4, r5, r6, r7, pc}}
"""

INPUT_STATE = f"""
inrec:
    @ (input) -> r0 its settings record (0 without a kit or its settings), r1 *KITP. r2, r3 change
    {mov32('r1', KITP)}
    ldr r1, [r1]
    cbz r1, ir_none
    ldr r2, [r1]
    cbz r2, ir_none
    movs r3, #14
    muls r0, r3
    adds r0, #0x12
    add r0, r2
    bx lr
ir_none:
    movs r0, #0
    bx lr

lstate:
    @ pad r0 -> r0 = -1 when the pad is not waiting for its card sample; else
    @ r0 = loading bar width (0..PBAR), r1 = 1 loading now / 0 waiting, r2 = percent (0..99)
    push {{r4, r5, r6, lr}}
    mov r4, r0
    movs r1, #0
    movs r2, #0
    bl kloading
    cbz r0, ls_none
    {mov32('r0', PADP)}
    ldr r0, [r0]
    cbz r0, ls_none
    ldrb.w r3, [r0, #{PAD_NOW}]
    ldrb.w r6, [r0, #0x20d]
    movs r0, #0
    cmp r4, r3
    blo ls_none
    bhi ls_out
    @ r5 = the input's layers: 2 with its layer B there
    movs r5, #1
    {mov32('r0', KITP)}
    ldr r0, [r0]
    ldr r0, [r0, #4]
    cbz r0, ls_nl
    movs r1, #{LAYER_REC}
    mla r0, r4, r1, r0
    ldrb.w r0, [r0, #{LAYERS + LAYER_B + LAYER_ON}]
    cbz r0, ls_nl
    movs r5, #2
ls_nl:
    cmp r6, r5
    bhs ls_full
    bl ldchunk
    mla r1, r6, r2, r1
    muls r5, r2, r5
    movs r0, #{PBAR}
    muls r0, r1
    {udiv('r0', 'r0', 'r5')}
    movs r2, #100
    muls r2, r1
    {udiv('r2', 'r2', 'r5')}
    cmp r2, #99
    bls ls_1
    @ past 99 % r0 is {PBAR} already
ls_full:
    movs r0, #{PBAR}
    movs r2, #99
ls_1:
    movs r1, #1
ls_out:
    pop {{r4, r5, r6, pc}}
ls_none:
    @ r0 = 0 here
    subs r0, #1
    pop {{r4, r5, r6, pc}}

sname:
    @ (input) -> r0 the name of the sample it plays, 0 without one: a built-in sample's from the stock table, a card sample's the
    @ name in its layer record
    push {{r4, lr}}
    mov r4, r0
    bl inrec
    cbz r0, sn_out
    ldrb r2, [r0, #0xd]
    cbnz r2, sn_card
    ldrh r0, [r0]
    cmp r0, #{NINT}
    bhs sn_none
    add.w r0, r0, r0, lsl #1
    {mov32('r2', INTNAMES)}
    ldr.w r0, [r2, r0, lsl #2]
    pop {{r4, pc}}
sn_card:
    ldr r0, [r1, #4]
    cbz r0, sn_out
    movs r2, #{LAYER_REC}
    mla r0, r4, r2, r0
    adds r0, #0x70
    @ layer B's name only when A is not there (+0x1D of the layer records)
    ldrb r2, [r0, #0x19]
    cbnz r2, sn_out
    ldrb.w r3, [r0, #0x5D]
    cbz r3, sn_out
    adds r0, #0x44
sn_out:
    pop {{r4, pc}}
sn_none:
    movs r0, #0
    pop {{r4, pc}}
"""
