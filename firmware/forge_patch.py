"""Patch the official SamplePad Pro v1.1.00 firmware with the 0.8 changes.

EXPERIMENTAL. Unofficial, not affiliated with or endorsed by Alesis or inMusic.
Flashing modified firmware is at your own risk.

Usage:
    python3 forge_patch.py alesis_samplepadpro_firmware1.1.00.zip OUT_DIR

The zip is the official download from Alesis; its two update files are checked
against known SHA-256 sums before anything is patched. OUT_DIR receives patched
LDSP_UPD.DAT and LDSP2UPD.DAT. Copy both to the SD card root and update as with
the official firmware (hold Up + Left while switching on). Flashing the official
files the same way undoes it: the updater lives in a bootloader the update
never rewrites.

What 0.8 does (details in docs/firmware.md):
- A line @LOCK=NAME in KITS/ORDER.TXT selects that kit at start-up and locks it. Card kits stay in the stock
  order (by file name); 0.2B..0.4A sorted them by NAME=PRIORITY lines, which 0.5 ignores.
- A play view: a 3x3 grid (kit, and per pad the drum role the last hit played, its hit tempo
  in BPM on the right (metronome on: the 16th-note count the hit landed on and its surplus in ms,
  '2& +6', the cell flashing when out by more than min(50 ms, 35 % of a 16th)), and a velocity bar that fades with the pad's light) between a strip for Ext1 | Ext2
  on top and the hi-hat pedal tile (OPN MID CLS over their zones, the stock pedal state
  inverted; a bar of how far the pedal is pressed with ticks where the stock switches) | Kick
  at the bottom.
  On once the home screen first draws; Left held then Down toggles it; with it on and the
  metronome on, Up/Down step the tempo (BPM line in the kit cell). Up+Right on home switches
  the metronome on/off, held opens its page. Up+Down: the velocity curve (0.18); held 1 s: a +3 sensitivity boost.
  Left+Right held 1 s: a kit lock
  (every kit change blocked; arrows point in at the kit number and a padlock in the play view, an 'L'
  beside the card 'C' on the stock home screen; off at power-on). Left+Right short (0.8): the pan mirror,
  every location's pan negated on its way to the sound engine (the kit's bytes untouched; a mark at the kit
  cell's top left; off at power-on).
- Pad backlight: dark at idle; a hit lights its pad full, fading to dark over one beat of the pad's hit tempo in
  40 BPM steps (at most 1.5 s); a LOOP pad stays full while its loop plays, a CLK pad shows the metronome.
- A debug log sent as SysEx over USB MIDI; decode it with spadlog.py.
- Control over MIDI (0.6): SysEx commands F0 7D 43 <cmd> ... F7 on USB MIDI or the 5-pin MIDI In, run
  from the main loop, each answered with F0 7D 53 <seq> 'r' <cmd> <status> ... F7 on the port it came in on:
  kit select (number or name) and lock, metronome, tempo and the stock Ext. Clock, S+ and the play view, the
  home screen pad settings through the stock edit handlers, the Options page globals, Save Global, state and
  metrics queries, a hit stream and state-change events. firmware/spadctl.py is the host side.
- Start-up screen: "Base: LDSP V1.1.00 2025-02-27" / "Patch: HomeLab Forge V0.8" (from VER) / "Src: HomeLab-Forge/samplepad-pro-tools".

0.2B sorts from the main loop once the kit list is complete (0.2A sorted
from the card-mount hook, where the list was still empty and the read failed),
and logs the ORDER.TXT read result as an E message. 0.2C retries the read
on later passes while the card layer is busy (result 10), as 0.2B's log
showed it was. 0.2D is diagnostic: it logs the two card state bytes when a
read is refused (G) and around every kit file read the firmware makes (K).
0.2D's log showed the card was not busy at all: the read refused a chunk
(512) larger than the total it was given (the file size, 97). 0.2E passes a
total of 512, as the kit loader passes 0x2300 for an 0x2280-byte file.
0.2F is 0.2E without the K hooks on the firmware's own kit reads (the
kread routine stays in the code, unused).
0.2G is diagnostic: the home screen's input handler (0x2B9DA, registered
through the pointer at 0x28054) is wrapped to log the first bytes of every
input event (I, J), to learn the button codes for a view-switch combo.
0.2H logs key events at the main-loop key dispatcher instead (0x14D54).
0.3 adds the play view on top of 0.2H. 0.3B shows each pad's sample name
instead of its number and a narrower 4-segment battery. On the unit 0.3B
never drew: the screen manager only pushes when it has work. 0.3D draws
from the main loop after the manager and logs W/X diagnostics. 0.3E lets
combinations and long holds through while the view is on and logs the kit
load flag (L) and the loader's position (M). 0.3F: 4-block battery, inverted
kit cell, Left/Right switch kits with the view on, auto-return after 10 s
idle on the home page, load bars for pads still loading. 0.3G: no auto-return,
level offset on Up/Down, LOADING... cells. 0.3H: the sort no longer waits for
the USB log, negative offsets shown right, switch arrows and VOL in the kit cell.
0.3I: the stock level senders add the offset, the toggle latch clears in the main
loop, one kit-wide load bar in the kit cell, Base/Patch lines on the start-up screen.
0.3J: volume offset removed; TEMPO line and Up/Down tempo while the metronome is on;
the grid pauses on other pages; LOADING A/B on pads, what is loading in the kit cell.
0.3K: strips for the trigger inputs, two-line pad cells with the sample the last hit played,
sensitivity and the velocity number dropped from the view.
0.3L: the drum role (from the sample name's code) and the layer in place of the sample name.
0.3M: Up+Right as our own metronome shortcut (the stock has none).
0.3N: the hi-hat pedal tile, no layer letters, velocity bars fade.
0.3O: roles left-aligned in place of P<n> and the strip labels, hit tempo on the right.
0.3P: averaged hit tempo ('0' when none), offsets from the metronome's clicks and out-of-time flashes,
new Ext/Kick strip lines, white grid lines between two inverted cells.
0.3Q: the pedal tile's zone is the stock pedal state; its bar auto-scales; Y logs the Position Settings.
0.3R: wider pedal tile, bar fills as the pedal is pressed, threshold ticks, labels over their zones;
a pad in HAT mode shows the hi-hat location it played; roles HTM, HCF.
0.3S: one layout loading or loaded: the role, 'A...' / 'B...' / '...' in the tempo field and the
load progress in the velocity bar; the kit cell keeps number and name, the kit bar on the BPM line.
0.3T (VER 0x03F8): a fixed loading field: the layer letter and a dot per 20 % of its file; cells waiting
to load show a dot stepping across the field every ~250 ms.
0.3U (VER 0x03FC): hi-hat thresholds from the pedal's own range (open 80 %, closed 35 % of the largest raw,
once it is 60 or more), Y on each change; built-in sample names read as roles.
0.3V (VER 0x03FE): Up+Down (either order, on release) toggles a +3 sensitivity boost for every input, read
by the trigger scan only; 'S+' in the kit cell while on; off at every start-up.
0.3W (VER 0x03FF): the pedal is the channel 0x2724C runs on (VARIABLE), else channel 17 (SWITCH); the
tile shows OPN / CLS and a two-state bar in SWITCH; log F on a mode change.
0.3X (VER 0x0400, named through VERNAMES): the pedal bar and thresholds from its steady rest reading
(spikes ignored); Up+Down read from the key scanner's raw bits, switched at once, one switch per press.
0.3Y (VER 0x0401): VARIABLE thresholds from the Position Settings as points of the pedal's own travel (low = 0,
rest = 127), applied at once; the bar moves from 2 raw steps below rest; the rest drifts down only after
30 s without a steady reading in its top 3 %.
0.3Z (VER 0x0402): pedal readings of 250 or more (no pedal, or the rear switch on SWITCH) are never calibrated
on nor drawn as travel; the rest drifts down after 5 s; a change of the pedal's mode starts the calibration
again. The home screen's SENS field shows the boosted level and a '+' while the boost is on. A card input
with neither sample layer reads N/A in the play view.
0.4 (VER 0x0403; from here a feature bumps the number, a fix adds a letter): Left+Right toggles a kit lock, RAM only;
'@LOCK=NAME' in KITS/ORDER.TXT starts on that card kit, locked.
0.4A (VER 0x0404): with the metronome on, a hit snaps to the nearest 16th of the beat clicks and shows its count in
the bar ('1', '1e', '1&', '1a', '2' ...) and the surplus in ms; out of time past min(50 ms, 35 % of a 16th) instead of
min(30 ms, 20 % of an 8th).
0.5 (VER 0x0405): the pad backlight follows hits (dark at idle, a hit full then a fade as long as one beat of the pad's
tempo in 40 BPM steps, at most 1.5 s, the velocity bar with it; LOOP pads on while the loop plays, CLK pads show the
metronome). State in the peripheral SRAM at 0x20000000. The kit sort by NAME=PRIORITY is gone: card kits keep the
stock order (by file name), ORDER.TXT is read once a boot for its @LOCK line only.
0.8 (VER 0x0408): the pan mirror on a short Left+Right press, the kit lock on a long one (1 s); the stock's three
pan loads (0x2922C, 0x28A8E, 0x2A346) go through pan0 / pan6 / pan5; SysEx 0x32, event 9, log tag 'm'. S+ in the
kit cell is drawn as a mark (rising bars, an up arrow). State in the peripheral SRAM at 0x20000C64.
0.9 (VER 0x0490): training mode (docs/firmware.md, 0.9). Before its release a cleanup freed code space without changing
what the unit does: the 0.2 to 0.3 diagnostic log messages and the unused kread are gone, 32-bit constants load from
literal pools (litpools), keystone sizes every branch, the grid lines and borders are tables, and check_refs checks
that every branch, cbz, call, adr and literal load reaches the label it names.
0.10 (VER 0x04A0): test hooks over SysEx (docs/firmware.md, 0.10): 70 keys injected into the raw byte the key scanner
reads (0x14F2E: keyscan), 71 a hit on any location at a given velocity through the page's input handler (velhook gives
it the velocity), 72 the framebuffer in 15 packed bands with a frame counter (the pushes). State at 0x20001674.
0.10A (VER 0x04A1): a 72 dump sends every band from a copy of the framebuffer taken when it starts (0x200017D4), so
all 15 carry one frame counter and make one picture even while the screen animates.
0.10B (VER 0x04A2): the same behaviour in 1172 fewer bytes (22960): dead code dropped, role tables packed, a table
dispatch for SysEx, cbz and narrow forms where the flags are dead, pools placed by dynamic programming, shared exits.
0.10C (VER 0x04A3): during a run the kit cell keeps the last bar's result until the next bar's (it went back to
'BPM: n' after 2 s, so the line switched between the two every bar); a passed graduation still shows PASS after 2 s.
0.11 (VER 0x04B0): metronome help (docs/firmware.md, 0.11): the pads pulse on the beat (brighter on 1), the bar's
first click louder, a full bar of count-in with its beat big in the kit cell, the bar's mean timing error (rushing
or dragging, in ms) beside its score and, with no lesson, in place of 'BPM:', a timing window EASY / NORMAL / TIGHT
(EASY at power-on; graduation's PASS needs NORMAL or TIGHT, EASY shows GOAL), and a click that drops out every other
bar. The settings: the mode screen's METRONOME HELP, and SysEx globals 18..21.
0.16 (VER 0x0500): forgiving training (docs/firmware.md, 0.16): a fourth window GENTLE, twice EASY, at power-on;
graduation steps 2 BPM up and never down (GENTLE passes a bar at 70 % on time, 20 % wrong); a second hit on the same
pad within min(60 ms, a third of the lesson's step) after a scored one is not scored; no out-of-time inversion of the
cells while training.
0.17 (VER 0x0510): NOTES on the mode screen (docs/firmware.md, 0.17): as written, 1/4, 1/8 or 1/16, each step of the
lesson that note value at the tempo, the lesson looped to whole bars; SysEx global 22.
0.18 (VER 0x0520): Up+Down short steps a velocity curve (Linear, Soft, Very soft, Weak, Full) for the sound and MIDI out,
held 1 s switches S+; five 13x13 icons on the kit tile (the curve the fifth); a dual-zone Ext 1 tile with a fixed title,
H / R markers for the zone hit last and a bar each for the head and the rim (docs/firmware.md, 0.18); SysEx global 23.

The app is linked at 0xA000; the new code goes into the zero padding from
0x38F00. Every hook site is checked against the official bytes first.
"""
import bisect, hashlib, io, os, re, struct, sys, zipfile
import keystone, capstone
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sppack

OFFICIAL = {  # v1.1.00, alesis_samplepadpro_firmware1.1.00.zip
    'LDSP_UPD.DAT': '86b2f2c7543c3391169fc05c3002c5cef09ebff61abe8a2b395e01814830e162',
    'LDSP2UPD.DAT': '1f7f9c165b4ee1350242783f69811952114e62fc2e585bd74d2e6c8d385e4a54',
}

BASE = 0xA000
CODE = 0x38F00
VER = 0x0520
# 0x0311 = 0.3E, 0x0320 = 0.3F ... 0x0350 = 0.3I: the high nibble of the low byte + 3 is the letter
VERNAMES = {0x03F8: '0.3T', 0x03FC: '0.3U', 0x03FE: '0.3V', 0x03FF: '0.3W', 0x0400: '0.3X', 0x0401: '0.3Y', 0x0402: '0.3Z', 0x0403: '0.4', 0x0404: '0.4A', 0x0405: '0.5', 0x0406: '0.6', 0x0408: '0.8', 0x0409: '0.8A', 0x0490: '0.9', 0x0491: '0.9A', 0x04A0: '0.10', 0x04A1: '0.10A', 0x04A2: '0.10B', 0x04A3: '0.10C', 0x04B0: '0.11', 0x04C0: '0.12', 0x04C1: '0.12A', 0x04D0: '0.13', 0x04E0: '0.14', 0x04F0: '0.15', 0x04F1: '0.15A', 0x0500: '0.16', 0x0510: '0.17', 0x0520: '0.18'}   # past 0.3S the nibble ran out:
# from 0x0400 VER is only the build number the boot log carries, and the label comes from this table.
# From 0.4 a feature bumps the number (0.4, 0.5, ...) and a fix adds a letter (0.4A, 0.4B, ...); VER keeps counting
VERSION = VERNAMES.get(VER) or f'0.{VER >> 8}{chr(ord("A") + 3 + ((VER >> 4) & 0xF))}'
SRC = 'HomeLab-Forge/samplepad-pro-tools'   # the third start-up line, in the 5x7 font
SRCX = 2 + 4 * 8 + 8                          # 'Src:' in the stock font, then one stock space
assert SRCX + 6 * len(SRC) - 2 <= 239
PATCHNAME = f'HomeLab Forge V{VERSION}'   # start-up screen: 'Base:  LDSP V1.1.00 2025-02-27' / 'Patch: HomeLab Forge V0.3I'

LS = 0x1000FE20           # log state: magic, wr, rd, seq, drops, flags; CAP at +0x0C
LMAGIC = 0x33474F4C       # 'LOG3' (0.3O: the ring moved and shrank)
SENDBUF = LS + 0x20       # 64 bytes; 0.3V sends at most SENDN of them a time and keeps the rest for SARR
SENDN = 32                # 0.3Z: 36 -> 32, four bytes more for the tempo repeat state
VS = 0x1000FE80           # play view state, 48 bytes
VMAGIC = 0x34574956       # 'VIW4' (0.3V: the sensitivity boost after VS2)
VS2 = 0x1000FEB0          # 0.3O hit state, per group (pads 1..8, Ext1, Ext2, Kick): +0 last hit time (11 halfwords,
                          # timer ticks mod 65536), +22 the value shown (11 halfwords: hit tempo in BPM), +44 flags (11 bytes:
                          # 1 value shown, 2 out of time (cell inverted), 4 value is an offset in ms, 8 hit within HITWIN),
                          # +55 the Ext1 input hit last (8 or 9); 0.3P: +56 last click time (word), +60 clicks since the
                          # last Q log; 0.3Q: +61 the stock pedal state last logged, +62 the largest raw pedal reading;
                          # 0.3R: +63 the pad in HAT mode + 1 | the hi-hat location it last played - 12 << 4; 64 bytes. The value at +22 is, with the
                          # metronome on, the offset in ms (flag 4), else the running mean of the hit intervals in ticks,
                          # averaged over up to 4 (flags bits 6-7: how many - 1)
SARR = SENDBUF + SENDN    # 0.3V: the sensitivity the trigger scan uses, one byte per table channel (17), then
SBARM = SARR + 17         # Up+Down switched: counts down from SBHOLD once both keys are up (0.3X)
SBON = SARR + 18          # the boost is on; zeroed at a fresh view state and at every start-up
HHMODE = SARR + 19        # 0.3W: bits 0-4 count down from HHLIVE after each 0x2724C call (non-zero: the rear switch is on
                          # VARIABLE), bit 5 a mode was logged, bit 6 the mode logged (1 variable)
HHOFF = SARR + 20         # 0.3W: halfword, the state byte 0x2724C last ran on - 0x10000600 (the pedal's channel record + 0x1C)
HHCAND = SARR + 22        # 0.3X: the previous pedal sample
HHCCNT = SARR + 23        # 0.3X: samples (fade steps) in a row each within HHSTEADY of the one before (226..250 once past 250, 0.3Y: the count mod 25 kept)
HHLOW = SARR + 24         # 0.3X: the lowest steady reading (0xFF until one below half the rest was seen)
HHTOP = SARR + 25         # 0.3Y: seconds of steady readings below the top 3 % of the rest reference (to HHDRIFT)
HHDRIFT = 5               # 0.3Y: the rest reference drifts down only after this many (0.3Z: 5, was 30)
HHPMODE = SARR + 26       # 0.3Z: the pedal mode last seen: 0 none yet, 1 SWITCH, 2 VARIABLE; a change restarts the calibration
RPTS = SARR + 27          # 0.3Z: tempo repeat: 0 idle, else the lone Up (1) / Down (2) held, bit 7 a repeat has stepped
RPTN = SARR + 28          # 0.3Z: halfword, now() & 0xFFFF of the next step (or, once released, of the end of the wait for its click)
RPTC = SARR + 30          # 0.3Z: repeat steps so far (to RPTFASTN)
MBEAT = SARR + 31         # 0.4A: the beat in the bar (0-based, taken mod the bar's beats where read) of the last beat click
RPTDLY, RPTIV, RPTIVF, RPTFASTN = 800, 180, 80, 18   # 0.3Z: timer ticks (0.5 ms): first step after 400 ms, then every 90 ms, every 40 ms after 18 (about 2 s)
RPTEXP = 400              # 0.3Z: ticks after the release during which the release click is still swallowed
HHNOPED = 250             # 0.3Z: a raw reading this high is no pedal (unplugged, or the rear switch on SWITCH reads 255)
PJIT = 2                  # 0.3Y: the bar's dead zone, raw steps below the rest reference (jitter only)
HHSTEADY, HHSTABLE = 4, 5 # 0.3X: 5 samples in a row (about 200 ms), each within +-4 of the one before, is steady
HHLIVE = 25               # fade steps (about 40 ms each) after the last 0x2724C call that still count as VARIABLE
RING = 0x1000FEF0         # N packets of 4 bytes, to LOCK (0.3O: 84 -> 68 for VS2; 0.4: 67 for the kit lock)
N = 67
SK = LS + 0x1C            # 0.4 start-up kit (the log state's last, unused word) from '@LOCK=NAME' in ORDER.TXT: +0 state (0 not parsed, 1 request pending, 2 request
                          # taken, 3 kit selected (waiting for its load), 4 done: locked, 5 none / not found / gave up), +1 the kit
                          # number (0-based, card kits from 10), +2 SECS low byte when the request started; cleared on the first pass
SKWAIT = 10               # 0.4: SECS steps (about 1 s each) the request may take to be taken and to change the kit
SKTAGP, SKTAGO = 0x40, 0x23   # 0.4: log '@' (the parse: 1 found / 0 no line / 2 name not in the list, kit number + 1),
                          # '#' (the outcome: 1 selected and locked / 0 gave up / 2 the kit changed during its load, kit number + 1)
KITREQ = 0x1A784          # 0.4: the stock select-by-number request (r0 = kit number): refuses unless home, no load, no request pending
KREQ = 0x100001FF         # 0.4: the kit request state machine 0x1A7B6: state, mode (2 by number), number
LB = 0x20000000           # 0.5 pad backlight, LBSIZE bytes in the peripheral SRAM (main SRAM is full: data to 0x1000FA20, the
                          # stack to 0x1000FE20, the patch's own state to the end). No code, literal, pointer table or scatter
                          # region of the firmware touches 0x20000000..: +0 LBMAGIC, +4 halfword ticks the timer interrupt still owns the LEDs
                          # (LBOWN, refilled every main-loop pass), +6 loop bits (pads whose loop plays), +7 fade bits (pads
                          # fading), +8 the PWM level per pad 0..8 (the interrupt's, copied to LEDBUF every tick), +16 the
                          # level the main loop wants per pad 0..LBMAX, +24 dither remainders 0..3, +32 per pad the hit time
                          # (now() & 0xFFFF, halfwords), +48 now() of the last loop toggle (word), +52 its pad, +54 the pads in
                          # CLK mode, +55 those of them lit (metronome on), +56 per pad the fade length in ticks its last hit set
                          # (halfwords; 0 reads as FADE_TICKS), also the length of its velocity bar's fade
LBSIZE = 72
LOCK = RING + 4 * N       # 0.4 kit lock, 4 bytes to 0x10010000: +0 flags (bit 0 locked, bit 1 ready: Left+Right seen not both
                          # down since start-up, bit 2 this press came while a kit loaded: the stock's), +1 LKARM, +2 LKMAGIC
assert LOCK == 0x1000FFFC and LB % 4 == 0
LKARM = LOCK + 1          # 0.4: Left+Right switched: counts down from LKHOLD once both keys are up (Left/Right swallowed till 0)
LKMAGIC = 0x4B4C          # 'LK': anything else (power-on garbage) reads as unlocked, not ready
LKHOLD = 200              # vloop passes, as SBHOLD
LKTAG = 0x6B              # log tag 'k': (locked, kit number)
SENSTAB = 0xA0008CF0      # trigger parameters, 8 bytes per channel; +1 the sensitivity, raw 12 + 2 x level (14..28)
SBOOST, SMAX = 6, 28      # 0.3V: +3 levels, at most level 8
# the trigger scan's reads of SENSTAB + 8 x channel + 1, by literal pool word: each pool word becomes SARR - 1 and each
# add.w Rd, Rn, Rm, lsl #3 after it lsl #0, so they read SARR[channel]. Left alone: 0x2889C (shared with writes and
# the pad monitor) and 0x2B4A4 (0x2B388, the save path copying the table into the kits' sensitivities)
SCANLIT = {0x27388: (0x2701A, 0x271BE), 0x28064: (0x27E64, 0x27E98, 0x27ED6, 0x27F1E, 0x27F86, 0x27FBA, 0x27FF4),
           0x28478: (0x28090, 0x280CA, 0x2810A, 0x282F4, 0x28376, 0x2841E, 0x28464)}
FLASH = 300               # ticks (about 150 ms) an out-of-time cell stays inverted
LEDBUF = 0x100001D4       # 0.5: the stock pad backlight levels, one byte per pad (0x150BC / 0x15130 write them)
LEDSCAN = 0x14FEA         # 0.5: the LED and key scan, from the timer 0 interrupt (0xE592): pad p lights on P2.p for the first
                          # LEDBUF[p] of every 8 ticks (0..8: 9 levels, 4 ms PWM period), keys read once per period
LEDSTEP = 0x100029A8      # 0.5: its tick in the period, 0..7 on entry (0: a period starts)
LEDSET = 0x150BC          # 0.5: stock (LED, level, others): every LED to `others`, then that one to `level`; a hit calls (pad, 8, 1)
SNDOFF = 0x29370          # 0.5: stock all sound off (CC 120 to the sound engine, metronome stop): a STOP pad, a kit load
USBLED = 0x2F06E          # 0.5: the USB storage loop's LED animation step (called at 0x2F798 on every pass of 0x2F768)
LBMAGIC = 0x3544454C      # 'LED5'
LBOWN = 2000              # ticks (1 s) the interrupt keeps owning the LEDs after the last main-loop pass
LBMAX = 32                # (ledtick multiplies by it as lsl #5) levels the main loop asks for: 4 per PWM step, dithered over 4 periods (16 ms)
LOOPMODE = 2              # a pad's mode byte (kit settings + 0x0A): 0 MONO, 1 POLY, 2 LOOP, 3 STOP, 4 TMP, 5 CLK, 6 HAT
CLKMODE = 5               # a CLK pad switches the metronome (0x2C0E2): its light shows the metronome, on or off
FADE_STEP_BPM = 40        # 0.5: a pad's fade lasts one beat of its hit tempo taken down to a multiple of this,
TEMPOFADE = 120000        # TEMPOFADE / step ticks (60000 / step ms), at most FADE_TICKS: 0-79 BPM 1.5 s, 80-119 750 ms,
                          # 120-159 500, 160-199 375, 200-239 300, 240-279 250, 280-300 214
def fade_ticks(bpm):
    step = bpm // FADE_STEP_BPM * FADE_STEP_BPM
    return FADE_TICKS if step == 0 else min(FADE_TICKS, TEMPOFADE // step)
LDEB = 40                 # ticks: stock LED calls for the same loop pad this close together are one hit (up to 3 per hit)
TOL_MAX_MS, TOL_PCT = 50, 35   # 0.4A: a hit within min(TOL_MAX_MS, TOL_PCT % of a 16th) ms of its 16th is in time, rounded
                          # (0.3P: min(30 ms, 20 % of an 8th)); a 16th is 15000 / BPM ms: 96 BPM 50 ms, 120 44, 200 26, 280 19
def tol_ms(bpm): return min(TOL_MAX_MS, (TOL_PCT * 150 + bpm // 2) // bpm)
KITNEXT = 0x1580E         # 0.4: the stock next kit (the home page's Right click handler, 0x1580F with the Thumb bit)
KITPREV = 0x15672         # 0.4: previous kit (Left, 0x15673)
KITSEL = 0x15968          # 0.4: select a kit by number (from the kit request state machine 0x1A7B6, 0x100001FF)
KITLINE = 0x10EBE         # 0.4: the home screen's kit line: 'NN:' at x 0, the name, and for a card kit an inverted 'C' right-aligned at 0xEF
HTAB = 0x100029C4         # 0.4: the page's key handler table (+0x20 Right click, +0x24 Left click)
HOMELR = 0x157C0          # 0.3Z: installs the home page's Right / Left click handlers (+0x20 / +0x24) for the cursor field
FIELD = 0x100001E8        # 0.3Z: the home page's cursor field: 0 the kit (Left/Right switch kits), 4 the sample, others none
SENSDRAW = 0x11590        # 0.3Z: the home screen's SENS field: 'SENS: 0n' at x 0, y 0x58, from the table ((raw - 12) / 2)
SENSTEXT = 0x11644        # 0.3Z: its bl 0x10D0A
HHCAL = 0x27410           # 0.3U: in 0x2724C, the first instruction after it writes the raw thresholds, before it compares
HHCMIN = 60               # 0.3U: the largest raw pedal reading from which the thresholds are ours
MCLICK = 0x2C758          # the metronome's sequencer callback: sends the click note (0x91) to the synth
MSTATE = 0x1000E70C       # metronome state (+3: no accent, +4: skip the first click, +6: beats in the bar)
MSEQ = 0x10000A44         # metronome counters (+0 clicks since the beat, +1 beats since the bar's first, +2 clicks
                          # between two beats, +4: sequencer ticks per click)
IRQTICK = 0x100000D4      # timer ticks not yet taken by 0x15208
HITWIN = 6000             # ticks (about 3 s) a hit tempo stays shown
BUF = 0xA00D1300          # transient ORDER.TXT read buffer (kit scratch, used only inside one flush)
LOADER = 0x10002AA0       # kit loader state (+4 step byte)
BUSY_RC = 10              # file command refused: card layer busy (0x248f2 / 0x22738)
MAX_TRIES = 60000         # main-loop passes to wait for the card layer
DRVSTATE = 0x100070FD     # card drive state byte: 0x248F2 lets a read through only at 2
FSSTATE = 0x100070E9      # file system state byte (0x10006C58+0x491): 0x22738 refuses at 2, 3, 6, 8
MAGIC = 0x5244524F        # 'ORDR'
DIRCTX = 0x10005DEC
READ = 0x1E8B0
OPENKITS = 0x1EE58
SKIP_TO = 0x22D1C
INSERT = 0x227D6
PKTICK = 0x2DA96
IRQOFF, IRQON = 0x2DE6A, 0x2DE54
EPWRITE = 0xF2F4
BUSY = 0x10000B38
KEYNEXT = 0x15EFA         # called by the key dispatcher 0x14D40 right after it dequeues an event (r4 = event)
VEL = 0x2B9B4             # pad hit velocity (event, raw) -> 0..127
PUSH = 0x10A7E            # sends the dirty bands of the framebuffer to the LCD
SCRREQ = 0x14576          # screen command (0, 0, 0): staged full redraw of the home screen
FB = 0xA0000000           # 240x120, 15 bands of 240 bytes, bit 0 = top row of the band
DIRTY = 0x10000188        # dirty band mask, bit n = band n
KEYS = 0x100027D4         # key scanner's raw state, bit k = key k down (0x149A0 / 0x14AB4)
SBHOLD = 200              # vloop passes Up/Down stay swallowed after both are up
HELD = 0x100001A4         # key held first, 5 = none (key scanner 0x14856 / 0x14912)
KITP = 0x100001E0         # current kit
PADP = 0x100009A8         # pad state; byte +0x20C = pad being handled
SENS = 0x10002BA2         # sensitivity per pad, raw 0x0F..0x16 = 1..8
INTNAMES = 0x35088        # built-in samples: 12-byte records, +0 = name pointer (as 0x1129A shows them)
NINT = 209                # records in that table
LDTOTAL = 0x10000354      # chunks in the sample file being loaded (0x20E12..0x211E0)
LDSTATE = 0x10000370      # card sample stream state, 4 = reading chunks
LDDONE = 0x10000350       # chunks of the current file read (0x1A5D2 shows DONE*100/TOTAL)
PAGE = 0x100029C5         # current page, 0 = home
NIN = 17                  # inputs: 8 pads, then the trigger inputs (the loader runs 0..16)
# play view layout (0.12): five rows of 24 px. Row 1: Ext1 | the kit | Ext2, each 80 wide; the kit tile spans rows 1
# and 2; then the 3 x 3 grid of 80 x 24 cells from y GY (pad 1, the kit's lower half, pad 2; pads 3..8); the bottom
# row Hi-Hat | Kick, 120 wide each
GX, GY, CW, CH = 0, 24, 80, 24
KX, KY, KH = GX + CW, 0, 2 * CH  # kit tile left line (80), top line (0), height: its inside is x 81..159, y 1..47
PBAR = 70                    # bar fill width at velocity 127 (0.12: no 'V:', the bar spans the tile)
L1, L2 = 4, 14               # 0.12: a tile's two lines (text, bar) from its top line
KBAR = 68                    # kit-wide load bar width when full
# drum roles by the code in a card sample's name (<KIT>_<CODE>_<A|B>): 4-byte code, 12-byte role
ROLES = [('CRS', 'Crash'), ('CR2', 'Crash 2'), ('RID', 'Ride'), ('RDB', 'Ride'), ('SNR', 'Snare'), ('KCK', 'Kick'),
         ('RTM', 'Rack Tom'), ('FTM', 'Floor Tom'), ('TM1', 'Tom 1'), ('TM2', 'Tom 2'), ('TM3', 'Tom 3'),
         ('HHO', 'Hi-Hat'), ('HHC', 'Hi-Hat'), ('HCF', 'Hi-Hat'), ('HTM', 'High Tom'), ('SPL', 'Splash'), ('CHN', 'China'), ('CWB', 'Cowbell'),
         ('STK', 'Stick'), ('CLP', 'Clap'), ('RIM', 'Rim')]
# 0.3U: built-in sample names (0x35088) -> role, the first pattern found anywhere in the name ('14AcHHOp', '22AcBd1')
BROLES = [('HH', 'Hi-Hat'), ('Bd', 'Kick'), ('Sn', 'Snare'), ('Tm', 'Tom'), ('Tom', 'Tom'), ('Cr', 'Crash'), ('Rd', 'Ride'),
          ('Spl', 'Splash'), ('Chn', 'China')]
# 0.10B: both tables as words, the code (or pattern) in bytes 0-2 and in byte 3 where its role's name starts in
# RNAMES_BIN, the names once each (a name that ends another one is that one's end: Tom in Rack Tom), NUL-terminated
def rnames():
    blob, at = b'', {}
    for r in sorted({r for _, r in ROLES + BROLES}, key=lambda r: (-len(r), r)):
        k = blob.find(r.encode() + b'\0')
        if k < 0:
            k = len(blob)
            blob += r.encode() + b'\0'
        at[r] = k
    return blob, at
RNAMES_BIN, RNAME_AT = rnames()
assert all(0 < len(c) <= 3 for c, _ in ROLES + BROLES) and len(RNAMES_BIN) <= 256
ROLES_BIN = b''.join(c.encode().ljust(3, b'\0') + bytes([RNAME_AT[r]]) for c, r in ROLES) + bytes(4)
BROLES_BIN = b''.join(c.encode().ljust(3, b'\0') + bytes([RNAME_AT[r]]) for c, r in BROLES) + bytes(4)
RNAMES_BIN += bytes(len(RNAMES_BIN) % 2)   # the code after the tables starts on a halfword
ROLES_ASM, BROLES_ASM, RNAMES_ASM = ('    .byte ' + ', '.join(str(b) for b in t) for t in (ROLES_BIN, BROLES_BIN, RNAMES_BIN))
# strip blocks in VS + 40.. order: (label, first input, inputs, left x, top line y, hi-hat)
SIDES = [('Ext1', 8, 2, 0, 0, 0), ('Ext2', 10, 1, 2 * CW, 0, 0), ('Kick', 11, 1, 120, GY + 3 * CH, 0), ('Hi-Hat', 12, 5, 0, GY + 3 * CH, 1)]
CARDIN = 0x10005D88       # card kits available (the kit handlers test it before moving into them)
MAXKIT = 0x62             # Right stops at kit number 99 (0x158C0)
TEXT = 0x10D0A            # draw a string (x, right edge, y, string); alignment at FONTST + 5
FONTST = 0x1000233C       # text state: +0 font, +1 advance (8 px in every font), +5 alignment 0 left / 1 centre / 2 right
METRO = 0x1000E378        # metronome switch, 1 = on (the metronome page's SWITCH: field, 0x1212C)
TEMPO = 0x10002A20        # metronome tempo, halfword, 30..280 BPM (0x100029C4 + 0x5C)
TMIN, TMAX = 30, 280
TEMPODN = 0x165AC         # stock tempo -1: clamps at 30, applies it ([*0x10000A4C + 0x10](tempo)), queues a field redraw
TEMPOUP = 0x165E0         # stock tempo +1, up to 280
SCRMGR = 0x1435A          # screen manager, called once per main-loop pass at 0xDDDE
SECS = 0x10006030         # counts up each time 0x15208's 2000-tick counter (0x10006028 + 4) wraps
EVERY = 8                 # main-loop passes between two checks of the view
K_DOWN, K_LEFT, NOKEY = 1, 3, 5
K_UP, K_RIGHT = 0, 2
METROSTART = 0x166A0      # metronome page SWITCH field, one way: off -> queue the start (0x2D50A(3, ...))
METROSTOP = 0x15E1C       # the other way: on -> queue the stop (0x2D50A(8, ...)); the engine's answer sets 0x1000E378
METROPAGE = 0x1678A       # Options -> Metronome: the stock entry of the metronome page
ABS = (READ, OPENKITS, INSERT, PKTICK, IRQOFF, IRQON, EPWRITE, VEL, PUSH, SCRREQ, SCRMGR, TEXT, TEMPOUP, TEMPODN, METROSTART, METROSTOP, METROPAGE, SENSDRAW, HOMELR, KITNEXT, KITPREV, KITSEL, KITLINE, KITREQ, LEDSCAN, USBLED)

def mov32(reg, v):
    """A 32-bit constant into reg. Into r0..r7 it is a pc-relative load from a literal pool (litpools: 2 bytes, the
    word shared by the loads before the same pool), into r8..r12 and lr a wide one (4 bytes; 0.10B, was movw/movt,
    8 bytes). Neither changes the flags."""
    if v < 0x10000:
        return f'movw {reg}, #{v}\n'
    return f'ldr {reg}, ={v:#x}\n'
LOWREGS = {f'r{i}' for i in range(8)}
REGNAMES = {f'r{i}' for i in range(16)} | {'sp', 'lr', 'pc', 'ip', 'sb', 'sl', 'fp'}
REFLINE = re.compile(r'^\s+(b(?:eq|ne|lo|hs|hi|ls|lt|gt|ge|le|mi|pl|cs|cc|vs|vc)?(?:\.w|\.n)?|bl|cbn?z|adr(?:\.w)?|ldr(?:\.w)?)'
                                   r'\s+(?:(r\d+|ip|lr|sb|sl|fp),\s*)?([A-Za-z_][A-Za-z0-9_]*)(\s*[-+]\s*\d+)?\s*$')
ITLINE = re.compile(r'^\s+(it[te]{0,3})\s')
ABSLINE = re.compile(r'^\s+(bl)\s+()#(0x[0-9a-f]+)\s*$')

LITLINE = re.compile(r'^(\s+)ldr(\.w)?\s+(r\d+|ip|lr|sb|sl|fp),\s*=(0x[0-9a-f]+)\s*$')
TERMLINE = re.compile(r'^\s+(?:b(?:\.w|\.n)?\s+[A-Za-z_]\w*|bx\s+\w+|pop(?:\.w)?\s+\{[^}]*\bpc\})\s*$')
LABLINE = re.compile(r'^([A-Za-z_]\w*):')

def litpools(asm, flush=None):
    """mov32's `ldr rN, =value` -> `ldr rN, label` with the words in pools. A pool can go where no code runs into
    it: after an unconditional branch, bx or pop {..pc}, in front of the next label, but never between a cbz/cbnz
    and its label (keystone does not check their 126 bytes; check_refs does). flush: the indexes of those points
    that get a pool (None: every point with loads before it, and a label at each point and load, zz_cpN / zz_ldN,
    for poolplan). A narrow load reaches 1020 bytes ahead; keystone assembles one that does not wide (4 bytes),
    and check_refs checks every load's word."""
    lines = asm.split('\n')
    where = {}
    for k, ln in enumerate(lines):
        m = LABLINE.match(ln)
        if m:
            where[m.group(1)] = k
    blocked = set()
    for k, ln in enumerate(lines):
        m = re.match(r'^\s+cbn?z\s+r[0-7],\s*([A-Za-z_]\w*)\s*$', ln)
        if m:
            blocked.update(range(k + 1, where[m.group(1)] + 1))
    out, pend, npool, last, it_left, ncp, nld = [], {}, 0, '', 0, 0, 0
    for k, ln in enumerate(lines):
        m = LITLINE.match(ln)
        st = ln.strip()
        if m:
            v = int(m.group(4), 0)
            lab = pend.setdefault(v, f'zz_lp{npool}_{len(pend)}')
            if flush is None:
                out.append(f'zz_ld{nld}_{v:#x}:')
            nld += 1
            ln = f"{m.group(1)}ldr{m.group(2) or ''} {m.group(3)}, {lab}"
        elif LABLINE.match(ln) and TERMLINE.match(last) and not it_left and k not in blocked:
            if flush is None:
                out.append(f'zz_cp{ncp}:')
            if pend and (flush is None or ncp in flush):
                out.append('    .align 2')
                out += [f'{lab}:\n    .word {v:#x}' for v, lab in pend.items()]
                pend, npool = {}, npool + 1
            ncp += 1
        if st and not st.startswith('@') and not LABLINE.match(ln):
            if st.startswith('.'):
                last = ''
            else:
                if it_left:
                    it_left -= 1
                last = ln
                mi = ITLINE.match(ln)
                if mi:
                    it_left = len(mi.group(1)) - 1
        out.append(ln)
    assert not pend, 'constants after the last pool point'
    return '\n'.join(out)

POOLREACH = 980   # bytes from a group's first load to its pool, measured with a pool at every point (more than there will be)

def poolplan(asm):
    """Which pool points get a pool: the fewest words (each pool holds its loads' values once) that keep each load
    within POOLREACH of its pool. 0.10B: chosen by dynamic programming over the points (was greedy: 18 words more).
    best[i]: the fewest bytes for the loads before point i with a pool at i; a pool costs its words and about one
    byte of alignment."""
    _, addr = labels(litpools(asm))
    cps = sorted((a, int(l[5:])) for l, a in addr.items() if l.startswith('zz_cp'))
    lds = sorted((a, int(l.split('_')[2], 0)) for l, a in addr.items() if l.startswith('zz_ld'))
    la = [a for a, _ in lds]
    upto = [bisect.bisect_left(la, pa) for pa, _ in cps]     # the loads before point i: lds[:upto[i]]
    best, back = [None] * len(cps), [None] * len(cps)
    for i, (pa, _) in enumerate(cps):
        vals = set()
        for j in range(i - 1, -2, -1):                       # the pool before is at point j (-1: none)
            lo = upto[j] if j >= 0 else 0
            vals.update(v for _, v in lds[lo:upto[j + 1] if j + 1 < i else upto[i]])
            if lo < upto[i] and pa - lds[lo][0] + 4 * len(vals) + 8 > POOLREACH:
                break
            base = 0 if j < 0 else best[j]
            if base is None:
                continue
            c = base + (4 * len(vals) + 1 if vals else 0)
            if best[i] is None or c < best[i]:
                best[i], back[i] = c, j
    i = min((i for i in range(len(cps)) if upto[i] == len(lds) and best[i] is not None), key=lambda i: best[i])
    flush = set()
    while i >= 0:
        j = back[i]
        if upto[i] > (upto[j] if j >= 0 else 0):
            flush.add(cps[i][1])
        i = j
    return flush


def udiv(rd, rn, rm):
    """UDIV encoded by hand (keystone's Thumb mode lacks the divide feature)."""
    d, n, m = (int(r[1:]) for r in (rd, rn, rm))
    return f'.short {0xFBB0 | n:#06x}, {0xF0F0 | d << 8 | m:#06x}'

def sdiv(rd, rn, rm):
    """SDIV encoded by hand, as udiv (0.11)."""
    d, n, m = (int(r[1:]) for r in (rd, rn, rm))
    return f'.short {0xFB90 | n:#06x}, {0xF0F0 | d << 8 | m:#06x}'

def FA(x, y, w, h):
    """Fill a rectangle at an absolute position."""
    return f'movs r0, #{x}\n    movs r1, #{y}\n    movs r2, #{w}\n    movs r3, #{h}\n    bl fill\n    '

def FRAME(x, y, w, h):
    """A 1 px rectangle outline at an absolute position (frame: top, bottom, left, right)."""
    return f'movs r0, #{x}\n    movs r1, #{y}\n    movs r2, #{w}\n    movs r3, #{h}\n    bl frame\n    '

def FR(dx, dy, w, h):
    """Fill a rectangle relative to the cell origin (r5, r6)."""
    return f'add.w r0, r5, #{dx}\n    add.w r1, r6, #{dy}\n    movs r2, #{w}\n    movs r3, #{h}\n    bl fill\n    '

def pw(t):
    """Width ptext gives t: blank columns around each glyph dropped, 1 px between glyphs, 3 px per space."""
    x = last = 0
    for ch in t.encode('latin-1'):
        if ch == 0x20:
            x += 3
            continue
        on = False
        for b in FONT[(ch - 0x20) * 5:(ch - 0x20) * 5 + 5]:
            if b:
                on = True
                x += 1
                last = x
            elif on:
                x += 1
        x = last + 1
    return last

PEDAL = 0x10000600 + 48 * 17 + 0x1D   # hi-hat pedal channel record (0x283A4 reads its state at +0x1C), +0x1D = last raw reading
PSTATE = PEDAL - 1                    # +0x1C: the stock pedal state, 0 open, 1 mid, 2 closed (0x2724C; what 0x283A4 gives a hat hit)
HSTATES = ('OPN', 'MID', 'CLS')       # 0.3R: left to right, as the bar fills while the pedal is pressed
PSPAN = 36                            # 0.3Q: the bar's full scale starts at raw 36 (the unit's pedal, open) and grows with the largest seen
HHSET = 0x10000455                    # Position Settings (0..127): +0 OPEN from (default 100), +1 CLOSE up to (default 20)
EVSLOT = 0x10000460                   # hit events, 32 bytes per input slot (0x283A4); a pad's hit arrives in its own slot
HHTHR = 0x1000045D                    # the raw thresholds 0x2724C derives from them: +0 open above, +1 closed below
TICK = 0x1000602C                     # 0x15208: timer ticks, back to 0 past 2000 (one 0x10006030 step, about 1 s)
WSTEP = 500                           # 0.3T: ticks per step of the waiting dot (about 250 ms)
FADEQ = 80                            # ticks between two fade steps (about 40 ms: at most 25 redraws a second from fading)
FADE_MS = 1500                        # 0.5: a velocity bar and a pad's backlight both fade to dark over this long
FADE_TICKS = 2 * FADE_MS              # in timer ticks (0.5 ms)
VSTEP = round(FADE_TICKS / 127)       # ticks per velocity step: 127 x 24 = 3048 ticks, 1.52 s (0.3N: 16, about 1 s)
assert LBMAX == 32 and FADE_TICKS < 4096 and (LBMAX * FADE_TICKS ** 2 + FADE_TICKS ** 2) < 1 << 32
STATES = ('CLS', 'MID', 'OPN')

# ---- 0.6: control over MIDI with SysEx ----------------------------------------------------------------------------
# Commands come in as F0 7D 43 cmd data.. F7 (7D the non-commercial ID, 43 'C' for a command: never 53, so the unit's
# own log and replies, which start F0 7D 53, are never taken as commands if a host loops them back), from USB and from
# the 5-pin MIDI In. Replies, events and hits go out log-framed: F0 7D 53 seq tag .. F7 with the tags 'r', 'e', 'h'.
USBPARSE = 0x1CD2A        # 0.6: the stock USB MIDI byte parser (struct, ring, write index, read index) -> read index
USBSITE = 0x2D98A         # its one call (in 0x2D970, from the main loop: 0xDDD2 -> 0x2D992)
DINPARSE = 0x1C3BC        # 0.6: the stock 5-pin MIDI In parser (0x10005C44): runs until the UART ring's read index
DINSITE = 0x1C800         # meets the write index; its one call (in 0x1C7E4, from the main loop at 0xDDCA)
DINRING = 0x100002C4      # pointer to the UART0 ring record: +0x14 write index (the UART interrupt 0xF0FA), +0x18 read
                          # index, +0x1C the 2048-byte buffer
DINOUT = 0x10005844       # the stock 5-pin MIDI Out queue (1024 bytes) the main loop (0x1C7E4) drains into the UART
DINOW, DINOR = 0x10005CB8, 0x10005CBC   # its write and read index (0x10005C44 + 0x74 / + 0x78)
MSEND = 0x2D50A           # 0.6: the stock metronome command (cmd, a, b, c): 0 sound b, 1 time signature (a/b), 3 start, 8 stop
SHUTSET = 0x15EFA         # 0.6: applies the auto-shutdown time from 0x10002BF8
FSSET = 0x16996           # 0.6: (slot): installs the footswitch action of slot 0..2 (0x1000DB18 + 8 x slot)
GSAVE = 0x2F854           # 0.6: the stock Save Global Settings: the 20-byte record at 0x1000F9AC to the external SPI flash (SSP0) at 0xB000
SCRQ = 0x10002354 + 0x208 # 0.6: the screen command queue's write index (0x10934 queues (page, a, b); 0x1435A draws
                          # command n with page n's routine whatever page is shown)
TIMER1 = 2                # 0.6: the NVIC number of timer 1, whose interrupt runs the trigger scan and the hits
MTEMPOFN = 0x10000A4C     # 0.6: *(this) + 0x14: the metronome's time signature setter (beats, note)
MPAGE = 2                 # 0.6: the metronome page's number (0x1678A sets 0x100029C5 = 2; command 2 draws it)
TSIG = 0x100029C4 + 0x69  # 0.6: the time signature: beats 1..9, then the note 2, 4, 8, 16
FSW = 0x1000DB18          # 0.6: footswitch 1, 2, simultaneous: a byte each 8 apart (0 STOP ALL, 1 NEXT KIT, 2 PREV KIT, 3 TEMPO, 4 CLICK)
MSOUNDP = 0x1000E37C      # 0.6: pointer to the metronome sound byte (0 VOICE .. 5 BEEP)
SHUT = 0x10002BF8         # 0.6: auto-shutdown: 0 OFF, 1 15 MIN, 2 60 MIN (the strings the stock Options page draws)
RXCH, TXCH = 0x10005C46, 0x10005C47     # 0.6: MIDI receive channel 0..15, 16 ALL; send channel 0..15
HHOPEN, HHCLOSE = 0x10000455, 0x10000456  # 0.6: Position Settings, 0..127, CLOSE never above OPEN
HHCH = 0x10000454         # 0.6: the hi-hat inputs' (12..14) trigger channel, 10 = their own
KITSENS = 0x10002AF8      # 0.6: per built-in kit (17 bytes each) the saved sensitivities
LDTOT = 0x10000354
MX = 0x20000100           # 0.6 state, MXSIZE bytes in the peripheral SRAM after the 0.5 backlight state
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
MXEVL = MX + 0x20         # the last value sent of each event field 1..8 (halfwords from +0x22)
MXP = MX + 0x40           # SysEx assembly, USB then 5-pin, PSZ bytes each: +0 state (0 idle, 1 ours, 2 ours, too long),
PSZ = 0x48                # +1 length, +4.. up to PMAX bytes after F0
PMAX = 64
MXHQ = MX + 0xD0          # hit queue, HQN entries of 8 bytes: input, velocity, layer, flags (1 metronome count, 2 out of
HQN = 16                  # time), the value (count << 10 | surplus) halfword
MXMET = MX + 0x160        # metrics per input (17 x 16 bytes): +0 hits, +2 in time, +4 out of time (halfwords), +6 the
                          # largest velocity, +8 the sum of velocities, +12 the sum of |surplus| in ms (words)
MXRING = MX + 0x300       # reply ring, RN packets of 4 bytes, sent by flush after the log ring
RN = 512
MXRBUF = MX + 0xB00       # the message being built (RBMAX bytes), MXRLEN its length
RBMAX = 92
MXRLEN = MX + 0xB60
MXSIZE = 0xB64
MXCLR = 0x300             # bytes cleared at a fresh state (the ring's content needs none)
PROTO = 1                 # protocol version in the hello reply
EVMIN = 4                 # ring packets that must stay free for an event
HQMIN = 32                # and for a hit message (replies keep the rest)
# status codes
ST_OK, ST_UNKNOWN, ST_LEN, ST_RANGE, ST_BUSY, ST_NOTFOUND, ST_UNSUP, ST_ITEM = 0, 1, 2, 3, 4, 5, 6, 0x7F
# command bytes
C_HELLO, C_STATE, C_KITS = 0x01, 0x02, 0x03
C_KIT, C_KITNAME, C_KITNEXT, C_KITPREV, C_LOCK = 0x10, 0x11, 0x12, 0x13, 0x14
C_METRO, C_TEMPO, C_TSTEP, C_MPAGE, C_TRANSPORT = 0x20, 0x21, 0x22, 0x23, 0x24
C_BOOST, C_GRID = 0x30, 0x31   # 0.8: C_MIRROR 0x32, below
C_GETPAD, C_SETPAD, C_GETGLOB, C_SETGLOB, C_SAVE = 0x40, 0x41, 0x42, 0x43, 0x44
C_METRICS, C_MRESET, C_STREAM, C_EVENTS = 0x50, 0x51, 0x52, 0x53
QUERY = 0x7F
# per-input settings the stock home screen edits: (name, Left handler, Right handler, offset in the input's 14-byte record
# at **0x100001E0 + 0x12 + 14 x input, signed, min, max); sensitivity (offset 0xFF) lives in the trigger table
PADF = [('tune', 0x180BA, 0x18126, 4, 1, -4, 4), ('sens', 0x17A64, 0x17D92, 0xFF, 0, 1, 8),
        ('level', 0x177EE, 0x17856, 2, 0, 0, 10), ('pan', 0x1798E, 0x179FA, 3, 1, -4, 4),
        ('reverb', 0x178BE, 0x17926, 6, 0, 0, 10), ('note', 0x17726, 0x1778A, 7, 0, 0, 127),
        ('mode', 0x17406, 0x17512, 0x0A, 0, 0, 6), ('mgroup', 0x16D16, 0x16F02, 0x0C, 0, 0, 16)]
VELF = ['vel_a_min', 'vel_a_max', 'vel_b_min', 'vel_b_max']   # fields 9..12: *(kit + 4) + 0x26 + 4 x input, card samples only
PADTAB_BIN = b'PADT' + b''.join(struct.pack('<IIBbbB', d | 1, i | 1, o, lo, hi, s) for _, d, i, o, s, lo, hi in PADF)
# global settings (Options pages): (name, kind, apply, min, max, address). kind 0 a byte at the address, 1 a byte at kit +
# the offset (*0x100001E0 + 0x7000 + ...), 2 the byte the pointer at the address points at, 3 the tempo halfword. apply:
# 0 none, 1 sound (MSEND 0), 2 time signature (setter + MSEND 1), 3 auto-shutdown (SHUTSET), 4 footswitch (FSSET slot),
# 5 OPEN (not below CLOSE), 6 CLOSE (not above OPEN), 7 the note (2, 4, 8, 16; + MSEND 1)
GLOB = [('metro_sound', 2, 1, 0, 5, MSOUNDP), ('tempo', 3, 0, 0, 0, TEMPO), ('metro_level', 1, 0, 0, 10, 0x7ED3),
        ('tsig_beats', 0, 2, 1, 9, TSIG), ('tsig_note', 0, 7, 2, 16, TSIG + 1),
        ('footswitch1', 0, 4, 0, 4, FSW), ('footswitch2', 0, 4, 0, 4, FSW + 8), ('simultaneous', 0, 4, 0, 4, FSW + 16),
        ('hh_open', 0, 5, 0, 127, HHOPEN), ('hh_close', 0, 6, 0, 127, HHCLOSE),
        ('rx_channel', 0, 0, 0, 16, RXCH), ('tx_channel', 0, 0, 0, 15, TXCH),
        ('rx_program', 1, 0, 0, 1, 0x7ED7), ('tx_program', 1, 0, 0, 1, 0x7ED8), ('ext_clock', 1, 0, 0, 2, 0x7ED9),
        ('pad_curve', 1, 0, 0, 7, 0x7ED6), ('auto_shutdown', 0, 3, 0, 2, SHUT)]
NGLOB = len(GLOB)
GLOBTAB_BIN = b'GLBT' + b''.join(struct.pack('<BBBBI', k, a, lo, hi, ad) for _, k, a, lo, hi, ad in GLOB)
ABS = ABS + (USBPARSE, DINPARSE, MSEND, SHUTSET, FSSET, GSAVE)
EVFIELDS = ['kit', 'lock', 'boost', 'grid', 'metro', 'tempo', 'ext_clock', 'pedal_mode', 'mirror']

# ---- 0.8: pan mirror ------------------------------------------------------------------------------------------------
# The stock turns a kit's pan (byte +3 of an input's 14-byte record, signed -4..4) into the sound engine's pan in three
# places, each `ldrsb.w r0, [rX, #3]`, then `adds r0, #4` and a byte of the table PANTAB: the single-input send after a
# pan edit (0x291FA: F4 [0x20, voice, 2, pan] F7), the kit's parameter block (0x2895C, from the kit load and edit paths
# 0x28AC8 / 0x2A380) and a hi-hat block with no caller in the image (0x2A29C). Each load becomes a bl to a routine that
# loads the same byte and negates it while the mirror is on, so the engine gets -pan and the kit bytes stay as they are.
PANTAB = 0x3462B          # 0.8: the engine's pan per kit pan -4..4: 00 10 20 30 40 50 60 70 7F
VOICETAB = 0x34663        # the engine's voice number per input (17)
ENGSEND = 0x2918E         # (6, buf, len): F4, the bytes, F7 to the sound engine
PANSITES = [(0x2922C, 'pan0'), (0x28A8E, 'pan6'), (0x2A346, 'pan5')]   # ldrsb.w r0, [r0 / r6 / r5, #3]
PM = MX + MXSIZE          # 0.8 state, PMSIZE bytes in the peripheral SRAM after 0.6's: +0 PMMAGIC, +4 on (bit 0), +5 the
PMSIZE = 0x10             # kit's pans are still to be sent, +8 now() when a Left+Right press began, +12 the message
PMMAGIC = 0x384D4950      # 'PIM8'
PMTAG = 0x6D              # log tag 'm': (on, source: 0 the hotkey, 1 SysEx)
LKLONG = 2000             # ticks (1 s) Left+Right must be held for the kit lock; a shorter press switches the mirror
C_MIRROR = 0x32
ABS = ABS + (ENGSEND,)

# ---- 0.9: training mode (lessons from the card, demo, guided) ---------------------------------------------------------
# Hold Left + Down (LKLONG, as the kit lock) to enter and to leave. Lessons are text files KITS/TRAIN/*.TXT
# (docs/lessons.md); the list, the demo (played through the stock per-layer play, as a MIDI note in is), the mode
# screen and the guided run with the pads' guide glow, the hi-hat state and the Kick / Ext tiles. State in the
# peripheral SRAM after 0.8's; the folder's cluster from the stock KITS scan (capture)
PLAY = 0x2B518            # 0.9: the stock per-layer play (input, velocity), with PADP + 0x20C = the input (as 0x2C404 calls it)
LDBUSY = 0x10002AA4       # 0.9: set while the stock loads (the MIDI note path 0x1C5E4 plays nothing then, nor do we)
TR = PM + PMSIZE          # 0.9 state, TRSIZE bytes from 0x20000C74
TRMAGIC = 0x394E5254      # 'TRN9'
TCMAGIC = 0x4C435254      # 'TRCL': the KITS/TRAIN folder's cluster below is valid
T_MODE, T_CUR, T_N, T_MCUR, T_ERR, T_HOLD, T_SMET, T_WAIT = 4, 5, 6, 7, 8, 9, 10, 11
T_TPRESS, T_STEMPO, T_ELINE, T_CLK, T_BEAT, T_LASTP, T_WPOS, T_FM, T_WMASK = 12, 16, 18, 20, 24, 26, 28, 29, 30
T_BM, T_BEA, T_BLA, T_BWR, T_RM, T_RE, T_HQ, T_LES = 32, 33, 34, 35, 36, 37, 38, 39
T_RT, T_FT, T_DSIG, T_HW, T_HR = 40, 44, 48, 52, 53
T_TOT = 56                # halfwords: bars, matched, early, late, wrong, expected (0.9A/B score from these)
T_GUIDE = 68              # the guide level per pad (0..LBMAX), ledtick takes the larger of it and its own
T_HITS = 76               # hit ring, 8 x (time u32, input u8, velocity u8, 2 spare)
T_NAME, T_BPMLO, T_BPMHI, T_BEATS, T_GRID, T_SPB, T_NBARS, T_NSTEPS, T_BEXP, T_CNT = 140, 156, 158, 160, 161, 162, 163, 164, 166, 170
T_TCM, T_TCL = 184, 188   # the folder magic and cluster (not cleared with the state: the scan sets them)
TRCLR = 184               # bytes a fresh state clears
T_LIST = 192              # lessons, 32 bytes each: name (15 + NUL), the 8.3 name (8), first cluster, size (byte 31: bad)
MAXL = 24
T_CELLS = 1024            # MAXR rows of MAXS cells, row = role
MAXS, MAXR, MAXBARS = 128, 12, 4
TRSIZE = T_CELLS + MAXR * MAXS
TRMAXF = 4096             # bytes of a lesson read (BUF, the kit scratch buffer)
TRDIRB = 2048             # bytes of the folder read: 64 entries
TRROWS = 9                # lesson rows on the list screen
GUIDE_PCT = 20            # the guide glow, % of full (try 25 on the unit)
GUIDE = (LBMAX * GUIDE_PCT + 50) // 100
TRFLT = 240               # ticks a Kick / Ext tile stays inverted when its hit is due (120 ms)
TRRES = 4000              # ticks the kit cell shows a bar's result (2 s)
TRTAG = 0x74              # log tag 't': (event, value)
TRSENT = -32768           # T_BEAT before the first click
# roles: row index = the input it is played on (pads 1..8, Ext1 A/B, Ext2, Kick); the hi-hat plays 12 + pedal state
ROLES9 = ['CR', 'RD', 'T1', 'T2', 'FT', 'KK', 'SN', 'HH', 'E1A', 'E1B', 'E2', 'KP']
KEYS9 = ['NAME', 'BPM', 'SIG', 'GRID']
TRWORDS_BIN = b''.join(w.encode().ljust(4, b'\0') for w in ROLES9 + KEYS9)
# cell characters and codes: bits 0-1 the dynamic (1 ghost, 2 normal, 3 accent), bits 2-3 the hi-hat pedal state + 1
# (1 open, 2 half, 3 closed), bit 4 the hi-hat tile shows that state. Only the first five on rows other than HH
CELLCH = '-.gxXcCoOhH'
CELLCODE = [0, 0, 13, 14, 15, 30, 31, 22, 23, 26, 27]
VEL9 = [0, 40, 96, 127]   # the demo's velocity for ghost, normal, accent
E_NOLES, E_READ, E_SYNTAX, E_NAME, E_CELL, E_VALUE, E_ROWS, E_LONG, E_EMPTY = range(1, 10)
ERRNAMES = ['NO LESSONS', 'READ FAILED', 'SYNTAX', 'UNKNOWN NAME', 'BAD CELL', 'BAD VALUE', 'ROWS DIFFER',
            'TOO LONG', 'NO ROWS']
NOTEVALS = ['AS WRITTEN', '1/4', '1/8', '1/16']   # 0.17: S_NOTES 0..3; 1..3 are 1 << (n - 1) steps a beat
TRSTR = [('t9z_title', 'TRAINING'), ('t9z_none', 'NO LESSONS IN KITS/TRAIN'),
         ('t9z_h1', 'UP/DOWN, RIGHT: CHOOSE.  HOLD LEFT+DOWN: EXIT'), ('t9z_h2', 'DEMO PLAYING.  LEFT: BACK  RIGHT: START'),
         ('t9z_h3', 'LEFT: BACK  RIGHT: START'), ('t9z_err', 'ERROR'), ('t9z_line', 'LINE'),
         ('t9z_bpm', 'BPM'), ('t9z_q', '/4'), ('t9z_bars', 'BARS OF'), ('t9z_g1', 'GUIDED'),
         ('t9z_g2', 'GUIDED, WAIT FOR ME'), ('t9z_g3', 'GRADUATION: TEMPO UP TO THE GOAL'),
         ('t9z_g4', 'FREE: NO GUIDE, EACH HIT MARKED'), ('t9z_g5', 'DEMO, AT THE GOAL TEMPO'),
         ('t9z_g6', 'METRONOME HELP'),   # 0.11: the sixth entry, and the settings screen's title
         ('t9z_g7', 'NOTES'),            # 0.17: the seventh entry, its value at x NOTEX
         ('t9z_nv', 'AS WRITTEN\0' + '\0'.join(NOTEVALS[1:])),
         ('t9z_dash', '-'), ('t9z_errs', '\0'.join(ERRNAMES)),
         # 0.11: the settings screen: the rows, the values (EASY NORMAL TIGHT ON OFF; 0.16: GENTLE after TIGHT), the window line, the keys
         ('t9z_s1', 'WINDOW'), ('t9z_s2', 'BEAT ON THE PADS'), ('t9z_s3', 'LOUDER 1'), ('t9z_s4', 'CLICK EVERY OTHER BAR'),
         ('t9z_vals', 'EASY\0NORMAL\0TIGHT\0GENTLE\0ON\0OFF'), ('t9z_wat', 'WINDOW AT'), ('t9z_wbpm', 'BPM: +-'), ('t9z_ms', 'MS'),
         ('t9z_h4', 'UP/DOWN, RIGHT: CHANGE.  LEFT: BACK')]
TRDATA_BIN = (TRWORDS_BIN + CELLCH.encode() + bytes(CELLCODE) + bytes(VEL9)
              + b''.join(s.encode() + b'\0' for _, s in TRSTR))
C_TLIST, C_TSTART, C_TSTOP, C_TSTATE = 0x60, 0x61, 0x62, 0x63
ST_BAD = 7                # 0.9: the lesson file was rejected (train state has the error and its line)
EVFIELDS = EVFIELDS + ['train']
ABS = ABS + (PLAY,)
# ---- 0.9A: an audible demo, the mode screen, graduation and free play -------------------------------------------------
# 0.9 played the demo through 0x2B518 alone, which only checks the layers' files and lights LEDs: the sound is the
# MIDI-in callback below, which the stock note handler 0x1C5E4 calls after it (for each input whose note matches)
MIDIFN = 0x100002D0       # 0.9A: (*this)(status & 0xF0, voice, velocity): 0x1AF2C, the 3 bytes into the sound engine's queue
NOTEQ = 0x1AF2C           #   (0x1000020C); set at start-up from the table 0x335D8 (0x1C250)
LEDMAP = 0x363AE          # 0.9A: pad -> its LED, as 0x1C5DC lights the pad a MIDI note played
T_PASS = 182              # 0.9A: graduation passed (in the cleared state: events read it)
T_STRK, T_LOW, T_NHIT, T_DOFF, T_FVT, T_FVN, T_FV = 960, 961, 962, 964, 968, 972, 973   # after the list: passing bars in a
#   row, low bars in a row, hits the scorer took (u16), the demo's inputs still to get a note off, free play: the time
#   of the last verdict, a count of them, the verdict per slot (pads 0..7, Ext1, Ext2, Kick): 1 in time .. 4 wrong
K_GUIDED, K_WAIT, K_GRAD, K_FREE, MDEMO = range(5)    # T_WAIT is the kind of run; the mode screen's entries, DEMO last
KINDS = ['guided', 'wait', 'grad', 'free']
DEMO_BARS = 4             # the demo: at least this many bars and twice through the lesson
GRAD_PASS, GRAD_WRONG = 90, 10                        # % of the bar's notes: on time to pass, wrong at most
GRAD_PASS_G, GRAD_WRONG_G = 70, 20                    # 0.16: the same in the window GENTLE
GRAD_UP, GRAD_STEP = 4, 2                             # passing bars in a row: tempo up, BPM (0.16: 2, was 5; never down)
assert GRAD_PASS % 10 == 0 and GRAD_PASS_G % 10 == 0 and GRAD_WRONG == 10 and GRAD_WRONG_G == 20
TRVERD = 4000             # ticks free play's verdict marks stay after the last hit (2 s)
VERDS = ['', 'G', 'E', 'L', 'X']   # the verdict: none (0.12: nothing; was 'V:'), in time, early, late, wrong
VLAB_BIN = b''.join(v.encode().ljust(4, b'\0') for v in VERDS)
TRDATA_BIN = TRWORDS_BIN + VLAB_BIN + TRDATA_BIN[len(TRWORDS_BIN):]   # t9vlab sits after t9words
TRDATA_BIN += b'\0' * (len(TRDATA_BIN) & 1)   # 0.16: GENTLE made it odd
assert len(TRDATA_BIN) % 2 == 0   # the code after it must start on a halfword (the build's disassembly skips the table)
ABS = ABS + (LEDSET,)
# ---- 0.10: test hooks over SysEx: key inject, hit inject, screen dump -------------------------------------------------
KEYSCAN = 0x149A0         # 0.10: the key scanner: reads the raw key byte through *KEYPTR (one byte, bit k = key k down)
KEYSITE = 0x14F2E         #   into KEYS; its one call, in 0x14F1E (main loop 0xDDC2, menu loop 0x16186, USB storage 0x2F78C)
KEYPTR = 0x100027D0
INHAND = 0x1000044C       # 0.10: *: the input handler of the page shown (0x2B9DA on the home page), (event) from timer 1
SPLASH = 0x1000045B       # 0.10: 0x2BC0A: an event with byte 0 = 0x0F plays input 16 (and clears this) when it is set, else 15
X10 = TR + TRSIZE         # 0.10 state, X10SIZE bytes in the peripheral SRAM after 0.9's (0x20001674)
X10MAGIC = 0x4130315A     # 'Z10A'
X_INJ, X_OVR, X_FRAME, X_DL, X_DLON, X_DSRC, X_DB, X_DN = 4, 5, 6, 8, 12, 13, 14, 15
#   +4 the injected keys (bit k = key k, OR'ed into the raw byte), +5 the velocity a hit inject asks for (bit 7: velhook
#   used it), +6 LCD pushes (u16, the frame counter), +8 the tick the keys are released at, +12 that release is armed,
#   +13 where the screen dump goes (0 USB, 1 5-pin), +14 its next band, +15 bands still to send
X_KEYB, X_EV, X_MSG = 16, 32, 64   # the key byte 0x149A0 reads while keys are injected; the event; the band message
XBAND = 10 + (240 // 7) * 8 + 240 % 7 + 1 + 1   # F0 7D 53 seq 'r' 72 00 band frame u14, 275 packed bytes, F7: 286
X10SIZE = X_MSG + XBAND + 2
X_SFR = 18                # 0.10A: the frame counter when the dump's snapshot was taken (u16)
XSNAP = X10 + X10SIZE     # 0.10A: the snapshot of the framebuffer a dump sends from (3600 bytes, to 0x200025E4)
assert XSNAP % 4 == 0 and XSNAP + 3600 <= 0x20004000
XRING = (XBAND + 2) * 171 // 512 + EVMIN    # reply-ring packets a band needs, with room kept for an event
C_KEYS, C_HIT, C_SCREEN = 0x70, 0x71, 0x72
EVFIELDS = EVFIELDS + ['keys']
ABS = ABS + (KEYSCAN,)
# ---- 0.11: metronome help: the beat on the pads, a louder 1, a count-in, the drift, the window, the click drop-out ---
# Settings and state in the training state's free bytes after the folder list (TR + 984..1007, not in TRCLR: trget's
# fresh state clears them too). The settings read 0 as their default, and since 0.13 trget sets the pulse and accent
# off flags, so a fresh state is EASY, pulse off, accent off, drop-out off; they are not kept over a power cycle.
T_DR = 984                # a lesson run's drift: +0 the sum of the bar's errors in ms (s32), +4 its hits, +5 the hits of
T_FR = 992                #   the last bar closed, +6 that bar's mean error in ms (s16); T_FR the same for free play (0.4A)
S_WIN, S_NOPULSE, S_NOACC, S_DROP, S_CUR, T_BAR = 1000, 1001, 1002, 1003, 1004, 1005
#   the window (0 EASY, 1 NORMAL, 2 TIGHT), the pulse off, the accent off, the drop-out on, the settings screen's row,
#   the metronome's bars since it started (0 its first; 0xFF from a run's start until the next bar)
TRCLR11 = 1020            # trget's fresh state also clears T_DR .. here (0.14: up to the full velocity's bytes; 0.18: to 1020, the
                          # curve, the rim, Up+Down and the Ext 1 zones)
VC = 1008                 # 0.18: the velocity curve, VCURVES[n] (0.14 to 0.17: full level on); cleared with a fresh state, so
                          # Linear at power-on
S_NOTES, W_GRID = 1009, 1010   # 0.17: the NOTES setting (0 as written, 1/4, 1/8, 1/16), the lesson's own GRID (trnotes)
RIMV = 1011               # 0.18: Ext 1B's (the rim's) velocity, for the dual-zone tile's lower bar, fading as VS + 40..43 do
UD_F, UD_T = 1012, 1014   # 0.18: Up+Down: flags (bit 0 a press is on, bit 1 it was held UDLONG: S+ switched), now() & 0xFFFF
                          # when the press began (halfword)
EXM, EXT = 1016, 1018     # 0.18: the Ext 1 zones hit last (bit 0 the head, 1 the rim; both for a rimshot), now() & 0xFFFF of the
                          # last Ext 1 hit (halfword)
EXRS = 60                 # 0.18: ticks (30 ms): a zone hit this soon after the other is a rimshot, and both are marked
EZ = (3, 13, 23, 76)      # 0.18: the dual-zone tile's line 2: the 'H' and 'R' marker columns (each a box x - 1 .. x + 6), the bar's
                          # left and right lines; the head's bar rows EZY .. EZY + 3, the rim's EZY + 5 .. EZY + 8 (the user's design)
EZY = 13
UDLONG = 2000             # 0.18: ticks (1 s) Up+Down must be held to switch S+; a shorter press steps the velocity curve
# 0.18: the velocity curves Up+Down steps through: (name, floor, exponent); out = floor + (127 - floor) x (v / 127) ^ exponent,
# rounded half up, 1..127, 0 kept (the usual floor-and-exponent pad curve). Linear passes the velocity, Full gives every hit 127
VCURVES = [('LINEAR', None, None), ('SOFT', 25, 0.5), ('VSOFT', 45, 0.4), ('WEAK', 60, 0.35), ('FULL', 127, None)]
def vcurve(n, v):
    name, fl, ex = VCURVES[n]
    if v == 0 or fl is None: return v
    if ex is None: return 127
    return max(1, min(127, int(fl + (127 - fl) * (v / 127.0) ** ex + 0.5)))
VCTAB_BIN = bytes(vcurve(n, v) for n in (1, 2, 3) for v in range(128))   # the three shaped curves, 128 bytes each
EXTV = 1006               # 0.12A: TR + 1006, 1007: the last velocity of Ext1, Ext2 as hit (not faded), for their tiles
assert TRCLR11 <= T_CELLS and T_DR >= T_FV + 11 and VC < S_NOTES < W_GRID < RIMV < UD_F < UD_T < EXM < EXT and EXT + 2 <= TRCLR11 and UD_T % 2 == EXT % 2 == 0
WINS = ['EASY', 'NORMAL', 'TIGHT', 'GENTLE']   # S_WIN 0..3 (0.16: GENTLE is 3, so 0..2 keep their SysEx values)
W_GENTLE = 3              # 0.16: the window at power-on (trget); the settings screen cycles 3, 0, 1, 2 (wide to tight)
EASY_A, EASY_MIN = 420, 40   # EASY: (EASY_A - 2 x BPM) / 3 ms, at least EASY_MIN: 60 BPM 100 ms, 120 60, 150 and up 40
def tol_ms(bpm, win=1):
    n = min(TOL_MAX_MS, (TOL_PCT * 150 + bpm // 2) // bpm)
    e = max(EASY_MIN, (EASY_A - 2 * bpm) // 3)
    return n if win == 1 else n // 2 if win == 2 else 2 * e if win == W_GENTLE else e
DBL_MS = 60               # 0.16: a second hit on a pad within min(DBL_MS, a third of the lesson's step) of a scored
                          # one is a double (a bounce or a shake of the hand), not scored
T_DBLF = 6                # 0.16: the hit ring entry's byte set when the scorer took it as a double (it was spare)
ACCENT = 40               # the bar's first beat this much louder (velocity, at most 127); the other clicks at most 127 - it
PULSE_T, PULSE1, PULSE0 = 160, 12, 4   # the beat pulse: ticks (80 ms) after a beat click, its level on beat 1 and on the others
MGAP = 8000               # ticks between beat clicks after which the bar count starts again (the metronome was off)
MSET, MHELP = 5, 5        # the settings screen's mode, and its entry on the mode screen (after DEMO)
MNOTES = 6                # 0.17: the NOTES entry, the last; the entries 11 px apart from y MY0 (0.9A to 0.16: 13 from 30)
MY0, MDY, NOTEX = 28, 11, 80
assert MY0 + MDY * MNOTES + 9 < 107
MOUTB = [0x2C796, 0x2C7D4, 0x2C830, 0x2C868, 0x2C8A8, 0x2C8FE]   # the click callback's beat sends: ldr r3, [r3]; blx r3
MOUTS = [0x2C808, 0x2C8D4]                                       # and its sends of a click between the beats
GLOB = GLOB + [('window', 0, 0, 0, 3, TR + S_WIN), ('pulse', 0, 0, 0, 1, TR + S_NOPULSE), ('accent', 0, 0, 0, 1, TR + S_NOACC),
               ('dropout', 0, 0, 0, 1, TR + S_DROP)]   # 0.11: over SysEx 42 / 43 (pulse and accent: 0 on, 1 off)
GLOB = GLOB + [('notes', 0, 0, 0, 3, TR + S_NOTES)]     # 0.17: global 22
GLOB = GLOB + [('vcurve', 0, 0, 0, len(VCURVES) - 1, TR + VC)]   # 0.18: global 23, the velocity curve
NGLOB = len(GLOB)
GLOBTAB_BIN = b'GLBT' + b''.join(struct.pack('<BBBBI', k, a, lo, hi, ad) for _, k, a, lo, hi, ad in GLOB)

def border_seg():
    """0.3P: a grid line between two inverted cells (the kit tile, a flashed pad or strip) is inverted too, so
    the two stay apart. Cells: 'k' the kit tile (inverted whenever a kit is there), else the group whose flag 2
    says flashed (0..7 pads, 8 Ext1, 9 Ext2, 10 Kick; the hi-hat pedal tile never flashes). 0.12: five rows of 24 px
    -> (cell a, cell b, x, y, w, h) per line segment"""
    rows = [[8, 'k', 9], [0, 'k', 1], [2, 3, 4], [5, 6, 7]]
    col = [(1, 79), (81, 79), (161, 78)]
    seg = []
    for r in range(4):                                  # vertical lines x = 80, 160
        for c, x in ((0, 80), (1, 160)):
            seg.append((rows[r][c], rows[r][c + 1], x, r * CH + 1, 1, CH - 1))
    for r in range(3):                                  # horizontal lines between rows (none inside the kit tile)
        for c in range(3):
            if rows[r][c] != rows[r + 1][c]:
                seg.append((rows[r][c], rows[r + 1][c], col[c][0], (r + 1) * CH, col[c][1], 1))
    seg += [(6, 10, 121, 4 * CH, 39, 1), (7, 10, 161, 4 * CH, 78, 1)]
    return seg
# 0.9 clean: the segments as a table vborders walks (0.3P to 0.9 unrolled a test and a fill per segment); 0xFF = the kit
BORDERS_BIN = b''.join(bytes(0xFF if c == 'k' else c for c in (a, b)) + bytes((x, y, w, h)) for a, b, x, y, w, h in border_seg())
GRIDLINES = [(0, 0, 240, 1), (0, CH, CW + 1, 1), (2 * CW, CH, CW, 1), (0, 2 * CH, 240, 1), (0, 3 * CH, 240, 1),
             (0, 4 * CH, 240, 1), (0, 119, 240, 1), (0, 0, 1, 120), (239, 0, 1, 120), (CW, 0, 1, 4 * CH),
             (2 * CW, 0, 1, 4 * CH), (120, 4 * CH, 1, 120 - 4 * CH)]
GRIDLINES_BIN = b'GRDL' + b''.join(bytes(r) for r in GRIDLINES)   # the play view's fixed lines (fills), x y w h each

def vg_hsel_asm():
    """0.15A: the pedal tile's word for a state inverted, shared by the stock state and trhh's (0.3R, 0.9)."""
    LW = [pw(t) for t in HSTATES]
    y0 = SIDES[3][4]
    return f"""vg_hsel:
    @ 0.15A, inside vgrid's VARIABLE pedal tile: (r1 the state: 0 open, 1 half, 2 closed) its word (OPN at r10, MID at
    @ r6, CLS at r5) inverted, 2 px around it, rows y0 + L1 - 1..+8: xfill as the tail
    movs r2, #{LW[1] + 4}
    subs r0, r6, #2
    cmp r1, #0
    itt eq
    subeq.w r0, r10, #2
    moveq r2, #{LW[0] + 4}
    cmp r1, #2
    itt eq
    subeq.w r0, r5, #2
    moveq r2, #{LW[2] + 4}
    movs r1, #{y0 + L1 - 1}
    movs r3, #9
    b xfill
"""

def side_asm():
    """The four strip blocks, two lines each. Ext (0.12, as a pad tile): 'E1' / 'E2' and the role of the input hit
    last, the hit tempo (metronome on: the offset) right-aligned, then a bar of the last velocity across the tile,
    fading; Kick: 'Kick' and the tempo, then 'Pedal' and the bar, where the pedal tile's is. Hi-Hat, the pedal tile: 'Hi-Hat' and
    CLS MID OPN, the live pedal zone inverted; then 'Pedal' and a bar of the live pedal position, full when
    closed. While the group is still to load: '<label> LOADING...' and its progress."""
    SW = [pw(t) for t in STATES]
    SX = [116 - SW[2] - 5 - SW[1] - 5 - SW[0], 116 - SW[2] - 5 - SW[1], 116 - SW[2]]   # left x of each state word, from x0
    out = []
    for g, (lab, first, n, x0, y0, hat) in enumerate(SIDES):
        lb = lab.encode().ljust(8, b'\0')
        bx, vx = 13, 3                      # 'V:' at x0 + 3, bar outline from x0 + 13 to x0 + 116, 7 rows
        sbar = 113 - bx
        if hat:
            # 0.3R: the bar from after 'Pedal' to x0 + 116, OPN MID CLS spread over it (OPN at its left end, CLS at
            # its right): the fill is how far the pedal is pressed, so its end sits under the zone
            hb = 3 + max(pw('Hi-Hat'), pw('Pedal')) + 5
            hw = 113 - hb
            LW = [pw(t) for t in HSTATES]
            bx = x0 + hb + 2                    # the fill's first column
            lo, hi = x0 + 3 + pw('Hi-Hat') + 4, x0 + 117
            def tpos(k, reg):
                return f"""    {mov32('r0', HHTHR + k)}
    ldrb r0, [r0]
    movs r1, #{hw}
    bl pfill
    mov {reg}, r0
"""
            word = lambda k, reg: f"""    {mov32('r0', int.from_bytes(HSTATES[k].encode(), 'little'))}
    str r0, [sp]
    mov r0, {reg}
    movs r1, #{y0 + L1}
    mov r2, sp
    bl ptext
"""
            ticks = f"""    @ a tick where the stock switches: raw thresholds open (HHTHR + 0) and closed (+ 1, r4 = 0, 1; 0.15A: a loop),
    @ when inside the bar (0.3X: not in the dead zone at rest, not at or past full)
    movs r4, #0
vg_tk:
    {mov32('r0', HHTHR)}
    ldrb r0, [r0, r4]
    movs r1, #{hw}
    bl pfill
    cbz r0, vg_tkn
    cmp r0, #{hw}
    bhs vg_tkn
    add.w r0, r0, #{bx}
    push {{r0}}
    movs r1, #{y0 + L2 + 1}
    movs r2, #1
    movs r3, #5
    bl xfill
    pop {{r0}}
    movs r1, #{y0 + L2 + 7}
    movs r2, #1
    movs r3, #1
    bl fill
vg_tkn:
    adds r4, #1
    cmp r4, #2
    blo vg_tk
"""
            pedal = f"""    {mov32('r0', int.from_bytes(b'Peda', 'little'))}
    str r0, [sp]
    movs r0, #0x6c
    str r0, [sp, #4]
    movs r0, #{x0 + vx}
    movs r1, #{y0 + L2}
    mov r2, sp
    bl ptext
    {FRAME(x0 + hb, y0 + L2, 117 - hb, 7)}
"""
            # 0.3S: while loading, the right field and the load bar where the pedal bar is (no ticks, no zones)
            lwidth, lfill = hw, bx
            loading = ''                       # 0.15A: the pedal label and frame are drawn before the branch
            wat = lambda k, x: f"""    {mov32('r0', int.from_bytes(HSTATES[k].encode(), 'little'))}
    str r0, [sp]
    movs r0, #{x}
    movs r1, #{y0 + L1}
    mov r2, sp
    bl ptext
"""
            sw = f"""    @ 0.3W: the rear switch on SWITCH (no 0x2724C calls): 'OPN' and 'CLS' only, the stock state's inverted,
    @ and a two-state bar: empty open, full closed; no ticks
    {mov32('r0', HHMODE)}
    ldrb r0, [r0]
    tst r0, #0x1F
    bne vg_hv{g}
{wat(0, lo)}{wat(2, hi - LW[2])}    bl hhptr
    ldrb r7, [r0]
    movs r0, #{lo - 2}
    movs r2, #{LW[0] + 4}
    cmp r7, #0
    itt ne
    movne r0, #{hi - LW[2] - 2}
    movne r2, #{LW[2] + 4}
    movs r1, #{y0 + L1 - 1}
    movs r3, #9
    bl xfill
    @ 0.9: the hi-hat state a training note needs blinks inverted (trhh): OPN for open and half-open, CLS for closed
    bl trhh
    cmp r0, #3
    bhs vg_ts{g}
    cmp r0, #2
    ite eq
    moveq r0, #{hi - LW[2] - 2}
    movne r0, #{lo - 2}
    ite eq
    moveq r2, #{LW[2] + 4}
    movne r2, #{LW[0] + 4}
    movs r1, #{y0 + L1 - 1}
    movs r3, #9
    bl xfill
vg_ts{g}:
    cmp r7, #0
    beq vg_sd{g}
    movs r0, #{bx}
    movs r1, #{y0 + L2 + 2}
    movs r2, #{hw}
    movs r3, #3
    bl xfill
    b vg_sd{g}
vg_hv{g}:
"""
            loaded = sw + f"""    @ pedal tile (0.3R): the bar from after 'Pedal' to x0 + 116, filled as far as the pedal is pressed
    @ (0.3X: pfill, from the steady rest reference with a 4 % dead zone), ticks at the stock's raw thresholds, and OPN MID CLS
    @ each centred over its zone of the bar (OPN left of the open tick, MID between, CLS right of the closed
    @ one), pushed apart and kept inside the tile; the stock pedal state (PSTATE) inverted
{tpos(0, 'r4')}{tpos(1, 'r5')}    add.w r6, r4, r5
    lsrs r6, r6, #1
    add.w r6, r6, #{bx - LW[1] // 2}
    lsr.w r10, r4, #1
    add.w r10, r10, #{bx - LW[0] // 2}
    sub.w r0, r6, #{5 + LW[0]}
    cmp r10, r0
    it gt
    movgt r10, r0
    add.w r5, r5, #{hw}
    lsrs r5, r5, #1
    add.w r5, r5, #{bx - LW[2] // 2}
    add.w r0, r6, #{LW[1] + 5}
    cmp r5, r0
    it lt
    movlt r5, r0
    cmp r10, #{lo}
    it lt
    movlt r10, #{lo}
    add.w r0, r10, #{LW[0] + 5}
    cmp r6, r0
    it lt
    movlt r6, r0
    add.w r0, r6, #{LW[1] + 5}
    cmp r5, r0
    it lt
    movlt r5, r0
    cmp r5, #{hi - LW[2]}
    it gt
    movgt r5, #{hi - LW[2]}
    sub.w r0, r5, #{5 + LW[1]}
    cmp r6, r0
    it gt
    movgt r6, r0
    sub.w r0, r6, #{5 + LW[0]}
    cmp r10, r0
    it gt
    movgt r10, r0
{word(0, 'r10')}{word(1, 'r6')}{word(2, 'r5')}    bl hhptr
    ldrb r1, [r0]
    bl vg_hsel
    @ 0.9: the hi-hat state a training note needs, its word blinking inverted (trhh)
    bl trhh
    cmp r0, #3
    bhs vg_th{g}
    mov r1, r0
    bl vg_hsel
vg_th{g}:
{ticks}    ldrb.w r0, [r11, #33]
    movs r1, #{hw}
    bl pfill
    movs r2, r0
    beq vg_sd{g}
    movs r0, #{bx}
    movs r1, #{y0 + L2 + 2}
    movs r3, #3
    bl xfill
"""
        else:
            grp = {8: 8, 10: 9, 11: 10}[first]
            kick = first == 11
            inp = f"""    {mov32('r0', VS2 + 55)}
    ldrb r0, [r0]
    cmp r0, #9
    it ne
    movne r0, #8
""" if first == 8 else f"""    movs r0, #{first}
"""
            # 0.12: Ext like a pad tile (80 wide): 'E1 <role>' and the right field to x0 + 77, the bar across the tile;
            # Kick (120 wide): 'Kick' and the right field to x0 + 115, then 'Pedal' and the bar where the hi-hat's is
            hb = 3 + max(pw('Hi-Hat'), pw('Pedal')) + 5
            bx0, bw = (hb, 113 - hb) if kick else (3, PBAR)
            rx = x0 + (115 if kick else 77)
            ex = f"""    {mov32('r0', int.from_bytes(b'E' + lab[3:].encode(), 'little'))}
    str r0, [sp]
    movs r0, #{x0 + 3}
    movs r1, #{y0 + L1}
    mov r2, sp
    bl ptext
    add.w r10, r0, #4
"""
            line1 = f"""    @ 'Kick' at x0 + 3
    {mov32('r0', int.from_bytes(b'Kick', 'little'))}
    str r0, [sp]
    movs r0, #0
    str r0, [sp, #4]
    movs r0, #{x0 + 3}
    movs r1, #{y0 + L1}
    mov r2, sp
    bl ptext
""" if kick else f"""    mov r1, r0
{inp}    movs r2, #{y0 + L1}
    orr r3, r10, #0x400
    bl prole
    cbnz r0, vg_rn{g}
    {mov32('r0', int.from_bytes(b'N/A', 'little'))}
    str r0, [sp]
    mov r0, r10
    movs r1, #{y0 + L1}
    mov r2, sp
    bl ptext
vg_rn{g}:
"""
            pedal2 = f"""    {mov32('r0', int.from_bytes(b'Peda', 'little'))}
    str r0, [sp]
    movs r0, #0x6c
    str r0, [sp, #4]
    movs r0, #{x0 + 3}
    movs r1, #{y0 + L2}
    mov r2, sp
    bl ptext
""" if kick else ''
            lwidth, lfill = bw, x0 + bx0 + 2
            loading = None
            # 0.12A: Ext: the last velocity as hit (TR + EXTV), with the role of the zone hit last: 'E1 Snare 96', 'E1 Rim 40'
            vnum = f"""    movs r0, #{grp}
""" if kick else f"""    {mov32('r0', TR + EXTV + g)}
    ldrb r0, [r0]
"""
            loaded = f"""    @ line 1: Ext 'E1' / 'E2' and the role of the input hit last ('N/A' when it has no sample; Kick: the label),
    @ right-aligned Ext's last velocity (0.12A), Kick's hit tempo or offset (0.3S: while loading 'A...' / 'B...' / '...'); line 2 (0.12, no 'V:'):
    @ the bar (Kick: after 'Pedal'), the velocity or while loading the group's progress, then free play's verdict
{'' if kick else ex}    cmp.w r9, #0
    bne vg_sl{g}
{vnum}    movs r1, #{rx}
    movs r2, #{y0 + L1}
    bl {'pbpm' if kick else 'pvel'}
    b vg_sr{g}
vg_sl{g}:
    movs r0, #{first}
    movs r1, #{n}
    movs r2, #{rx}
    movs r3, #{y0 + L1}
    bl ldfld
vg_sr{g}:
{line1}{pedal2}    {FRAME(x0 + bx0, y0 + L2, bw + 4, 7)}
    movs r2, r8
    beq vg_bd{g}
    movs r0, #{x0 + bx0 + 2}
    movs r1, #{y0 + L2 + 2}
    movs r3, #3
    bl fill
vg_bd{g}:
    @ 0.9A: free play's verdict (trvtxt), over the bar's left end
    movs r0, #{grp}
    movs r1, #{x0 + bx0 + 2}
    movs r2, #{y0 + L2}
    bl trvtxt
"""
        flash = '' if hat else f"""    @ 0.9: out of time, or a training hit due (trflash)
    movs r0, #{grp - 8}
    bl trflash
    cbz r0, vg_nf{g}
    {FA(x0 + 1, y0 + 1, {0: 79, 160: 78}.get(x0, 118), CH - 1).replace('bl fill', 'bl xfill')}
vg_nf{g}:
"""
        label = f"""    {mov32('r0', int.from_bytes(lb[:4], 'little'))}
    str r0, [sp]
    {mov32('r0', int.from_bytes(lb[4:], 'little'))}
    str r0, [sp, #4]
    movs r0, #{x0 + 3}
    movs r1, #{y0 + L1}
    mov r2, sp
    bl ptext
    adds r7, r0, #4
"""
        if not hat and first != 11:
            # 0.15A: Ext1 and Ext2 are one loop (they differ only in constants that follow from g); emitted for g 0
            assert (first, n, x0, y0, grp) == (8 + 2 * g, 2 - g, 160 * g, 0, 8 + g)
            if g == 0:
                out.append(f"""    @ Ext1, Ext2 (0.15A: one loop): r4 = g (0 Ext1, 1 Ext2), r5 = x0 (0, 160), r6 = the first input (8, 10),
    @ its inputs 2 - g
    movs r4, #0
vg_ext:
    movs r5, #160
    muls r5, r4, r5
    lsls r6, r4, #1
    adds r6, #8
    @ 0.3S: the same two lines loading or loaded: r8 = the bar (the group's load progress while any of it is
    @ still to load, else the velocity), r9 = 1 while loading
    mov r0, r6
    rsb r1, r4, #2
    add.w r2, r11, r4
    ldrb r2, [r2, #40]
    movs r3, #{lwidth}
    bl sidelvl
    mov r8, r0
    mov r9, r1
    @ line 1: 'E1' / 'E2' and the role of the input hit last ('N/A' when it has no sample), right-aligned the last
    @ velocity (0.12A; 0.3S: while loading 'A...' / 'B...' / '...'); line 2 (0.12, no 'V:'): the bar, the velocity or
    @ while loading the group's progress, then free play's verdict
    @ 0.18: a dual-zone Ext 1's title is the role alone, from x + 3 (the user's design: no 'E1')
    orr.w r0, r4, r9
    bl e1dual
    mov.w r10, #3
    cbnz r0, vg_ept
    movw r0, #{int.from_bytes(b'E1', 'little')}
    add.w r0, r0, r4, lsl #8
    str r0, [sp]
    adds r0, r5, #3
    movs r1, #{L1}
    mov r2, sp
    bl ptext
    add.w r10, r0, #4
vg_ept:
    cmp.w r9, #0
    bne vg_el
    {mov32('r0', TR + EXTV)}
    ldrb r0, [r0, r4]
    add.w r1, r5, #77
    movs r2, #{L1}
    bl pvel
    b vg_er
vg_el:
    mov r0, r6
    rsb r1, r4, #2
    add.w r2, r5, #77
    movs r3, #{L1}
    bl ldfld
vg_er:
    mov r1, r0
    @ Ext1: the zone hit last (VS2 + 55: 9 the rim, else 8); Ext2: 10. 0.18: a dual-zone Ext 1 (e1dual) always 8,
    @ so its title never changes with the zone
    orr.w r0, r4, r9
    bl e1dual
    cbz r0, vg_e1t
    movs r0, #8
    b vg_e2
vg_e1t:
    movs r0, #10
    cbnz r4, vg_e2
    {mov32('r0', VS2 + 55)}
    ldrb r0, [r0]
    cmp r0, #9
    it ne
    movne r0, #8
vg_e2:
    movs r2, #{L1}
    orr r3, r10, #0x400
    bl prole
    cbnz r0, vg_ern
    {mov32('r0', int.from_bytes(b'N/A', 'little'))}
    str r0, [sp]
    mov r0, r10
    movs r1, #{L1}
    mov r2, sp
    bl ptext
vg_ern:
    @ 0.18: a dual-zone Ext 1: the H / R markers and the split bar (e1zones), free play's verdict over the bar
    orr.w r0, r4, r9
    bl e1dual
    cbz r0, vg_e1b
    bl e1zones
    movs r0, #8
    movs r1, #{EZ[2] + 2}
    movs r2, #{L2}
    bl trvtxt
    b vg_evd
vg_e1b:
    adds r0, r5, #3
    movs r1, #{L2}
    movs r2, #{PBAR + 4}
    movs r3, #7
    bl frame
    movs r2, r8
    beq vg_ebd
    adds r0, r5, #5
    movs r1, #{L2 + 2}
    movs r3, #3
    bl fill
vg_ebd:
    @ 0.9A: free play's verdict (trvtxt), over the bar's left end
    adds r0, r4, #8
    adds r1, r5, #5
    movs r2, #{L2}
    bl trvtxt
vg_evd:
    @ 0.9: out of time, or a training hit due (trflash): the tile inverted, 79 wide (Ext2: 78, the right border)
    mov r0, r4
    bl trflash
    cbz r0, vg_enf
    adds r0, r5, #1
    movs r1, #1
    rsb r2, r4, #79
    movs r3, #{CH - 1}
    bl xfill
vg_enf:
    adds r4, #1
    cmp r4, #2
    blo vg_ext
""")
            continue
        if hat:
            body = f"""    cmp.w r9, #0
    beq vg_sv{g}
    @ 0.3S: still to load: 'A...' / 'B...' / '...' where OPN MID CLS go, the load bar where the pedal bar is
    movs r0, #{first}
    movs r1, #{n}
    movs r2, #{x0 + 115}
    movs r3, #{y0 + L1}
    bl ldfld
{loading}    movs r2, r8
    beq vg_sd{g}
    movs r0, #{lfill}
    movs r1, #{y0 + L2 + 2}
    movs r3, #3
    bl fill
    b vg_sd{g}
vg_sv{g}:
{loaded}"""
        else:
            body = loaded
        out.append(f"""    @ {lab}: inputs {first}..{first + n - 1}
{label if hat else ''}    @ 0.3S: the same two lines loading or loaded: r8 = the bar (the group's load progress while any of it is
    @ still to load, else the velocity), r9 = 1 while loading. Hi-Hat (0.15A): 'Pedal' and the bar's frame first, the
    @ same in all three of its forms (loading, SWITCH, VARIABLE) and apart from everything else drawn on line 1
    movs r0, #{first}
    movs r1, #{n}
    {'movs r2, #0' if hat else f'ldrb.w r2, [r11, #{40 + g}]'}
    movs r3, #{lwidth}
    bl sidelvl
    mov r8, r0
    mov r9, r1
{pedal if hat else ''}{body}vg_sd{g}:
{'' if hat else flash}""")
    return ''.join(out)

# 0.12: the kit tile's beat circles, byte columns (bit 0 the top row): 7 px outlined, 7 px filled, 5 px outlined, 5 px filled
# 0.15: the kit tile's beat circles, byte columns (bit 0 the top row): 6 px outlined, 6 px filled
CIRCLES = [0x0C, 0x12, 0x21, 0x21, 0x12, 0x0C, 0x0C, 0x1E, 0x3F, 0x3F, 0x1E, 0x0C]
# 0.18: the kit tile's five 13x13 icons (0.15 to 0.17: four 11x11): the pan mirror, S+, the lock, the training target,
# the velocity curve. Off: every other pixel along straight runs, pixels with no straight neighbour kept (I13OFF overrides
# it for the mirror). The curve has no off: each of its five bitmaps is the curve's shape, filled
N13 = 13
I13 = {
 'mirror': [".............", ".............", "..........#..", "...........#.", "#############", ".............", ".............",
            ".............", "#############", ".#...........", "..#..........", ".............", "............."],
 'splus':  ["..........#..", ".........###.", "........#.#.#", "..........#..", "......##..#..", "......##..#..", "...##.##..#..",
            "...##.##..#..", "##.##.##..#..", "##.##.##.....", "##.##.##.....", "##.##.##.....", "##.##.##....."],
 'lock':   ["....#####....", "...##...##...", "...#.....#...", "...#.....#...", "...#.....#...", "#############", "######.######",
            "#####...#####", "######.######", "######.######", "######.######", "#############", "#############"],
 'target': ["....#####....", "..##.....##..", ".#....#....#.", ".#....#....#.", "#.....#.....#", "#....###....#", "#.#########.#",
            "#....###....#", "#.....#.....#", ".#....#....#.", ".#....#....#.", "..##.....##..", "....#####...."]}
I13OFF = {'mirror': [".............", ".............", "..........#..", "...........#.", "#.#.#.#.#.#.#", ".............", ".............",
                     ".............", "#.#.#.#.#.#.#", ".#...........", "..#..........", ".............", "............."]}
# the curve icons: (floor, exponent) drawn exaggerated so the five read apart at this size (not the curves themselves);
# a pixel is lit when at least half of its 8x8 sub-samples lie under the curve
VCICON = [(0, 2.6), (8, 0.75), (34, 0.6), (58, 0.35), (127, None)]
def vcicon(fl, ex, K=8):
    f = lambda t: 1.0 if ex is None else fl / 127 + (1 - fl / 127) * t ** ex
    return [''.join('#' if 2 * sum(1 - (y + (j + 0.5) / K) / N13 <= f((x + (i + 0.5) / K) / N13) for i in range(K) for j in range(K)) >= K * K
                    else '.' for x in range(N13)) for y in range(N13)]
for _n, (_fl, _ex) in enumerate(VCICON): I13[f'c{_n}'] = vcicon(_fl, _ex)
def i13off(name):
    rows = I13[name]
    if name in I13OFF: return I13OFF[name]
    lit = lambda r, c: 0 <= r < N13 and 0 <= c < N13 and rows[r][c] == '#'
    return [''.join('#' if lit(r, c) and (not any(lit(r + a, c + b) for a, b in ((0, 1), (0, -1), (1, 0), (-1, 0))) or (r + c) % 2 == 0)
                    else '.' for c in range(N13)) for r in range(N13)]
# only the bitmaps the tile shows, in this order: each slot's off then on, then the five curves (index I13C + the curve)
I13USED = [('mirror', 0), ('mirror', 1), ('splus', 0), ('splus', 1), ('lock', 0), ('lock', 1), ('target', 0), ('target', 1)] + \
          [(f'c{n}', 1) for n in range(len(VCURVES))]
I13C = I13USED.index(('c0', 1))
assert len(VCICON) == len(VCURVES) and all(len(r) == N13 for v in I13.values() for r in v) and len(I13) == 4 + len(VCURVES)
def i13cols(rows): return bytes(sum(1 << r for r in range(8) if rows[r][c] == '#') for c in range(N13)) + \
                          bytes(sum(1 << (r - 8) for r in range(8, N13) if rows[r][c] == '#') for c in range(N13))
ICONS_BIN = b''.join(i13cols(I13[n] if on else i13off(n)) for n, on in I13USED)
# five slots 15 px apart, 2 px between icons, 3 px from the tile's lines (its inside is x KX + 1 .. KX + 79), rows KY + 33..45
ICON13_X = [KX + 4 + 15 * i for i in range(5)]
ICON13_Y = KY + 33
assert ICON13_X[0] - (KX + 1) == (KX + CW - 1) - (ICON13_X[-1] + N13 - 1) == 3 and ICON13_Y + N13 <= KY + KH - 2
KAL, KAR, KAY = KX + 1, KX + CW - 2, KY + 6   # the kit arrows' tips (0.14 at the sides; 0.15 at the edges, mid the one line)
# 5x7 font for 0x20..0x5F, five columns per character, bit 0 = top row
FONT = bytes.fromhex(
    '0000000000' '00005f0000' '0007000700' '147f147f14' '242a7f2a12' '2313086462' '3649562050' '0008070300'
    '001c224100' '0041221c00' '2a1c7f1c2a' '08083e0808' '0080703000' '0808080808' '0000606000' '2010080402'
    '3e5149453e' '00427f4000' '7249494946' '2141494d33' '1814127f10' '2745454539' '3c4a494931' '4121110907'
    '3649494936' '464949291e' '0000140000' '0040340000' '0008142241' '1414141414' '0041221408' '0201590906'
    '3e415d594e' '7c1211127c' '7f49494936' '3e41414122' '7f4141413e' '7f49494941' '7f09090901' '3e41415173'
    '7f0808087f' '00417f4100' '2040413f01' '7f08142241' '7f40404040' '7f021c027f' '7f0408107f' '3e4141413e'
    '7f09090906' '3e4151215e' '7f09192946' '2649494932' '03017f0103' '3f4040403f' '1f2040201f' '3f4038403f'
    '6314081463' '0304780403' '61594d4543' '007f414141' '0204081020' '004141417f' '0402010204' '4040404040')
# 0x60..0x7F, for the start-up screen's Src line (the grid folds lowercase to capitals);
# g j p q y use row 7 as a descender
FONT += bytes.fromhex(
    '0001020400' '2054545478' '7f48444438' '3844444420' '384444487f' '3854545418' '087e090102' '18a4a4a47c'
    '7f08040478' '00447d4000' '4080847d00' '7f10284400' '00417f4000' '7c04180478' '7c08040478' '3844444438'
    'fc24242418' '18242424fc' '7c08040408' '4854545420' '043f444020' '3c4040207c' '1c2040201c' '3c4030403c'
    '4428102844' '1ca0a0a07c' '4464544c44' '0008364100' '00007f0000' '0041360800' '1008081008' '0000000000')
FONT += bytes.fromhex('081c3e7f00' '7f3e1c0800')   # 0.11: 0x80 a left arrow (rushing), 0x81 a right arrow (dragging), ptext only
assert len(FONT) == 98 * 5
LFW = max(pw('A.....'), pw('B.....'))   # 0.3T: the loading field's fixed width
def lit(reg, v): return mov32(reg, v)
def mx_asm():
    """The 0.6 code. 0.6 to 0.9 forced every branch here to the wide form; check_refs now checks that each branch
    reaches its label, so keystone picks the size. 0.10B: padtab and globtab sit in it, so an adr.w reaches them
    (they were at the end, loaded by movw/movt with addresses from a first pass)."""
    return mx_asm0()

XCMD = [('C_HELLO', 'x_hello'), ('C_STATE', 'x_state'), ('C_KITS', 'x_kits'), ('C_KIT', 'x_kit'), ('C_KITNAME', 'x_kitname'), ('C_KITNEXT', 'x_kitstep'), ('C_KITPREV', 'x_kitstep'), ('C_LOCK', 'x_lock'), ('C_METRO', 'x_metro'), ('C_TEMPO', 'x_tempo'), ('C_TSTEP', 'x_tstep'), ('C_MPAGE', 'x_mpage'), ('C_TRANSPORT', 'x_transport'), ('C_BOOST', 'x_boost'), ('C_GRID', 'x_grid'), ('C_MIRROR', 'x_mirror'), ('C_GETPAD', 'x_getpad'), ('C_SETPAD', 'x_setpad'), ('C_GETGLOB', 'x_getglob'), ('C_SETGLOB', 'x_setglob'), ('C_SAVE', 'x_save'), ('C_METRICS', 'x_metrics'), ('C_MRESET', 'x_mreset'), ('C_STREAM', 'x_stream'), ('C_EVENTS', 'x_events'), ('C_TLIST', 'x_tlist'), ('C_TSTART', 'x_tstart'), ('C_TSTOP', 'x_tstop'), ('C_TSTATE', 'x_tstate'), ('C_KEYS', 'x_keys'), ('C_HIT', 'x_hit'), ('C_SCREEN', 'x_screen')]   # 0.10B: mxexec's commands and their handlers

def mx_asm0():
    XTAB = '\n'.join(f'    .short ({l} - dat_xtab) / 2' for _, l in XCMD)
    XCMDS = ', '.join(str(globals()[c]) for c, _ in XCMD)
    vers = ''.join(f'    movs r0, #{ord(c)}\n    bl rbyte\n' for c in VERSION[:6])
    return f"""
mxget:
    @ 0.6: r0 = MX; a state without MXMAGIC (power-on garbage, or cleared by the banner) is cleared: events on,
    @ everything else off and empty. Only r0 changes
    push {{r1, r2, r3, lr}}
    {lit('r0', MX)}
    ldr r1, [r0]
    {lit('r2', MXMAGIC)}
    cmp r1, r2
    beq mg_out
    movs r1, #0
    movw r3, #{MXCLR}
mg_z:
    subs r3, #4
    str r1, [r0, r3]
    bne mg_z
    str r2, [r0]
    movs r1, #2
    strb r1, [r0, #4]
mg_out:
    pop {{r1, r2, r3, pc}}

rrfree:
    @ 0.6: r0 = packets free in the reply ring (r1, r2 change)
    push {{r4, lr}}
    bl mxget
    ldrh r1, [r0, #8]
    ldrh r2, [r0, #10]
    subs r0, r2, r1
    subs r0, #1
    ubfx r0, r0, #0, #9
    pop {{r4, pc}}

remit:
    @ 0.6: (bytes, n): one whole message into the reply ring as USB-MIDI packets (as emit does for the log ring),
    @ or nothing and the drop counted when it does not fit. r0 = 1 queued, 0 dropped
    push {{r4, r5, r6, r7, lr}}
    mov r4, r0
    mov r5, r1
    bl mxget
    mov r7, r0
    adds r0, r5, #2
    movs r1, #171
    mul r6, r0, r1
    lsrs r6, r6, #9
    bl rrfree
    cmp r0, r6
    bhs re_go
    ldrh r0, [r7, #0x1e]
    adds r0, #1
    strh r0, [r7, #0x1e]
    movs r0, #0
    b re_out
re_go:
    ldrh r6, [r7, #8]
re_loop:
    cbz r5, re_done
    bl mkpk
    add.w r0, r7, #{MXRING - MX}
    str.w r2, [r0, r6, lsl #2]
    adds r6, #1
    ubfx r6, r6, #0, #9
    add r4, r3
    subs r5, r5, r3
    b re_loop
re_done:
    strh r6, [r7, #8]
    movs r0, #1
re_out:
    pop {{r4, r5, r6, r7, pc}}

rrcopy:
    @ 0.6, from flush: reply-ring packets into the send buffer (r6, r3 bytes so far, r8 = MX) until it holds
    @ SENDN bytes or the ring is empty, or (r0 = 1) a message ends. MX + 0x3E: the last packet sent left a message open
    push {{r4, r5, r6, lr}}
    mov r5, r0
    ldrh r1, [r8, #10]
    ldrh r2, [r8, #8]
rc_l:
    cmp r1, r2
    beq rc_end
    cmp r3, #{SENDN}
    bhs rc_end
    add.w r0, r8, #{MXRING - MX}
    ldr.w r0, [r0, r1, lsl #2]
    str r0, [r6, r3]
    adds r3, #4
    adds r1, #1
    ubfx r1, r1, #0, #9
    and r0, r0, #0xf
    cmp r0, #4
    ite eq
    moveq r4, #1
    movne r4, #0
    strb.w r4, [r8, #0x3e]
    cmp r5, #0
    beq rc_l
    cmp r4, #0
    bne rc_l
rc_end:
    strh r1, [r8, #10]
    pop {{r4, r5, r6, pc}}

dinout:
    @ 0.6: (bytes, n) into the stock 5-pin MIDI Out queue, whole or not at all (r0..r3 change)
    push {{r4, r5, r6, lr}}
    {lit('r2', DINOW)}
    ldr r3, [r2]
    ldr r4, [r2, #4]
    subs r4, r4, r3
    subs r4, #1
    ubfx r4, r4, #0, #10
    cmp r4, r1
    blo do_out
    {lit('r4', DINOUT)}
do_l:
    cbz r1, do_st
    ldrb r5, [r0], #1
    strb r5, [r4, r3]
    adds r3, #1
    ubfx r3, r3, #0, #10
    subs r1, #1
    b do_l
do_st:
    str r3, [r2]
do_out:
    pop {{r4, r5, r6, pc}}

rstart:
    @ 0.6: (tag) starts a message in MXRBUF: F0 7D 53 seq tag, seq the replies' own (1..127, wrapping to 0)
    push {{r4, lr}}
    mov r4, r0
    bl mxget
    ldrb r3, [r0, #0x3f]
    adds r3, #1
    and r3, r3, #0x7f
    strb r3, [r0, #0x3f]
    {lit('r0', MXRBUF)}
    movs r1, #0xf0
    strb r1, [r0]
    movs r1, #0x7d
    strb r1, [r0, #1]
    movs r1, #0x53
    strb r1, [r0, #2]
    strb r3, [r0, #3]
    strb r4, [r0, #4]
    movs r1, #5
    strb.w r1, [r0, #{MXRLEN - MXRBUF}]
    pop {{r4, pc}}

rbyte:
    @ 0.6: (v): appends v & 0x7F (r0..r2 change)
    {lit('r1', MXRBUF)}
    ldrb.w r2, [r1, #{MXRLEN - MXRBUF}]
    cmp r2, #{RBMAX}
    bhs rb_out
    and r0, r0, #0x7f
    strb r0, [r1, r2]
    adds r2, #1
    strb.w r2, [r1, #{MXRLEN - MXRBUF}]
rb_out:
    bx lr

evbyte:
    @ 0.10B: (field) its value (evval) as one reply byte
    push {{lr}}
    bl evval
    bl rbyte
    pop {{pc}}

r14:
    @ 0.6: (v): two bytes, bits 7-13 then 0-6
    push {{r4, lr}}
    mov r4, r0
    ubfx r0, r4, #7, #7
    bl rbyte
    mov r0, r4
    bl rbyte
    pop {{r4, pc}}

r21:
    push {{r4, lr}}
    mov r4, r0
    ubfx r0, r4, #14, #7
    bl rbyte
    mov r0, r4
    bl r14
    pop {{r4, pc}}

r28:
    push {{r4, lr}}
    mov r4, r0
    ubfx r0, r4, #21, #7
    bl rbyte
    mov r0, r4
    bl r21
    pop {{r4, pc}}

rname:
    @ 0.6: (string or 0): 12 bytes, the name up to its NUL, then zeros
    movs r1, #12
rnamen:
    @ 0.9: (string or 0, length) the same with that many bytes
    push {{r4, r5, r6, r7, lr}}
    mov r4, r0
    mov r7, r1
    movs r5, #0
    movs r6, #0
rn_l:
    cbz r4, rn_z
    cbnz r6, rn_z
    ldrb r0, [r4, r5]
    cmp r0, #0
    it eq
    moveq r6, #1
    b rn_b
rn_z:
    movs r0, #0
rn_b:
    bl rbyte
    adds r5, #1
    cmp r5, r7
    blo rn_l
    pop {{r4, r5, r6, r7, pc}}

rsend:
    @ 0.6: ends the message (F7) and sends it where the command came from: the reply ring (USB), or the 5-pin out
    push {{r4, lr}}
    movs r0, #0xf7
    {lit('r1', MXRBUF)}
    ldrb.w r2, [r1, #{MXRLEN - MXRBUF}]
    strb r0, [r1, r2]
    adds r2, #1
    strb.w r2, [r1, #{MXRLEN - MXRBUF}]
    {lit('r3', MXSRC)}
    ldrb r3, [r3]
    mov r0, r1
    mov r1, r2
    cmp r3, #1
    bne rs_usb
    bl dinout
    b rs_out
rs_usb:
    bl remit
rs_out:
    pop {{r4, pc}}

rackok:
    @ 0.10B: rack(r5, OK), for the command handlers (r5 the command)
    mov r0, r5
    movs r1, #{ST_OK}
rack:
    @ 0.6: (command, status): starts the reply 'r' command status; a status other than OK or ITEM counts as a NAK
    push {{r4, r5, r6, lr}}
    mov r4, r0
    mov r5, r1
    movs r0, #0x72
    bl rstart
    mov r0, r4
    bl rbyte
    mov r0, r5
    bl rbyte
    cbz r5, ra_out
    cmp r5, #{ST_ITEM}
    beq ra_out
    bl mxget
    ldrh r1, [r0, #0x1c]
    adds r1, #1
    strh r1, [r0, #0x1c]
ra_out:
    pop {{r4, r5, r6, pc}}

nakmsg:
    @ 0.6: (command, status): the whole reply, nothing after the status
    push {{r4, lr}}
    bl rack
    bl rsend
    pop {{r4, pc}}

kitcount:
    @ 0.6: r0 = kits there are: the 10 built-in ones and, with a card, its kits (to kit 99)
    movs r0, #10
    {lit('r1', CARDIN)}
    ldrb r1, [r1]
    cbz r1, kc_out
    {lit('r1', DIRCTX)}
    ldr.w r1, [r1, #0x218]
    cbz r1, kc_out
    ldrh.w r1, [r1, #0x108]
    cmp r1, #89
    it hi
    movhi r1, #89
    add r0, r1
kc_out:
    bx lr

kitname:
    @ 0.6: (kit number, 0-based) -> r0 its name (a built-in kit's from the stock table 0x34688 + 256 x n + 4, a card
    @ kit's from its list entry + 0x0D: the stock list order, as kit numbers count), r1 = 1 for a card kit; r0 = 0 if none
    push {{r4, r5, r6, lr}}
    cmp r0, #10
    bhs kn_card
    lsls r0, r0, #8
    {lit('r1', 0x34688 + 4)}
    ldr r0, [r1, r0]
    movs r1, #0
    b kn_out
kn_card:
    subs r5, r0, #10
    {lit('r0', DIRCTX)}
    ldr.w r4, [r0, #0x218]
    cbz r4, kn_none
    ldrh.w r1, [r4, #0x108]
    cmp r5, r1
    bhs kn_none
    ldrh.w r0, [r4, #0x10e]
    movs r6, #0
kn_walk:
    cmp r0, #1024
    bhs kn_none
    bl entry
    cmp r6, r5
    beq kn_hit
    ldrh r0, [r0, #0x2a]
    adds r6, #1
    cmp r6, #128
    blo kn_walk
kn_none:
    movs r0, #0
    movs r1, #0
    b kn_out
kn_hit:
    adds r0, #0xd
    movs r1, #1
kn_out:
    pop {{r4, r5, r6, pc}}

kitsel:
    @ 0.6: (kit number, 0-based) -> r0 status. The stock select-by-number request (KITREQ: refused unless home, no
    @ load and no request pending), the same the Program Change path makes; taken (KREQ = 1, 2, number): the number + 1
    @ in MXBYP lets it through the kit lock's gate (kgsel), and the lock stays as it is
    push {{r4, r5, r6, lr}}
    mov r4, r0
    bl kitcount
    cmp r4, r0
    bhs ks_range
    {lit('r5', KITP)}
    ldr r5, [r5]
    cbz r5, ks_busy
    add.w r0, r5, #0x7000
    ldrb.w r0, [r0, #0xec4]
    cmp r0, r4
    beq ks_ok
    {lit('r6', KREQ)}
    ldrb r0, [r6]
    cbnz r0, ks_busy
    mov r0, r4
    bl #{KITREQ:#x}
    ldrb r0, [r6]
    cmp r0, #1
    bne ks_busy
    ldrb r0, [r6, #1]
    cmp r0, #2
    bne ks_busy
    ldrb r0, [r6, #2]
    cmp r0, r4
    bne ks_busy
    bl mxget
    adds r1, r4, #1
    strb r1, [r0, #5]
ks_ok:
    movs r0, #{ST_OK}
    b ks_out
ks_range:
    movs r0, #{ST_RANGE}
    b ks_out
ks_busy:
    movs r0, #{ST_BUSY}
ks_out:
    pop {{r4, r5, r6, pc}}

padrd:
    @ 0.6: (input, field 1..12) -> r0 the value as the stock home screen shows it (signed for tune and pan): fields
    @ 1..8 from the input's record (**KITP + 0x12 + 14 x input), sensitivity from the trigger table as 0x11590 reads
    @ it, 9..12 the layers' velocity ranges (*(kit + 4) + 0x26 + 4 x input; 0 without the record)
    push {{r4, r5, r6, lr}}
    mov r4, r0
    mov r5, r1
    cmp r5, #9
    bhs pd_vel
    cmp r5, #2
    beq pd_sens
    {lit('r2', KITP)}
    ldr r2, [r2]
    ldr r2, [r2]
    adds r2, #0x12
    rsb r3, r4, r4, lsl #3
    add.w r6, r2, r3, lsl #1
    adr.w r2, padtab - 8
    movs r3, #12
    mla r2, r5, r3, r2
    ldrb r1, [r2, #8]
    ldrb r3, [r2, #11]
    cmp r3, #0
    ite ne
    ldrsbne r0, [r6, r1]
    ldrbeq r0, [r6, r1]
    b pd_out
pd_sens:
    {lit('r2', 0x345ED)}
    ldrb r1, [r2, r4]
    subs r2, r4, #12
    cmp r2, #3
    bhs pd_s2
    {lit('r2', HHCH)}
    ldrb r2, [r2]
    cmp r2, #10
    it ne
    movne r1, r2
pd_s2:
    {lit('r2', SENSTAB + 1)}
    ldrb.w r0, [r2, r1, lsl #3]
    subs r0, #12
    asrs r0, r0, #1
    b pd_out
pd_vel:
    {lit('r2', KITP)}
    ldr r2, [r2]
    ldr r2, [r2, #4]
    movs r0, #0
    cbz r2, pd_out
    adds r2, #0x26
    add.w r2, r2, r4, lsl #2
    subs r1, r5, #9
    ldrb r0, [r2, r1]
pd_out:
    pop {{r4, r5, r6, pc}}

padstep:
    @ 0.6: (input, field 1..8, value) -> r0 the value after: the stock home screen's own Left / Right handlers for the
    @ field, called with the input made the one being edited (PADP + 0x20C, the pad hit last) until the value is reached,
    @ stops moving, or 140 steps. Timer 1 (the hits, which set PADP + 0x20C) is held off meanwhile. The screen
    @ commands the handlers queue are dropped while the play view is on, which redraws instead
    push {{r4, r5, r6, r7, r8, r9, r10, r11, lr}}
    sub sp, #12
    mov r4, r0
    mov r5, r1
    mov r6, r2
    adr.w r7, padtab - 8
    movs r0, #12
    mla r7, r5, r0, r7
    movs r0, #{TIMER1}
    bl #{IRQOFF:#x}
    {lit('r8', PADP)}
    ldr r8, [r8]
    ldrb.w r9, [r8, #0x20c]
    strb.w r4, [r8, #0x20c]
    {lit('r0', SCRQ)}
    ldrb r10, [r0]
    mov.w r11, #0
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
    strb.w r9, [r8, #0x20c]
    bl vsget
    ldrb r1, [r0, #4]
    cmp r1, #1
    bne ps_q
    movs r1, #1
    strb r1, [r0, #7]
    {lit('r0', SCRQ)}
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
    @ 0.6: (page, saved queue index): the stock handler just called queued a redraw of that page; drop it unless that
    @ page is the one shown (command n draws page n's fields whatever is on screen)
    {lit('r2', PAGE)}
    ldrb r2, [r2]
    cmp r2, r0
    beq qf_out
    {lit('r2', SCRQ)}
    strb r1, [r2]
qf_out:
    bx lr

settempo:
    @ 0.6: (BPM 30..280): through the stock tempo step (TEMPOUP from BPM - 1, or TEMPODN from 31), which clamps,
    @ applies it ([*0x10000A4C + 0x10]) and queues the metronome page's field (0.6 to 0.9 logged T; event 6 reports it)
    push {{r4, r5, r6, lr}}
    mov r4, r0
    {lit('r0', SCRQ)}
    ldrb r5, [r0]
    {lit('r1', TEMPO)}
    cmp r4, #{TMIN}
    bls st_dn
    subs r0, r4, #1
    strh r0, [r1]
    bl #{TEMPOUP:#x}
    b st_q
st_dn:
    movs r0, #{TMIN + 1}
    strh r0, [r1]
    bl #{TEMPODN:#x}
st_q:
    movs r0, #{MPAGE}
    mov r1, r5
    bl qfix
    bl vsget
    movs r1, #1
    strb r1, [r0, #7]
    pop {{r4, r5, r6, pc}}

globaddr:
    @ 0.6: (id 1..NGLOB) -> r0 the byte's address (0 when there is none), r1 the table entry
    adr.w r1, globtab - 4
    add.w r1, r1, r0, lsl #3
    ldrb r2, [r1]
    ldr r0, [r1, #4]
    cmp r2, #1
    bne ga_2
    {lit('r3', KITP)}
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
    @ 0.6: (id) -> r0 the setting (0x3FFF when it cannot be read)
    push {{r4, lr}}
    cmp r0, #2
    bne gr_b
    {lit('r0', TEMPO)}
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
    @ 0.6: (id, value) -> r0 status: checked as the stock Options page's own Left / Right handlers bound it, written,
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
    {lit('r1', HHCLOSE)}
    ldrb r1, [r1]
    cmp r5, r1
    blo gs_range
gs_n5:
    cmp r0, #6
    bne gs_n6
    {lit('r1', HHOPEN)}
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
    {lit('r3', TSIG)}
    ldrb r0, [r3]
    ldrb r1, [r3, #1]
    {lit('r3', MTEMPOFN)}
    ldr r3, [r3]
    ldr r2, [r3, #0x14]
    blx r2
    {lit('r3', TSIG)}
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
    {lit('r0', FSW)}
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
    @ 0.6: (event field 1..9) -> r0 its value now: kit number (1-based), lock, S+, play view, metronome, tempo,
    @ the stock Ext. Clock (0 off, 1 send, 2 receive), the pedal mode (0 none yet, 1 SWITCH, 2 VARIABLE), 0.8: the
    @ pan mirror
    push {{r4, lr}}
    mov r4, r0
    {lit('r3', KITP)}
    ldr r3, [r3]
    cmp r4, #1
    bne ev_2
    movs r0, #0
    cmp r3, #0
    beq ev_out
    add.w r0, r3, #0x7000
    ldrb.w r0, [r0, #0xec4]
    adds r0, #1
    b ev_out
ev_2:
    cmp r4, #2
    bne ev_3
    bl lklocked
    b ev_out
ev_3:
    cmp r4, #3
    bne ev_4
    @ 0.18: 0 off, 1 S+ (0.14 to 0.17: 2 full level; the curve is global 23)
    {lit('r0', SBON)}
    ldrb r0, [r0]
    b ev_out
ev_4:
    cmp r4, #4
    bne ev_5
    bl vsget
    ldrb r0, [r0, #4]
    cmp r0, #1
    ite eq
    moveq r0, #1
    movne r0, #0
    b ev_out
ev_5:
    cmp r4, #5
    bne ev_6
    {lit('r0', METRO)}
    ldrb r0, [r0]
    cmp r0, #1
    ite eq
    moveq r0, #1
    movne r0, #0
    b ev_out
ev_6:
    cmp r4, #6
    bne ev_7
    {lit('r0', TEMPO)}
    ldrh r0, [r0]
    b ev_out
ev_7:
    cmp r4, #7
    bne ev_8
    movs r0, #0
    cmp r3, #0
    beq ev_out
    add.w r0, r3, #0x7000
    ldrb.w r0, [r0, #0xed9]
    b ev_out
ev_8:
    cmp r4, #8
    bne ev_9
    {lit('r0', HHPMODE)}
    ldrb r0, [r0]
    b ev_out
ev_9:
    @ 0.8: the pan mirror
    cmp r4, #9
    bne ev_10
    bl pmon
    b ev_out
ev_10:
    cmp r4, #10
    bne ev_11
    @ 0.9: training: mode | lesson index << 3 (0.9A: | the kind << 8 | graduation passed << 10)
    bl trget
    ldrb r1, [r0, #{T_CUR}]
    ldrb r2, [r0, #{T_WAIT}]
    ldrb.w r3, [r0, #{T_PASS}]
    ldrb r0, [r0, #{T_MODE}]
    orr r0, r0, r1, lsl #3
    orr r0, r0, r2, lsl #8
    orr r0, r0, r3, lsl #10
    b ev_out
ev_11:
    @ 0.10: the keys injected
    bl xget
    ldrb r0, [r0, #{X_INJ}]
ev_out:
    pop {{r4, pc}}

mxhit:
    @ 0.6, from velhook in the timer 1 interrupt: (input, velocity). Counts the hit in the metrics; with the
    @ metronome's 16th count (VS2 + 44 flag 4, from hitbpm just before) in time or out of time and |surplus|; and with the
    @ stream on queues it for mxpoll. Nothing here sends: the main loop does
    push {{r4, r5, r6, r7, r8, r9, lr}}
    {lit('r4', MX)}
    ldr r2, [r4]
    {lit('r3', MXMAGIC)}
    cmp r2, r3
    bne mh_out
    cmp r0, #{NIN}
    bhs mh_out
    mov r5, r0
    mov r6, r1
    add.w r7, r4, #{MXMET - MX}
    add.w r7, r7, r5, lsl #4
    ldrh r0, [r7]
    adds r0, #1
    strh r0, [r7]
    ldr r0, [r7, #8]
    add r0, r6
    str r0, [r7, #8]
    ldrb r0, [r7, #6]
    cmp r6, r0
    bls mh_vm
    strb r6, [r7, #6]
mh_vm:
    @ a branch, not an IT block: the test emulator carries a skipped IT condition into the next block
    movs r8, #0
    movs r9, #0
    cmp r5, #12
    bhs mh_ly
    mov r0, r5
    cmp r5, #8
    blo mh_g
    subs r0, r5, #1
    cmp r5, #10
    it lo
    movlo r0, #8
mh_g:
    {lit('r1', VS2)}
    adds r2, r1, r0
    ldrb.w r2, [r2, #44]
    tst r2, #4
    beq mh_ly
    add.w r3, r1, #22
    ldrh.w r9, [r3, r0, lsl #1]
    movs r8, #1
    sbfx r0, r9, #0, #10
    cmp r0, #0
    it lt
    rsblt r0, r0, #0
    ldr r1, [r7, #12]
    add r1, r0
    str r1, [r7, #12]
    tst r2, #2
    beq mh_in
    orr r8, r8, #2
    ldrh r0, [r7, #4]
    adds r0, #1
    strh r0, [r7, #4]
    b mh_ly
mh_in:
    ldrh r0, [r7, #2]
    adds r0, #1
    strh r0, [r7, #2]
mh_ly:
    @ the layer: bit 'input' of VS + 45.. (lyset): 1 B alone
    {lit('r1', VS + 45)}
    lsrs r0, r5, #3
    ldrb r0, [r1, r0]
    and r1, r5, #7
    lsrs r0, r1
    and r3, r0, #1
    ldrb r0, [r4, #4]
    tst r0, #1
    beq mh_out
    ldrb r0, [r4, #12]
    ldrb r1, [r4, #13]
    adds r2, r0, #1
    and r2, r2, #{HQN - 1}
    cmp r2, r1
    bne mh_q
    ldrb r0, [r4, #7]
    cmp r0, #255
    it lo
    addlo r0, #1
    strb r0, [r4, #7]
    b mh_out
mh_q:
    add.w r1, r4, #{MXHQ - MX}
    add.w r1, r1, r0, lsl #3
    strb r5, [r1]
    strb r6, [r1, #1]
    strb r3, [r1, #2]
    strb r8, [r1, #3]
    strh r9, [r1, #4]
    strb r2, [r4, #12]
mh_out:
    pop {{r4, r5, r6, r7, r8, r9, pc}}

mxpoll:
    @ 0.6, every vloop pass: the kit select bypass ends with its request; the load time; one event per pass for a
    @ field whose value changed since it was last sent (events on); up to two queued hits (stream on). Events and
    @ hits wait while the reply ring is short of room (EVMIN, HQMIN packets), so replies are never crowded out
    push {{r4, r5, r6, r7, r8, lr}}
    bl mxget
    mov r4, r0
    movs r0, #0
    strb r0, [r4, #6]
    ldrb r0, [r4, #5]
    cbz r0, mp_load
    {lit('r1', KREQ)}
    ldrb r1, [r1]
    cbz r1, mp_byp
    cmp r1, #4
    bne mp_load
mp_byp:
    movs r0, #0
    strb r0, [r4, #5]
mp_load:
    {lit('r5', KITP)}
    ldr r5, [r5]
    cbz r5, mp_ev
    ldrb r6, [r5, #8]
    ldrb r7, [r4, #14]
    cmp r6, r7
    beq mp_ev
    strb r6, [r4, #14]
    cmp r6, #2
    bne mp_ld3
    bl now
    str r0, [r4, #0x10]
    b mp_ev
mp_ld3:
    cmp r7, #2
    bne mp_ev
    cmp r6, #3
    bne mp_ev
    bl now
    ldr r1, [r4, #0x10]
    subs r0, r0, r1
    str r0, [r4, #0x14]
    ldrh r0, [r4, #0x18]
    adds r0, #1
    strh r0, [r4, #0x18]
mp_ev:
    @ events: primed once (the values at the first pass are not news); with events off the values are kept up to date
    @ silently, so turning them on sends only what changes from then
    movs r8, #0
    bl rrfree
    cmp r0, #{EVMIN}
    it lo
    movlo r8, #2
    ldrb r0, [r4, #4]
    tst r0, #2
    it eq
    moveq r8, #1
    ldrb r0, [r4, #15]
    cbnz r0, mp_e1
    movs r0, #1
    strb r0, [r4, #15]
    movs r8, #1
mp_e1:
    movs r6, #1
mp_el:
    mov r0, r6
    bl evval
    mov r7, r0
    add.w r1, r4, #0x20
    ldrh.w r2, [r1, r6, lsl #1]
    cmp r2, r7
    beq mp_en
    cmp r8, #2
    beq mp_en
    strh.w r7, [r1, r6, lsl #1]
    cmp r8, #1
    beq mp_en
    movs r0, #0x65
    bl rstart
    mov r0, r6
    bl rbyte
    mov r0, r7
    bl r14
    bl rsend
    movs r8, #2
mp_en:
    adds r6, #1
    cmp r6, #{len(EVFIELDS) + 1}
    blo mp_el
    @ the hit stream
    ldrb r0, [r4, #4]
    tst r0, #1
    bne mp_hs
    ldrb r0, [r4, #12]
    strb r0, [r4, #13]
    b mp_out
mp_hs:
    movs r6, #2
mp_hl:
    ldrb r0, [r4, #13]
    ldrb r1, [r4, #12]
    cmp r0, r1
    beq mp_out
    bl rrfree
    cmp r0, #{HQMIN}
    blo mp_out
    ldrb r0, [r4, #13]
    add.w r7, r4, #{MXHQ - MX}
    add.w r7, r7, r0, lsl #3
    adds r0, #1
    and r0, r0, #{HQN - 1}
    strb r0, [r4, #13]
    movs r0, #0x68
    bl rstart
    ldrb r0, [r7]
    adds r0, #1
    bl rbyte
    ldrb r0, [r7, #1]
    bl rbyte
    ldrb r0, [r7, #2]
    bl rbyte
    ldrb r0, [r7, #3]
    bl rbyte
    ldrh r5, [r7, #4]
    lsrs r0, r5, #10
    bl rbyte
    sbfx r0, r5, #0, #10
    add.w r0, r0, #512
    bl r14
    bl rsend
    subs r6, #1
    bne mp_hl
mp_out:
    bl xpoll
    pop {{r4, r5, r6, r7, r8, pc}}

xget:
    @ 0.10: r0 = X10; a state without X10MAGIC (power-on garbage, or cleared by the banner) is cleared: no keys
    @ injected, no velocity pending, no screen dump. Only r0 changes
    push {{r1, r2, r3, lr}}
    {lit('r0', X10)}
    ldr r1, [r0]
    {lit('r2', X10MAGIC)}
    cmp r1, r2
    beq xz_out
    movs r1, #0
    movs r3, #{X_KEYB}
xz_l:
    subs r3, #4
    str r1, [r0, r3]
    bne xz_l
    str r2, [r0]
xz_out:
    pop {{r1, r2, r3, pc}}

keyscan:
    @ 0.10: in place of the key scanner's call (0x14F2E; the main, menu and USB storage loops). With keys injected the
    @ scanner reads the raw byte OR them: KEYPTR points at a copy for the call. A timed injection ends here, so it
    @ ends in any loop. Nothing injected: the stock call alone
    push {{r4, r5, r6, lr}}
    bl xget
    mov r4, r0
    ldrb r0, [r4, #{X_INJ}]
    cbz r0, kj_plain
    ldrb r0, [r4, #{X_DLON}]
    cbz r0, kj_inj
    bl now
    ldr r1, [r4, #{X_DL}]
    subs r0, r0, r1
    bmi kj_inj
    movs r0, #0
    strb r0, [r4, #{X_INJ}]
    strb r0, [r4, #{X_DLON}]
kj_plain:
    bl #{KEYSCAN:#x}
    pop {{r4, r5, r6, pc}}
kj_inj:
    {lit('r5', KEYPTR)}
    ldr r6, [r5]
    ldrb r0, [r6]
    ldrb r1, [r4, #{X_INJ}]
    orrs r0, r1
    strb r0, [r4, #{X_KEYB}]
    add.w r0, r4, #{X_KEYB}
    str r0, [r5]
    bl #{KEYSCAN:#x}
    str r6, [r5]
    pop {{r4, r5, r6, pc}}

xpack:
    @ 0.10: (bytes, out, n) -> r0 past the last byte written: 7 bytes at a time as their top bits (bit i = byte i's
    @ bit 7), then the 7 bytes' low 7 bits; the last group shorter
    push {{r4, r5, r6, lr}}
xpk_g:
    cbz r2, xpk_out
    mov r4, r1
    adds r1, #1
    movs r5, #0
    movs r6, #0
xpk_b:
    ldrb r3, [r0], #1
    lsr.w r12, r3, #7
    lsl.w r12, r12, r6
    orr.w r5, r5, r12
    and r3, r3, #0x7f
    strb r3, [r1], #1
    adds r6, #1
    subs r2, #1
    beq xpk_e
    cmp r6, #7
    blo xpk_b
xpk_e:
    strb r5, [r4]
    b xpk_g
xpk_out:
    mov r0, r1
    pop {{r4, r5, r6, pc}}

xband:
    @ 0.10: (band 0..14) -> r0 1 sent, 0 no room yet: F0 7D 53 seq 'r' 72 00 band, the frame counter u14, the band's
    @ 240 framebuffer bytes packed (xpack), F7, to where the dump was asked from. Room: XRING reply-ring packets (an
    @ event's kept free), or the whole message in the 5-pin out queue
    push {{r4, r5, r6, lr}}
    mov r5, r0
    bl xget
    mov r4, r0
    ldrb r0, [r4, #{X_DSRC}]
    cmp r0, #1
    beq xb_din
    bl rrfree
    cmp r0, #{XRING}
    blo xb_no
    b xb_go
xb_din:
    {lit('r2', DINOW)}
    ldr r3, [r2]
    ldr r0, [r2, #4]
    subs r0, r0, r3
    subs r0, #1
    ubfx r0, r0, #0, #10
    cmp r0, #{XBAND}
    blo xb_no
xb_go:
    bl mxget
    ldrb r3, [r0, #0x3f]
    adds r3, #1
    and r3, r3, #0x7f
    strb r3, [r0, #0x3f]
    add.w r6, r4, #{X_MSG}
    {lit('r0', 0x537DF0)}
    orr r0, r0, r3, lsl #24
    str r0, [r6]
    movw r0, #{0x72 | C_SCREEN << 8}
    orr r0, r0, r5, lsl #24
    str r0, [r6, #4]
    ldrh r0, [r4, #{X_SFR}]
    ubfx r1, r0, #7, #7
    strb r1, [r6, #8]
    and r0, r0, #0x7f
    strb r0, [r6, #9]
    {lit('r0', XSNAP)}
    movs r1, #240
    mla r0, r5, r1, r0
    add.w r1, r6, #10
    movs r2, #240
    bl xpack
    movs r1, #0xf7
    strb r1, [r0], #1
    subs r1, r0, r6
    mov r0, r6
    ldrb r2, [r4, #{X_DSRC}]
    cmp r2, #1
    beq xb_dout
    bl remit
    b xb_ok
xb_dout:
    bl dinout
xb_ok:
    movs r0, #1
    pop {{r4, r5, r6, pc}}
xb_no:
    movs r0, #0
    pop {{r4, r5, r6, pc}}

xpoll:
    @ 0.10, from mxpoll and the screen command: the screen dump's next band, when there is room for it
    push {{r4, lr}}
    bl xget
    mov r4, r0
    ldrb r0, [r4, #{X_DN}]
    cbz r0, xq_out
    ldrb r0, [r4, #{X_DB}]
    bl xband
    cbz r0, xq_out
    ldrb r0, [r4, #{X_DB}]
    adds r0, #1
    strb r0, [r4, #{X_DB}]
    ldrb r0, [r4, #{X_DN}]
    subs r0, #1
    strb r0, [r4, #{X_DN}]
xq_out:
    pop {{r4, pc}}

usbrx:
    @ 0.6: in place of the bl of the stock USB MIDI parser (r0 its record, r1 the byte ring, r2 the write index, r3
    @ the read index): every byte it is about to take goes to mxbyte first (the main loop fills and drains this ring,
    @ so it holds still), then the stock parser takes them as before
    push {{r0, r1, r2, r3, r4, r5, r6, lr}}
    mov r4, r1
    mov r5, r2
    mov r6, r3
ur_l:
    cmp r6, r5
    beq ur_go
    ldrb r1, [r4, r6]
    movs r0, #0
    bl mxbyte
    adds r6, #1
    ubfx r6, r6, #0, #11
    b ur_l
ur_go:
    pop {{r0, r1, r2, r3}}
    bl #{USBPARSE:#x}
    pop {{r4, r5, r6, pc}}

dinrx:
    @ 0.6: in place of the bl of the stock 5-pin MIDI In parser (it runs until the UART ring is empty, while the UART
    @ interrupt may still add to it): after it, the bytes it took (read index before to after) go to mxbyte
    push {{r4, r5, r6, lr}}
    {lit('r4', DINRING)}
    ldr r4, [r4]
    ldr r5, [r4, #0x18]
    bl #{DINPARSE:#x}
    ldr r6, [r4, #0x18]
dr_l:
    cmp r5, r6
    beq dr_out
    ldr r0, [r4, #0x1c]
    ldrb r1, [r0, r5]
    movs r0, #1
    bl mxbyte
    adds r5, #1
    ubfx r5, r5, #0, #11
    b dr_l
dr_out:
    pop {{r4, r5, r6, pc}}

mxbyte:
    @ 0.6: (source 0 USB / 1 5-pin, byte), main loop. F0 starts a message; the next two must be 7D 43 or it is not
    @ ours and is ignored; F7 ends it and mxexec runs it. Another status byte drops it. More than PMAX bytes: the reply is
    @ a NAK (length) at its F7. Realtime bytes (F8..FF) pass through a message; with the transport flag on, FA and FB
    @ start the metronome and FC stops it
    push {{r4, r5, r6, r7, lr}}
    mov r7, r0
    mov r5, r1
    bl mxget
    mov r6, r0
    cmp r5, #0xf8
    blo mb_nrt
    ldrb r1, [r6, #4]
    tst r1, #4
    beq mb_out
    {lit('r1', PAGE)}
    ldrb r1, [r1]
    cbz r1, mb_tp
    cmp r1, #{MPAGE}
    bne mb_out
mb_tp:
    {lit('r1', METRO)}
    ldrb r1, [r1]
    cmp r5, #0xfc
    beq mb_stop
    cmp r5, #0xfa
    beq mb_start
    cmp r5, #0xfb
    bne mb_out
mb_start:
    cmp r1, #1
    beq mb_out
    bl #{METROSTART:#x}
    b mb_out
mb_stop:
    cmp r1, #1
    bne mb_out
    bl #{METROSTOP:#x}
    b mb_out
mb_nrt:
    movs r0, #{PSZ}
    mla r4, r7, r0, r6
    adds r4, #{MXP - MX}
    ldrb r0, [r4]
    cmp r5, #0xf0
    bne mb_nf0
    movs r1, #1
    strb r1, [r4]
    movs r1, #0
    strb r1, [r4, #1]
    b mb_out
mb_nf0:
    cbz r0, mb_out
    cmp r5, #0xf7
    beq mb_end
    tst r5, #0x80
    bne mb_abort
    cmp r0, #2
    beq mb_out
    ldrb r1, [r4, #1]
    cmp r1, #{PMAX}
    bhs mb_long
    adds r2, r4, #4
    strb r5, [r2, r1]
    adds r1, #1
    strb r1, [r4, #1]
    cmp r1, #1
    bne mb_n1
    cmp r5, #0x7d
    bne mb_abort
    b mb_out
mb_n1:
    cmp r1, #2
    bne mb_out
    cmp r5, #0x43
    bne mb_abort
    b mb_out
mb_long:
    movs r0, #2
    strb r0, [r4]
    b mb_out
mb_end:
    movs r1, #0
    strb r1, [r4]
    ldrb r1, [r4, #1]
    cmp r1, #2
    blo mb_out
    strb r7, [r6, #6]
    ldrh r2, [r6, #0x1a]
    adds r2, #1
    strh r2, [r6, #0x1a]
    cmp r0, #2
    beq mb_toolong
    cmp r1, #3
    blo mb_none
    mov r0, r4
    bl mxexec
    b mb_src
mb_none:
    movs r0, #0
    movs r1, #{ST_LEN}
    bl nakmsg
    b mb_src
mb_toolong:
    ldrb r0, [r4, #6]
    movs r1, #{ST_LEN}
    bl nakmsg
mb_src:
    movs r0, #0
    strb r0, [r6, #6]
    b mb_out
mb_abort:
    movs r1, #0
    strb r1, [r4]
mb_out:
    pop {{r4, r5, r6, r7, pc}}

    @ 0.10B: the field tables, 1-based: entry n at padtab + 4 + 12 x (n - 1), globtab + 4 + 8 x (n - 1)
    .align 2
padtab:
    .byte {', '.join(str(b) for b in PADTAB_BIN)}
    .align 2
globtab:
    .byte {', '.join(str(b) for b in GLOBTAB_BIN)}
mxexec:
    @ 0.6: runs the command in the record r0 (+1 its length, +4 7D 43 cmd args); every command gets a reply
    push {{r4, r5, r6, r7, r8, r9, r10, r11, lr}}
    mov r4, r0
    ldrb r5, [r4, #6]
    adds r6, r4, #7
    ldrb r7, [r4, #1]
    subs r7, #3
    ldrb r8, [r6]
    cmp r7, #0
    it eq
    moveq r8, #{QUERY}
    @ 0.10B: the handler from the table: xcmds the command bytes (0 ends it), dat_xtab the handlers in the same order
    adr r0, xcmds
    movs r1, #0
x_find:
    ldrb r2, [r0, r1]
    cbz r2, x_unk
    cmp r2, r5
    beq x_go
    adds r1, #1
    b x_find
x_go:
    tbh [pc, r1, lsl #1]
dat_xtab:
{XTAB}
xcmds:
    .byte {XCMDS}, 0
    .align 1
dat_xtab_end:
x_unk:
    movs r1, #{ST_UNKNOWN}
    b x_nak

x_hello:
    bl rackok
    movs r0, #{PROTO}
    bl rbyte
    movw r0, #{VER}
    bl r14
{vers}    b x_send

x_state:
    bl rackok
    {lit('r9', KITP)}
    ldr r9, [r9]
    movs r10, #0
    cmp r9, #0
    beq xs_nokit
    add.w r10, r9, #0x7000
xs_nokit:
    movs r0, #1
    bl evbyte
    movs r0, #0
    cmp r10, #0
    beq xs_nc
    ldrb.w r0, [r10, #0xec3]
xs_nc:
    bl rbyte
    movs r0, #2
    bl evbyte
    movs r0, #3
    bl evbyte
    movs r0, #4
    bl evbyte
    movs r0, #5
    bl evbyte
    movs r0, #6
    bl evval
    bl r14
    @ beats in the bar as hitbpm reads them
    bl nbeats
    bl rbyte
    movs r0, #7
    bl evbyte
    movs r0, #8
    bl evbyte
    {lit('r0', PSTATE)}
    ldrb r0, [r0]
    bl rbyte
    {lit('r0', PEDAL)}
    ldrb r0, [r0]
    bl r14
    @ loading: flag, the input, the file's percentage
    movs r11, #0
    cmp r9, #0
    beq xs_ld
    ldrb r0, [r9, #8]
    cmp r0, #2
    it eq
    moveq r11, #1
xs_ld:
    mov r0, r11
    bl rbyte
    movs r0, #0
    cmp r11, #0
    beq xs_li
    {lit('r0', PADP)}
    ldr r0, [r0]
    cbz r0, xs_li
    ldrb.w r0, [r0, #0x20c]
xs_li:
    bl rbyte
    movs r0, #0
    cmp r11, #0
    beq xs_lp
    {lit('r1', LDTOT)}
    ldr r1, [r1]
    cbz r1, xs_lp
    {lit('r0', LDDONE)}
    ldr r0, [r0]
    movs r2, #100
    muls r0, r0, r2
    {udiv('r0', 'r0', 'r1')}
    cmp r0, #100
    it hi
    movhi r0, #100
xs_lp:
    bl rbyte
    {lit('r0', CARDIN)}
    ldrb r0, [r0]
    bl rbyte
    bl kitcount
    subs r0, #10
    bl rbyte
    {lit('r0', PAGE)}
    ldrb r0, [r0]
    bl rbyte
    {lit('r11', SK)}
    ldrb r0, [r11]
    bl rbyte
    ldrb r0, [r11, #1]
    adds r0, #1
    bl rbyte
    {lit('r0', SECS)}
    ldr r0, [r0]
    bl r21
    bl mxget
    ldrb r0, [r0, #4]
    bl rbyte
    movs r0, #0
    cmp r10, #0
    beq xs_nm
    ldrb.w r0, [r10, #0xec4]
    bl kitname
xs_nm:
    bl rname
    @ the @LOCK kit's name while it is on its way or locked (SK states 1..4)
    movs r0, #0
    ldrb r1, [r11]
    subs r1, #1
    cmp r1, #4
    bhs xs_sk
    ldrb r0, [r11, #1]
    bl kitname
xs_sk:
    bl rname
    @ 0.8: the pan mirror, after the names
    movs r0, #9
    bl evbyte
    @ 0.11: the window, pulse off, accent off, drop-out, the settings row, the bar count; then free play's drift and
    @ the run's: the last bar's hits and its mean error in ms + 8192 (u14)
    bl trget
    add.w r9, r0, #{S_WIN}
    movs r10, #0
xs_m:
    ldrb.w r0, [r9, r10]
    bl rbyte
    add.w r10, r10, #1
    cmp.w r10, #6
    blo xs_m
    sub.w r9, r9, #{S_WIN - T_FR}
xs_d:
    ldrb.w r0, [r9, #5]
    bl rbyte
    ldrsh.w r0, [r9, #6]
    add.w r0, r0, #8192
    bl r14
    sub.w r9, r9, #{T_FR - T_DR}
    subs.w r10, r10, #3
    bhi xs_d
    @ 0.18: the velocity curve, last
    bl vcget
    bl rbyte
    b x_send

x_kits:
    cmp r7, #2
    bne xe_len1
    bl kitcount
    mov r10, r0
    cmp r8, #0
    beq xe_range2
    cmp r8, r10
    bhi xe_range2
    ldrb r9, [r6, #1]
    sub r0, r10, r8
    adds r0, #1
    cmp r9, r0
    it hi
    movhi r9, r0
    cmp r9, #16
    it hi
    movhi r9, #16
    bl rackok
    mov r0, r10
    bl rbyte
    mov r0, r8
    bl rbyte
    mov r0, r9
    bl rbyte
    bl rsend
xk_l:
    cmp r9, #0
    beq x_out
    mov r0, r5
    movs r1, #{ST_ITEM}
    bl rack
    mov r0, r8
    bl rbyte
    subs r0, r8, #1
    bl kitname
    mov r10, r0
    mov r0, r1
    bl rbyte
    mov r0, r10
    bl rname
    bl rsend
    adds r8, #1
    subs r9, #1
    b xk_l

x_kit:
    cmp r7, #1
    bne xe_len1
    cmp r8, #0
    beq xe_range2
    subs r0, r8, #1
    mov r9, r8
xk_sel:
    bl kitsel
    cmp r0, #{ST_OK}
    bne xk_nak
    b x_ack1
xk_nak:
    mov r1, r0
    b x_nak

    @ 0.10B: error exits within reach of the handlers around them
xe_len1:
    b x_len
xe_range2:
    b x_range
xe_busy3:
    b x_busy
xe_ack4:
    b x_ack1
x_kitstep:
    cmp r7, #0
    bne xe_len1
    {lit('r0', KITP)}
    ldr r0, [r0]
    cmp r0, #0
    beq xe_busy3
    add.w r0, r0, #0x7000
    ldrb.w r0, [r0, #0xec4]
    cmp r5, #{C_KITNEXT}
    beq xk_next
    cmp r0, #0
    beq xe_range2
    subs r0, #1
    b xk_go
xk_next:
    adds r0, #1
xk_go:
    adds r9, r0, #1
    b xk_sel

x_kitname:
    cmp r7, #0
    beq xe_len1
    cmp r7, #12
    bhi xe_len1
    bl kitcount
    mov r10, r0
    movs r9, #0
xn_l:
    cmp r9, r10
    bhs xn_none
    mov r0, r9
    bl kitname
    cbz r0, xn_next
    movs r2, #0
xn_c:
    ldrb r1, [r6, r2]
    sub r3, r1, #0x61
    cmp r3, #26
    it lo
    sublo r1, #0x20
    ldrb r3, [r0, r2]
    sub ip, r3, #0x61
    cmp ip, #26
    it lo
    sublo r3, #0x20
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
    adds r9, #1
    b xn_l
xn_none:
    movs r1, #{ST_NOTFOUND}
    b x_nak
xn_hit:
    mov r0, r9
    adds r9, #1
    b xk_sel

x_lock:
    bl lkget
    mov r10, r0
    ldrb r9, [r10]
    and r9, r9, #1
    cmp r8, #{QUERY}
    beq xe_ack4
    cmp r8, #1
    bhi xe_range2
    cmp r8, r9
    beq xe_ack4
    ldrb r0, [r10]
    eor r0, r0, #1
    strb r0, [r10]
    mov r9, r8
    movs r0, #1
    bl evval
    mov r2, r0
    mov r1, r9
    movs r0, #{LKTAG}
    bl log
    bl vsget
    ldrb r0, [r0, #4]
    cmp r0, #1
    beq xe_ack5
    {lit('r0', PAGE)}
    ldrb r0, [r0]
    cmp r0, #0
    bne xe_ack5
    bl #{KITLINE:#x}
    b x_ack1

x_metro:
    {lit('r0', METRO)}
    ldrb r0, [r0]
    cmp r0, #1
    ite eq
    moveq r9, #1
    movne r9, #0
    cmp r8, #{QUERY}
    beq xe_ack5
    cmp r8, #1
    bhi xe_range6
    {lit('r0', PAGE)}
    ldrb r0, [r0]
    cbz r0, xm_ok
    cmp r0, #{MPAGE}
    bne xe_busy7
xm_ok:
    cmp r8, r9
    beq xe_ack5
    mov r9, r8
    cmp r8, #1
    bne xm_stop
    bl #{METROSTART:#x}
    b x_ack1
xm_stop:
    bl #{METROSTOP:#x}
    b x_ack1

x_tempo:
    cbz r7, xt_rep
    cmp r7, #2
    bne xe_len8
    ldrb r0, [r6, #1]
    orr r0, r0, r8, lsl #7
    cmp r0, #{TMIN}
    blo xe_range6
    cmp r0, #{TMAX}
    bhi xe_range6
    bl settempo
xt_rep:
    bl rackok
    {lit('r0', TEMPO)}
    ldrh r0, [r0]
    b x_r14end

    @ 0.10B: error exits within reach of the handlers around them
xe_ack5:
    b x_ack1
xe_range6:
    b x_range
xe_busy7:
    b x_busy
xe_len8:
    b x_len
x_tstep:
    cmp r7, #1
    bne xe_len8
    cmp r8, #1
    bhi xe_range6
    {lit('r0', SCRQ)}
    ldrb r10, [r0]
    cmp r8, #1
    bne xts_dn
    bl #{TEMPOUP:#x}
    b xts_q
xts_dn:
    bl #{TEMPODN:#x}
xts_q:
    movs r0, #{MPAGE}
    mov r1, r10
    bl qfix
    bl vsget
    movs r1, #1
    strb r1, [r0, #7]
    b xt_rep

x_mpage:
    {lit('r0', PAGE)}
    ldrb r0, [r0]
    cmp r0, #0
    bne xe_busy7
    {lit('r0', 0x10002AA4)}
    ldrb r0, [r0]
    cmp r0, #0
    bne xe_busy7
    bl vsget
    movs r1, #1
    strb r1, [r0, #7]
    bl fbclear
    bl #{METROPAGE:#x}
    movs r9, #1
    b x_ack1

x_transport:
    movs r10, #4
xf_flag:
    @ a flag bit (r10) of MXF: query or set
    bl mxget
    mov r11, r0
    ldrb r0, [r11, #4]
    tst r0, r10
    ite ne
    movne r9, #1
    moveq r9, #0
    cmp r8, #{QUERY}
    beq xe_ack5
    cmp r8, #1
    bhi xe_range6
    mov r9, r8
    ldrb r0, [r11, #4]
    bic r0, r0, r10
    cmp r8, #0
    it ne
    orrne r0, r0, r10
    strb r0, [r11, #4]
    b x_ack1
x_stream:
    movs r10, #1
    b xf_flag
x_events:
    movs r10, #2
    b xf_flag

x_boost:
    @ 0.18: 0 off, 1 S+ (0.14 to 0.17 took 2, full level: now the velocity curve, global 23)
    {lit('r10', SBON)}
    ldrb r9, [r10]
    cmp r8, #{QUERY}
    beq xe_ack9
    cmp r8, #1
    bhi xe_range10
    cmp r8, r9
    beq xe_ack9
    mov r9, r8
    strb r8, [r10]
    bl sbsync
    bl vsget
    ldrb r0, [r0, #4]
    cmp r0, #1
    beq xe_ack9
    {lit('r0', PAGE)}
    ldrb r0, [r0]
    cbnz r0, xe_ack9
    bl #{SENSDRAW:#x}
    b x_ack1

x_tlist:
    @ 0.9: the lessons (read from the card when training is off): count, error; per lesson (7F) number, bad, name
    bl trget
    mov r10, r0
    ldrb r0, [r10, #{T_MODE}]
    cbnz r0, xtl_go
    bl trscan
xtl_go:
    bl rackok
    ldrb r9, [r10, #{T_N}]
    mov r0, r9
    bl rbyte
    ldrb r0, [r10, #{T_ERR}]
    bl rbyte
    bl rsend
    movs r8, #0
xtl_l:
    cmp r8, r9
    bhs x_out
    mov r0, r5
    movs r1, #{ST_ITEM}
    bl rack
    adds r0, r8, #1
    bl rbyte
    add.w r11, r10, #{T_LIST}
    add.w r11, r11, r8, lsl #5
    ldrb.w r0, [r11, #31]
    bl rbyte
    mov r0, r11
    movs r1, #16
    bl rnamen
    bl rsend
    adds r8, #1
    b xtl_l

    @ 0.10B: error exits within reach of the handlers around them
xe_ack9:
    b x_ack1
xe_range10:
    b x_range
x_tstart:
    @ 0.9: (lesson 1.., [the kind: 0 guided, 1 wait for me; 0.9A: 2 graduation, 3 free]) training on (if off), the
    @ lesson read and its run started
    cmp r7, #1
    blo x_len
    cmp r7, #2
    bhi x_len
    movs r9, #0
    cmp r7, #2
    bne xts_1
    ldrb r9, [r6, #1]
    cmp r9, #{K_FREE}
    bhi x_range
xts_1:
    bl trget
    mov r10, r0
    ldrb r0, [r10, #{T_MODE}]
    cbnz r0, xts_2
    bl trenter
xts_2:
    ldrb r0, [r10, #{T_N}]
    cmp r8, #0
    beq xts_nf
    cmp r8, r0
    bhi xts_nf
    subs r0, r8, #1
    strb r0, [r10, #{T_CUR}]
    bl trload
    cbnz r0, xts_bad
    mov r0, r9
    bl trstart
    mov r9, r8
    b x_ack1
xts_nf:
    movs r1, #{ST_NOTFOUND}
    b x_nak
    @ 0.10B: the exits, in the middle of the handlers so that their branches reach
xts_bad:
    movs r1, #{ST_BAD}
x_nak:
    mov r0, r5
    bl nakmsg
    b x_out
x_len:
    movs r1, #{ST_LEN}
    b x_nak
x_range:
    movs r1, #{ST_RANGE}
    b x_nak
x_busy:
    movs r1, #{ST_BUSY}
    b x_nak
x_ack1:
    @ an OK reply with one byte, r9
    bl rackok
    mov r0, r9
x_rbend:
    @ 0.10B: the handlers' shared ends: a last byte (x_rbend) or 14-bit value (x_r14end), then the reply is sent
    bl rbyte
    b x_send
x_r14end:
    bl r14
x_send:
    bl rsend
x_out:
    pop {{r4, r5, r6, r7, r8, r9, r10, r11, pc}}

x_tstop:
    @ 0.9: training off (the tempo and metronome back) -> 0
    bl trget
    ldrb r0, [r0, #{T_MODE}]
    cbz r0, xtp_0
    bl trexit
xtp_0:
    movs r9, #0
    b x_ack1

x_tstate:
    @ 0.9: mode, lesson, lessons, wait, error, its line u14, tempo u14, BPM start u14, goal u14, beats, steps a bar,
    @ bars, the step (127 none), the last bar's result (on time, expected), the totals u14 (bars, on time, early,
    @ late, wrong, expected), this bar's counters (on time, early, late, wrong), the lesson's name (16)
    bl trget
    mov r10, r0
    bl rackok
    ldrb r0, [r10, #{T_MODE}]
    bl rbyte
    ldrb r0, [r10, #{T_CUR}]
    adds r0, #1
    bl rbyte
    ldrb r0, [r10, #{T_N}]
    bl rbyte
    ldrb r0, [r10, #{T_WAIT}]
    bl rbyte
    ldrb r0, [r10, #{T_ERR}]
    bl rbyte
    ldrh r0, [r10, #{T_ELINE}]
    bl r14
    {lit('r0', TEMPO)}
    ldrh r0, [r0]
    bl r14
    ldrh.w r0, [r10, #{T_BPMLO}]
    bl r14
    ldrh.w r0, [r10, #{T_BPMHI}]
    bl r14
    ldrb.w r0, [r10, #{T_BEATS}]
    bl rbyte
    ldrb.w r0, [r10, #{T_GRID}]
    bl rbyte
    ldrb.w r0, [r10, #{T_NBARS}]
    bl rbyte
    movs r0, #127
    ldrb r1, [r10, #{T_LES}]
    cmp r1, #0xFF
    beq xst_p
    ldrsh.w r1, [r10, #{T_LASTP}]
    cmp r1, #0
    blt xst_p
    mov r0, r1
    bl tridx
xst_p:
    bl rbyte
    ldrb r0, [r10, #{T_RM}]
    bl rbyte
    ldrb r0, [r10, #{T_RE}]
    bl rbyte
    movs r8, #0
xst_t:
    add.w r0, r10, #{T_TOT}
    ldrh r0, [r0, r8]
    bl r14
    adds r8, #2
    cmp r8, #12
    blo xst_t
    movs r8, #0
xst_b:
    add.w r0, r10, r8
    ldrb r0, [r0, #{T_BM}]
    bl rbyte
    adds r8, #1
    cmp r8, #4
    blo xst_b
    add.w r0, r10, #{T_NAME}
    movs r1, #16
    bl rnamen
    @ 0.9A: graduation passed, passing bars in a row, low bars in a row, the hits the scorer took u14
    ldrb.w r0, [r10, #{T_PASS}]
    bl rbyte
    ldrb.w r0, [r10, #{T_STRK}]
    bl rbyte
    ldrb.w r0, [r10, #{T_LOW}]
    bl rbyte
    ldrh.w r0, [r10, #{T_NHIT}]
    b x_r14end

x_mirror:
    @ 0.8: the pan mirror, as the short Left+Right press switches it
    bl pmon
    mov r9, r0
    cmp r8, #{QUERY}
    beq xe_ack11
    cmp r8, #1
    bhi xe_range12
    cmp r8, r9
    beq xe_ack11
    mov r9, r8
    movs r0, #1
    bl pmswitch
    b x_ack1

x_grid:
    bl vsget
    mov r10, r0
    ldrb r9, [r10, #4]
    cmp r9, #1
    ite eq
    moveq r9, #1
    movne r9, #0
    cmp r8, #{QUERY}
    beq xe_ack11
    cmp r8, #1
    bhi xe_range12
    cmp r8, r9
    beq xe_ack11
    mov r9, r8
    movs r0, #1
    cmp r8, #0
    beq xg_off
    strb r0, [r10, #4]
    strb r0, [r10, #7]
    b x_ack1
xg_off:
    strb r0, [r10, #6]
    movs r0, #0
    strb r0, [r10, #4]
    b x_ack1

    @ 0.10B: error exits within reach of the handlers around them
xe_ack11:
    b x_ack1
xe_range12:
    b x_range
xe_len13:
    b x_len
xe_busy14:
    b x_busy
x_getpad:
    cmp r7, #1
    bne xe_len13
    cmp r8, #0
    beq xe_range12
    cmp r8, #{NIN}
    bhi xe_range12
    {lit('r0', KITP)}
    ldr r0, [r0]
    cmp r0, #0
    beq xe_busy14
    ldr r0, [r0]
    cmp r0, #0
    beq xe_busy14
    sub r9, r8, #1
    bl rackok
    mov r0, r8
    bl rbyte
    movs r10, #1
xg_l:
    mov r0, r9
    mov r1, r10
    bl padrd
    cmp r10, #1
    it eq
    addeq r0, #64
    cmp r10, #4
    it eq
    addeq r0, #64
    bl rbyte
    adds r10, #1
    cmp r10, #13
    blo xg_l
    @ the sample's location: 1 card, 0 built-in (the record's + 0x0D)
    {lit('r0', KITP)}
    ldr r0, [r0]
    ldr r0, [r0]
    adds r0, #0x12
    rsb r1, r9, r9, lsl #3
    add.w r0, r0, r1, lsl #1
    ldrb r0, [r0, #0xd]
    b x_rbend

x_setpad:
    cmp r7, #3
    bne xe_len13
    cmp r8, #0
    beq xe_range12
    cmp r8, #{NIN}
    bhi xe_range12
    sub r9, r8, #1
    ldrb r10, [r6, #1]
    ldrb r11, [r6, #2]
    cmp r10, #0
    beq xe_range12
    cmp r10, #12
    bhi xe_range12
    {lit('r0', PAGE)}
    ldrb r0, [r0]
    cmp r0, #0
    bne xe_busy14
    bl kloading
    cmp r0, #0
    bne xe_busy14
    {lit('r0', KITP)}
    ldr r0, [r0]
    cmp r0, #0
    beq xe_busy14
    ldr r1, [r0]
    cmp r1, #0
    beq xe_busy15
    cmp r10, #9
    bhs xp_vel
    adr.w r2, padtab - 8
    movs r3, #12
    mla r2, r10, r3, r2
    ldrb r3, [r2, #11]
    cmp r3, #0
    it ne
    subne r11, r11, #64
    ldrsb r3, [r2, #9]
    cmp r11, r3
    blt xe_range16
    ldrsb r3, [r2, #10]
    cmp r11, r3
    bgt xe_range16
    mov r0, r9
    mov r1, r10
    mov r2, r11
    bl padstep
    cmp r0, r11
    bne xe_busy15
    b xp_rep
xp_vel:
    @ velocity ranges: card samples only, each layer's min not above its max
    adds r1, #0x12
    rsb r2, r9, r9, lsl #3
    add.w r1, r1, r2, lsl #1
    ldrb r1, [r1, #0xd]
    cmp r1, #1
    bne xp_unsup
    ldr r0, [r0, #4]
    cbz r0, xp_unsup
    cmp r11, #127
    bhi xe_range16
    adds r0, #0x26
    add.w r0, r0, r9, lsl #2
    sub r1, r10, #9
    and r2, r1, #2
    tst r1, #1
    bne xp_max
    ldrb r3, [r0, r2]
    adds r3, r2, #1
    ldrb r3, [r0, r3]
    cmp r11, r3
    bhi xe_range16
    b xp_wr
xp_max:
    ldrb r3, [r0, r2]
    cmp r11, r3
    blo xe_range16
xp_wr:
    strb r11, [r0, r1]
xp_rep:
    bl rackok
    mov r0, r8
    bl rbyte
    mov r0, r10
    bl rbyte
    mov r0, r9
    mov r1, r10
    bl padrd
    cmp r10, #1
    it eq
    addeq r0, #64
    cmp r10, #4
    it eq
    addeq r0, #64
    b x_rbend
xp_unsup:
    movs r1, #{ST_UNSUP}
    b x_nak

    @ 0.10B: error exits within reach of the handlers around them
xe_busy15:
    b x_busy
xe_range16:
    b x_range
xe_len17:
    b x_len
x_getglob:
    bl rackok
    movs r0, #{NGLOB}
    bl rbyte
    movs r9, #1
xgg_l:
    mov r0, r9
    bl globrd
    bl r14
    adds r9, #1
    cmp r9, #{NGLOB + 1}
    blo xgg_l
    b x_send

x_setglob:
    cmp r7, #3
    bne xe_len17
    cmp r8, #0
    beq xe_range16
    cmp r8, #{NGLOB}
    bhi xe_range16
    ldrb r1, [r6, #1]
    ldrb r0, [r6, #2]
    orr r1, r0, r1, lsl #7
    mov r0, r8
    bl globset
    cmp r0, #{ST_OK}
    bne xk_nak
    bl rackok
    mov r0, r8
    bl rbyte
    mov r0, r8
    bl globrd
    b x_r14end

x_save:
    cmp r7, #1
    bne xe_len17
    cmp r8, #1
    bne xsv_no
    {lit('r0', PAGE)}
    ldrb r0, [r0]
    cmp r0, #0
    bne xe_busy15
    bl kloading
    cmp r0, #0
    bne xe_busy15
    bl #{GSAVE:#x}
    movs r9, #1
    b x_ack1
xsv_no:
    movs r1, #{ST_UNSUP}
    b x_nak

x_metrics:
    bl mxget
    mov r10, r0
    bl rackok
    ldrh r0, [r10, #0x18]
    bl r21
    ldr r0, [r10, #0x14]
    lsrs r0, r0, #1
    bl r21
    ldrh r0, [r10, #0x1a]
    bl r21
    ldrh r0, [r10, #0x1c]
    bl r21
    bl lsget
    ldrb r0, [r0, #9]
    bl r14
    ldrb r0, [r10, #7]
    bl r14
    ldrh r0, [r10, #0x1e]
    bl r14
    bl rsend
    movs r9, #0
    add.w r11, r10, #{MXMET - MX}
xmt_l:
    mov r0, r5
    movs r1, #{ST_ITEM}
    bl rack
    adds r0, r9, #1
    bl rbyte
    ldrh r0, [r11]
    bl r21
    ldr r0, [r11, #8]
    bl r28
    ldrb r0, [r11, #6]
    bl rbyte
    ldrh r0, [r11, #2]
    bl r21
    ldrh r0, [r11, #4]
    bl r21
    ldr r0, [r11, #12]
    bl r28
    bl rsend
    adds r11, #16
    adds r9, #1
    cmp r9, #{NIN}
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
    movs r3, #{NIN * 16}
xmr_l:
    subs r3, #4
    str r1, [r2, r3]
    bne xmr_l
    movs r0, #{TIMER1}
    bl #{IRQON:#x}
    movs r9, #1
    b x_ack1

x_keys:
    @ 0.10: [keys 0..15 (bit 0 Up, 1 Down, 2 Right, 3 Left) [ms u14]] -> the keys injected, ms until they are
    @ released (0: held until 70 00). The keys are OR'ed into what the key scanner reads, as if held
    bl xget
    mov r10, r0
    cbz r7, xj_q
    cmp r7, #1
    beq xj_1
    cmp r7, #3
    bne xe_len18
xj_1:
    cmp r8, #16
    bhs xe_range19
    movs r9, #0
    cmp r7, #3
    bne xj_set
    ldrb r0, [r6, #1]
    ldrb r1, [r6, #2]
    orr r9, r1, r0, lsl #7
xj_set:
    strb r8, [r10, #{X_INJ}]
    movs r0, #0
    strb r0, [r10, #{X_DLON}]
    cmp r9, #0
    beq xj_q
    cmp r8, #0
    beq xj_q
    bl now
    add.w r0, r0, r9, lsl #1
    str r0, [r10, #{X_DL}]
    movs r0, #1
    strb r0, [r10, #{X_DLON}]
xj_q:
    bl rackok
    ldrb r0, [r10, #{X_INJ}]
    bl rbyte
    movs r9, #0
    ldrb r0, [r10, #{X_DLON}]
    cbz r0, xj_r
    bl now
    ldr r1, [r10, #{X_DL}]
    subs r0, r1, r0
    cmp r0, #0
    ble xj_r
    lsrs r9, r0, #1
xj_r:
    mov r0, r9
    b x_r14end

    @ 0.10B: error exits within reach of the handlers around them
xe_len18:
    b x_len
xe_range19:
    b x_range
xe_busy20:
    b x_busy
x_hit:
    @ 0.10: (location 1..17, velocity 1..127): a hit as the trigger scan delivers one, to the page's input handler
    @ (INHAND) with timer 1 held off, and velhook giving it this velocity -> location, velocity, the input the
    @ handler took + 1 (PADP + 0x20C), 1 if the velocity stage ran. The event as 0x283A4 builds it: byte 0 the input
    @ (1..12), 0x0C with the pedal state 0..2 at +0x19 (13..15, the hi-hat open, half, closed), 0x0F (16 the pedal
    @ chick, 17 the splash: SPLASH set for the call, then as it was); +0x12 the raw reading. No handler: busy
    cmp r7, #2
    bne xe_len18
    sub r9, r8, #1
    cmp r9, #{NIN}
    bhs xe_range19
    ldrb r10, [r6, #1]
    sub r0, r10, #1
    cmp r0, #127
    bhs xe_range19
    {lit('r0', INHAND)}
    ldr r11, [r0]
    cmp r11, #0
    beq xe_busy20
    bl xget
    mov r4, r0
    add.w r6, r4, #{X_EV}
    mov r3, r9
    movs r2, #0
    movs r7, #0
    cmp r9, #12
    blo xh_ev
    movs r3, #0x0C
    sub r2, r9, #12
    cmp r9, #15
    blo xh_ev
    movs r3, #0x0F
    movs r2, #0
    sub r7, r9, #15
xh_ev:
    strb r3, [r6]
    strb r10, [r6, #0x12]
    strb r2, [r6, #0x19]
    movs r0, #{TIMER1}
    bl #{IRQOFF:#x}
    {lit('r8', SPLASH)}
    ldrb r0, [r8]
    strb r7, [r8]
    mov r7, r0
    strb r10, [r4, #{X_OVR}]
    mov r0, r6
    blx r11
    strb r7, [r8]
    ldrb r10, [r4, #{X_OVR}]
    movs r0, #0
    strb r0, [r4, #{X_OVR}]
    {lit('r0', PADP)}
    ldr r0, [r0]
    ldrb.w r11, [r0, #0x20c]
    movs r0, #{TIMER1}
    bl #{IRQON:#x}
    bl rackok
    add.w r0, r9, #1
    bl rbyte
    mov r0, r10
    bl rbyte
    add.w r0, r11, #1
    bl rbyte
    lsrs r0, r10, #7
    b x_rbend

    @ 0.10B: error exits within reach of the handlers around them
xe_range21:
    b x_range
x_screen:
    @ 0.10: [band 0..14] -> that band of the framebuffer, else all 15 in turn, each its own reply (xband): the first
    @ now if there is room, the rest from mxpoll. A new request replaces one still running
    cmp r7, #1
    bhi xe_len18
    movs r9, #0
    movs r10, #15
    cmp r8, #{QUERY}
    beq xsc_go
    cmp r8, #15
    bhs xe_range21
    mov r9, r8
    movs r10, #1
xsc_go:
    @ 0.10A: the bands go out from a copy taken now, with the frame counter of now, so they are one picture
    bl xget
    ldrh r1, [r0, #{X_FRAME}]
    strh r1, [r0, #{X_SFR}]
    {lit('r1', FB)}
    {lit('r2', XSNAP)}
    movw r3, #3600
xsc_cp:
    subs r3, #4
    ldr r12, [r1, r3]
    str r12, [r2, r3]
    bne xsc_cp
    strb r9, [r0, #{X_DB}]
    strb r10, [r0, #{X_DN}]
    {lit('r1', MXSRC)}
    ldrb r1, [r1]
    strb r1, [r0, #{X_DSRC}]
    bl xpoll
    b x_out
"""

FONT_ASM = '\n'.join('    .byte ' + ', '.join(f'{b:#04x}' for b in FONT[i:i + 20]) for i in range(0, len(FONT), 20))

def tr_asm():
    """The 0.9 training code (docs/firmware.md, 0.9)."""
    labels = ''.join(f'{lab}:\n    .byte {", ".join(str(b) for b in s.encode() + bytes(1))}\n' for lab, s in TRSTR)
    return f"""
trget:
    @ 0.9: r0 = TR; a state without TRMAGIC (power-on garbage, or the banner's clear) is cleared: training off,
    @ no lesson, no press. Only r0 changes
    push {{r1, r2, lr}}
    {mov32('r0', TR)}
    ldr r1, [r0]
    {mov32('r2', TRMAGIC)}
    cmp r1, r2
    beq t9g_out
    str r2, [r0]
    movs r1, #0
    movs r2, #4
t9g_z:
    str r1, [r0, r2]
    adds r2, #4
    cmp r2, #{TRCLR}
    it eq
    moveq r2, #{T_DR}
    cmp r2, #{TRCLR11}
    blo t9g_z
    movs r1, #0xFF
    strb r1, [r0, #{T_LES}]
    @ 0.13: the beat pulse and the louder 1 off at power-on (their off flags set), as the drop-out. 0.16: the window
    @ GENTLE (0.11 to 0.15: EASY)
    movs r1, #1
    strb.w r1, [r0, #{S_NOPULSE}]
    strb.w r1, [r0, #{S_NOACC}]
    movs r1, #{W_GENTLE}
    strb.w r1, [r0, #{S_WIN}]
t9g_out:
    pop {{r1, r2, pc}}

trpoll:
    @ 0.9: once a vloop pass. Left + Down physically down (KEYS bits 3 and 1), after they were seen not both down:
    @ a press begins (now() in T_TPRESS); held LKLONG ticks, training starts or stops, once per press
    push {{r4, lr}}
    bl trget
    mov r4, r0
    ldrb r1, [r4, #{T_HOLD}]
    {mov32('r2', KEYS)}
    ldrb r2, [r2]
    and r2, r2, #0x0A
    cmp r2, #0x0A
    beq t9p_both
    movs r1, #1
    strb r1, [r4, #{T_HOLD}]
    b t9p_out
t9p_both:
    tst r1, #1
    beq t9p_out
    tst r1, #2
    bne t9p_held
    orr r1, r1, #2
    strb r1, [r4, #{T_HOLD}]
    bl now
    str r0, [r4, #{T_TPRESS}]
    b t9p_out
t9p_held:
    tst r1, #4
    bne t9p_out
    bl now
    ldr r1, [r4, #{T_TPRESS}]
    subs r0, r0, r1
    movw r1, #{LKLONG}
    cmp r0, r1
    blo t9p_out
    ldrb r1, [r4, #{T_HOLD}]
    orr r1, r1, #4
    strb r1, [r4, #{T_HOLD}]
    ldrb r0, [r4, #{T_MODE}]
    cbz r0, t9p_in
    bl trexit
    b t9p_out
t9p_in:
    bl trenter
t9p_out:
    pop {{r4, pc}}

trview:
    @ 0.9: the play view on, redrawn, and the latch set so the keys still held do nothing until they are let go
    push {{lr}}
    bl vsget
    movs r1, #1
    strb r1, [r0, #4]
    strb r1, [r0, #5]
    strb r1, [r0, #7]
    pop {{pc}}

trmet:
    @ 0.9: (0 / 1) the metronome off or on, through its page's SWITCH routines, when it is not already
    push {{r4, lr}}
    mov r4, r0
    {mov32('r0', METRO)}
    ldrb r0, [r0]
    cmp r0, #1
    ite eq
    moveq r0, #1
    movne r0, #0
    cmp r0, r4
    beq t9m_out
    cbz r4, t9m_stop
    bl #{METROSTART:#x}
    b t9m_out
t9m_stop:
    bl #{METROSTOP:#x}
t9m_out:
    pop {{r4, pc}}

trenter:
    @ 0.9: training starts: the metronome and tempo kept to put back, the lesson list read, the list screen
    push {{r4, lr}}
    bl trget
    mov r4, r0
    {mov32('r0', METRO)}
    ldrb r0, [r0]
    cmp r0, #1
    ite eq
    moveq r0, #1
    movne r0, #0
    strb r0, [r4, #{T_SMET}]
    {mov32('r0', TEMPO)}
    ldrh r0, [r0]
    strh r0, [r4, #{T_STEMPO}]
    movs r0, #1
    strb r0, [r4, #{T_MODE}]
    @ 0.9A: its fields after the list (not in the cleared state) from zero (0.11: up to its own, which stay)
    add.w r1, r4, #{T_STRK}
    movs r0, #0
    movs r2, #{(T_DR - T_STRK) // 4}
t9e_z:
    str r0, [r1], #4
    subs r2, #1
    bne t9e_z
    bl trscan
    ldrb r0, [r4, #{T_CUR}]
    ldrb r1, [r4, #{T_N}]
    cmp r0, r1
    itt hs
    movhs r0, #0
    strbhs r0, [r4, #{T_CUR}]
    bl trview
    ldrb r2, [r4, #{T_N}]
    movs r1, #1
    movs r0, #{TRTAG}
    bl log
    pop {{r4, pc}}

trexit:
    @ 0.9: training stops: guide off, the tempo and the metronome as they were before, the normal play view
    @ (0.9A: the demo's notes off)
    push {{r4, lr}}
    bl troff
    bl trget
    mov r4, r0
    movs r0, #0
    strb r0, [r4, #{T_MODE}]
    str r0, [r4, #{T_GUIDE}]
    str r0, [r4, #{T_GUIDE + 4}]
    strb r0, [r4, #{T_FM}]
    strb r0, [r4, #{T_HQ}]
    ldrh r0, [r4, #{T_STEMPO}]
    bl settempo
    ldrb r0, [r4, #{T_SMET}]
    bl trmet
    bl trview
    movs r2, #0
    movs r1, #2
    movs r0, #{TRTAG}
    bl log
    pop {{r4, pc}}

trkey:
    @ 0.9: from vkey (r1 type, r2 key, r3 key held; r1..r3 kept) -> r0 1: the event is ours, swallow it. On the list,
    @ demo and mode screens every event is ours and a click (or repeat) acts; while a lesson runs only Left + Down
    @ (no grid toggle during training)
    push {{r1, r2, r3, r4, r5, lr}}
    bl trget
    mov r4, r0
    ldrb r5, [r4, #{T_MODE}]
    movs r0, #0
    cmp r5, #0
    beq t9k_out
    cmp r5, #4
    bne t9k_ui
    cmp r2, #{K_DOWN}
    bne t9k_out
    cmp r3, #{K_LEFT}
    bne t9k_out
    b t9k_sw
t9k_ui:
    cmp r1, #1
    bne t9k_sw
    cmp r5, #{MSET}
    beq t9k_set
    cmp r5, #1
    bne t9k_m2
    ldrb r0, [r4, #{T_CUR}]
    cbnz r2, t9k_l1
    cmp r0, #0
    beq t9k_sw
    subs r0, #1
    b t9k_lset
t9k_l1:
    cmp r2, #{K_DOWN}
    bne t9k_l2
    adds r0, #1
    ldrb r1, [r4, #{T_N}]
    cmp r0, r1
    bhs t9k_sw
t9k_lset:
    strb r0, [r4, #{T_CUR}]
    movs r0, #0
    strb r0, [r4, #{T_ERR}]
    b t9k_sw
t9k_l2:
    cmp r2, #{K_RIGHT}
    bne t9k_sw
    bl trpick
    b t9k_sw
t9k_m2:
    @ 0.9A: the mode screen (2 while the demo plays, 3): Left back to the list (the demo stops, the metronome as it
    @ was), Up / Down the entry, Right starts it (DEMO: the demo again)
    cmp r2, #{K_LEFT}
    bne t9k_m2r
    bl troff
    movs r0, #1
    strb r0, [r4, #{T_MODE}]
    ldrb r0, [r4, #{T_SMET}]
    bl trmet
    b t9k_sw
t9k_m2r:
    ldrb r0, [r4, #{T_MCUR}]
    cmp r2, #{K_RIGHT}
    bne t9k_m3u
    cmp r0, #{MDEMO}
    beq t9k_dm
    @ 0.17: NOTES: the next value (as written, 1/4, 1/8, 1/16, as written), the demo again in it (trdemo, trnotes)
    cmp r0, #{MNOTES}
    bne t9k_nh
    ldrb.w r0, [r4, #{S_NOTES}]
    adds r0, #1
    and r0, r0, #3
    strb.w r0, [r4, #{S_NOTES}]
    b t9k_dm
t9k_nh:
    @ 0.11: METRONOME HELP: the settings screen (the demo stops, the metronome stays off)
    cmp r0, #{MHELP}
    bne t9k_st
    bl troff
    movs r0, #{MSET}
    strb r0, [r4, #{T_MODE}]
    b t9k_sw
t9k_dm:
    bl trdemo
    b t9k_sw
t9k_st:
    bl trstart
    b t9k_sw
t9k_m3u:
    cbnz r2, t9k_m3d
    cmp r0, #0
    beq t9k_sw
    subs r0, #1
    b t9k_mset
t9k_m3d:
    cmp r2, #{K_DOWN}
    bne t9k_sw
    cmp r0, #{MNOTES}
    bhs t9k_sw
    adds r0, #1
t9k_mset:
    strb r0, [r4, #{T_MCUR}]
t9k_sw:
    movs r0, #1
t9k_out:
    pop {{r1, r2, r3, r4, r5, pc}}
t9k_set:
    @ 0.11: the settings screen: Up / Down the row (S_CUR), Right its next value (the window EASY, NORMAL, TIGHT;
    @ the others off and on), Left back to the mode screen. 0.16: the window cycles 0..3, so GENTLE (3) to EASY
    add.w r3, r4, #{S_WIN}
    ldrb r0, [r3, #{S_CUR - S_WIN}]
    cmp r2, #{K_LEFT}
    beq t9k_sbk
    cbnz r2, t9k_s1
    cmp r0, #0
    beq t9k_sw
    subs r0, #1
    b t9k_scur
t9k_s1:
    cmp r2, #{K_DOWN}
    bne t9k_s2
    cmp r0, #3
    bhs t9k_sw
    adds r0, #1
t9k_scur:
    strb r0, [r3, #{S_CUR - S_WIN}]
    b t9k_sw
t9k_s2:
    cmp r2, #{K_RIGHT}
    bne t9k_sw
    ldrb r1, [r3, r0]
    adds r1, #1
    cmp r0, #0
    ite eq
    moveq r2, #{len(WINS)}
    movne r2, #2
    cmp r1, r2
    it hs
    movhs r1, #0
    strb r1, [r3, r0]
    b t9k_sw
t9k_sbk:
    movs r0, #3
    strb r0, [r4, #{T_MODE}]
    b t9k_sw

trpick:
    @ 0.9: Right on the list: the lesson is read; good, the mode screen and its demo (0.9A), else its error shows
    push {{r4, lr}}
    bl trget
    mov r4, r0
    ldrb r0, [r4, #{T_CUR}]
    ldrb r1, [r4, #{T_N}]
    cmp r0, r1
    bhs t9pk_out
    bl trload
    cbnz r0, t9pk_err
    bl trdemo
    ldrb r2, [r4, #{T_CUR}]
    adds r2, #1
    movs r1, #3
    b t9pk_log
t9pk_err:
    ldrh r2, [r4, #{T_ELINE}]
    orr r2, r0, r2, lsl #8
    movs r1, #6
t9pk_log:
    movs r0, #{TRTAG}
    bl log
t9pk_out:
    pop {{r4, pc}}

trdemo:
    @ 0.9A: the demo from its first step, on the mode screen (2): the demo's notes off, the metronome off, its own
    @ clock from now (trtick)
    push {{r4, lr}}
    bl troff
    bl trnotes
    bl trget
    mov r4, r0
    movs r0, #0
    bl trmet
    bl now
    str r0, [r4, #{T_CLK}]
    movw r0, #0x8000
    strh r0, [r4, #{T_LASTP}]
    movs r0, #2
    strb r0, [r4, #{T_MODE}]
    pop {{r4, pc}}

trstart:
    @ 0.9: (the kind: 0 guided, 1 wait for me; 0.9A: 2 graduation, 3 free) the run of the lesson read: the grid with
    @ the target mark, the guide, the counters
    push {{r4, lr}}
    mov r4, r0
    bl troff
    mov r1, r4
    bl trget
    mov r4, r0
    strb r1, [r4, #{T_WAIT}]
    movs r0, #4
    strb r0, [r4, #{T_MODE}]
    bl trgo
    ldrb r2, [r4, #{T_CUR}]
    adds r2, #1
    ldrb r0, [r4, #{T_WAIT}]
    orr r2, r2, r0, lsl #8
    movs r1, #4
    movs r0, #{TRTAG}
    bl log
    pop {{r4, pc}}

trgo:
    @ 0.9: the lesson's start tempo, the metronome on, the clock and counters from the start. 0.17: the steps as
    @ NOTES has them (trnotes)
    push {{r4, lr}}
    bl trnotes
    bl trget
    mov r4, r0
    ldrh.w r0, [r4, #{T_BPMLO}]
    bl settempo
    movs r0, #1
    bl trmet
    {mov32('r0', VS2 + 56)}
    ldr r0, [r0]
    str r0, [r4, #{T_CLK}]
    movw r0, #0x8000
    strh r0, [r4, #{T_BEAT}]
    strh r0, [r4, #{T_LASTP}]
    movs r0, #0
    str r0, [r4, #{T_BM}]
    str r0, [r4, #{T_TOT}]
    str r0, [r4, #{T_TOT + 4}]
    str r0, [r4, #{T_TOT + 8}]
    strb r0, [r4, #{T_RE}]
    strb r0, [r4, #{T_FM}]
    strh r0, [r4, #{T_WMASK}]
    str r0, [r4, #{T_GUIDE}]
    str r0, [r4, #{T_GUIDE + 4}]
    strb.w r0, [r4, #{T_PASS}]
    str.w r0, [r4, #{T_STRK}]
    str.w r0, [r4, #{T_FVT}]
    str.w r0, [r4, #{T_FVN}]
    str.w r0, [r4, #{T_FVN + 4}]
    str.w r0, [r4, #{T_FVN + 8}]
    add.w r1, r4, #{T_DR}
    str r0, [r1]
    str r0, [r1, #4]
    movs r0, #255
    strb r0, [r4, #{T_WPOS}]
    @ 0.11: the bar count from the next bar (the count-in's bar is 0, the lesson's first 1)
    strb.w r0, [r4, #{T_BAR}]
    ldrb r0, [r4, #{T_HW}]
    strb r0, [r4, #{T_HR}]
    pop {{r4, pc}}

trnotes:
    @ 0.17: the lesson's steps as the NOTES setting (S_NOTES) has them: as written (0) its GRID (W_GRID) a bar; 1/4,
    @ 1/8, 1/16 (1..3) 1, 2, 4 steps a beat, so beats << (n - 1) a bar. T_GRID and T_SPB from that; T_NBARS the bars
    @ until the lesson and the bar line start together again: T_NSTEPS / gcd(T_NSTEPS, T_GRID) (as written: the
    @ lesson's bars). Nothing without a lesson. r0..r3 change
    push {{r4, lr}}
    bl trget
    mov r4, r0
    ldrb.w r0, [r4, #{T_NSTEPS}]
    cbz r0, t9q_out
    ldrb.w r1, [r4, #{W_GRID}]
    ldrb.w r2, [r4, #{T_BEATS}]
    ldrb.w r3, [r4, #{S_NOTES}]
    cbz r3, t9n_g
    subs r3, #1
    lsl.w r1, r2, r3
t9n_g:
    strb.w r1, [r4, #{T_GRID}]
    {udiv('r3', 'r1', 'r2')}
    strb.w r3, [r4, #{T_SPB}]
    mov r3, r0
t9n_gcd:
    {udiv('r2', 'r3', 'r1')}
    mls r2, r2, r1, r3
    mov r3, r1
    movs r1, r2
    bne t9n_gcd
    {udiv('r0', 'r0', 'r3')}
    strb.w r0, [r4, #{T_NBARS}]
t9q_out:
    pop {{r4, pc}}

trexp:
    @ 0.17: (bar, 0-based) -> r0 the notes it expects: the roles with a note on each of its T_GRID steps, the lesson
    @ looped (tridx). 0.9 to 0.16 counted them at load into T_BEXP, which a bar of another length cannot use.
    @ r1..r3 change
    push {{r4, r5, r6, r7, lr}}
    {mov32('r4', TR)}
    ldrb.w r5, [r4, #{T_GRID}]
    mul r6, r0, r5
    add r5, r6
    movs r7, #0
t9x_l:
    mov r0, r6
    bl tridx
    bl trmsk
t9x_c:
    lsrs r0, r0, #1
    adc r7, r7, #0
    bne t9x_c
    adds r6, #1
    cmp r6, r5
    blo t9x_l
    mov r0, r7
    pop {{r4, r5, r6, r7, pc}}

trhit:
    @ 0.9: from velhook in the timer 1 interrupt (input, velocity): while a lesson runs, the hit and its time go into
    @ the ring trtick reads (8 entries; a full ring drops it)
    push {{r4, r5, lr}}
    mov r5, r0
    {mov32('r4', TR)}
    ldr r0, [r4]
    {mov32('r1', TRMAGIC)}
    cmp r0, r1
    bne t9h_out
    ldrb r0, [r4, #{T_MODE}]
    cmp r0, #4
    bne t9h_out
    bl now
    ldrb r2, [r4, #{T_HW}]
    add.w r3, r4, #{T_HITS}
    add.w r3, r3, r2, lsl #3
    str r0, [r3]
    strb r5, [r3, #4]
    adds r2, #1
    and r2, r2, #7
    ldrb r1, [r4, #{T_HR}]
    cmp r2, r1
    beq t9h_out
    strb r2, [r4, #{T_HW}]
t9h_out:
    pop {{r4, r5, pc}}

tridx:
    @ 0.9: (step, 0 or more) -> r0 the step in the lesson (mod its steps). r1, r2 change
    {mov32('r1', TR)}
    ldrb.w r1, [r1, #{T_NSTEPS}]
    {udiv('r2', 'r0', 'r1')}
    mls r0, r2, r1, r0
    bx lr

trmsk:
    @ 0.9: (step in the lesson) -> r0 the roles with a note there (bit = role), r1 the HH cell. r2, r3 kept
    push {{r2, r3, r4, lr}}
    {mov32('r4', TR + T_CELLS)}
    add r4, r0
    movs r0, #0
    movs r3, #0
t9mk_l:
    ldrb r1, [r4]
    cbz r1, t9mk_n
    movs r1, #1
    lsls r1, r3
    orrs r0, r1
t9mk_n:
    adds r4, #{MAXS}
    adds r3, #1
    cmp r3, #{MAXR}
    blo t9mk_l
    sub.w r4, r4, #{(MAXR - 7) * MAXS}
    ldrb r1, [r4]
    pop {{r2, r3, r4, pc}}

trfmap:
    @ 0.9: (roles) -> r0 the strips they flash: bit 0 Ext1 (E1A, E1B), bit 1 Ext2, bit 2 Kick (KP). r1 changes
    lsrs r0, r0, #8
    orr r1, r0, r0, lsr #1
    and r1, r1, #1
    ubfx r0, r0, #1, #3
    and r0, r0, #6
    orrs r0, r1
    bx lr

trguide:
    @ 0.9: (roles, HH cell) the guide level for the pads among the roles, 0 for the others; the hi-hat state the tile
    @ shows (T_HQ = pedal state + 1) for a cell marked so; open and half-open pulse pad 8's guide
    push {{r4, r5, r6, lr}}
    mov r5, r0
    mov r6, r1
    bl trget
    mov r4, r0
    movs r3, #0
t9gd_l:
    lsr.w r0, r5, r3
    ands r0, r0, #1
    it ne
    movne r0, #{GUIDE}
    adds r1, r4, r3
    strb.w r0, [r1, #{T_GUIDE}]
    adds r3, #1
    cmp r3, #8
    blo t9gd_l
    movs r0, #0
    tst r5, #0x80
    beq t9gd_hq
    tst r6, #16
    beq t9gd_hq
    ubfx r0, r6, #2, #2
    cmp r0, #3
    beq t9gd_hq
    push {{r0}}
    bl now
    tst r0, #0x200
    pop {{r0}}
    beq t9gd_hq
    movs r1, #0
    strb.w r1, [r4, #{T_GUIDE + 7}]
t9gd_hq:
    strb r0, [r4, #{T_HQ}]
    pop {{r4, r5, r6, pc}}

trsnd:
    @ 0.9A: (status, input, velocity) to the input's voice (0x34663) through the stock MIDI-in note callback
    @ (*MIDIFN, 0x1AF2C: into the sound engine's queue), as 0x1C5E4 sends a note in; timer 1 held off around it
    push {{r4, r5, r6, lr}}
    mov r4, r0
    mov r5, r1
    mov r6, r2
    movs r0, #{TIMER1}
    bl #{IRQOFF:#x}
    {mov32('r1', VOICETAB)}
    ldrb r1, [r1, r5]
    mov r0, r4
    mov r2, r6
    {mov32('r3', MIDIFN)}
    ldr r3, [r3]
    blx r3
    movs r0, #{TIMER1}
    bl #{IRQON:#x}
    pop {{r4, r5, r6, pc}}

troff:
    @ 0.9A: a note off for each input the demo played since the last call (T_DOFF)
    push {{r4, r5, lr}}
    bl trget
    ldr.w r5, [r0, #{T_DOFF}]
    movs r1, #0
    str.w r1, [r0, #{T_DOFF}]
    movs r4, #0
t9o_l:
    lsr.w r0, r5, r4
    tst r0, #1
    beq t9o_n
    movs r0, #0x80
    mov r1, r4
    movs r2, #64
    bl trsnd
t9o_n:
    adds r4, #1
    cmp r4, #{NIN}
    blo t9o_l
    pop {{r4, r5, pc}}

trnote:
    @ 0.9: (input, velocity) plays it as a MIDI note in does (0x1C5E4; 0.9A: the sound, which 0.9 left out): note on
    @ to the input's voice (trsnd), and the pad lit as 0x1C5E4 lights it (0.9A: the hi-hat lights pad 8); the input
    @ noted for its note off (troff). Nothing while anything loads
    push {{r4, r5, lr}}
    mov r4, r0
    mov r5, r1
    {mov32('r0', LDSTATE)}
    ldrb r0, [r0]
    cbnz r0, t9n_out
    bl kloading
    cbnz r0, t9n_out
    {mov32('r0', LDBUSY)}
    ldrb r0, [r0]
    cbnz r0, t9n_out
    bl trget
    ldr.w r1, [r0, #{T_DOFF}]
    movs r2, #1
    lsls r2, r4
    orrs r1, r2
    str.w r1, [r0, #{T_DOFF}]
    movs r0, #0x90
    mov r1, r4
    mov r2, r5
    bl trsnd
    mov r0, r4
    cmp r0, #8
    blo t9n_led
    subs r0, #12
    cmp r0, #3
    bhs t9n_out
    movs r0, #7
t9n_led:
    {mov32('r1', LEDMAP)}
    ldrb r0, [r1, r0]
    movs r1, #8
    movs r2, #1
    bl #{LEDSET:#x}
t9n_out:
    pop {{r4, r5, pc}}

trplay:
    @ 0.9: (step in the lesson) the demo plays every note of it: the role's input (HH: 12 + its pedal state), the
    @ velocity of its dynamic (0.9A: the last step's notes off first)
    push {{r4, r5, r6, lr}}
    {mov32('r4', TR + T_CELLS)}
    add r4, r0
    bl troff
    movs r5, #0
t9pl_l:
    ldrb r6, [r4]
    cbz r6, t9pl_n
    mov r0, r5
    cmp r5, #7
    bne t9pl_v
    ubfx r0, r6, #2, #2
    adds r0, #11
t9pl_v:
    and r1, r6, #3
    adr r2, t9vel
    ldrb r1, [r2, r1]
    bl trnote
t9pl_n:
    adds r4, #{MAXS}
    adds r5, #1
    cmp r5, #{MAXR}
    blo t9pl_l
    pop {{r4, r5, r6, pc}}

trbar:
    @ 0.9: (the bar just ended, 0-based) its result into T_RM / T_RE for the kit cell (on time, capped at the notes
    @ expected), the totals, t(5, matched | expected << 8); the bar counters start again. Not in wait for me.
    @ 0.9A: graduation's tempo steps (trgrad)
    push {{r4, r5, r6, lr}}
    mov r5, r0
    bl trget
    mov r4, r0
    ldrb r0, [r4, #{T_WAIT}]
    cmp r0, #{K_WAIT}
    beq t9b_clr
    mov r0, r5
    bl trexp
    mov r1, r0
    ldrb r0, [r4, #{T_BM}]
    cmp r0, r1
    it hi
    movhi r0, r1
    strb r0, [r4, #{T_RM}]
    strb r1, [r4, #{T_RE}]
    add.w r6, r4, #{T_TOT}
    ldrh r2, [r6]
    adds r2, #1
    strh r2, [r6]
    ldrh r2, [r6, #2]
    add r2, r0
    strh r2, [r6, #2]
    ldrh r2, [r6, #10]
    add r2, r1
    strh r2, [r6, #10]
    movs r3, #0
t9b_t:
    adds r2, r4, r3
    ldrb.w r2, [r2, #{T_BEA}]
    add.w ip, r6, r3, lsl #1
    ldrh.w r5, [ip, #4]
    add r5, r2
    strh.w r5, [ip, #4]
    adds r3, #1
    cmp r3, #3
    blo t9b_t
    orr r5, r0, r1, lsl #8
    bl now
    str r0, [r4, #{T_RT}]
    mov r2, r5
    movs r1, #5
    movs r0, #{TRTAG}
    bl log
    @ 0.11: the bar's drift for the kit cell
    add.w r0, r4, #{T_DR}
    bl drclose
    bl trgrad
t9b_clr:
    movs r0, #0
    str r0, [r4, #{T_BM}]
    pop {{r4, r5, r6, pc}}

trgrad:
    @ 0.9A graduation (kind 2), at a bar's end (its result in T_RM / T_RE, its wrong hits in T_BWR): the bar passes
    @ with at least GRAD_PASS % of its notes on time and wrong hits at most GRAD_WRONG % of them (0.16: GENTLE
    @ GRAD_PASS_G %, GRAD_WRONG_G %). GRAD_UP passing bars in a row: the tempo GRAD_STEP up, to the goal; there, the
    @ lesson passed (T_PASS, t(7, lesson)). A tempo step logs t(8, tempo). 0.16: a bar that fails only starts the
    @ count again: the tempo never goes down (0.9A to 0.15: 2 bars under 60 %, 5 BPM down), T_LOW stays 0
    push {{r4, r5, r6, lr}}
    bl trget
    mov r4, r0
    ldrb r0, [r4, #{T_WAIT}]
    cmp r0, #{K_GRAD}
    bne t9r_out
    ldrb r5, [r4, #{T_RE}]
    ldrb r6, [r4, #{T_RM}]
    movs r0, #10
    muls r6, r6, r0
    ldrb r1, [r4, #{T_BWR}]
    ldrb.w r2, [r4, #{S_WIN}]
    movs r3, #{GRAD_PASS // 10}
    cmp r2, #{W_GENTLE}
    itt eq
    moveq r0, #{100 // GRAD_WRONG_G}
    moveq r3, #{GRAD_PASS_G // 10}
    muls r1, r1, r0
    cmp r1, r5
    bhi t9r_fail
    muls r3, r5, r3
    cmp r6, r3
    blo t9r_fail
    ldrb.w r0, [r4, #{T_STRK}]
    adds r0, #1
    strb.w r0, [r4, #{T_STRK}]
    cmp r0, #{GRAD_UP}
    blo t9r_out
    movs r0, #0
    strb.w r0, [r4, #{T_STRK}]
    {mov32('r0', TEMPO)}
    ldrh r0, [r0]
    ldrh.w r1, [r4, #{T_BPMHI}]
    cmp r0, r1
    blo t9r_up
    @ 0.11: passed (1) with the window NORMAL or TIGHT, t(7, lesson); the goal reached in EASY (2), t(9, lesson).
    @ 0.16: GENTLE as EASY
    ldrb.w r0, [r4, #{T_PASS}]
    cmp r0, #1
    beq t9r_out
    ldrb.w r1, [r4, #{S_WIN}]
    subs r1, #1
    movs r2, #1
    cmp r1, #2
    it hs
    movhs r2, #2
    cmp r0, r2
    beq t9r_out
    strb.w r2, [r4, #{T_PASS}]
    lsls r1, r2, #1
    adds r1, #5
    ldrb r2, [r4, #{T_CUR}]
    adds r2, #1
    b t9r_log
t9r_up:
    adds r0, #{GRAD_STEP}
    cmp r0, r1
    it hi
    movhi r0, r1
t9r_set:
    mov r5, r0
    bl settempo
    mov r2, r5
    movs r1, #8
t9r_log:
    movs r0, #{TRTAG}
    bl log
    b t9r_out
t9r_fail:
    movs r0, #0
    strb.w r0, [r4, #{T_STRK}]
t9r_out:
    pop {{r4, r5, r6, pc}}

trtick:
    @ 0.9: once a vloop pass while training. The demo and the guided run follow the metronome's beat clicks (VS2 + 56,
    @ 0.4A): the first click sets the beat from the metronome's (MBEAT) so the lesson's bar starts on its bar, a
    @ count-in first; each click is the next beat, looping the lesson. The step is the beat x steps per beat plus the
    @ part of a beat since the click. A new step: the demo plays it; the guided run flashes the Kick / Ext tiles of
    @ its notes. Hits from the ring are matched to the nearest step; the guide shows the next step with notes, up to a
    @ beat ahead (wait for me: the step waiting for its hits). Then the redraw signature
    push {{r4, r5, r6, r7, r8, r9, r10, r11, lr}}
    bl trget
    mov r4, r0
    ldrb r5, [r4, #{T_MODE}]
    cmp r5, #0
    beq t9t_out
    cmp r5, #2
    beq t9t_go
    cmp r5, #4
    bne t9t_disp
t9t_go:
    ldrb r0, [r4, #{T_LES}]
    cmp r0, #0xFF
    beq t9t_disp
    ldrsh.w r6, [r4, #{T_BEAT}]
    ldrb.w r8, [r4, #{T_BEATS}]
    ldrb.w r9, [r4, #{T_SPB}]
    cmp r5, #2
    bne t9t_clk
    @ 0.9A: the demo keeps its own clock at the lesson's goal tempo (the metronome is off): the step is the time since
    @ it began x steps per beat / the beat's ticks; at least DEMO_BARS bars and twice through the lesson, then its
    @ notes off and the mode screen stays (3)
    ldrh.w r0, [r4, #{T_BPMHI}]
    {mov32('r1', 120000)}
    {udiv('r11', 'r1', 'r0')}
    bl now
    ldr r1, [r4, #{T_CLK}]
    subs r0, r0, r1
    mul r0, r0, r9
    {udiv('r10', 'r0', 'r11')}
    ldrb.w r0, [r4, #{T_NSTEPS}]
    lsls r0, r0, #1
    ldrb.w r1, [r4, #{T_GRID}]
    movs r2, #{DEMO_BARS}
    muls r1, r2, r1
    cmp r0, r1
    it lo
    movlo r0, r1
    cmp r10, r0
    blo t9t_dgo
    bl troff
    movs r0, #3
    strb r0, [r4, #{T_MODE}]
    b t9t_disp
t9t_dgo:
    movs r6, #0
    b t9t_hits
t9t_clk:
    {mov32('r0', VS2 + 56)}
    ldr r0, [r0]
    ldr r1, [r4, #{T_CLK}]
    cmp r0, r1
    beq t9t_nc
    str r0, [r4, #{T_CLK}]
    add.w r0, r6, #0x8000
    cbnz r0, t9t_inc
    @ the first click: the metronome's beat in its bar (its beats when it accents and is 1..9, else 4), the beat
    @ that many before the lesson's first (a count-in to the metronome's next bar). 0.11: off the bar's first beat,
    @ a whole bar more, so the count-in has a full bar. 0.12: in the metronome's beats (0.11 took the lesson's, so with
    @ another time signature the lesson did not start on the metronome's 1, and in 9/16 from beat 9 had no count-in)
    bl nbeats
    {mov32('r2', MBEAT)}
    ldrb r2, [r2]
    {udiv('r1', 'r2', 'r0')}
    mls r2, r1, r0, r2
    subs r6, r2, r0
    cbz r2, t9t_setb
    subs r6, r6, r0
    b t9t_setb
t9t_inc:
    adds r0, r6, #1
    ldrb.w r1, [r4, #{T_NBARS}]
    mul r1, r1, r8
    cmp r0, r1
    it ge
    movge r0, #0
    mov r1, r6
    mov r6, r0
    cmp r1, #0
    blt t9t_setb
    {udiv('r1', 'r0', 'r8')}
    mls r1, r1, r8, r0
    cbnz r1, t9t_setb
    ldrsh.w r0, [r4, #{T_BEAT}]
    {udiv('r0', 'r0', 'r8')}
    bl trbar
t9t_setb:
    strh r6, [r4, #{T_BEAT}]
t9t_nc:
    @ beat ticks, 120000 / tempo; the step: beat x steps per beat + the steps since the click (at most the beat's last)
    {mov32('r0', TEMPO)}
    ldrh r0, [r0]
    {mov32('r1', 120000)}
    {udiv('r11', 'r1', 'r0')}
    add.w r0, r6, #0x8000
    cbz r0, t9t_hits
    bl now
    ldr r1, [r4, #{T_CLK}]
    subs r0, r0, r1
    mul r0, r0, r9
    {udiv('r0', 'r0', 'r11')}
    cmp r0, r9
    it hs
    subhs r0, r9, #1
    mla r10, r6, r9, r0
t9t_hits:
    @ the hits: a role (HH for the hi-hat locations 12..14, pedal and splash none)
    ldrb r0, [r4, #{T_HR}]
    ldrb r1, [r4, #{T_HW}]
    cmp r0, r1
    beq t9t_step
    add.w r2, r4, #{T_HITS}
    add.w r2, r2, r0, lsl #3
    adds r0, #1
    and r0, r0, #7
    strb r0, [r4, #{T_HR}]
    cmp r5, #4
    bne t9t_hits
    @ 0.9A: hits the scorer took (train state)
    ldrh.w r1, [r4, #{T_NHIT}]
    adds r1, #1
    strh.w r1, [r4, #{T_NHIT}]
    ldr r7, [r2]
    ldrb r0, [r2, #4]
    cmp r0, #12
    blo t9t_role
    cmp r0, #15
    bhs t9t_hits
    movs r0, #7
t9t_role:
    mov r8, r0
    @ 0.16: a double hit (trdbl) is taken, not scored: no wrong, no extra note, no verdict, no drift
    mov r0, r2
    mov r1, r11
    mov r2, r9
    bl trdbl
    cmp r0, #0
    bne t9t_hits
    ldrb r1, [r4, #{T_WAIT}]
    cmp r1, #{K_WAIT}
    beq t9t_hwait
    add.w r1, r6, #0x8000
    cmp r1, #0
    beq t9t_hits
    @ x = (hit - click) x spb + 2 spb x bt; the nearest step n = (2x + bt) / 2bt - 2 spb; its offset x - (n + 2 spb) bt
    ldr r1, [r4, #{T_CLK}]
    subs r7, r7, r1
    mul r7, r7, r9
    lsls r0, r9, #1
    mla r7, r0, r11, r7
    cmp r7, #0
    blt t9t_hits
    lsls r1, r7, #1
    add r1, r11
    lsl.w r2, r11, #1
    {udiv('r1', 'r1', 'r2')}
    mls r7, r1, r11, r7
    subs r1, r1, r0
    @ 0.12A: a hit nearest the next bar's first step, before that bar's first click (early, by up to half a step),
    @ waits in the ring for the click, so it counts in its own bar: 0.9 to 0.12 counted it in the bar before (capped
    @ there), and its bar lost it (a bar's first notes played early: 11/13, so graduation never stepped). Not past 2
    @ beats after the last click (the metronome stopped)
    cmp r1, r9
    blt t9t_nd
    cmp r6, #0
    blt t9t_nd
    push {{r1}}
    adds r0, r6, #1
    ldrb.w r1, [r4, #{T_BEATS}]
    {udiv('r2', 'r0', 'r1')}
    mls r0, r2, r1, r0
    cbnz r0, t9t_ndp
    bl now
    ldr r1, [r4, #{T_CLK}]
    subs r0, r0, r1
    cmp.w r0, r11, lsl #1
    bhs t9t_ndp
    pop {{r1}}
    ldrb r0, [r4, #{T_HR}]
    subs r0, #1
    and r0, r0, #7
    strb r0, [r4, #{T_HR}]
    ldrh.w r0, [r4, #{T_NHIT}]
    subs r0, #1
    strh.w r0, [r4, #{T_NHIT}]
    b t9t_step
t9t_ndp:
    pop {{r1}}
t9t_nd:
    mla r0, r6, r9, r1
    cmp r0, #0
    blt t9t_hits
    bl tridx
    add.w r0, r0, r8, lsl #7
    add r0, r4
    ldrb.w r0, [r0, #{T_CELLS}]
    cbz r0, t9t_wrong
    @ in time within the window, as 0.4A (0.11: tolms, by the setting); else early or late. 0.11: into the drift
    {mov32('r0', TEMPO)}
    ldrh r0, [r0]
    bl tolms
    lsls r2, r0, #1
    mul r2, r2, r9
    bl trdrift
    cmp r7, #0
    ite lt
    rsblt r0, r7, #0
    movge r0, r7
    movs r1, #{T_BM}
    cmp r0, r2
    bls t9t_cnt
    movs r1, #{T_BEA}
    cmp r7, #0
    it gt
    movgt r1, #{T_BLA}
    b t9t_cnt
t9t_hwait:
    ldrh r0, [r4, #{T_WMASK}]
    movs r1, #1
    lsl.w r1, r1, r8
    tst r0, r1
    beq t9t_wrong
    bic.w r0, r0, r1
    strh r0, [r4, #{T_WMASK}]
    movs r1, #{T_BM}
    b t9t_cnt
t9t_wrong:
    movs r1, #{T_BWR}
t9t_cnt:
    ldrb r0, [r4, r1]
    adds r0, #1
    strb r0, [r4, r1]
    @ 0.9A free play: the verdict (1 in time, 2 early, 3 late, 4 wrong) for the hit's slot: the pad of its role, Ext1
    @ (E1A, E1B), Ext2, Kick
    ldrb r0, [r4, #{T_WAIT}]
    cmp r0, #{K_FREE}
    bne t9t_hits
    subs r1, #{T_BM - 1}
    mov r0, r8
    cmp r0, #9
    it hs
    subhs r0, #1
    add r0, r4
    strb.w r1, [r0, #{T_FV}]
    ldrb.w r0, [r4, #{T_FVN}]
    adds r0, #1
    strb.w r0, [r4, #{T_FVN}]
    bl now
    str.w r0, [r4, #{T_FVT}]
    b t9t_hits
t9t_step:
    add.w r0, r6, #0x8000
    cbz r0, t9t_guide
    ldrsh.w r0, [r4, #{T_LASTP}]
    cmp r0, r10
    beq t9t_guide
    strh r10, [r4, #{T_LASTP}]
    cmp r10, #0
    blt t9t_guide
    mov r0, r10
    bl tridx
    cmp r5, #2
    bne t9t_fl
    bl trplay
    b t9t_disp
t9t_fl:
    ldrb r1, [r4, #{T_WAIT}]
    cmp r1, #{K_GRAD}
    bhs t9t_disp
    bl trmsk
    bl trfmap
    cbz r0, t9t_guide
    strb r0, [r4, #{T_FM}]
    bl now
    str r0, [r4, #{T_FT}]
t9t_guide:
    cmp r5, #4
    bne t9t_disp
    ldrb r0, [r4, #{T_WAIT}]
    cmp r0, #{K_WAIT}
    beq t9t_wait
    bhi t9t_disp
    @ timed: the first step with notes after this one, up to a beat ahead
    add.w r0, r6, #0x8000
    cbz r0, t9t_g0
    movs r7, #1
t9t_la:
    add.w r0, r10, r7
    cmp r0, #0
    blt t9t_lan
    bl tridx
    bl trmsk
    cbnz r0, t9t_gset
t9t_lan:
    adds r7, #1
    cmp r7, r9
    bls t9t_la
t9t_g0:
    movs r0, #0
    movs r1, #0
t9t_gset:
    bl trguide
    @ a due Kick / Ext tile stays inverted TRFLT ticks
    ldrb r0, [r4, #{T_FM}]
    cbz r0, t9t_disp
    bl now
    ldr r1, [r4, #{T_FT}]
    subs r0, r0, r1
    cmp r0, #{TRFLT}
    blo t9t_disp
    movs r0, #0
    strb r0, [r4, #{T_FM}]
    b t9t_disp
t9t_wait:
    @ wait for me: the step whose hits are all in moves on to the next step with notes
    ldrh r0, [r4, #{T_WMASK}]
    cbnz r0, t9t_wg
    ldrb r7, [r4, #{T_WPOS}]
    ldrb.w r8, [r4, #{T_NSTEPS}]
    mov r6, r8
t9t_wn:
    adds r7, #1
    cmp r7, r8
    it hs
    movhs r7, #0
    mov r0, r7
    bl trmsk
    cbnz r0, t9t_wset
    subs r6, #1
    bne t9t_wn
t9t_wset:
    strb r7, [r4, #{T_WPOS}]
    strh r0, [r4, #{T_WMASK}]
t9t_wg:
    ldrb r0, [r4, #{T_WPOS}]
    bl trmsk
    ldrh r0, [r4, #{T_WMASK}]
    push {{r0}}
    bl trguide
    pop {{r0}}
    @ the Kick / Ext tiles of the waiting step blink
    bl trfmap
    mov r6, r0
    bl now
    tst r0, #0x200
    it ne
    movne r6, #0
    strb r6, [r4, #{T_FM}]
t9t_disp:
    @ the redraw signature: what the training screens and the grid's training parts show
    ldrb r0, [r4, #{T_MODE}]
    ldrb r1, [r4, #{T_CUR}]
    orr r0, r0, r1, lsl #3
    ldrb r1, [r4, #{T_MCUR}]
    orr r0, r0, r1, lsl #8
    ldrb r1, [r4, #{T_ERR}]
    orr r0, r0, r1, lsl #11
    ldrb.w r1, [r4, #{T_PASS}]
    orr r0, r0, r1, lsl #15
    ldrb r1, [r4, #{T_FM}]
    orr r0, r0, r1, lsl #16
    ldrb r1, [r4, #{T_HQ}]
    orr r0, r0, r1, lsl #19
    ldrb r1, [r4, #{T_N}]
    orr r0, r0, r1, lsl #21
    mov r6, r0
    bl now
    mov r7, r0
    @ 0.9A free play: the verdicts (a count of them) and whether they still show
    cmp r5, #4
    bne t9t_nofv
    ldrb r1, [r4, #{T_WAIT}]
    cmp r1, #{K_FREE}
    bne t9t_nofv
    ldrb.w r1, [r4, #{T_FVN}]
    and r1, r1, #3
    orr r6, r6, r1, lsl #28
    ldr.w r1, [r4, #{T_FVT}]
    subs r1, r7, r1
    cmp.w r1, #{TRVERD}
    it lo
    orrlo r6, r6, #0x80000000
t9t_nofv:
    ldrb r1, [r4, #{T_HQ}]
    cbz r1, t9t_noph
t9t_ph:
    and r1, r7, #0x200
    orr r6, r6, r1, lsl #18
t9t_noph:
    ldrb r1, [r4, #{T_RE}]
    cbz r1, t9t_nores
    ldr r1, [r4, #{T_RT}]
    subs r1, r7, r1
    cmp r1, #{TRRES}
    it lo
    orrlo r6, r6, #0x40000000
t9t_nores:
    @ 0.11: the count-in's beat, the settings and the settings screen's row
    ldrsh.w r1, [r4, #{T_BEAT}]
    cmp r1, #0
    it lt
    eorlt r6, r6, r1, lsl #22
    ldr.w r1, [r4, #{S_WIN}]
    eors r6, r1
    ldrb.w r1, [r4, #{S_NOTES}]
    eor r6, r6, r1, lsl #13
    ldrb.w r1, [r4, #{S_CUR}]
    eor r6, r6, r1, lsl #5
    ldr r1, [r4, #{T_DSIG}]
    cmp r1, r6
    beq t9t_out
    str r6, [r4, #{T_DSIG}]
    bl vsget
    movs r1, #1
    strb r1, [r0, #7]
t9t_out:
    pop {{r4, r5, r6, r7, r8, r9, r10, r11, pc}}

trdbl:
    @ 0.16: (the ring entry being scored, beat ticks, steps per beat) -> r0 1 when it is a double: another entry the
    @ scorer took and scored (T_DBLF clear) on the same role, at most min(DBL_MS, a third of the lesson's step)
    @ before it. The entry's T_DBLF is set to the answer. Entries not read yet are later (the difference wraps past
    @ the limit), and the ring writer (trhit) never writes T_DBLF. r1..r3 change
    push {{r4, r5, r6, r7, lr}}
    mov r4, r0
    add.w r2, r2, r2, lsl #1
    {udiv('r6', 'r1', 'r2')}
    cmp r6, #{2 * DBL_MS}
    it hi
    movhi r6, #{2 * DBL_MS}
    ldrb r0, [r4, #4]
    bl trrole
    mov r7, r0
    {mov32('r5', TR + T_HITS)}
    add.w r3, r5, #64
    movs r1, #0
t9d_l:
    cmp r5, r4
    beq t9d_n
    ldrb r0, [r5, #{T_DBLF}]
    cbnz r0, t9d_n
    ldrb r0, [r5, #4]
    bl trrole
    cmp r0, r7
    bne t9d_n
    ldr r0, [r4]
    ldr r2, [r5]
    subs r0, r0, r2
    cmp r0, r6
    it ls
    movls r1, #1
t9d_n:
    adds r5, #8
    cmp r5, r3
    blo t9d_l
    strb r1, [r4, #{T_DBLF}]
    mov r0, r1
    pop {{r4, r5, r6, r7, pc}}

trrole:
    @ 0.16: (input) -> r0 its training role as trtick takes it: inputs 0..11 themselves, the hi-hat 12..14 HH (7),
    @ the pedal and the splash 0xFF. Only r0 changes
    cmp r0, #12
    blo t9o_out
    cmp r0, #15
    ite lo
    movlo r0, #7
    movhs r0, #0xFF
t9o_out:
    bx lr

trglev:
    @ 0.9: from ledtick (level r0, pad r3) -> r0 the larger of it and the pad's guide level. r1..r3 kept
    push {{r1, r2, r3, lr}}
    mov r1, r0
    bl trget
    add r0, r3
    ldrb.w r0, [r0, #{T_GUIDE}]
    cmp r0, r1
    it lo
    movlo r0, r1
    @ 0.11: a pad neither a hit nor the guide lights: the beat pulse
    cbnz r0, t9gl_out
    bl mpulse
t9gl_out:
    pop {{r1, r2, r3, pc}}

trflash:
    @ 0.9: (strip 0 Ext1, 1 Ext2, 2 Kick) -> r0 non-zero when its tile is inverted: out of time (VS2 + 44 + 8 + strip,
    @ flag 2; 0.16: not in a lesson, oot) or a training hit due (T_FM)
    push {{r4, lr}}
    mov r4, r0
    {mov32('r1', VS2 + 52)}
    ldrb r0, [r1, r0]
    bl oot
    mov r1, r0
    bl trget
    ldrb r0, [r0, #{T_FM}]
    lsrs r0, r4
    and r0, r0, #1
    orrs r0, r1
    pop {{r4, pc}}

trhh:
    @ 0.9: -> r0 the hi-hat state (0 open, 1 mid, 2 closed) the tile flashes now, 3 none (blinking: none half the time)
    push {{r4, lr}}
    bl trget
    ldrb r4, [r0, #{T_HQ}]
    movs r0, #3
    cbz r4, t9hh_out
    bl now
    tst r0, #0x200
    ite eq
    subeq r0, r4, #1
    movne r0, #3
t9hh_out:
    pop {{r4, pc}}

trdec:
    @ 0.9: (value 0..999, buffer) -> r0 the buffer after its digits (no NUL)
    push {{r4, lr}}
    movs r4, #0
    cmp r0, #100
    blo t9d_10
    movs r3, #100
    {udiv('r2', 'r0', 'r3')}
    mls r0, r2, r3, r0
    adds r2, #0x30
    strb r2, [r1], #1
    movs r4, #1
t9d_10:
    movs r3, #10
    {udiv('r2', 'r0', 'r3')}
    mls r0, r2, r3, r0
    orrs r4, r2
    beq t9d_1
    adds r2, #0x30
    strb r2, [r1], #1
t9d_1:
    adds r0, #0x30
    strb r0, [r1], #1
    mov r0, r1
    pop {{r4, pc}}

trpnum:
    @ 0.9: (x, y, value) the value in 5x7 -> r0 x after it, 3 px on (a space)
    push {{r4, r5, lr}}
    sub sp, #8
    mov r4, r0
    mov r5, r1
    mov r0, r2
    mov r1, sp
    bl trdec
    movs r1, #0
    strb r1, [r0]
    mov r0, r4
    mov r1, r5
    mov r2, sp
    bl ptext
    adds r0, #4
    add sp, #8
    pop {{r4, r5, pc}}

trdec2:
    @ 0.9: (x, y, value) as trpnum, 1 px on ('60-110': a '-' follows)
    push {{lr}}
    bl trpnum
    subs r0, #3
    pop {{pc}}

trvtxt:
    @ 0.9A: (slot, x, y) for a pad cell (slot = pad) or an Ext / Kick strip (8, 9, 10), in free play, for TRVERD
    @ ticks after the scorer's last verdict, the slot's last verdict, inverted (9 x 9): G in time,
    @ E early, L late, X wrong
    push {{r4, r5, r6, r7, lr}}
    sub sp, #12
    mov r4, r0
    mov r5, r1
    mov r6, r2
    movs r7, #0
    bl trget
    ldrb r1, [r0, #{T_MODE}]
    cmp r1, #4
    bne t9v_d
    ldrb r1, [r0, #{T_WAIT}]
    cmp r1, #{K_FREE}
    bne t9v_d
    adds r1, r0, r4
    ldrb.w r7, [r1, #{T_FV}]
    ldr.w r4, [r0, #{T_FVT}]
    bl now
    subs r0, r0, r4
    cmp.w r0, #{TRVERD}
    it hs
    movhs r7, #0
t9v_d:
    @ 0.12: no 'V:' when there is no verdict; the verdict's box is cleared first, as it sits over the bar
    cbz r7, t9v_out
    subs r0, r5, #2
    subs r1, r6, #1
    movs r2, #9
    movs r3, #9
    bl fill
    subs r0, r5, #2
    subs r1, r6, #1
    movs r2, #9
    movs r3, #9
    bl xfill
    adr r1, t9vlab
    add.w r1, r1, r7, lsl #2
    ldr r0, [r1]
    str r0, [sp]
    mov r0, r5
    mov r1, r6
    mov r2, sp
    bl ptext
    subs r0, r5, #2
    subs r1, r6, #1
    movs r2, #9
    movs r3, #9
    bl xfill
t9v_out:
    add sp, #12
    pop {{r4, r5, r6, r7, pc}}

trtxt:
    @ 0.9: (x, y, string) ptext -> r0 x after it, 3 px on (a space)
    push {{lr}}
    bl ptext
    adds r0, #4
    pop {{pc}}

bpmpre:
    @ 0.9: (buffer) the right part of the kit tile's stat line while a lesson runs, NUL-terminated: 0.12: 'COUNT n' in
    @ the count-in (trcnt); once a bar has ended, its result 'matched/expected' (0.10C: until the next one); 'PASS' once
    @ graduation passed the lesson (0.11: 'GOAL' when it got there in EASY), after TRRES ticks of the bar that passed;
    @ else nothing. 0.12: no drift (0.11 drew the bar's drift after the result, and free play's in place of 'BPM: ')
    push {{r4, r5, lr}}
    mov r4, r0
    bl trcnt
    cbz r0, t9bp_nc
    adds r0, #0x30
    {mov32('r1', int.from_bytes(b'COUN', 'little'))}
    str r1, [r4]
    movs r1, #0x54
    strb r1, [r4, #4]
    movs r1, #0x20
    strb r1, [r4, #5]
    strb r0, [r4, #6]
    movs r0, #7
    b t9bp_end
t9bp_nc:
    bl trget
    mov r5, r0
    ldrb r0, [r5, #{T_RE}]
    cbz r0, t9bp_std
    ldrb.w r0, [r5, #{T_PASS}]
    cbz r0, t9bp_res
    bl now
    ldr r1, [r5, #{T_RT}]
    subs r0, r0, r1
    cmp r0, #{TRRES}
    bhs t9bp_std
t9bp_res:
    ldrb r0, [r5, #{T_RM}]
    mov r1, r4
    bl trdec
    movs r1, #0x2F
    strb r1, [r0], #1
    mov r1, r0
    ldrb r0, [r5, #{T_RE}]
    bl trdec
    subs r0, r0, r4
    b t9bp_end
t9bp_std:
    movs r0, #0
    ldrb.w r1, [r5, #{T_PASS}]
    cbz r1, t9bp_end
    {mov32('r0', int.from_bytes(b'PASS', 'little'))}
    cmp r1, #1
    beq t9bp_w
    {mov32('r0', int.from_bytes(b'GOAL', 'little'))}
t9bp_w:
    str r0, [r4]
    movs r0, #4
t9bp_end:
    movs r1, #0
    strb r1, [r4, r0]
    pop {{r4, r5, pc}}

trscr:
    @ 0.9: in vdraw in place of the grid -> r0 1 when it drew a training screen: the list (mode 1; 2 the demo, the
    @ picked lesson flashing) or the mode screen (3)
    push {{r4, r5, r6, r7, r8, r9, lr}}
    sub sp, #20
    bl trget
    mov r4, r0
    ldrb r5, [r4, #{T_MODE}]
    subs r0, r5, #1
    cmp r0, #{MSET}
    bhs t9s_no
    cmp r0, #3
    beq t9s_no
    {FA(0, 11, 240, 1)}{FA(0, 107, 240, 1)}
    cmp r5, #{MSET}
    beq t9s_set
    cmp r5, #2
    bhs t9s_mode
    adr r2, t9z_title
    movs r0, #3
    movs r1, #2
    bl trtxt
    ldrb r6, [r4, #{T_N}]
    cmp r6, #0
    beq t9s_none
    mov r7, r0
    ldrb r0, [r4, #{T_CUR}]
    adds r0, #1
    mov r1, sp
    bl trdec
    movs r1, #0x2F
    strb r1, [r0], #1
    mov r1, r0
    mov r0, r6
    bl trdec
    movs r1, #0
    strb r1, [r0]
    mov r0, r7
    movs r1, #2
    mov r2, sp
    bl ptext
    @ the rows: from the cursor - 4, kept inside the list
    ldrb r7, [r4, #{T_CUR}]
    subs r8, r7, #4
    it lt
    movlt r8, #0
    subs r0, r6, #{TRROWS}
    it lt
    movlt r0, #0
    cmp r8, r0
    it gt
    movgt r8, r0
    movs r9, #14
t9s_row:
    cmp r8, r6
    bhs t9s_hint
    cmp r9, #{14 + 10 * TRROWS}
    bhs t9s_hint
    add.w r2, r4, #{T_LIST}
    add.w r2, r2, r8, lsl #5
    ldrb r0, [r2, #31]
    cbz r0, t9s_ok
    @ a lesson the parser rejects: '!' before its name
    movs r0, #0x21
    str r0, [sp, #16]
    push {{r2}}
    add r2, sp, #20
    movs r0, #3
    mov r1, r9
    bl ptext
    pop {{r2}}
t9s_ok:
    movs r0, #10
    mov r1, r9
    bl ptext
    cmp r8, r7
    bne t9s_nx
    movs r0, #0
    sub.w r1, r9, #2
    movs r2, #240
    movs r3, #10
    bl xfill
t9s_nx:
    add.w r8, r8, #1
    add.w r9, r9, #10
    b t9s_row
t9s_none:
    adr r2, t9z_none
    movs r0, #3
    movs r1, #30
    bl ptext
t9s_hint:
    @ the bottom line: an error (code, name, line), or what the keys do
    ldrb r6, [r4, #{T_ERR}]
    cbz r6, t9s_h
    adr r2, t9z_err
    movs r0, #3
    movs r1, #110
    bl trtxt
    mov r2, r6
    movs r1, #110
    bl trpnum
    adr r2, t9z_errs
t9s_en:
    subs r6, #1
    beq t9s_ename
t9s_es:
    ldrb r1, [r2], #1
    cmp r1, #0
    bne t9s_es
    b t9s_en
t9s_ename:
    movs r1, #110
    bl trtxt
    ldrh r6, [r4, #{T_ELINE}]
    cmp r6, #0
    beq t9s_yes
    adr r2, t9z_line
    movs r1, #110
    bl trtxt
    mov r2, r6
    movs r1, #110
    bl trpnum
    b t9s_yes
t9s_h:
    adr r2, t9z_h1
    b t9s_ht
t9s_mode:
    @ the mode screen: the lesson's name, its tempo, metre and length, then the modes
    add.w r2, r4, #{T_NAME}
    movs r0, #3
    movs r1, #2
    bl ptext
    ldrh.w r2, [r4, #{T_BPMLO}]
    movs r0, #3
    movs r1, #16
    bl trdec2
    adr r2, t9z_dash
    movs r1, #16
    bl ptext
    adds r0, #2
    ldrh.w r2, [r4, #{T_BPMHI}]
    movs r1, #16
    bl trpnum
    adr r2, t9z_bpm
    movs r1, #16
    bl trtxt
    adds r0, #6
    ldrb.w r2, [r4, #{T_BEATS}]
    movs r1, #16
    bl trdec2
    adr r2, t9z_q
    movs r1, #16
    bl trtxt
    adds r0, #6
    ldrb.w r2, [r4, #{T_NBARS}]
    movs r1, #16
    bl trpnum
    adr r2, t9z_bars
    movs r1, #16
    bl trtxt
    ldrb.w r2, [r4, #{T_GRID}]
    movs r1, #16
    bl trpnum
    @ 0.9A: the entries (GUIDED, WAIT FOR ME, GRADUATION, FREE, DEMO) 13 px apart from y 30, the chosen one inverted.
    @ 0.17: seven (NOTES last, its value at NOTEX), MDY px apart from MY0
    adr r6, t9z_g1
    movs r7, #{MY0}
t9s_me:
    mov r2, r6
    movs r0, #10
    mov r1, r7
    bl ptext
t9s_mz:
    ldrb r0, [r6], #1
    cmp r0, #0
    bne t9s_mz
    adds r7, #{MDY}
    cmp r7, #{MY0 + MDY * (MNOTES + 1)}
    blo t9s_me
    adr.w r2, t9z_nv
    ldrb.w r0, [r4, #{S_NOTES}]
t9s_nn:
    cbz r0, t9s_nd
t9s_nz:
    ldrb r1, [r2], #1
    cmp r1, #0
    bne t9s_nz
    subs r0, #1
    b t9s_nn
t9s_nd:
    movs r0, #{NOTEX}
    movs r1, #{MY0 + MDY * MNOTES}
    bl ptext
    ldrb r0, [r4, #{T_MCUR}]
    movs r1, #{MDY}
    muls r1, r0, r1
    adds r1, #{MY0 - 2}
    movs r0, #0
    movs r2, #240
    movs r3, #11
    bl xfill
    adr r2, t9z_h3
    cmp r5, #2
    bne t9s_ht
    adr r2, t9z_h2
t9s_ht:
    movs r0, #3
    movs r1, #110
    bl ptext
t9s_yes:
    movs r0, #1
    b t9s_out
t9s_set:
    @ 0.11: the settings screen: the title, four rows 13 px apart from y 30 (the name at x 10, the value at x 150),
    @ the chosen one inverted, the window in ms at the tempo, the keys
    adr r2, t9z_g6
    movs r0, #3
    movs r1, #2
    bl trtxt
    adr r6, t9z_s1
    movs r7, #0
    mov.w r8, #30
t9s_sr:
    mov r2, r6
    movs r0, #10
    mov r1, r8
    bl ptext
t9s_sz:
    ldrb r0, [r6], #1
    cmp r0, #0
    bne t9s_sz
    @ the value's string: the window 0..3 (0.16: GENTLE 3); the pulse and the accent (kept as off) ON, OFF; the
    @ drop-out OFF, ON
    add.w r0, r4, #{S_WIN}
    ldrb r0, [r0, r7]
    cbz r7, t9s_sv
    adds r0, #{len(WINS)}
    cmp r7, #3
    it eq
    rsbeq r0, r0, #{2 * len(WINS) + 1}
t9s_sv:
    adr r2, t9z_vals
t9s_vs:
    cbz r0, t9s_vd
t9s_vz:
    ldrb r1, [r2], #1
    cmp r1, #0
    bne t9s_vz
    subs r0, #1
    b t9s_vs
t9s_vd:
    movs r0, #150
    mov r1, r8
    bl ptext
    add.w r8, r8, #13
    adds r7, #1
    cmp r7, #4
    blo t9s_sr
    ldrb.w r0, [r4, #{S_CUR}]
    movs r1, #13
    muls r1, r0, r1
    adds r1, #28
    movs r0, #0
    movs r2, #240
    movs r3, #11
    bl xfill
    @ 'WINDOW AT 96 BPM: +-77 MS'
    adr r2, t9z_wat
    movs r0, #10
    movs r1, #84
    bl trtxt
    {mov32('r2', TEMPO)}
    ldrh r2, [r2]
    mov r9, r2
    movs r1, #84
    bl trpnum
    adr r2, t9z_wbpm
    movs r1, #84
    bl trtxt
    mov r8, r0
    mov r0, r9
    bl tolms
    mov r2, r0
    mov r0, r8
    movs r1, #84
    bl trpnum
    adr r2, t9z_ms
    movs r1, #84
    bl ptext
    adr r2, t9z_h4
    movs r0, #3
    movs r1, #110
    bl ptext
    b t9s_yes
t9s_no:
    movs r0, #0
t9s_out:
    add sp, #20
    pop {{r4, r5, r6, r7, r8, r9, pc}}

trscan:
    @ 0.9: the lesson list: the KITS/TRAIN folder (its cluster from the KITS scan, capture) read as a file, up to
    @ TRDIRB bytes; each .TXT file (not deleted, not a folder, label or long-name entry) up to MAXL, sorted by
    @ its 8.3 name, then each one read and checked (trload) for its name and whether it is good. T_ERR = E_NOLES
    @ when there is none
    push {{r4, r5, r6, r7, r8, r9, lr}}
    sub sp, #12
    bl trget
    mov r4, r0
    movs r5, #0
    ldr.w r1, [r4, #{T_TCM}]
    {mov32('r2', TCMAGIC)}
    cmp r1, r2
    bne t9c_sorted
    movs r6, #0
t9c_rd:
    add.w r0, r6, #512
    str r0, [sp]
    ldr.w r0, [r4, #{T_TCL}]
    mov r1, r6
    {mov32('r2', BUF)}
    add r2, r6
    mov.w r3, #512
    bl #{READ:#x}
    cbnz r0, t9c_got
    add.w r6, r6, #512
    cmp r6, #{TRDIRB}
    blo t9c_rd
t9c_got:
    {mov32('r7', BUF)}
    add.w r8, r7, r6
t9c_ent:
    cmp r7, r8
    bhs t9c_sort
    ldrb r0, [r7]
    cbz r0, t9c_sort
    cmp r0, #0xE5
    beq t9c_next
    ldrb r0, [r7, #11]
    tst r0, #0x18
    bne t9c_next
    ldr r0, [r7, #8]
    bic r0, r0, #0xFF000000
    {mov32('r1', 0x545854)}
    cmp r0, r1
    bne t9c_next
    cmp r5, #{MAXL}
    bhs t9c_sort
    add.w r9, r4, #{T_LIST}
    add.w r9, r9, r5, lsl #5
    ldr r0, [r7]
    str.w r0, [r9, #16]
    ldr r0, [r7, #4]
    str.w r0, [r9, #20]
    ldrh r0, [r7, #0x1a]
    ldrh r1, [r7, #0x14]
    orr r0, r0, r1, lsl #16
    str.w r0, [r9, #24]
    ldr r0, [r7, #0x1c]
    bic r0, r0, #0xFF000000
    str.w r0, [r9, #28]
    adds r5, #1
t9c_next:
    adds r7, #32
    b t9c_ent
t9c_sort:
    @ insertion sort by the 8.3 name (bytes 16..23, compared as big-endian words)
    movs r6, #1
t9c_i:
    cmp r6, r5
    bhs t9c_sorted
    mov r7, r6
t9c_j:
    cbz r7, t9c_in
    add.w r0, r4, #{T_LIST}
    add.w r0, r0, r7, lsl #5
    sub.w r1, r0, #32
    ldr r2, [r1, #16]
    rev r2, r2
    ldr r3, [r0, #16]
    rev r3, r3
    cmp r2, r3
    bhi t9c_sw
    bne t9c_in
    ldr r2, [r1, #20]
    rev r2, r2
    ldr r3, [r0, #20]
    rev r3, r3
    cmp r2, r3
    bls t9c_in
t9c_sw:
    movs r2, #0
t9c_w:
    ldr r3, [r0, r2]
    ldr.w ip, [r1, r2]
    str.w ip, [r0, r2]
    str r3, [r1, r2]
    adds r2, #4
    cmp r2, #32
    blo t9c_w
    subs r7, #1
    b t9c_j
t9c_in:
    adds r6, #1
    b t9c_i
t9c_sorted:
    strb r5, [r4, #{T_N}]
    @ each lesson read: its name (NAME= or the file name) and a bad mark
    movs r6, #0
t9c_nm:
    cmp r6, r5
    bhs t9c_done
    mov r0, r6
    bl trload
    add.w r9, r4, #{T_LIST}
    add.w r9, r9, r6, lsl #5
    cmp r0, #0
    it ne
    movne r0, #1
    strb.w r0, [r9, #31]
    add.w r1, r4, #{T_NAME}
    movs r2, #0
t9c_cp:
    ldr r3, [r1, r2]
    str.w r3, [r9, r2]
    adds r2, #4
    cmp r2, #16
    blo t9c_cp
    adds r6, #1
    b t9c_nm
t9c_done:
    movs r0, #0xFF
    strb r0, [r4, #{T_LES}]
    movs r0, #0
    cmp r5, #0
    it eq
    moveq r0, #{E_NOLES}
    strb r0, [r4, #{T_ERR}]
    movs r0, #0
    strh r0, [r4, #{T_ELINE}]
    add sp, #12
    pop {{r4, r5, r6, r7, r8, r9, pc}}

trsp:
    @ 0.9: r7 past spaces and tabs (r0 the next character)
    ldrb r0, [r7]
    cmp r0, #0x20
    beq t9sp_1
    cmp r0, #9
    bne t9sp_out
t9sp_1:
    adds r7, #1
    b trsp
t9sp_out:
    bx lr

trtok:
    @ 0.9: r7 -> r0 the word of up to 4 letters and digits there, letters upper case, packed little-endian; a longer
    @ one is -1, none 0. r7 past it; r1..r3 kept
    push {{r1, r2, r3, lr}}
    movs r0, #0
    movs r1, #0
t9tk_l:
    ldrb r2, [r7]
    sub.w r3, r2, #0x30
    cmp r3, #10
    blo t9tk_ok
    bic r2, r2, #0x20
    sub.w r3, r2, #0x41
    cmp r3, #26
    bhs t9tk_out
t9tk_ok:
    adds r7, #1
    cmp r1, #32
    bhs t9tk_bad
    lsls r2, r1
    orrs r0, r2
    adds r1, #8
    b t9tk_l
t9tk_bad:
    mov.w r0, #-1
    b t9tk_l
t9tk_out:
    pop {{r1, r2, r3, pc}}

trnum:
    @ 0.9: r7 -> r0 the decimal number there, r1 its digits; r7 past it
    push {{r2, r3, lr}}
    movs r0, #0
    movs r1, #0
    movs r3, #10
t9nm_l:
    ldrb r2, [r7]
    subs r2, #0x30
    cmp r2, #10
    bhs t9nm_out
    mla r0, r0, r3, r2
    adds r1, #1
    adds r7, #1
    b t9nm_l
t9nm_out:
    pop {{r2, r3, pc}}

trload:
    @ 0.9: (lesson index) -> r0 0, or the error (T_ERR, its line T_ELINE). Reads the file into BUF (at most TRMAXF - 1
    @ bytes) and parses it (docs/lessons.md): header lines KEY=VALUE (NAME, BPM, SIG, GRID, more than one per line),
    @ rows ROLE: cells (a role again goes on where it ended), '#' comments; then the checks. T_LES = index when good
    push {{r4, r5, r6, r7, r8, r9, r10, r11, lr}}
    sub sp, #12
    str r0, [sp, #4]
    mov r10, r0
    bl trget
    mov r4, r0
    movs r0, #0xFF
    strb r0, [r4, #{T_LES}]
    add.w r9, r4, #{T_LIST}
    add.w r9, r9, r10, lsl #5
    movs r8, #0
    ldr.w r6, [r9, #28]
    bic r6, r6, #0xFF000000
    movw r0, #{TRMAXF - 1}
    cmp r6, r0
    it hi
    movhi r6, r0
    movs r5, #0
t9l_rd:
    cmp r5, r6
    bhs t9l_rok
    add.w r0, r5, #512
    str r0, [sp]
    ldr.w r0, [r9, #24]
    mov r1, r5
    {mov32('r2', BUF)}
    add r2, r5
    mov.w r3, #512
    bl #{READ:#x}
    cmp r0, #0
    it ne
    movne r0, #{E_READ}
    bne t9l_err
    add.w r5, r5, #512
    b t9l_rd
t9l_rok:
    {mov32('r7', BUF)}
    movs r0, #0
    strb r0, [r7, r6]
    @ defaults: the file name, 60 BPM, 4/4, 16 steps a bar; no cells
    add.w r1, r4, #{T_NAME}
    movs r2, #0
t9l_fn:
    add.w r3, r9, r2
    ldrb r3, [r3, #16]
    cmp r3, #0x20
    beq t9l_fne
    strb r3, [r1, r2]
    adds r2, #1
    cmp r2, #8
    blo t9l_fn
t9l_fne:
    strb r0, [r1, r2]
    movs r1, #60
    strh.w r1, [r4, #{T_BPMLO}]
    strh.w r0, [r4, #{T_BPMHI}]
    movs r1, #4
    strb.w r1, [r4, #{T_BEATS}]
    movs r1, #16
    strb.w r1, [r4, #{T_GRID}]
    add.w r1, r4, #{T_CNT}
    str r0, [r1]
    str r0, [r1, #4]
    str r0, [r1, #8]
    add.w r1, r4, #{T_CELLS}
    movs r2, #0
t9l_cz:
    str r0, [r1, r2]
    adds r2, #4
    cmp r2, #{MAXR * MAXS}
    blo t9l_cz
    movs r8, #1
t9l_line:
    bl trsp
    cmp r0, #0
    beq t9l_end
    cmp r0, #13
    beq t9l_eol
    cmp r0, #10
    beq t9l_eol
    cmp r0, #0x23
    beq t9l_skip
t9l_kv:
    bl trtok
    mov r10, r0
    bl trsp
    cmp r10, #0
    beq t9l_syn
    cmp r0, #0x3D
    beq t9l_key
    cmp r0, #0x3A
    beq t9l_row
t9l_syn:
    movs r0, #{E_SYNTAX}
    b t9l_err
t9l_key:
    adds r7, #1
    bl trfind
    cmp r0, #{MAXR}
    beq t9l_name
    cmp r0, #{MAXR + 1}
    beq t9l_bpm
    cmp r0, #{MAXR + 2}
    beq t9l_sig
    cmp r0, #{MAXR + 3}
    beq t9l_grid
t9l_bad:
    movs r0, #{E_NAME}
    b t9l_err
t9l_name:
    bl trsp
    add.w r1, r4, #{T_NAME}
    movs r2, #0
    movs r3, #0
t9l_nc:
    ldrb r0, [r7]
    cmp r0, #0x20
    blo t9l_ne
    adds r7, #1
    cmp r2, #15
    bhs t9l_nc
    strb r0, [r1, r2]
    adds r2, #1
    cmp r0, #0x20
    it ne
    movne r3, r2
    b t9l_nc
t9l_ne:
    movs r0, #0
    strb r0, [r1, r3]
    b t9l_skip
t9l_bpm:
    bl trnum
    cbz r1, t9l_val
    strh.w r0, [r4, #{T_BPMLO}]
    ldrb r0, [r7]
    cmp r0, #0x2D
    bne t9l_more
    adds r7, #1
    bl trnum
    cbz r1, t9l_val
    strh.w r0, [r4, #{T_BPMHI}]
    b t9l_more
t9l_sig:
    bl trnum
    strb.w r0, [r4, #{T_BEATS}]
    ldrb r0, [r7]
    cmp r0, #0x2F
    bne t9l_val
    adds r7, #1
    bl trnum
    cmp r0, #4
    bne t9l_val
    b t9l_more
t9l_grid:
    bl trnum
    cbz r1, t9l_val
    strb.w r0, [r4, #{T_GRID}]
t9l_more:
    bl trsp
    cmp r0, #0x20
    bhs t9l_kv
    b t9l_line
t9l_val:
    movs r0, #{E_VALUE}
    b t9l_err
t9l_row:
    adds r7, #1
    bl trfind
    cmp r0, #{MAXR}
    bhs t9l_bad
    mov r10, r0
    add.w r11, r4, #{T_CELLS}
    add.w r11, r11, r0, lsl #7
t9l_cell:
    ldrb r0, [r7]
    cmp r0, #0x20
    beq t9l_csp
    cmp r0, #9
    beq t9l_csp
    cmp r0, #0x7C
    beq t9l_csp
    cmp r0, #0x20
    blo t9l_line
    adr r2, t9cell
    movs r1, #0
t9l_cf:
    ldrb r3, [r2, r1]
    cmp r3, r0
    beq t9l_cok
    adds r1, #1
    cmp r1, #{len(CELLCH)}
    blo t9l_cf
t9l_cbad:
    movs r0, #{E_CELL}
    b t9l_err
t9l_cok:
    cmp r10, #7
    beq t9l_chh
    cmp r1, #5
    bhs t9l_cbad
t9l_chh:
    add r2, r1
    ldrb r3, [r2, #{len(CELLCH)}]
    add.w r2, r4, #{T_CNT}
    ldrb.w r1, [r2, r10]
    cmp r1, #{MAXS}
    bhs t9l_long
    strb.w r3, [r11, r1]
    adds r1, #1
    strb.w r1, [r2, r10]
t9l_csp:
    adds r7, #1
    b t9l_cell
t9l_skip:
    ldrb r0, [r7]
    cmp r0, #0
    beq t9l_end
    cmp r0, #10
    beq t9l_eol
    adds r7, #1
    b t9l_skip
t9l_eol:
    ldrb r0, [r7]
    cmp r0, #0
    beq t9l_end
    adds r7, #1
    cmp r0, #10
    it eq
    addeq r8, r8, #1
    b t9l_line
t9l_long:
    movs r0, #{E_LONG}
    b t9l_err
t9l_end:
    @ the checks: SIG 1..9 beats, GRID 1..32 a multiple of them; BPM 30..280, the goal (0: none) not below the start;
    @ every row the same length, whole bars, at most MAXBARS
    movs r8, #0
    ldrb.w r0, [r4, #{T_BEATS}]
    subs r1, r0, #1
    cmp r1, #9
    bhs t9l_val
    ldrb.w r1, [r4, #{T_GRID}]
    subs r2, r1, #1
    cmp r2, #32
    bhs t9l_val
    {udiv('r2', 'r1', 'r0')}
    mls r3, r2, r0, r1
    cmp r3, #0
    bne t9l_val
    strb.w r2, [r4, #{T_SPB}]
    ldrh.w r0, [r4, #{T_BPMLO}]
    subs r2, r0, #{TMIN}
    cmp r2, #{TMAX - TMIN + 1}
    bhs t9l_val
    ldrh.w r2, [r4, #{T_BPMHI}]
    cmp r2, #0
    it eq
    moveq r2, r0
    cmp r2, r0
    blo t9l_val
    cmp r2, #{TMAX}
    bhi t9l_val
    strh.w r2, [r4, #{T_BPMHI}]
    add.w r2, r4, #{T_CNT}
    movs r3, #0
    movs r0, #0
t9l_rl:
    ldrb.w ip, [r2, r3]
    cmp.w ip, #0
    beq t9l_rn
    cmp r0, #0
    it eq
    moveq r0, ip
    cmp r0, ip
    bne t9l_rows
t9l_rn:
    adds r3, #1
    cmp r3, #{MAXR}
    blo t9l_rl
    cbnz r0, t9l_have
    movs r0, #{E_EMPTY}
    b t9l_err
t9l_have:
    {udiv('r2', 'r0', 'r1')}
    mls r3, r2, r1, r0
    cbnz r3, t9l_rows
    cmp r2, #{MAXBARS}
    bhi t9l_long
    strb.w r0, [r4, #{T_NSTEPS}]
    strb.w r2, [r4, #{T_NBARS}]
    @ 0.17: the lesson's own GRID, for trnotes (the notes each bar expects: trexp at the bar's end; 0.9 to 0.16
    @ counted them here into T_BEXP)
    strb.w r1, [r4, #{W_GRID}]
    ldr r0, [sp, #4]
    strb r0, [r4, #{T_LES}]
    movs r0, #0
    movs r8, #0
    b t9l_err
t9l_rows:
    movs r0, #{E_ROWS}
t9l_err:
    strb r0, [r4, #{T_ERR}]
    strh r8, [r4, #{T_ELINE}]
    add sp, #12
    pop {{r4, r5, r6, r7, r8, r9, r10, r11, pc}}

trfind:
    @ 0.9: (word r10) -> r0 its index in t9words (roles 0..11, then NAME BPM SIG GRID), 16 when none. r1, r2 change
    adr r1, t9words
    movs r0, #0
t9f_l:
    ldr.w r2, [r1, r0, lsl #2]
    cmp r2, r10
    beq t9f_out
    adds r0, #1
    cmp r0, #16
    blo t9f_l
t9f_out:
    bx lr

    .align 2
t9words:
    .byte {', '.join(str(b) for b in TRWORDS_BIN)}
t9vlab:
    .byte {', '.join(str(b) for b in VLAB_BIN)}
t9cell:
    .byte {', '.join(str(b) for b in CELLCH.encode() + bytes(CELLCODE))}
t9vel:
    .byte {', '.join(str(b) for b in VEL9)}
{labels}    .align 2
"""

ASM0 = f"""
    b.w capture
    b.w post
    b.w inshook
    b.w flush
    b.w evlog
    b.w velhook
    b.w vdraw
    b.w vstage
    b.w vloop
    b.w banner
    b.w mclick
    b.w hhcal
    b.w senstext
    b.w kgnext
    b.w kgprev
    b.w kgsel
    b.w lctext
    b.w lbtext
    b.w ledisr
    b.w ledtap
    b.w ledsoff
    b.w ledusb
    b.w usbrx
    b.w dinrx
    b.w pan0
    b.w pan6
    b.w pan5
    b.w keyscan
    b.w moutb
    b.w mouts
    b.w mmenter
    b.w mmfull
    b.w mmcur
{{MXCODE}}
{{TRCODE}}
{{MMCODE}}

capture:
    cmp r5, #3
    blt cap_dir
    push {{r0, r1, r2, r3, lr}}
    adr r0, ordname
    movs r1, #0
cap_loop:
    ldrb r2, [r4, r1]
    ldrb r3, [r0, r1]
    cmp r2, r3
    bne cap_done
    adds r1, #1
    cmp r1, #11
    blt cap_loop
    bl lsget
    adds r0, #0x0c
    {mov32('r1', MAGIC)}
    str r1, [r0]
    ldrh r1, [r4, #0x1a]
    ldrh r2, [r4, #0x14]
    orr r1, r1, r2, lsl #16
    str r1, [r0, #4]
    ldr r2, [r4, #0x1c]
    str r2, [r0, #8]
    movs r3, #0x30
    strb r3, [r0, #12]
    movs r3, #0
    strh r3, [r0, #0x0e]
    movs r0, #0x43
    bl log
cap_done:
    pop {{r0, r1, r2, r3}}
    add sp, #4
    {mov32('lr', SKIP_TO | 1)}
cap_known:
    bx lr
cap_dir:
    @ 0.9: a folder (type 0) named TRAIN: its first cluster, for the lesson list (trscan)
    cmp r5, #0
    bne cap_known
    push {{r0, r1, r2, r3, lr}}
    adr r0, trname
    movs r1, #0
cd_loop:
    ldrb r2, [r4, r1]
    ldrb r3, [r0, r1]
    cmp r2, r3
    bne cd_out
    adds r1, #1
    cmp r1, #11
    blo cd_loop
    {mov32('r0', TR + T_TCM)}
    {mov32('r1', TCMAGIC)}
    str r1, [r0]
    ldrh r1, [r4, #0x1a]
    ldrh r2, [r4, #0x14]
    orr r1, r1, r2, lsl #16
    str r1, [r0, #4]
cd_out:
    pop {{r0, r1, r2, r3, pc}}

    .align 2
ordname:
    .ascii "ORDER   TXT"
    .byte 0
    .align 2
trname:
    .ascii "TRAIN      "
    .byte 0

post:
    push {{r4, lr}}
    @ 0.9: the TRAIN folder is looked for again in this scan
    {mov32('r0', TR + T_TCM)}
    movs r1, #0
    str r1, [r0]
    bl lsget
    ldrb r1, [r0, #0x18]
    bl l2count
    movs r0, #0x50
    bl log
    bl #{OPENKITS:#x}
    mov r4, r0
    bl lsget
    ldrb r1, [r0, #0x18]
    bl l2count
    movs r0, #0x53
    bl log
    bl lsget
    ldrb r1, [r0, #10]
    orr r1, r1, #2
    strb r1, [r0, #10]
    mov r0, r4
    pop {{r4, pc}}

inshook:
    push {{r0, r1, r4, lr}}
    mov r4, r0
    bl #{INSERT:#x}
    str r0, [sp]
    cmp r4, #2
    bne ih_out
    ldr r1, [sp, #4]
    ldrh.w r2, [r1, #0x108]
    cmp r2, #1
    bne ih_out
    ldrh.w r2, [r1, #0x10e]
    movs r1, #1
    movs r0, #0x52
    bl log
    bl lsget
    ldrb r1, [r0, #10]
    orr r1, r1, #2
    strb r1, [r0, #10]
ih_out:
    pop {{r0, r1, r4, pc}}

flush:
    push {{r4, r5, r6, r7, r8, lr}}
    bl #{PKTICK:#x}
    bl lsget
    mov r7, r0
    ldrb r0, [r7, #10]
    tst r0, #1
    bne fl_booted
    orr r0, r0, #1
    strb r0, [r7, #10]
    @ 0.4: the start-up kit state, on the first main-loop pass (before any ORDER.TXT read)
    {mov32('r1', SK)}
    movs r0, #0
    str r0, [r1]
    movs r0, #0x42
    movw r1, #{VER}
    ldrb r2, [r7, #9]
    bl log
fl_booted:
    @ the ORDER.TXT read does not wait for the log: with no host reading the USB port the
    @ busy flag never clears, and 0.2B..0.3G then never sorted (0.3H)
    ldrb r0, [r7, #10]
    tst r0, #2
    beq fl_log
    bl orderread
    cbnz r0, fl_log
    ldrb r0, [r7, #10]
    bic r0, r0, #2
    strb r0, [r7, #10]
fl_log:
    {mov32('r0', BUSY)}
    ldrb r0, [r0]
    cbnz r0, fl_out
    ldrh r4, [r7, #6]
    ldrh r5, [r7, #4]
fl_send:
    @ 0.6: a reply-ring message left open by the last transfer is finished first; then the log ring; then, once
    @ that is empty, the reply ring. So messages of the two never interleave
    {mov32('r6', SENDBUF)}
    movs r3, #0
    bl mxget
    mov r8, r0
    ldrb r0, [r8, #0x3e]
    cbz r0, fl_copy
    movs r0, #1
    bl rrcopy
    ldrb r0, [r8, #0x3e]
    cbnz r0, fl_go
fl_copy:
    cmp r4, r5
    beq fl_rr
    cmp r3, #{SENDN}
    bhs fl_go
    {mov32('r0', RING)}
    ldr.w r0, [r0, r4, lsl #2]
    str r0, [r6, r3]
    adds r3, #4
    adds r4, #1
    cmp r4, #{N}
    it hs
    movhs r4, #0
    b fl_copy
fl_rr:
    movs r0, #0
    bl rrcopy
fl_go:
    strh r4, [r7, #6]
    cbz r3, fl_out
    mov r5, r3
    {mov32('r0', BUSY)}
    movs r1, #1
    strb r1, [r0]
    movs r0, #0x18
    bl #{IRQOFF:#x}
    movs r0, #0x81
    mov r1, r6
    mov r2, r5
    bl #{EPWRITE:#x}
    movs r0, #0x18
    bl #{IRQON:#x}
fl_out:
    pop {{r4, r5, r6, r7, r8, pc}}

l2count:
    push {{r0, r1, lr}}
    {mov32('r0', DIRCTX)}
    ldr.w r0, [r0, #0x218]
    movw r2, #0xffff
    cbz r0, l2_out
    ldrh.w r2, [r0, #0x108]
l2_out:
    pop {{r0, r1, pc}}

lsget:
    {mov32('r0', LS)}
    ldr r1, [r0]
    {mov32('r2', LMAGIC)}
    cmp r1, r2
    bne ls_init
    ldrh r1, [r0, #4]
    cmp r1, #{N}
    bhs ls_init
    ldrh r1, [r0, #6]
    cmp r1, #{N}
    bhs ls_init
    bx lr
ls_init:
    str r2, [r0]
    movs r1, #0
    str r1, [r0, #4]
    str r1, [r0, #8]
    str r1, [r0, #0x0c]
    strh r1, [r0, #0x1a]
    movs r1, #2
    strb r1, [r0, #10]
    bx lr

log:
    push {{r0, r1, r2, r3, r4, r5, r6, r7, lr}}
    sub sp, #16
    mov r4, r0
    mov r5, r1
    mov r6, r2
    bl lsget
    ldrb r3, [r0, #8]
    adds r3, #1
    and r3, r3, #0x7f
    strb r3, [r0, #8]
    movs r0, #0xf0
    strb r0, [sp]
    movs r0, #0x7d
    strb r0, [sp, #1]
    movs r0, #0x53
    strb r0, [sp, #2]
    strb r3, [sp, #3]
    and r0, r4, #0x7f
    strb r0, [sp, #4]
    ubfx r0, r5, #14, #2
    strb r0, [sp, #5]
    ubfx r0, r5, #7, #7
    strb r0, [sp, #6]
    and r0, r5, #0x7f
    strb r0, [sp, #7]
    ubfx r0, r6, #14, #2
    strb r0, [sp, #8]
    ubfx r0, r6, #7, #7
    strb r0, [sp, #9]
    and r0, r6, #0x7f
    strb r0, [sp, #10]
    movs r0, #0xf7
    strb r0, [sp, #11]
    mov r0, sp
    movs r1, #12
    bl emit
    add sp, #16
    pop {{r0, r1, r2, r3, r4, r5, r6, r7, pc}}

emit:
    push {{r4, r5, r6, r7, lr}}
    mov r4, r0
    mov r5, r1
    bl lsget
    mov r7, r0
    adds r0, r5, #2
    movs r1, #171
    mul r6, r0, r1
    lsrs r6, r6, #9
    ldrh r0, [r7, #4]
    ldrh r1, [r7, #6]
    subs r1, r1, r0
    subs r1, #1
    it mi
    addmi r1, #{N}
    cmp r1, r6
    bhs em_go
    ldrb r0, [r7, #9]
    cmp r0, #255
    it lo
    addlo r0, #1
    strb r0, [r7, #9]
    b em_out
em_go:
    ldrh r6, [r7, #4]
em_loop:
    cbz r5, em_done
    bl mkpk
    {mov32('r0', RING)}
    str.w r2, [r0, r6, lsl #2]
    adds r6, #1
    cmp r6, #{N}
    it hs
    movhs r6, #0
    add r4, r3
    subs r5, r5, r3
    b em_loop
em_done:
    strh r6, [r7, #4]
em_out:
    pop {{r4, r5, r6, r7, pc}}

mkpk:
    @ (r4 = the bytes, r5 = how many are left, 1 or more) -> r2 the next USB-MIDI packet (code index 4: three bytes of a
    @ message that goes on, 5..7: its last one to three), r3 the bytes it takes; r0 changes. emit and remit (0.9 clean:
    @ shared, 0.6 to 0.9 had a copy in each)
    movs r3, #3
    cmp r5, #3
    it lo
    movlo r3, r5
    movs r2, #4
    cmp r5, #3
    it ls
    addls r2, r2, r3
    ldrb r0, [r4]
    orr r2, r2, r0, lsl #8
    cmp r3, #2
    blo mk_out
    ldrb r0, [r4, #1]
    orr r2, r2, r0, lsl #16
    cmp r3, #3
    blo mk_out
    ldrb r0, [r4, #2]
    orr r2, r2, r0, lsl #24
mk_out:
    bx lr

orderread:
    @ 0.5 (0.2B..0.4A sorted the card kits here by NAME=PRIORITY lines; those lines are ignored now): after a
    @ rebuild, reads KITS/ORDER.TXT for its @LOCK line (skparse, on the list in the stock order), once a boot:
    @ with the start-up kit settled (SK state not 0) the record is dropped unread. -> r0 1 while the read waits
    push {{r4, r5, r6, r7, r8, r9, r10, r11, lr}}
    sub sp, #12
    bl lsget
    adds r0, #0x0c
    ldr r1, [r0]
    {mov32('r2', MAGIC)}
    cmp r1, r2
    bne s_out
    {mov32('r2', SK)}
    ldrb r2, [r2]
    cbz r2, s_rec
    movs r1, #0
    str r1, [r0]
    b s_out
s_rec:
    movs r1, #0x31
    strb r1, [r0, #12]
    ldr r6, [r0, #8]
    cbnz r6, s_have
    movs r1, #0
    str r1, [r0]
    b s_out
s_have:
    mov.w r1, #512
    str r1, [sp]
    ldr r0, [r0, #4]
    movs r1, #0
    {mov32('r2', BUF)}
    mov.w r3, #512
    bl #{READ:#x}
    mov r9, r0
    bl lsget
    ldrh r2, [r0, #0x1a]
    cmp r9, #{BUSY_RC}
    bne s_tried
    adds r2, #1
    strh r2, [r0, #0x1a]
    movw r1, #{MAX_TRIES}
    cmp r2, r1
    blo s_pend
s_tried:
    movs r1, #0
    str r1, [r0, #0x0c]
    strh r1, [r0, #0x1a]
    movs r1, #0x32
    strb r1, [r0, #0x18]
    mov r1, r9
    movs r0, #0x45
    bl log
    cmp r9, #0
    bne s_out
    bl lsget
    movs r2, #0x33
    strb r2, [r0, #0x18]
    movw r1, #511
    cmp r6, r1
    it hi
    movhi r6, r1
    {mov32('r0', BUF)}
    movs r1, #0
    strb r1, [r0, r6]
    {mov32('r0', DIRCTX)}
    ldr.w r4, [r0, #0x218]
    cbz r4, s_out
    ldrh.w r5, [r4, #0x108]
    cbz r5, s_out
    cmp r5, #256
    bhi s_out
    bl lsget
    movs r2, #0x34
    strb r2, [r0, #0x18]
    bl skparse
s_out:
    movs r0, #0
s_ret:
    add sp, #12
    pop {{r4, r5, r6, r7, r8, r9, r10, r11, pc}}
s_pend:
    movs r0, #1
    b s_ret

evlog:
    @ at the key dispatcher (r4 = the event): the play view's keys, then the stock routine. 0.2G to 0.9 also logged
    @ every event's bytes (I, J)
    push {{r4, lr}}
    bl vkey
    pop.w {{r4, lr}}
    {mov32('ip', KEYNEXT | 1)}
    bx ip

entry:
    add.w r1, r0, r0, lsl #1
    add.w r1, r1, r0, lsl #3
    add.w r0, r4, #0x158
    add.w r0, r0, r1, lsl #2
    bx lr

skparse:
    @ 0.4: once a boot, after the first read of ORDER.TXT (r4 = the kit list, BUF its text): a line '@LOCK=NAME'
    @ (any case, spaces around '='; NAME as the kit file name, without .KIT) gives the start-up kit: its number
    @ is 10 + its place in the card list (0.5: the stock order, by file name). '@' logged; SK state 1 (the request, from vloop) or 5
    push {{r4, r5, r6, r7, lr}}
    {mov32('r0', SK)}
    ldrb r1, [r0]
    cmp r1, #0
    bne skp_out
    {mov32('r5', BUF)}
skp_line:
    ldrb r1, [r5]
    cmp r1, #0
    beq skp_none
    cmp r1, #32
    bhi skp_at
    adds r5, #1
    b skp_line
skp_at:
    ldrb r1, [r5, #0]
    sub.w r2, r1, #0x61
    cmp r2, #25
    it ls
    subls r1, #0x20
    cmp r1, #64
    bne skp_skip
    ldrb r1, [r5, #1]
    sub.w r2, r1, #0x61
    cmp r2, #25
    it ls
    subls r1, #0x20
    cmp r1, #76
    bne skp_skip
    ldrb r1, [r5, #2]
    sub.w r2, r1, #0x61
    cmp r2, #25
    it ls
    subls r1, #0x20
    cmp r1, #79
    bne skp_skip
    ldrb r1, [r5, #3]
    sub.w r2, r1, #0x61
    cmp r2, #25
    it ls
    subls r1, #0x20
    cmp r1, #67
    bne skp_skip
    ldrb r1, [r5, #4]
    sub.w r2, r1, #0x61
    cmp r2, #25
    it ls
    subls r1, #0x20
    cmp r1, #75
    bne skp_skip
    adds r5, #5
skp_sp1:
    ldrb r1, [r5]
    cmp r1, #32
    bne skp_eq
    adds r5, #1
    b skp_sp1
skp_eq:
    cmp r1, #0x3d
    bne skp_skip
    adds r5, #1
skp_sp2:
    ldrb r1, [r5]
    cmp r1, #32
    bne skp_name
    adds r5, #1
    b skp_sp2
skp_name:
    ldrh.w r6, [r4, #0x10e]
    movs r7, #0
skp_walk:
    movw r1, #0xffff
    cmp r6, r1
    beq skp_miss
    cmp r7, #{MAXKIT - 10}
    bhs skp_miss
    mov r0, r6
    bl entry
    add.w ip, r0, #0xd
    movs r3, #0
skp_cmp:
    ldrb.w r1, [ip, r3]
    ldrb r2, [r5, r3]
    cmp r3, #12
    beq skp_kend
    cbz r1, skp_kend
    cmp r1, #0x2e
    beq skp_kend
    sub.w r6, r1, #0x61
    cmp r6, #25
    it ls
    subls r1, #0x20
    sub.w r6, r2, #0x61
    cmp r6, #25
    it ls
    subls r2, #0x20
    cmp r1, r2
    bne skp_next
    adds r3, #1
    b skp_cmp
skp_kend:
    cmp r2, #32
    bls skp_hit
    cmp r2, #0x2e
    beq skp_hit
skp_next:
    ldrh r6, [r0, #0x2a]
    adds r7, #1
    b skp_walk
skp_hit:
    adds r7, #10
    {mov32('r0', SK)}
    movs r1, #1
    strb r1, [r0]
    strb r7, [r0, #1]
    {mov32('r1', SECS)}
    ldrb r1, [r1]
    strb r1, [r0, #2]
    movs r1, #1
    adds r2, r7, #1
    b skp_log
skp_miss:
    movs r1, #2
    b skp_no
skp_skip:
    ldrb r1, [r5]
    cmp r1, #0
    beq skp_none
    adds r5, #1
    cmp r1, #10
    bne skp_skip
    b skp_line
skp_none:
    @ no '@LOCK' line: nothing logged (the ring keeps room for the list dump)
    {mov32('r0', SK)}
    movs r2, #5
    strb r2, [r0]
    b skp_out
skp_no:
    {mov32('r0', SK)}
    movs r2, #5
    strb r2, [r0]
    movs r2, #0
skp_log:
    movs r0, #{SKTAGP}
    bl log
skp_out:
    pop {{r4, r5, r6, r7, pc}}

skpoll:
    @ 0.4: once a vloop pass while the start-up kit is on its way (SK state 1..3). 1: ask the stock for the kit
    @ (KITREQ) until it takes the request (KREQ = 1, 2, number); 1 and 2 give up after SKWAIT SECS steps, and move
    @ to 3 once the kit number is the one asked for. 3: once that kit has loaded (flag 3) the lock goes on (so the
    @ gates never stand in the request's way); a kit change before that gives up. '#' logs the outcome
    push {{r4, r5, r6, lr}}
    {mov32('r4', SK)}
    ldrb r0, [r4]
    cmp r0, #1
    blo sk_out
    cmp r0, #3
    bhi sk_out
    {mov32('r6', KITP)}
    ldr r6, [r6]
    cmp r6, #0
    beq sk_out
    add.w r5, r6, #0x7000
    ldrb.w r1, [r5, #0xec4]
    ldrb r2, [r4, #1]
    cmp r0, #3
    beq sk_load
    cmp r1, r2
    beq sk_sel
    {mov32('r1', SECS)}
    ldrb r1, [r1]
    ldrb r3, [r4, #2]
    subs r1, r1, r3
    and r1, r1, #0xff
    cmp r1, #{SKWAIT}
    bhs sk_give
    cmp r0, #2
    beq sk_out
    mov r0, r2
    bl #{KITREQ:#x}
    {mov32('r1', KREQ)}
    ldrb r2, [r1]
    cmp r2, #1
    bne sk_out
    ldrb r2, [r1, #1]
    cmp r2, #2
    bne sk_out
    ldrb r2, [r1, #2]
    ldrb r3, [r4, #1]
    cmp r2, r3
    bne sk_out
    movs r0, #2
    strb r0, [r4]
    b sk_out
sk_sel:
    movs r0, #3
    strb r0, [r4]
    b sk_out
sk_load:
    cmp r1, r2
    bne sk_abort
    ldrb r0, [r6, #8]
    cmp r0, #3
    bne sk_out
    bl lkget
    ldrb r1, [r0]
    orr r1, r1, #1
    strb r1, [r0]
    movs r0, #4
    strb r0, [r4]
    movs r1, #1
    b sk_log
sk_abort:
    movs r1, #2
    b sk_end
sk_give:
    movs r1, #0
sk_end:
    movs r0, #5
    strb r0, [r4]
sk_log:
    ldrb r2, [r4, #1]
    adds r2, #1
    movs r0, #{SKTAGO}
    bl log
    ldrb r0, [r4]
    cmp r0, #4
    bne sk_out
    @ locked: the stock kit line again with the view off on home (its 'L')
    bl vsget
    ldrb r0, [r0, #4]
    cbnz r0, sk_out
    {mov32('r0', PAGE)}
    ldrb r0, [r0]
    cbnz r0, sk_out
    bl #{KITLINE:#x}
sk_out:
    pop {{r4, r5, r6, pc}}


sbsync:
    @ 0.3V: SARR[channel] = the table's sensitivity (SENSTAB + 8 x channel + 1), plus SBOOST at most SMAX while
    @ the boost is on and the value is a level (14..28); the scan reads SARR, the stock screens and the
    @ save path the table, which is never written here
    push {{r4, lr}}
    {mov32('r0', SENSTAB + 1)}
    {mov32('r1', SARR)}
    {mov32('r2', SBON)}
    ldrb r4, [r2]
    movs r2, #0
sb_l:
    ldrb.w r3, [r0, r2, lsl #3]
    cbz r4, sb_st
    cmp r3, #14
    blo sb_st
    cmp r3, #{SMAX}
    bhi sb_st
    adds r3, #{SBOOST}
    cmp r3, #{SMAX}
    it hi
    movhi r3, #{SMAX}
sb_st:
    strb r3, [r1, r2]
    adds r2, #1
    cmp r2, #17
    blo sb_l
    pop {{r4, pc}}

vsget:
    {mov32('r0', VS)}
    ldr r1, [r0]
    {mov32('r2', VMAGIC)}
    cmp r1, r2
    it eq
    bxeq lr
    str r2, [r0]
    movs r1, #2
    str r1, [r0, #4]
    movs r1, #0
    str r1, [r0, #8]
    str r1, [r0, #12]
    str r1, [r0, #16]
    str r1, [r0, #20]
    str r1, [r0, #24]
    str r1, [r0, #28]
    str r1, [r0, #32]
    str r1, [r0, #36]
    str r1, [r0, #40]
    str r1, [r0, #44]
    add.w r2, r0, #{VS2 - VS}
    movs r3, #16
vg_z2:
    str r1, [r2], #4
    subs r3, #1
    bne vg_z2
    {mov32('r2', SBARM)}
    strh r1, [r2]
    strb r1, [r2, #2]
    strh r1, [r2, #3]
    strh r1, [r2, #5]
    movs r3, #0xFF
    strb r3, [r2, #7]
    strb r1, [r2, #8]
    strb r1, [r2, #9]
    strb r1, [r2, #10]
    strb r1, [r2, #11]
    strb r1, [r2, #12]
    strb r1, [r2, #13]
    {mov32('r2', LOCK)}
    str r1, [r2]
    bx lr

velhook:
    push {{r4, r5, r6, lr}}
    mov r5, r0
    bl #{VEL:#x}
    mov r4, r0
    @ 0.10: a hit inject's velocity in place of the curve's (bit 7 marks it used)
    {mov32('r1', X10 + X_OVR)}
    ldrb r2, [r1]
    cbz r2, vh_inj
    orr r3, r2, #0x80
    strb r3, [r1]
    and r4, r2, #0x7f
vh_inj:
    @ 0.18: the velocity curve (0.14: full level): the sound, MIDI out, the bars and the layer get the curve's value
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
    ldrb r1, [r1, #8]
    cmp r1, #2
    beq vh_out
vh_kit:
    {mov32('r1', PADP)}
    ldr r1, [r1]
    ldrb.w r1, [r1, #0x20c]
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
    adds r0, #8
    strb r6, [r0, r1]
    b vh_out
vh_grp:
    @ inputs 8, 9 Ext 1; 10 Ext 2; 11 Kick; 12..16 Hi-Hat -> VS + 40 + 0..3. 0.18: Ext 1's zones (8, 9) marked in
    @ TR + EXM: the zone hit, and the other as well when it was hit EXRS ticks or less before (a rimshot); 9 (the rim)
    @ into TR + RIMV and the tile's number, not VS + 40, so a dual-zone Ext 1 shows the head and the rim apart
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
    strbhs r1, [r0, #44]
    subs r1, #8
    cmp r1, #4
    it hs
    movhs r1, #4
    cmp r1, #0
    it ne
    subne r1, #1
    adds r0, #40
    strb r6, [r0, r1]
    @ 0.12A: Ext1, Ext2: the velocity as hit, for the tile's number (VS + 40.. fades with the bar)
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
vctab:
    .byte {', '.join(str(b) for b in VCTAB_BIN)}
    .align 1

hatpad:
    @ (event, velocity), 0.3R: a pad in HAT mode plays a hi-hat location (input 12..16) from its own event
    @ slot (EVSLOT + 32 x pad). Its cell gets the velocity and the hit tempo, and VS2 + 63 = pad + 1 |
    @ (input - 12) << 4 makes the cell show that location's role; a change logs Z(pad + 1, input)
    push {{r4, r5, r6, lr}}
    mov r6, r1
    {mov32('r3', EVSLOT)}
    subs r2, r0, r3
    cmp r2, #256
    bhs hp_out
    tst r2, #31
    bne hp_out
    lsrs r4, r2, #5
    {mov32('r1', PADP)}
    ldr r1, [r1]
    ldrb.w r5, [r1, #0x20c]
    subs r5, #12
    cmp r5, #5
    bhs hp_out
    {mov32('r0', VS + 8)}
    strb r6, [r0, r4]
    mov r0, r4
    bl hitbpm
    adds r1, r4, #1
    orr r1, r1, r5, lsl #4
    {mov32('r3', VS2 + 63)}
    strb r1, [r3]
hp_out:
    pop {{r4, r5, r6, pc}}

now:
    @ () -> timer ticks since power-on: 0x10006030 x 2000 + 0x1000602C (about 0.5 ms each)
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
    @ Metronome on with a beat click in the last 8000 ticks (0.4A): the hit snaps to the nearest 16th of the grid the
    @ click and the tempo make; the value is the count it landed on (beat in the bar x 4 + 16th, bits 10-15) and the
    @ surplus in ms (bits 0-9, signed), out of time past min(TOL_MAX_MS, TOL_PCT % of a 16th). Otherwise, when the group's last hit is still within
    @ HITWIN, the tempo between the two, 120000 / ticks, shown if 30..300 BPM
    push {{r4, r5, r6, r7, r8, lr}}
    cmp r0, #12
    bhs hb_out
    mov r4, r0
    cmp r0, #8
    blo hb_g
    {mov32('r1', VS2 + 55)}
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
    {mov32('r2', METRO)}
    ldrb r2, [r2]
    cmp r2, #1
    bne hb_bpm
    ldr r2, [r5, #56]
    subs.w r8, r7, r2
    it mi
    movmi.w r8, #0
    movw r2, #8000
    cmp r8, r2
    bhs hb_bpm
    {mov32('r2', TEMPO)}
    ldrh r2, [r2]
    cmp r2, #30
    blo hb_bpm
    @ x = ticks since the click x BPM; a 16th (30000 / BPM ticks) is 30000 of x. k = the nearest 16th, the rest
    @ -15000..14999 of x, in ms rest / (2 x BPM), rounded half away from 0
    mul r0, r8, r2
    movw r1, #30000
    movw r12, #15000
    add.w r3, r0, r12
    {udiv('r3', 'r3', 'r1')}
    mls r0, r3, r1, r0
    lsls r1, r2, #1
    cmp r0, #0
    ite lt
    rsblt r12, r0, #0
    movge r12, r0
    add r12, r2
    {udiv('r12', 'r12', 'r1')}
    @ the limit: the window (0.11: tolms, by the setting; NORMAL is 0.4A's min(TOL_MAX_MS, TOL_PCT % of a 16th))
    mov r1, r0
    mov r0, r2
    bl tolms
    cmp r12, r0
    mov r0, r1
    mov.w r1, #13
    it hi
    orrhi r1, r1, #2
    cmp r0, #0
    it lt
    rsblt r12, r12, #0
    @ 0.11: into free play's drift of the bar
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
hb_out:
    pop {{r4, r5, r6, r7, r8, pc}}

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
    pop {{r4, r5, r6, pc}}

bpmof:
    @ (group) -> r0 the value its first line shows on the right (0.4A: a count and surplus as stored; a mean interval becomes
    @ 120000 / mean BPM, 0 outside 30..300), r1 its flags (bit 0 clear: show '0')
    {mov32('r2', VS2)}
    add.w r3, r2, #44
    ldrb r1, [r3, r0]
    tst r1, #1
    beq bo_none
    adds r2, #22
    tst r1, #4
    beq bo_bpm
    ldrh.w r0, [r2, r0, lsl #1]
    bx lr
bo_bpm:
    ldrh.w r0, [r2, r0, lsl #1]
    cbz r0, bo_none
    {mov32('r2', 120000)}
    {udiv('r0', 'r2', 'r0')}
    cmp r0, #30
    blo bo_none
    movw r2, #300
    cmp r0, r2
    bhi bo_none
    bx lr
bo_none:
    movs r0, #0
    movs r1, #0
    bx lr

pvel:
    @ 0.12A: (value 0..999, right x, y) the number right-aligned as pbpm draws it -> r0 as pbpm
    push {{r4, r5, r6, lr}}
    sub sp, #8
    mov r5, r1
    mov r6, r2
    movs r3, #0
    b pb_num
pbpm:
    @ (group, right x, y): its hit tempo (or, 0.4A, its count and surplus) right-aligned to the right x -> r0 = the right x left for the role
    @ (4 px before the number); '0' when it has none (0.3P)
    push {{r4, r5, r6, lr}}
    sub sp, #8
    mov r5, r1
    mov r6, r2
    bl bpmof
    movs r3, #0
    tst r1, #1
    it eq
    moveq r0, #0
    tst r1, #4
    beq pb_num
    @ 0.4A: the count and the surplus: '2& +6', '1 -3', '3e +41', '4a 0'
    lsrs r2, r0, #10
    and r1, r2, #3
    lsrs r2, r2, #2
    adds r2, #0x31
    strb.w r2, [sp, r3]
    adds r3, #1
    cbz r1, pb_sp
    lsls r1, r1, #3
    {mov32('r12', 0x61266500)}
    lsr.w r2, r12, r1
    strb.w r2, [sp, r3]
    adds r3, #1
pb_sp:
    movs r2, #0x20
    strb.w r2, [sp, r3]
    adds r3, #1
    sbfx r0, r0, #0, #10
    cmp r0, #0
    beq pb_num
    ite lt
    movlt r2, #0x2d
    movge r2, #0x2b
    strb.w r2, [sp, r3]
    adds r3, #1
    cmp r0, #0
    it lt
    rsblt r0, r0, #0
pb_num:
    movs r1, #100
    {udiv('r2', 'r0', 'r1')}
    mls r0, r2, r1, r0
    cbz r2, pb_t
    adds r2, #0x30
    strb.w r2, [sp, r3]
    adds r3, #1
    movs r1, #10
    {udiv('r2', 'r0', 'r1')}
    mls r0, r2, r1, r0
    b pb_t2
pb_t:
    movs r1, #10
    {udiv('r2', 'r0', 'r1')}
    mls r0, r2, r1, r0
    cbz r2, pb_u
pb_t2:
    adds r2, #0x30
    strb.w r2, [sp, r3]
    adds r3, #1
pb_u:
    adds r0, #0x30
    strb.w r0, [sp, r3]
    adds r3, #1
    movs r0, #0
    strb.w r0, [sp, r3]
    movs r0, #0
    movs r1, #200
    mov r2, sp
    bl ptext
    subs r4, r5, r0
    adds r0, r4, #1
    mov r1, r6
    mov r2, sp
    bl ptext
    subs r0, r4, #3
    add sp, #8
    pop {{r4, r5, r6, pc}}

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
    bl bpmof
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

mclick:
    @ 0.3P: entered by b.w from MCLICK, the metronome's sequencer callback (r0, r1 = its slot); notes a click,
    @ then runs the callback's own first instruction and goes on
    push {{r0, r1, r2, r3, r4, lr}}
    bl mcheck
    pop {{r0, r1, r2, r3, r4, lr}}
    push.w {{r4, r5, r6, r7, r8, lr}}
    {mov32('ip', (MCLICK + 4) | 1)}
    bx ip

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
    @ 0.3X: (raw, full width) -> r0 = the pedal bar's fill: 0 from the rest reference less PJIT (0.3Y; 0.3X: 4 %; at least PSPAN as
    @ the reference) up, full at the lowest steady reading (HHLOW, 0 until one was seen) and below, linear
    @ between. 0.3Z: a reading of HHNOPED or more (no pedal) is no travel: 0. Changes r0..r3
    push {{r4, lr}}
    cmp r0, #{HHNOPED}
    bhs pf_zero
    {mov32('r2', VS2 + 62)}
    ldrb r2, [r2]
    cmp r2, #{PSPAN}
    it lo
    movlo r2, #{PSPAN}
    subs r2, r2, #{PJIT}
    {mov32('r3', HHLOW)}
    ldrb r3, [r3]
    cmp r3, r2
    it hs
    movhs r3, #0
    cmp r0, r2
    bhs pf_zero
    cmp r0, r3
    bls pf_full
    subs r4, r2, r0
    muls r4, r1
    subs r2, r2, r3
    {udiv('r0', 'r4', 'r2')}
    pop {{r4, pc}}
pf_zero:
    movs r0, #0
    pop {{r4, pc}}
pf_full:
    mov r0, r1
    pop {{r4, pc}}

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

tempo_rpt:
    @ 0.3Z: (r4 = VS) with the view on home and the metronome on, a lone Up or Down held (KEYS, no other key)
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
    ldrb r1, [r4, #4]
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
    strb r0, [r4, #7]
    and r2, r2, #0x7F
    cmp r2, #1
    bne rp_dn
    bl #{TEMPOUP:#x}
    pop {{r5, pc}}
rp_dn:
    bl #{TEMPODN:#x}
rp_out:
    pop {{r5, pc}}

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

senstext:
    @ 0.3Z: replaces the 'bl 0x10D0A' of the home screen's SENS field (SENSTEXT in 0x11590: x, right edge, y, r3 =
    @ 'SENS: 0n' on the caller's stack, n = (table - 12) / 2). While the boost is on and n is a level (1..8) it
    @ draws n + 3 at most 8 and a '+' after it; the table, the edits (0x17A64 and its siblings) and the save read
    @ the table and never this text. Otherwise the cell after the number is drawn blank, not inverted, so a '+'
    @ from before goes
    push {{r4, r5, r6, r7, r8, lr}}
    mov r4, r0
    mov r5, r1
    mov r6, r2
    mov r7, r3
    ldrb r0, [r7, #7]
    subs r0, #0x30
    {mov32('r1', SBON)}
    ldrb r1, [r1]
    cbz r1, st_plain
    subs r1, r0, #1
    cmp r1, #8
    bhs st_plain
    adds r0, #{SBOOST // 2}
    cmp r0, #8
    it hi
    movhi r0, #8
    adds r0, #0x30
    strb r0, [r7, #7]
    movs r0, #0x2B
    strb r0, [r7, #8]
    movs r0, #0
    strb r0, [r7, #9]
    b st_draw
st_plain:
    {mov32('r8', FONTST)}
    ldrb r0, [r8, #4]
    movs r1, #0x20
    push {{r0, r1}}
    movs r0, #0
    strb r0, [r8, #4]
    add.w r0, r4, #64
    mov r1, r5
    mov r2, r6
    add r3, sp, #4
    bl #{TEXT:#x}
    ldr r0, [sp]
    strb r0, [r8, #4]
    add sp, #8
st_draw:
    mov r0, r4
    mov r1, r5
    mov r2, r6
    mov r3, r7
    bl #{TEXT:#x}
    pop {{r4, r5, r6, r7, r8, pc}}

mcheck:
    @ (slot, sequencer slot): does this call send the click? As the callback decides: with the first-click flag
    @ (+0x13), when MSTATE + 4 is clear; otherwise when the position (+0xC x +0xE + +8) is a multiple of the
    @ ticks per click (MSEQ + 4). Every click counts in VS2 + 60. 0.4A: only a beat click sets the grid: its time
    @ into VS2 + 56 and its beat in the bar into MBEAT. The first-click flag is beat 0 (the callback resets MSEQ);
    @ with the accent (MSTATE + 3 clear) a click while MSEQ < MSEQ + 2 is one between the beats, any other is
    @ beat MSEQ + 1 + 1; without it every click is a beat, counted on from the last
    push {{r4, r5, r6, lr}}
    mov r6, r1
    {mov32('r5', MSTATE)}
    {mov32('r4', MSEQ)}
    ldrb r0, [r6, #0x13]
    cbz r0, mc_pos
    ldrb r0, [r5, #4]
    cbnz r0, mc_out
    movs r3, #0
    b mc_hit
mc_pos:
    ldrb r0, [r6, #0xc]
    ldrh r1, [r6, #0xe]
    ldr r2, [r6, #8]
    mla r0, r0, r1, r2
    ldrh r1, [r4, #4]
    cbz r1, mc_out
    {udiv('r2', 'r0', 'r1')}
    mls r0, r2, r1, r0
    cbnz r0, mc_out
    ldrb r0, [r5, #3]
    cbz r0, mc_acc
    {mov32('r3', MBEAT)}
    ldrb r3, [r3]
    adds r3, #1
    and r3, r3, #3
    b mc_hit
mc_acc:
    ldrb r0, [r4]
    ldrb r1, [r4, #2]
    cmp r0, r1
    blt mc_sub
    ldrb r3, [r4, #1]
    adds r3, #1
mc_hit:
    {mov32('r0', MBEAT)}
    strb r3, [r0]
    bl now
    bl mbar
    {mov32('r4', VS2)}
    str r0, [r4, #56]
    b mc_cnt
mc_sub:
    {mov32('r4', VS2)}
mc_cnt:
    ldrb r1, [r4, #60]
    adds r1, #1
    strb r1, [r4, #60]
mc_out:
    pop {{r4, r5, r6, pc}}

lyset:
    @ (VS, input, velocity): bit 'input' of VS + 45.. set when the hit plays layer B alone, as the stock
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
    movs r2, #0x88
    mla r0, r6, r2, r0
    adds r0, #0x6c
    ldrb r2, [r0, #0x1e]
    cbnz r2, ly_b
    ldrb r2, [r0, #0x1d]
    cmp r2, #1
    bne ly_b
    ldrb r2, [r1]
    cmp r2, r7
    bgt ly_b
    ldrb r2, [r1, #1]
    cmp r2, r7
    bge ly_set
ly_b:
    ldrb.w r2, [r0, #0x62]
    cbnz r2, ly_set
    ldrb.w r2, [r0, #0x61]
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
    adds r1, #45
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

lkget:
    @ 0.4: r0 = LOCK; a state without LKMAGIC (power-on garbage) becomes unlocked and not ready. Only r0 and ip change
    {mov32('r0', LOCK)}
    ldrh ip, [r0, #2]
    sub ip, ip, #{LKMAGIC & 0xFF00}
    cmp ip, #{LKMAGIC & 0xFF}
    it eq
    bxeq lr
    movw ip, #{LKMAGIC}
    strh ip, [r0, #2]
    mov.w ip, #0
    strh ip, [r0]
    bx lr

lklocked:
    @ 0.10B: r0 = 1 while the kit is locked, else 0. Only r0 and ip change
    push {{lr}}
    bl lkget
    ldrb r0, [r0]
    and r0, r0, #1
    pop {{pc}}

kloading:
    @ 0.4: r0 = 1 while the current kit loads (its flag *kit + 8 is 2), else 0. Only r0 changes
    {mov32('r0', KITP)}
    ldr r0, [r0]
    cbz r0, kl_out
    ldrb r0, [r0, #8]
    cmp r0, #2
    ite eq
    moveq r0, #1
    movne r0, #0
kl_out:
    bx lr

vcstep:
    @ 0.18: a short Up+Down: the next velocity curve (VCURVES, wrapping). Changes r0, r1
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
    @ 0.18: -> r0 the velocity curve, 0..len(VCURVES) - 1 (TR + VC). Only r0 changes
    push {{lr}}
    bl trget
    ldrb.w r0, [r0, #{VC}]
    pop {{pc}}

lkpoll:
    @ 0.8: once a vloop pass. Left+Right physically down (KEYS bits 2 and 3), after they were seen not both down since
    @ start-up (so a power-on hold, the stock factory reset, never switches): a press begins (flags bit 3, now() in
    @ PM + 8) and LKARM is held at LKHOLD; it counts down only once both keys are up. Held LKLONG ticks (1 s): the
    @ lock switches once (bit 4), k(locked, kit number) is logged and with the view off on home the stock kit line is
    @ drawn again (its 'L'). Let go before that (either key up): the pan mirror switches. A press that comes while a
    @ kit loads is the stock's (bit 2: Right with Left held cancels the load) and switches nothing until both are up
    push {{r4, r5, r6, lr}}
    bl lkget
    mov r4, r0
    ldrb r1, [r4]
    {mov32('r2', KEYS)}
    ldrb r2, [r2]
    and r6, r2, #0xC
    cmp r6, #0xC
    beq lp_both
    orr r1, r1, #2
    bic r1, r1, #4
    bic r5, r1, #0x18
    strb r5, [r4]
    and r1, r1, #0x18
    cmp r1, #8
    bne lp_up
    movs r0, #0
    bl pmswitch
lp_up:
    cmp r6, #0
    bne lp_out
    ldrb r1, [r4, #1]
    cmp r1, #0
    beq lp_out
    subs r1, #1
    strb r1, [r4, #1]
    b lp_out
lp_both:
    tst r1, #2
    beq lp_out
    tst r1, #4
    bne lp_out
    tst r1, #8
    bne lp_held
    ldrb r2, [r4, #1]
    cbnz r2, lp_hold
    bl kloading
    cbz r0, lp_new
    orr r1, r1, #4
    strb r1, [r4]
    b lp_out
lp_new:
    orr r1, r1, #8
    strb r1, [r4]
    bl now
    mov r5, r0
    bl pmget
    str r5, [r0, #8]
    b lp_hold
lp_held:
    tst r1, #0x10
    bne lp_hold
    bl now
    mov r5, r0
    bl pmget
    ldr r1, [r0, #8]
    subs r5, r5, r1
    movw r1, #{LKLONG}
    cmp r5, r1
    blo lp_hold
    ldrb r1, [r4]
    orr r1, r1, #0x10
    eor r1, r1, #1
    strb r1, [r4]
    and r1, r1, #1
    movs r2, #0
    {mov32('r0', KITP)}
    ldr r0, [r0]
    cbz r0, lp_log
    add.w r0, r0, #0x7000
    ldrb.w r2, [r0, #0xec4]
    adds r2, #1
lp_log:
    movs r0, #{LKTAG}
    bl log
    bl vsget
    ldrb r0, [r0, #4]
    cbnz r0, lp_hold
    {mov32('r0', PAGE)}
    ldrb r0, [r0]
    cbnz r0, lp_hold
    bl #{KITLINE:#x}
lp_hold:
    movs r2, #{LKHOLD}
    strb r2, [r4, #1]
lp_out:
    pop {{r4, r5, r6, pc}}

pmget:
    @ 0.8: r0 = PM; a state without PMMAGIC (power-on garbage, or cleared by the banner) is cleared: mirror off,
    @ nothing to send. Only r0 changes
    push {{r1, r2, lr}}
    {mov32('r0', PM)}
    ldr r1, [r0]
    {mov32('r2', PMMAGIC)}
    cmp r1, r2
    beq pg_out
    str r2, [r0]
    movs r1, #0
    str r1, [r0, #4]
    str r1, [r0, #8]
    str r1, [r0, #12]
pg_out:
    pop {{r1, r2, pc}}

pmon:
    @ 0.8: r0 = 1 while the mirror is on, else 0. Only r0 changes
    push {{lr}}
    bl pmget
    ldrb r0, [r0, #4]
    and r0, r0, #1
    pop {{pc}}

pan0:
    @ 0.8: in place of the stock's `ldrsb.w r0, [r0, #3]` (0x2922C): the input's pan, negated while the mirror is on
    ldrsb.w r0, [r0, #3]
    b pmneg
pan6:
    @ 0.8: 0x28A8E, `ldrsb.w r0, [r6, #3]`
    ldrsb.w r0, [r6, #3]
    b pmneg
pan5:
    @ 0.8: 0x2A346, `ldrsb.w r0, [r5, #3]`
    ldrsb.w r0, [r5, #3]
pmneg:
    @ r0 = -r0 while the mirror is on (garbage state: off). Only r0, r1 and ip change (each site loads r1 next) and the
    @ flags (each site's next instruction sets them)
    {mov32('r1', PM)}
    ldr ip, [r1]
    ldrb r1, [r1, #4]
    tst r1, #1
    beq pn_out
    {mov32('r1', PMMAGIC)}
    cmp ip, r1
    bne pn_out
    rsbs r0, r0, #0
pn_out:
    bx lr

pmswitch:
    @ 0.8: (source 0 the hotkey, 1 SysEx) the mirror switches, m(on, source) is logged and the kit's pans are to be
    @ sent again (pmsend, on this and the next passes)
    push {{r4, r5, r6, lr}}
    mov r5, r0
    bl pmget
    mov r4, r0
    ldrb r1, [r4, #4]
    eor r1, r1, #1
    and r1, r1, #1
    strb r1, [r4, #4]
    movs r0, #1
    strb r0, [r4, #5]
    mov r2, r5
    movs r0, #{PMTAG}
    bl log
    pop {{r4, r5, r6, pc}}

pmsend:
    @ 0.8, every vloop pass: after a switch, once a kit is there and not loading, each input's pan goes to the sound
    @ engine as the stock pan edit sends it (0x291FA: F4 [0x20, voice, 2, PANTAB[4 + pan]] F7), the pan negated while
    @ the mirror is on, from the kit's own bytes. A kit that loads meanwhile sends its block through the pan hooks
    push {{r4, r5, r6, r7, r8, lr}}
    bl pmget
    mov r4, r0
    ldrb r0, [r4, #5]
    cbz r0, ps_out
    {mov32('r6', KITP)}
    ldr r6, [r6]
    cbz r6, ps_out
    ldrb r0, [r6, #8]
    cmp r0, #2
    beq ps_out
    ldr r6, [r6]
    cbz r6, ps_out
    adds r6, #0x12
    movs r0, #0
    strb r0, [r4, #5]
    movs r5, #0
    {mov32('r7', VOICETAB)}
    {mov32('r8', PANTAB)}
ps_in:
    movs r0, #0x20
    strb r0, [r4, #12]
    ldrb r0, [r7, r5]
    strb r0, [r4, #13]
    movs r0, #2
    strb r0, [r4, #14]
    ldrsb.w r0, [r6, #3]
    bl pmneg
    adds r0, #4
    ldrb.w r0, [r8, r0]
    strb r0, [r4, #15]
    movs r2, #4
    add.w r1, r4, #12
    movs r0, #6
    bl #{ENGSEND:#x}
    adds r6, #14
    adds r5, #1
    cmp r5, #{NIN}
    blo ps_in
ps_out:
    pop {{r4, r5, r6, r7, r8, pc}}

kgnext:
    @ 0.4: the kit request state machine's and a page handler's calls of the stock kit steps: nothing while locked
    push {{r4, lr}}
    bl lklocked
    cbnz r0, kg_n
    bl #{KITNEXT:#x}
kg_n:
    pop {{r4, pc}}

kgprev:
    push {{r4, lr}}
    bl lklocked
    cbnz r0, kg_p
    bl #{KITPREV:#x}
kg_p:
    pop {{r4, pc}}

kgsel:
    @ 0.6: while locked, only the kit a SysEx select asked for (MXBYP = its number + 1) passes; it is cleared then
    push {{r4, lr}}
    mov r4, r0
    bl lklocked
    cbz r0, kg_go
    bl mxget
    ldrb r1, [r0, #5]
    adds r2, r4, #1
    cmp r1, r2
    bne kg_s
kg_go:
    bl mxget
    movs r1, #0
    strb r1, [r0, #5]
    mov r0, r4
    bl #{KITSEL:#x}
kg_s:
    pop {{r4, pc}}

lctext:
    @ 0.4: the home kit line's card indicator, TEXT(0x68, 0xEF, 0, "C") inverted and right-aligned: "LC" while locked
    push {{r0, r1, r2, r3, r4, lr}}
    bl lkget
    ldrb r4, [r0]
    pop {{r0, r1, r2, r3}}
    sub sp, #8
    tst r4, #1
    beq lc_draw
    movw r3, #0x434C
    str r3, [sp]
    mov r3, sp
lc_draw:
    bl #{TEXT:#x}
    add sp, #8
    pop {{r4, pc}}

lbtext:
    @ 0.4: the home kit line's built-in kit name; then, while locked, an 'L' where a card kit has its 'L' (left of
    @ the 'C' place), in the same font, inverted and right-aligned at 0xE7 (the text state's inversion and alignment
    @ put back after)
    push {{r4, r5, lr}}
    sub sp, #4
    bl #{TEXT:#x}
    bl lklocked
    cbz r0, lb_out
    {mov32('r4', FONTST)}
    ldrh r5, [r4, #4]
    movw r0, #0x0201
    strh r0, [r4, #4]
    movs r0, #0x4C
    str r0, [sp]
    mov r3, sp
    movs r2, #0
    movs r1, #0xe7
    movs r0, #0x68
    bl #{TEXT:#x}
    strh r5, [r4, #4]
lb_out:
    add sp, #4
    pop {{r4, r5, pc}}

vkey:
    push {{r4, r5, r6, lr}}
    bl vsget
    mov r5, r0
    ldrb r1, [r4]
    ldrb r2, [r4, #1]
    {mov32('r3', HELD)}
    ldrb r3, [r3]
    @ latch: after a toggle, events are swallowed while a key is still held; once none
    @ is held it is over (the firmware queues no click after a combination, 0x100001A5)
    ldrb r6, [r5, #5]
    cbz r6, vk_main
    cmp r3, #{NOKEY}
    bne vk_swa
    movs r6, #0
    strb r6, [r5, #5]
vk_main:
    @ 0.9: the training screens take every key; while a lesson runs, Left + Down
    bl trkey
    cbnz r0, vk_swa
    @ 0.3X: Up+Down is read from the scanner's raw key bits (KEYS, bit k = key k down), not from
    @ HELD: on home Up/Down need not be "held" keys, so the stock queues no combination event for
    @ them (0.3V armed on one and never fired on the unit). The boost is switched in vloop on the
    @ edge; here every Up/Down event is swallowed while both are down and until SBARM has run out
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
    @ 0.4 kit lock: Left+Right, read from the raw key bits like Up+Down; vloop switches it. Every Left/Right event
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
vk_swa:                   @ 0.10B: vk_swa, vk_swb: a b vk_swallow in narrow reach of the branches before it
    b vk_swallow
vk_lkblk:
    @ locked: a Left/Right click (or repeat) that would change the kit does nothing. With the view on, on home,
    @ Left/Right are the kit keys whatever the cursor field (0.3Z); elsewhere the click is dropped when the
    @ page's handler for it is the stock kit step (0x1580F / 0x15673: the home kit field, and pages that reuse it)
    tst r6, #1
    beq vk_nlr
    cmp r1, #1
    bne vk_nlr
    ldrb r0, [r5, #4]
    cmp r0, #1
    bne vk_lktab
    {mov32('r0', PAGE)}
    ldrb r0, [r0]
    cbz r0, vk_swb
vk_lktab:
    {mov32('r0', HTAB)}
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
    @ Up+Right on home, view on or off (0.3M; the stock has no such shortcut: it arrives as type 2, the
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
    strb r0, [r5, #32]
vk_swb:
    b vk_swallow
vk_urlong:
    movs r0, #0
    strb r0, [r5, #32]
    @ the Options entry (0x16CCE) refuses while byte 0x10002AA4 is set; so do we
    {mov32('r0', 0x10002AA4)}
    ldrb r0, [r0]
    cmp r0, #0
    bne vk_swallow
    bl fbclear
    movs r0, #1
    strb r0, [r5, #7]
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
    ldrb r6, [r5, #4]
    cmp r6, #1
    beq vk_off
    movs r6, #1
    strb r6, [r5, #4]
    strb r6, [r5, #7]
    b vk_latch
vk_other:
    @ with the view on only the combo closes it. On a page other than home everything passes.
    @ Other combinations and long holds pass (Up+Left held: Options); the grid is
    @ cleared first so a page the stock opens draws on a clean screen (the grid comes back
    @ on the next check if it stays on home). Left/Right pass; Up/Down presses are swallowed and
    @ their clicks and repeats step the metronome tempo through the stock handlers while it is on.
    ldrb r6, [r5, #4]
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
    strb r0, [r5, #7]
    b vk_out
vk_one:
    cmp r2, #2
    bhs vk_lr
    cbz r1, vk_swallow
    @ 0.3Z: a click after our own repeat stepped (the release, or a stock repeat while held) is swallowed, no step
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
    strb r0, [r5, #7]
    b vk_swallow
vk_lr:
    @ 0.3Z: Left / Right with the view on always switch kits: the home page acts on its cursor field (FIELD;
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
    ldrb r6, [r6, #8]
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
    strb r0, [r5, #7]
    b vk_out
vk_off:
    movs r6, #0
    strb r6, [r5, #4]
    movs r6, #1
    strb r6, [r5, #6]
vk_latch:
    movs r6, #0
    cmp r3, #{NOKEY}
    it ne
    movne r6, #1
    strb r6, [r5, #5]
vk_swallow:
    movs r6, #0xff
    strb r6, [r4, #1]
vk_out:
    pop {{r4, r5, r6, pc}}

vloop:
    @ replaces bl SCRMGR in the main loop: the stock screen manager first, then the view,
    @ so the view is drawn after anything the manager drew, on every EVERY-th pass
    push {{r4, r5, lr}}
    bl #{SCRMGR:#x}
    bl vsget
    mov r4, r0
    @ 0.3H cleared the latch only in vdraw, which stops running once the view is off: turning
    @ the view off with Left still held left it set, and the next Left+Down was swallowed
    ldrb r0, [r4, #5]
    cbz r0, vl_nolatch
    {mov32('r1', HELD)}
    ldrb r1, [r1]
    cmp r1, #{NOKEY}
    bne vl_nolatch
    movs r0, #0
    strb r0, [r4, #5]
vl_nolatch:
    @ a short Up+Right armed in vkey: once both keys are up, switch the metronome the way its page's
    @ SWITCH field does. The engine's answer sets 0x1000E378 and the BPM line follows through the redraw
    @ signature (0.3M to 0.9 also logged U; 0.6's event 5 reports the switch)
    ldrb r0, [r4, #32]
    cbz r0, vl_nour
    {mov32('r1', HELD)}
    ldrb r1, [r1]
    cmp r1, #{NOKEY}
    bne vl_nour
    movs r0, #0
    strb r0, [r4, #32]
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
    @ 0.3X: Up+Down physically down (KEYS bits 0 and 1): SBARM is held at SBHOLD while both are down and counts down
    @ once both are up, so the release clicks the scanner queues are still swallowed by vkey. 0.18: a press begins
    @ when both go down with SBARM run out (TR + UD_F bit 0, now() in UD_T). Held UDLONG ticks: S+ switches, once
    @ (bit 1). Let go before that (either key up): the velocity curve steps (vcstep). 0.3X to 0.17 switched on the press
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
    @ 0.3Z: on the home screen with the view off, the SENS field again, so it shows the switch at once
    ldrb r0, [r4, #4]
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
    @ 0.3N: once FADEQ timer ticks have gone by, the stored velocities (pads VS + 8.., Ext, Kick, hat VS + 40..)
    @ fall by one per VSTEP ticks (0.5: 24, 127 to 0 in FADE_MS; 0.3N: 16, about 1 s; the ticks left over carry to
    @ the next step), and the hi-hat pedal is sampled. Both change the redraw signature, so fading and the pedal
    @ redraw the grid at most once per FADEQ ticks
    {mov32('r0', TICK)}
    ldr r0, [r0]
    ldrh r1, [r4, #34]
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
    strh r1, [r4, #34]
    push {{r2}}
    bl hitage
    ldr r0, [sp]
    bl padfade
    pop {{r2}}
    movs r3, #40
vl_fade:
    ldrb r1, [r4, r3]
    subs r1, r1, r2
    it lo
    movlo r1, #0
    strb r1, [r4, r3]
    adds r3, #1
    cmp r3, #44
    blo vl_fade
    @ 0.18: and the rim's (TR + RIMV)
    {mov32('r3', TR + RIMV)}
    ldrb r1, [r3]
    subs r1, r1, r2
    it lo
    movlo r1, #0
    strb r1, [r3]
    @ the pedal: the raw reading into VS + 33, the largest seen into VS2 + 62 (hhrest). 0.3Z: a mode change first
    @ restarts the calibration (hhmchk). 0.3W: HHMODE counts down a step per fade step. 0.3Q to 0.9 also logged
    @ the stock state's changes (H), the thresholds (Y) and the mode (F)
    bl hhmchk
    bl hhptr
    ldrb r5, [r0, #1]
    strb r5, [r4, #33]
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
    ldrb r1, [r4, #28]
    cmp r1, r5
    beq vl_nosec
    strb r5, [r4, #28]
    ldrb r1, [r4, #30]
    cmp r1, #255
    it lo
    addlo r1, #1
    strb r1, [r4, #30]
    ldrb r0, [r4, #4]
    cmp r0, #2
    bne vl_nosec
    cmp r1, #3
    blo vl_nosec
    movs r0, #1
    strb r0, [r4, #4]
    strb r0, [r4, #7]
vl_nosec:
    @ a new kit (number or card flag): the hit state starts again. 0.3E to 0.9 also logged the load flag's changes
    @ (L), the input being loaded (M), the clicks (Q), the Position Settings (Y) and a view heartbeat (W, X)
    {mov32('r0', KITP)}
    ldr r0, [r0]
    cbz r0, vl_noload
    add.w r0, r0, #0x7000
    ldrb.w r1, [r0, #0xec3]
    ldrb.w r2, [r0, #0xec4]
    orr r1, r1, r2, lsl #8
    ldrh r2, [r4, #36]
    cmp r1, r2
    beq vl_noload
    strh r1, [r4, #36]
    movs r1, #0
    str r1, [r4, #8]
    str r1, [r4, #12]
    movs r1, #1
    strb r1, [r4, #7]
vl_noload:
    ldrb r0, [r4, #29]
    adds r0, #1
    cmp r0, #{EVERY}
    it hs
    movhs r0, #0
    strb r0, [r4, #29]
    bne vl_out
    @ the view waits while the stock shows another page (0x100029C5 != 0) and is drawn
    @ in full when home comes back
    {mov32('r1', PAGE)}
    ldrb r1, [r1]
    ldrb r2, [r4, #39]
    strb r1, [r4, #39]
    ldrb r0, [r4, #4]
    cmp r0, #1
    bne vl_chkexit
    cbnz r1, vl_out
    cbz r2, vl_go
    movs r0, #1
    strb r0, [r4, #7]
    b vl_go
vl_chkexit:
    ldrb r0, [r4, #6]
    cbz r0, vl_out
vl_go:
    bl vdraw
vl_out:
    pop {{r4, r5, pc}}

vstage:
    push {{r4, lr}}
    bl vsget
    ldrb r1, [r0, #4]
    cmp r1, #2
    bne vst_go
    movs r1, #1
    strb r1, [r0, #4]
    strb r1, [r0, #7]
vst_go:
    pop.w {{r4, lr}}
    @ and on into vdraw (0.10B: a b.w to the next instruction was here)

vdraw:
    push {{r4, r5, r6, r7, r8, r9, r10, r11, lr}}
    bl vsget
    mov r11, r0
    ldrb r1, [r11, #5]
    cmp r1, #1
    bne vd_latch
    {mov32('r2', HELD)}
    ldrb r2, [r2]
    cmp r2, #{NOKEY}
    bne vd_latch
    movs r1, #0
    strb r1, [r11, #5]
vd_latch:
    ldrb r1, [r11, #6]
    cbz r1, vd_noexit
    movs r1, #0
    strb r1, [r11, #6]
    bl fbclear
    bl dirtyall
    movs r0, #0
    movs r1, #0
    movs r2, #0
    bl #{SCRREQ:#x}
vd_noexit:
    ldrb r1, [r11, #4]
    cmp r1, #1
    bne vd_push
    {mov32('r1', PAGE)}
    ldrb r1, [r1]
    cbnz r1, vd_push
    mov r0, r11
    bl vsig
    ldrb r1, [r11, #7]
    cbnz r1, vd_draw
    ldr r1, [r11, #16]
    cmp r0, r1
    beq vd_push
vd_draw:
    movs r1, #0
    strb r1, [r11, #7]
    bl fbclear
    bl trscr
    cbnz r0, vd_tr
    mov r0, r11
    bl vgrid
    bl vborders
vd_tr:
    bl dirtyall
    mov r0, r11
    bl vsig
    str r0, [r11, #16]
vd_push:
    @ 0.10: count the pushes (the screen dump's frame counter)
    {mov32('r4', X10 + X_FRAME)}
    ldrh r5, [r4]
    adds r5, #1
    strh r5, [r4]
    pop.w {{r4, r5, r6, r7, r8, r9, r10, r11, lr}}
    {mov32('ip', PUSH | 1)}
    bx ip

vsig:
    push {{r4, r5, r6, lr}}
    ldr r4, [r0, #8]
    ldr r1, [r0, #12]
    eor.w r4, r4, r1, ror #11
    ldr r1, [r0, #40]
    eor.w r4, r4, r1, ror #7
    ldr r1, [r0, #44]
    eor.w r4, r4, r1, ror #13
    ldrb r1, [r0, #33]
    add.w r4, r1, r4, ror #27
    mov r5, r0
    bl hhptr
    ldrb r1, [r0]
    add.w r4, r1, r4, ror #27
    {mov32('r2', HHMODE)}
    ldrb r1, [r2]
    tst r1, #0x1F
    it ne
    movne r1, #1
    add.w r4, r1, r4, ror #27
    mov r0, r5
    {mov32('r2', VS2 + 62)}
    ldrb r1, [r2]
    add.w r4, r1, r4, ror #27
    ldrb r1, [r2, #1]
    add.w r4, r1, r4, ror #27
    {mov32('r2', HHTHR)}
    ldrh r1, [r2]
    add.w r4, r1, r4, ror #27
    {mov32('r1', TEMPO)}
    ldrh r1, [r1]
    add.w r4, r1, r4, ror #27
    {mov32('r1', METRO)}
    ldrb r1, [r1]
    add.w r4, r1, r4, ror #27
    @ 0.12: the beat of the last beat click, for the kit tile's circles
    {mov32('r1', MBEAT)}
    ldrb r1, [r1]
    add.w r4, r1, r4, ror #27
    {mov32('r1', SBON)}
    ldrb r1, [r1]
    add.w r4, r1, r4, ror #27
    bl vcget
    add.w r4, r0, r4, ror #27
    @ 0.18: the rim's velocity and the Ext 1 zones (TR + RIMV, EXM)
    {mov32('r2', TR + RIMV)}
    ldrb r1, [r2]
    add.w r4, r1, r4, ror #27
    ldrb.w r1, [r2, #{EXM - RIMV}]
    add.w r4, r1, r4, ror #27
    bl lkget
    ldrb r1, [r0]
    and r1, r1, #1
    add.w r4, r1, r4, ror #27
    bl pmon
    add.w r4, r0, r4, ror #27
    mov r0, r5
    {mov32('r2', SENS)}
    movs r3, #0
vs_sens:
    ldrb r1, [r2, r3]
    add.w r4, r1, r4, ror #27
    adds r3, #1
    cmp r3, #8
    blo vs_sens
    {mov32('r2', KITP)}
    ldr r2, [r2]
    eors r4, r2
    cbz r2, vs_fb
    add.w r2, r2, #0x7000
    ldrb.w r1, [r2, #0xec4]
    add.w r4, r1, r4, ror #27
    ldrb.w r1, [r2, #0xec3]
    add.w r4, r1, r4, ror #27
vs_fb:
    movs r5, #0
vs_name:
    mov r0, r5
    bl sname
    cbz r0, vs_nnext
    movs r3, #0
vs_nb:
    ldrb r1, [r0, r3]
    add.w r4, r1, r4, ror #27
    adds r3, #1
    cmp r3, #9
    blo vs_nb
vs_nnext:
    mov r0, r5
    bl lstate
    lsrs r0, r0, #2
    add.w r0, r0, r1, lsl #8
    add.w r4, r0, r4, ror #27
    adds r5, #1
    cmp r5, #{NIN}
    blo vs_name
    bl kitprog
    add.w r4, r0, r4, ror #27
    @ 0.3T: the progress dots, and while the kit loads the waiting dot's step
    bl ldots
    add.w r4, r0, r4, ror #27
    {mov32('r0', KITP)}
    ldr r0, [r0]
    cbz r0, vs_nw
    ldrb r0, [r0, #8]
    cmp r0, #2
    bne vs_nw
    bl wphase
    add.w r4, r0, r4, ror #27
vs_nw:
    movs r5, #0
vs_bpm:
    mov r0, r5
    bl bpmof
    add.w r4, r0, r4, ror #27
    add.w r4, r1, r4, ror #27
    adds r5, #1
    cmp r5, #11
    blo vs_bpm
    {mov32('r1', VS2 + 55)}
    ldrb r1, [r1]
    add.w r4, r1, r4, ror #27
vs_fb2:
    {mov32('r2', FB)}
    movw r3, #900
vs_loop:
    ldr r1, [r2], #4
    eor.w r4, r1, r4, ror #29
    subs r3, #1
    bne vs_loop
    mov r0, r4
    pop {{r4, r5, r6, pc}}

vborders:
    @ the segments of borders (border_seg): each is inverted when both its cells are (a flag-2 group, or the kit
    @ cell, 0xFF, whenever a kit is there)
    push {{r4, r5, r6, r7, lr}}
    {mov32('r4', VS2 + 44)}
    {mov32('r5', KITP)}
    ldr r5, [r5]
    adr r6, borders
    movs r7, #{len(BORDERS_BIN) // 6}
vb_l:
    ldrb r0, [r6]
    bl vbcell
    cbz r0, vb_n
    ldrb r0, [r6, #1]
    bl vbcell
    cbz r0, vb_n
    ldrb r0, [r6, #2]
    ldrb r1, [r6, #3]
    ldrb r2, [r6, #4]
    ldrb r3, [r6, #5]
    bl xfill
vb_n:
    adds r6, #6
    subs r7, #1
    bne vb_l
    pop {{r4, r5, r6, r7, pc}}
vbcell:
    @ (cell) -> r0 non-zero when it is inverted (r4 = VS2 + 44, r5 = the kit). 0.16: a group's flag through oot
    cmp r0, #0xFF
    beq vbc_kit
    ldrb r0, [r4, r0]
    b oot
vbc_kit:
    mov r0, r5
    bx lr

oot:
    @ 0.16: (a group's hit flags) -> r0 its out-of-time flag (2) for the screen: 0 while a lesson runs (training
    @ mode 4), so no cell or strip is inverted for a hit off the beat there (the scorer counts it; the metrics and
    @ the hit stream still read the flag itself). Only r0 changes
    push {{r1, lr}}
    and r1, r0, #2
    bl trget
    ldrb r0, [r0, #{T_MODE}]
    cmp r0, #4
    ite eq
    moveq r0, #0
    movne r0, r1
    pop {{r1, pc}}

e1dual:
    @ 0.18: (0 for Ext 1 once loaded: tile number | loading) -> r0 1 when Ext 1 is a dual-zone input, its rim (input 9)
    @ playing a sample as prole reads it (a name; for a card input a layer present), else 0. r1..r3 kept
    push {{r1, r2, r3, lr}}
    cbnz r0, ed_0
    movs r0, #9
    bl sname
    cbz r0, ed_out
    ldrb r0, [r0]
    cbz r0, ed_out
    {mov32('r0', KITP)}
    ldr r0, [r0]
    ldr r1, [r0, #4]
    ldr r0, [r0]
    ldrb.w r2, [r0, #{0x12 + 14 * 9 + 0xD}]
    cbz r2, ed_1
    ldrb.w r2, [r1, #{0x88 * 9 + 0x6C + 0x1D}]
    ldrb.w r1, [r1, #{0x88 * 9 + 0x6C + 0x44 + 0x1D}]
    orrs r1, r2
    beq ed_0
ed_1:
    movs r0, #1
    b ed_out
ed_0:
    movs r0, #0
ed_out:
    pop {{r1, r2, r3, pc}}

e1zones:
    @ 0.18: a dual-zone Ext 1's line 2 (the user's design): 'H' and 'R' at EZ[0] + 1 and EZ[1] + 1, each in an
    @ inverted box (x - 1 .. x + 6, rows EZY .. EZY + 8) when that zone was hit last (TR + EXM; a rimshot both); two
    @ bars EZ[2] .. EZ[3], each 4 rows outlined with a 2-row fill, 1 row apart: the head's (VS + 40) at rows EZY ..
    @ EZY + 3, the rim's (TR + RIMV) at EZY + 5 .. EZY + 8, (v x inside width) / 127 from the left
    push {{r4, r5, r6, r7, lr}}
    sub sp, #8
    bl trget
    mov r6, r0
    movs r4, #0
ez_l:
    adr r0, ez_hr
    ldrb r0, [r0, r4]
    str r0, [sp]
    movs r0, #{EZ[0] + 1}
    cbz r4, ez_x
    movs r0, #{EZ[1] + 1}
ez_x:
    mov r7, r0
    movs r1, #{L2}
    mov r2, sp
    bl ptext
    ldrb.w r0, [r6, #{EXM}]
    lsrs r0, r4
    lsls r0, r0, #31
    beq ez_n
    subs r0, r7, #2
    movs r1, #{EZY}
    movs r2, #8
    movs r3, #9
    bl xfill
ez_n:
    adds r4, #1
    cmp r4, #2
    blo ez_l
    {mov32('r0', VS + 40)}
    ldrb r4, [r0]
    movs r5, #{EZY}
    ldrb.w r7, [r6, #{RIMV}]
ez_b:
    movs r0, #{EZ[2]}
    mov r1, r5
    movs r2, #{EZ[3] - EZ[2] + 1}
    movs r3, #4
    bl frame
    movs r0, #{EZ[3] - EZ[2] - 1}
    muls r0, r4, r0
    movs r1, #127
    {udiv('r2', 'r0', 'r1')}
    cbz r2, ez_bn
    movs r0, #{EZ[2] + 1}
    adds r1, r5, #1
    movs r3, #2
    bl fill
ez_bn:
    mov r4, r7
    movs r7, #0
    adds r5, #5
    cmp r5, #{EZY + 10}
    blo ez_b
    add sp, #8
    pop {{r4, r5, r6, r7, pc}}
ez_hr:
    .ascii "HR"
    .align 1

frame:
    @ (x, y, w, h): a 1 px rectangle outline: top, bottom, left, right
    push {{r4, r5, r6, r7, lr}}
    mov r4, r0
    mov r5, r1
    mov r6, r2
    mov r7, r3
    movs r3, #1
    bl fill
    mov r0, r4
    adds r1, r5, r7
    subs r1, #1
    mov r2, r6
    movs r3, #1
    bl fill
    mov r0, r4
    mov r1, r5
    movs r2, #1
    mov r3, r7
    bl fill
    adds r0, r4, r6
    subs r0, #1
    mov r1, r5
    movs r2, #1
    mov r3, r7
    bl fill
    pop {{r4, r5, r6, r7, pc}}

fills:
    @ (table, count): fill each rectangle of the table, x y w h a byte each
    push {{r4, r5, lr}}
    mov r4, r0
    mov r5, r1
fs_l:
    ldrb r0, [r4]
    ldrb r1, [r4, #1]
    ldrb r2, [r4, #2]
    ldrb r3, [r4, #3]
    bl fill
    adds r4, #4
    subs r5, #1
    bne fs_l
    pop {{r4, r5, pc}}

borders:
    .byte {', '.join(str(b) for b in BORDERS_BIN)}
    .ascii "GRDL"
gridlines:
    .byte {', '.join(str(b) for b in GRIDLINES_BIN[4:])}
    .align 1

fbclear:
    {mov32('r0', FB)}
    movs r1, #0
    movw r2, #900
fc_loop:
    str r1, [r0], #4
    subs r2, #1
    bne fc_loop
    bx lr

dirtyall:
    {mov32('r0', DIRTY)}
    ldrh r1, [r0]
    movw r2, #0x7fff
    orrs r1, r2
    strh r1, [r0]
    bx lr

{vg_hsel_asm()}
vgrid:
    push {{r4, r5, r6, r7, r8, r9, r10, r11, lr}}
    sub sp, #20
    mov r11, r0
    adr r0, gridlines
    movs r1, #{len(GRIDLINES)}
    bl fills
{side_asm()}
    movs r4, #0
vg_pad:
    @ cell: pad 1 top left, the kit in the middle of the top row, pads 2..8 after it
    cmp r4, #0
    ite eq
    moveq r0, #0
    addne r0, r4, #1
    movs r1, #3
    {udiv('r2', 'r0', 'r1')}
    mls r3, r2, r1, r0
    movs r1, #{CW}
    mul r5, r3, r1
    movs r1, #{CH}
    mul r6, r2, r1
    adds r6, #{GY}
    @ 0.3S: one layout loading or loaded. r7 = lstate's bar width (-1 once the pad's sample is in); the
    @ right field is the hit tempo, or while loading 'A...' / 'B...' (the loader on it) / '...' (waiting)
    mov r0, r4
    bl lstate
    mov r7, r0
    adds r0, r7, #1
    beq vg_norm
    mov r0, r4
    movs r1, #1
    add.w r2, r5, #77
    adds r3, r6, #{L1}
    bl ldfld
    b vg_role
vg_norm:
    @ the drum role at x + 3 and the hit tempo right-aligned to x + 77 on the first line ('P1' when no
    @ role), the bar on the second
    mov r0, r4
    add.w r1, r5, #77
    adds r2, r6, #{L1}
    bl pbpm
vg_role:
    mov r1, r0
    @ 0.3R: a pad in HAT mode shows the role of the hi-hat location it played (VS2 + 63)
    {mov32('r0', VS2 + 63)}
    ldrb r0, [r0]
    and r2, r0, #15
    subs r2, #1
    cmp r2, r4
    ite eq
    addeq.w r0, r0, #0xC0
    movne r0, r4
    it eq
    lsreq r0, r0, #4
    adds r2, r6, #{L1}
    adds r3, r5, #3
    orr r3, r3, #0x400
    bl prole
    cbnz r0, vg_named
    movs r0, #0x50
    add.w r1, r4, #0x31
    orr r0, r0, r1, lsl #8
    str r0, [sp]
    adds r0, r5, #3
    adds r1, r6, #{L1}
    mov r2, sp
    bl ptext
vg_named:
    adds r0, r7, #1
    bne vg_bar
    add.w r0, r11, #8
    ldrb r7, [r0, r4]
    cmp r7, #127
    it hi
    movhi r7, #127
    movs r0, #{PBAR}
    muls r7, r7, r0
    movs r0, #127
    {udiv('r7', 'r7', 'r0')}
vg_bar:
    @ 0.12: no 'V:', the bar across the tile
    adds r0, r5, #3
    add.w r1, r6, #{L2}
    movs r2, #{PBAR + 4}
    movs r3, #7
    bl frame
    mov r2, r7
    cbz r2, vg_bard
    adds r0, r5, #5
    add.w r1, r6, #{L2 + 2}
    movs r3, #3
    bl fill
vg_bard:
    @ 0.9A: free play's verdict (trvtxt), over the bar's left end
    mov r0, r4
    adds r1, r5, #5
    add.w r2, r6, #{L2}
    bl trvtxt
    @ 0.3P: a hit out of time inverts the cell for FLASH ticks (0.16: not while a lesson runs, oot)
    {mov32('r0', VS2 + 44)}
    ldrb r0, [r0, r4]
    bl oot
    cmp r0, #0
    beq vg_nofl
    adds r0, r5, #1
    adds r1, r6, #1
    movs r2, #79
    cmp r5, #160
    it hs
    movhs r2, #78
    movs r3, #{CH - 1}
    bl xfill
vg_nofl:
    adds r4, #1
    cmp r4, #8
    bhs vg_kit
    b vg_pad
vg_kit:
    @ the kit tile (0.12: two rows tall), five lines: at KY + 3 the number (with the Left / Right arrows once loaded),
    @ at 11 the name, at 20 the stat line ('120 BPM' while the metronome is on, a lesson's bar result right-aligned,
    @ or (0.3S) the kit-wide load bar while the kit loads), at 29 a circle per beat of the bar, at 39 the four icons
    bl kitprog
    mov r10, r0
    {mov32('r0', KITP)}
    ldr r7, [r0]
    cmp r7, #0
    beq vg_out
    add.w r0, r7, #0x7000
    ldrb.w r1, [r0, #0xec3]
    cbz r1, vg_int
    movw r6, #0x7ec6
    add r6, r7
    b vg_nm
vg_int:
    movs r6, #0
    ldr r0, [r7]
    cbz r0, vg_nm
    ldr r6, [r0, #4]
vg_nm:
    @ 0.15: the number and the name on one line, '15 SALAMNDR' (one 3 px space), centred, rows KY + 3..9
    add.w r0, r7, #0x7000
    ldrb.w r0, [r0, #0xec4]
    adds r0, #1
    mov r1, sp
    bl trdec
    movs r1, #0x20
    strb r1, [r0], #1
    @ 0.15A: up to 8 letters of the name (r6, none when 0) copied until its NUL, in one loop (0.15 measured it first)
    movs r2, #0
    cbz r6, vg_ncd
vg_nc:
    ldrb r3, [r6, r2]
    cbz r3, vg_ncd
    strb r3, [r0, r2]
    adds r2, #1
    cmp r2, #8
    blo vg_nc
vg_ncd:
    movs r3, #0
    strb r3, [r0, r2]
    mov r0, sp
    movs r1, #{KY + 3}
    movs r2, #0
    movw r3, #{(KX + 1) | (CW - 1) << 8}
    bl pcentre
    @ 0.14: locked: no arrows (the lock icon shows it; 0.4 to 0.13 pointed them in, >12<)
    bl lklocked
    cbnz r0, vg_nor
    cmp r10, #0
    bge vg_nor
    @ arrows where Left / Right can switch, at the tile's sides (0.14) level with the number and the name: Left while
    @ the number is above 1, Right while a later kit exists (built-in 1..10, then the card's kits when a card is in: 0x157C0's handlers)
    add.w r0, r7, #0x7000
    ldrb.w r8, [r0, #0xec4]
    cmp r8, #0
    beq vg_nol
    movs r0, #{KAL}
    movs r1, #{KAY - 3}
    adr.w r2, font + {(0x80 - 0x20) * 5}
    movs r3, #4
    bl bmp
vg_nol:
    cmp r8, #9
    blo vg_r
    cmp r8, #{MAXKIT}
    bhs vg_nor
    {mov32('r0', CARDIN)}
    ldrb r0, [r0]
    cbz r0, vg_nor
    {mov32('r0', DIRCTX)}
    ldr.w r0, [r0, #0x218]
    cbz r0, vg_nor
    ldrh.w r0, [r0, #0x108]
    adds r0, #9
    cmp r8, r0
    bhs vg_nor
vg_r:
    movs r0, #{KAR - 3}
    movs r1, #{KAY - 3}
    adr.w r2, font + {(0x81 - 0x20) * 5}
    movs r3, #4
    bl bmp
vg_nor:
vg_bpm:
    cmp r10, #0
    bge vg_kbar
    {mov32('r0', METRO)}
    ldrb r0, [r0]
    cmp r0, #1
    bne vg_out
    @ metronome on: '120 BPM' (0.12, was 'BPM: 120')
    {mov32('r0', TEMPO)}
    ldrh r0, [r0]
    mov r1, sp
    bl trdec
    mov r6, r0
    {mov32('r1', int.from_bytes(b' BPM', 'little'))}
    str r1, [r0]
    movs r1, #0
    strb r1, [r0, #4]
    bl trget
    ldrb r0, [r0, #{T_MODE}]
    cmp r0, #4
    beq vg_les
    @ 0.15: centred, no up / down arrows, rows KY + 14..20
    mov r0, sp
    movs r1, #{KY + 14}
    movs r2, #0
    movw r3, #{(KX + 1) | (CW - 1) << 8}
    bl pcentre
    b vg_beats
vg_les:
    @ a lesson runs: the tempo at the left, the bar's result (bpmpre: 'matched/expected', PASS, GOAL, COUNT n) right-aligned;
    @ ' BPM' is left out when the two would come closer than a space (only past 99 notes a bar or at 280 BPM in the count-in).
    @ 0.17: with NOTES set, ' 1/4', ' 1/8' or ' 1/16' in place of ' BPM' (left out the same way); bpmpre's text at sp + 12
    bl trget
    ldrb.w r1, [r0, #{S_NOTES}]
    cbz r1, vg_lb
    {mov32('r2', int.from_bytes(b' 1/\0', 'little'))}
    str r2, [r6]
    movs r0, #2
    lsls r0, r1
    adds r1, r6, #3
    bl trdec
    movs r1, #0
    strb r1, [r0]
vg_lb:
    add r0, sp, #12
    bl bpmpre
    movs r0, #0
    movs r1, #200
    add r2, sp, #12
    bl ptext
    rsb r8, r0, #{KX + CW - 2}
    movs r0, #0
    movs r1, #200
    mov r2, sp
    bl ptext
    adds r0, #{KX + 3 + 3}
    movs r1, #0
    cmp r0, r8
    it hi
    strbhi r1, [r6]
    movs r0, #{KX + 3}
    movs r1, #{KY + 14}
    mov r2, sp
    bl ptext
    mov r0, r8
    movs r1, #{KY + 14}
    add r2, sp, #12
    bl ptext
vg_beats:
    @ 0.12: a circle per beat of the metronome's bar (nbeats: the stock time signature, 1..9), the beat of the last
    @ beat click filled; 0.15: always 6 px circles 8 px apart, centred as 5 px ones (1..9: 5..69 px), rows KY + 24..29
    bl nbeats
    mov r6, r0
    {mov32('r2', MBEAT)}
    ldrb r2, [r2]
    {udiv('r1', 'r2', 'r6')}
    mls r7, r1, r6, r2
    subs r0, r6, #1
    lsls r0, r0, #3
    adds r0, #5
    lsrs r0, r0, #1
    rsb r4, r0, #{KX + 40}
vg_bl:
    mov r0, r4
    movs r1, #{KY + 24}
    adr.w r2, circles
    cmp r7, #0
    it eq
    addeq r2, #6
    movs r3, #6
    bl bmp
    adds r4, #8
    subs r7, #1
    subs r6, #1
    bne vg_bl
    b vg_out
vg_kbar:
    @ 0.3S: loading: the kit-wide bar on the stat line
    {FRAME(KX + 4, KY + 14, KBAR + 4, 7)}
    mov r2, r10
    cbz r2, vg_out
    movs r0, #{KX + 6}
    movs r1, #{KY + 16}
    movs r3, #3
    bl fill
vg_out:
    @ 0.18: five 13x13 icons along the bottom (rows KY + 33..45; 0.15 to 0.17: four 11x11), each from its own on or off
    @ bitmap (I13USED): the pan mirror (0.8), S+ (0.3V), the lock (0.4), the training target (0.9), the velocity curve
    @ (0.18: one bitmap a curve). pmon, lklocked and SBON give 0 or 1
    bl pmon
    mov r1, r0
    movs r0, #{ICON13_X[0]}
    bl icon13
    {mov32('r1', SBON)}
    ldrb r1, [r1]
    adds r1, #{I13USED.index(('splus', 0))}
    movs r0, #{ICON13_X[1]}
    bl icon13
    bl lklocked
    adds r1, r0, #{I13USED.index(('lock', 0))}
    movs r0, #{ICON13_X[2]}
    bl icon13
    bl trget
    ldrb r0, [r0, #{T_MODE}]
    subs r0, #4
    clz r0, r0
    lsrs r0, r0, #5
    adds r1, r0, #{I13USED.index(('target', 0))}
    movs r0, #{ICON13_X[3]}
    bl icon13
    bl vcget
    adds r1, r0, #{I13C}
    movs r0, #{ICON13_X[4]}
    bl icon13
    movs r0, #{KX + 1}
    movs r1, #{KY + 1}
    movs r2, #{CW - 1}
    movs r3, #{KH - 1}
    bl xfill
    add sp, #20
    pop {{r4, r5, r6, r7, r8, r9, r10, r11, pc}}

    .align 2
circles:
    .byte {', '.join(str(b) for b in CIRCLES)}
icons13:
    .byte {', '.join(str(b) for b in ICONS_BIN)}
    .align 1

icon13:
    @ 0.18: (x, bitmap, I13USED) a 13x13 icon at rows ICON13_Y..: its rows 0..7, then 8..12 (i13cols; 0.15: icon11)
    push {{r4, r5, r6, lr}}
    mov r4, r0
    adr.w r5, icons13
    movs r2, #{2 * N13}
    mla r5, r1, r2, r5
    movs r1, #{ICON13_Y}
    mov r2, r5
    movs r3, #{N13}
    bl bmp
    mov r0, r4
    movs r1, #{ICON13_Y + 8}
    add.w r2, r5, #{N13}
    movs r3, #{N13}
    bl bmp
    pop {{r4, r5, r6, pc}}

bmp:
    @ 0.12: (x, y, columns, width 1..) a bitmap of byte columns (bit 0 the top row) through col. 0.15A: no dotted
    @ flag (0x100; its last callers, the 7x7 and 9x7 icons, went in 0.15). The kit arrows (0.15A) are the font's
    @ 0x80 / 0x81 glyphs drawn here, the same pixels as 0.15's arrow routine
    push {{r4, r5, r6, r7, lr}}
    mov r4, r0
    mov r5, r1
    mov r6, r2
    mov r7, r3
bm_l:
    ldrb r2, [r6], #1
    mov r0, r4
    mov r1, r5
    bl col
    adds r4, #1
    subs r7, #1
    bne bm_l
    pop {{r4, r5, r6, r7, pc}}

sidelvl:
    @ (first input, inputs, last velocity, full width) -> r0 bar width, r1 1 while loading: while any of
    @ them is still to load, the group's load progress over its present layers (an input's own percent
    @ from lstate, 100 once loaded, weighted by its layers), else the velocity
    push {{r4, r5, r6, r7, r8, r9, r10, lr}}
    sub sp, #8
    mov r4, r0
    adds r5, r0, r1
    mov r6, r2
    mov r10, r3
    movs r7, #0
    mov.w r8, #0
    mov.w r9, #0
sl_in:
    mov r0, r4
    bl lweight
    str r0, [sp]
    mov r0, r4
    bl lstate
    cmn r0, #1
    beq sl_done
    mov.w r8, #1
    b sl_acc
sl_done:
    movs r2, #100
sl_acc:
    ldr r0, [sp]
    add r9, r0
    mla r7, r0, r2, r7
    adds r4, #1
    cmp r4, r5
    blo sl_in
    cmp.w r8, #0
    beq sl_vel
    movs r0, #0
    cmp.w r9, #0
    beq sl_ld
    mul r0, r7, r10
    movs r1, #100
    mul r1, r9, r1
    {udiv('r0', 'r0', 'r1')}
    cmp r0, r10
    it hi
    movhi r0, r10
sl_ld:
    movs r1, #1
    add sp, #8
    pop {{r4, r5, r6, r7, r8, r9, r10, pc}}
sl_vel:
    cmp r6, #127
    it hi
    movhi r6, #127
    mul r0, r6, r10
    movs r1, #127
    {udiv('r0', 'r0', 'r1')}
    movs r1, #0
    add sp, #8
    pop {{r4, r5, r6, r7, r8, r9, r10, pc}}

lweight:
    @ input -> layers present (0..2), +0x1D of its two records at *(kit + 4) + 0x6C + 0x88 x input
    push {{r4, lr}}
    movs r4, #0
    {mov32('r1', KITP)}
    ldr r1, [r1]
    cbz r1, lw_out
    ldr r1, [r1, #4]
    cbz r1, lw_out
    movs r2, #0x88
    mla r1, r0, r2, r1
    adds r1, #0x6c
    ldrb r2, [r1, #0x1d]
    cmp r2, #0
    it ne
    addne r4, #1
    ldrb.w r2, [r1, #0x61]
    cmp r2, #0
    it ne
    addne r4, #1
lw_out:
    mov r0, r4
    pop {{r4, pc}}

ldfld:
    @ (first input, inputs, right x, y) -> r0 = the right x left for the role. 0.3T: a fixed field LFW wide
    @ (the width of 'B.....') ending at the right x, like the tempo. The loader on one of them: its layer
    @ letter at the field's left edge and a dot per 20 % of that layer's file after it ('A', 'A.' ..
    @ 'A.....'); otherwise (waiting) one 2x2 dot stepping over three places across the field (left edge,
    @ middle, right edge), one step per WSTEP ticks, the phase offset by the first input so neighbours differ
    push {{r4, r5, r6, r7, lr}}
    sub sp, #12
    mov r5, r2
    mov r6, r3
    mov r7, r0
    {mov32('r3', PADP)}
    ldr r3, [r3]
    cbz r3, lf_wait
    ldrb.w r4, [r3, #0x20c]
    cmp r4, r0
    blo lf_wait
    add r1, r0
    cmp r4, r1
    bhs lf_wait
    ldrb.w r4, [r3, #0x20d]
    cmp r4, #1
    ite ls
    addls r4, #0x41
    movhi r4, #0x3f
    strb.w r4, [sp]
    bl ldots
    movs r1, #1
    movs r2, #0x2e
lf_dot:
    cbz r0, lf_end
    strb.w r2, [sp, r1]
    adds r1, #1
    subs r0, #1
    b lf_dot
lf_end:
    movs r2, #0
    strb.w r2, [sp, r1]
    sub.w r0, r5, #{LFW - 1}
    mov r1, r6
    mov r2, sp
    bl ptext
    sub.w r0, r5, #{LFW + 3}
    add sp, #12
    pop {{r4, r5, r6, r7, pc}}
lf_wait:
    bl wphase
    add r0, r7
    movs r1, #3
    {udiv('r2', 'r0', 'r1')}
    mls r0, r2, r1, r0
    movs r1, #{(LFW - 2) // 2}
    muls r0, r1
    add r0, r5
    subs r0, #{LFW - 1}
    adds r1, r6, #5
    movs r2, #2
    movs r3, #2
    bl fill
    sub.w r0, r5, #{LFW + 3}
    add sp, #12
    pop {{r4, r5, r6, r7, pc}}

ldots:
    @ () -> 0..5: a dot per 20 % of the file the loader streams (0x10000350 of 0x10000354 chunks while
    @ 0x10000370 is 4; 0 otherwise). 0.15A: from ldchunk; r0..r2 change
    push {{lr}}
    bl ldchunk
    add.w r0, r1, r1, lsl #2
    {udiv('r0', 'r0', 'r2')}
    pop {{pc}}

ldchunk:
    @ 0.15A (was written out in kitprog and lstate): -> r1 the chunks of the streaming file read (LDDONE, 0 unless
    @ LDSTATE is 4, at most the total), r2 its chunks (LDTOTAL; 1, and r1 0, when that is 0). r0 changes
    {mov32('r0', LDTOTAL)}
    ldr r2, [r0]
    {mov32('r0', LDDONE)}
    ldr r1, [r0]
    {mov32('r0', LDSTATE)}
    ldrb r0, [r0]
    cmp r0, #4
    it ne
    movne r1, #0
    cmp r2, #0
    itt eq
    moveq r2, #1
    moveq r1, #0
    cmp r1, r2
    it hi
    movhi r1, r2
    bx lr

wphase:
    @ () -> now() / WSTEP (0.3T: the waiting dot's step)
    push {{lr}}
    bl now
    movw r1, #{WSTEP}
    {udiv('r0', 'r0', 'r1')}
    pop {{pc}}

prole:
    @ (input, right x, y, left x | mode): what the input plays, right-aligned to the right x and cut (from
    @ the end) to fit from the left x. A card sample named <KIT>_<CODE>_<A|B>: the role for CODE from the
    @ table below (the code itself when it is not there, the whole name when it has no '_') of the layer
    @ the last hit played. A built-in sample: the stock name (the record at 0x35088). Mode 0x200 (kick
    @ 0x400: left-aligned at the left x instead. -> r0 = characters drawn. 0.3N dropped the layer letter,
    @ 0.3O the kick-only mode.
    push {{r4, r5, r6, r7, r8, r9, r10, lr}}
    sub sp, #24
    mov r4, r0
    mov r5, r1
    mov r6, r2
    uxtb r7, r3
    and r10, r3, #0x400
    mov.w r9, #0
    bl sname
    cmp r0, #0
    beq pr_out
    mov r8, r0
    {mov32('r0', KITP)}
    ldr r0, [r0]
    ldr r1, [r0, #4]
    ldr r0, [r0]
    adds r0, #0x12
    rsb r2, r4, r4, lsl #3
    add.w r0, r0, r2, lsl #1
    ldrb r9, [r0, #0xd]
    cmp r9, #0
    beq pr_named
    @ 0.3Z: a card input with neither layer present (+0x1D of both layer records, set from the file's 0x80 / 0xA0
    @ being 0xAA) reads N/A instead of a name
    movs r2, #0x88
    mla r1, r4, r2, r1
    ldrb.w r2, [r1, #{0x6C + 0x1D}]
    ldrb.w r1, [r1, #{0x6C + 0x44 + 0x1D}]
    orrs r1, r2
    bne pr_named
    adr r0, na_text
    mov r8, r0
    movs r3, #0
    b pr_name
pr_named:
    ldrb.w r0, [r8]
    cmp r0, #0
    beq pr_none
    movs r3, #0
    cmp r9, #0
    beq pr_bi
    mov r0, r8
pr_us:
    ldrb r1, [r0], #1
    cmp r1, #0
    beq pr_name
    cmp r1, #0x5f
    bne pr_us
    mov r8, r0
    movs r2, #0
    movs r1, #0
pr_cw:
    ldrb.w ip, [r8, r1]
    cmp.w ip, #0
    beq pr_cwd
    cmp.w ip, #0x5f
    beq pr_cwd
    cmp r1, #4
    bhs pr_name
    lsls r0, r1, #3
    lsl.w ip, ip, r0
    orr.w r2, r2, ip
    adds r1, #1
    b pr_cw
pr_cwd:
    cmp r1, #0
    beq pr_name
pr_tab:
    adr r0, roles
pr_tl:
    ldr r1, [r0]
    cmp r1, #0
    beq pr_name
    bic r1, r1, #0xff000000
    cmp r1, r2
    beq pr_bhit
    adds r0, #4
    b pr_tl
pr_bi:
    @ 0.3U: a built-in name: the role of the first BROLES pattern found in it, else the name
    adr r0, broles
pr_bl:
    ldrb r1, [r0]
    cbz r1, pr_bnone
    mov r2, r8
pr_bp:
    ldrb r1, [r2]
    cbz r1, pr_bnext
    movs r3, #0
pr_bc:
    cmp r3, #3
    bhs pr_bhit
    ldrb r1, [r0, r3]
    cbz r1, pr_bhit
    ldrb.w ip, [r2, r3]
    cmp r1, ip
    bne pr_bmis
    adds r3, #1
    b pr_bc
pr_bmis:
    adds r2, #1
    b pr_bp
pr_bnext:
    adds r0, #4
    b pr_bl
pr_bhit:
    @ (card codes too) r0 at the table entry: its name in rnames
    ldrb r1, [r0, #3]
    adr r0, rnames
    add r0, r1
    mov r8, r0
pr_bnone:
    movs r3, #0
pr_name:
    @ copy from r8 up to NUL (card: or '_'), 15 characters at most, trailing spaces cut
    cmp r3, #15
    bhs pr_tr
    ldrb.w r0, [r8, r3]
    cbz r0, pr_tr
    cmp r9, #0
    beq pr_st
    cmp r0, #0x5f
    beq pr_tr
pr_st:
    strb.w r0, [sp, r3]
    adds r3, #1
    b pr_name
pr_tr:
    cbz r3, pr_letter
    subs r0, r3, #1
    ldrb.w r0, [sp, r0]
    cmp r0, #0x20
    bne pr_letter
    subs r3, #1
    b pr_tr
pr_letter:
pr_end:
    movs r0, #0
    strb.w r0, [sp, r3]
    mov r9, r3
pr_fit:
    movs r0, #0
    movs r1, #200
    mov r2, sp
    bl ptext
    subs r1, r5, r7
    adds r1, #1
    cmp r0, r1
    bls pr_draw
    cmp.w r9, #0
    beq pr_out
    sub.w r9, r9, #1
    movs r0, #0
    strb.w r0, [sp, r9]
    b pr_fit
pr_draw:
    subs r0, r5, r0
    adds r0, #1
    cmp.w r10, #0
    it ne
    movne r0, r7
    mov r1, r6
    mov r2, sp
    bl ptext
    b pr_out
pr_none:
    mov.w r9, #0
pr_out:
    mov r0, r9
    add sp, #24
    pop {{r4, r5, r6, r7, r8, r9, r10, pc}}



kitprog:
    @ r0 = width (0..KBAR) of the kit-wide load bar while the kit loads, else -1. Only layers that
    @ exist count (present byte +0x1D of each input's layer record at *(kit + 4) + 0x6C + 0x88 x input
    @ + 0x44 x layer): (layers done + the current layer's chunks done / total) / layers present
    push {{r4, r5, r6, r7, r8, r9, lr}}
    {mov32('r0', KITP)}
    ldr r5, [r0]
    cmp r5, #0
    beq kp_none
    ldrb r0, [r5, #8]
    cmp r0, #2
    bne kp_none
    {mov32('r0', PADP)}
    ldr r0, [r0]
    cbz r0, kp_none
    ldrb.w r4, [r0, #0x20c]
    ldrb.w r6, [r0, #0x20d]
    cmp r4, #{NIN}
    bhs kp_full
    ldr r5, [r5, #4]
    cbz r5, kp_full
    adds r5, #0x6c
    movs r7, #0                 @ layers present
    mov.w r8, #0                @ layers done
    movs r0, #0                 @ input
kp_in:
    movs r1, #0                 @ layer
kp_ly:
    movs r2, #0x44
    muls r2, r1, r2
    movs r3, #0x88
    mla r2, r0, r3, r2
    add r2, r5
    ldrb r2, [r2, #0x1d]
    cbz r2, kp_next
    adds r7, #1
    cmp r0, r4
    blo kp_done
    bhi kp_next
    cmp r1, r6
    bhs kp_next
kp_done:
    add.w r8, r8, #1
kp_next:
    adds r1, #1
    cmp r1, #2
    blo kp_ly
    adds r0, #1
    cmp r0, #{NIN}
    blo kp_in
    cbz r7, kp_full
    @ the current layer's part: chunks done / total while the file streams
    bl ldchunk
    mla r0, r8, r2, r1          @ (done x total + chunks) x KBAR / (present x total)
    movs r3, #{KBAR}
    muls r0, r0, r3
    mul r1, r7, r2
    {udiv('r0', 'r0', 'r1')}
    cmp r0, #{KBAR}
    it hi
    movhi r0, #{KBAR}
    pop {{r4, r5, r6, r7, r8, r9, pc}}
kp_full:
    movs r0, #{KBAR}
    pop {{r4, r5, r6, r7, r8, r9, pc}}
kp_none:
    mov.w r0, #-1
    pop {{r4, r5, r6, r7, r8, r9, pc}}

banner:
    @ replaces the start-up screen's 'bl 0x10D0A' for the version line (0x142B2, string in r3):
    @ two left-aligned lines, labels at x 2 and values at x 54 (8 px per character).
    @ 0.3V: the sensitivity boost starts off at every start-up, and SARR is filled
    push {{r4, lr}}
    mov r4, r3
    {mov32('r0', SBARM)}
    movs r1, #0
    strh r1, [r0]
    strb r1, [r0, #2]
    strh r1, [r0, #3]
    strh r1, [r0, #5]
    movs r2, #0xFF
    strb r2, [r0, #7]
    strb r1, [r0, #8]
    strb r1, [r0, #9]
    strb r1, [r0, #10]
    strb r1, [r0, #11]
    strb r1, [r0, #12]
    strb r1, [r0, #13]
    {mov32('r0', VS2 + 62)}
    strb r1, [r0]
    {mov32('r0', VS + 38)}
    strb r1, [r0]
    @ 0.4: the kit lock starts off and not ready (no LKMAGIC) at every start-up
    {mov32('r0', LOCK)}
    str r1, [r0]
    @ 0.6: the SysEx state starts fresh (events on, everything else off, metrics zero)
    {mov32('r0', MX)}
    str r1, [r0]
    @ 0.8: the pan mirror starts off
    {mov32('r0', PM)}
    str r1, [r0]
    @ 0.9: training off
    {mov32('r0', TR)}
    str r1, [r0]
    @ 0.10: no keys injected, no hit velocity pending, the frame counter at 0
    {mov32('r0', X10)}
    str r1, [r0]
    str r1, [r0, #4]
    bl sbsync
    {mov32('r0', FONTST)}
    movs r1, #0
    strb r1, [r0, #5]
    adr r3, bn_base
    movs r2, #0x30
    movs r1, #0xef
    movs r0, #2
    bl #{TEXT:#x}
    mov r3, r4
    movs r2, #0x30
    movs r1, #0xef
    movs r0, #54
    bl #{TEXT:#x}
    adr r3, bn_patch
    movs r2, #0x44
    movs r1, #0xef
    movs r0, #2
    bl #{TEXT:#x}
    adr r3, bn_name
    movs r2, #0x44
    movs r1, #0xef
    movs r0, #54
    bl #{TEXT:#x}
    adr r3, bn_src
    movs r2, #0x58
    movs r1, #0xef
    movs r0, #2
    bl #{TEXT:#x}
    @ the route is 33 characters: in the 5x7 font (6 px) from one stock space after 'Src:'
    @ (x 42, ends at x 238), centred on the 16 px line
    movs r0, #{SRCX}
    movs r1, #0x58 + 4
    adr r2, bn_route
    movs r3, #{len(SRC)}
    bl textl
    {mov32('r0', FONTST)}
    movs r1, #1
    strb r1, [r0, #5]
    pop {{r4, pc}}
    .align 2
bn_base:
    .ascii "Base:"
    .byte 0
    .align 2
bn_patch:
    .ascii "Patch:"
    .byte 0
    .align 2
bn_name:
    .ascii "{PATCHNAME}"
    .byte 0
    .align 2
bn_src:
    .ascii "Src:"
    .byte 0
    .align 2
bn_route:
    .ascii "{SRC}"
    .byte 0
    .align 2

ptext:
    @ proportional text: (x, y, NUL-terminated string) -> r0 = x after the last inked column;
    @ blank columns around each glyph dropped, 1 px between glyphs, 3 px for a space; y >= 120 measures only
    push {{r4, r5, r6, r7, r8, r9, r10, lr}}
    mov r4, r0
    mov r5, r1
    mov r6, r2
    mov r9, r0
pt_ch:
    ldrb r0, [r6], #1
    cbz r0, pt_out
    cmp r0, #0x20
    bne pt_g
    adds r4, #3
    b pt_ch
pt_g:
    subs r0, #0x20
    cmp r0, #0x62
    it hs
    movhs r0, #0x1f
    add.w r0, r0, r0, lsl #2
    adr r7, font
    add r7, r0
    mov.w r8, #0
    mov.w r10, #0
pt_col:
    cmp r8, #5
    bhs pt_gend
    ldrb.w r2, [r7, r8]
    add.w r8, r8, #1
    cbnz r2, pt_ink
    cmp r10, #0
    beq pt_col
    adds r4, #1
    b pt_col
pt_ink:
    mov.w r10, #1
    cmp r5, #120
    bhs pt_nodraw
    mov r0, r4
    mov r1, r5
    bl col
pt_nodraw:
    adds r4, #1
    mov r9, r4
    b pt_col
pt_gend:
    adds r4, r9, #1
    b pt_ch
pt_out:
    mov r0, r9
    pop {{r4, r5, r6, r7, r8, r9, r10, pc}}

pcentre:
    @ (NUL-terminated string, y, extra width on the right, left x | width << 8) centred in that span
    @ -> r0 = x after the text
    push {{r4, r5, r6, r7, r8, lr}}
    mov r4, r0
    mov r5, r1
    mov r6, r2
    uxtb r7, r3
    ubfx r8, r3, #8, #8
    mov r2, r4
    movs r0, #0
    movs r1, #200
    bl ptext
    add r0, r6
    rsb r0, r0, r8
    asrs r0, r0, #1
    add r0, r7
    mov r1, r5
    mov r2, r4
    bl ptext
    pop {{r4, r5, r6, r7, r8, pc}}

    .align 2

lstate:
    @ pad r0 -> r0 = -1 when the pad is not waiting for its card sample; else
    @ r0 = loading bar width (0..PBAR), r1 = 1 loading now / 0 waiting, r2 = percent (0..99)
    push {{r4, r5, r6, r7, lr}}
    mov r4, r0
    {mov32('r0', KITP)}
    ldr r5, [r0]
    cbz r5, ls_none
    ldrb r0, [r5, #8]
    cmp r0, #2
    bne ls_none
    {mov32('r0', PADP)}
    ldr r0, [r0]
    cbz r0, ls_none
    ldrb.w r1, [r0, #0x20c]
    cmp r4, r1
    blo ls_none
    bhi ls_wait
    ldrb.w r6, [r0, #0x20d]
    movs r7, #1
    ldr r0, [r5, #4]
    cbz r0, ls_nl
    movs r1, #0x88
    mla r0, r4, r1, r0
    ldrb.w r0, [r0, #0x6c + 0x44 + 0x1d]
    cmp r0, #0
    it ne
    movne r7, #2
ls_nl:
    cmp r6, r7
    bhs ls_full
    bl ldchunk
    mla r1, r6, r2, r1
    muls r2, r2, r7
    movs r0, #100
    mul r3, r1, r0
    {udiv('r3', 'r3', 'r2')}
    movs r0, #{PBAR}
    muls r1, r1, r0
    {udiv('r0', 'r1', 'r2')}
    cmp r3, #99
    it hi
    movhi r3, #99
    mov r2, r3
    movs r1, #1
    pop {{r4, r5, r6, r7, pc}}
ls_full:
    movs r0, #{PBAR}
    movs r1, #1
    movs r2, #99
    pop {{r4, r5, r6, r7, pc}}
ls_wait:
    movs r0, #0
    movs r1, #0
    movs r2, #0
    pop {{r4, r5, r6, r7, pc}}
ls_none:
    mov.w r0, #-1
    movs r1, #0
    movs r2, #0
    pop {{r4, r5, r6, r7, pc}}

sname:
    push {{r4, lr}}
    mov r4, r0
    {mov32('r1', KITP)}
    ldr r1, [r1]
    cbz r1, sn_none
    ldr r0, [r1]
    cbz r0, sn_none
    adds r0, #0x12
    rsb r2, r4, r4, lsl #3
    add.w r0, r0, r2, lsl #1
    ldrb r2, [r0, #0xd]
    cbnz r2, sn_card
    ldrh r0, [r0]
    cmp r0, #{NINT}
    bhs sn_none
    add.w r0, r0, r0, lsl #1
    {mov32('r2', INTNAMES)}
    ldr.w r0, [r2, r0, lsl #2]
    pop {{r4, pc}}
sn_card:
    ldr r0, [r1, #4]
    cbz r0, sn_none
    movs r2, #0x88
    mla r0, r4, r2, r0
    adds r0, #0x70
    @ the layer the last hit played alone: B when bit 'input' of VS + 45.. is set (lyset)
    {mov32('r2', VS + 45)}
    lsrs r3, r4, #3
    ldrb r2, [r2, r3]
    and r3, r4, #7
    lsrs r2, r3
    tst r2, #1
    it ne
    addne r0, #0x44
    pop {{r4, pc}}
sn_none:
    movs r0, #0
    pop {{r4, pc}}

xfill:
    push {{r4, r5, r6, r7, r8, r9, lr}}
    mov.w r9, #1
    b f_go
fill:
    push {{r4, r5, r6, r7, r8, r9, lr}}
    mov.w r9, #0
f_go:
    adds r3, r1, r3
    cmp r3, #120
    it hi
    movhi r3, #120
    {mov32('r7', FB)}
f_band:
    cmp r1, r3
    bhs f_out
    and r4, r1, #7
    rsb r5, r4, #8
    subs r6, r3, r1
    cmp r6, r5
    it lo
    movlo r5, r6
    movs r6, #1
    lsls r6, r5
    subs r6, #1
    lsls r6, r4
    lsrs r4, r1, #3
    rsb r4, r4, r4, lsl #4
    add.w r8, r7, r4, lsl #4
    add r8, r0
    movs r4, #0
f_x:
    cmp r4, r2
    bhs f_next
    ldrb.w lr, [r8, r4]
    cmp r9, #0
    ite eq
    orreq lr, lr, r6
    eorne lr, lr, r6
    strb.w lr, [r8, r4]
    adds r4, #1
    b f_x
f_next:
    adds r1, r1, r5
    b f_band
f_out:
    pop {{r4, r5, r6, r7, r8, r9, pc}}

col:
    push {{r4, r5, lr}}
    and r3, r1, #7
    lsls r2, r3
    lsrs r3, r1, #3
    {mov32('r4', FB)}
    rsb r5, r3, r3, lsl #4
    add.w r4, r4, r5, lsl #4
    add r4, r0
c_loop:
    cbz r2, c_out
    cmp r3, #15
    bhs c_out
    ldrb r5, [r4]
    orrs r5, r2
    strb r5, [r4]
    lsrs r2, r2, #8
    adds r3, #1
    adds r4, #240
    b c_loop
c_out:
    pop {{r4, r5, pc}}

textl:
    @ (x, y, string, length 1..) in the 5x7 font at 6 px a character, lowercase kept: the start-up screen's Src line,
    @ its one caller. 0.15A: glyph folded in (each glyph's five columns through bmp), no capitals-only entry (text,
    @ no caller since 0.10B) and no clamp of characters past 0x7F (the line has none)
    push {{r4, r5, r6, r7, lr}}
    mov r4, r0
    mov r5, r1
    mov r6, r2
    mov r7, r3
t_loop:
    ldrb r2, [r6], #1
    subs r2, #0x20
    add.w r2, r2, r2, lsl #2
    adr r3, font
    add r2, r3
    mov r0, r4
    mov r1, r5
    movs r3, #5
    bl bmp
    adds r4, #6
    subs r7, #1
    bne t_loop
    pop {{r4, r5, r6, r7, pc}}

nbeats:
    @ 0.11: -> r0 the beats in the metronome's bar as 0.4A reads them: MSTATE + 6 when it accents (MSTATE + 3 clear)
    @ and is 1..9, else 4. Only r0 and r2 change
    {mov32('r0', MSTATE)}
    ldrb r2, [r0, #3]
    ldrb r0, [r0, #6]
    cbnz r2, nb_4
    subs r2, r0, #1
    cmp r2, #9
    it lo
    bxlo lr
nb_4:
    movs r0, #4
    bx lr

mbeat1:
    @ 0.11: -> r0 1 when the last beat click (MBEAT) is the bar's first beat, else 0. Only r0..r2 change
    push {{lr}}
    bl nbeats
    {mov32('r2', MBEAT)}
    ldrb r2, [r2]
    {udiv('r1', 'r2', 'r0')}
    mls r1, r1, r0, r2
    movs r0, #0
    cmp r1, #0
    it eq
    moveq r0, #1
    pop {{pc}}

tolms:
    @ 0.11: (BPM) -> r0 the timing window in ms by the setting (S_WIN): NORMAL min(TOL_MAX_MS, TOL_PCT % of a 16th),
    @ rounded, as 0.4A; TIGHT half of that; EASY (EASY_A - 2 x BPM) / 3, at least EASY_MIN. 0.16: GENTLE twice EASY.
    @ r1..r3 kept
    push {{r1, r2, r3, lr}}
    mov r1, r0
    bl trget
    ldrb.w r2, [r0, #{S_WIN}]
    movw r0, #{TOL_PCT * 150}
    add.w r0, r0, r1, lsr #1
    {udiv('r0', 'r0', 'r1')}
    cmp r0, #{TOL_MAX_MS}
    it hi
    movhi r0, #{TOL_MAX_MS}
    cmp r2, #1
    beq tl_out
    cmp r2, #2
    beq tl_half
    movs r0, #{EASY_MIN}
    cmp r1, #{(EASY_A - 3 * EASY_MIN) // 2}
    bhs tl_easy
    movw r0, #{EASY_A}
    sub.w r0, r0, r1, lsl #1
    movs r3, #3
    {udiv('r0', 'r0', 'r3')}
tl_easy:
    cmp r2, #{W_GENTLE}
    it eq
    lsleq r0, r0, #1
    b tl_out
tl_half:
    lsrs r0, r0, #1
tl_out:
    pop {{r1, r2, r3, pc}}

msil:
    @ 0.11: (TR) -> r0 1 when the metronome's bar is a silent one of the drop-out (S_DROP): bars 2, 4, 6 ... (T_BAR),
    @ else 0. r1 changes
    ldrb.w r1, [r0, #{S_DROP}]
    cbz r1, ms_no
    ldrb.w r1, [r0, #{T_BAR}]
    cbz r1, ms_no
    mvns r0, r1
    and r0, r0, #1
    bx lr
ms_no:
    movs r0, #0
    bx lr

moutb:
    @ 0.11: in place of the stock's `ldr r3, [r3]; blx r3` at the metronome callback's six beat sends (r0 0x91, r1 the
    @ note, r2 the velocity, r3 the synth input's pointer; lr back after the blx): nothing in a silent bar of the
    @ drop-out; with the accent on (S_NOACC clear), the bar's first beat ACCENT louder (at most 127) and every other
    @ click at most 127 - ACCENT. A velocity of 0 (level 0) stays 0
    push {{r0, r1, r2, r3, r4, lr}}
    bl mbeat1
    mov r4, r0
    b mo_go
mouts:
    @ 0.11: the same at its two sends of a click between the beats
    push {{r0, r1, r2, r3, r4, lr}}
    movs r4, #0
mo_go:
    bl trget
    bl msil
    cbz r0, mo_snd
    pop {{r0, r1, r2, r3, r4, pc}}
mo_snd:
    bl trget
    ldrb.w r1, [r0, #{S_NOACC}]
    ldr r2, [sp, #8]
    cbnz r1, mo_send
    cbz r2, mo_send
    cbz r4, mo_low
    adds r2, #{ACCENT}
    cmp r2, #127
    it hi
    movhi r2, #127
    b mo_set
mo_low:
    cmp r2, #{127 - ACCENT}
    it hi
    movhi r2, #{127 - ACCENT}
mo_set:
    str r2, [sp, #8]
mo_send:
    pop {{r0, r1, r2, r3, r4, lr}}
    ldr r3, [r3]
    bx r3

mpulse:
    @ 0.11: -> r0 the beat pulse's level for a pad nothing else lights: PULSE1 on the bar's first beat, PULSE0 on the
    @ others, for PULSE_T ticks after the beat click, while the metronome runs, the pulse is on and the bar is not a
    @ silent one of the drop-out; else 0
    push {{r4, lr}}
    bl trget
    mov r4, r0
    ldrb.w r0, [r4, #{S_NOPULSE}]
    cbnz r0, mp_zero
    {mov32('r0', METRO)}
    ldrb r0, [r0]
    cmp r0, #1
    bne mp_zero
    mov r0, r4
    bl msil
    cbnz r0, mp_zero
    bl now
    {mov32('r1', VS2 + 56)}
    ldr r1, [r1]
    subs r0, r0, r1
    cmp r0, #{PULSE_T}
    bhs mp_zero
    bl mbeat1
    cmp r0, #0
    ite ne
    movne r0, #{PULSE1}
    moveq r0, #{PULSE0}
    pop {{r4, pc}}
mp_zero:
    movs r0, #0
    pop {{r4, pc}}

mbar:
    @ 0.11: (now, r3 the beat) from mcheck at a beat click, before its time is noted. On the bar's first beat: the bar
    @ count (T_BAR + 1, or 0 when the last beat click is MGAP ticks old: the metronome was off), free play's drift of
    @ the bar that ended (drclose T_FR), and a redraw. r0 kept
    push {{r0, r4, r5, lr}}
    mov r5, r0
    bl nbeats
    {udiv('r1', 'r3', 'r0')}
    mls r1, r1, r0, r3
    cbnz r1, mbr_out
    bl trget
    mov r4, r0
    {mov32('r1', VS2 + 56)}
    ldr r1, [r1]
    subs r1, r5, r1
    ldrb.w r0, [r4, #{T_BAR}]
    adds r0, #1
    cmp r1, #{MGAP}
    it hs
    movhs r0, #0
    strb.w r0, [r4, #{T_BAR}]
    add.w r0, r4, #{T_FR}
    bl drclose
    {mov32('r0', VS + 7)}
    movs r1, #1
    strb r1, [r0]
mbr_out:
    pop {{r0, r4, r5, pc}}

frdrift:
    @ 0.11: (ip the hit's surplus in ms) from hitbpm: into free play's drift record. r0..r3 kept
    push {{r0, r1, r2, r3, r4, lr}}
    bl trget
    add.w r0, r0, #{T_FR}
    mov r1, ip
    bl dradd
    pop {{r0, r1, r2, r3, r4, pc}}

trdrift:
    @ 0.11: from trtick, a hit on a note: its offset from the step (r7, ticks x steps per beat r9) into the run's
    @ drift record in ms (r7 / 2 r9, toward 0). r0..r3 kept
    push {{r0, r1, r2, r3, r4, lr}}
    lsl.w r1, r9, #1
    {sdiv('r1', 'r7', 'r1')}
    bl trget
    add.w r0, r0, #{T_DR}
    bl dradd
    pop {{r0, r1, r2, r3, r4, pc}}

dradd:
    @ 0.11: (drift record, ms) the sum + ms, its hits + 1 (at most 255), with interrupts held off (cpsid: no caller
    @ runs with them off). r2 changes
    cpsid i
    ldr r2, [r0]
    add r2, r1
    str r2, [r0]
    ldrb r2, [r0, #4]
    cmp r2, #255
    it lo
    addlo r2, #1
    strb r2, [r0, #4]
    cpsie i
    bx lr

drclose:
    @ 0.11: (drift record) a bar's end: its hits into +5 and their mean error (sum / hits, rounded half away from 0)
    @ into +6, then the sum and hits from 0, with interrupts held off. r1, r2 change
    cpsid i
    ldr r1, [r0]
    ldrb r2, [r0, #4]
    strb r2, [r0, #5]
    cbz r2, dc_set
    lsls r1, r1, #1
    cmp r1, #0
    ite lt
    sublt r1, r1, r2
    addge r1, r1, r2
    lsls r2, r2, #1
    {sdiv('r1', 'r1', 'r2')}
dc_set:
    strh r1, [r0, #6]
    movs r1, #0
    str r1, [r0]
    strb r1, [r0, #4]
    cpsie i
    bx lr

trcnt:
    push {{lr}}
    @ 0.11: -> r0 during a lesson's count-in (the run on, T_BEAT below 0 after its first click) its beat, else 0. 0.12:
    @ the metronome's beat, 1 .. its beats (nbeats; 0.11 counted the lesson's); the stat line reads 'COUNT n' (0.11 drew it big)
    bl trget
    ldrb r1, [r0, #{T_MODE}]
    cmp r1, #4
    bne tc_no
    ldrsh.w r1, [r0, #{T_BEAT}]
    cmp r1, #0
    bge tc_no
    cmn.w r1, #32768
    beq tc_no
    bl nbeats
    adds.w r1, r1, r0, lsl #1
    bmi tc_no
    {udiv('r3', 'r1', 'r0')}
    mls r1, r3, r0, r1
    adds r0, r1, #1
    pop {{pc}}
tc_no:
    movs r0, #0
    pop {{pc}}

    .align 2
font:
{FONT_ASM}
    .align 2
roles:
{ROLES_ASM}
broles:
{BROLES_ASM}
rnames:
{RNAMES_ASM}
    .align 2
na_text:
    .byte 0x4E, 0x2F, 0x41, 0, 0, 0, 0, 0
"""

def bl(src, dst):
    """Thumb-2 BL encoded by hand (keystone gets absolute targets wrong)."""
    off = dst - (src + 4)
    assert -(1 << 24) <= off < (1 << 24) and off % 2 == 0
    s = (off >> 24) & 1
    i1, i2 = (off >> 23) & 1, (off >> 22) & 1
    imm10, imm11 = (off >> 12) & 0x3ff, (off >> 1) & 0x7ff
    j1, j2 = (~i1 ^ s) & 1, (~i2 ^ s) & 1
    return struct.pack('<HH', 0xF000 | (s << 10) | imm10, 0xD000 | (j1 << 13) | (j2 << 11) | imm11)

def bw(src, dst):
    """Thumb-2 B.W (T4), encoded like BL."""
    b = bl(src, dst)
    return b[:2] + struct.pack('<H', struct.unpack('<H', b[2:])[0] & ~0x4000)

def fix_abs_calls(code, calls):
    """Re-encode every call to a firmware routine. Keystone gets absolute targets wrong by a few bytes, more the
    further the call is from them (by more than 1 KB past 0x3B000), so each call, found by check_refs at its
    source line, is encoded again by hand with the target the source names."""
    want = [int(t, 0) for t in re.findall(r'^\s*bl #(0x[0-9a-f]+)\s*$', ASM, re.M)]
    assert set(want) <= set(ABS), [hex(t) for t in set(want) - set(ABS)]
    assert sorted(t for _, t in calls) == sorted(want), 'every call found'
    code = bytearray(code)
    for a, w in calls:
        code[a - CODE:a - CODE + 4] = bl(a, w)
    return bytes(code)

def disasm(code, skip):
    """The new code's instructions, skipping the (address, length) data ranges: tables and literal pools."""
    md = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_THUMB)
    md.skipdata = True
    ins, a = [], CODE
    for o, n in sorted(skip) + [(CODE + len(code), 0)]:
        if o > a:
            ins += list(md.disasm(code[a - CODE:o - CODE], a))
        a = max(a, o + n)
    return ins

# 0.13: the four metronome help settings as items of the stock metronome page (Options -> Metronome, Up+Right held).
# The page (entry 0x1678A) has six items on one screen, its cursor at MMCUR (0..5, the one before at +1), Up / Down
# (+0x30 / +0x34 of the handler table) moving it with a wrap, and 0x166BC installing the item's Left / Right (+0x24 /
# +0x20). Its screen command 2 draws the page whole (0x1289E: the title, then a row per item, 12 px font at y 40, 56,
# 72, 88, 104, the value at x 160 inverted under the cursor) or redraws two rows (0x128EA: the cursor and the one before).
# Ours are cursor 6..9 on a second screen with the same title and rows: DROPOUT, PULSE, ACCENT, WINDOW
MMCUR = 0x100001EC        # the metronome page's cursor (+1: the one before)
MMST = 0x100029C4         # the page state: +0x20 Right, +0x24 Left, +0x30 Up, +0x34 Down
MMQ = 0x10934             # queue a screen command (screen, kind, 0)
MMSET = 0x166BC           # install the cursor item's Left / Right
MMENTRY = 0x167B8         # the entry's bl MMQ (2, 0, 0), after its handlers are in
MMFULLS, MMFULL0 = 0x129EA, 0x1289E   # screen 2, kind 0: the bl of the whole page
MMCURS, MMCUR0 = 0x129F6, 0x128EA     # screen 2, kind 1: the bl of the cursor rows
MMFIELDS = [0x120FA, 0x1217C, 0x121D8, 0x12280, 0x1237C, 0x123C2, 0x1241C]   # the stock rows (TIME-SIG in three parts)
MMTITLE = 0x3341D         # 'METRONOME'
FONTSET = 0x10B82         # the font of FONTST + 0 into the text state
CLRBANDS = 0x108DC        # (first band, end band) cleared
ABS = ABS + (MMQ, MMSET, MMFULL0, MMCUR0, FONTSET, CLRBANDS, *MMFIELDS)   # 0.13: the stock routines the menu items call
MMLABELS = ['DROPOUT:', 'PULSE:', 'ACCENT:', 'WINDOW:']
MMLW = 9                  # 0.15A: bytes a label (the longest and its NUL; 0.13 had 16)
assert max(len(t) for t in MMLABELS) < MMLW
MMVALS = ['OFF', 'ON', 'GENTLE', 'EASY', 'NORMAL', 'TIGHT']
MMITEMS = [(S_DROP - 1000, 0, 1), (S_NOPULSE - 1000, 1, 1), (S_NOACC - 1000, 1, 1), (S_WIN - 1000, 1, 3)]
# (TR + 1000 + n, k, max): the value shown is (byte + k) & max, so the off flags (k 1) show ON for 0, and the window
# (0.16, k 1) shows GENTLE (3) first, then EASY, NORMAL, TIGHT (0..2); 0.13 to 0.15 had an off-flag bit in place of k
assert all(mx in (1, 3) and k in (0, 1) for _, k, mx in MMITEMS) and len(MMVALS) == 2 + len(WINS)
MMDATA_BIN = (bytes(b for n, inv, mx in MMITEMS for b in (n | inv << 4, mx)) + b''.join(t.encode().ljust(MMLW, b'\0') for t in MMLABELS)
              + b''.join(t.encode().ljust(6).ljust(8, b'\0') for t in MMVALS))
def mm_asm():
    return f"""
mmenter:
    @ 0.13: (in place of the metronome page entry's draw request) our Up / Down, and the cursor back to the first
    @ item when it was left on one of ours; then the request
    push {{r0, r1, r2, lr}}
    {mov32('r3', MMST)}
    adr.w r0, mmup
    adds r0, #1
    str r0, [r3, #0x30]
    adr.w r0, mmdown
    adds r0, #1
    str r0, [r3, #0x34]
    {mov32('r3', MMCUR)}
    ldrb r0, [r3]
    cmp r0, #6
    blo mme_go
    movs r0, #0
    strb r0, [r3]
    strb r0, [r3, #1]
    bl #{MMSET:#x}
mme_go:
    pop {{r0, r1, r2}}
    bl #{MMQ:#x}
    pop {{pc}}

mmdown:
    @ 0.13: Down: the next item, 0..5 the stock's, 6..9 ours, after 9 the first
    push {{r4, lr}}
    {mov32('r1', MMCUR)}
    ldrb r0, [r1]
    strb r0, [r1, #1]
    adds r0, #1
    cmp r0, #9
    it hi
    movhi r0, #0
    b mm_mv
mmup:
    @ 0.13: Up: the item before, before the first our last
    push {{r4, lr}}
    {mov32('r1', MMCUR)}
    ldrb r0, [r1]
    strb r0, [r1, #1]
    subs r0, #1
    it mi
    movmi r0, #9
mm_mv:
    strb r0, [r1]
    bl mmkeys
    movs r0, #2
    movs r1, #1
    movs r2, #0
    bl #{MMQ:#x}
    pop {{r4, pc}}

mmkeys:
    @ 0.13: the cursor item's Left / Right: the stock's (MMSET), or ours
    push {{lr}}
    {mov32('r1', MMCUR)}
    ldrb r0, [r1]
    cmp r0, #6
    bhs mk_ours
    bl #{MMSET:#x}
    pop {{pc}}
mk_ours:
    {mov32('r3', MMST)}
    adr.w r0, mminc
    adds r0, #1
    str r0, [r3, #0x20]
    adr.w r0, mmdec
    adds r0, #1
    str r0, [r3, #0x24]
    pop {{pc}}

mminc:
    @ 0.13: Right on one of ours: its next value (ON after OFF, NORMAL after EASY ...), Left the one before; they stop at
    @ the ends, as the stock items do (0.16: the window GENTLE, EASY, NORMAL, TIGHT, in the order shown: mmitems' k). The same bytes as the METRONOME HELP screen and SysEx globals 18..21
    movs r3, #1
    b mm_step
mmdec:
    mov.w r3, #-1
mm_step:
    push {{r4, r5, lr}}
    mov r5, r3
    bl trget
    {mov32('r1', MMCUR)}
    ldrb r1, [r1]
    subs r1, #6
    adr.w r2, mmitems
    add.w r2, r2, r1, lsl #1
    ldrb r3, [r2]
    ldrb r2, [r2, #1]
    and r1, r3, #15
    addw r1, r1, #1000
    add r1, r0
    ldrb r0, [r1]
    add.w r0, r0, r3, lsr #4
    ands r0, r2
    adds r0, r0, r5
    it mi
    movmi r0, #0
    cmp r0, r2
    it gt
    movgt r0, r2
    sub.w r0, r0, r3, lsr #4
    ands r0, r2
    strb r0, [r1]
    movs r0, #2
    movs r1, #1
    movs r2, #0
    bl #{MMQ:#x}
    pop {{r4, r5, pc}}

mmrows:
    @ 0.13: our four rows, as the stock's: the label at x 0, the value at x 160, inverted under the cursor
    push {{r4, r5, r6, lr}}
    movs r4, #0
    {mov32('r5', FONTST)}
mr_l:
    movs r0, #1
    strb r0, [r5]
    bl #{FONTSET:#x}
    movs r0, #0
    strb r0, [r5, #4]
    strb r0, [r5, #5]
    adr.w r3, mmlab
    add.w r3, r3, r4, lsl #3
    add r3, r4
    lsls r2, r4, #4
    adds r2, #40
    movs r1, #0xef
    movs r0, #0
    bl #{TEXT:#x}
    {mov32('r1', MMCUR)}
    ldrb r1, [r1]
    subs r1, #6
    cmp r1, r4
    ite eq
    moveq r0, #1
    movne r0, #0
    strb r0, [r5, #4]
    bl trget
    adr.w r2, mmitems
    add.w r2, r2, r4, lsl #1
    ldrb r3, [r2]
    ldrb r2, [r2, #1]
    and r1, r3, #15
    addw r1, r1, #1000
    ldrb r1, [r0, r1]
    add.w r1, r1, r3, lsr #4
    ands r1, r2
    cmp r4, #3
    it eq
    addeq r1, #2
    lsls r1, r1, #3
    adr.w r3, mmvals
    add r3, r1
    lsls r2, r4, #4
    adds r2, #40
    movs r1, #0xef
    movs r0, #0xa0
    bl #{TEXT:#x}
    adds r4, #1
    cmp r4, #4
    blo mr_l
    {mov32('r0', DIRTY)}
    ldrh r1, [r0]
    orr r1, r1, #0x1FE0
    strh r1, [r0]
    pop {{r4, r5, r6, pc}}

mmfull:
    @ 0.13: the whole page (screen 2, kind 0): the stock's, or with the cursor on ours, the title as the stock draws
    @ it and our rows
    push {{r4, lr}}
    {mov32('r0', MMCUR)}
    ldrb r0, [r0]
    cmp r0, #6
    bhs mf_ours
    bl #{MMFULL0:#x}
    pop {{r4, pc}}
mf_ours:
    {mov32('r4', FONTST)}
    movs r0, #2
    strb r0, [r4]
    bl #{FONTSET:#x}
    movs r0, #0
    strb r0, [r4, #4]
    movs r0, #1
    strb r0, [r4, #5]
    {mov32('r3', MMTITLE)}
    movs r2, #8
    movs r1, #0xef
    movs r0, #0
    bl #{TEXT:#x}
    {mov32('r0', DIRTY)}
    ldrh r1, [r0]
    orr r1, r1, #3
    strh r1, [r0]
    bl mmrows
    pop {{r4, pc}}

mmcur:
    @ 0.13: the cursor moved (screen 2, kind 1): within the stock's items the stock's two rows; within ours our rows;
    @ across, the rows' bands cleared and the other screen's rows drawn
    push {{r4, lr}}
    {mov32('r1', MMCUR)}
    ldrb r0, [r1]
    ldrb r2, [r1, #1]
    cmp r0, #6
    ite hs
    movhs r3, #1
    movlo r3, #0
    cmp r2, #6
    it hs
    eorhs r3, r3, #1
    cbnz r3, mc_page
    cmp r0, #6
    bhs mc_ours
    bl #{MMCUR0:#x}
    pop {{r4, pc}}
mc_page:
    movs r0, #5
    movs r1, #15
    bl #{CLRBANDS:#x}
    {mov32('r0', DIRTY)}
    ldrh r1, [r0]
    movw r2, #0x7FE0
    orrs r1, r2
    strh r1, [r0]
    {mov32('r0', MMCUR)}
    ldrb r0, [r0]
    cmp r0, #6
    blo mc_stock
mc_ours:
    bl mmrows
    pop {{r4, pc}}
mc_stock:
{''.join(f'    bl #{a:#x}\n' for a in MMFIELDS)}    pop {{r4, pc}}

    .align 2
mmitems:
    .byte {', '.join(str(n | inv << 4) + ', ' + str(mx) for n, inv, mx in MMITEMS)}
mmlab:
    .byte {', '.join(str(b) for b in b''.join(t.encode().ljust(MMLW, b'\0') for t in MMLABELS))}
mmvals:
    .byte {', '.join(str(b) for b in b''.join(t.encode().ljust(6).ljust(8, b'\0') for t in MMVALS))}
    .align 1
"""

ENTRY = {n: CODE + 4 * k for k, n in enumerate(   # the veneers at the start of the code, in this order (0.9 clean: kread gone)
    ['capture', 'post', 'inshook', 'flush', 'evlog', 'vel', 'vdraw', 'vstage', 'vloop', 'banner', 'mclick', 'hhcal',
     'senstext', 'kgnext', 'kgprev', 'kgsel', 'lctext', 'lbtext', 'ledisr', 'ledtap', 'ledsoff', 'ledusb', 'usbrx',
     'dinrx', 'pan0', 'pan6', 'pan5', 'keyscan', 'moutb', 'mouts', 'mmenter', 'mmfull', 'mmcur'])}
DATA = (FONT, ROLES_BIN, BROLES_BIN, RNAMES_BIN, PADTAB_BIN, GLOBTAB_BIN, TRDATA_BIN, BORDERS_BIN, GRIDLINES_BIN, bytes(CIRCLES) + ICONS_BIN, MMDATA_BIN)   # tables in the code: skipped by the call checks

def full_asm(flush=None):
    a = ASM0.replace('{MXCODE}', mx_asm()).replace('{TRCODE}', tr_asm()).replace('{MMCODE}', mm_asm())
    return litpools(a, poolplan(a) if flush is None else flush)
ASM = None                # the source as last assembled (assemble)


def labels(asm):
    """Every label of the source and its address, from a table of .word entries appended after the code."""
    import re
    labs = re.findall(r'^([A-Za-z_][A-Za-z0-9_]*):', asm, re.M)
    ks = keystone.Ks(keystone.KS_ARCH_ARM, keystone.KS_MODE_THUMB)
    enc, _ = ks.asm(asm + '\n    .align 2\nzz_labtab:\n' + ''.join(f'    .word {l}\n' for l in labs), CODE)
    b = bytes(enc)[-4 * len(labs):] if labs else b''
    return bytes(enc)[:-4 * len(labs) or None], {l: int.from_bytes(b[4 * i:4 * i + 4], 'little') for i, l in enumerate(labs)}

def check_refs(asm, code):
    """Every branch, cbz/cbnz, internal bl, adr and pc-relative ldr that names a label must reach that label.
    Keystone gets some of these wrong without a word: a cbz past its 126 bytes, a narrow branch it did not widen.
    A marker label goes in front of each such line (in front of its IT, inside an IT block); labels add no bytes,
    so the marked source must assemble to the same code, and the instruction at each marker is decoded and its
    target compared with the label's address. -> the labels' addresses"""
    out, refs = [], []
    it_idx, it_left, it_k = None, 0, 0
    for ln in asm.split('\n'):
        st = ln.strip()
        isins = st and not st.startswith('@') and not st.startswith('.') and not re.match(r'^[A-Za-z_]\w*:', ln)
        m = REFLINE.match(ln) or ABSLINE.match(ln)
        inblk = isins and it_left > 0
        if m and m.group(3) not in REGNAMES:
            name = f'zz_ref{len(refs)}'
            off = int(m.group(4).replace(' ', '')) if m.re is REFLINE and m.group(4) else 0   # adr.w r, label - n
            if inblk:
                out.insert(it_idx, name + ':')
                it_idx += 1
                refs.append((name, it_k + 1, m.group(3), st, off))
            else:
                out.append(name + ':')
                refs.append((name, 0, m.group(3), st, off))
        if inblk:
            it_left -= 1
            it_k += 1
        out.append(ln)
        mi = ITLINE.match(ln)
        if mi:
            it_idx, it_left, it_k = len(out) - 1, len(mi.group(1)) - 1, 0
    got, addr = labels('\n'.join(out))
    assert got[:len(code)] == code and len(got) - len(code) < 4, 'marker labels changed the code'   # then the table's .align
    md = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_THUMB)
    bad = []
    calls = []
    for name, k, lab, st, off in refs:
        a = addr[name]
        ins = list(md.disasm(code[a - CODE:a - CODE + 24], a))
        i = ins[k]
        if lab.startswith('0x'):                      # a firmware routine: fix_abs_calls re-encodes it
            assert i.mnemonic == 'bl' and abs(int(i.op_str.lstrip('#'), 0) - int(lab, 0)) <= 4096, (hex(a), i.mnemonic, i.op_str, st)   # 0.18: 2048 -> 4096, keystone's error past 0x3E800
            calls.append((i.address, int(lab, 0)))
            continue
        t = addr.get(lab)
        t = t if t is None else t + off
        ops = i.op_str
        if i.mnemonic.startswith('ldr'):
            q = ops.split('[pc, #')
            got_t = ((i.address + 4) & ~3) + int(q[1].rstrip(']'), 0) if len(q) == 2 else None
        elif i.mnemonic == 'adr' or (i.mnemonic in ('addw', 'subw') and ', pc, #' in ops):
            imm = int(ops.split('#')[-1], 0)
            got_t = ((i.address + 4) & ~3) + (-imm if i.mnemonic == 'subw' else imm)
        elif i.mnemonic == 'nop' and st.startswith('cb'):
            got_t = i.address + 2                     # a cbz to the next instruction assembles to a nop
        else:
            got_t = int(ops.split('#')[-1], 0) if '#' in ops else None
        if t is None or got_t != t:
            bad.append((hex(i.address), i.mnemonic, ops, st, t and hex(t)))
    assert not bad, bad[:8]
    return addr, calls

def assemble():
    global ASM, LABELS
    ks = keystone.Ks(keystone.KS_ARCH_ARM, keystone.KS_MODE_THUMB)
    ASM = full_asm()
    enc, _ = ks.asm(ASM, CODE)
    LABELS, calls = check_refs(ASM, bytes(enc))
    code = fix_abs_calls(bytes(enc), calls)
    data = [(CODE + code.find(t), len(t)) for t in DATA]
    data += [(a, LABELS[l + '_end'] - a) for l, a in LABELS.items() if l.startswith('dat_') and not l.endswith('_end')]   # 0.10B: tables made by the source
    assert all(o > CODE for o, _ in data)
    pools = [(a, 4) for l, a in LABELS.items() if l.startswith('zz_lp')]
    ins = disasm(code, data + pools)
    addrs = {i.address: i for i in ins}
    # veneers land on the right first instructions
    first = {}
    for name, v in ENTRY.items():
        i = addrs[v]
        assert i.mnemonic == 'b.w', (name, i.mnemonic)
        first[name] = int(i.op_str.lstrip('#'), 0)
    assert addrs[first['capture']].op_str == 'r5, #3'
    for n in ('pan0', 'pan6', 'pan5'):
        assert addrs[first[n]].mnemonic == 'ldrsb.w', n
    for n in ENTRY:
        if n not in ('capture', 'pan0', 'pan6', 'pan5'):
            assert addrs[first[n]].mnemonic.startswith('push'), n
    # every bl goes to a known absolute routine or to an internal routine start (check_refs: to the label named)
    for i in ins:
        if i.mnemonic == 'bl':
            t = int(i.op_str.lstrip('#'), 0)
            if t in ABS:
                continue
            assert t in addrs and addrs[t].mnemonic in ('push', 'push.w', 'mov', 'movw', 'add.w', 'addw', 'lsrs', 'ldrb', 'ldrb.w', 'ldr', 'adr', 'adr.w', 'movs', 'cmp', 'cpsid'), ('bad call', hex(i.address), hex(t))
    return code, first

HOOKS = [  # site, original target (None = the scanner type test), our entry
    (0x22CF6, None, 'capture'),
    (0x1F038, OPENKITS, 'post'),
    (0x21662, OPENKITS, 'post'),
    (0x22C54, INSERT, 'inshook'),
    (0xDDCE, PKTICK, 'flush'),
    (0x14D54, KEYNEXT, 'evlog'),
    (0x2BAC4, VEL, 'vel'),        # pad hit velocity, external trigger branch
    (0x2BCB0, VEL, 'vel'),
    (0x2BFA0, VEL, 'vel'),
    (0x2C168, VEL, 'vel'),        # pads 1..8 (index = event byte 0)
    (0x14516, PUSH, 'vdraw'),     # screen manager: end-of-tick push
    (0xDDDE, SCRMGR, 'vloop'),    # main loop: the screen manager, then the view every EVERY passes
    (0x143D4, PUSH, 'vstage'),       # staged home-screen redraw push
    (0x142B2, TEXT, 'banner'),       # start-up screen: the version line
    (SENSTEXT, TEXT, 'senstext'),    # 0.3Z: home screen SENS field: the boosted level while the boost is on
    (0x1A860, KITNEXT, 'kgnext'),    # 0.4: the kit request state machine (0x1A7B6): next, previous, by number; blocked while locked
    (0x1A866, KITPREV, 'kgprev'),
    (0x1A870, KITSEL, 'kgsel'),
    (0x191EC, KITNEXT, 'kgnext'),    # 0.4: a page's Right / Left handlers that change the kit after 0x1859E
    (0x191F8, KITPREV, 'kgprev'),
    (0x10F90, TEXT, 'lctext'),       # 0.4: home kit line, card kit: 'C' -> 'LC' while locked
    (0x11006, TEXT, 'lbtext'),       # 0.4: home kit line, built-in kit (the name): then an inverted 'L' at the right while locked
    (0xE592, LEDSCAN, 'ledisr'),     # 0.5: timer 0 interrupt: our pad levels into LEDBUF, then the stock LED and key scan
    (0x2F798, USBLED, 'ledusb'),     # 0.5: USB storage loop: the LEDs go back to the stock (its animation) at once
    (USBSITE, USBPARSE, 'usbrx'),    # 0.6: USB MIDI bytes to the SysEx command parser, then the stock parser
    (DINSITE, DINPARSE, 'dinrx'),    # 0.6: 5-pin MIDI In: the stock parser, then the bytes it took to the SysEx parser
    (KEYSITE, KEYSCAN, 'keyscan'),   # 0.10: the key scanner reads the raw key byte OR the injected keys
    (MMENTRY, MMQ, 'mmenter'),       # 0.13: the metronome page's entry, its draw request: our Up / Down first
    (MMFULLS, MMFULL0, 'mmfull'),    # 0.13: the page's full draw: ours while the cursor is on our items
    (MMCURS, MMCUR0, 'mmcur'),       # 0.13: the page's cursor redraw
]

JUMPS = [  # site, original bytes, our entry: the first instruction becomes b.w (0.3P)
    (MCLICK, bytes.fromhex('2de9f041'), 'mclick'),   # push.w {r4-r8, lr}
    (HHCAL, bytes.fromhex('91f800c0'), 'hhcal'),     # ldrb.w ip, [r1] (0.3U)
    (LEDSET, bytes.fromhex('70b50b46'), 'ledtap'),   # push {r4-r6, lr}; mov r3, r1 (0.5)
    (SNDOFF, bytes.fromhex('10b57b4c'), 'ledsoff'),   # push {r4, lr}; ldr r4, [pc, #0x1ec] (0.5)
]

def load_official(path):
    """The two update files from the official zip (or a folder holding them), checked."""
    files = {}
    if os.path.isdir(path):
        for name in OFFICIAL:
            files[name] = open(os.path.join(path, name), 'rb').read()
    else:
        z = zipfile.ZipFile(path)
        for n in z.namelist():
            base = os.path.basename(n)
            if base in OFFICIAL:
                files[base] = z.read(n)
    for name, want in OFFICIAL.items():
        if name not in files:
            sys.exit(f'{name} not found in {path}')
        got = hashlib.sha256(files[name]).hexdigest()
        if got != want:
            sys.exit(f'{name}: sha256 {got} is not the official v1.1.00 file')
    return files

def build(official):
    code, first = assemble()
    out = {}
    for name in ('LDSP_UPD.DAT', 'LDSP2UPD.DAT'):
        hdr, app, data, tail = sppack.split(official[name])
        app = bytearray(app)
        o = CODE - BASE
        assert not any(app[o:o + len(code)]) and o + len(code) < len(app), 'code area'
        app[o:o + len(code)] = code
        for site, orig, ent in HOOKS:
            s = site - BASE
            want = bytes.fromhex('032d10da') if orig is None else bl(site, orig)
            assert bytes(app[s:s + 4]) == want, (hex(site), app[s:s + 4].hex())
            app[s:s + 4] = bl(site, ENTRY[ent])
            md = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_THUMB)
            i = next(md.disasm(bytes(app[s:s + 4]), site))
            assert i.mnemonic == 'bl' and int(i.op_str.lstrip('#'), 0) == ENTRY[ent]
        for site, orig, ent in JUMPS:
            s = site - BASE
            assert bytes(app[s:s + 4]) == orig, (hex(site), app[s:s + 4].hex())
            app[s:s + 4] = bw(site, ENTRY[ent])
            md = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_THUMB)
            i = next(md.disasm(bytes(app[s:s + 4]), site))
            assert i.mnemonic == 'b.w' and int(i.op_str.lstrip('#'), 0) == ENTRY[ent]
        for site in MOUTB + MOUTS:                 # 0.11: the click sends -> bl moutb / mouts
            s = site - BASE
            assert bytes(app[s:s + 4]) == bytes.fromhex('1b689847'), hex(site)   # ldr r3, [r3]; blx r3
            app[s:s + 4] = bl(site, ENTRY['moutb' if site in MOUTB else 'mouts'])
        for site, ent in PANSITES:                 # 0.8: the stock's pan loads -> bl pan0 / pan6 / pan5
            s = site - BASE
            md = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_THUMB)
            i = next(md.disasm(bytes(app[s:s + 4]), site))
            assert i.mnemonic == 'ldrsb.w' and i.op_str == f'r0, [{ent.replace("pan", "r")}, #3]', (hex(site), i.op_str)
            nx = next(md.disasm(bytes(app[s + 4:s + 6]), site + 4))
            assert (nx.mnemonic, nx.op_str) == ('adds', 'r0, r0, #4'), hex(site)
            app[s:s + 4] = bl(site, ENTRY[ent])
        for lit, adds in SCANLIT.items():          # 0.3V: the scan reads SARR
            o = lit - BASE
            assert bytes(app[o:o + 4]) == SENSTAB.to_bytes(4, 'little'), hex(lit)
            app[o:o + 4] = (SARR - 1).to_bytes(4, 'little')
            for ad in adds:
                o = ad - BASE
                md = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_THUMB)
                i = next(md.disasm(bytes(app[o:o + 4]), ad))
                assert i.mnemonic == 'add.w' and i.op_str.endswith('lsl #3'), (hex(ad), i.op_str)
                assert app[o + 2] & 0xC0 == 0xC0 and app[o + 3] & 0x70 == 0, hex(ad)
                app[o + 2] &= 0x3F
                i = next(md.disasm(bytes(app[o:o + 4]), ad))
                assert i.mnemonic == 'add.w' and 'lsl' not in i.op_str, (hex(ad), i.op_str)
        assert bytes(app).count(b'LDSP V1.1.00 2025-02-27\0') == 2   # the base version stays as it is
        b = sppack.pack(hdr, bytes(app), data, tail)
        assert sppack.pack(*sppack.split(b)) == b
        out[name] = b
    return out, code, first

if __name__ == '__main__':
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    out, code, first = build(load_official(sys.argv[1]))
    os.makedirs(sys.argv[2], exist_ok=True)
    for n, b in out.items():
        open(os.path.join(sys.argv[2], n), 'wb').write(b)
        print(n, hashlib.sha256(b).hexdigest())
    print(f'{len(code)} bytes of new code at {CODE:#x}..{CODE + len(code):#x}')
