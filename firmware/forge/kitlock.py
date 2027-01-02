"""The kit lock, and the short Left+Right press beside it."""
from .asm import mov32
from .stock import FONTST, KEYS, KITNEXT, KITP, KITPREV, KITSEL, KIT_LOAD, KIT_NUM, LDBUSY, TEXT
from .state import LKMAGIC, LOCK
from .tuning import LKHOLD, LKLONG
from .protocol import TAG_LOCK

LOCK_STATE = f"""
lkget:
    @ r0 = LOCK; a state without LKMAGIC (power-on garbage) becomes unlocked and not ready. Only r0 and ip change
    {mov32('r0', LOCK)}
    ldrh ip, [r0, #2]
    sub ip, ip, #{LKMAGIC & 0xFF00}
    cmp ip, #{LKMAGIC & 0xFF}
    it eq
    bxeq lr
    movw ip, #{LKMAGIC}
    strh ip, [r0, #2]
    mov.w ip, #0
    strh ip, [r0]
    bx lr

lklocked:
    @ r0 = 1 while the kit is locked, else 0. Only r0 and ip change
    push {{lr}}
    bl lkget
    ldrb r0, [r0]
    and r0, r0, #1
    pop {{pc}}

kloading:
    @ r0 = 1 while the current kit loads (its flag *kit + 8 is 2), else 0. Only r0 changes
    {mov32('r0', KITP)}
    ldr r0, [r0]
    cbz r0, kl_out
    ldrb r0, [r0, #{KIT_LOAD}]
    cmp r0, #2
    ite eq
    moveq r0, #1
    movne r0, #0
kl_out:
    bx lr

kbusy:
    @ r0 = non-zero while a kit loads, by that flag or by the loader's own state (LDBUSY: from the kit step on): BUF is the
    @ loader's then, so no lesson is read. Only r0 changes
    push {{lr}}
    bl kloading
    cbnz r0, kb_out
    {mov32('r0', LDBUSY)}
    ldrb r0, [r0]
kb_out:
    pop {{pc}}
"""

LOCK_KEYS = f"""
lkpoll:
    @ once a vloop pass. Left+Right physically down (KEYS bits 2 and 3), after they were seen not both down since
    @ start-up (so a power-on hold, the stock factory reset, never switches): a press begins (flags bit 3, now() in
    @ PM + 8) and LKARM is held at LKHOLD; it counts down only once both keys are up. Held LKLONG ticks (1 s): the
    @ lock switches once (bit 4), k(locked, kit number) is logged and with the view off on home the stock kit line is
    @ drawn again (its 'L'). Let go before that (either key up): the pan mirror switches. A press that comes while a
    @ kit loads is the stock's (bit 2: Right with Left held cancels the load) and switches nothing until both are up
    push {{r4, r5, r6, lr}}
    bl lkget
    mov r4, r0
    ldrb r1, [r4]
    {mov32('r2', KEYS)}
    ldrb r2, [r2]
    and r6, r2, #0xC
    cmp r6, #0xC
    beq lp_both
    orr r1, r1, #2
    bic r1, r1, #4
    bic r5, r1, #0x18
    strb r5, [r4]
    and r1, r1, #0x18
    cmp r1, #8
    bne lp_up
    movs r0, #0
    bl pmswitch
lp_up:
    cmp r6, #0
    bne lp_out
    ldrb r1, [r4, #1]
    cmp r1, #0
    beq lp_out
    subs r1, #1
    strb r1, [r4, #1]
    b lp_out
lp_both:
    tst r1, #2
    beq lp_out
    tst r1, #4
    bne lp_out
    tst r1, #8
    bne lp_held
    ldrb r2, [r4, #1]
    cbnz r2, lp_hold
    bl kloading
    cbz r0, lp_new
    orr r1, r1, #4
    strb r1, [r4]
    b lp_out
lp_new:
    orr r1, r1, #8
    strb r1, [r4]
    bl now
    mov r5, r0
    bl pmget
    str r5, [r0, #8]
    b lp_hold
lp_held:
    tst r1, #0x10
    bne lp_hold
    bl now
    mov r5, r0
    bl pmget
    ldr r1, [r0, #8]
    subs r5, r5, r1
    movw r1, #{LKLONG}
    cmp r5, r1
    blo lp_hold
    ldrb r1, [r4]
    orr r1, r1, #0x10
    eor r1, r1, #1
    strb r1, [r4]
    and r1, r1, #1
    movs r2, #0
    {mov32('r0', KITP)}
    ldr r0, [r0]
    cbz r0, lp_log
    add.w r0, r0, #0x7000
    ldrb.w r2, [r0, #{KIT_NUM - 0x7000}]
    adds r2, #1
lp_log:
    movs r0, #{TAG_LOCK}
    bl log
    bl homeln
lp_hold:
    movs r2, #{LKHOLD}
    strb r2, [r4, #1]
lp_out:
    pop {{r4, r5, r6, pc}}
"""

KIT_CHANGES = f"""
kgnext:
    @ the kit request state machine's and a page handler's calls of the stock kit steps: nothing while locked
    push {{r4, lr}}
    bl lklocked
    cbnz r0, kg_n
    bl #{KITNEXT:#x}
kg_n:
    pop {{r4, pc}}

kgprev:
    @ the same for the previous kit
    push {{r4, lr}}
    bl lklocked
    cbnz r0, kg_p
    bl #{KITPREV:#x}
kg_p:
    pop {{r4, pc}}

kgsel:
    @ while locked, only the kit a SysEx select asked for (MXBYP = its number + 1) passes; it is cleared then
    push {{r4, lr}}
    mov r4, r0
    bl lklocked
    cbz r0, kg_go
    bl mxget
    ldrb r1, [r0, #5]
    adds r2, r4, #1
    cmp r1, r2
    bne kg_s
kg_go:
    bl mxget
    movs r1, #0
    strb r1, [r0, #5]
    mov r0, r4
    bl #{KITSEL:#x}
kg_s:
    pop {{r4, pc}}

lctext:
    @ the home kit line's card indicator, TEXT(0x68, 0xEF, 0, "C") inverted and right-aligned: "LC" while locked
    push {{r0, r1, r2, r3, r4, lr}}
    bl lkget
    ldrb r4, [r0]
    pop {{r0, r1, r2, r3}}
    sub sp, #8
    tst r4, #1
    beq lc_draw
    movw r3, #0x434C
    str r3, [sp]
    mov r3, sp
lc_draw:
    bl #{TEXT:#x}
    add sp, #8
    pop {{r4, pc}}

lbtext:
    @ the home kit line's built-in kit name; then, while locked, an 'L' where a card kit has its 'L' (left of
    @ the 'C' place), in the same font, inverted and right-aligned at 0xE7 (the text state's inversion and alignment
    @ put back after)
    push {{r4, r5, lr}}
    sub sp, #4
    bl #{TEXT:#x}
    bl lklocked
    cbz r0, lb_out
    {mov32('r4', FONTST)}
    ldrh r5, [r4, #4]
    movw r0, #0x0201
    strh r0, [r4, #4]
    movs r0, #0x4C
    str r0, [sp]
    mov r3, sp
    movs r2, #0
    movs r1, #0xe7
    movs r0, #0x68
    bl #{TEXT:#x}
    strh r5, [r4, #4]
lb_out:
    add sp, #4
    pop {{r4, r5, pc}}
"""
