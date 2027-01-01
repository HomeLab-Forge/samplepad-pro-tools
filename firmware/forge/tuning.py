"""The numbers that decide how the unit feels: timing windows, fades, the velocity curves, graduation, key holds.

Times are in timer ticks (0.5 ms) unless a name or comment says ms. fade_ticks, tol_ms and vcurve compute what the firmware
does with them; the tests compare the emulated unit against these.
"""
# ---- the main loop --------------------------------------------------------------------------------------------------
EVERY = 8                 # main-loop passes between two checks of the view
FADEQ = 80                # ticks between two fade steps (about 40 ms: at most 25 redraws a second from fading)
WSTEP = 500               # ticks per step of the waiting dot in a load field (about 250 ms)
MAX_TRIES = 60000         # main-loop passes to wait for the card layer with the ORDER.TXT read
SKWAIT = 10               # SECS steps (about 1 s each) the start-up kit's request may take to be taken and to change the kit

# ---- keys -----------------------------------------------------------------------------------------------------------
SBHOLD = 200              # vloop passes Up/Down stay swallowed after both are up
LKHOLD = 200              # the same for Left/Right
LKLONG = 2000             # Left+Right must be held this long (1 s) for the kit lock, a shorter press switches the pan mirror; also
                          # the hold of Left + Down that enters and leaves training
UDLONG = 2000             # Up+Down must be held this long (1 s) to switch S+; a shorter press steps the velocity curve
RPTDLY, RPTIV, RPTIVF, RPTFASTN = 800, 180, 80, 18   # tempo repeat: first step after 400 ms, then every 90 ms, every 40 ms after 18
                          # (about 2 s)
RPTEXP = 400              # ticks after the release during which the release click is still swallowed

# ---- sensitivity and velocity ---------------------------------------------------------------------------------------
SBOOST = 6                # S+: +3 levels in the raw sensitivity, at most stock.SMAX
# The velocity curves Up+Down steps through: (name, floor, exponent); out = floor + (127 - floor) x (v / 127) ^ exponent,
# rounded half up, 1..127, 0 kept (the usual floor-and-exponent pad curve). Linear passes the velocity, Full gives every hit 127
VCURVES = [('LINEAR', None, None), ('SOFT', 25, 0.5), ('VSOFT', 45, 0.4), ('WEAK', 60, 0.35), ('FULL', 127, None)]

def vcurve(n, v):
    name, floor, exponent = VCURVES[n]
    if v == 0 or floor is None: return v
    if exponent is None: return 127
    return max(1, min(127, int(floor + (127 - floor) * (v / 127.0) ** exponent + 0.5)))

EXRS = 60                 # ticks (30 ms): an Ext 1 zone hit this soon after the other is a rimshot, and both are marked

# ---- the pad backlight and the bars that fade with it ---------------------------------------------------------------
LBMAX = 32                # levels the main loop asks for: 4 per PWM step, dithered over 4 periods (16 ms). ledtick multiplies by it
                          # as lsl #5
LBOWN = 2000              # ticks (1 s) the interrupt keeps owning the LEDs after the last main-loop pass
LDEB = 40                 # ticks: stock LED calls for the same loop pad this close together are one hit (up to 3 per hit)
FADE_MS = 1500            # a velocity bar and a pad's backlight both fade to dark over at most this long
FADE_TICKS = 2 * FADE_MS
VSTEP = round(FADE_TICKS / 127)   # ticks per velocity step: 127 x 24 = 3048 ticks, 1.52 s
FADE_STEP_BPM = 40        # a pad's fade lasts one beat of its hit tempo taken down to a multiple of this,
TEMPOFADE = 120000        # TEMPOFADE / step ticks (60000 / step ms), at most FADE_TICKS: 0-79 BPM 1.5 s, 80-119 750 ms, 120-159
                          # 500, 160-199 375, 200-239 300, 240-279 250, 280-300 214
assert LBMAX == 32 and FADE_TICKS < 4096 and LBMAX * FADE_TICKS ** 2 + FADE_TICKS ** 2 < 1 << 32   # ledtick's arithmetic

