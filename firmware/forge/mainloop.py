"""The main loop's pass, and when the play view draws."""
from .asm import mov32, udiv
from .stock import (
    HELD, KEYS, KITP, KIT_CARD, KIT_NUM, METRO, METROSTART, METROSTOP, NOKEY, PAGE, PUSH, SCRMGR, SCRREQ, SECS,
    SENSDRAW, TICK)
from .state import (
    HHLOW, HHMODE, LOCK, RIMV, SBARM, SBON, TR, UD_F, UD_T, VMAGIC, VS, VS2, VS2SIZE, V_AGE, V_FADED, V_KIT,
    V_LATCH, V_LEAVE, V_ON, V_PADS, V_PAGE, V_PASS, V_PEDAL, V_REDRAW, V_SECS, V_SIG, V_TILES, V_UPRIGHT, X10,
    X_FRAME)
from .tuning import EVERY, FADEQ, SBHOLD, UDLONG, VSTEP

VIEW_STATE = f"""
vsget:
    @ -> r0 = VS; a state without VMAGIC (power-on garbage) is started afresh. r1, r2 (then r3) change
    {mov32('r0', VS)}
    ldr r1, [r0]
    {mov32('r2', VMAGIC)}
    cmp r1, r2
    it eq
    bxeq lr
    @ a fresh state: 2 at +4, the rest and the hit state after it (VS2) 0
    str r2, [r0]
    movs r1, #2
    str r1, [r0, #{V_ON}]
    movs r1, #0
    movs r2, #{V_PADS}
vg_z:
    str r1, [r0, r2]
    adds r2, #4
    cmp r2, #{VS2 + VS2SIZE - VS}
    bne vg_z
    @ and on into sbinit
sbinit:
    @ the bytes from SBARM to RPTC (HHLOW 0xFF, the others 0) and the kit lock cleared -> r1 0; r2, r3 change
    movs r1, #0
    {mov32('r2', SBARM)}
    str r1, [r2]
    str r1, [r2, #4]
    str r1, [r2, #8]
    strh r1, [r2, #12]
    movs r3, #0xFF
    strb r3, [r2, #{HHLOW - SBARM}]
    {mov32('r2', LOCK)}
    str r1, [r2]
    bx lr
"""

