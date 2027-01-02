"""SysEx: the command table and a handler per command (docs/firmware.md, 0.6; the numbers are in protocol.py)."""
from .asm import byte_list, mov32, table, udiv
from .version import HELLO_NAME, VER
from .stock import (
    CARDIN, FB, FREETICK, GSAVE, INHAND, IRQOFF, IRQON, KITP, KIT_CARD, KIT_LOAD, LDBUSY, LDDONE, LAYERS, LAYER_B, LAYER_ON, LAYER_REC, LDTOTAL, METROPAGE,
    METROSTART, METROSTOP, MPAGE, NIN, PADP, PAD_NOW, PAGE, PEDAL, PSTATE, SECS, SENSDRAW, SPLASH, TEMPO, TIMER1,
    TMAX, TMIN)
from .state import (
    MX, MXMET, MXSRC, SBON, SK, S_WIN, T_BEATS, T_BM, T_BPMHI, T_BPMLO, T_CUR, T_DR, T_ELINE, T_ERR, T_FR, T_GRID,
    T_LASTP, T_LES, T_LIST, T_LOW, T_MODE, T_N, T_NAME, T_NBARS, T_NHIT, T_PASS, T_RE, T_RM, T_STRK, T_TOT, T_WAIT,
    UDV_M, UDV_SECS, UDV_T, UDV_TOK, UDV_WHY, V_LEAVE, V_ON, V_REDRAW, XSNAP, X_DB, X_DL, X_DLON, X_DN, X_DSRC, X_EV, X_FRAME, X_INJ, X_OVR, X_SFR)
from .lessondata import K_FREE
from .tuning import UDMAX, UDMIN, UDTOKEN
from .protocol import (
    C_KITNEXT, GLOBTAB_BIN, HANDLERS, LOCF, NGLOB, NSAMPLE, PADTAB_BIN, PROTO, QUERY, SAMPLEF, ST_BAD, ST_BUSY, ST_LEN, ST_NOTFOUND, ST_OK,
    ST_RANGE, ST_UNKNOWN, ST_UNSUP, TAG_LOCK)

def field_lists(*lists):
    """rfmt's halfwords for lists of (offset, bytes sent[, 'h' halfword / 'w' word]). Each list ends an rfmt call."""
    return ', '.join(str(o | 7 * (n - 1) << 8 | (i == len(l) - 1) << 13 | {'b': 0, 'h': 1 << 14, 'w': 1 << 15}[w[0] if w else 'b'])
                     for l in lists for i, (o, n, *w) in enumerate(l))

HANDLER_OFFSETS = '\n'.join(f'    .short ({handler} - dat_xtab) / 2' for _, handler in HANDLERS)
TRAIN_FIELDS = field_lists(
    [(T_MODE, 1)], [(T_N, 1), (T_WAIT, 1), (T_ERR, 1), (T_ELINE, 2, 'h')],
    [(T_BPMLO, 2, 'h'), (T_BPMHI, 2, 'h'), (T_BEATS, 1), (T_GRID, 1), (T_NBARS, 1)],
    [(T_RM, 1), (T_RE, 1)] + [(T_TOT + 2 * i, 2, 'h') for i in range(6)] + [(T_BM + i, 1) for i in range(4)], [(T_PASS, 1)],
    [(0, 1), (T_LOW - T_STRK, 1), (T_NHIT - T_STRK, 2, 'h')])
METRIC_FIELDS = field_lists(
    [(0x18, 3, 'h')], [(0x1a, 3, 'h'), (0x1c, 3, 'h')], [(7, 2), (0x1e, 2, 'h')],
    [(0, 3, 'h'), (8, 4, 'w'), (6, 1), (2, 3, 'h'), (4, 3, 'h'), (12, 4, 'w')])

TABLES = f"""
    @ the field tables, 1-based: entry n at padtab + 4 + 12 x (n - 1), globtab + 4 + 8 x (n - 1)
    .align 2
{table('padtab', PADTAB_BIN)}
    .align 2
{table('globtab', GLOBTAB_BIN)}
"""

