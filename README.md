# samplepad-pro-tools

Tools for the Alesis SamplePad Pro: build card kits from your own samples,
and an experimental patch for the official firmware.

Unofficial. Not affiliated with or endorsed by Alesis or inMusic. "Alesis"
and "SamplePad" are their trademarks and are used here only to say which
device these tools are for.

## Kits

`kits/mkkit.py` builds a card kit from a JSON description and WAV files. It
prepares the samples (mono, 44.1 kHz, trimmed, levelled, 16-bit), writes the
`.KIT` file and reads it back to check it.

```
pip install numpy scipy
python3 kits/mkkit.py kits/example-kit.json /media/SDCARD
```

`kits/example-kit.json` shows every setting: two velocity layers per pad and
where they split, pan, sensitivity, mode, reverb, mute groups, level and
tail length. For the built-in fallback sounds and the external trigger inputs
to match a factory kit, copy a factory kit to the card on the unit and pass
its file with `--fallback`.

`kits/kitfile.py` reads and writes `.KIT` files.
`python3 kits/kitfile.py KITS/SOME.KIT` prints what a kit holds. The format
is in [docs/kit-format.md](docs/kit-format.md).

## Firmware patch (experimental)

`firmware/forge_patch.py` patches the official v1.1.00 update; its source is
in `firmware/forge/`. It checks the
official files' SHA-256 sums first. No Alesis files are in this repository:
download the zip from Alesis yourself.

```
pip install keystone-engine capstone
python3 firmware/forge_patch.py alesis_samplepadpro_firmware1.1.00.zip out/
```

The patch (1.0RC8) adds a play view, an adjustable hi-hat pedal, a sensitivity
boost, a velocity curve, a kit lock with a start-up kit, a left/right pan mirror, the metronome
count of each hit, pad backlights that follow hits, a training mode with
lessons from the card, metronome help (count-in, beat on the pads, drift, timing window), control over MIDI SysEx and a USB MIDI debug log.
Details are in [docs/firmware.md](docs/firmware.md).

A practice coach on a computer listens to the hit stream and speaks short,
encouraging tips into your headphones through the Aux In: [docs/coach.md](docs/coach.md).

### Web companion (spadweb)

`firmware/spadweb.py` serves a training screen for a tablet on a stand at the kit, made for players starting out or
with limited fine motor control: [docs/web.md](docs/web.md). It also passes the unit's MIDI to a DAW on the
sequencer port "SamplePad Forge" (and, with snd-virmidi, on a rawmidi port for DAWs that list only those), and can reach the unit over the network when it sits on an iPad in another room.

| | |
|---|---|
| ![Today](docs/img/web-today.png) Today's plan, one big Start | ![Practice](docs/img/web-practice.png) The lesson scrolling past the playhead, hits placed early or late |
| ![Jam](docs/img/web-jam.png) Jam: the groove you play, named, with one idea to try | ![Free play](docs/img/web-free.png) The pads lighting up as you hit them |
| ![Lessons](docs/img/web-lessons.png) Pick a lesson, notes and tempo | ![Progress](docs/img/web-progress.png) Minutes, good bars and tempo over the days |
| ![Jam feed](docs/img/web-jam-feed.png) The jam feed: every groove, idea and tip kept | ![Replay](docs/img/web-replay.png) Replay: each hit where it landed, a missed note ringed |

### Screens

| | |
|---|---|
| ![Start-up](docs/img/start.png)<br>Start-up | ![Grid](docs/img/grid-idle.png)<br>Play view |
| ![Loading](docs/img/loading.png)<br>Kit loading | ![Hits](docs/img/hits.png)<br>After hits |
| ![Metronome](docs/img/metronome.png)<br>Metronome on: each pad's offset in ms, Kick's count and offset, a circle per beat | ![S+](docs/img/boost.png)<br>Sensitivity boost (S+): rising bars (off: dotted); the kit number and name share the top line |
| ![N/A](docs/img/na.png)<br>No sample: `N/A` | ![Pedal](docs/img/pedal-variable.png)<br>Hi-hat pedal half pressed: the bar between the two marks |

| | | | |
|---|---|---|---|
| ![3/4](docs/img/tile-kit-sig-3-4.png)<br>3/4 | ![4/4](docs/img/tile-kit-sig-4-4.png)<br>4/4 | ![7/8](docs/img/tile-kit-sig-7-8.png)<br>7/8 | ![9/16](docs/img/tile-kit-sig-9-16.png)<br>9/16 |
| ![Icons](docs/img/tile-kit-marks.png)<br>Mirror, S+, lock on | ![Count-in](docs/img/tile-kit-count.png)<br>Lesson count-in | ![Pass](docs/img/tile-kit-pass.png)<br>Lesson passed | ![Loading](docs/img/tile-kit-loading.png)<br>Kit loading |