MAIN_LOOP = f"""
vloop:
    @ replaces bl SCRMGR in the main loop: the stock screen manager first, then the view,
    @ so the view is drawn after anything the manager drew, on every EVERY-th pass
    push {{r4, r5, lr}}
    bl #{SCRMGR:#x}
    bl vsget
    mov r4, r0
    @ the latch goes here as well as in vdraw, which stops running once the view is off: else turning the view off with
    @ Left still held would leave it set, and the next Left+Down would be swallowed
    ldrb r0, [r4, #{V_LATCH}]
    cbz r0, vl_nolatch
    {mov32('r1', HELD)}
    ldrb r1, [r1]
    cmp r1, #{NOKEY}
    bne vl_nolatch
    movs r0, #0
    strb r0, [r4, #{V_LATCH}]
vl_nolatch:
    @ a short Up+Right armed in vkey: once both keys are up, switch the metronome the way its page's
    @ SWITCH field does. The engine's answer sets METRO and the BPM line follows through the redraw
    @ signature
    ldrb r0, [r4, #{V_UPRIGHT}]
    cbz r0, vl_nour
    {mov32('r1', HELD)}
    ldrb r1, [r1]
    cmp r1, #{NOKEY}
    bne vl_nour
    movs r0, #0
    strb r0, [r4, #{V_UPRIGHT}]
    {mov32('r0', PAGE)}
    ldrb r0, [r0]
    cbnz r0, vl_nour
    {mov32('r0', METRO)}
    ldrb r0, [r0]
    cmp r0, #1
    beq vl_stop
    bl #{METROSTART:#x}
    b vl_nour
vl_stop:
    bl #{METROSTOP:#x}
vl_nour:
    @ Up+Down physically down (KEYS bits 0 and 1): SBARM is held at SBHOLD while both are down and counts down
    @ once both are up, so the release clicks the scanner queues are still swallowed by vkey. A press begins
    @ when both go down with SBARM run out (TR + UD_F bit 0, now() in UD_T). Held UDLONG ticks: S+ switches, once
    @ (bit 1). Let go before that (either key up): the velocity curve steps (vcstep)
    bl trget
    mov r3, r0
    {mov32('r0', SBARM)}
    {mov32('r1', KEYS)}
    ldrb r1, [r1]
    and r1, r1, #3
    cmp r1, #3
    bne vl_sbup
    ldrb r1, [r0]
    movs r2, #{SBHOLD}
    strb r2, [r0]
    ldrb.w r2, [r3, #{UD_F}]
    cbnz r2, vl_udheld
    cbnz r1, vl_nosb
    movs r2, #1
    strb.w r2, [r3, #{UD_F}]
    bl now
    strh.w r0, [r3, #{UD_T}]
    b vl_nosb
vl_udheld:
    tst r2, #2
    bne vl_nosb
    bl now
    ldrh.w r1, [r3, #{UD_T}]
    subs r0, r0, r1
    uxth r0, r0
    movw r1, #{UDLONG}
    cmp r0, r1
    blo vl_nosb
    movs r2, #3
    strb.w r2, [r3, #{UD_F}]
    {mov32('r0', SBON)}
    ldrb r1, [r0]
    eor r1, r1, #1
    strb r1, [r0]
    @ on the home screen with the view off, the SENS field again, so it shows the switch at once
    ldrb r0, [r4, #{V_ON}]
    cbnz r0, vl_nosb
    {mov32('r0', PAGE)}
    ldrb r0, [r0]
    cbnz r0, vl_nosb
    bl #{SENSDRAW:#x}
    b vl_nosb
vl_sbup:
    cbnz r1, vl_udrel
    ldrb r1, [r0]
    cbz r1, vl_udrel
    subs r1, #1
    strb r1, [r0]
vl_udrel:
    ldrb.w r2, [r3, #{UD_F}]
    cbz r2, vl_nosb
    movs r1, #0
    strb.w r1, [r3, #{UD_F}]
    tst r2, #2
    bne vl_nosb
    bl vcstep
vl_nosb:
    bl lkpoll
    bl pmsend
    bl skpoll
    bl tempo_rpt
    bl sbsync
    bl ledtick
    bl mxpoll
    bl trpoll
    bl trtick
    @ once FADEQ timer ticks have gone by, the stored velocities (pads V_PADS, Ext, Kick, hat V_TILES)
    @ fall by one per VSTEP ticks (127 to 0 in FADE_MS; the ticks left over carry to the next step), and the hi-hat pedal
    @ is sampled. Both change the redraw signature, so fading and the pedal
    @ redraw the grid at most once per FADEQ ticks
    {mov32('r0', TICK)}
    ldr r0, [r0]
    ldrh r1, [r4, #{V_FADED}]
    movw r3, #2001
    subs r2, r0, r1
    it lt
    addlt r2, r2, r3
    cmp r2, #{FADEQ}
    blo vl_nofade
    movs r3, #{VSTEP}
    {udiv('r2', 'r2', 'r3')}
    muls r3, r2, r3
    add r1, r3
    movw r3, #2001
    cmp r1, r3
    it hs
    subhs r1, r1, r3
    strh r1, [r4, #{V_FADED}]
    push {{r2}}
    bl hitage
    ldr r0, [sp]
    bl padfade
    pop {{r2}}
    movs r3, #{V_TILES}
vl_fade:
    ldrb r1, [r4, r3]
    subs r1, r1, r2
    it lo
    movlo r1, #0
    strb r1, [r4, r3]
    adds r3, #1
    cmp r3, #{V_TILES + 4}
    blo vl_fade
    @ and the rim's (TR + RIMV)
    {mov32('r3', TR + RIMV)}
    ldrb r1, [r3]
    subs r1, r1, r2
    it lo
    movlo r1, #0
    strb r1, [r3]
    @ the pedal: the raw reading into V_PEDAL, its steady rest into H_REST (hhrest). A mode change first
    @ restarts the calibration (hhmchk). HHMODE counts down a step per fade step
    bl hhmchk
    bl hhptr
    ldrb r5, [r0, #1]
    strb r5, [r4, #{V_PEDAL}]
    mov r0, r5
    bl hhrest
    {mov32('r0', HHMODE)}
    ldrb r1, [r0]
    tst r1, #0x1F
    it ne
    subne r1, #1
    strb r1, [r0]
vl_nofade:
    {mov32('r0', SECS)}
    ldr r5, [r0]
    uxtb r5, r5
    ldrb r1, [r4, #{V_SECS}]
    cmp r1, r5
    beq vl_nosec
    strb r5, [r4, #{V_SECS}]
    ldrb r1, [r4, #{V_AGE}]
    cmp r1, #255
    it lo
    addlo r1, #1
    strb r1, [r4, #{V_AGE}]
    ldrb r0, [r4, #{V_ON}]
    cmp r0, #2
    bne vl_nosec
    cmp r1, #3
    blo vl_nosec
    movs r0, #1
    strb r0, [r4, #{V_ON}]
    strb r0, [r4, #{V_REDRAW}]
vl_nosec:
    @ a new kit (number or card flag): the pads' bars start again
    {mov32('r0', KITP)}
    ldr r0, [r0]
    cbz r0, vl_noload
    add.w r0, r0, #0x7000
    ldrb.w r1, [r0, #{KIT_CARD - 0x7000}]
    ldrb.w r2, [r0, #{KIT_NUM - 0x7000}]
    orr r1, r1, r2, lsl #8
    ldrh r2, [r4, #{V_KIT}]
    cmp r1, r2
    beq vl_noload
    strh r1, [r4, #{V_KIT}]
    movs r1, #0
    str r1, [r4, #{V_PADS}]
    str r1, [r4, #{V_PADS + 4}]
    movs r1, #1
    strb r1, [r4, #{V_REDRAW}]
vl_noload:
    ldrb r0, [r4, #{V_PASS}]
    adds r0, #1
    cmp r0, #{EVERY}
    it hs
    movhs r0, #0
    strb r0, [r4, #{V_PASS}]
    bne vl_out
    @ the view waits while the stock shows another page (PAGE not 0) and is drawn
    @ in full when home comes back
    {mov32('r1', PAGE)}
    ldrb r1, [r1]
    ldrb r2, [r4, #{V_PAGE}]
    strb r1, [r4, #{V_PAGE}]
    ldrb r0, [r4, #{V_ON}]
    cmp r0, #1
    bne vl_chkexit
    cbnz r1, vl_out
    cbz r2, vl_go
    movs r0, #1
    strb r0, [r4, #{V_REDRAW}]
    b vl_go
vl_chkexit:
    ldrb r0, [r4, #{V_LEAVE}]
    cbz r0, vl_out
vl_go:
    bl vdraw
vl_out:
    pop {{r4, r5, pc}}

vstage:
    @ in place of the staged home-screen redraw's bl PUSH: the first one after power-on switches the view on
    push {{r4, lr}}
    bl vsget
    ldrb r1, [r0, #{V_ON}]
    cmp r1, #2
    bne vst_go
    movs r1, #1
    strb r1, [r0, #{V_ON}]
    strb r1, [r0, #{V_REDRAW}]
vst_go:
    pop.w {{r4, lr}}
    @ and on into vdraw

vdraw:
    @ in place of the screen manager's bl PUSH at the end of its tick, and from vloop: with the view on and home shown, the grid
    @ or a training screen drawn when what it shows has changed; then the push
    push {{r4, lr}}
    bl vsget
    mov r4, r0
    ldrb r1, [r4, #{V_LATCH}]
    cmp r1, #1
    bne vd_latch
    {mov32('r2', HELD)}
    ldrb r2, [r2]
    cmp r2, #{NOKEY}
    bne vd_latch
    movs r1, #0
    strb r1, [r4, #{V_LATCH}]
vd_latch:
    ldrb r1, [r4, #{V_LEAVE}]
    cbz r1, vd_noexit
    movs r1, #0
    strb r1, [r4, #{V_LEAVE}]
    bl fbclear
    bl dirtyall
    movs r0, #0
    movs r1, #0
    movs r2, #0
    bl #{SCRREQ:#x}
vd_noexit:
    ldrb r1, [r4, #{V_ON}]
    cmp r1, #1
    bne vd_push
    {mov32('r1', PAGE)}
    ldrb r1, [r1]
    cbnz r1, vd_push
    bl vsig
    ldrb r1, [r4, #{V_REDRAW}]
    cbnz r1, vd_draw
    ldr r1, [r4, #{V_SIG}]
    cmp r0, r1
    beq vd_push
vd_draw:
    movs r1, #0
    strb r1, [r4, #{V_REDRAW}]
    bl fbclear
    bl trscr
    cbnz r0, vd_tr
    bl vgrid
    bl vborders
vd_tr:
    bl dirtyall
    bl vsig
    str r0, [r4, #{V_SIG}]
vd_push:
    @ count the pushes (the screen dump's frame counter)
    {mov32('r1', X10 + X_FRAME)}
    ldrh r0, [r1]
    adds r0, #1
    strh r0, [r1]
    bl #{PUSH:#x}
    pop {{r4, pc}}
"""
