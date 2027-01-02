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
the goal as the bars pass (0.16: 2 BPM at a time, never down; see **Scoring and
graduation**).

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
| `c` `C` | closed, normal / accent | flashes `CLOSED` |
| `h` `H` | half-open, normal / accent | flashes `HALF`; pad 8's guide pulses |
| `o` `O` | open, normal / accent | flashes `OPEN`; pad 8's guide pulses |

`c`, `h` and `o` anywhere else are bad cells.

Scoring does not look at velocity yet (planned: ghost below 64, normal 64-111,
accent 112 or more).

## NOTES: one pattern as quarters, 8ths or 16ths (0.17)

The mode screen's last entry, `NOTES`, plays the lesson with each written step
lasting one note of the chosen value at the current tempo. Right on it steps
`AS WRITTEN` (the default, and the value at every power-on), `1/4`, `1/8`,
`1/16`, and plays the demo again in the new value.

No line in the file is needed: any lesson can be played this way. The rows
stay as written; only the length of a step changes. A pattern of N steps then
takes N steps of the chosen value, and it repeats until it ends on a bar line,
so the bars hold the same beats (`SIG`) as before. Write a rudiment once, one
step per stroke, as starter lessons 1 to 9 do. The pads cannot tell hands
apart, so the sticking goes in the name:

```
# Lesson 2: single strokes, one step per stroke: L R L R.
NAME=SINGLES L R L R
BPM=40-80
SIG=4/4 GRID=4
SN : xxxx
```

| NOTES | Steps a beat | A bar of 4/4 holds | The run |
|---|---|---|---|
| `AS WRITTEN` | 1 (GRID 4 in 4/4) | the 4 strokes once | 1 bar |
| `1/4` | 1 | the 4 strokes once | 1 bar |
| `1/8` | 2 | the 4 strokes twice | 1 bar |
| `1/16` | 4 | the 4 strokes 4 times | 1 bar |

A longer lesson grows into more bars when the value is longer than its grid:
`14ROCK8.TXT` (four bars of 8ths, GRID=8) at `1/4` takes 8 bars of quarters.
When the pattern does not fit a bar evenly it runs on over the bar line until
both end together: the 12 strokes of `07DBLPAR.TXT` (8th triplets in 4/4) at
`1/4`, `1/8` or `1/16` make 3 bars, and so do the 6 strokes of `06PDIDDL.TXT`,
written twice. A pattern with a stroke count that does not divide a bar (5, 7)
is filled with rests to 8 steps, as `08FIVE.TXT` and `09SEVEN.TXT` are. The
demo, the guide on the pads, the scoring, each bar's score and graduation all
follow the chosen value; the beat circles keep showing the metronome's beats.
While a run is on, the kit tile reads `60 1/8` in place of `60 BPM`.

The setting is also SysEx global 22 (`spadctl.py set notes 1/8`, `set notes
as_written`). It takes effect when a run or the demo starts.

## Scoring and graduation

