# History

Every attempt, in order, with what it changed and what the unit did. The git
history has the source of each firmware build, and every build in it
reproduces, byte for byte, the files that were flashed. Dates are 2026.

The unit is a SamplePad Pro connected to a Linux box over USB, with the SD
card moved between the unit and a USB card reader.

## Kits

| When | Attempt | Result |
|---|---|---|
| Dec 19 | Kits written in samplepad-editor's format (version `0x18`, its sensitivity encoding) | Kits loaded and played. Sensitivity 8 showed as 0, so the kick went to 7; on a later rebuild the cymbals' 2 showed as 1 |
| Dec 19 | Set one kit's sensitivities on the unit, saved it, and compared the file with ours | The Pro writes version `0x11` and sensitivity 1..8 as `0x0f`..`0x16`. Kits rebuilt with that, kick back at 8; not yet re-checked on the unit |
| Dec 19 | Copied factory kit 20 ("Acoustic") to the card and aligned our kits with it: built-in fallback sounds per location, factory settings for the unused trigger inputs, title-case kit names | Loaded. One open question: pad 1 of one kit showed a built-in sound on screen (`LOC INT`) while its file points at a card sample |
| Dec 20 | Level 6 on every pad; tails no longer capped, ending 60 dB down with a raised-cosine fade from 40 dB down (at least 150 ms); soft takes set 6 dB under the hard ones | Earlier the tails were cut at a fixed length with a 20 ms fade, which sounded abrupt, and in 25 pads the soft take came out louder than the hard one. Not yet heard on the unit |

Kits are smaller and load faster as 44.1 kHz mono with trimmed tails, and two
velocity layers (soft and hard takes) per pad.

A copy over the unit's own USB storage mode was cut off when the unit left
that mode mid-copy, and the card needed a FAT repair. Copying in a card reader
is faster and safer.

## Firmware

