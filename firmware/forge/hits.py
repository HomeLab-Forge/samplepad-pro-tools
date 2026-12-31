"""A hit: its velocity through the curve, its tile, its tempo or its place on the metronome's grid."""
from .asm import mov32, table, udiv
from .stock import (
    EVSLOT, IRQTICK, KITP, KIT_LOAD, LAYERS, LAYER_B, LAYER_BAD, LAYER_ON, LAYER_REC, METRO, MIDICH, NIN, PADP,
    PAD_NOW, SECS, TEMPO, TICK, VEL)
from .state import (
    CHK, EXM, EXT, EXTV, H_CLICK, H_FLAGS, H_ZONE, MBEAT, RIMV, TR, VC, VS, VS2, V_HAT, V_LAYERB, V_PADS, V_TILES,
    X10, X_OVR)
from .tuning import EXRS, FLASH, HITWIN, VCURVES, vcurve

VCTAB_BIN = bytes(vcurve(n, v) for n in (1, 2, 3) for v in range(128))   # the three shaped curves, 128 bytes each

VELOCITY = f"""
velhook:
    @ in place of the stock's bl VEL, for every hit in the timer 1 interrupt (r0 the event, r1 the raw level) -> r0 the
    @ velocity that sounds. Everything the patch does with a hit starts here
    push {{r4, r5, r6, lr}}
    mov r5, r0
    bl #{VEL:#x}
    mov r4, r0
    @ a hit inject's velocity in place of the curve's (bit 7 marks it used)
    {mov32('r1', X10 + X_OVR)}
    ldrb r2, [r1]
    cbz r2, vh_inj
    orr r3, r2, #0x80
    strb r3, [r1]
    and r4, r2, #0x7f
vh_inj:
    @ the velocity curve: the sound, MIDI out, the bars and the layer get the curve's value
    @ (r6); the hit tempo, metrics, the stream and training keep the velocity as hit (r4). 0 stays 0
    mov r6, r4
    bl vcget
    cbz r0, vh_nf
    cbz r4, vh_nf
    movs r6, #127
    cmp r0, #{len(VCURVES) - 1}
    bhs vh_nf
    adr.w r1, vctab
    subs r0, #1
    add.w r1, r1, r0, lsl #7
    ldrb r6, [r1, r4]
vh_nf:
    bl vsget
    {mov32('r1', KITP)}
    ldr r1, [r1]
    cbz r1, vh_kit
    ldrb r1, [r1, #{KIT_LOAD}]
    cmp r1, #2
    beq vh_out
vh_kit:
    {mov32('r1', PADP)}
    ldr r1, [r1]
    ldrb.w r1, [r1, #{PAD_NOW}]
    cmp r1, #{NIN}
    bhs vh_out
    push {{r0, r1}}
    mov r2, r6
    bl lyset
    ldr r0, [sp, #4]
    bl hitbpm
    ldr r0, [sp, #4]
    mov r1, r4
    bl mxhit
    ldr r0, [sp, #4]
    mov r1, r4
    bl trhit
    pop {{r0, r1}}
    cmp r1, #8
    bhs vh_grp
    adds r0, #{V_PADS}
    strb r6, [r0, r1]
    b vh_out
vh_grp:
    @ inputs 8, 9 Ext 1; 10 Ext 2; 11 Kick; 12..16 Hi-Hat -> V_TILES + 0..3. Ext 1's zones (8, 9) marked in
    @ TR + EXM: the zone hit, and the other as well when it was hit EXRS ticks or less before (a rimshot); 9 (the rim)
    @ into TR + RIMV and the tile's number, not V_TILES, so a dual-zone Ext 1 shows the head and the rim apart
    cmp r1, #10
    bhs vh_g
    push {{r0, r1}}
    bl trget
    mov r3, r0
    bl now
    ldrh.w r2, [r3, #{EXT}]
    strh.w r0, [r3, #{EXT}]
    subs r0, r0, r2
    uxth r0, r0
    ldrb.w r2, [r3, #{EXM}]
    cmp r0, #{EXRS}
    it hi
    movhi r2, #0
    ldr r1, [sp, #4]
    subs r1, #8
    movs r0, #1
    lsls r0, r1
    orrs r2, r0
    strb.w r2, [r3, #{EXM}]
    pop {{r0, r1}}
    cmp r1, #9
    bne vh_g
    {mov32('r2', TR + RIMV)}
    strb r6, [r2]
    {mov32('r2', TR + EXTV)}
    strb r6, [r2]
    b vh_nx
vh_g:
    cmp r1, #12
    it hs
    strbhs r1, [r0, #{V_HAT}]
    subs r1, #8
    cmp r1, #4
    it hs
    movhs r1, #4
    cmp r1, #0
    it ne
    subne r1, #1
    adds r0, #{V_TILES}
    strb r6, [r0, r1]
    @ Ext1, Ext2: the velocity as hit, for the tile's number (V_TILES fades with the bar)
    cmp r1, #2
    bhs vh_nx
    {mov32('r2', TR + EXTV)}
    strb r6, [r2, r1]
vh_nx:
    mov r0, r5
    mov r1, r6
    bl hatpad
vh_out:
    mov r0, r6
    pop {{r4, r5, r6, pc}}

    .align 2
{table('vctab', VCTAB_BIN)}
    .align 1
"""

