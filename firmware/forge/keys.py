"""The keys the play view takes over, and the tempo's repeat while Up or Down is held."""
from .asm import mov32
from .stock import (
    FIELD, HELD, HOMELR, KEYNEXT, KEYS, KITNEXT, KITP, KITPREV, KIT_LOAD, K_DOWN, K_LEFT, K_RIGHT, LDBUSY, LEFTDOWN,
    METRO, METROPAGE, METROSTART, METROSTOP, NOKEY, PAGE, PAGEST, TEMPODN, TEMPOUP, UPRIGHT)
from .state import RPTS, SBARM, T_HOLD, T_MODE, UR_F, V_LATCH, V_LEAVE, V_ON, V_REDRAW
from .tuning import LKLONG, RPTDLY, RPTEXP, RPTFASTN, RPTIV, RPTIVF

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
    @ nor the key that is left of a Left + Down or Up + Right still being let go
    mov r3, r0
    bl trget
    ldrb r1, [r0, #{T_HOLD}]
    ldrb.w r2, [r0, #{UR_F}]
    orrs r1, r2
    mov r0, r3
    tst r1, #2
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

COMBINATIONS = f"""
chord:
    @ (r0 = a combination's state: a flags byte, at + 3 the word now() when its press began; r1 = its two keys as KEYS bits)
    @ once a vloop pass -> r0: 3 a press begins, 2 held LKLONG (every pass until the caller sets bit 2), 1 let go before
    @ that, both keys up, 0 nothing; r1 = the flags before. It reads the scanner's raw key bits: the stock queues one event for
    @ these pairs, at the press, and none for a hold (that is for Up+Left and Down+Right only, its table at 0x100001B6).
    @ Flags: bit 0 ready (at most one key was down: not held since power-on, nor what is left of three keys), 1 a press is
    @ on, until both keys are up, 2 it has acted, 3 one key is up: pressed again (a bounce) the second starts over, 4 the
    @ caller's. A third key cancels the press. r2, r3, ip change
    push {{r4, r5, r6, lr}}
    mov r4, r0
    mov r5, r1
    {mov32('r6', KEYS)}
    ldrb r6, [r6]
    and r6, r6, #0xF
    ldrb r3, [r4]
    tst r3, #2
    bne ch_on
    cmp r6, r5
    beq ch_new
    subs r0, r6, #1
    ands r0, r6
    ite eq
    moveq r3, #1
    movne r3, #0
ch_flags:
    strb r3, [r4]
ch_none:
    movs r0, #0
    pop {{r4, r5, r6, pc}}
ch_new:
    tst r3, #1
    beq ch_none
    movs r3, #3
    strb r3, [r4]
    bl now
    str.w r0, [r4, #3]
    movs r0, #3
    pop {{r4, r5, r6, pc}}
ch_on:
    cmp r6, r5
    beq ch_both
    ands r6, r5
    beq ch_up
    cmp r6, r5
    ite eq
    orreq r3, r3, #4
    orrne r3, r3, #8
    b ch_flags
ch_up:
    movs r0, #1
    strb r0, [r4]
    mov r1, r3
    tst r3, #4
    it ne
    movne r0, #0
    pop {{r4, r5, r6, pc}}
ch_both:
    tst r3, #8
    beq ch_held
    bic r3, r3, #8
    strb r3, [r4]
    bl now
    str.w r0, [r4, #3]
    b ch_none
ch_held:
    tst r3, #4
    bne ch_none
    bl now
    ldr.w r1, [r4, #3]
    subs r0, r0, r1
    movw r1, #{LKLONG}
    cmp r0, r1
    blo ch_none
    movs r0, #2
    pop {{r4, r5, r6, pc}}

chkey:
    @ (r2 = the key of an event) -> r0 1: it belongs to a Left + Down or Up + Right press and is swallowed: from the
    @ scan both are down (the event comes before vloop sees them) until both are up. Flag bit 4: the page's, it passes, as
    @ Up + Right does off home. Only r0 changes
    push {{r1, r2, r3, lr}}
    cmp r2, #{K_LEFT}
    bhi ck_no
    bl trget
    movs r1, #{T_HOLD}
    movs r3, #{LEFTDOWN}
    tst r2, #1
    itt eq
    movweq r1, #{UR_F}
    moveq r3, #{UPRIGHT}
    ldrb r1, [r0, r1]
    tst r1, #0x10
    bne ck_no
    tst r1, #2
    bne ck_yes
    tst r1, #1
    beq ck_no
    {mov32('r0', KEYS)}
    ldrb r0, [r0]
    and r0, r0, #0xF
    cmp r0, r3
    bne ck_no
    cmp r3, #{UPRIGHT}
    bne ck_yes
    {mov32('r0', PAGE)}
    ldrb r0, [r0]
    cbnz r0, ck_no
ck_yes:
    movs r0, #1
    pop {{r1, r2, r3, pc}}
ck_no:
    movs r0, #0
    pop {{r1, r2, r3, pc}}

urpoll:
    @ once a vloop pass: Up + Right on home, view on or off, a shortcut of ours. Short: the metronome switched the way its page's
    @ SWITCH field does, once both keys are up (the engine's answer sets METRO, and the BPM line follows through the redraw
    @ signature). Held LKLONG: the stock metronome page (Options -> Metronome), and nothing when they come up. While a
    @ lesson runs there is no hold: the metronome switches on release however long it was. A press that begins on another
    @ page is the page's, one on a training screen nobody's
    push {{r4, lr}}
    bl trget
    mov r4, r0
    addw r0, r0, #{UR_F}
    movs r1, #{UPRIGHT}
    bl chord
    cbz r0, ur_out
    ldrb r2, [r4, #{T_MODE}]
    {mov32('r3', PAGE)}
    ldrb r3, [r3]
    cmp r0, #2
    blo ur_short
    beq ur_long
    movs r1, #3
    cbz r3, ur_home
    movs r1, #0x17
ur_home:
    cbz r2, ur_set
    cmp r2, #4
    it ne
    orrne r1, r1, #4
ur_set:
    strb.w r1, [r4, #{UR_F}]
    pop {{r4, pc}}
ur_long:
    cmp r2, #4
    beq ur_out
    movs r1, #7
    strb.w r1, [r4, #{UR_F}]
    cbnz r2, ur_out
    cbnz r3, ur_out
    @ the Options entry (0x16CCE) refuses while byte 0x10002AA4 is set; so do we
    {mov32('r0', LDBUSY)}
    ldrb r0, [r0]
    cbnz r0, ur_out
    bl fbclear
    bl vsget
    movs r1, #1
    strb r1, [r0, #{V_REDRAW}]
    bl #{METROPAGE:#x}
    pop {{r4, pc}}
ur_short:
    cbnz r3, ur_out
    {mov32('r0', METRO)}
    ldrb r0, [r0]
    cmp r0, #1
    beq ur_stop
    bl #{METROSTART:#x}
    pop {{r4, pc}}
ur_stop:
    bl #{METROSTOP:#x}
ur_out:
    pop {{r4, pc}}

vtoggle:
    @ the play view on, or off: the screen cleared and the home screen asked for (V_LEAVE)
    push {{lr}}
    bl vsget
    movs r2, #1
    ldrb r1, [r0, #{V_ON}]
    cmp r1, #1
    beq vt_off
    strb r2, [r0, #{V_ON}]
    strb r2, [r0, #{V_REDRAW}]
    pop {{pc}}
vt_off:
    movs r1, #0
    strb r1, [r0, #{V_ON}]
    strb r2, [r0, #{V_LEAVE}]
    pop {{pc}}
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
    @ latch: after training came or went, events are swallowed while a key is still held; once none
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
    @ the keys of Left + Down and Up + Right, which trpoll and urpoll act on
    bl chkey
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
    blo vk_other
    cmp r2, #{K_LEFT}
    bhi vk_other
    bl lkget
    ldrb r6, [r0]
    tst r6, #4
    bne vk_other
    ldrb r0, [r0, #1]
    cbnz r0, vk_swa
    tst r6, #2
    beq vk_other
    {mov32('r0', KEYS)}
    ldrb r0, [r0]
    and r0, r0, #0xC
    cmp r0, #0xC
    bne vk_lkblk
    bl kloading
    cbnz r0, vk_other
vk_swa:                   @ in narrow reach of the branches before it
    b vk_swallow
vk_lkblk:
    @ locked: a Left/Right click (or repeat) that would change the kit does nothing. With the view on, on home,
    @ Left/Right are the kit keys whatever the cursor field; elsewhere the click is dropped when the
    @ page's handler for it is the stock kit step (0x1580F / 0x15673: the home kit field, and pages that reuse it)
    tst r6, #1
    beq vk_other
    cmp r1, #1
    bne vk_other
    ldrb r0, [r5, #{V_ON}]
    cmp r0, #1
    bne vk_lktab
    {mov32('r0', PAGE)}
    ldrb r0, [r0]
    cmp r0, #0
    beq vk_swallow
vk_lktab:
    {mov32('r0', PAGEST)}
    cmp r2, #{K_RIGHT}
    ite eq
    ldreq r0, [r0, #0x20]
    ldrne r0, [r0, #0x24]
    {mov32('r6', KITNEXT | 1)}
    cmp r0, r6
    beq vk_swallow
    {mov32('r6', KITPREV | 1)}
    cmp r0, r6
    beq vk_swallow
vk_other:
    @ on a page other than home, or with the view off, everything passes. With it on, combinations that are not ours
    @ and long holds pass too (Up+Left held: Options), the grid cleared first, so that a page the stock opens draws on a
    @ clean screen (the grid comes back on the next check if it stays on home). Left/Right pass; Up/Down presses are swallowed and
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
vk_swallow:
    movs r6, #0xff
    strb r6, [r4, #1]
vk_out:
    pop {{r4, r5, r6, pc}}
"""
