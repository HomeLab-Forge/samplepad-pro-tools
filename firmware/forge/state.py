"""Where the patch keeps its state in RAM: addresses, field offsets and the magic numbers that say a block is valid.

Main SRAM is full (the stock's data to 0x1000FA20, its stack to 0x1000FE20), so the first state sits in the 480 bytes from
there to the end, 0x10010000, and all later state in the peripheral SRAM at 0x20000000: no code, literal, pointer table
or scatter region of the stock firmware touches that. RAM holds garbage at power-on: each block starts with a magic number,
and its `...get` routine clears a block without it.
"""
from .stock import FB_SIZE

# ==== main SRAM ======================================================================================================
LS = 0x1000FE20           # log state: +0 LMAGIC, then wr, rd, seq, drops, flags; +0x0C the ORDER.TXT directory entry seen in the
                          # card scan (MAGIC, first cluster, size, a digit, a flag byte)
LMAGIC = 0x33474F4C       # 'LOG3'
MAGIC = 0x5244524F        # 'ORDR'
SK = LS + 0x1C            # the start-up kit from '@LOCK=NAME' in ORDER.TXT: +0 state (0 not parsed, 1 request pending, 2 request taken,
                          # 3 kit selected (waiting for its load), 4 done: locked, 5 none / not found / gave up), +1 the kit number
                          # (0-based, card kits from 10), +2 SECS low byte when the request started; cleared on the first pass
SENDBUF = LS + 0x20       # the USB transfer being sent: SENDN bytes at a time
SENDN = 32

SARR = SENDBUF + SENDN    # the sensitivity the trigger scan uses, one byte per table channel (17)
SBARM = SARR + 17         # Up+Down pressed: counts down from SBHOLD once both keys are up
SBON = SARR + 18          # the sensitivity boost is on; zeroed at a fresh view state and at every start-up
HHMODE = SARR + 19        # bits 0-4 count down from HHLIVE after each 0x2724C call (non-zero: the pedal's rear switch is on
                          # VARIABLE), bit 5 a mode was logged, bit 6 the mode logged (1 variable)
HHOFF = SARR + 20         # halfword, the state byte 0x2724C last ran on - 0x10000600 (the pedal's channel record + 0x1C)
HHCAND = SARR + 22        # the previous pedal sample
HHCCNT = SARR + 23        # samples (fade steps) in a row each within HHSTEADY of the one before (226..250 once past 250: the count
                          # mod 25 is kept)
HHLOW = SARR + 24         # the lowest steady reading (0xFF until one below half the rest was seen)
HHTOP = SARR + 25         # seconds of steady readings below the top 3 % of the rest reference (to HHDRIFT)
HHPMODE = SARR + 26       # the pedal mode last seen: 0 none yet, 1 SWITCH, 2 VARIABLE; a change restarts the calibration
RPTS = SARR + 27          # tempo repeat: 0 idle, else the lone Up (1) / Down (2) held, bit 7 a repeat has stepped
RPTN = SARR + 28          # halfword, now() & 0xFFFF of the next step (or, once released, of the end of the wait for its click)
RPTC = SARR + 30          # repeat steps so far (to RPTFASTN)
MBEAT = SARR + 31         # the beat in the bar (0-based, taken mod the bar's beats where read) of the last beat click

VS = 0x1000FE80           # play view state, 48 bytes: +0 VMAGIC, +8 the pads' velocities as shown (8 bytes), +33 the pedal's reading for
                          # the bar, +40 the velocities of Ext 1, Ext 2, Kick, Hi-Hat, +45.. bit per input: the hit played layer B