The velocity curve (0.18), the last icon on the kit tile; Up + Down steps it, the curve is Linear at power-on:

| ![Linear](docs/img/key-ud-before.png)<br>Linear | ![Soft](docs/img/key-ud-after.png)<br>Soft | ![Very soft](docs/img/key-ud-vsoft.png)<br>Very soft | ![Weak](docs/img/key-ud-weak.png)<br>Weak | ![Full](docs/img/key-ud-full.png)<br>Full: every hit 127 |
|---|---|---|---|---|

Closing the hi-hat pedal (0.19) shows on every hi-hat trigger's tile, here pad 8 and Ext 2. With the metronome on, a pad shows how early or late it was:

| ![Chick](docs/img/chick.png)<br>Pedal closed: the chick's velocity and bar | ![Chick, metronome on](docs/img/chick-metronome.png)<br>Metronome on: pad 8's offset |
|---|---|

A dual-zone pad on Ext 1 (0.18): the title stays the head's role, the zone hit last is marked (H, R), the head and the rim each have a bar:

| ![Head](docs/img/tile-ext1-head.png)<br>Head | ![Rim](docs/img/tile-ext1-rim.png)<br>Rim | ![Rimshot](docs/img/tile-ext1-rimshot.png)<br>Rimshot: both |
|---|---|---|

### Animations

| | |
|---|---|
| ![Kit loading](docs/img/anim-loading.gif)<br>Kit loading | ![Hits](docs/img/anim-hits.gif)<br>Hits, hit tempo |
| ![Metronome](docs/img/anim-metronome.gif)<br>Metronome: counts, out-of-time flashes, Up held | ![Pedal](docs/img/anim-pedal.gif)<br>Hi-hat pedal sweep |
| ![Kit switch](docs/img/anim-kits.gif)<br>Kit switch: Left / Right | ![Backlight](docs/img/anim-backlight.gif)<br>Pad backlight (emulated PWM): hits fade, pad 8 in LOOP mode |

### Training mode (0.9, 0.9A)

| | |
|---|---|
| ![Training menu](docs/img/anim-train-menu.gif)<br>Left + Down held 1 s: lessons; Right: the modes, while the demo plays | ![Modes](docs/img/train-mode.png)<br>Up / Down: a mode; Right: start; Left: back. NOTES (0.17): Right plays the lesson as 1/4, 1/8 or 1/16 notes |
| ![Guided](docs/img/anim-train-guided.gif)<br>Guided: the next pads glow dim, hits light full; hi-hat state and Kick flash | ![Wait for me](docs/img/anim-train-wait.gif)<br>Wait for me: each step waits for its pads |
| ![Free](docs/img/anim-train-free.gif)<br>Free: no guide; each hit marked G in time, E early, L late, X wrong | ![Graduation](docs/img/train-grad.png)<br>Graduation: +2 BPM after 8 good bars in the GENTLE window, 4 in the others, never slower, `PASS` at the goal |
| ![Grid](docs/img/train-grid.png)<br>Training on: target icon solid, `COUNT 4` in the count-in | ![Pass](docs/img/tile-kit-pass.png)<br>Lesson passed at 90 BPM |

Lessons are text files in `KITS/TRAIN/` ([format](docs/lessons.md)); 24 starter
lessons in [`lessons/`](lessons), one small step each, from snare rudiments (one step per stroke,
played as 1/4, 1/8 or 1/16 with NOTES) at 40 BPM to a groove exam, and solo parts in [`lessons/advanced/`](lessons/advanced). The demo plays the groove at the goal tempo
with the metronome off; the runs set the start tempo and turn the metronome on;
leaving puts both back. Left + Down held again stops.

### Metronome help (0.11)

![Count-in, beat on the pads, drift](docs/img/anim-metronome-help.gif)<br>
A lesson starts after one bar of count-in (`COUNT 1` .. `COUNT 4`); the pads blink on
every beat, brighter on 1; after each bar the kit tile shows the score. The drift
is in `spadctl.py state` (0.12 took it off the screen).

| | |
|---|---|
| ![Goal](docs/img/tile-kit-goal.png)<br>Goal tempo reached in GENTLE or EASY: `GOAL`; `PASS` needs NORMAL | ![Settings](docs/img/train-settings.png)<br>Mode screen → `METRONOME HELP`: Up / Down a row, Right changes it |

The settings: the timing window (GENTLE at power-on, 0.16: about ±200 ms at 60
BPM, ±120 ms at 120; EASY half of that; NORMAL is the 0.4A window; TIGHT half of
it), the beat on the pads, a louder 1, and a click that drops out every other bar
(these three off at power-on). They are reset at power-on, and also set over SysEx
(`spadctl.py set window gentle`).

