"""The keys the play view takes over, and the tempo's repeat while Up or Down is held."""
from .asm import mov32
from .stock import (
    FIELD, HELD, HOMELR, KEYNEXT, KEYS, KITNEXT, KITP, KITPREV, KIT_LOAD, K_DOWN, K_LEFT, K_RIGHT, LDBUSY, METRO,
    METROPAGE, NOKEY, PAGE, PAGEST, TEMPODN, TEMPOUP)
from .state import RPTS, SBARM, V_LATCH, V_LEAVE, V_ON, V_REDRAW, V_UPRIGHT
from .tuning import RPTDLY, RPTEXP, RPTFASTN, RPTIV, RPTIVF

KEY_EVENT = f"""
evlog:
    @ in place of the key dispatcher's bl KEYNEXT (r4 = the event): the play view's keys, then the stock routine
    push {{r4, lr}}
    bl vkey
    pop.w {{r4, lr}}
    {mov32('ip', KEYNEXT | 1)}
    bx ip
"""

TEMPO_REPEAT = f"""
tempo_rpt:
    @ (r4 = VS) with the view on home and the metronome on, a lone Up or Down held (KEYS, no other key)
    @ steps the tempo through the stock handlers RPTDLY ticks after the press, then every RPTIV, every RPTIVF
    @ after RPTFASTN steps. Once one has stepped, the click the release queues is swallowed in vkey (until
    @ RPTEXP after the release). Up+Down (the boost) and Up+Right never count: not lone. Changes r0..r3, ip
    push {{r5, lr}}
    {mov32('r5', RPTS)}
    {mov32('r0', KEYS)}
    ldrb r0, [r0]
    and r0, r0, #0xF
    cmp r0, #1
    beq rp_key
    cmp r0, #2
    beq rp_key
rp_none:
    ldrb r2, [r5]
    cmp r2, #0
    beq rp_out
    tst r2, #0x7F
    beq rp_wait
    ands r2, r2, #0x80
    strb r2, [r5]
    beq rp_out
    bl now
    add.w r0, r0, #{RPTEXP}
    strh r0, [r5, #1]
    pop {{r5, pc}}
rp_wait:
    bl now
    ldrh r1, [r5, #1]
    subs r0, r0, r1
    sxth r0, r0
    cmp r0, #0
    blt rp_out
    movs r0, #0
    strb r0, [r5]
    pop {{r5, pc}}
rp_key:
    ldrb r1, [r4, #{V_ON}]
    cmp r1, #1
    bne rp_none
    {mov32('r1', PAGE)}
    ldrb r1, [r1]
    cmp r1, #0
    bne rp_none
    {mov32('r1', METRO)}
    ldrb r1, [r1]
    cmp r1, #1
    bne rp_none
    {mov32('r1', SBARM)}
    ldrb r1, [r1]
    cmp r1, #0
    bne rp_none
    ldrb r2, [r5]
    and r1, r2, #0x7F
    cmp r1, r0
    beq rp_held
    strb r0, [r5]
    movs r0, #0
    strb r0, [r5, #3]
    bl now
    add.w r0, r0, #{RPTDLY}
    strh r0, [r5, #1]
    pop {{r5, pc}}
rp_held:
    bl now
    ldrh r1, [r5, #1]
    subs r1, r0, r1
    sxth r1, r1
    cmp r1, #0
    blt rp_out
    ldrb r1, [r5, #3]
    cmp r1, #{RPTFASTN}
    bhs rp_fast
    adds r1, #1
    strb r1, [r5, #3]
    add.w r0, r0, #{RPTIV}
    b rp_next
rp_fast:
    add.w r0, r0, #{RPTIVF}
rp_next:
    strh r0, [r5, #1]
    ldrb r2, [r5]
    orr r2, r2, #0x80
    strb r2, [r5]
    movs r0, #1
    strb r0, [r4, #{V_REDRAW}]
    and r2, r2, #0x7F
    cmp r2, #1
    bne rp_dn
    bl #{TEMPOUP:#x}
    pop {{r5, pc}}
rp_dn:
    bl #{TEMPODN:#x}
rp_out:
    pop {{r5, pc}}
"""

