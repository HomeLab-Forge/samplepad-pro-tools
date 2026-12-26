# Lesson files (0.9 training mode)

A lesson is a text file in `KITS/TRAIN/` on the card, with an 8.3 name ending
in `.TXT` (`14ROCK.TXT`). The unit lists up to 24 of them, sorted by file name.
The starter lessons are in [`lessons/`](../lessons): copy the folder's files
to `KITS/TRAIN/` on the card.

```
# The basic rock beat: hi-hat 8ths, snare on 2 and 4, kick on 1 and 3.
NAME=BASIC ROCK
BPM=60-120
SIG=4/4 GRID=16
HH : x-x-x-x-x-x-x-x- | x-x-x-x-x-x-x-x-
SN : ----X-------X--- | ----X-------X---
KK : X-------X------- | X-------X-------
```

## Lines

Lines end in LF or CR LF. Spaces and tabs at the start of a line are skipped.

| Line | Meaning |
|---|---|
| empty | ignored |
| `# ...` | a comment (only at the start of a line) |
| `KEY=VALUE` | a header setting; several can share a line, separated by spaces (`SIG=4/4 GRID=16`) |
| `ROLE : cells` | a row of notes for one role |

Names and roles are not case-sensitive (`sn:` is `SN:`). Spaces around `=`
and `:` are allowed.

## Header

| Key | Value | Default |
|---|---|---|
| `NAME` | the name shown in the list: the rest of the line, its first 15 characters, trailing spaces dropped. Put it last on its line | the file name |
| `BPM` | the start tempo, or start and goal: `60` or `60-110`. 30..280; the goal not below the start | 60 (goal = start) |
| `SIG` | beats in a bar, over 4: `4/4`, `3/4`. 1..9 beats | `4/4` |
| `GRID` | steps in a bar, 1..32, a multiple of the beats: 16 in 4/4 is 16ths, 12 is 8th triplets, 24 is 16th triplets (sextuplets), 32 is 32nds | 16 |

The guided, wait-for-me and free runs start at the start tempo; the demo plays
at the goal tempo, and graduation (0.9A) raises the tempo from the start towards
the goal as the bars pass.

## Rows

`ROLE : cells`, one cell per step. Spaces, tabs and `|` between cells are
ignored, so bars can be marked with `|`. A role given again goes on where its
row ended, so a long row can be split over lines.

All rows must be the same length, a whole number of bars, at most 4 bars and
at most 128 steps (4 bars of 32, for example). A lesson needs at least one row.

### Roles

| Role | Plays on | Lights |
|---|---|---|
| `CR` | pad 1 (crash) | pad 1 |
| `RD` | pad 2 (ride) | pad 2 |
| `T1` `T2` `FT` | pads 3, 4, 5 (tom 1, tom 2, floor tom) | pads 3-5 |
| `KK` | pad 6 (kick pad) | pad 6 |
| `SN` | pad 7 (snare) | pad 7 |
| `HH` | the hi-hat (pad 8 in HAT mode, by the pedal state) | pad 8, the hi-hat tile |
| `KP` | the Kick input (kick pedal trigger) | the Kick tile flashes |
| `E1A` `E1B` `E2` | the Ext1 A, Ext1 B and Ext2 inputs | the Ext tiles flash |

The layout follows a typical kit on the unit: pad 1 crash, 2 ride, 3-5 toms,
6 kick, 7 snare, 8 hi-hat. The lesson plays whatever the loaded kit has on
those inputs.

### Cells

| Cell | Note | Demo velocity |
|---|---|---|
| `-` or `.` | rest | |
| `g` | ghost | 40 |
| `x` | normal | 96 |
| `X` | accent | 127 |

On `HH` rows only, the hi-hat pedal state:

| Cell | Hi-hat | The hi-hat tile |
|---|---|---|
| `x` `X` | closed, normal / accent | unchanged |
| `c` `C` | closed, normal / accent | flashes `CLS` |
| `h` `H` | half-open, normal / accent | flashes `MID`; pad 8's guide pulses |
| `o` `O` | open, normal / accent | flashes `OPN`; pad 8's guide pulses |

`c`, `h` and `o` anywhere else are bad cells.

