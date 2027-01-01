# Testing on the unit (0.10, 0.10A, 0.11)

Firmware 0.10 lets a host press the keys, play hits and read the screen over
SysEx (commands `70`, `71`, `72`: [firmware.md, 0.10](firmware.md#010)).
`firmware/spadctl.py` drives them by hand, and `spadctl.py test` runs a
scenario: a text file of steps, each reported as it passes or fails.

## By hand

```
python3 firmware/spadctl.py keys left+down --ms 1200   # held 1.2 s, then released
python3 firmware/spadctl.py keys left>down             # Left, 60 ms later Left + Down, released after 200 ms
python3 firmware/spadctl.py keys none                  # release now; `keys` alone asks
python3 firmware/spadctl.py hit sn 90                  # a location (1..17, a name or a lesson role) and velocity
python3 firmware/spadctl.py screen --out home.png      # also .pbm; --text prints # and ., --half at half size
```

Key names are `up`, `down`, `right` and `left`, joined by `+`, or the mask
as a number (bit 0 Up, 1 Down, 2 Right, 3 Left). `>` presses in order:
`left>down` is Left, then Down with Left still held. Keys injected
together are set in one scan, and the stock takes them in its scan order
(Down before Left). From 1.0RC2 the patch's own combinations work in any
order; before it, the play view needed `left>down`. Hit locations take the
names `spadctl.py` uses elsewhere (`pad7`, `kick`, `hh_closed`) and the
lesson roles (`CR RD T1 T2 FT KK SN HH KP E1A E1B E2`; `HH` is the closed
hi-hat).

A screen read is 15 bands. From 0.10A they are sent from a copy of the
screen taken when the read is asked for, so they carry one frame counter
and make one picture even while training animates the screen. On 0.10 the
bands could carry different counters; then it is read again until the
counters agree or two reads in a row give the same picture.

`spadctl.py` also runs as `python3 -I firmware/spadctl.py ...`.

## A kit as a file

```
python3 firmware/spadctl.py backup kit1.json              # the current kit, read only; never overwrites a file
python3 firmware/spadctl.py restore kit1.json --dry-run   # what would change
python3 firmware/spadctl.py restore kit1.json             # writes what differs, reads all of it back
```

1.0RC3. The file holds each location's fields by name, a location a line: the
built-in sound's number, mode, sensitivity, level, tune, pan, reverb, note,
mute group, and the velocity ranges of card samples. A location or field left
out is not touched, and a key that starts with `_` is a comment. The file names
its kit, and `restore` refuses when the unit is on another one. `card` is the location:
0 the built-in sound, 1 the card sample; since 1.0RC4 `restore` sets it, to 1 only
where the card kit loaded a sample.

`restore` stops at the first refusal and says how many changes it had made. At
the end it reads every field of the file again; a field that differs is named
and the command fails. It never saves. When all is as asked it prints the keys
for the unit's own Save Kit ([why](firmware.md#10rc3)). Until you save, choosing
another kit and coming back does not undo the changes of a built-in kit: the unit
keeps the ten kits in memory. Switching it off does.

Some locations share one sensitivity on the unit: Ext 1's head and rim; open, mid
and closed hi-hat with the first pad in HAT mode; pedal and splash. A file with
different values for them is refused before anything is written.

## The card over USB

```
python3 firmware/spadctl.py drive put out/LDSP_UPD.DAT out/LDSP2UPD.DAT /        # the plan: size and time
python3 firmware/spadctl.py drive put out/LDSP_UPD.DAT out/LDSP2UPD.DAT / --go   # does it
python3 firmware/spadctl.py drive get KITS/USER_001.KIT backup --go
python3 firmware/spadctl.py drive on 60 --go       # only the mode; you mount, unmount and eject
python3 firmware/spadctl.py drive why              # how the last stay ended
```

1.0RC4, on Linux with `udisks2` and `lsblk`. Not tried on a unit yet: keep a copy of
the card before the first `--go`. The unit becomes a USB disk; it has no sound
and no MIDI until it comes back, on kit 1, and the tool then selects the kit it was
on.

The unit gives the disk back when it is ejected, after a minute without use, or
when the time is up ([the rules](firmware.md#10rc4)). A disk that goes while the
computer still has something to write leaves a damaged file system. So `drive put`
counts the time first (50 KB/s, or `--rate`) and refuses more than fits in 1800 s;
writes under a temporary name with a sync every 128 KB; starts no file that the
measured speed cannot finish; and stops 30 s before the end. It mounts the card
again and compares every file, because the unit does not report a write that failed.
Then it unmounts and ejects, after an error too. If the unmount fails it says
so loudly and does not eject: unmount by hand before the time is up.

A file that is there already is left alone when it is the same, and stops the
command when it differs, before anything is copied; `--replace` overwrites. `get`
never overwrites.

Programs that write to any new disk (a desktop's indexer, a virus
scanner) can keep the unit from going idle. The time limit holds all the same.

## Scenarios

```
python3 firmware/spadctl.py test list
python3 firmware/spadctl.py test smoke [--shots DIR]
```

`test` holds the ALSA rawmidi device (`/dev/snd/midiCcDd` for the port
`hw:c,d`) open for the whole run, so replies come back as they happen and
hits go out on time. `--via amidi` runs it with one `amidi` call a step
instead, which works for everything but `play` and `beat`. As for every
`spadctl.py` command, no other program can hold the port, so switch off a
DAW's SamplePad controller first.

Each step prints `PASS`, `FAIL` or `SKIP` and its line number. The first
failure stops the run, and the rest are skipped. The exit code is 0 only if
every step passed and everything was put back. Screenshots go to
`shots/SCENARIO/NAME.png`, or under `--shots`.

| Scenario | Checks |
|---|---|
| `sample` | 1.0RC3: on a built-in kit: pad 7 heard, set to sound 20, heard, the other fields unchanged, its own sound back and heard. Nothing is saved |
| `smoke` | reads only: version, state (waits up to 15 s for a kit load), training mode, keys, one screenshot |
| `hotkeys` | Up + Down five times (0.18: the velocity curve round, Soft to Full and back to Linear), Up + Down held 1 s twice (S+ on, off), Left + Right short (mirror), held 1 s (lock), each on and off; 1.0RC2: Left + Down short in each key order (play view), held 1 s twice (training in and out, no play view event), Up + Right short (metronome on, off) and held 1 s (the metronome page, `state.page` 2), then home by Up + Left held twice; the curve put back |
| `ext1` | 0.18: a head hit, a rim hit and a bar of rimshots on Ext 1, each counted in `metrics`, a screenshot after each; with a dual-zone pad on Ext 1 the screenshots show the H / R markers and the two bars |
| `chick` | 0.19: a pedal chick: counted once in `metrics`, as the chick, not on pad 8 or Ext 2; the screenshot shows it on every hi-hat trigger's tile |
| `training-menu` | Left + Down held opens the list, Down / Up move, Right opens the mode screen, GUIDED started by Right, Left + Down held stops it |
| `guided` | `train start 12 guided`, 2 bars of lesson 12 (basic rock) played on time: hits scored, at least 20 on time, none wrong |
| `chords` | `train start 12 guided`, 2 bars of lesson 12 with each step's notes sent back to back (kick + hi-hat, snare + hi-hat): at least 24 hits scored and on time, none wrong, early or late |
| `graduation` | `train start 12 grad`, up to 12 bars of lesson 12 on time: the tempo 2 BPM up (0.16; 5 before), at least 4 bars done (1.0RC5: 8 in GENTLE) |
| `free` | `train start 1 free` (lesson 1, snare on 1 and 3), three hits and a screenshot of the verdicts, then a bar of snare quarters |
| `metronome` | 0.11: the window EASY, `train start 12 guided`: a hit in the count-in taken but not scored; 2 bars played 80 ms late all on time in EASY with the run's drift 60 ms or more late; NORMAL: the same 2 bars late; then free play with the metronome on: a bar of snare quarters gives a drift in `state` |
| `metro-menu` | 0.13: Up + Right held opens the metronome menu; Down past TIME-SIG to DROPOUT, PULSE, ACCENT, WINDOW; Right / Left step each and `state` follows, clamped at the ends (0.16: WINDOW Left past EASY to GENTLE); Down after WINDOW back to SWITCH. Ends on the metronome page |
| `notes` | 0.17: `set notes 1/4`, `train start 12 guided`: `train state` shows 4 steps a bar and 2 bars or more; `1/16`: 16 steps a bar. NOTES put back |
| `solo` | `patterns/solo.txt`, a 34 s solo at 132 BPM, with the play view on and the stream off: every hit answered and counted, each used location hit, the largest velocity 120, the mean 60 to 100, no NAK or drop, the view darker at the end than before (the velocity bars) |

`guided` and `graduation` play the lesson the run is on from the file of the
same position in `lessons/`, so the card's `KITS/TRAIN` must hold the same
lessons (the 24 starter lessons, not `lessons/advanced/`); `play` checks the
name, the grid and the bars before it starts.

## Steps

One step a line; `#` starts a comment.

| Step | Does |
|---|---|
| `press KEYS [MS]` | the keys for MS ms (default 150), then waits until they are released and 250 ms more; `left>down` in order |
| `hold KEYS MS` | the same, MS required: for holds (1 s or more opens what a real hold opens) |
| `hit LOC VEL` | one hit; the reply must name the input asked |
| `wait MS` | waits |
| `set LOCATION FIELD VALUE` | 1.0RC3: a pad field as a raw number (`set pad7 sample 20`, `set pad7 level @pad7.level`); put it back in the restore steps |
| `set tempo N`, `set NAME on\|off` | NAME one of `metro lock boost grid mirror stream events` |
| `set window gentle\|easy\|normal\|tight`, `set pulse\|accent\|dropout on\|off` | 0.11's metronome help (SysEx globals 18..21; 0.16: `gentle`, raw 3); the runner puts them back at the end |
| `set notes as_written\|1/4\|1/8\|1/16` | 0.17: the training NOTES setting (global 22), put back at the end too |
| `train start N [guided\|wait\|grad\|free]`, `train stop` | as `spadctl.py train` |
| `metrics reset` | |
| `mark [SRC ...]` | keeps the values of `state` and `train` (or the sources named) for `@SRC.FIELD` |
| `expect SRC[.FIELD] OP VALUE [within MS]` | OP `== != < <= > >= in`; asked again every 50 ms until it holds or MS have passed |
| `play LESSON\|current [BARS] [offset MS]` | the lesson's notes on time for BARS bars (default 1), from the run's next bar; `offset` plays them that much late (or early, negative), and the latency correction keeps the offset (0.11; before, it took it back out) |
| `beat LOC[,LOC] every DIV for N bars [vel V]` | DIV evenly spaced hits a bar; on a run's bars if one is going, else from now |
| `pattern FILE [bpm N]` | a pattern file from `firmware/patterns/` on schedule from now, without waiting for each reply; then every hit must be answered and taken. Marks `@pattern.hits` |
| `screenshot NAME` | `NAME.png` in the screenshots folder |
| `echo TEXT` | prints TEXT in the report |

Sources: `state.FIELD` and `train.FIELD` (the fields `spadctl.py state` and
`train state` print), `metrics.FIELD` (the summary, `hits`, `vel_max` and
`vel_avg` in all, `LOCATION_hits`, `LOCATION_vel_max`, `LOCATION_vel_avg`),
`screen.ink` (the dark pixels), `seen.FIELD` (1.0RC2: the state events of a field, such as `grid`, since the
last `press` or `hold` began; needs `events` on, not with `--via amidi`), `version.protocol`, `version.name`, `tempo`, `keys`, a location's pad fields (1.0RC3: `pad7.sample`, `kick.level`; mode as its number), and
the switches `metro lock boost grid mirror stream events` (1 on, 0 off).
VALUE is a number, `on` or `off`, a word (`list`, `guided`), another field
(`train.bpm_start + 5`), or a marked one (`@train.lesson - 1`). `in` takes a
comma-separated list (`train.mode in demo,mode`).

0.11 adds to `state`: `window` (`EASY`, `NORMAL`, `TIGHT`; 0.16 `GENTLE`), `pulse`,
`accent`, `dropout` (1 on), `settings_row`, `bar` (the metronome's bars
since it started), `drift_hits` and `drift_ms` (free play's last bar: its
hits and their mean error, negative early), `run_drift_hits` and
`run_drift_ms` (a lesson run's last bar); and to `train`: `goal` (the goal
tempo reached; `passed` is 1 only when the window was NORMAL or TIGHT).

0.16 starts with the window GENTLE at power-on. The scenarios that depend on
the window set it (`metronome`: EASY, then NORMAL; `metro-menu`: EASY first);
`graduation` does not, so on the unit it runs in whatever window is set.

**Playing in time.** `play` and `beat` find a training run's bars by asking
`train state` until its step changes, then send each hit at its time. With
the hit stream on (they switch it on for the run and back after), each hit
the unit times against the metronome comes back with its 16th and surplus.
Its error is taken to the nearest step of the lesson (`beat`: of its
division), and the later hits are moved by the median of the last 8 errors,
held within 40 % of a step and 150 ms. That takes out the USB latency. Each
stream message goes with the oldest hit sent at its location, counted or
not; an error more than max(20 ms, an eighth of a step) off the median is
dropped, and after 4 dropped in a row the median starts afresh, so a lasting
change in latency is taken up. The note gives the hits, how many the unit
timed, the mean and worst error. `play` needs a guided, graduation or free
run; a wait-for-me run has no clock. The tempo is read once, so `play` stops
at the bar after a tempo step (event 6, a graduation).

**Patterns.** A pattern file (`firmware/patterns/`) holds hits for `pattern`:

```
tempo 132
4 RD X.x.|X.x.|X.x.|X.x.      # SPAN ROLE CELLS: the next 4 beats, 16 cells: 16ths
+ SN ..g.|X.g.|.g.g|X..g      # + : more layers on the same beats
4 SN X....|X....|X....|X....  # 20 cells in 4 beats: quintuplets
+ CR Xxxxx                    # 5 cells in 4 beats: 5 over 4
1 SN f.ff                     # f: a flam, a grace of 40 30 ms before a main note of 115
```

Each line is SPAN ROLE CELLS [ROLE CELLS ...]: the next SPAN beats (`2`,
`1/2`, `3.5`), each role's cells spread evenly over them. Cells: `.` rest,
`g` ghost (30), `x` (90), `X` accent (120), `f` flam; `|` is ignored. Roles
are the lesson roles and `HO`, `HM` (hi-hat open, half open), `CK` (the
pedal chick), `SP` (splash), or any location name. The hits go out on
schedule while the replies are collected as they come; the note gives how
late the sends were and, over the raw port, how long the replies took.

**How fast hits can go.** A `71` runs in the main loop when the stock USB
parser hands over its bytes, so every command waiting is run in the same
pass, and the reply goes into the 96-packet reply ring. On the emulator, 48
in one pass were all run and answered in order. The solo peaks at 5 hits in
100 ms and 22 in a second.

## Safety

The runner saves the seven switches and the tempo before the first step. After the last step, or the failed one, it runs
the steps under a `restore:` line, then releases the keys, stops training,
and sets each switch and the tempo back as they were, checking each one. A
failure there is reported and fails the run. Kits, pad settings, globals and
the card are never changed by the runner, and no step saves anything.

SysEx is read in the main loop, not while a stock menu (Options, Save) is
open, so a stock menu stops the runner: the next step gets no reply, and so
does the restore. `hotkeys` passes through Options on its way home from the metronome page; by the code both are pages of the main loop, but that SysEx answers there is not yet checked on the unit; a new scenario that does must
close it with timed presses (a timed `70` press is released in the menu too).
Hits sound on the unit as real ones do.

## Without the unit

`test_forge_patch.py` runs every scenario whole on the emulated unit (`guided`,
`graduation`, `chords`, `notes`, `metronome`, `ext1` and `free` with the starter lessons of `lessons/` on its card),
through a transport that feeds the USB ring and runs the main loop and the
metronome's clicks as time passes, and checks that a failed step stops the
run and everything is put back. The timed ones (`guided`, `graduation`,
`free`, `solo`) get 4 ms of USB latency and +-3 ms of jitter on every
message. `hotkeys`, `training-menu` and `metro-menu` run with
the stock's own key scanner and dispatcher, and the metronome and Options
pages open through the stock's code. Up to 1.0RC a hand-written model of the
key events stood in for them. It queued a long hold for every pair of keys,
which the stock does for two pairs only, so the tests passed a hold that did
nothing on the unit. `test_spadctl.py` checks the
key names and ordered presses, the screen files and tearing, the hit reply
check, the lesson and pattern parsers, that every scenario parses, `python3
-I`, and the timing correction against a simulated clock with jitter,
uncounted hits, lost stream messages, spikes and a jump in latency.
`test_spaddrive.py` checks `drive` against a made-up unit, computer and card: no disk is touched.

## spadweb

`python3 firmware/test_spadweb.py` runs the web companion against a fake unit
that answers the SysEx commands, plays lessons and counts hits on a clock the
test steps: the lesson parser and the grid, the SSE events for hits, bars and
the trainer, that each `POST /api/...` sends the right SysEx, the practice log
and the plan, the unit leaving USB and coming back, the coach inside, and the
jam coach on synthetic hit streams (tempo with the metronome off, octave
choice, phrases of 1, 2 and 4 bars, groove names, suggestions never repeating,
variations with one change, Hear it sending notes), and the recordings behind
Replay: the highlights (on time, early, late, missed, extra, a bounce not
counted) and their words, the MIDI of a replay as played and as written (and
its timing on a real-time fake unit), a lesson run recorded bar by bar, the
jam feed through the server, kept across a restart and cleared only with
`{"confirm": true}`, and the box's voice muted and unmuted with `POST /api/voice`
(a muted speaker is never called). `--demo-feed web/demo-feed.js` writes the made-up feed of
the page's `?demo`.

`node firmware/test_spadweb_page.js` needs Playwright and its Chromium. It
starts `test_spadweb.py --serve` with the fake unit, opens the page at
1180 × 820 and checks every view, a hit landing on the grid and the pads,
the buttons posting commands, the jam feed surviving a reload and clearing
only on a long press, Replay animating a phrase at its recorded length with its
highlights and asking the unit to play it, the voice (with speech stubbed: a tip
spoken once in iPad mode, not at all in Box mode, the choice kept over a
reload), the offline banner and `?demo`.
`node firmware/test_spadweb_page.js --shots docs/img` also renders the
screenshots `docs/img/web-*.png` at twice the resolution.

`python3 firmware/test_spadseq.py` covers the "SamplePad Forge" port, its link
to a virtual rawmidi port (found later, gone, back, a failed link retried) and
the network source with a fake sequencer layer: the forwarding filter (SysEx
dropped, running status written out, messages split across reads, clock
passing inside a note), both directions and the added latency, the unit over a
sequencer port (SysEx split over several events joined, the reader ending when
the port goes), the choice of source (`auto`, `raw`, `seq:NAME`) and failover
from USB to the network and back. Where libasound and `/dev/snd/seq` exist it
also runs against the real ALSA sequencer with short-lived test clients; it
never opens the unit's port. Elsewhere that part prints SKIP.
