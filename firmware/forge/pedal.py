"""The hi-hat pedal: calibration from its steady rest, the thresholds, its mode."""
from .asm import mov32, udiv
from .stock import HHCAL, HHSET, HHTHR, PSTATE
from .state import HHCAND, HHLOW, HHMODE, HHOFF, HHPMODE, HHTOP, VS, VS2
from .tuning import HHCMIN, HHDRIFT, HHLIVE, HHNOPED, HHSTABLE, HHSTEADY, PJIT, PSPAN
from .layout import PDW

CALIBRATION = f"""
hhcal:
    @ 0.3U: entered by b.w from HHCAL inside 0x2724C (r1 = the channel's state byte, r2 = the raw reading),
    @ after the stock has written its raw thresholds from the Position Settings and before it compares.
    @ 0.3W: 0x2724C runs only for a pedal on VARIABLE, on whichever channel record that is (not 17, as the
    @ unit showed), so: its state byte's offset into HHOFF and HHMODE's count back to HHLIVE; the largest raw
    @ 0.3X: once the rest reference (VS2 + 62, see hhrest) is HHCMIN or more the thresholds are ours (0.3Y: the
    @ Position Settings as points of the travel between the lowest steady reading and the rest). Then the replaced ldrb.w ip, [r1] and back. r1 is left as it came; no bl in here: lr is
    @ left alone, its stack slot carries the return address
    push {{r0, r2, r3, lr}}
    {mov32('r3', HHOFF)}
    {mov32('r0', 0x10000600)}
    subs r0, r1, r0
    strh r0, [r3]
    ldrb r0, [r3, #-1]
    and r0, r0, #0xE0
    orr r0, r0, #{HHLIVE}
    strb r0, [r3, #-1]
    @ 0.3X: the thresholds from the rest reference (VS2 + 62, steady readings only, set by the main loop)
    {mov32('r3', VS2 + 62)}
    ldrb r0, [r3]
    cmp r0, #{HHCMIN}
    blo hc_out
    @ 0.3Y: the Position Settings as points of the pedal's own travel: low (HHLOW below half the rest, else
    @ 0) = 0, rest = 127; open above low + OPEN * span / 127, closed below low + CLOSE * span / 127. Read
    @ on every call, so an edit on the Position Settings screen applies at once
    {mov32('r3', HHLOW)}
    ldrb r2, [r3]
    cmp.w r2, r0, lsr #1
    it hs
    movhs r2, #0
    subs r0, r0, r2
    push {{r1}}
    {mov32('r3', HHSET)}
    ldrb r1, [r3]
    ldrb r3, [r3, #1]
    muls r1, r0
    muls r3, r0
    mov.w ip, #127
    {udiv('r1', 'r1', 'r12')}
    {udiv('r3', 'r3', 'r12')}
    add r1, r2
    add r3, r2
    {mov32('r2', HHTHR)}
    strb r1, [r2]
    strb r3, [r2, #1]
    pop {{r1}}
hc_out:
    {mov32('r0', (HHCAL + 4) | 1)}
    str r0, [sp, #12]
    pop {{r0, r2, r3}}
    ldrb.w ip, [r1]
    pop {{pc}}

hhrest:
    @ 0.3X: (raw sample, one per fade step) the rest reference in VS2 + 62 from steady readings only: a run of
    @ HHSTABLE samples, each within HHSTEADY of the one before (HHCAND keeps the last), is steady, so one spike
    @ breaks the run instead of setting the scale. A steady reading above the
    @ reference becomes it; one below it by 7 or more but within an eighth of it lowers it by 1 a second
    @ (every 25 steady samples); one below half of it is a press and lowers HHLOW. Changes r0..r3, ip.
    @ 0.3Z: a reading of HHNOPED or more is no pedal: it breaks the steady run and is never a calibration point
    {mov32('r3', HHCAND)}
    cmp r0, #{HHNOPED}
    blo hr_live
    movs r1, #0
    strb r1, [r3, #1]
    bx lr
hr_live:
    ldrb r1, [r3]
    ldrb r2, [r3, #1]
    strb r0, [r3]
    subs.w ip, r0, r1
    it lt
    rsblt ip, ip, #0
    cmp ip, #{HHSTEADY}
    bls hr_same
    movs r2, #0
    strb r2, [r3, #1]
    bx lr
hr_same:
    adds r2, #1
    cmp r2, #250
    it hi
    movhi r2, #226          @ 0.3Y: 251 -> 226 keeps the count mod 25, so a second is 25 samples
    strb r2, [r3, #1]
    cmp r2, #{HHSTABLE}
    blo hr_out
    {mov32('r1', VS2 + 62)}
    ldrb ip, [r1]
    cmp r0, ip
    bls hr_low
    strb r0, [r1]
    {mov32('r3', HHTOP)}
    movs r1, #0
    strb r1, [r3]
    bx lr
hr_low:
    @ 0.3Y: a steady reading in the top 3 % of the reference restarts HHTOP (seconds without one)
    sub.w r3, ip, ip, lsr #5
    cmp r0, r3
    blo hr_nottop
    {mov32('r3', HHTOP)}
    movs r1, #0
    strb r1, [r3]
    bx lr
hr_nottop:
    adds r3, r0, #6
    cmp r3, ip
    bhs hr_press
    sub.w r3, ip, ip, lsr #3
    cmp r0, r3
    blo hr_press
    movs r3, #25
    {udiv('r1', 'r2', 'r3')}
    mls r1, r1, r3, r2
    cbnz r1, hr_out
    @ 0.3Y: lowered only after HHDRIFT seconds of steady readings without one in the top 3 %
    {mov32('r3', HHTOP)}
    ldrb r1, [r3]
    cmp r1, #{HHDRIFT}
    itt lo
    addlo r1, #1
    strblo r1, [r3]
    blo hr_out
    sub.w ip, ip, #1
    {mov32('r1', VS2 + 62)}
    strb ip, [r1]
    bx lr
hr_press:
    cmp r0, ip, lsr #1
    bhs hr_out
    {mov32('r3', HHLOW)}
    ldrb r1, [r3]
    cmp r0, r1
    it lo
    movlo r1, r0
    strb r1, [r3]
hr_out:
    bx lr

pfill:
    @ 0.3X: (raw) -> r0 = the pedal bar's fill: 0 from the rest reference less PJIT (0.3Y; 0.3X: 4 %; at least PSPAN as
    @ the reference) up, full at the lowest steady reading (HHLOW, 0 until one was seen) and below, linear
    @ between. 0.3Z: a reading of HHNOPED or more (no pedal) is no travel: 0. Changes r0..r3
    @ 0.19A: the full width is PDW, all its callers'
    movs r1, #{PDW}
    cmp r0, #{HHNOPED}
    bhs pf_zero
    {mov32('r2', VS2 + 62)}
    ldrb r2, [r2]
    cmp r2, #{PSPAN}
    it lo
    movlo r2, #{PSPAN}
    subs r2, #{PJIT}
    {mov32('r3', HHLOW)}
    ldrb r3, [r3]
    cmp r3, r2
    it hs
    movhs r3, #0
    cmp r0, r2
    bhs pf_zero
    cmp r0, r3
    bls pf_full
    subs r0, r2, r0
    muls r0, r1
    subs r2, r2, r3
    {udiv('r0', 'r0', 'r2')}
    bx lr
pf_zero:
    movs r1, #0
pf_full:
    mov r0, r1
    bx lr

hhptr:
    @ 0.3W: () -> r0 = the pedal's state byte (+1: its raw reading): the record 0x2724C last ran on while
    @ HHMODE counts (VARIABLE), else channel 17's (SWITCH: 0x2781C and its variants). Changes r1 only
    {mov32('r0', HHMODE)}
    ldrb r1, [r0]
    tst r1, #0x1F
    beq hp_sw
    ldrh r1, [r0, #1]
    {mov32('r0', 0x10000600)}
    add r0, r1
    bx lr
hp_sw:
    {mov32('r0', PSTATE)}
    bx lr
"""

MODE_CHECK = f"""
hhmchk:
    @ 0.3Z: () the pedal's mode now (HHMODE counting: VARIABLE, else SWITCH) against the one last seen (HHPMODE); on a
    @ change (not the first one seen) the calibration starts again: rest reference, steady run, lowest reading, HHTOP
    @ and the Y check byte. Changes r0..r2
    {mov32('r0', HHMODE)}
    ldrb r1, [r0]
    tst r1, #0x1F
    ite eq
    moveq r1, #1
    movne r1, #2
    {mov32('r0', HHPMODE)}
    ldrb r2, [r0]
    cmp r2, r1
    it eq
    bxeq lr
    strb r1, [r0]
    cmp r2, #0
    it eq
    bxeq lr
    movs r1, #0
    {mov32('r0', VS2 + 62)}
    strb r1, [r0]
    {mov32('r0', VS + 38)}
    strb r1, [r0]
    {mov32('r0', HHCAND)}
    strb r1, [r0]
    strb r1, [r0, #1]
    strb r1, [r0, #3]
    movs r1, #0xFF
    strb r1, [r0, #2]
    bx lr
"""