VMAGIC = 0x34574956       # 'VIW4'
VS2 = 0x1000FEB0          # hit state, 64 bytes, per group (pads 1..8, Ext1, Ext2, Kick): +0 last hit time (11 halfwords, timer ticks
                          # mod 65536), +22 the value shown (11 halfwords: with the metronome on the offset in ms, flag 4, else the
                          # running mean of the hit intervals in ticks, averaged over up to 4), +44 flags (11 bytes: 1 value shown, 2
                          # out of time (cell inverted), 4 value is an offset in ms, 8 hit within HITWIN, bits 6-7: how many
                          # intervals the mean has - 1), +55 the Ext1 input hit last (8 or 9), +56 last click time (word), +60 clicks
                          # since the last Q log, +61 the stock pedal state last logged, +62 the pedal's rest reference (the raw reading
                          # it is steady at when open), +63 unused
RING = 0x1000FEF0         # the log ring: LOGPKTS packets of 4 bytes, up to LOCK
LOGPKTS = 67
LOCK = RING + 4 * LOGPKTS # kit lock, 4 bytes to 0x10010000: +0 flags (bit 0 locked, bit 1 ready: Left+Right seen not both down
                          # since start-up, bit 2 this press came while a kit loaded: the stock's), +1 LKARM, +2 LKMAGIC
LKARM = LOCK + 1          # Left+Right pressed: counts down from LKHOLD once both keys are up (Left/Right swallowed till 0)
LKMAGIC = 0x4B4C          # 'LK': anything else reads as unlocked, not ready
assert LOCK + 4 == 0x10010000

# ==== peripheral SRAM ================================================================================================
LB = 0x20000000           # pad backlight, LBSIZE bytes: +0 LBMAGIC, +4 halfword ticks the timer interrupt still owns the LEDs (LBOWN,
                          # refilled every main-loop pass), +6 loop bits (pads whose loop plays), +7 fade bits (pads fading), +8 the
                          # PWM level per pad 0..8 (the interrupt's, copied to LEDBUF every tick), +16 the level the main loop
                          # wants per pad 0..LBMAX, +24 dither remainders 0..3, +32 per pad the hit time (now() & 0xFFFF,
                          # halfwords), +48 now() of the last loop toggle (word), +52 its pad, +54 the pads in CLK mode, +55 those
                          # of them lit (metronome on), +56 per pad the fade length in ticks its last hit set (halfwords; 0 reads
                          # as FADE_TICKS), also the length of its velocity bar's fade
LBMAGIC = 0x3544454C      # 'LED5'
LBSIZE = 72
assert LB % 4 == 0

# ---- SysEx ----------------------------------------------------------------------------------------------------------
MX = 0x20000100           # MXSIZE bytes
MXMAGIC = 0x3630584D      # 'MX06'
MXF = MX + 4              # flags: bit 0 hit stream, bit 1 events (on by default), bit 2 transport (FA/FB start, FC stop)
MXBYP = MX + 5            # a kit asked for by SysEx: its number + 1, which the kit lock lets through (kgsel)
MXSRC = MX + 6            # where the command being run came from: 0 USB, 1 5-pin (its replies go back there)
MXHD = MX + 7             # hits dropped from the hit queue (full)
MXRW, MXRR = MX + 8, MX + 10   # reply ring write and read index (packets)
MXHW, MXHR = MX + 12, MX + 13  # hit queue write (the timer 1 interrupt) and read (main loop) index
MXLF = MX + 14            # the kit's load flag (*kit + 8) at the last pass
MXEP = MX + 15            # events primed (the last values hold the state)
MXLT0 = MX + 0x10         # tick the current load started
MXLT = MX + 0x14          # ticks the last completed load took
MXLOADS, MXCMDS, MXNAKS, MXRD = MX + 0x18, MX + 0x1A, MX + 0x1C, MX + 0x1E   # counters (16 bit)
MXEVL = MX + 0x20         # the last value sent of each event field 1.. (halfwords from +0x22)
MXP = MX + 0x40           # SysEx assembly, USB then 5-pin, PSZ bytes each: +0 state (0 idle, 1 ours, 2 ours, too long),
PSZ = 0x48                # +1 length, +4.. up to PMAX bytes after F0
PMAX = 64
MXHQ = MX + 0xD0          # hit queue, HQN entries of 8 bytes: input, velocity, layer, flags (1 metronome count, 2 out of time), the
HQN = 16                  # value (count << 10 | surplus) halfword
MXMET = MX + 0x160        # metrics per input (17 x 16 bytes): +0 hits, +2 in time, +4 out of time (halfwords), +6 the largest
                          # velocity, +8 the sum of velocities, +12 the sum of |surplus| in ms (words)
