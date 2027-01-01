"""SysEx: reading and changing what the unit does (kits, pad settings, tempo, globals) through the stock's own handlers."""
from .asm import mov32
from .stock import (
    CARDIN, DIRCTX, FSSET, FSW, HHCH, HHCLOSE, HHOPEN, INPUT_CH, IRQOFF, IRQON, KITLINE, KITLIST, KITNAMES, KITP,
    KITREQ, KIT_NUM, KREQ, HATCH, HATFIND, HATMODE, LIST_HEAD, LIST_N, METRO, MPAGE, MSEND, MTEMPOFN, PADP, PAD_NOW, PAGE, REC_NAME,
    REC_NEXT, SCRQ, SENSTAB, SHUTSET, TEMPO, TEMPODN, TEMPOUP, TIMER1, TMAX, TMIN, TSIG)
from .state import HHPMODE, SBON, T_CUR, T_MODE, T_PASS, T_WAIT, V_ON, V_REDRAW, X_INJ
from .protocol import LOCF, MODEF, SAMPLEF, ST_BUSY, ST_OK, ST_RANGE, ST_UNSUP

CONTROLS = f"""
kitcount:
    @ r0 = kits there are: the 10 built-in ones and, with a card, its kits (to kit 99)
    movs r0, #10
    {mov32('r1', CARDIN)}
    ldrb r1, [r1]
    cbz r1, kc_out
    {mov32('r1', DIRCTX)}
    ldr.w r1, [r1, #{KITLIST}]
    cbz r1, kc_out
    ldrh.w r1, [r1, #{LIST_N}]
    cmp r1, #89
    it hi
    movhi r1, #89
    add r0, r1
kc_out:
    bx lr

kitname:
    @ (kit number, 0-based) -> r0 its name (a built-in kit's from the stock table 0x34688 + 256 x n + 4, a card
    @ kit's from its list entry + 0x0D: the stock list order, as kit numbers count), r1 = 1 for a card kit; r0 = 0 if none
    push {{r4, r5, r6, lr}}
    cmp r0, #10
    bhs kn_card
    lsls r0, r0, #8
    {mov32('r1', KITNAMES + 4)}
    ldr r0, [r1, r0]
    movs r1, #0
    b kn_out
kn_card:
    subs r5, r0, #10
    {mov32('r0', DIRCTX)}
    ldr.w r4, [r0, #{KITLIST}]
    cbz r4, kn_none
    ldrh.w r1, [r4, #{LIST_N}]
    cmp r5, r1
    bhs kn_none
    ldrh.w r0, [r4, #{LIST_HEAD}]
    movs r6, #0
kn_walk:
    cmp r0, #1024
    bhs kn_none
    bl entry
    cmp r6, r5
    beq kn_hit
    ldrh r0, [r0, #{REC_NEXT}]
    adds r6, #1
    cmp r6, #128
    blo kn_walk
kn_none:
    movs r0, #0
    movs r1, #0
    b kn_out
kn_hit:
    adds r0, #{REC_NAME}
    movs r1, #1
kn_out:
    pop {{r4, r5, r6, pc}}

kitsel:
    @ (kit number, 0-based) -> r0 status. The stock select-by-number request (KITREQ: refused unless home, no
    @ load and no request pending), the same the Program Change path makes; taken (kitask): the number + 1
    @ in MXBYP lets it through the kit lock's gate (kgsel), and the lock stays as it is
    push {{r4, lr}}
    mov r4, r0
    bl kitcount
    cmp r4, r0
    bhs ks_range
    {mov32('r0', KITP)}
    ldr r0, [r0]
    cbz r0, ks_busy
    movw r1, #{KIT_NUM}
    ldrb r0, [r0, r1]
    cmp r0, r4
    beq ks_ok
    {mov32('r0', KREQ)}
    ldrb r0, [r0]
    cbnz r0, ks_busy
    mov r0, r4
    bl kitask
    bne ks_busy
    bl mxget
    adds r1, r4, #1
    strb r1, [r0, #5]
ks_ok:
    movs r0, #{ST_OK}
    pop {{r4, pc}}
ks_range:
    movs r0, #{ST_RANGE}
    pop {{r4, pc}}
ks_busy:
    movs r0, #{ST_BUSY}
    pop {{r4, pc}}

kitask:
    @ (kit number): KITREQ; eq when the stock took the request (KREQ = 1, 2, the number)
    push {{r4, lr}}
    mov r4, r0
    bl #{KITREQ:#x}
    {mov32('r1', KREQ)}
    ldrb r0, [r1]
    cmp r0, #1
    bne ka_out
    ldrb r0, [r1, #1]
    cmp r0, #2
    bne ka_out
    ldrb r0, [r1, #2]
    cmp r0, r4
ka_out:
    pop {{r4, pc}}

homest:
    @ eq while the home screen shows with the play view off
    push {{lr}}
    bl vsget
    ldrb r0, [r0, #{V_ON}]
    {mov32('r1', PAGE)}
    ldrb r1, [r1]
    orrs r0, r1
    pop {{pc}}

homeln:
    @ the stock kit line again (its 'L'), when homest says it shows
    push {{lr}}
    bl homest
    bne hl_out
    bl #{KITLINE:#x}
hl_out:
    pop {{pc}}

padent:
    @ (r1 a pad field) -> r3 its padtab entry (r1, r2 change): entries 9 and 10 are the sample's and the location's, fields
    @ SAMPLEF and LOCF
    cmp r1, #{SAMPLEF}
    it hs
    subhs r1, #{SAMPLEF - 9}
    movs r2, #12
    muls r2, r1
    adr.w r3, padtab - 8
    add r3, r2
    bx lr
padrd:
    @ (input, field 1..12) -> r0 the value as the stock home screen shows it (signed for tune and pan): fields
    @ 1..8 from the input's record (**KITP + 0x12 + 14 x input), sensitivity from the trigger table as 0x11590 reads
    @ it, 9..12 the layers' velocity ranges (*(kit + 4) + 0x26 + 4 x input; 0 without the record), SAMPLEF the built-in
    @ sound's number from 0, LOCF its location
    push {{r4, lr}}
    cmp r1, #{SAMPLEF}
    beq pd_smp
    bhi pd_loc
    cmp r1, #9
    bhs pd_vel
    cmp r1, #2
    beq pd_sens
    mov r4, r1
    bl inrec
    mov r1, r4
    mov r4, r0
    bl padent
    ldrb r1, [r3, #8]
    ldrb r2, [r3, #11]
    ldrsb r0, [r4, r1]
    cbnz r2, pd_out
    uxtb r0, r0
pd_out:
    pop {{r4, pc}}
pd_sens:
    {mov32('r2', INPUT_CH)}
    ldrb r1, [r2, r0]
    subs r0, #12
    cmp r0, #3
    bhs pd_s2
    {mov32('r2', HHCH)}
    ldrb r2, [r2]
    cmp r2, #10
    beq pd_s2
    mov r1, r2
pd_s2:
    {mov32('r2', SENSTAB + 1)}
    lsls r1, r1, #3
    ldrb r0, [r2, r1]
    subs r0, #12
    asrs r0, r0, #1
    pop {{r4, pc}}
pd_smp:
    bl inrec
    ldrh r0, [r0]
    pop {{r4, pc}}
pd_loc:
    bl inrec
    ldrb r0, [r0, #0xd]
    pop {{r4, pc}}
pd_vel:
    {mov32('r2', KITP)}
    ldr r2, [r2]
    ldr r2, [r2, #4]
    lsls r3, r0, #2
    movs r0, #0
    cbz r2, pd_none
    adds r2, r2, r3
    adds r2, r2, r1
    ldrb r0, [r2, #{0x26 - 9}]
pd_none:
    pop {{r4, pc}}
padstep:
    @ (input, field 1..8, SAMPLEF or LOCF, value) -> r0 the value after: the stock home screen's own Left / Right handlers for the
    @ field, called with the input made the one being edited (PADP + 0x20C, the pad hit last) until the value is reached,
    @ stops moving, or 140 steps. Timer 1 (the hits, which set PADP + 0x20C) is held off meanwhile. The screen
    @ commands the handlers queue are dropped while the play view is on, which redraws instead
    push {{r4, r5, r6, r7, r8, r9, r10, r11, lr}}
    sub sp, #12
    mov r4, r0
    mov r5, r1
    mov r6, r2
    bl padent
    mov r7, r3
    movs r0, #{TIMER1}
    bl #{IRQOFF:#x}
    {mov32('r8', PADP)}
    ldr r8, [r8]
    ldrb.w r9, [r8, #{PAD_NOW}]
    strb.w r4, [r8, #{PAD_NOW}]
    {mov32('r0', SCRQ)}
    ldrb r10, [r0]
    mov.w r11, #0
    @ two fields go in from one above with a single Left: the sample, which would pass every sound between, and HAT,
    @ whose Right handler takes the mode from the pad that has it (a kit file may hold two). Only inputs that can be HAT
    mov r0, r4
    bl inrec
    adds r1, r6, #1
    cmp r5, #{SAMPLEF}
    beq ps_smp
    cmp r5, #{MODEF}
    bne ps_l
    cmp r6, #{HATMODE}
    bne ps_l
    {mov32('r2', HATCH)}
    ldrb r2, [r2, r4]
    cmp r2, #10
    beq ps_l
    ldrb r2, [r0, #0xa]
    cmp r2, r6
    beq ps_l
    strb r1, [r0, #0xa]
    b ps_l
ps_smp:
    strh r1, [r0]
ps_l:
    mov r0, r4
    mov r1, r5
    bl padrd
    cmp r0, r6
    beq ps_done
    cmp r11, #140
    bhs ps_done
    add r11, r11, #1
    str r0, [sp]
    cmp r0, r6
    ite lt
    ldrlt r1, [r7, #4]
    ldrge r1, [r7]
    blx r1
    mov r0, r4
    mov r1, r5
    bl padrd
    ldr r1, [sp]
    cmp r0, r1
    bne ps_l
ps_done:
    @ after a mode: the hi-hats' channel found afresh, as a kit load does
    cmp r5, #{MODEF}
    it eq
    bleq #{HATFIND:#x}
    strb.w r9, [r8, #{PAD_NOW}]
    bl vsget
    ldrb r1, [r0, #{V_ON}]
    cmp r1, #1
    bne ps_q
    movs r1, #1
    strb r1, [r0, #{V_REDRAW}]
    {mov32('r0', SCRQ)}
    strb r10, [r0]
ps_q:
    movs r0, #{TIMER1}
    bl #{IRQON:#x}
    mov r0, r4
    mov r1, r5
    bl padrd
    add sp, #12
    pop {{r4, r5, r6, r7, r8, r9, r10, r11, pc}}

qfix:
    @ (page, saved queue index): the stock handler just called queued a redraw of that page; drop it unless that
    @ page is the one shown (command n draws page n's fields whatever is on screen)
    {mov32('r2', PAGE)}
    ldrb r2, [r2]
    cmp r2, r0
    beq qf_out
    {mov32('r2', SCRQ)}
    strb r1, [r2]
qf_out:
    bx lr

settempo:
    @ (BPM 30..280): through the stock tempo step (TEMPOUP from BPM - 1, or TEMPODN from 31), which clamps,
    @ applies it ([*0x10000A4C + 0x10]) and queues the metronome page's field
    {mov32('r1', TEMPO)}
    cmp r0, #{TMIN}
    bls st_dn
    subs r0, #1
    strh r0, [r1]
    movs r0, #1
    b tstep
st_dn:
    movs r0, #{TMIN + 1}
    strh r0, [r1]
    movs r0, #0
tstep:
    @ (1 up, 0 down): the stock tempo step, the page's field dropped off that page, the view's redrawn
    push {{r4, lr}}
    {mov32('r1', SCRQ)}
    ldrb r4, [r1]
    cbz r0, ts_dn
    bl #{TEMPOUP:#x}
    b ts_q
ts_dn:
    bl #{TEMPODN:#x}
ts_q:
    movs r0, #{MPAGE}
    mov r1, r4
    bl qfix
    bl vsget
    movs r1, #1
    strb r1, [r0, #{V_REDRAW}]
    pop {{r4, pc}}
globaddr:
    @ (id 1..NGLOB) -> r0 the byte's address (0 when there is none), r1 the table entry
    adr.w r1, globtab - 4
    add.w r1, r1, r0, lsl #3
    ldrb r2, [r1]
    ldr r0, [r1, #4]
    cmp r2, #1
    bne ga_2
    {mov32('r3', KITP)}
    ldr r3, [r3]
    cmp r3, #0
    ite eq
    moveq r0, #0
    addne r0, r0, r3
    b ga_out
ga_2:
    cmp r2, #2
    bne ga_out
    ldr r0, [r0]
    lsrs r2, r0, #28
    cmp r2, #1
    it ne
    movne r0, #0
ga_out:
    bx lr

globrd:
    @ (id) -> r0 the setting (0x3FFF when it cannot be read)
    push {{r4, lr}}
    cmp r0, #2
    bne gr_b
    {mov32('r0', TEMPO)}
    ldrh r0, [r0]
    b gr_out
gr_b:
    bl globaddr
    cmp r0, #0
    ite eq
    movweq r0, #0x3fff
    ldrbne r0, [r0]
gr_out:
    pop {{r4, pc}}

globset:
    @ (id, value) -> r0 status: checked as the stock Options page's own Left / Right handlers bound it, written,
    @ and applied the way those handlers do (no screen command: the page's own fields are not redrawn)
    push {{r4, r5, r6, r7, lr}}
    sub sp, #4
    mov r4, r0
    mov r5, r1
    cmp r4, #2
    bne gs_b
    cmp r5, #{TMIN}
    blo gs_range
    cmp r5, #{TMAX}
    bhi gs_range
    mov r0, r5
    bl settempo
    b gs_ok
gs_b:
    bl globaddr
    mov r6, r0
    mov r7, r1
    cmp r6, #0
    beq gs_unsup
    ldrb r0, [r7, #2]
    cmp r5, r0
    blo gs_range
    ldrb r0, [r7, #3]
    cmp r5, r0
    bhi gs_range
    ldrb r0, [r7, #1]
    cmp r0, #7
    bne gs_n7
    subs r1, r5, #1
    tst r1, r5
    bne gs_range
gs_n7:
    cmp r0, #5
    bne gs_n5
    {mov32('r1', HHCLOSE)}
    ldrb r1, [r1]
    cmp r5, r1
    blo gs_range
gs_n5:
    cmp r0, #6
    bne gs_n6
    {mov32('r1', HHOPEN)}
    ldrb r1, [r1]
    cmp r5, r1
    bhi gs_range
gs_n6:
    strb r5, [r6]
    ldrb r0, [r7, #1]
    cmp r0, #1
    bne gs_a2
    movs r3, #0
    mov r2, r5
    movs r1, #0
    movs r0, #0
    bl #{MSEND:#x}
    b gs_ok
gs_a2:
    cmp r0, #2
    beq gs_ts
    cmp r0, #7
    bne gs_a3
gs_ts:
    {mov32('r3', TSIG)}
    ldrb r0, [r3]
    ldrb r1, [r3, #1]
    {mov32('r3', MTEMPOFN)}
    ldr r3, [r3]
    ldr r2, [r3, #0x14]
    blx r2
    {mov32('r3', TSIG)}
    ldrb r2, [r3, #1]
    ldrb r1, [r3]
    movs r3, #1
    movs r0, #1
    bl #{MSEND:#x}
    b gs_ok
gs_a3:
    cmp r0, #3
    bne gs_a4
    bl #{SHUTSET:#x}
    b gs_ok
gs_a4:
    cmp r0, #4
    bne gs_ok
    {mov32('r0', FSW)}
    subs r0, r6, r0
    lsrs r0, r0, #3
    bl #{FSSET:#x}
gs_ok:
    movs r0, #{ST_OK}
    b gs_out
gs_range:
    movs r0, #{ST_RANGE}
    b gs_out
gs_unsup:
    movs r0, #{ST_UNSUP}
gs_out:
    add sp, #4
    pop {{r4, r5, r6, r7, pc}}

evval:
    @ (event field 1..11) -> r0 its value now: kit number (1-based), lock, S+, play view,
    @ metronome, tempo, the stock Ext. Clock (0 off, 1 send, 2 receive), the pedal mode (0 none
    @ yet, 1 SWITCH, 2 VARIABLE), the pan mirror, training: mode | lesson index << 3 | the kind << 8 |
    @ graduation passed << 10, the keys injected
    push {{r4, lr}}
    {mov32('r3', KITP)}
    ldr r3, [r3]
    subs r0, #1
    tbb [pc, r0]
dat_evt:
    .byte {', '.join(f'(ev_{i} - dat_evt) / 2' for i in range(1, 12))}
    .align 1
end_of_dat_evt:
ev_7:
    movs r0, #0
    cbz r3, ev_out
    movw r1, #0x7ed9
    ldrb r0, [r3, r1]
    pop {{r4, pc}}
ev_1:
    movs r0, #0
    cbz r3, ev_out
    movw r1, #{KIT_NUM}
    ldrb r0, [r3, r1]
    adds r0, #1
ev_out:
    pop {{r4, pc}}
ev_2:
    bl lklocked
    pop {{r4, pc}}
ev_9:
    bl pmon
    pop {{r4, pc}}
ev_3:
    {mov32('r0', SBON)}
    b ev_b
ev_8:
    {mov32('r0', HHPMODE)}
ev_b:
    ldrb r0, [r0]
    pop {{r4, pc}}
ev_4:
    bl vsget
    ldrb r0, [r0, #{V_ON}]
    b ev_is1
ev_5:
    {mov32('r0', METRO)}
    ldrb r0, [r0]
ev_is1:
    @ 1 for 1, else 0
    subs r0, #1
    rsbs r1, r0, #0
    adcs r0, r1
    pop {{r4, pc}}
ev_6:
    {mov32('r0', TEMPO)}
    ldrh r0, [r0]
    pop {{r4, pc}}
ev_10:
    bl trget
    ldrb r1, [r0, #{T_CUR}]
    ldrb r2, [r0, #{T_WAIT}]
    ldrb.w r3, [r0, #{T_PASS}]
    ldrb r0, [r0, #{T_MODE}]
    orr r0, r0, r1, lsl #3
    orr r0, r0, r2, lsl #8
    orr r0, r0, r3, lsl #10
    pop {{r4, pc}}
ev_11:
    bl xget
    ldrb r0, [r0, #{X_INJ}]
    pop {{r4, pc}}
"""
