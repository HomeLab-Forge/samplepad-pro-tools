"""The pad backlight: lit by hits, fading, loops and clock pads, the training guide and the beat pulse."""
from .asm import mov32, udiv
from .stock import CLKMODE, KITP, LEDBUF, LEDSCAN, LEDSET, LEDSTEP, LOOPMODE, METRO, SNDOFF, USBLED
from .state import LB, LBMAGIC, LBSIZE, VS
from .tuning import FADE_STEP_BPM, FADE_TICKS, LBMAX, LBOWN, LDEB, TEMPOFADE, VSTEP

BACKLIGHT = f"""
ledisr:
    @ 0.5: replaces bl LEDSCAN in the timer 0 interrupt (every tick, 0.5 ms). While the main loop owns the LEDs
    @ (LB holds its magic and the countdown at +4 is not 0): at the start of a PWM period each pad's PWM level
    @ (+8) becomes (wanted level + remainder) / 4, the remainder kept (+24), so a level between two PWM steps
    @ alternates over 4 periods; then, on every tick, the 8 levels go into LEDBUF. Whatever the stock wrote there
    @ since (a hit: the pad 8, the others 1) never reaches the scan. Then the stock scan, as before
    push {{r4, lr}}
    {mov32('r0', LB)}
    ldr r1, [r0]
    {mov32('r2', LBMAGIC)}
    cmp r1, r2
    bne li_scan
    ldrh r1, [r0, #4]
    cbz r1, li_scan
    subs r1, #1
    strh r1, [r0, #4]
    {mov32('r2', LEDSTEP)}
    ldr r2, [r2]
    cbnz r2, li_copy
    movs r3, #0
li_dith:
    adds r4, r0, r3
    ldrb r1, [r4, #16]
    ldrb r2, [r4, #24]
    add r1, r2
    and r2, r1, #3
    strb r2, [r4, #24]
    lsrs r1, r1, #2
    strb r1, [r4, #8]
    adds r3, #1
    cmp r3, #8
    blo li_dith
li_copy:
    ldr r1, [r0, #8]
    ldr r2, [r0, #12]
    {mov32('r3', LEDBUF)}
    str r1, [r3]
    str r2, [r3, #4]
li_scan:
    bl #{LEDSCAN:#x}
    pop {{r4, pc}}

ledtap:
    @ 0.5: entered by b.w from LEDSET (r0 the LED, r1 its level, r2 the others' level). (pad, 8, 1) is how every
    @ stock hit path lights the pad it played (pads, a HAT-mode pad, MIDI notes in): note the hit (ledhit). Then
    @ the stock routine's own first two instructions and on, so the stock levels stay as the stock keeps them
    push {{r0, r1, r2, r3, r4, lr}}
    cmp r2, #1
    bne lt_stock
    cmp r1, #8
    bne lt_stock
    cmp r0, #8
    bhs lt_stock
    bl ledhit
lt_stock:
    pop {{r0, r1, r2, r3, r4, lr}}
    push {{r4, r5, r6, lr}}
    mov r3, r1
    {mov32('ip', (LEDSET + 4) | 1)}
    bx ip

ledhit:
    @ (pad 0..7), from ledtap: in the timer 1 interrupt (a pad hit) or the main loop (a MIDI note in). A pad in
    @ LOOP mode toggles its loop bit (+6), once per hit: the stock lights the pad up to 3 times for one hit, so a
    @ call for the pad that toggled last, under LDEB ticks after it, is the same hit. Any other pad: its hit time
    @ (+32) is now and its fade bit (+7) set; ledtick fades it from there. The bit bytes change with ldrexb /
    @ strexb: an interrupt in between clears the exclusive monitor and the change is made again. Only while the
    @ main loop owns the LEDs: a hit in the USB storage loop is the stock's alone
    push {{r4, r5, r6, r7, lr}}
    mov r5, r0
    {mov32('r4', LB)}
    ldr r0, [r4]
    {mov32('r1', LBMAGIC)}
    cmp r0, r1
    bne lh_out
    ldrh r0, [r4, #4]
    cmp r0, #0
    beq lh_out
    bl now
    mov r6, r0
    @ the fade length: one beat of the pad's hit tempo (the grid's running mean, bpmof) taken down to a multiple
    @ of FADE_STEP_BPM, at most FADE_TICKS; FADE_TICKS with no tempo (a first hit, none for HITWIN), under
    @ FADE_STEP_BPM, or with the metronome on (the grid shows counts then)
    mov r0, r5
    bl bo_own
    movw r2, #{FADE_TICKS}
    tst r1, #1
    beq lh_len
    tst r1, #4
    bne lh_len
    movs r1, #{FADE_STEP_BPM}
    {udiv('r0', 'r0', 'r1')}
    muls r0, r1, r0
    cbz r0, lh_len
    {mov32('r1', TEMPOFADE)}
    {udiv('r1', 'r1', 'r0')}
    cmp r1, r2
    it lo
    movlo r2, r1
lh_len:
    add.w r0, r4, r5, lsl #1
    strh r2, [r0, #56]
    {mov32('r0', KITP)}
    ldr r0, [r0]
    ldr r0, [r0]
    adds r0, #0x12
    rsb r1, r5, r5, lsl #3
    add.w r0, r0, r1, lsl #1
    ldrb r7, [r0, #0xa]
    movs r1, #1
    lsls r1, r5
    cmp r7, #{LOOPMODE}
    bne lh_fade
    ldrb r0, [r4, #52]
    cmp r0, r5
    bne lh_tog
    ldr r0, [r4, #48]
    subs r0, r6, r0
    cmp r0, #{LDEB}
    blo lh_out
lh_tog:
    str r6, [r4, #48]
    strb r5, [r4, #52]
    adds r3, r4, #6
lh_tx:
    ldrexb r0, [r3]
    eors r0, r1
    strexb r2, r0, [r3]
    cmp r2, #0
    bne lh_tx
    b lh_out
lh_fade:
    add.w r0, r4, r5, lsl #1
    strh r6, [r0, #32]
    adds r3, r4, #7
lh_fx:
    ldrexb r0, [r3]
    orrs r0, r1
    strexb r2, r0, [r3]
    cmp r2, #0
    bne lh_fx
lh_out:
    pop {{r4, r5, r6, r7, pc}}

ledsoff:
    @ 0.5: entered by b.w from SNDOFF, the stock all sound off (a STOP pad, a kit load): every loop stops, so every
    @ loop bit goes. Then its own push and literal load, and on
    push {{r4, lr}}
    {mov32('r4', LB + 6)}
    mov.w ip, #0
    strb.w ip, [r4]
    {mov32('r4', 0x335D8)}
    {mov32('ip', (SNDOFF + 4) | 1)}
    bx ip

ledusb:
    @ 0.5: replaces bl USBLED in the USB storage loop, which never runs the main loop: the interrupt stops owning
    @ the LEDs at once, so the stock animation shows; the main loop takes them back when it runs again
    push {{r4, lr}}
    {mov32('r0', LB + 4)}
    movs r1, #0
    strh r1, [r0]
    bl #{USBLED:#x}
    pop {{r4, pc}}

padfade:
    @ 0.5: (steps of VSTEP ticks) the pads' velocity bars (VS + 8..15) fall by steps x VSTEP x 127 / L, L the pad's
    @ fade length (LB + 56; FADE_TICKS when 0 or with no backlight state), so a bar and its light go dark together
    push {{r4, r5, r6, r7, lr}}
    movs r1, #{VSTEP}
    mul r6, r0, r1
    movs r1, #127
    muls r6, r6, r1
    {mov32('r4', VS + 8)}
    {mov32('r5', LB)}
    ldr r0, [r5]
    {mov32('r1', LBMAGIC)}
    cmp r0, r1
    it ne
    movne r5, #0
    movs r3, #0
pf_pad:
    movs r0, #0
    cbz r5, pf_def
    add.w r0, r5, r3, lsl #1
    ldrh r0, [r0, #56]
pf_def:
    cbnz r0, pf_len
    movw r0, #{FADE_TICKS}
pf_len:
    {udiv('r0', 'r6', 'r0')}
    ldrb r1, [r4, r3]
    subs r1, r1, r0
    it lo
    movlo r1, #0
    strb r1, [r4, r3]
    adds r3, #1
    cmp r3, #8
    blo pf_pad
    pop {{r4, r5, r6, r7, pc}}

ledtick:
    @ 0.5: from vloop, every main-loop pass. A fresh state (power-on garbage) is zeroed, then the magic. The
    @ interrupt owns the LEDs for LBOWN ticks more. Loop bits stay only for pads still in LOOP mode, and a fade
    @ bit goes FADE_TICKS after its hit (both with ldrexb / strexb, as ledhit, and only loads in between). Then per
    @ pad the wanted level (+16): LBMAX while its loop plays; a CLK pad LBMAX while the metronome is on, else 0;
    @ else while it fades ceil(LBMAX x r^2 / L^2) with L its fade length (+56) and r = L - ticks since its hit
    @ (LBMAX at the hit, 1 just before L), else 0
    push {{r4, r5, r6, r7, r8, lr}}
    {mov32('r4', LB)}
    ldr r0, [r4]
    {mov32('r1', LBMAGIC)}
    cmp r0, r1
    beq lk_ok
    movs r0, #0
    movs r2, #4
lk_zero:
    str r0, [r4, r2]
    adds r2, #4
    cmp r2, #{LBSIZE}
    blo lk_zero
    str r1, [r4]
lk_ok:
    movw r0, #{LBOWN}
    strh r0, [r4, #4]
    bl now
    uxth r6, r0
    {mov32('r0', KITP)}
    ldr r0, [r0]
    ldr r7, [r0]
    adds r7, #0x1C
    movs r5, #0
    mov.w r8, #0
    movs r3, #0
lk_mode:
    ldrb r1, [r7]
    movs r2, #1
    lsls r2, r3
    cmp r1, #{LOOPMODE}
    it eq
    orreq r5, r2
    cmp r1, #{CLKMODE}
    it eq
    orreq r8, r8, r2
    adds r7, #14
    adds r3, #1
    cmp r3, #8
    blo lk_mode
    strb.w r8, [r4, #54]
    {mov32('r0', METRO)}
    ldrb r0, [r0]
    cmp r0, #1
    it ne
    movne.w r8, #0
    strb.w r8, [r4, #55]
    adds r2, r4, #6
lk_lx:
    ldrexb r0, [r2]
    ands r0, r5
    strexb r1, r0, [r2]
    cmp r1, #0
    bne lk_lx
    add.w r8, r4, #7
lk_fx:
    ldrexb r7, [r8]
    movs r3, #0
lk_fpad:
    movs r2, #1
    lsls r2, r3
    tst r7, r2
    beq lk_fnext
    add.w r1, r4, r3, lsl #1
    ldrh r0, [r1, #56]
    cbnz r0, lk_flen
    movw r0, #{FADE_TICKS}
lk_flen:
    ldrh r1, [r1, #32]
    subs r1, r6, r1
    uxth r1, r1
    cmp r1, r0
    it hs
    bichs r7, r2
lk_fnext:
    adds r3, #1
    cmp r3, #8
    blo lk_fpad
    strexb r1, r7, [r8]
    cmp r1, #0
    bne lk_fx
    ldrb r5, [r4, #6]
    movs r3, #0
lk_pad:
    movs r2, #1
    lsls r2, r3
    tst r5, r2
    beq lk_nloop
    movs r0, #{LBMAX}
    b lk_set
lk_nloop:
    ldrb r0, [r4, #54]
    tst r0, r2
    beq lk_nclk
    ldrb r0, [r4, #55]
    tst r0, r2
    ite ne
    movne r0, #{LBMAX}
    moveq r0, #0
    b lk_set
lk_nclk:
    movs r0, #0
    tst r7, r2
    beq lk_set
    add.w r1, r4, r3, lsl #1
    ldrh r0, [r1, #56]
    cbnz r0, lk_len
    movw r0, #{FADE_TICKS}
lk_len:
    ldrh r1, [r1, #32]
    subs r1, r6, r1
    uxth r1, r1
    cmp r1, r0
    blo lk_fade
    movs r0, #0
    b lk_set
lk_fade:
    subs r1, r0, r1
    muls r1, r1, r1
    lsls r1, r1, #5
    muls r0, r0, r0
    add r1, r0
    subs r1, #1
    {udiv('r0', 'r1', 'r0')}
lk_set:
    bl trglev
    adds r1, r4, r3
    strb r0, [r1, #16]
    adds r3, #1
    cmp r3, #8
    blo lk_pad
    pop {{r4, r5, r6, r7, r8, pc}}
"""