MXRING = MX + 0x300       # reply ring, REPLYPKTS packets of 4 bytes, sent by flush after the log ring
REPLYPKTS = 512
MXRBUF = MX + 0xB00       # the message being built (RBMAX bytes), MXRLEN its length
RBMAX = 92
MXRLEN = MX + 0xB60
MXSIZE = 0xB64
MXCLR = 0x300             # bytes cleared at a fresh state (the rings' content needs none)
assert MXRING + 4 * REPLYPKTS == MXRBUF

# ---- the pan mirror -------------------------------------------------------------------------------------------------
PM = MX + MXSIZE          # PMSIZE bytes: +0 PMMAGIC, +4 on (bit 0), +5 the kit's pans are still to be sent, +8 now() when a
PMSIZE = 0x10             # Left+Right press began, +12 the message
PMMAGIC = 0x384D4950      # 'PIM8'

# ---- training -------------------------------------------------------------------------------------------------------
TR = PM + PMSIZE          # TRSIZE bytes
TRMAGIC = 0x394E5254      # 'TRN9'
T_MODE, T_CUR, T_N, T_MCUR, T_ERR, T_HOLD, T_SMET, T_WAIT = 4, 5, 6, 7, 8, 9, 10, 11
T_TPRESS, T_STEMPO, T_ELINE, T_CLK, T_BEAT, T_LASTP, T_WPOS, T_FM, T_WMASK = 12, 16, 18, 20, 24, 26, 28, 29, 30
T_BM, T_BEA, T_BLA, T_BWR, T_RM, T_RE, T_HQ, T_LES = 32, 33, 34, 35, 36, 37, 38, 39
T_RT, T_FT, T_DSIG, T_HW, T_HR = 40, 44, 48, 52, 53
T_TOT = 56                # halfwords: bars, matched, early, late, wrong, expected (free play and graduation score from these)
T_GUIDE = 68              # the guide level per pad (0..LBMAX), ledtick takes the larger of it and its own
T_HITS = 76               # hit ring, 8 x (time u32, input u8, velocity u8, T_DBLF u8, spare)
T_DBLF = 6                #   its byte set when the scorer took the hit as a double
T_NAME, T_BPMLO, T_BPMHI, T_BEATS, T_GRID, T_SPB, T_NBARS, T_NSTEPS, T_BEXP, T_CNT = 140, 156, 158, 160, 161, 162, 163, 164, 166, 170
T_PASS = 182              # graduation passed (events read it)
TRCLR = 184               # bytes a fresh state clears from the start; then T_DR .. TRCLR11
T_TCM, T_TCL = 184, 188   # TCMAGIC and the KITS/TRAIN folder's first cluster. Not cleared with the state: the card scan sets them
TCMAGIC = 0x4C435254      # 'TRCL'
T_LIST = 192              # lessons, 32 bytes each: name (15 + NUL), the 8.3 name (8), first cluster, size (byte 31: bad)
MAXL = 24
T_STRK, T_LOW, T_NHIT, T_DOFF, T_FVT, T_FVN, T_FV = 960, 961, 962, 964, 968, 972, 973   # passing bars in a row, low bars in a
                          # row, hits the scorer took (u16), the demo's inputs still to get a note off, free play: the time of the
                          # last verdict, a count of them, the verdict per slot (pads 0..7, Ext1, Ext2, Kick): 1 in time .. 4 wrong