CHICK = f"""
hatpad:
    @ (event, velocity): an input in HAT mode plays a hi-hat location (input 12..16) from its own event slot
    @ (EVSLOT + 32 x slot): 0..7 the pads, 9 Ext 2 (the stock's tables 0x345C7, 0x345DA). Its tile gets the
    @ velocity and the hit tempo or offset
    push {{r4, r5, r6, lr}}
    mov r6, r1
    {mov32('r3', EVSLOT)}
    subs r2, r0, r3
    cmp r2, #320
    bhs hp_out
    tst r2, #31
    bne hp_out
    lsrs r4, r2, #5
    cmp r4, #8
    beq hp_out
    {mov32('r1', PADP)}
    ldr r1, [r1]
    ldrb.w r5, [r1, #{PAD_NOW}]
    subs r5, #12
    cmp r5, #5
    bhs hp_out
    cmp r4, #9
    it eq
    moveq r4, #10
    mov r0, r4
    mov r1, r6
    bl tilevel
    mov r0, r4
    bl hitbpm
hp_out:
    pop {{r4, r5, r6, pc}}

tilevel:
    @ (input 0..7, 8 Ext 1 or 10 Ext 2, velocity) into its tile: a pad's bar, an Ext's bar and number
    cmp r0, #8
    bhs tv_e
    {mov32('r2', VS + V_PADS)}
    strb r1, [r2, r0]
    bx lr
tv_e:
    subs r0, #8
    lsrs r0, r0, #1
    {mov32('r2', VS + V_TILES)}
    strb r1, [r2, r0]
    {mov32('r2', TR + EXTV)}
    strb r1, [r2, r0]
    bx lr

chick:
    @ replaces bl MIDICH at 0x2BCB6, where the stock has the pedal chick's velocity in r4 (a VARIABLE pedal's
    @ from the velocity stage, a SWITCH pedal's a fixed 100 that never reaches velhook) and is about to play it: the
    @ chick shown on every hi-hat tile, pads 1..8, Ext 1, Ext 2 (hatin): the bar and its velocity, or on a pad with
    @ the metronome's grid the offset. Display only: nothing goes to the metrics, the stream, training or free play
    push {{r4, r5, r6, r7, lr}}
    mov r6, r4
    {mov32('r1', KITP)}
    ldr r1, [r1]
    cbz r1, ck_out
    ldrb r1, [r1, #{KIT_LOAD}]
    cmp r1, #2
    beq ck_out
    movs r5, #0
    movs r4, #0
ck_l:
    mov r0, r4
    bl hatin
    cbz r0, ck_n
    mov r0, r4
    mov r1, r6
    bl tilevel
    movs r0, #1
    lsls r0, r4
    orrs r5, r0
ck_n:
    adds r4, #1
    cmp r4, #9
    it eq
    moveq r4, #10
    cmp r4, #11
    blo ck_l
    bl chget
    mov r4, r0
    bl now
    mov r7, r0
    bl hbgrid
    cbnz r0, ck_st
    movs r0, #1
    mov r12, r6
ck_st:
    strh.w r12, [r4]
    strh r7, [r4, #2]
    strb r0, [r4, #4]
    strb r5, [r4, #5]
ck_out:
    bl #{MIDICH:#x}
    pop {{r4, r5, r6, r7, pc}}

chget:
    @ () -> r0 = CHK, valid (trget clears it with a fresh state). Only r0 changes
    push {{lr}}
    bl trget
    {mov32('r0', CHK)}
    pop {{pc}}

pflag:
    @ (group) -> r0 its hit flags as shown: a pad showing a chick, the chick's, else H_FLAGS'. r1, r2 change
    push {{lr}}
    mov r1, r0
    bl chget
    ldrb r2, [r0, #5]
    cmp r1, #8
    bhs pg_own
    lsrs r2, r1
    lsls r2, r2, #31
    beq pg_own
    ldrb r0, [r0, #4]
    pop {{pc}}
pg_own:
    {mov32('r0', VS2 + H_FLAGS)}
    ldrb r0, [r0, r1]
    pop {{pc}}
"""