Each hit is matched to the nearest step of the lesson's grid. It is on time
when it is within the timing window of that step (the metronome menu's
`WINDOW`, or the mode screen's `METRONOME HELP`), else early or late; a hit
on a pad with no note at its step is wrong. The window is never wider than half
a step, because a hit further off is nearer the next step.

Each note takes one hit (1.0RC5). The first hit nearest a note takes it,
whether on time, early or late. Another hit on that pad nearest the same note
is an extra stroke and counts as wrong (free play marks it `X`), unless it is a
double hit as below. So two hits on one note never make up for a missed one:
4 notes with the first hit twice and the last left out score `3/4`, with one
wrong. The next bar starts afresh, and a note played early, before its bar's
first click, counts in its own bar.

| Window | At 60 BPM | At 120 BPM | Notes |
|---|---|---|---|
| `GENTLE` (0.16, the power-on default) | ±200 ms | ±120 ms | twice EASY, at least ±80 ms |
| `EASY` | ±100 ms | ±60 ms | (420 - 2 x BPM) / 3 ms, at least ±40 ms |
| `NORMAL` | ±50 ms | ±44 ms | the 0.4A window |
| `TIGHT` | ±25 ms | ±22 ms | half of NORMAL |

The defaults suit players starting out or with limited fine motor control
(0.16):

- **Double hits.** A second hit on the same pad within 120 ms of a hit that was
  scored (1.0RC5; 60 ms before), or within a third of the lesson's step when
  that is shorter (83 ms for 16ths at 60 BPM, 25 ms at 200), is not scored: not
  wrong, not an extra note. It still sounds. The hi-hat's open, half-open and
  closed zones count as one pad. The third of a step keeps fast repeated notes
  on one pad (16ths, rolls) scored: two real notes are a whole step apart. A
  flam played on one pad counts once.
- **Graduation** goes up 2 BPM after 8 passing bars in a row in `GENTLE`
  (1.0RC5; 4 before) and after 4 in `EASY`, `NORMAL` and `TIGHT`, up to the
  goal, and never down: a bar that does not pass starts the count again at the
  same tempo. A bar passes with 90 % of its notes on time and at most 10 %
  wrong hits, or in `GENTLE` 70 % on time and at most 20 % wrong. At the goal,
  as many passing bars show `PASS` in `NORMAL` or `TIGHT` and `GOAL` in
  `GENTLE` or `EASY`.
- **No flashing.** During a lesson a hit off the beat does not invert its pad
  or tile (outside training it still does, 0.3P); the bar's score `on time /
  notes` stays steady until the next bar's.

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
| 10 | `KIT LOADING` | a kit is still loading, so the file was not read (1.0RC8): pick the lesson again when it is in |

Line 0 means the error was found in the checks after reading the whole file
(the ranges, the lengths). Only the first 4095 bytes of a file are read; the
starter lessons are under 1 KB.

## The starter lessons

The starter lessons are a ladder for players starting out or with limited fine
motor control: each lesson adds one thing to the one before, and the file
names sort from the easiest to the hardest. Every lesson starts at 40 BPM and
the goals stay modest (70 to 90).

Lessons 1 to 9 are the rudiments on the snare alone, written one step per
stroke with no accents, for the mode screen's `NOTES`: pick `1/4`, `1/8` or
`1/16` and the same sticking plays as quarters, 8ths or 16ths. The sticking is
in the name (`L` left, `R` right, `.` a rest). Singles and doubles each come
first with a rest after every stroke or pair, then without. Lessons 10 to 14
build the basic rock beat one limb at a time, 15 to 21 add one part of the kit
or one idea each, all in 8ths. Lesson 22 is the first to switch note values
(8ths to a 16th fill), 23 the first with two levels (ghost notes and accents),
and 24 is the exam. Graduation (+2 BPM after 8 good bars in `GENTLE`, 4 in
the other windows) takes a lesson from
its start to its goal.

| File | Name | Lesson | BPM | Grid | Bars at 1/4, 1/8, 1/16 |
|---|---|---|---|---|---|
| `01SGLRST.TXT` | `SINGLES L . R .` | single strokes, a rest after each | 40-80 | 4 | 1, 1, 1 |
| `02SINGLE.TXT` | `SINGLES L R L R` | single strokes | 40-80 | 4 | 1, 1, 1 |
| `03DBLRST.TXT` | `DOUBLE LL..RR..` | double strokes, a rest after each pair | 40-80 | 8 | 2, 1, 1 |
| `04DOUBLE.TXT` | `DOUBLES LL RR` | double strokes | 40-70 | 4 | 1, 1, 1 |
| `05PARADD.TXT` | `PARAD LRLL RLRR` | single paradiddle | 40-70 | 8 | 2, 1, 1 |
| `06PDIDDL.TXT` | `P.DIDDLE LRLLRR` | paradiddle-diddle, 6 strokes, written twice | 40-70 | 12 | 3, 3, 3 |
| `07DBLPAR.TXT` | `DBL PARA LRLRLL` | double paradiddle, 12 strokes (then R L R L R R) | 40-70 | 12 | 3, 3, 3 |
| `08FIVE.TXT` | `FIVE LLRRL` | five stroke roll and 3 steps of rest | 40-70 | 8 | 2, 1, 1 |
| `09SEVEN.TXT` | `SEVEN LLRRLLR` | seven stroke roll and 1 step of rest | 40-70 | 8 | 2, 1, 1 |
| `10HAT8.TXT` | `HI-HAT 8THS` | hi-hat 8ths alone | 40-90 | 8 | 2, 1, 1 |
| `11HATSN.TXT` | `HAT + SNARE` | hi-hat 8ths, snare on 2 and 4 | 40-90 | 8 | 2, 1, 1 |
| `12ROCK.TXT` | `BASIC ROCK` | basic rock beat: lesson 11 with the kick on 1 and 3 | 40-90 | 8 | 2, 1, 1 |
| `13KICK3A.TXT` | `KICK ON 3 AND` | basic rock with a kick on the and of 3 | 40-90 | 8 | 2, 1, 1 |
| `14ROCK8.TXT` | `8TH GROOVES` | four kick patterns, one a bar | 40-90 | 8 | 8, 4, 2 |
| `15CRASH.TXT` | `BEAT + CRASH` | lesson 13 with a crash on the first 1 | 40-90 | 8 | 4, 2, 1 |
| `16RIDE.TXT` | `BEAT ON RIDE` | lesson 13 on the ride, crash on 1 | 40-90 | 8 | 4, 2, 1 |
| `17HALF.TXT` | `HALF TIME` | half time, snare on 3 | 40-90 | 8 | 4, 2, 1 |
| `18FLOOR.TXT` | `FLOOR TOM BEAT` | lesson 13 with the hi-hat hand on the floor tom | 40-90 | 8 | 4, 2, 1 |
| `19OPENHH.TXT` | `OPEN HI-HAT` | open hi-hat on the and of 4 (and of 2 in bar 2) | 40-90 | 8 | 4, 2, 1 |
| `20TOMEND.TXT` | `TOM ENDINGS` | lesson 13 ending on a tom: tom 1, tom 2, floor, snare | 40-90 | 8 | 8, 4, 2 |
| `21FILL8.TXT` | `8TH FILL` | three bars of lesson 13 and an 8th tom fill | 40-80 | 8 | 8, 4, 2 |
| `22FILL16.TXT` | `16TH FILL` | three bars of 8ths and a 16th fill down the kit | 40-70 | 16 | 16, 8, 4 |
| `23GHOST.TXT` | `GHOST NOTES` | snare ghost notes in 16ths under loud backbeats | 40-70 | 16 | 8, 4, 2 |
| `24EXAM.TXT` | `EXAM` | crash, beat, open hat, tom endings, ride and a 16th fill | 40-80 | 16 | 16, 8, 4 |

The pads cannot tell hands apart, so the sticking (L R L L ...) is in the
rudiments' names and in each file's comments; keep it yourself. The comments assume you lead with L; swap the
hands if you lead with R. Lessons use the kick pad (`KK`); with a kick pedal
on the Kick input, change `KK` to `KP`.

Too slow even at 40? The parser takes start tempos down to 30: change the
start in `BPM=` (`BPM=30-80`). Too fast a goal: lower the second number.

### Practice plan

For players starting out or with limited fine motor control:

1. **Rudiments at 1/4.** Start with lessons 1 to 9 in order, `GUIDED`, with
   `NOTES` at `1/4` and the start tempo of 40 BPM. The guide lights the pad a
   step ahead; play every stroke at the same level.
2. **Then 1/8, then 1/16.** Move a rudiment to `1/8` only when it feels easy
   at `1/4`, and to `1/16` only when it feels easy at `1/8`. The tempo stays
   at 40; the strokes come closer together.
3. **Then graduation.** When a rudiment is easy in `GUIDED`, run it in
   `GRADUATION`. With the window at `GENTLE` (the power-on default) a bar
   passes with 70 % on time, and the tempo goes up 2 BPM after 8 passing bars,
   never down.
4. **Short sessions.** 10 to 15 minutes, then a break. Stop before the hands
   get tired; a rudiment that went well yesterday may need `1/4` again today,
   and that is fine.
5. **Full level for even force.** Press Up + Down twice (sensitivity boost,
   then full level): every hit plays at full volume, so a soft or hard stroke
   sounds the same and the timing is what you hear. A third press turns it off.
6. **Then the grooves.** Lessons 10 to 24 add the hi-hat, kick and the rest of
   the kit. Play them `AS WRITTEN` first, in the same steps: `GUIDED`, then
   `GRADUATION`.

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