# The metronome help and what else came to use the bytes behind the list. All zero is the default but for the window, the pulse
# and the accent, which trget sets; none is kept over a power cycle
T_DR = 984                # a lesson run's drift: +0 the sum of the bar's errors in ms (s32), +4 its hits, +5 the hits of
T_FR = 992                # the last bar closed, +6 that bar's mean error in ms (s16); T_FR the same for free play
S_WIN, S_NOPULSE, S_NOACC, S_DROP, S_CUR, T_BAR = 1000, 1001, 1002, 1003, 1004, 1005   # the timing window (tuning.WINS), the pulse
                          # off, the accent off, the drop-out on, the settings screen's row, the metronome's bars since it
                          # started (0 its first; 0xFF from a run's start until the next bar)
EXTV = 1006               # the last velocity of Ext 1, Ext 2 as hit (not faded), for their tiles
VC = 1008                 # the velocity curve, tuning.VCURVES[n]
S_NOTES, W_GRID = 1009, 1010   # the NOTES setting (lessondata.NOTEVALS), the lesson's own GRID (trnotes)
RIMV = 1011               # Ext 1B's (the rim's) velocity, for the dual-zone tile's lower bar, fading as VS + 40..43 do
UD_F, UD_T = 1012, 1014   # Up+Down: flags (bit 0 a press is on, bit 1 it was held UDLONG: S+ switched), now() & 0xFFFF when the
                          # press began (halfword)
EXM, EXT = 1016, 1018     # the Ext 1 zones hit last (bit 0 the head, 1 the rim; both for a rimshot), now() & 0xFFFF of the last Ext 1
                          # hit (halfword)
TRCLR11 = 1020
T_CELLS = 1024            # MAXR rows of MAXS cells, row = role
MAXS, MAXR, MAXBARS = 128, 12, 4
TRSIZE = T_CELLS + MAXR * MAXS
assert T_LIST + 32 * MAXL == T_STRK and T_FV + 11 <= T_DR and TRCLR11 <= T_CELLS
assert VC < S_NOTES < W_GRID < RIMV < UD_F < UD_T < EXM < EXT and EXT + 2 <= TRCLR11 and UD_T % 2 == EXT % 2 == 0

# ---- the test hooks -------------------------------------------------------------------------------------------------
X10 = TR + TRSIZE         # X10SIZE bytes
X10MAGIC = 0x4130315A     # 'Z10A'
X_INJ, X_OVR, X_FRAME, X_DL, X_DLON, X_DSRC, X_DB, X_DN = 4, 5, 6, 8, 12, 13, 14, 15
#   +4 the injected keys (bit k = key k, OR'ed into the raw byte), +5 the velocity a hit inject asks for (bit 7: velhook
#   used it), +6 LCD pushes (u16, the frame counter), +8 the tick the keys are released at, +12 that release is armed,
#   +13 where the screen dump goes (0 USB, 1 5-pin), +14 its next band, +15 bands still to send
X_KEYB, X_SFR, X_EV, X_MSG = 16, 18, 32, 64   # the key byte the scanner reads while keys are injected; the frame counter when the
                          # dump's snapshot was taken (u16); the event; the band message
XBAND = 10 + (240 // 7) * 8 + 240 % 7 + 1 + 1   # F0 7D 53 seq 'r' 72 00 band frame u14, 275 packed bytes, F7: 286
X10SIZE = X_MSG + XBAND + 2
XSNAP = X10 + X10SIZE     # the copy of the framebuffer a screen dump sends from, so that its bands make one picture

# ---- the pedal chick ------------------------------------------------------------------------------------------------
CHK = XSNAP + FB_SIZE     # the pedal chick on the hi-hat tiles, 8 bytes: +0 the value (halfword: the velocity, or the offset in ms),
                          # +2 now() & 0xFFFF, +4 its flags as VS2 + 44 (1, or 13 / 15 with the metronome's grid), +5 the pads
                          # showing it (bit = pad; a hit on the pad clears its bit); cleared with a fresh training state
assert XSNAP % 4 == CHK % 4 == 0 and CHK + 8 <= 0x20004000