VIEW_KEYS = f"""
vkey:
    @ (r4 = the event: its type at +0, the key at +1): a key the play view, training or a shortcut takes is swallowed by
    @ making the key 0xFF, which no page knows. Types: 0 a press, 1 a click (the release) or a repeat, 2 a second key while
    @ one is held, 4 held
    push {{r4, r5, r6, lr}}
    bl vsget
    mov r5, r0
    ldrb r1, [r4]
    ldrb r2, [r4, #1]
    {mov32('r3', HELD)}
    ldrb r3, [r3]
    @ latch: after a toggle, events are swallowed while a key is still held; once none
    @ is held it is over (the firmware queues no click after a combination, 0x100001A5)
    ldrb r6, [r5, #{V_LATCH}]
    cbz r6, vk_main
    cmp r3, #{NOKEY}
    bne vk_swa
    movs r6, #0
    strb r6, [r5, #{V_LATCH}]
vk_main:
    @ the training screens take every key; while a lesson runs, Left + Down
    bl trkey
    cbnz r0, vk_swa
    @ Up+Down is read from the scanner's raw key bits (KEYS, bit k = key k down), not from
    @ HELD: on home Up/Down need not be "held" keys, so the stock queues no combination event for
    @ them on the unit. vloop acts on the press; here every Up/Down event is swallowed while both are
    @ down and until SBARM has run out
    cmp r2, #{K_DOWN}
    bhi vk_nud
    {mov32('r0', SBARM)}
    ldrb r0, [r0]
    cbnz r0, vk_swa
    {mov32('r0', KEYS)}
    ldrb r0, [r0]
    and r0, r0, #3
    cmp r0, #3
    beq vk_swa
vk_nud:
    @ Left+Right (the kit lock, the pan mirror), read from the raw key bits like Up+Down; vloop acts on it. Every event
    @ is swallowed while both are down and until LKARM has run out, unless the press came while a kit loaded
    @ (flags bit 2): then the stock's Right with Left held cancels the load. Not ready (bit 1 clear: held since
    @ power-on, the stock factory reset) passes everything
    cmp r2, #{K_RIGHT}
    blo vk_nlr
    cmp r2, #{K_LEFT}
    bhi vk_nlr
    bl lkget
    ldrb r6, [r0]
    tst r6, #4
    bne vk_nlr
    ldrb r0, [r0, #1]
    cbnz r0, vk_swa
    tst r6, #2
    beq vk_nlr
    {mov32('r0', KEYS)}
    ldrb r0, [r0]
    and r0, r0, #0xC
    cmp r0, #0xC
    bne vk_lkblk
    bl kloading
    cbnz r0, vk_nlr
vk_swa:                   @ vk_swa, vk_swb: a b vk_swallow in narrow reach of the branches before it
    b vk_swallow
vk_lkblk:
    @ locked: a Left/Right click (or repeat) that would change the kit does nothing. With the view on, on home,
    @ Left/Right are the kit keys whatever the cursor field; elsewhere the click is dropped when the
    @ page's handler for it is the stock kit step (0x1580F / 0x15673: the home kit field, and pages that reuse it)
    tst r6, #1
    beq vk_nlr
    cmp r1, #1
    bne vk_nlr
    ldrb r0, [r5, #{V_ON}]
    cmp r0, #1
    bne vk_lktab
    {mov32('r0', PAGE)}
    ldrb r0, [r0]
    cbz r0, vk_swb
vk_lktab:
    {mov32('r0', PAGEST)}
    cmp r2, #{K_RIGHT}
    ite eq
    ldreq r0, [r0, #0x20]
    ldrne r0, [r0, #0x24]
    {mov32('r6', KITNEXT | 1)}
    cmp r0, r6
    beq vk_swb
    {mov32('r6', KITPREV | 1)}
    cmp r0, r6
    beq vk_swb
vk_nlr:
    @ Up+Right on home, view on or off (the stock has no such shortcut: it arrives as type 2, the
    @ second key while the other is held, and the pages ignore it). Short: armed here, the metronome is
    @ switched when both keys are up (vloop), so that holding on is not a switch too. Held (type 4):
    @ the stock metronome page (Options -> Metronome), the pending switch dropped
    cmp r1, #2
    beq vk_ur
    cmp r1, #4
    bne vk_nur
vk_ur:
    {mov32('r0', PAGE)}
    ldrb r0, [r0]
    cbnz r0, vk_nur
    cbnz r2, vk_ur1
    cmp r3, #{K_RIGHT}
    beq vk_urok
    b vk_nur
vk_ur1:
    cmp r2, #{K_RIGHT}
    bne vk_nur
    cbnz r3, vk_nur
vk_urok:
    cmp r1, #4
    beq vk_urlong
    movs r0, #1
    strb r0, [r5, #{V_UPRIGHT}]
vk_swb:
    b vk_swallow
vk_urlong:
    movs r0, #0
    strb r0, [r5, #{V_UPRIGHT}]
    @ the Options entry (0x16CCE) refuses while byte 0x10002AA4 is set; so do we
    {mov32('r0', LDBUSY)}
    ldrb r0, [r0]
    cmp r0, #0
    bne vk_swallow
    bl fbclear
    movs r0, #1
    strb r0, [r5, #{V_REDRAW}]
    bl #{METROPAGE:#x}
    b vk_swallow
vk_nur:
    cmp r2, #{K_DOWN}
    bne vk_other
    cmp r1, #1
    beq vk_other
    cmp r1, #2
    bhi vk_other
    cmp r3, #{K_LEFT}
    bne vk_other
    ldrb r6, [r5, #{V_ON}]
    cmp r6, #1
    beq vk_off
    movs r6, #1
    strb r6, [r5, #{V_ON}]
    strb r6, [r5, #{V_REDRAW}]
    b vk_latch
vk_other:
    @ with the view on only the combo closes it. On a page other than home everything passes.
    @ Other combinations and long holds pass (Up+Left held: Options); the grid is
    @ cleared first so a page the stock opens draws on a clean screen (the grid comes back
    @ on the next check if it stays on home). Left/Right pass; Up/Down presses are swallowed and
    @ their clicks and repeats step the metronome tempo through the stock handlers while it is on.
    ldrb r6, [r5, #{V_ON}]
    cmp r6, #1
    bne vk_out
    {mov32('r0', PAGE)}
    ldrb r0, [r0]
    cmp r0, #0
    bne vk_out
    cmp r1, #2
    blo vk_one
    push {{r1, r2, r3}}
    bl fbclear
    pop {{r1, r2, r3}}
    movs r0, #1
    strb r0, [r5, #{V_REDRAW}]
    b vk_out
vk_one:
    cmp r2, #2
    bhs vk_lr
    cbz r1, vk_swallow
    @ a click after our own repeat stepped (the release, or a stock repeat while held) is swallowed, no step
    {mov32('r0', RPTS)}
    ldrb r6, [r0]
    tst r6, #0x80
    beq vk_norpt
    tst r6, #0x7F
    itt eq
    moveq r6, #0
    strbeq r6, [r0]
    b vk_swallow
vk_norpt:
    {mov32('r0', METRO)}
    ldrb r0, [r0]
    cmp r0, #1
    bne vk_swallow
    cbnz r2, vk_dn
    bl #{TEMPOUP:#x}
    b vk_tlog
vk_dn:
    bl #{TEMPODN:#x}
vk_tlog:
    movs r0, #1
    strb r0, [r5, #{V_REDRAW}]
    b vk_swallow
vk_lr:
    @ Left / Right with the view on always switch kits: the home page acts on its cursor field (FIELD;
    @ 0 the kit), so a click finds the cursor moved to the kit field and the kit handlers installed (HOMELR)
    @ before the dispatcher reads them. Not while a kit loads (the stock has its no-ops installed then)
    cmp r1, #1
    bne vk_out
    {mov32('r0', FIELD)}
    ldrb r6, [r0]
    cbz r6, vk_out
    {mov32('r6', KITP)}
    ldr r6, [r6]
    cbz r6, vk_out
    ldrb r6, [r6, #{KIT_LOAD}]
    cmp r6, #2
    beq vk_out
    ldrb r6, [r0]
    strb r6, [r0, #1]
    movs r6, #0
    strb r6, [r0]
    push {{r1, r2, r3}}
    bl #{HOMELR:#x}
    pop {{r1, r2, r3}}
    movs r0, #1
    strb r0, [r5, #{V_REDRAW}]
    b vk_out
vk_off:
    movs r6, #0
    strb r6, [r5, #{V_ON}]
    movs r6, #1
    strb r6, [r5, #{V_LEAVE}]
vk_latch:
    movs r6, #0
    cmp r3, #{NOKEY}
    it ne
    movne r6, #1
    strb r6, [r5, #{V_LATCH}]
vk_swallow:
    movs r6, #0xff
    strb r6, [r4, #1]
vk_out:
    pop {{r4, r5, r6, pc}}
"""