def fade_ticks(bpm):
    step = bpm // FADE_STEP_BPM * FADE_STEP_BPM
    return FADE_TICKS if step == 0 else min(FADE_TICKS, TEMPOFADE // step)

# ---- hit tempo and the timing window --------------------------------------------------------------------------------
HITWIN = 6000             # ticks (about 3 s) a hit tempo stays shown
FLASH = 300               # ticks (about 150 ms) an out-of-time cell stays inverted
# A hit within the window of its 16th is in time. NORMAL is min(TOL_MAX_MS, TOL_PCT % of a 16th), rounded; a 16th is
# 15000 / BPM ms: 96 BPM 50 ms, 120 44, 200 26, 280 19. TIGHT is half of it. EASY is (EASY_A - 2 x BPM) / 3 ms, at least
# EASY_MIN: 60 BPM 100 ms, 120 60, 150 and up 40. GENTLE is twice EASY
TOL_MAX_MS, TOL_PCT = 50, 35
EASY_A, EASY_MIN = 420, 40
WINS = ['EASY', 'NORMAL', 'TIGHT', 'GENTLE']   # S_WIN 0..3: GENTLE came last, so 0..2 keep their SysEx values
W_GENTLE = 3              # the window at power-on (trget); the settings screen cycles 3, 0, 1, 2 (wide to tight)

def tol_ms(bpm, win=1):
    normal = min(TOL_MAX_MS, (TOL_PCT * 150 + bpm // 2) // bpm)
    easy = max(EASY_MIN, (EASY_A - 2 * bpm) // 3)
    return {'NORMAL': normal, 'TIGHT': normal // 2, 'GENTLE': 2 * easy, 'EASY': easy}[WINS[win]]

# ---- the hi-hat pedal's calibration ---------------------------------------------------------------------------------
HHNOPED = 250             # a raw reading this high is no pedal (unplugged, or the rear switch on SWITCH reads 255)
HHCMIN = 60               # the largest raw pedal reading from which the thresholds are ours
PSPAN = 36                # the bar's full scale before a pedal was seen: raw 36 (the unit's pedal, open)
PJIT = 2                  # the bar's dead zone, raw steps below the rest reference (jitter only)
HHSTEADY, HHSTABLE = 4, 5 # 5 samples in a row (about 200 ms), each within +-4 of the one before, is steady
HHDRIFT = 5               # the rest reference drifts down only after this many seconds of steady readings below its top 3 %
HHLIVE = 25               # fade steps (about 40 ms each) after the last 0x2724C call that still count as VARIABLE

# ---- the metronome help ---------------------------------------------------------------------------------------------
ACCENT = 40               # the bar's first beat this much louder (velocity, at most 127); the other clicks at most 127 - it
PULSE_T, PULSE1, PULSE0 = 160, 12, 4   # the beat pulse: ticks (80 ms) after a beat click, its level on beat 1 and on the others
MGAP = 8000               # ticks between beat clicks after which the bar count starts again (the metronome was off)

# ---- USB storage mode by command (ticks) ----------------------------------------------------------------------------
UDMIN, UDMAX = 30, 1800   # the seconds a start may ask for
UDTOKEN = 20000           # the token's life, 10 s
UDSTART, UDDROP = 600, 4000   # from the confirmation to the start, so that the reply gets out; given up when it has not by then
UDEJECT = 1000            # from the computer's eject to the end
UDIDLE = 120000           # no read or write for 60 s ends it: longer than an idle computer keeps written data back (Linux 30 s + 5 s)
UDQUIET = 6000            # the time is up: it ends once no read or write has come for 3 s
UDHARD = 120000           # and 60 s after that whatever is going on

# ---- training -------------------------------------------------------------------------------------------------------
GUIDE_PCT = 20            # the guide glow, % of full
GUIDE = (LBMAX * GUIDE_PCT + 50) // 100
TRFLT = 240               # ticks a Kick / Ext tile stays inverted when its hit is due (120 ms)
TRRES = 4000              # ticks the kit cell shows a bar's result (2 s)
TRVERD = 4000             # ticks free play's verdict marks stay after the last hit (2 s)
DBL_MS = 120              # a second hit on a pad within min(DBL_MS, a third of the lesson's step) of a scored one is a double (a
                          # bounce or a shake of the hand), not scored (1.0RC5; 60 before, too short for many bounces)
DEMO_BARS = 4             # the demo: at least this many bars and twice through the lesson
VEL9 = [0, 40, 96, 127]   # the demo's velocity for no note, ghost, normal, accent
GRAD_PASS, GRAD_WRONG = 90, 10       # graduation, % of the bar's notes: on time to pass, wrong at most
GRAD_PASS_G, GRAD_WRONG_G = 70, 20   # the same in the window GENTLE
GRAD_UP, GRAD_UP_G, GRAD_STEP = 4, 8, 2   # passing bars in a row (GENTLE: the second): tempo up, BPM (never down)
assert GRAD_PASS % 10 == 0 and GRAD_PASS_G % 10 == 0 and GRAD_WRONG == 10 and GRAD_WRONG_G == 20   # trgrad's arithmetic
