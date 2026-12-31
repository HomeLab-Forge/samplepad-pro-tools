"""SysEx: metrics and the hit stream from each hit, and the events a change of state sends."""
from .asm import mov32
from .stock import KITP, KIT_LOAD, KREQ, NIN
from .state import HQN, MX, MXHQ, MXMAGIC, MXMET, VS, VS2, V_LAYERB
from .protocol import EVFIELDS, EVMIN, HQMIN

EVENTS = f"""
mxhit:
    @ from velhook in the timer 1 interrupt: (input, velocity). Counts the hit in the metrics; with the
    @ metronome's 16th count (H_FLAGS flag 4, from hitbpm just before) in time or out of time and |surplus|; and with the
    @ stream on queues it for mxpoll. Nothing here sends: the main loop does
    push {{r4, r5, r6, r7, r8, r9, lr}}
    {mov32('r4', MX)}
    ldr r2, [r4]
    {mov32('r3', MXMAGIC)}
    cmp r2, r3
    bne mh_out
    cmp r0, #{NIN}
    bhs mh_out
    mov r5, r0
    mov r6, r1
    add.w r7, r4, #{MXMET - MX}
    add.w r7, r7, r5, lsl #4
    ldrh r0, [r7]
    adds r0, #1
    strh r0, [r7]
    ldr r0, [r7, #8]
    add r0, r6
    str r0, [r7, #8]
    ldrb r0, [r7, #6]
    cmp r6, r0
    bls mh_vm
    strb r6, [r7, #6]
mh_vm:
    @ a branch, not an IT block: the test emulator carries a skipped IT condition into the next block
    movs r8, #0
    movs r9, #0
    cmp r5, #12
    bhs mh_ly
    mov r0, r5
    cmp r5, #8
    blo mh_g
    subs r0, r5, #1
    cmp r5, #10
    it lo
    movlo r0, #8
mh_g:
    {mov32('r1', VS2)}
    adds r2, r1, r0
    ldrb.w r2, [r2, #44]
    tst r2, #4
    beq mh_ly
    add.w r3, r1, #22
    ldrh.w r9, [r3, r0, lsl #1]
    movs r8, #1
    sbfx r0, r9, #0, #10
    cmp r0, #0
    it lt
    rsblt r0, r0, #0
    ldr r1, [r7, #12]
    add r1, r0
    str r1, [r7, #12]
    tst r2, #2
    beq mh_in
    orr r8, r8, #2
    ldrh r0, [r7, #4]
    adds r0, #1
    strh r0, [r7, #4]
    b mh_ly
mh_in:
    ldrh r0, [r7, #2]
    adds r0, #1
    strh r0, [r7, #2]
mh_ly:
    @ the layer: bit 'input' of V_LAYERB (lyset): 1 B alone
    {mov32('r1', VS + V_LAYERB)}
    lsrs r0, r5, #3
    ldrb r0, [r1, r0]
    and r1, r5, #7
    lsrs r0, r1
    and r3, r0, #1
    ldrb r0, [r4, #4]
    tst r0, #1
    beq mh_out
    ldrb r0, [r4, #12]
    ldrb r1, [r4, #13]
    adds r2, r0, #1
    and r2, r2, #{HQN - 1}
    cmp r2, r1
    bne mh_q
    ldrb r0, [r4, #7]
    cmp r0, #255
    it lo
    addlo r0, #1
    strb r0, [r4, #7]
    b mh_out
mh_q:
    add.w r1, r4, #{MXHQ - MX}
    add.w r1, r1, r0, lsl #3
    strb r5, [r1]
    strb r6, [r1, #1]
    strb r3, [r1, #2]
    strb r8, [r1, #3]
    strh r9, [r1, #4]
    strb r2, [r4, #12]
mh_out:
    pop {{r4, r5, r6, r7, r8, r9, pc}}

mxpoll:
    @ every vloop pass: the kit select bypass ends with its request; the load time; one event per pass for a
    @ field whose value changed since it was last sent (events on); up to two queued hits (stream on). Events and
    @ hits wait while the reply ring is short of room (EVMIN, HQMIN packets), so replies are never crowded out
    push {{r4, r5, r6, r7, lr}}
    bl mxget
    mov r4, r0
    movs r0, #0
    strb r0, [r4, #6]
    ldrb r0, [r4, #5]
    cbz r0, mp_load
    {mov32('r1', KREQ)}
    ldrb r1, [r1]
    cbz r1, mp_byp
    cmp r1, #4
    bne mp_load
mp_byp:
    movs r0, #0
    strb r0, [r4, #5]
mp_load:
    {mov32('r5', KITP)}
    ldr r5, [r5]
    cbz r5, mp_ev
    ldrb r6, [r5, #{KIT_LOAD}]
    ldrb r7, [r4, #14]
    cmp r6, r7
    beq mp_ev
    strb r6, [r4, #14]
    cmp r6, #2
    bne mp_ld3
    bl now
    str r0, [r4, #0x10]
    b mp_ev
mp_ld3:
    cmp r7, #2
    bne mp_ev
    cmp r6, #3
    bne mp_ev
    bl now
    ldr r1, [r4, #0x10]
    subs r0, r0, r1
    str r0, [r4, #0x14]
    ldrh r0, [r4, #0x18]
    adds r0, #1
    strh r0, [r4, #0x18]
mp_ev:
    @ events: primed once (the values at the first pass are not news); with events off the values are kept up to date
    @ silently, so turning them on sends only what changes from then. r5: 0 send, 1 silent, 2 wait
    movs r5, #0
    bl rrfree
    cmp r0, #{EVMIN}
    bhs mp_e0
    movs r5, #2
mp_e0:
    ldrb r0, [r4, #4]
    lsls r0, r0, #30
    bmi mp_ep
    movs r5, #1
mp_ep:
    ldrb r0, [r4, #15]
    cbnz r0, mp_e1
    movs r5, #1
    strb r5, [r4, #15]
mp_e1:
    movs r6, #1
mp_el:
    mov r0, r6
    bl evval
    mov r7, r0
    lsls r1, r6, #1
    adds r1, #0x20
    ldrh r2, [r4, r1]
    cmp r2, r7
    beq mp_en
    cmp r5, #2
    beq mp_en
    strh r7, [r4, r1]
    cbnz r5, mp_en
    movs r0, #0x65
    bl rstart
    mov r0, r6
    bl rbyte
    mov r0, r7
    bl r14
    bl rsend
    movs r5, #2
mp_en:
    adds r6, #1
    cmp r6, #{len(EVFIELDS) + 1}
    blo mp_el
    @ the hit stream
    ldrb r0, [r4, #4]
    lsls r0, r0, #31
    bne mp_hs
    ldrb r0, [r4, #12]
    strb r0, [r4, #13]
    b mp_out
mp_hs:
    movs r6, #2
mp_hl:
    ldrb r0, [r4, #13]
    ldrb r1, [r4, #12]
    cmp r0, r1
    beq mp_out
    bl rrfree
    cmp r0, #{HQMIN}
    blo mp_out
    ldrb r0, [r4, #13]
    add.w r7, r4, #{MXHQ - MX}
    add.w r7, r7, r0, lsl #3
    adds r0, #1
    and r0, r0, #{HQN - 1}
    strb r0, [r4, #13]
    movs r0, #0x68
    bl rstart
    ldrb r0, [r7]
    adds r0, #1
    bl rbyte
    ldrb r0, [r7, #1]
    bl rbyte
    ldrb r0, [r7, #2]
    bl rbyte
    ldrb r0, [r7, #3]
    bl rbyte
    ldrh r5, [r7, #4]
    lsrs r0, r5, #10
    bl rbyte
    sbfx r0, r5, #0, #10
    add.w r0, r0, #512
    bl r14
    bl rsend
    subs r6, #1
    bne mp_hl
mp_out:
    bl xpoll
    pop {{r4, r5, r6, r7, pc}}
"""
