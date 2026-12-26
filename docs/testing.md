# Testing on the unit (0.10)

Firmware 0.10 lets a host press the keys, play hits and read the screen over
SysEx (commands `70`, `71`, `72`: [firmware.md, 0.10](firmware.md#010)).
`firmware/spadctl.py` drives them by hand, and `spadctl.py test` runs a
scenario: a text file of steps, each reported as it passes or fails.

## By hand

```
python3 firmware/spadctl.py keys left+down --ms 1200   # held 1.2 s, then released
python3 firmware/spadctl.py keys none                  # release now; `keys` alone asks
python3 firmware/spadctl.py hit sn 90                  # a location (1..17, a name or a lesson role) and velocity
python3 firmware/spadctl.py screen --out home.png      # also .pbm; --text prints # and ., --half at half size
```

Key names are `up`, `down`, `right` and `left`, joined by `+`, or the mask
as a number (bit 0 Up, 1 Down, 2 Right, 3 Left). Hit locations take the
names `spadctl.py` uses elsewhere (`pad7`, `kick`, `hh_closed`) and the
lesson roles (`CR RD T1 T2 FT KK SN HH KP E1A E1B E2`; `HH` is the closed
hi-hat).

A screen read is 15 bands. If they carry different frame counters, the LCD
was pushed during the read and the picture may be torn, so it is read again
until the counters agree or two reads in a row give the same picture.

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
| `smoke` | reads only: version, state, training mode, keys, one screenshot |
| `hotkeys` | Up + Down (S+), Left + Right short (mirror), held 1 s (lock), Left + Down short (play view), each on and off |
| `training-menu` | Left + Down held opens the list, Down / Up move, Right opens the mode screen, GUIDED started by Right, Left + Down held stops it |
| `guided` | `train start 1 guided`, 2 bars of lesson 1 played on time: hits scored, at least 20 on time, none wrong |
| `graduation` | `train start 1 grad`, 4 bars on time: the tempo 5 BPM up |
| `free` | `train start 1 free`, three hits and a screenshot of the verdicts, then a bar of snare quarters |

`guided` and `graduation` play the lesson the run is on from the file of the
same position in `lessons/`, so the card's `KITS/TRAIN` must hold the same
lessons; `play` checks the name, the grid and the bars before it starts.

## Steps

One step a line; `#` starts a comment.

| Step | Does |
|---|---|
| `press KEYS [MS]` | the keys for MS ms (default 150), then waits until they are released and 250 ms more |
| `hold KEYS MS` | the same, MS required: for holds (1 s or more opens what a real hold opens) |
| `hit LOC VEL` | one hit; the reply must name the input asked |
| `wait MS` | waits |
| `set tempo N`, `set NAME on\|off` | NAME one of `metro lock boost grid mirror stream events` |
| `train start N [guided\|wait\|grad\|free]`, `train stop` | as `spadctl.py train` |
| `metrics reset` | |
| `mark [SRC ...]` | keeps the values of `state` and `train` (or the sources named) for `@SRC.FIELD` |
| `expect SRC[.FIELD] OP VALUE [within MS]` | OP `== != < <= > >= in`; asked again every 50 ms until it holds or MS have passed |
| `play LESSON\|current [BARS] [offset MS]` | the lesson's notes on time for BARS bars (default 1), from the run's next bar |
| `beat LOC[,LOC] every DIV for N bars [vel V]` | DIV evenly spaced hits a bar; on a run's bars if one is going, else from now |
| `screenshot NAME` | `NAME.png` in the screenshots folder |
| `echo TEXT` | prints TEXT in the report |

Sources: `state.FIELD` and `train.FIELD` (the fields `spadctl.py state` and
`train state` print), `metrics.FIELD` (the summary, `hits` in all,
`LOCATION_hits`), `version.protocol`, `version.name`, `tempo`, `keys`, and
the switches `metro lock boost grid mirror stream events` (1 on, 0 off).
VALUE is a number, `on` or `off`, a word (`list`, `guided`), another field
(`train.bpm_start + 5`), or a marked one (`@train.lesson - 1`). `in` takes a
comma-separated list (`train.mode in demo,mode`).

**Playing in time.** `play` and `beat` find a training run's bars by asking
`train state` until its step changes, then send each hit at its time. With
the hit stream on (they switch it on for the run and back after), each hit
the unit times against the metronome comes back with its 16th and surplus,
and the later hits are moved by the mean error so far. That takes out the
USB latency. `play` needs a guided, graduation or free run; a wait-for-me
run has no clock. The tempo is read once, so a graduation step ends what
`play` can keep in time: stop at that bar.

## Safety

The runner saves the seven switches and the tempo before the first step. After the last step, or the failed one, it runs
the steps under a `restore:` line, then releases the keys, stops training,
and sets each switch and the tempo back as they were, checking each one. A
failure there is reported and fails the run. Kits, pad settings, globals and
the card are never changed by the runner, and no step saves anything.

SysEx is read in the main loop, not while a stock menu (Options, Save) is
open, so a stock menu stops the runner: the next step gets no reply, and so
does the restore. No scenario here opens one; a new scenario that does must
close it with timed presses (a timed `70` press is released in the menu too).
Hits sound on the unit as real ones do.

## Without the unit

`test_forge_patch.py` runs `smoke`, `guided`, `graduation` and `free` whole
on the emulated unit, through a transport that feeds the USB ring and runs
the main loop and the metronome's clicks as time passes, and checks that a
failed step stops the run and everything is put back. `hotkeys` and
`training-menu` run up to the steps that go through the stock's own key
events (the play view, Up / Down / Right in the menu), which the emulator does
not run. `test_spadctl.py` checks the key names, the screen files and
tearing, the hit reply check, the lesson parser on every starter lesson, that
every scenario parses, and the timing correction against a simulated clock.
