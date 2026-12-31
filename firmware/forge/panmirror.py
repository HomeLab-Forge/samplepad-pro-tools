"""The pan mirror: each input's pan negated on its way to the sound engine, the kit's bytes untouched."""
from .asm import mov32
from .stock import ENGSEND, KITP, NIN, PANTAB, VOICETAB
from .state import PM, PMMAGIC
from .protocol import TAG_MIRROR

PAN_MIRROR = f"""
pmget:
    @ 0.8: r0 = PM; a state without PMMAGIC (power-on garbage, or cleared by the banner) is cleared: mirror off,
    @ nothing to send. Only r0 changes
    push {{r1, r2, lr}}
    {mov32('r0', PM)}
    ldr r1, [r0]
    {mov32('r2', PMMAGIC)}
    cmp r1, r2
    beq pg_out
    str r2, [r0]
    movs r1, #0
    str r1, [r0, #4]
    str r1, [r0, #8]
    str r1, [r0, #12]
pg_out:
    pop {{r1, r2, pc}}

pmon:
    @ 0.8: r0 = 1 while the mirror is on, else 0. Only r0 changes
    push {{lr}}
    bl pmget
    ldrb r0, [r0, #4]
    and r0, r0, #1
    pop {{pc}}

pan0:
    @ 0.8: in place of the stock's `ldrsb.w r0, [r0, #3]` (0x2922C): the input's pan, negated while the mirror is on
    ldrsb.w r0, [r0, #3]
    b pmneg
pan6:
    @ 0.8: 0x28A8E, `ldrsb.w r0, [r6, #3]`
    ldrsb.w r0, [r6, #3]
    b pmneg
pan5:
    @ 0.8: 0x2A346, `ldrsb.w r0, [r5, #3]`
    ldrsb.w r0, [r5, #3]
pmneg:
    @ r0 = -r0 while the mirror is on (garbage state: off). Only r0, r1 and ip change (each site loads r1 next) and the
    @ flags (each site's next instruction sets them)
    {mov32('r1', PM)}
    ldr ip, [r1]
    ldrb r1, [r1, #4]
    tst r1, #1
    beq pn_out
    {mov32('r1', PMMAGIC)}
    cmp ip, r1
    bne pn_out
    rsbs r0, r0, #0
pn_out:
    bx lr

pmswitch:
    @ 0.8: (source 0 the hotkey, 1 SysEx) the mirror switches, m(on, source) is logged and the kit's pans are to be
    @ sent again (pmsend, on this and the next passes)
    push {{r4, r5, r6, lr}}
    mov r5, r0
    bl pmget
    mov r4, r0
    ldrb r1, [r4, #4]
    eor r1, r1, #1
    and r1, r1, #1
    strb r1, [r4, #4]
    movs r0, #1
    strb r0, [r4, #5]
    mov r2, r5
    movs r0, #{TAG_MIRROR}
    bl log
    pop {{r4, r5, r6, pc}}

pmsend:
    @ 0.8, every vloop pass: after a switch, once a kit is there and not loading, each input's pan goes to the sound
    @ engine as the stock pan edit sends it (0x291FA: F4 [0x20, voice, 2, PANTAB[4 + pan]] F7), the pan negated while
    @ the mirror is on, from the kit's own bytes. A kit that loads meanwhile sends its block through the pan hooks
    push {{r4, r5, r6, r7, r8, lr}}
    bl pmget
    mov r4, r0
    ldrb r0, [r4, #5]
    cbz r0, ps_out
    {mov32('r6', KITP)}
    ldr r6, [r6]
    cbz r6, ps_out
    ldrb r0, [r6, #8]
    cmp r0, #2
    beq ps_out
    ldr r6, [r6]
    cbz r6, ps_out
    adds r6, #0x12
    movs r0, #0
    strb r0, [r4, #5]
    movs r5, #0
    {mov32('r7', VOICETAB)}
    {mov32('r8', PANTAB)}
ps_in:
    movs r0, #0x20
    strb r0, [r4, #12]
    ldrb r0, [r7, r5]
    strb r0, [r4, #13]
    movs r0, #2
    strb r0, [r4, #14]
    ldrsb.w r0, [r6, #3]
    bl pmneg
    adds r0, #4
    ldrb.w r0, [r8, r0]
    strb r0, [r4, #15]
    movs r2, #4
    add.w r1, r4, #12
    movs r0, #6
    bl #{ENGSEND:#x}
    adds r6, #14
    adds r5, #1
    cmp r5, #{NIN}
    blo ps_in
ps_out:
    pop {{r4, r5, r6, r7, r8, pc}}
"""