HIT_TEMPO = f"""
now:
    @ () -> timer ticks since power-on, 0.5 ms each: SECS x 2000 + TICK
    {mov32('r1', SECS)}
    ldr r1, [r1]
    {mov32('r0', TICK)}
    ldr r0, [r0]
    movw r2, #2000
    mla r0, r1, r2, r0
    {mov32('r1', IRQTICK)}
    ldr r1, [r1]
    add r0, r1
    bx lr

hitbpm:
    @ (input): the hit of its group (pads 0..7, Ext1 8 for inputs 8 and 9, Ext2 9, Kick 10; the hi-hat none).
    @ Metronome on with a beat click in the last 8000 ticks: the hit snaps to the nearest 16th of the grid the
    @ click and the tempo make; the value is the count it landed on (beat in the bar x 4 + 16th, bits 10-15) and the
    @ surplus in ms (bits 0-9, signed), out of time past the window (tolms). Otherwise, when the group's last hit is still
    @ within HITWIN, the tempo between the two, 120000 / ticks, shown if 30..300 BPM
    push {{r4, r5, r6, r7, r8, lr}}
    cmp r0, #12
    bhs hb_out
    mov r4, r0
    cmp r0, #8
    blo hb_g
    {mov32('r1', VS2 + H_ZONE)}
    subs r4, r0, #1
    cmp r0, #10
    bhs hb_g
    strb r0, [r1]
    movs r4, #8
hb_g:
    bl now
    mov r7, r0
    uxth r0, r0
    {mov32('r5', VS2)}
    add.w r6, r5, #44
    ldrb r3, [r6, r4]
    ldrh.w r1, [r5, r4, lsl #1]
    strh.w r0, [r5, r4, lsl #1]
    push {{r1, r3}}
    mov r0, r7
    bl hbgrid
    mov r2, r3
    pop {{r1, r3}}
    cbz r0, hb_bpm
    mov r1, r0
    mov r3, r2
    @ into free play's drift of the bar
    bl frdrift
    @ the bar's beats: MSTATE + 6 when it accents (MSTATE + 3 clear) and is 1..9, else 4
    bl nbeats
    @ the count: (the click's beat mod beats) x 4 + k, its beat taken mod the beats again (the next bar)
    {mov32('r2', MBEAT)}
    ldrb r2, [r2]
    {udiv('r8', 'r2', 'r0')}
    mls r2, r8, r0, r2
    add.w r3, r3, r2, lsl #2
    lsrs r2, r3, #2
    and r3, r3, #3
    {udiv('r8', 'r2', 'r0')}
    mls r2, r8, r0, r2
    add.w r3, r3, r2, lsl #2
    ubfx r12, r12, #0, #10
    orr r2, r12, r3, lsl #10
    mov r3, r1
    b hb_st
hb_bpm:
    @ the tempo: a running mean of the intervals between hits. An interval within 20 % of the mean joins it
    @ (up to 4 make it, the oldest weighing out); any other restarts the mean, as a first hit after HITWIN or
    @ after an offset does
    uxth r0, r7
    tst r3, #8
    beq hb_first
    tst r3, #4
    bne hb_first
    subs r1, r0, r1
    uxth r1, r1
    cbz r1, hb_first
    tst r3, #1
    beq hb_start
    add.w r0, r5, #22
    ldrh.w r2, [r0, r4, lsl #1]
    subs.w r8, r2, r1
    it mi
    rsbmi.w r8, r8, #0
    movs r0, #5
    {udiv('r12', 'r1', 'r0')}
    cmp r8, r12
    bhi hb_start
    lsrs r0, r3, #6
    adds r0, #1
    cmp r0, #3
    it hi
    movhi r0, #3
    mla r2, r2, r0, r1
    adds r0, #1
    {udiv('r2', 'r2', 'r0')}
    subs r0, #1
    lsls r0, r0, #6
    orr r3, r0, #9
    b hb_st
hb_start:
    mov r2, r1
    movs r3, #9
    b hb_st
hb_first:
    movs r2, #0
    movs r3, #8
hb_st:
    add.w r1, r5, #22
    strh.w r2, [r1, r4, lsl #1]
    strb r3, [r6, r4]
    @ a pad's own hit takes the chick off its tile
    cmp r4, #8
    bhs hb_out
    bl chget
    movs r1, #1
    lsls r1, r4
    ldrb r2, [r0, #5]
    bics r2, r1
    strb r2, [r0, #5]
hb_out:
    pop {{r4, r5, r6, r7, r8, pc}}

hbgrid:
    @ (now()) -> r0 the flags of a hit now on the metronome's grid: 0 none (the metronome off, or
    @ no beat click in the last 8000 ticks), 13 in time, 15 out of time; r12 its surplus in ms, r3 the 16ths since the click
    push {{r4, lr}}
    {mov32('r1', METRO)}
    ldrb r1, [r1]
    cmp r1, #1
    bne hg_none
    {mov32('r1', VS2 + H_CLICK)}
    ldr r2, [r1]
    subs r0, r0, r2
    it mi
    movmi r0, #0
    movw r2, #8000
    cmp r0, r2
    bhs hg_none
    {mov32('r2', TEMPO)}
    ldrh r2, [r2]
    cmp r2, #30
    blo hg_none
    @ x = ticks since the click x BPM; a 16th (30000 / BPM ticks) is 30000 of x. k = the nearest 16th, the rest
    @ -15000..14999 of x, in ms rest / (2 x BPM), rounded half away from 0
    muls r0, r2
    movw r1, #30000
    movw r12, #15000
    add.w r3, r0, r12
    {udiv('r3', 'r3', 'r1')}
    mls r4, r3, r1, r0
    lsls r1, r2, #1
    cmp r4, #0
    ite lt
    rsblt r12, r4, #0
    movge r12, r4
    add r12, r2
    {udiv('r12', 'r12', 'r1')}
    @ the limit: the window (tolms)
    push {{r3, r12}}
    mov r0, r2
    bl tolms
    pop.w {{r3, r12}}
    cmp r12, r0
    mov.w r0, #13
    it hi
    movhi r0, #15
    cmp r4, #0
    it lt
    rsblt r12, r12, #0
    pop {{r4, pc}}
hg_none:
    movs r0, #0
    pop {{r4, pc}}

hitage:
    @ (): groups whose last hit is HITWIN ticks old lose it (flags 0); run with the fade step
    push {{r4, r5, r6, lr}}
    bl now
    uxth r6, r0
    {mov32('r4', VS2)}
    movs r5, #0
ha_loop:
    add.w r0, r4, #44
    ldrb r1, [r0, r5]
    tst r1, #8
    beq ha_next
    ldrh.w r1, [r4, r5, lsl #1]
    subs r1, r6, r1
    uxth r1, r1
    movw r2, #{HITWIN}
    cmp r1, r2
    bhs ha_drop
    cmp r1, #{FLASH}
    blo ha_next
    ldrb r1, [r0, r5]
    bic r1, r1, #2
    strb r1, [r0, r5]
    b ha_next
ha_drop:
    movs r1, #0
    strb r1, [r0, r5]
ha_next:
    adds r5, #1
    cmp r5, #11
    blo ha_loop
    @ the chick shown on the hi-hat pads, the same
    bl chget
    ldrh r1, [r0, #2]
    subs r1, r6, r1
    uxth r1, r1
    cmp r1, #{FLASH}
    blo ha_out
    ldrb r2, [r0, #4]
    bic r2, r2, #2
    strb r2, [r0, #4]
    movw r2, #{HITWIN}
    cmp r1, r2
    blo ha_out
    movs r1, #0
    strb r1, [r0, #5]
ha_out:
    pop {{r4, r5, r6, pc}}
"""

