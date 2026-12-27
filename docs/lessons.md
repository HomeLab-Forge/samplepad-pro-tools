# Lesson files (0.9 training mode)

A lesson is a text file in `KITS/TRAIN/` on the card, with an 8.3 name ending
in `.TXT` (`12ROCK.TXT`). The unit lists up to 24 of them, sorted by file name.
The starter lessons are in [`lessons/`](../lessons): copy the 24 `.TXT` files
in that folder (not the `advanced/` folder) to `KITS/TRAIN/` on the card.

```
# Lesson 12: the basic rock beat. Lesson 11 with the kick on 1 and 3.
NAME=BASIC ROCK
BPM=40-90
SIG=4/4 GRID=8
HH : xxxxxxxx
SN : --x---x-
KK : x---x---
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

The starter lessons are a ladder for players starting out or with limited fine
motor control: each lesson adds one thing to the one before, and the file
names sort from the easiest to the hardest. Every lesson starts at 40 BPM and
the goals stay modest (80 for the first ones). Lessons 1 to 9 are on the snare
alone, one note value each, every stroke at the same level, with rests between
the strokes before the continuous lessons. Lessons 10 to 14 build the basic
rock beat one limb at a time, 15 to 21 add one part of the kit or one idea
each, all in 8ths. Lesson 22 is the first to switch note values (8ths to a
16th fill), 23 the first with two levels (ghost notes and accents), and 24 is
the exam. Graduation (+5 BPM after 4 good bars) takes a lesson from its start
to its goal.

| File | Lesson | BPM | Grid |
|---|---|---|---|
| `01QREST.TXT` | snare quarter notes on 1 and 3, a rest on 2 and 4 | 40-80 | 4 |
| `02QUART.TXT` | snare quarter notes, L R L R | 40-80 | 4 |
| `03EIGHTR.TXT` | snare 8ths on beats 1 and 2, a rest on 3 and 4 | 40-80 | 8 |
| `04EIGHTS.TXT` | snare 8ths, L R L R | 40-80 | 8 |
| `05SIXTR.TXT` | snare 16ths on beats 1 and 3, a rest on 2 and 4 | 40-70 | 16 |
| `06SIXTNS.TXT` | snare 16ths, L R L R | 40-60 | 16 |
| `07DBL8.TXT` | double strokes in 8ths, L L R R | 40-70 | 8 |
| `08DBL16.TXT` | double strokes in 16ths | 40-60 | 16 |
| `09PARADD.TXT` | single paradiddle in 16ths, L R L L R L R R | 40-60 | 16 |
| `10HAT8.TXT` | hi-hat 8ths alone | 40-90 | 8 |
| `11HATSN.TXT` | hi-hat 8ths, snare on 2 and 4 | 40-90 | 8 |
| `12ROCK.TXT` | basic rock beat: lesson 11 with the kick on 1 and 3 | 40-90 | 8 |
| `13KICK3A.TXT` | basic rock with a kick on the and of 3 | 40-90 | 8 |
| `14ROCK8.TXT` | four kick patterns, one a bar | 40-90 | 8 |
| `15CRASH.TXT` | lesson 13 with a crash on the first 1 | 40-90 | 8 |
| `16RIDE.TXT` | lesson 13 on the ride, crash on 1 | 40-90 | 8 |
| `17HALF.TXT` | half time, snare on 3 | 40-90 | 8 |
| `18FLOOR.TXT` | lesson 13 with the hi-hat hand on the floor tom | 40-90 | 8 |
| `19OPENHH.TXT` | open hi-hat on the and of 4 (and of 2 in bar 2) | 40-90 | 8 |
| `20TOMEND.TXT` | lesson 13 ending on a tom: tom 1, tom 2, floor, snare | 40-90 | 8 |
| `21FILL8.TXT` | three bars of lesson 13 and an 8th tom fill | 40-80 | 8 |
| `22FILL16.TXT` | three bars of 8ths and a 16th fill down the kit | 40-70 | 16 |
| `23GHOST.TXT` | snare ghost notes in 16ths under loud backbeats | 40-70 | 16 |
| `24EXAM.TXT` | crash, beat, open hat, tom endings, ride and a 16th fill | 40-80 | 16 |

The pads cannot tell hands apart, so sticking (L R L L ...) is in each file's
comments; keep it yourself. The comments assume you lead with L; swap the
hands if you lead with R. Lessons use the kick pad (`KK`); with a kick pedal
on the Kick input, change `KK` to `KP`.

Too slow even at 40? The parser takes start tempos down to 30: change the
start in `BPM=` (`BPM=30-80`). Too fast a goal: lower the second number.

### Advanced lessons

[`lessons/advanced/`](../lessons/advanced) holds solo parts that go well past
the ladder (sextuplets, flams, linear grooves, 32nds). They are not on the card
by default: the unit lists 24 lessons and reads no sub-folders of
`KITS/TRAIN/`. To use one, copy it to `KITS/TRAIN/` in place of a starter
lesson you have finished, and keep the total at 24. The list is sorted by
file name, so rename the file to put it where you want it.

| File | Lesson | BPM | Grid |
|---|---|---|---|
| `19SEXTUP.TXT` | sextuplet cascade, hand hand kick | 50-90 | 24 |
| `20FLAMAC.TXT` | flam accents in triplets (flam split over tom 1 and snare) | 50-90 | 12 |
| `21LINEAR.TXT` | linear funk | 55-100 | 16 |
| `22THREE4.TXT` | groups of three over 4/4, 3 bars | 50-90 | 16 |
| `23ROLL32.TXT` | 32nd snare roll into the toms | 50-80 | 32 |
| `24TRIPTM.TXT` | triplet roll around the toms | 50-100 | 12 |