Scoring does not look at velocity yet (planned: ghost below 64, normal 64-111,
accent 112 or more).

## Errors

A bad file stays in the list, marked `!`. Picking it shows `ERROR`, the error and its
line on the bottom line instead of opening the mode screen; `spadctl.py train list`
marks it `BAD` and `spadctl.py train state` gives the error and line.

| Code | Error | Cause |
|---|---|---|
| 1 | `NO LESSONS` | no `.TXT` file in `KITS/TRAIN/` |
| 2 | `READ FAILED` | the card read failed |
| 3 | `SYNTAX` | a line that is not `KEY=VALUE` or `ROLE:` |
| 4 | `UNKNOWN NAME` | a key or role not in the tables above |
| 5 | `BAD CELL` | a character that is not a cell, or a hi-hat cell off an `HH` row |
| 6 | `BAD VALUE` | a number missing or out of range, `SIG` not over 4, `GRID` not a multiple of the beats |
| 7 | `ROWS DIFFER` | rows of different lengths, or not a whole number of bars |
| 8 | `TOO LONG` | a row over 128 steps, or more than 4 bars |
| 9 | `NO ROWS` | no notes at all |

Line 0 means the error was found in the checks after reading the whole file
(the ranges, the lengths). Only the first 4095 bytes of a file are read; the
starter lessons are under 1 KB.

## The starter lessons

| File | Lesson | BPM | Grid |
|---|---|---|---|
| `01BEAT.TXT` | beat 1: kick and closed hat on 1, snare 2 and 4, kick on 3 and its and, open hat on the and of 4 | 60-120 | 8 |
| `02CRASH.TXT` | beat 1 with a crash on the first 1 | 60-120 | 8 |
| `03RIDE.TXT` | beat 1 on the ride | 60-120 | 8 |
| `04FLOOR.TXT` | beat 1 with the right hand on the floor tom | 60-110 | 8 |
| `05TOMEND.TXT` | beat 1 with a tom on the and of 4: tom 1, tom 2, floor, snare | 60-120 | 8 |
| `06FILL8.TXT` | three bars of beat 1 and an 8th tom fill | 60-110 | 8 |
| `07FILL16.TXT` | beat 1 in 16ths and a 16th fill down the kit | 55-100 | 16 |
| `08HALF.TXT` | beat 1 half-time, snare on 3 | 60-120 | 8 |
| `09GHOST.TXT` | beat 1 with snare ghost notes | 55-100 | 16 |
| `10EXAM.TXT` | all of the above in four bars | 60-110 | 16 |
| `11SINGLE.TXT` | single strokes, 8ths then 16ths | 50-120 | 16 |
| `12DOUBLE.TXT` | double strokes | 50-100 | 16 |
| `13PARADD.TXT` | single paradiddle, then accents on tom 1 | 50-100 | 16 |
| `14ROCK.TXT` | basic rock beat | 60-120 | 16 |
| `15ROCK8.TXT` | four 8th-note groove variations | 60-120 | 16 |
| `16GHOST.TXT` | ghost notes on the snare | 55-100 | 16 |
| `17OPENHH.TXT` | open hi-hat on the and of 4 | 60-110 | 16 |
| `18TOMFIL.TXT` | three bars of groove and a 16th tom fill | 60-110 | 16 |
| `19SEXTUP.TXT` | solo part: sextuplet cascade, hand hand kick | 50-90 | 24 |
| `20FLAMAC.TXT` | solo part: flam accents in triplets (flam split over tom 1 and snare) | 50-90 | 12 |
| `21LINEAR.TXT` | solo part: linear funk | 55-100 | 16 |
| `22THREE4.TXT` | solo part: groups of three over 4/4, 3 bars | 50-90 | 16 |
| `23ROLL32.TXT` | solo part: 32nd snare roll into the toms | 50-80 | 32 |
| `24TRIPTM.TXT` | solo part: triplet roll around the toms | 50-100 | 12 |

The pads cannot tell hands apart, so sticking (L R L L ...) is in each file's
comments; keep it yourself. Lessons use the kick pad (`KK`); with a kick pedal
on the Kick input, change `KK` to `KP`.