LAYER = f"""
lyset:
    @ (VS, input, velocity): bit 'input' of V_LAYERB set when the hit plays layer B alone, as the stock
    @ trigger 0x2B518 decides for a card sample: a layer plays when it is present (+0x1D of its record at
    @ *(kit + 4) + 0x6C + 0x88 x input + 0x44 x layer), not failed (+0x1E) and the velocity is within its
    @ range (*(kit + 4) + 0x26 + 4 x input: A min, A max, B min, B max). Built-in samples: layer A.
    push {{r4, r5, r6, r7, lr}}
    mov r5, r0
    mov r6, r1
    mov r7, r2
    movs r4, #0
    {mov32('r0', KITP)}
    ldr r0, [r0]
    cbz r0, ly_set
    ldr r1, [r0]
    cbz r1, ly_set
    adds r1, #0x12
    rsb r2, r6, r6, lsl #3
    add.w r1, r1, r2, lsl #1
    ldrb r1, [r1, #0xd]
    cmp r1, #1
    bne ly_set
    ldr r0, [r0, #4]
    cbz r0, ly_set
    add.w r1, r0, #0x26
    add.w r1, r1, r6, lsl #2
    movs r2, #{LAYER_REC}
    mla r0, r6, r2, r0
    adds r0, #{LAYERS}
    ldrb r2, [r0, #{LAYER_BAD}]
    cbnz r2, ly_b
    ldrb r2, [r0, #{LAYER_ON}]
    cmp r2, #1
    bne ly_b
    ldrb r2, [r1]
    cmp r2, r7
    bgt ly_b
    ldrb r2, [r1, #1]
    cmp r2, r7
    bge ly_set
ly_b:
    ldrb.w r2, [r0, #{LAYER_B + LAYER_BAD}]
    cbnz r2, ly_set
    ldrb.w r2, [r0, #{LAYER_B + LAYER_ON}]
    cmp r2, #1
    bne ly_set
    ldrb r2, [r1, #2]
    cmp r2, r7
    bgt ly_set
    ldrb r2, [r1, #3]
    cmp r2, r7
    blt ly_set
    movs r4, #1
ly_set:
    lsrs r1, r6, #3
    adds r1, #{V_LAYERB}
    ldrb r2, [r5, r1]
    and r3, r6, #7
    movs r0, #1
    lsls r0, r3
    bics r2, r0
    cmp r4, #0
    it ne
    orrne r2, r0
    strb r2, [r5, r1]
    pop {{r4, r5, r6, r7, pc}}
"""

CURVE = f"""
vcstep:
    @ a short Up+Down: the next velocity curve (VCURVES, wrapping). Changes r0, r1
    push {{lr}}
    bl trget
    ldrb.w r1, [r0, #{VC}]
    adds r1, #1
    cmp r1, #{len(VCURVES)}
    it hs
    movhs r1, #0
    strb.w r1, [r0, #{VC}]
    pop {{pc}}

vcget:
    @ -> r0 the velocity curve, 0..len(VCURVES) - 1 (TR + VC). Only r0 changes
    push {{lr}}
    bl trget
    ldrb.w r0, [r0, #{VC}]
    pop {{pc}}
"""