Training is forgiving for players starting out or with limited fine motor control
(0.16): a quick second hit on the same pad (a bounce) is not counted against you,
graduation goes up 2 BPM at a time and never slows down, and a hit off the beat
does not flash the pad during a lesson.

| | |
|---|---|
| ![Metronome menu](docs/img/menu-metro-help.png)<br>Metronome menu (Up + Right held): Down past TIME-SIG to the four settings | ![Window](docs/img/menu-metro-window.png)<br>Right / Left change the value, as on the stock items |

### Pad backlight

| Pad mode | Light |
|---|---|
| MONO, POLY, STOP, TMP, HAT | full on a hit, then fades to dark |
| LOOP | full while its loop plays, dark when stopped |
| CLK | full while the metronome runs |

| Pad tempo | Fade (velocity bar too) |
|---|---|
| none, under 80 BPM, metronome on | 1.5 s |
| 80-119 / 120-159 / 160-199 BPM | 750 / 500 / 375 ms |
| 200-239 / 240-279 / 280+ BPM | 300 / 250 / 214 ms |

### Hotkeys

| Keys | Before | After |
|---|---|---|
| Left + Down, let go within 1 s: play view on/off | stock screen | ![](docs/img/tile-kit.png) |
| Left / Right: switch kit | ![](docs/img/key-lr-before.png) | ![](docs/img/key-lr-after.png) |
| Up + Right, let go within 1 s: metronome on/off (held 1 s: metronome page) | ![](docs/img/key-ur-before.png) | ![](docs/img/key-ur-after.png) |
| Up / Down: tempo ±1 (hold: repeat) | ![](docs/img/key-up-before.png) | ![](docs/img/key-up-after.png) |
| Up + Down (0.18): the next velocity curve, Linear → Soft → Very soft → Weak → Full → Linear; the sound and MIDI out follow it | ![](docs/img/key-ud-before.png) | ![](docs/img/key-ud-after.png) |
| Up + Down held 1 s (0.18): S+, sensitivity +3, on / off | ![](docs/img/key-ud-before.png) | ![](docs/img/key-udhold-after.png) |
| Up + Down held 1 s, pad screen | ![](docs/img/key-ud-sens-off.png) | ![](docs/img/key-ud-sens-on.png) |
| Left + Right short: pan mirror (left/right flipped, every kit) | ![](docs/img/key-lrmirror-before.png) | ![](docs/img/key-lrmirror-after.png) |
| Left + Right held 1 s: kit lock (kit changes blocked, the arrows hidden) | ![](docs/img/key-lrlock-before.png) | ![](docs/img/key-lrlock-after.png) |
| Left + Down held 1 s: training (lessons from `KITS/TRAIN`) | ![](docs/img/tile-kit.png) | ![](docs/img/tile-kit-train.png) |
| Left + Right held 1 s, stock screen | ![](docs/img/key-lrlock-home-before.png) | ![](docs/img/key-lrlock-home-after.png) |

`@LOCK=SMDRUMS` in `KITS/ORDER.TXT`: start on that kit, locked. Card kits
keep the stock order, by file name (0.2B to 0.4A sorted them by `NAME=PRIORITY`
lines; 0.5 ignores those).

### MIDI control (0.6)

`firmware/spadctl.py` sends SysEx (`F0 7D 43 cmd ... F7`) over USB or the
5-pin MIDI In with `amidi` and prints the reply. Only one program can hold the
port: switch off a DAW's SamplePad controller (Bitwig's, for one) first.