COMMANDS = f"""
mxexec:
    @ runs the command in the record r0 (+1 its length, +4 7D 43 cmd args); every command gets a reply.
    @ the handlers find r4 the first argument (QUERY without one), r6 the arguments, r7 how many, r8 the command
    push {{r4, r5, r6, r7, r8, r9, r10, lr}}
    ldrb.w r8, [r0, #6]
    adds r6, r0, #7
    ldrb r7, [r0, #1]
    ldrb r4, [r6]
    subs r7, #3
    bne x_arg
    movs r4, #{QUERY}
x_arg:
    @ the handler from the table: xcmds the command bytes (0 ends it), dat_xtab the handlers in the same order
    adr r0, xcmds
    movs r1, #0
x_find:
    ldrb r2, [r0, r1]
    cbz r2, x_unk
    cmp r2, r8
    beq x_go
    adds r1, #1
    b x_find
x_unk:
    movs r1, #{ST_UNKNOWN}
    b x_nak
x_go:
    tbh [pc, r1, lsl #1]
dat_xtab:
{HANDLER_OFFSETS}
xcmds:
    .byte {byte_list(c for c, _ in HANDLERS)}, 0
    .align 2
x_tst:
    .short {TRAIN_FIELDS}
x_mxt:
    .short {METRIC_FIELDS}
x_ver:
    .byte {byte_list(HELLO_NAME.encode())}, 0
    .align 1
end_of_dat_xtab:

x_hello:
    bl rackok
    movs r0, #{PROTO}
    bl rbyte
    movw r0, #{VER}
    bl r14
    adr r0, x_ver
    movs r1, #{len(HELLO_NAME)}
    bl rnamen
    b x_send

x_state:
    bl rackok
    {mov32('r7', KITP)}
    ldr r7, [r7]
    movs r0, #1
    bl evbyte
    movs r0, #0
    cbz r7, xs_nc
    movw r0, #{KIT_CARD}
    ldrb r0, [r7, r0]
xs_nc:
    bl rbyte
    movs r5, #2
xs_e:
    mov r0, r5
    bl evbyte
    adds r5, #1
    cmp r5, #6
    blo xs_e
    mov r0, r5
    bl evval
    bl r14
    @ beats in the bar as hitbpm reads them
    bl nbeats
    bl rbyte
    movs r0, #7
    bl evbyte
    movs r0, #8
    bl evbyte
    {mov32('r0', PSTATE)}
    bl rbat
    {mov32('r0', PEDAL)}
    ldrb r0, [r0]
    bl r14
    @ loading: flag, the input, the file's percentage
    movs r5, #0
    cbz r7, xs_ld
    ldrb r0, [r7, #{KIT_LOAD}]
    cmp r0, #2
    bne xs_ld
    movs r5, #1
xs_ld:
    mov r0, r5
    bl rbyte
    movs r0, #0
    cbz r5, xs_li
    {mov32('r0', PADP)}
    ldr r0, [r0]
    cbz r0, xs_li
    ldrb.w r0, [r0, #{PAD_NOW}]
xs_li:
    bl rbyte
    movs r0, #0
    cbz r5, xs_lp
    {mov32('r1', LDTOTAL)}
    ldr r1, [r1]
    cbz r1, xs_lp
    {mov32('r0', LDDONE)}
    ldr r0, [r0]
    movs r2, #100
    muls r0, r0, r2
    {udiv('r0', 'r0', 'r1')}
    cmp r0, #100
    bls xs_lp
    movs r0, #100
xs_lp:
    bl rbyte
    {mov32('r0', CARDIN)}
    bl rbat
    bl kitcount
    subs r0, #10
    bl rbyte
    {mov32('r0', PAGE)}
    bl rbat
    {mov32('r6', SK)}
    ldrb r0, [r6]
    bl rbyte
    ldrb r0, [r6, #1]
    adds r0, #1
    bl rbyte
    {mov32('r0', SECS)}
    ldr r0, [r0]
    bl r21
    bl mxget
    ldrb r0, [r0, #4]
    bl rbyte
    @ no kit: number -1, which has no name
    movs r0, #1
    bl evval
    subs r0, #1
    bl kitname
    bl rname
    @ the @LOCK kit's name while it is on its way or locked (SK states 1..4)
    movs r0, #0
    ldrb r1, [r6]
    subs r1, #1
    cmp r1, #4
    bhs xs_sk
    ldrb r0, [r6, #1]
    bl kitname
xs_sk:
    bl rname
    @ the pan mirror, after the names
    movs r0, #9
    bl evbyte
    @ the window, pulse off, accent off, drop-out, the settings row, the bar count; then free play's drift and
    @ the run's: the last bar's hits and its mean error in ms + 8192 (u14)
    bl trget
    add.w r6, r0, #{S_WIN}
    movs r5, #0
xs_m:
    ldrb r0, [r6, r5]
    bl rbyte
    adds r5, #1
    cmp r5, #6
    blo xs_m
    subs r6, #{S_WIN - T_FR}
xs_d:
    ldrb r0, [r6, #5]
    bl rbyte
    ldrsh.w r0, [r6, #6]
    add.w r0, r0, #8192
    bl r14
    subs r6, #{T_FR - T_DR}
    subs r5, #3
    bhi xs_d
    @ the velocity curve, last
    bl vcget
    b x_rbend

x_kits:
    cmp r7, #2
    bne x_len
    bl kitcount
    mov r7, r0
    subs r0, r4, #1
    cmp r0, r7
    bhs x_range
    ldrb r5, [r6, #1]
    subs r0, r7, r0
    cmp r5, r0
    bls xk_n
    mov r5, r0
xk_n:
    cmp r5, #16
    bls xk_m
    movs r5, #16
xk_m:
    bl rackok
    mov r0, r7
    bl rbyte
    mov r0, r4
    bl rbyte
    mov r0, r5
    bl rbyte
    bl rsend
xk_l:
    cmp r5, #0
    beq x_out
    bl xitem
    mov r0, r4
    bl rbyte
    subs r0, r4, #1
    bl kitname
    mov r6, r0
    mov r0, r1
    bl rbyte
    mov r0, r6
    bl rname
    bl rsend
    adds r4, #1
    subs r5, #1
    b xk_l

x_kitname:
    cmp r7, #0
    beq x_len
    cmp r7, #12
    bhi x_len
    bl kitcount
    mov r4, r0
    movs r5, #0
xn_l:
    cmp r5, r4
    bhs x_nf
    mov r0, r5
    bl kitname
    cbz r0, xn_next
    movs r2, #0
xn_c:
    ldrb r1, [r6, r2]
    bl upc
    mov r3, r1
    ldrb r1, [r0, r2]
    bl upc
    cmp r1, r3
    bne xn_next
    adds r2, #1
    cmp r2, r7
    blo xn_c
    cmp r2, #12
    beq xn_hit
    ldrb r3, [r0, r2]
    cbz r3, xn_hit
xn_next:
    adds r5, #1
    b xn_l
xn_hit:
    adds r4, r5, #1
    b xk_sel
x_kitstep:
    cmp r7, #0
    bne x_len
    movs r0, #1
    bl evval
    cmp r0, #0
    beq x_busy
    mov r1, r8
    cmp r1, #{C_KITNEXT}
    bne xk_prev
    adds r0, #2
xk_prev:
    subs r4, r0, #1
    b xk_sel
x_kit:
    cmp r7, #1
    bne x_len
xk_sel:
    @ the kit r4 (1-based; 0 none)
    subs r0, r4, #1
    bmi x_range
    mov r5, r4
    bl kitsel
    cmp r0, #{ST_OK}
    beq x_ack1
xk_nak:
    mov r1, r0
    b x_nak

xtog:
    @ (event field) for a command 0 / 1 / none that sets what the field reports: returns only for a change, r5 the
    @ new value; else the reply is sent from here (r5 the value, or a range NAK). r7 changes
    mov r7, lr
    bl evval
    mov r5, r0
    mov lr, r7
xck:
    @ the same with the value now in r5
    cmp r4, #{QUERY}
    beq x_ack1
    cmp r4, #1
    bhi x_range
    cmp r4, r5
    beq x_ack1
    mov r5, r4
    bx lr

x_lock:
    movs r0, #2
    bl xtog
    bl lkget
    ldrb r1, [r0]
    movs r2, #1
    eors r1, r2
    strb r1, [r0]
    movs r0, #1
    bl evval
    mov r2, r0
    mov r1, r5
    movs r0, #{TAG_LOCK}
    bl log
    bl homeln
    b x_ack1

x_metro:
    @ off the home and metronome pages a set is refused (busy), a query is not
    {mov32('r0', PAGE)}
    ldrb r0, [r0]
    cbz r0, xm_ok
    cmp r0, #{MPAGE}
    beq xm_ok
    cmp r4, #1
    bls x_busy
xm_ok:
    movs r0, #5
    bl xtog
    cbz r4, xm_stop
    bl #{METROSTART:#x}
    b x_ack1
xm_stop:
    bl #{METROSTOP:#x}
    b x_ack1

x_transport:
    movs r6, #4
    b xf_flag
x_stream:
    movs r6, #1
    b xf_flag
x_events:
    movs r6, #2
xf_flag:
    @ a flag bit (r6) of MXF: query or set
    bl mxget
    ldrb r5, [r0, #4]
    ands r5, r6
    beq xf_0
    movs r5, #1
xf_0:
    bl xck
    bl mxget
    ldrb r1, [r0, #4]
    eors r1, r6
    strb r1, [r0, #4]
    b x_ack1

x_boost:
    @ 0 off, 1 S+; 2 (0.14 to 0.17: every hit at 127) is out of range since the velocity curve does that (global 23)
    movs r0, #3
    bl xtog
    {mov32('r0', SBON)}
    strb r5, [r0]
    bl sbsync
    bl homest
    bne x_ack1
    bl #{SENSDRAW:#x}
    b x_ack1

x_mirror:
    @ the pan mirror, as the short Left+Right press switches it
    movs r0, #9
    bl xtog
    movs r0, #1
    bl pmswitch
    b x_ack1

x_grid:
    movs r0, #4
    bl xtog
    bl vsget
    strb r5, [r0, #{V_ON}]
    movs r1, #1
    cbz r5, xg_off
    strb r1, [r0, #{V_REDRAW}]
    b x_ack1
xg_off:
    strb r1, [r0, #{V_LEAVE}]
    b x_ack1

x_mpage:
    {mov32('r0', PAGE)}
    ldrb r0, [r0]
    cmp r0, #0
    bne x_busy
    {mov32('r0', LDBUSY)}
    ldrb r0, [r0]
    cmp r0, #0
    bne x_busy
    bl vsget
    movs r1, #1
    strb r1, [r0, #{V_REDRAW}]
    bl fbclear
    bl #{METROPAGE:#x}
    b x_one

x_tstart:
    @ (lesson 1.., [the kind: 0 guided, 1 wait for me, 2 graduation, 3 free]) the lesson read, training on (if off) and
    @ its run started. Off home or while a kit loads: busy. A start that fails leaves training off when it was off (r7, the
    @ mode before). With a mode screen or a run on, a lesson the list has marked bad is refused before it is read, and what
    @ is on goes on; one that fails as it is read has taken the old one's place in memory, so training ends
    subs r0, r7, #1
    cmp r0, #1
    bhi x_len
    movs r5, #0
    cmp r7, #2
    bne xts_1
    ldrb r5, [r6, #1]
    cmp r5, #{K_FREE}
    bhi x_range
xts_1:
    {mov32('r0', PAGE)}
    ldrb r0, [r0]
    cmp r0, #0
    bne x_busy
    bl kbusy
    cmp r0, #0
    bne x_busy
    bl trget
    mov r6, r0
    ldrb r7, [r6, #{T_MODE}]
    cbnz r7, xts_2
    bl trscan
xts_2:
    ldrb r1, [r6, #{T_N}]
    subs r0, r4, #1
    cmp r0, r1
    bhs x_nf
    cmp r7, #2
    blo xts_ld
    add.w r1, r6, r0, lsl #5
    ldrb.w r1, [r1, #{T_LIST + 31}]
    cbnz r1, xts_bad
xts_ld:
    strb r0, [r6, #{T_CUR}]
    bl trload
    cbnz r0, xts_fail
    cbnz r7, xts_go
    bl tron
xts_go:
    mov r0, r5
    bl trstart
    mov r5, r4
    b x_ack1
xts_fail:
    cmp r7, #2
    blo xts_bad
    bl trexit
xts_bad:
    movs r1, #{ST_BAD}
    b x_nak
    @ the exits, in the middle of the handlers so that their branches reach
x_nf:
    movs r1, #{ST_NOTFOUND}
    b x_nak
x_len:
    movs r1, #{ST_LEN}
    b x_nak
x_range:
    movs r1, #{ST_RANGE}
    b x_nak
x_unsup:
    movs r1, #{ST_UNSUP}
    b x_nak
x_busy:
    movs r1, #{ST_BUSY}
x_nak:
    mov r0, r8
    bl nakmsg
    b x_out
x_tstop:
    @ training off (the tempo and metronome back) -> 0
    bl trget
    ldrb r0, [r0, #{T_MODE}]
    cbz r0, xtp_0
    bl trexit
xtp_0:
    movs r5, #0
    b x_ack1
x_one:
    movs r5, #1
x_ack1:
    @ an OK reply with one byte, r5
    bl rackok
    mov r0, r5
x_rbend:
    @ the handlers' shared ends: a last byte (x_rbend) or 14-bit value (x_r14end), then the reply is sent
    bl rbyte
    b x_send
x_r14end:
    bl r14
x_send:
    bl rsend
x_out:
    pop {{r4, r5, r6, r7, r8, r9, r10, pc}}

x_tstep:
    cmp r7, #1
    bne x_len
    cmp r4, #1
    bhi x_range
    mov r0, r4
    bl tstep
    b xt_rep
x_tempo:
    cbz r7, xt_rep
    cmp r7, #2
    bne x_len
    ldrb r0, [r6, #1]
    lsls r4, r4, #7
    orrs r0, r4
    mov r1, r0
    subs r1, #{TMIN}
    cmp r1, #{TMAX - TMIN}
    bhi x_range
    bl settempo
xt_rep:
    bl rackok
    {mov32('r0', TEMPO)}
    ldrh r0, [r0]
    b x_r14end

x_tlist:
    @ the lessons (read from the card when training is off, busy then while a kit loads): count, error; per lesson (7F)
    @ number, bad, name
    bl trget
    mov r6, r0
    ldrb r0, [r6, #{T_MODE}]
    cbnz r0, xtl_go
    bl kbusy
    cmp r0, #0
    bne x_busy
    bl trscan
xtl_go:
    bl rackok
    ldrb r5, [r6, #{T_N}]
    mov r0, r5
    bl rbyte
    ldrb r0, [r6, #{T_ERR}]
    bl rbyte
    bl rsend
    movs r4, #0
    adds r6, #{T_LIST}
xtl_l:
    cmp r4, r5
    bhs x_out
    bl xitem
    adds r4, #1
    mov r0, r4
    bl rbyte
    ldrb r0, [r6, #31]
    bl rbyte
    mov r0, r6
    movs r1, #16
    bl rnamen
    bl rsend
    adds r6, #32
    b xtl_l

x_tstate:
    @ mode, lesson, lessons, wait, error, its line u14, tempo u14, BPM start u14, goal u14, beats, steps a bar,
    @ bars, the step (127 none), the last bar's result (on time, expected), the totals u14 (bars, on time, early,
    @ late, wrong, expected), this bar's counters (on time, early, late, wrong), the lesson's name (16)
    @ most of them from the lists at x_tst
    bl trget
    mov r6, r0
    bl rackok
    adr.w r5, x_tst
    bl rfmt
    ldrb r0, [r6, #{T_CUR}]
    adds r0, #1
    bl rbyte
    bl rfmt
    {mov32('r0', TEMPO)}
    ldrh r0, [r0]
    bl r14
    bl rfmt
    movs r0, #127
    ldrb.w r1, [r6, #{T_LES}]
    cmp r1, #0xFF
    beq xst_p
    movs r1, #{T_LASTP}
    ldrsh r1, [r6, r1]
    cmp r1, #0
    blt xst_p
    mov r0, r1
    bl tridx
xst_p:
    bl rbyte
    bl rfmt
    mov r0, r6
    adds r0, #{T_NAME}
    movs r1, #16
    bl rnamen
    @ graduation passed, passing bars in a row, low bars in a row, the hits the scorer took u14
    bl rfmt
    add.w r6, r6, #{T_STRK}
    bl rfmt
    b x_send

xpadv:
    @ (r5 input, r6 field) -> r0 the value as the messages carry it: tune and pan + 64
    push {{lr}}
    mov r0, r5
    mov r1, r6
    bl padrd
    cmp r6, #1
    beq xpv_s
    cmp r6, #4
    bne xpv_out
xpv_s:
    adds r0, #64
xpv_out:
    pop {{pc}}

x_getpad:
    cmp r7, #1
    bne x_len
    subs r5, r4, #1
    cmp r5, #{NIN}
    bhs x_range
    mov r0, r5
    bl inrec
    cmp r0, #0
    beq x_busy
    mov r7, r0
    bl rackok
    mov r0, r4
    bl rbyte
    movs r6, #1
xg_l:
    bl xpadv
    bl rbyte
    adds r6, #1
    cmp r6, #13
    blo xg_l
    @ the sample's location: 1 card, 0 built-in (the record's + 0x0D); then a built-in sound's number u14, 0 for a card one
    ldrb r4, [r7, #0xd]
    mov r0, r4
    bl rbyte
    movs r0, #0
    cbnz r4, xg_smp
    ldrh r0, [r7]
    adds r0, #1
xg_smp:
    b x_r14end

xp_smp:
    @ (location, SAMPLEF, number u14): built-in inputs only. padstep has the stock's Left handler store
    @ it and send it to the sound engine
    ldrb r0, [r6, #1]
    cmp r0, #{SAMPLEF}
    bne x_len
    subs r5, r4, #1
    cmp r5, #{NIN}
    bhs x_range
    ldrb r7, [r6, #2]
    ldrb r0, [r6, #3]
    lsls r7, r7, #7
    orrs r7, r0
    subs r0, r7, #1
    cmp r0, #{NSAMPLE}
    bhs x_range
    bl xidle
    mov r0, r5
    bl inrec
    cmp r0, #0
    beq x_busy
    ldrb r1, [r0, #0xd]
    cmp r1, #0
    bne x_unsup
    subs r7, #1
    mov r0, r5
    movs r1, #{SAMPLEF}
    mov r2, r7
    bl padstep
    mov r7, r0
    bl rackok
    mov r0, r4
    bl rbyte
    movs r0, #{SAMPLEF}
    bl rbyte
    adds r0, r7, #1
    b x_r14end

x_setpad:
    cmp r7, #4
    beq xp_smp
    cmp r7, #3
    bne x_len
    subs r5, r4, #1
    cmp r5, #{NIN}
    bhs x_range
    ldrb r7, [r6, #2]
    ldrb r6, [r6, #1]
    cmp r6, #{LOCF}
    beq xp_fld
    subs r0, r6, #1
    cmp r0, #12
    bhs x_range
xp_fld:
    bl xidle
    mov r0, r5
    bl inrec
    cmp r0, #0
    beq x_busy
    cmp r6, #{LOCF}
    beq xp_loc
    cmp r6, #9
    bhs xp_vel
xp_step:
    mov r1, r6
    bl padent
    ldrb r0, [r3, #11]
    cbz r0, xp_u
    subs r7, #64
xp_u:
    ldrsb r0, [r3, #9]
    cmp r7, r0
    blt x_range
    ldrsb r0, [r3, #10]
    cmp r7, r0
    bgt x_range
    mov r0, r5
    mov r1, r6
    mov r2, r7
    bl padstep
    cmp r0, r7
    bne x_busy
    b xp_rep
xp_loc:
    @ the card: in a card kit whose load left a layer of this input in memory (present and loaded, as the message to the sound
    @ engine, 0x29580, takes a layer), else not found; a built-in kit: not supported. The stock reads no file for it
    cmp r7, #1
    bhi x_range
    bne xp_step
    ldrb r2, [r0, #0xd]
    cmp r2, #1
    beq xp_step
    movw r2, #{KIT_CARD}
    ldrb r2, [r1, r2]
    cmp r2, #0
    beq x_unsup
    {mov32('r2', CARDIN)}
    ldrb r2, [r2]
    cmp r2, #0
    beq x_nf
    ldr r1, [r1, #4]
    cmp r1, #0
    beq x_nf
    movs r2, #{LAYER_REC}
    mla r1, r5, r2, r1
    adds r1, #{LAYERS}
    movs r2, #2
xl_l:
    ldrb r0, [r1, #{LAYER_ON}]
    cbz r0, xl_next
    ldrb r0, [r1, #{LAYER_ON + 1}]
    cmp r0, #0
    bne xp_step
xl_next:
    adds r1, #{LAYER_B}
    subs r2, #1
    bne xl_l
    b x_nf
xp_vel:
    @ velocity ranges: card samples only, each layer's min not above its max
    ldrb r2, [r0, #0xd]
    cmp r2, #1
    bne x_unsup
    ldr r0, [r1, #4]
    cmp r0, #0
    beq x_unsup
    cmp r7, #127
    bhi x_range
    lsls r2, r5, #2
    add r0, r2
    adds r0, #0x26
    mov r1, r6
    subs r1, #9
    movs r2, #1
    eors r2, r1
    ldrb r3, [r0, r2]
    lsls r2, r1, #31
    bne xp_max
    cmp r7, r3
    bhi x_range
    b xp_wr
xp_max:
    cmp r7, r3
    blo x_range
xp_wr:
    strb r7, [r0, r1]
xp_rep:
    bl rackok
    mov r0, r4
    bl rbyte
    mov r0, r6
    bl rbyte
    bl xpadv
    b x_rbend

xidle:
    @ returns on the home screen with no kit loading, else the reply is busy (r0..r3 change)
    push {{lr}}
    {mov32('r0', PAGE)}
    ldrb r0, [r0]
    cbnz r0, xi_out
    bl kloading
xi_out:
    pop {{r1}}
    cmp r0, #0
    bne x_busy
    bx r1

x_save:
    cmp r7, #1
    bne x_len
    cmp r4, #1
    bne x_unsup
    bl xidle
    bl #{GSAVE:#x}
    b x_one

x_drive:
    @ USB storage mode, from USB only. () -> why the last stay ended; (seconds u14) -> a token, used up by the next start and good
    @ for UDTOKEN ticks; (seconds, token u14) -> started by udpoll once this reply is out (a token not ours: not found)
    {mov32('r0', MXSRC)}
    ldrb r0, [r0]
    cmp r0, #0
    bne x_unsup
    bl udget
    mov r5, r0
    cmp r7, #0
    beq xu_why
    cmp r7, #2
    beq xu_len
    cmp r7, #4
    bne x_len
xu_len:
    ldrb r0, [r6, #1]
    lsls r4, r4, #7
    orrs r4, r0
    sub.w r0, r4, #{UDMIN}
    movw r1, #{UDMAX - UDMIN}
    cmp r0, r1
    bhi x_range
    bl udready
    cmp r0, #{ST_OK}
    bne xk_nak
    {mov32('r3', FREETICK)}
    ldr r3, [r3]
    cmp r7, #2
    bne xu_go
    movs r0, #1
    strb r0, [r5, #{UDV_M}]
    strh r4, [r5, #{UDV_SECS}]
    str r3, [r5, #{UDV_T}]
    movw r0, #40503
    muls r0, r3
    ubfx r7, r0, #2, #14
    strh r7, [r5, #{UDV_TOK}]
    b xu_rep
xu_go:
    @ a wrong or late confirmation uses the token up too
    ldrb r1, [r5, #{UDV_M}]
    movs r0, #0
    strb r0, [r5, #{UDV_M}]
    cmp r1, #1
    bne x_nf
    ldrh r0, [r5, #{UDV_SECS}]
    cmp r0, r4
    bne x_nf
    ldrb r0, [r6, #2]
    ldrb r1, [r6, #3]
    orr r1, r1, r0, lsl #7
    ldrh r0, [r5, #{UDV_TOK}]
    cmp r0, r1
    bne x_nf
    ldr r0, [r5, #{UDV_T}]
    subs r0, r3, r0
    movw r1, #{UDTOKEN}
    cmp r0, r1
    bhs x_nf
    str r3, [r5, #{UDV_T}]
    movs r0, #2
    strb r0, [r5, #{UDV_M}]
    movs r7, #0
xu_rep:
    bl rackok
    mov r0, r7
    bl r14
    mov r0, r4
    b x_r14end
xu_why:
    ldrb r5, [r5, #{UDV_WHY}]
    b x_ack1

x_getglob:
    bl rackok
    movs r0, #{NGLOB}
    bl rbyte
    movs r5, #1
xgg_l:
    mov r0, r5
    bl globrd
    bl r14
    adds r5, #1
    cmp r5, #{NGLOB + 1}
    blo xgg_l
    b x_send

x_setglob:
    cmp r7, #3
    bne x_len
    subs r0, r4, #1
    cmp r0, #{NGLOB}
    bhs x_range
    ldrb r1, [r6, #1]
    ldrb r0, [r6, #2]
    lsls r1, r1, #7
    orrs r1, r0
    mov r0, r4
    bl globset
    cmp r0, #{ST_OK}
    bne xk_nak
    bl rackok
    mov r0, r4
    bl rbyte
    mov r0, r4
    bl globrd
    b x_r14end

x_metrics:
    @ the values from the lists at x_mxt
    bl mxget
    mov r6, r0
    bl rackok
    adr.w r5, x_mxt
    bl rfmt
    ldr r0, [r6, #0x14]
    lsrs r0, r0, #1
    bl r21
    bl rfmt
    bl lsget
    ldrb r0, [r0, #9]
    bl r14
    bl rfmt
    bl rsend
    movs r4, #0
    mov r7, r5
    add.w r6, r6, #{MXMET - MX}
xmt_l:
    bl xitem
    adds r4, #1
    mov r0, r4
    bl rbyte
    mov r5, r7
    bl rfmt
    bl rsend
    adds r6, #16
    cmp r4, #{NIN}
    blo xmt_l
    b x_out

x_mreset:
    movs r0, #{TIMER1}
    bl #{IRQOFF:#x}
    bl mxget
    movs r1, #0
    strb r1, [r0, #7]
    str r1, [r0, #0x14]
    str r1, [r0, #0x18]
    str r1, [r0, #0x1c]
    add.w r2, r0, #{MXMET - MX}
    mov.w r3, #{NIN * 16}
xmr_l:
    subs r3, #4
    str r1, [r2, r3]
    bne xmr_l
    movs r0, #{TIMER1}
    bl #{IRQON:#x}
    b x_one

x_keys:
    @ [keys 0..15 (bit 0 Up, 1 Down, 2 Right, 3 Left) [ms u14]] -> the keys injected, ms until they are
    @ released (0: held until 70 00). The keys are OR'ed into what the key scanner reads, as if held
    bl xget
    mov r5, r0
    cbz r7, xj_q
    cmp r7, #1
    beq xj_1
    cmp r7, #3
    bne x_len
xj_1:
    cmp r4, #16
    bhs x_range
    movs r0, #0
    cmp r7, #3
    bne xj_set
    ldrb r0, [r6, #1]
    ldrb r1, [r6, #2]
    lsls r0, r0, #7
    orrs r0, r1
xj_set:
    lsls r6, r0, #1
    strb r4, [r5, #{X_INJ}]
    movs r0, #0
    strb r0, [r5, #{X_DLON}]
    cbz r6, xj_q
    cbz r4, xj_q
    bl now
    add r0, r6
    str r0, [r5, #{X_DL}]
    movs r0, #1
    strb r0, [r5, #{X_DLON}]
xj_q:
    bl rackok
    ldrb r0, [r5, #{X_INJ}]
    bl rbyte
    movs r6, #0
    ldrb r0, [r5, #{X_DLON}]
    cbz r0, xj_r
    bl now
    ldr r1, [r5, #{X_DL}]
    subs r0, r1, r0
    bmi xj_r
    lsrs r6, r0, #1
xj_r:
    mov r0, r6
    b x_r14end

x_hit:
    @ (location 1..17, velocity 1..127): a hit as the trigger scan delivers one, to the page's input handler
    @ (INHAND) with timer 1 held off, and velhook giving it this velocity -> location, velocity, the input the
    @ handler took + 1 (PADP + 0x20C), 1 if the velocity stage ran. The event as 0x283A4 builds it: byte 0 the input
    @ (1..12), 0x0C with the pedal state 0..2 at +0x19 (13..15, the hi-hat open, half, closed), 0x0F (16 the pedal
    @ chick, 17 the splash: SPLASH set for the call, then as it was); +0x12 the raw reading. No handler: busy
    cmp r7, #2
    bne x_len
    subs r5, r4, #1
    cmp r5, #{NIN}
    bhs x_range
    ldrb r7, [r6, #1]
    subs r0, r7, #1
    cmp r0, #127
    bhs x_range
    {mov32('r0', INHAND)}
    ldr r0, [r0]
    cmp r0, #0
    beq x_busy
    mov r9, r0
    bl xget
    mov r6, r0
    adds r0, #{X_EV}
    movs r1, #0
    movs r2, #0
    mov r3, r5
    cmp r5, #12
    blo xh_ev
    movs r3, #0x0C
    mov r2, r5
    subs r2, #12
    cmp r5, #15
    blo xh_ev
    movs r3, #0x0F
    mov r1, r5
    subs r1, #15
    movs r2, #0
xh_ev:
    mov r10, r1
    strb r3, [r0]
    strb r7, [r0, #0x12]
    strb r2, [r0, #0x19]
    movs r0, #{TIMER1}
    bl #{IRQOFF:#x}
    {mov32('r5', SPLASH)}
    ldrb r0, [r5]
    mov r1, r10
    strb r1, [r5]
    mov r10, r0
    strb r7, [r6, #{X_OVR}]
    mov r0, r6
    adds r0, #{X_EV}
    blx r9
    mov r0, r10
    strb r0, [r5]
    ldrb r7, [r6, #{X_OVR}]
    movs r0, #0
    strb r0, [r6, #{X_OVR}]
    {mov32('r0', PADP)}
    ldr r0, [r0]
    ldrb.w r5, [r0, #{PAD_NOW}]
    movs r0, #{TIMER1}
    bl #{IRQON:#x}
    bl rackok
    mov r0, r4
    bl rbyte
    mov r0, r7
    bl rbyte
    adds r0, r5, #1
    bl rbyte
    lsrs r0, r7, #7
    b x_rbend

x_screen:
    @ [band 0..14] -> that band of the framebuffer, else all 15 in turn, each its own reply (xband): the first
    @ now if there is room, the rest from mxpoll. A new request replaces one still running
    cmp r7, #1
    bhi x_len
    movs r5, #0
    movs r6, #15
    cmp r4, #{QUERY}
    beq xsc_go
    cmp r4, #15
    bhs x_range
    mov r5, r4
    movs r6, #1
xsc_go:
    @ the bands go out from a copy taken now, with the frame counter of now, so they are one picture
    bl xget
    ldrh r1, [r0, #{X_FRAME}]
    strh r1, [r0, #{X_SFR}]
    {mov32('r1', FB)}
    {mov32('r2', XSNAP)}
    movw r3, #3600
xsc_cp:
    subs r3, #4
    ldr r4, [r1, r3]
    str r4, [r2, r3]
    bne xsc_cp
    strb r5, [r0, #{X_DB}]
    strb r6, [r0, #{X_DN}]
    {mov32('r1', MXSRC)}
    ldrb r1, [r1]
    strb r1, [r0, #{X_DSRC}]
    bl xpoll
    b x_out
"""