| When | Build | What changed | Result on the unit |
|---|---|---|---|
| Dec 19 | — | Took the update files apart; `sppack.py` rebuilds the official ones byte for byte | — |
| Dec 19 | official v1.1.00 | The unit had a 2025-02-25 build | "Update success", boots `LDSP V1.1.00 2025-02-27` |
| Dec 19 | FORGE-T2 | Start-up text only, checksums recomputed | Accepted, boots `FORGE-T2`. The unit runs modified firmware |
| Dec 19 | 0.1A | Sort card kits by `KITS/ORDER.TXT`: note where ORDER.TXT is during the folder scan, sort the list after the KITS scan | Boots `FORGE0.1A`. Kits not sorted |
| Dec 19 | 0.1B | 0.1A cleared the ORDER.TXT record before the KITS scan, so the record from the card mount was lost. Keep it | Same: not sorted |
| Dec 19 | 0.1C | Diagnostic: write a status digit over the first letter of the first card kit's name | No digit shown, not sorted |
| Dec 20 | 0.2A | Debug log over USB MIDI; the ORDER.TXT record moved to free SRAM | Boots `FORGE0.2A`, log arrives. Not sorted: the sort ran while the list was empty, and the ORDER.TXT read failed |
| Dec 20 | 0.2B | Sort from the main loop after the list is built; log the read result | Boots `FORGE0.2B`. Sort runs after the build, but the read returns 10 (card busy) every time, so not sorted |
| Dec 20 | 0.2C | Keep ORDER.TXT pending and retry the read each main-loop pass while the card is busy | Boots `FORGE0.2C`. Refused for all 60000 passes, gave up, not sorted |
| Dec 20 | 0.2D | Diagnostic: log the card state bytes when the read is refused, and around every kit file read the firmware makes | Boots `FORGE0.2D`. Refused in the same state (drive 2, fs 0) in which 18 kit reads succeeded: the card was never busy |
| Dec 20 | 0.2E | Read total 512 instead of the file size, as the kit loader does | **Works.** Boots `FORGE0.2E`, ORDER.TXT read on the first try, kit 11 is SALAMNDR, kit 12 SMDRUMS, unlisted USER_001 last; kits load normally |
| Dec 20 | 0.3 | Play view: kit and per-pad velocity and sensitivity in a 3x3 grid, on by default, left with any key, back with Left then Down | Flashed. The user asked for a narrower battery and the sample name instead of the pad number |
| Dec 20 | 0.3B | Pad cells show layer A's sample name instead of the pad number; battery 4 segments, 20 px wide | Boots `FORGE0.3B`, log shows `B 0x0301` and `V` on each toggle, but the grid never appears, not even after power-on: only the stock home screen |
| Dec 20 | 0.3D | Draw the view from the main loop after the screen manager (every 8th pass), not only from pushes the manager makes when it has work; power-on default after three counter ticks; `W`/`X` diagnostics once per tick | Built, not flashed |
| Dec 20 | 0.3E | 0.3D, plus: combinations and long holds pass through while the view is on (Right with Left held cancels a load); `L`/`M` log the kit load flag and the loader's position | **Works on the unit**: the grid shows, pads play. (On 0.3B the grid showed only while a kit loaded.) |
| Dec 20 | 0.3F | 4-block battery; inverted kit cell; Left/Right switch kits with the grid on; grid back after 10 s idle on the home screen; pads still loading show only a load bar | Built, not yet on the unit |
| Dec 21 | 0.3N | Hi-hat strip becomes the pedal tile (CLS MID OPN, live pedal bar from the pedal channel's raw reading); layer letters dropped; velocity bars fade to 0 over about 1 s | Built, not yet on the unit |
| Dec 21 | 0.3O | Pads, Ext and Kick: the drum role left-aligned in place of `P<n>` and the labels; the hit tempo (BPM of the last two hits, 30..300, 3 s) on the right; log ring 84 -> 68 packets | Built, not yet on the unit |
| Dec 21 | 0.3P | Hit tempo as a running mean, `0` when none; metronome on: offset from the nearest 8th in ms, out-of-time cells flash inverted (click times from the metronome's sequencer callback `0x2C758`); Ext/Kick strips: role and tempo, then label, `V:` and the bar aligned with the pedal bar; white grid lines between two inverted cells; log tag `Q` | On the unit: works; Q confirms the click hook (2 clicks, ~1000 ticks at 120 BPM). With a variable pedal, the 0.3N zones were wrong (raw 0..36) |
| Dec 21 | 0.3Q | Pedal tile: the zone is the stock pedal state (`0x1000094C`), the bar is raw over the largest raw seen (at least 36), fuller = more open; `Y` logs the Position Settings once a boot; `H` adds the largest raw | On the unit: shows the stock state correctly; Y = OPEN 100, CLOSE 20 (thresholds 232 / 100), the pedal reads 0..142, so it sticks at CLS after the first press with the stock settings |
| Dec 22 | 0.3R | Pedal tile across the whole tile: bar = how far pressed, ticks at the stock thresholds, OPN MID CLS centred over their zones; a pad in HAT mode (pad 6) shows the hi-hat location it played (log `Z`); roles HTM High Tom, HCF Hi-Hat | Built, not yet on the unit |
| Dec 22 | 0.3S | Loading and loaded share one layout: pads and strips keep role and label, `A...` / `B...` / `...` in the tempo field, load progress in the velocity bar (hi-hat tile: in the pedal bar, no ticks); the kit cell keeps number (no arrows) and name, the kit bar on the BPM line; `Loading...` dropped | Built, not yet on the unit |
| Dec 22 | 0.3T | Loading field of fixed width: the layer letter at its left edge and a dot per 20 % of that layer's file (`A` .. `A.....`); cells waiting to load: one dot stepping over three places in the field every ~250 ms, phase by input; VER 0x03F8 (the version nibble ran out at S) | On the unit: layout good; the pedal still stuck at CLS with OPEN 40 / CLOSE 20 (135 / 100) |
| Dec 22 | 0.3U | Hi-hat thresholds from the pedal's range: a b.w in the stock state routine `0x2724C` (`0x27410`, after it writes its thresholds) sets open 80 % / closed 35 % of the largest raw once that is 60 or more; `Y` on each change (`0xFF00` \| max); built-in sample names read as roles (HH Hi-Hat, Bd Kick, Sn Snare, Tm Tom, Cr Crash, Rd Ride, Spl Splash, Chn China) | Built, not yet on the unit |
| Dec 22 | 0.3V | Sensitivity boost: Up+Down (either order, acted on release) toggles +3 levels (at most 8) for all 17 inputs; the trigger scan reads a boosted copy (`SARR`), the stock table, screens and save path stay untouched; `S+` bottom-left in the kit cell; off at start-up; log `A`; USB log sends 44 bytes a transfer | On the unit (rear switch on VARIABLE): sound follows the pedal, Z mapping works, but the pedal bar stays empty and the thresholds stay the stock 232 / 100 |
| Dec 22 | 0.3W | The pedal is the channel record `0x2724C` runs on (on VARIABLE it is not record 17: the 0.3V empty bar), else record 17; mode detected from `0x2724C` calls (SWITCH: `OPN` / `CLS` and a two-state bar, no ticks); log `F` on a mode change; USB log sends 40 bytes a transfer | On the unit: `F` = VARIABLE, offset `0x25c`; states cycle OPN / MID / CLS; the bar shows slightly pressed at rest (a 255 spike set the scale); Up+Down does nothing (no `S+`, no `A`) |
| Dec 22 | 0.3X | Pedal calibrated from its steady rest reading (spikes ignored, slow downward drift followed): bar empty within 4 % of rest, full at the lowest steady reading; thresholds open 85 % / closed 35 % of rest; Up+Down read from the scanner's raw key bits, switched at once, one switch per press; VER `0x0400` named `V0.3X` through a table; USB log sends 36 bytes a transfer | Built, not put on the unit (0.3Y replaced it) |
| Dec 22 | 0.3Y | VARIABLE pedal adjustable on the unit: Position Settings OPEN MIN / CLOSE MAX are points on the pedal's own travel (lowest steady reading = 0, rest = 127), applied at once; bar moves from 2 raw steps below rest, ticks at the two points; rest drifts down only after 30 s without a top-3 % reading; `Y(rest \| low << 8, open \| closed << 8)` on each change | On the unit (Dec 21): the rest locked onto 255, the steady reading of the input with no pedal or the rear switch on SWITCH |
| Dec 23 | 0.3Z | Pedal: raw 250 or more is no pedal (never rest, low or travel); rest drifts down after 5 s; a mode change (VARIABLE / SWITCH) restarts the calibration. Home `SENS:` drawn boosted with a `+` while S+ is on (hook on its text call `0x11644`, the table untouched), and redrawn on the switch. Grid: a card location with neither layer reads `N/A`; Left/Right switch kits whatever the home cursor field (`0x100001E8` set to the kit field, handlers via `0x157C0`); a lone Up/Down held with the metronome on repeats the tempo step. USB log sends 32 bytes a transfer | Built, not yet on the unit |
| Dec 25 | 0.4 | Kit lock: Left+Right (either order, once per press) toggles it; every kit change blocked (grid and home Left/Right, the kit request state machine); the kit cell's arrows point in (`>16<`) with a padlock, the stock home screen shows `L` beside the card `C`; off at power-on, never switched by a hold from power-on (factory reset); Right with Left held still cancels a load. Log tag `k`. A line `@LOCK=NAME` in `KITS/ORDER.TXT` starts on that card kit, locked (requested from the stock after the first sort, given up after 10 s; tags `@`, `#`). The stock has no saved start-up kit: the global settings hold no kit number | Built, not yet on the unit |
| Dec 25 | 0.4A | Metronome on: a hit snaps to the nearest 16th of the beat clicks and shows the count it landed on in the bar (`1`, `1e`, `1&`, `1a`, `2` ... `4a`, the beat from the stock's own beat counter) and the surplus in ms (`2& +6`), in place of the offset from the nearest 8th, which jumped between about +160 and -160 for 16ths. In time within `min(50 ms, 35 % of a 16th)` (120 BPM 44 ms, 200 BPM 26, 280 BPM 19; was `min(30 ms, 20 % of an 8th)`) | Built, not yet on the unit |
| Dec 25 | 0.5 | Pad backlight follows hits: the pads are dark at idle (the stock keeps them at 1/8 and the last hit pad full); a hit lights its pad full and it fades to dark over one beat of the pad's hit tempo taken down to a multiple of 40 BPM (1.5 s below 80 BPM or with no tempo, 750 ms at 80-119, 500 at 120-159 ... 214 at 280+), 32 levels dithered on the stock's 9-level PWM. A LOOP pad is full while its loop plays and dark when not (toggled by its hits, all off on all sound off: a STOP pad, a kit load); a CLK pad shows the metronome. The velocity bars fade over the pad's same length (1.5 s with no tempo; was about 1 s). The state lives in the unused peripheral SRAM at `0x20000000`. The card kit sort by `NAME=PRIORITY` lines is dropped (it made no sense next to `@LOCK`): kits keep the stock order, by file name, and `ORDER.TXT` is read once a boot for its `@LOCK` line only | Built, not yet on the unit |
| Dec 25 | 0.6 | Control over MIDI: SysEx commands (`F0 7D 43 cmd ... F7`) on USB MIDI or the 5-pin In, read after the stock parsers in the main loop and answered on the same port (`F0 7D 53 seq 'r' cmd status ... F7`): kit select by number or name (allowed while locked, the lock kept) and lock, metronome, tempo, the stock Ext. Clock (its own clock follower reused) and an optional FA/FC start/stop, S+, the play view, the home screen pad settings through the stock edit handlers, the 17 Options page globals, Save Global, state, kit list and metrics queries, a hit stream (off by default) and state-change events (on by default). Host tool `firmware/spadctl.py`. Found on the way: the kit lock also blocks a Program Change kit change. State in the peripheral SRAM at `0x20000100` | Built, not yet on the unit |
| Dec 25 | 0.8 | Pan mirror: a short Left + Right press flips every location's pan left for right (L4 plays as R4, centre stays), for every kit until switched back; the kit lock moved to Left + Right held 1 s. The three places the stock sends a kit pan to the sound engine (`0x291FA`, `0x2895C`, `0x2A29C`) load it through a hook that negates it; the kit bytes, screens and Save keep the kit's own pans. Off at power-on. A mirror mark at the kit cell's top left; S+ drawn as a mark (rising bars and an up arrow) instead of text. SysEx `32`, event 9, `spadctl.py mirror`, log tag `m`. (0.7 was a probe build, dropped) | Built, not yet on the unit |
| Dec 26 | 0.8A | The S+ mark narrower: a filled up arrow (1 px shaft, 3 px head) instead of the outlined 5 px one, bars and arrow evenly spaced 1 px apart, 9 px wide in all (was 11) | Built, not yet on the unit |
| Dec 26 | 0.9 | Training mode: Left + Down held 1 s opens the lessons in `KITS/TRAIN` (text grids, docs/lessons.md); Right plays a demo through the stock engine, then Guided or Guided wait-for-me; the next pads glow at 20 %, the hi-hat tile flashes the needed state, Kick/Ext tiles flash, a target mark in the kit cell, a score per bar; tempo and metronome set and restored; SysEx 60-63, event 10, log tag t; 24 starter lessons, from a first 8th-note beat with nine extensions to the solo parts | Built, not yet on the unit |
| Dec 26 | 0.9 (code space) | Still VER `0x0490`, before release: 25456 -> 22428 bytes of new code (6500 free below `0x40000`, was 3472). Literal pools for 32-bit constants, keystone sizes the 0.6 branches, grid lines and borders as tables, a shared outline and packet builder; the 0.2-0.3 diagnostic log messages and the unused `kread` dropped. The build checks every branch, cbz, call, adr and literal load against its label; `test_same.py` shows the screens (73 renders, 160 random grid states) and the SysEx answers identical to 0.9 before. Found on the way: Save Global writes an external SPI flash, not internal flash; whether flash past `0x40000` is usable stays open (needs the bootloader) | On the unit (Dec 26, as part of 0.9): the lessons listed (24), the demo ran but only the metronome was heard, guided training ran (lesson 2), the mode choice was missed after Right |
| Dec 26 | 0.9A | The demo plays: 0.9 called `0x2B518` alone, which only checks the layers' files and lights LEDs; the sound is the stock MIDI-in note callback (`*0x100002D0` = `0x1AF2C`, the input's voice from `0x34663`), which 0.9A now calls as a MIDI note in does, with a note off at the next step and the pads lit. The demo runs at the goal tempo on its own clock with the metronome off, at least 4 bars and twice through. Right on a lesson opens the mode screen (GUIDED, WAIT FOR ME, GRADUATION, FREE, DEMO) while the demo plays. Graduation: 4 passing bars (90 % on time, wrong at most 10 %) step the tempo 5 up to the goal, 2 bars under 60 % step it down, 4 passing bars at the goal pass the lesson (PASS, t 7). Free: no guide, each hit's label shows G/E/L/X. `train start N grad`, state shows the kind, passed and the hits the scorer took | Built, not yet on the unit |
| Dec 26 | 0.10 | Test hooks over SysEx: `70` keys injected into the key scanner's raw byte (OR'ed with the real keys, timed or held, event 11), `71` a hit on any of the 17 locations at a given velocity through the page's input handler (metrics, stream, timing and the training scorer take it as real), `72` the framebuffer in 15 packed bands with a frame counter. 24088 bytes of new code, 4840 free. `test_same.py` against 0.9A identical but the version | Built, not yet on the unit |
| Dec 26 | 0.10A | A screen dump sends all 15 bands from a copy of the framebuffer taken when it is asked for (`0x200017D4`), so they make one picture while training animates the screen. Host: `press left>down` for the play view (Down must come while Left is held), `play` timed against the nearest step with a median and clamped correction, stopping at a graduation's tempo step, `pattern` and the `solo` scenario, `smoke` waits for a kit load, `python3 -I` works. 4796 bytes free | Built, not yet on the unit |
| Dec 26 | 0.10B | Same behaviour in less code: 24132 -> 22960 bytes of new code (5968 free below `0x40000`, was 4796). The uncalled `dig3` and glyph's double-width path dropped, the role tables as words with each name once, the SysEx dispatch from a table and its exits within narrow reach, cbz and narrow flag-setting forms where the flags are dead, literal pools placed by dynamic programming, shared reply ends. `test_same.py` against 0.10A, with 0.10B built at VER `0x04A1`, is all identical; coverage of the patch code 98.0 -> 98.7 % | Built, not yet on the unit |
| Dec 20 | 0.3G | No auto-return, only Left then Down switches; Up/Down with the grid on move a kit-wide level offset (-10..+10, sent to the sound engine, kit levels untouched); `LOADING...` with a solid bar in loading pads; velocities to 0 on a kit switch | Works on the unit; offset display bug below 0; kit order regressed |
| Dec 20 | 0.3H | Sort no longer waits for the USB log (with nothing reading the port it never ran: the 0.3G "regression"); negative offset shown right; kit cell with switch arrows beside the number and `VOL: n` with up/down arrows | Works on the unit: kit order and arrows OK |
| Dec 20 | 0.3I | Level offset added inside the stock level senders (kept on every kit load); toggle latch cleared by the main loop (Left then Down works after a load); one kit-wide load bar instead of arrows and VOL while loading; start-up screen shows `Base:  LDSP V1.1.00 2025-02-27`, `Patch: HomeLab Forge V0.3I` and `Src: HomeLab-Forge/samplepad-pro-tools` | Works on the unit |
| Dec 20 | 0.3J | Volume offset removed; with the metronome on the kit cell shows `BPM: n` and Up/Down step it (stock handlers); Up+Right passes to the stock (metronome on/off, held: menu); grid paused on other pages; pad being loaded reads `LOADING A...`/`LOADING B...`; kit cell says what loads, kit bar counts only present layers | Built, not yet on the unit |
| Dec 20 | 0.3K | Strips for Ext1 / Ext2 (top) and HHat / Kick (bottom) with the sample right-aligned and a velocity bar, hi-hat `OPN`/`MID`/`CLS` after its label; pad cells `P1 <sample>` and `V: [bar]` with the name of the layer the last hit played; sensitivity and velocity number dropped; strips show `LOADING A...`/`LOADING...` and their progress while loading, the kit cell just `Loading...` | Copied to the card, not yet flashed |
| Dec 20 | 0.3L | Line 1 of each block shows the drum role (from the sample name's code) and the layer the last hit played, right-aligned: `P1  Crash A`, `Ext1  EXT1 A`; Hi-Hat shows `Closed B` etc., Kick only the layer; built-in samples their stock name | Runs on the unit; Up+Right does nothing (the stock has no such shortcut) |
| Dec 21 | 0.3M | Up+Right is our own shortcut on home: short switches the metronome on/off through its page's SWITCH routines (on release), held opens the stock metronome page | Built, not yet on the unit |

Version numbers: up to 0.3Z each build took the next letter. From 0.4 a new
feature takes the next number (0.4, 0.5, ...) and a bug fix the next letter
(0.4A, 0.4B, ...).

Two bugs were caught in the emulator before they reached the unit. Both came
from the assembler (keystone): it encodes some calls to absolute addresses 2
or 6 bytes off. The build now re-encodes those calls itself and checks every
call target. With 0.1A as first assembled, an ORDER.TXT on the card would have
crashed the unit at start-up.

### Why 0.1A to 0.1C did not sort

After 0.1C, the conclusion was that the firmware rebuilds the card kit list
after the sort. Its main loop re-checks the card on every pass, which fits.

Reading the firmware more closely turned up a simpler cause. The ORDER.TXT
record was kept at `0xA00D3500`, inside the buffer every kit file is read into
(`0xA00D1300`..`0xA00D3580`). The kit loads that follow the card mount
overwrote it before the sort could use it. 0.2A keeps it in SRAM that the
firmware never uses.

0.2A's log answered it. On every card read: the sort step ran with 0 card
kits, then the list was rebuilt (10 kits, alphabetical), then ORDER.TXT was
found (97 bytes, its real size). The sort step ran again later, again on an
empty list, and its read of ORDER.TXT failed. The whole cycle ran twice in
the first seconds after power-on.

## Planned

- Read memory over SysEx, through the MIDI input parser.
- Mix card kits in among the built-in kits by priority, open the first kit at
  power-on, and a silent MIDI-only kit while USB is connected.