| Command | Does |
|---|---|
| `version`, `state`, `kits` | patch version; kit, lock, tempo, pedal, loading, uptime...; the kit list |
| `kit 15`, `kit SALAMNDR`, `next`, `prev` | select a kit (also while locked; the lock stays) |
| `lock on\|off` | kit lock (also blocks Program Change) |
| `metro on\|off`, `tempo 96`, `tempo +1`, `mpage` | metronome, tempo 30-280, its page |
| `clock on\|off\|send`, `transport on\|off` | stock Ext. Clock (RECEIVE follows MIDI clock); FA/FC start/stop |
| `boost on\|off`, `grid on\|off` | S+ and the play view (0.14 to 0.17 took `full`: now the velocity curve) |
| `set vcurve linear\|soft\|vsoft\|weak\|full` | the velocity curve (0.18; SysEx global 23) |
| `mirror on\|off\|toggle\|query` | pan mirror (0.8) |
| `train list`, `train start 3 [guided\|wait\|grad\|free]`, `train stop`, `train state` | training mode: lessons, start a run, stop, progress, scores, passed (0.9, 0.9A) |
| `get pad 1`, `set pad 1 sens 6`, `set pad kick pan L2` | tune, sens, level, pan, reverb, note, mode, mgroup, velocity ranges |
| `get globals`, `set global hh_open 100`, `save globals` | the Options pages (17 settings), Save Global |
| `metrics [reset]`, `stream on\|off`, `events on\|off`, `watch` | hit counts and timing per pad; live hits and state changes |
| `keys left+down --ms 1200`, `keys left>down`, `hit sn 90`, `screen --out home.png` | keys pressed (together, or in order), a hit played, the screen read back (0.10, 0.10A) |
| `set pad 7 sample 130` | a built-in sound by its number on the unit's screen (1.0RC3) |
| `backup kit1.json`, `restore kit1.json [--dry-run]` | the current kit's pad settings as a file, each field read back after writing; saving stays on the unit: [docs/testing.md](docs/testing.md#a-kit-as-a-file) |
| `set pad 4 location int\|card` | the built-in sound, or the card sample its kit loaded (1.0RC4) |
| `drive put FILE... FOLDER`, `drive get PATH... FOLDER` | files to and from the SD card through the unit, without taking it out (1.0RC4, not tried on a unit yet): [docs/testing.md](docs/testing.md#the-card-over-usb) |
| `test smoke` | a test scenario from `firmware/scenarios/`: [docs/testing.md](docs/testing.md) |

Protocol: [docs/firmware.md, 0.6](docs/firmware.md#06).

### Tiles

| | | |
|---|---|---|
| ![](docs/img/tile-pad-waiting.png)<br>Waiting | ![](docs/img/tile-pad-loading.png)<br>Loading | ![](docs/img/tile-pad-hit.png)<br>After hits |
| ![](docs/img/tile-pad-late.png)<br>In time: 6 ms late | ![](docs/img/tile-pad-flash.png)<br>Out of time (over 35 % of a 16th, at most 50 ms): flashes | ![](docs/img/tile-pad-na.png)<br>`N/A` |
| ![](docs/img/tile-hihat-opn.png)<br>Hi-hat open | ![](docs/img/tile-hihat-mid.png)<br>Hi-hat half open | ![](docs/img/tile-hihat-cls.png)<br>Hi-hat closed |
| ![](docs/img/tile-kit-first.png)<br>First kit | ![](docs/img/tile-kit.png)<br>Middle kit | ![](docs/img/tile-kit-last.png)<br>Last kit |

Up + Left (Options, and update at power-on) and Down + Right (Save) are stock.

To install, copy `out/LDSP_UPD.DAT` and `out/LDSP2UPD.DAT` to the SD card's
root, hold Up + Left while switching the unit on, and press an arrow key when
asked. To undo it, flash the official files the same way.

Status: the build, the packaging and the emulator tests pass, and earlier
test builds booted on a real unit. 0.2A's log, from a real unit, showed why
earlier builds never sorted; 0.2E sorts card kits by ORDER.TXT on a
real unit (confirmed 2026-12-20). The play view works on the unit since 0.3E;
0.4A and 0.5 run on the unit; 0.9 ran on the unit (lessons and guided training worked, the demo was silent); 0.10 ran its test scenarios on the unit (docs/testing.md); 0.6, 0.8, 0.9A, 0.10A (fixes from those runs), 0.10B (the same in less code) and 0.10C (the bar score shown steadily; docs/firmware.md) are built and pass the emulator tests but have not run on the unit yet. 0.19A ran on the unit, where Left + Down held switched the play view before training opened and Up + Right held did nothing. 1.0RC is the same firmware with its source split into modules; 1.0RC2 corrects both keys, 1.0RC3 adds the built-in sounds over SysEx, 1.0RC4 the SD card over USB and a pad's location; none of the three has run on the unit. 1.0RC5, one scored hit a note in lessons, runs on the unit: its version, and kits written over SysEx with `restore`. 1.0RC6, no foot splash, and 1.0RC8, steady hit times, training and kit file fixes and a screen that sends only what changed, have not run on it. Flash at your own risk.

Tests: `pip install unicorn`, then
`python3 firmware/test_forge_patch.py out/LDSP_UPD.DAT` and
`python3 firmware/test_spadctl.py` and `test_spaddrive.py`. A change that must not change behaviour:
`python3 firmware/test_same.py old/LDSP_UPD.DAT out/LDSP_UPD.DAT` compares the
two builds' screens and SysEx answers. Images:
`python3 firmware/render_docs.py out/LDSP_UPD.DAT`. Build history:
[docs/history.md](docs/history.md). Versions: a feature bumps the number
(0.4, 0.5), a fix adds a letter (0.4A), RC marks a release candidate.

## Credits and licence

The `.KIT` layout and the block templates in `kits/kitfile.py` come from
[samplepad-editor](https://github.com/LesserChance/samplepad-editor) by Ryan
Bateman, licensed
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The format
version and sensitivity encoding were changed to match what a SamplePad Pro on
firmware 1.1.00 writes.

Everything else is under the MIT licence in [LICENSE](LICENSE).
