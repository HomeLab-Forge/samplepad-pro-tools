# spadweb: the training screen on a tablet

`firmware/spadweb.py` turns a tablet on a stand at the kit (an iPad in landscape, 1180 × 820 or 1366 × 1024) into
the drummer's screen: today's plan, the lessons, the lesson running as a scrolling grid with each hit placed early
or late, a jam coach for free playing, the pads lighting up, the metronome and progress over the days. It is made for
players starting out or with limited fine motor control: big buttons (64 px or more), large type, calm colours (on time
green, a touch off amber, further off a soft violet, never red), and words that encourage rather than count misses.

![Practice](img/web-practice.png)

## How it fits together

Safari on iPad has no Web MIDI, so the computer the unit is plugged into holds the MIDI port and the tablet talks to
it over the network:

```
SamplePad Pro ──USB MIDI── the box: spadweb.py ──HTTP on the LAN── the tablet: the page (web/)
                                      │
                                      └── (optional) the coach's voice into the unit's Aux In
```

- `spadweb.py` opens the unit's ALSA rawmidi port (as `spadctl.py test` and `spadcoach.py` do), switches the hit
  stream and events on, and serves the page from `web/`.
- The page gets everything as Server-Sent Events from `GET /events` (hits, bar scores, the trainer's state, the
  metronome, the kit, coach tips, jam analyses) and sends commands as `POST /api/...`.
- Every command is one the firmware already has (docs/firmware.md, the SysEx sections): start or stop a lesson and
  its kind, the NOTES value, the timing window, the metronome's switch, tempo and help (pulse, accent, drop-out),
  S+ and full level, the kit. "Hear it" in Jam sends MIDI notes, which the unit plays on its pads.
- The unit can leave USB at any time (a card swap, switched off). The page then says "Unit offline", the port is
  waited for, and when it is back the stream and events are switched on again. If the page loses the box itself it
  says "Box offline" and reconnects by itself.

## Running it

Python 3, standard library only:

```
python3 firmware/spadweb.py                         # http://0.0.0.0:8765/, the unit found with amidi -l
python3 firmware/spadweb.py --bind 192.168.1.20 --port 8765 -p hw:3,0 --log ~/spadweb-log.jsonl
python3 firmware/spadweb.py --coach --say 'spd-say -w {text}'          # the coach's voice too (below)
python3 firmware/spadweb.py --ai --llm-url http://127.0.0.1:11434 --llm-model MODEL --llm-api ollama
python3 firmware/spadweb.py --cert cert.pem --key key.pem              # HTTPS (needed for offline start)
```

| Option | Default | |
|---|---|---|
| `--bind`, `--port` | `0.0.0.0`, `8765` | where to listen |
| `-p`, `--midi-port` | the `amidi -l` line naming "SamplePad Pro" | the unit's port |
| `--lessons DIR` | the repo's `lessons/` | the lesson files the card has in `KITS/TRAIN`, in the same order, to draw the grid |
| `--source` | `auto` | where the unit is: `auto` (its USB port, else a sequencer port whose name has `--seq-match`), `raw` (USB only), `seq:NAME` (the sequencer port whose name has NAME); see "In another room" |
| `--seq-match` | `SamplePad` | for `--source auto`: what the network port's name has |
| `--no-seq` | off | no "SamplePad Forge" port for a DAW and no network source |
| `--daw-raw TEXT` | `VirMIDI` | keep "SamplePad Forge" linked both ways to the sequencer port whose name has TEXT (snd-virmidi's rawmidi device, for a DAW that opens only rawmidi devices); empty: no link |
| `--log FILE` | `spadweb-log.jsonl` | one JSON line per practice run, the jam feed and the settings last chosen: all that spadweb remembers |
| `--cert`, `--key` | none | serve HTTPS |
| `--coach` and its speech options | off | the practice coach inside, see below |
| `--ai`, `--llm-url`, `--llm-model`, `--llm-api`, `--ai-every` | off | AI suggestions in Jam |

Only one program can hold the unit's MIDI port. Stop `spadcoach.py`, a DAW's SamplePad controller or `spadctl.py
test` before starting `spadweb.py`.

Open `http://BOX:8765/` on the tablet. `http://BOX:8765/?demo` runs the page on made-up data with no box or unit
(it also works opened straight from the files).

## On the iPad: Add to Home Screen

In Safari: Share, then **Add to Home Screen**. The page opens full screen from its icon, with no address bar, like an
app (`apple-mobile-web-app-capable`, the icon and the manifest). That works over plain `http` on the LAN.

Starting with no network (the shell cached by a service worker) needs a secure page: browsers run service workers
only on `https` or `localhost`. Over plain `http` the page still works whenever the box is reachable; for offline start
serve it with `--cert`/`--key` and a certificate the iPad trusts. Practice runs are also kept on the iPad
(`localStorage`), so Progress shows them while the box is away.

## The views

| View | What it shows |
|---|---|
| Today | **Continue** starts the last lesson again with its mode, notes and tempo; a smaller button starts it from the beginning. Below it, a plan from the practice log: a warm-up, the rudiment being learned, the groove being learned, a jam, about 15 minutes. One big Start runs the next step; when its minutes are up the page offers the next one and never moves on by itself. When a lesson went well twice it *suggests* moving on ("1/4 went well twice. Try 1/8?") with Keep and Try buttons. Beside the plan: the last session in numbers, its course, what kept coming back in it, and one suggestion (see **The last session, measured**). |
| Lessons | The unit's 24 lessons (from the card), a preview grid, Guided / Wait / Graduation / Free, NOTES (as written, 1/4, 1/8, 1/16), a start tempo, Start. A lesson played before shows how it is going and its last tempo, and is picked as it was last played; **Start from the beginning** uses the lesson's own tempo. |
| Practice | The lesson as lanes of steps scrolling past a fixed playhead on the bar clock, each hit a dot placed early or late, beat circles, BPM, good bars and the streak, the last coach tip in large text; big **Slower** (tempo −4), **Easier** (NOTES one step longer: 1/16 → 1/8 → 1/4, restarting the run at the same tempo), **Replay** (the run just played) and **Stop**. A dot is green on the click, amber when it is close enough to count, violet further off, small and grey for a double touch or a second stroke on one note. In Graduation a notice says when the click gets faster, with a button to stay at the old tempo. |
| Jam: Now | Free playing with no lesson, metronome on or off: the tempo the coach hears and how steady it is, what each pad is doing, the groove being repeated with its name, one suggestion, an idea for a variation with exactly one note changed, and **Hear it**, which plays the idea on the unit for 2 bars. |
| Jam: Feed | Everything the jam coach found, kept and newest on top: each groove (with a fresh recording every 12 bars of the same groove), each idea (with Hear it) and each tip, with the time and tempo. Nothing goes when a new phrase comes in. **Hold to clear the feed** clears it after a 1.5 s press; a tap does nothing. |
| Replay | A recorded groove or lesson run on its grid: the playhead moves at the tempo it was played, each hit appears where it landed (on the click green, close amber, early or late violet, never red; a missed note a dashed ring, an extra note a small grey dot, a harder hit a bigger dot), with a short summary under it ("Nearly all on time (21 of 24). Kick a touch late on 3, one snare missed in bar 2."). **On the unit: as played** plays the recording back through the SamplePad; **Hear it right** plays it as written, for comparison. A long run is shown 2 bars (16ths) or 4 bars at a time, opening on the bars with most to look at. |
| Free play | The pads laid out as on the unit's play view (pad 1, the kit, pad 2; pads 3 to 5; pads 6 to 8; Ext on top; hi-hat pedal and kick below), lighting with each hit's velocity; the kit number with ◀ ▶; As played / S+ / Full level. |
| Metronome | Tempo (± 1, ± 5), the click on and off, accent, pulse and drop-out, the timing window. |
| Progress | Minutes and good bars this week, minutes a day for 14 days, per lesson the note values played, days, minutes, good bars and the best tempo played well, what moved since last week in a few words, and the recent runs with Replay. |
| Settings | The coach's voice (Box, iPad, Both or Off) with Test voice, tips on screen, how often (calm or more), AI suggestions in Jam, the break reminder (off, 12 or 20 minutes), which hand leads (swaps L and R in the lesson names), text size, and going on where you stopped for lessons started on the unit. |

A session timer in the top bar suggests a short break every 12 minutes (Settings changes it).

| | |
|---|---|
| ![Today](img/web-today.png) Today: the plan, a suggestion to move on | ![Lessons](img/web-lessons.png) Lessons: pick, mode, notes, tempo |
| ![Jam](img/web-jam.png) Jam: tempo, groove, one idea, Hear it | ![Jam feed](img/web-jam-feed.png) Jam feed: grooves, ideas and tips kept |
| ![Replay](img/web-replay.png) Replay: each hit where it landed, a missed one ringed | ![Free play](img/web-free.png) Free play: the pads light up |
| ![Metronome](img/web-metronome.png) Metronome | ![Progress](img/web-progress.png) Progress over two weeks |
| ![Settings](img/web-settings.png) Settings | ![Offline](img/web-offline.png) The unit off USB: a calm banner |

## The coach inside (`--coach`)

The port is exclusive, so the coach (`spadcoach.py`, gentle) runs inside `spadweb.py` on the same port: its Session
reads the same stream with its own cursor and asks the trainer through the same lock. During a lesson its tips go to
the page and, with speech set up (`--say`, or `--piper` and `--voice`, as in [coach.md](coach.md); `--silent` for the
page only), into the headphones. Outside a lesson the jam coach speaks instead, so the two never talk over each other.
Settings sets how often (calm: at most a tip every 8 bars, more: every 4) and where the voice comes from (below).

## The voice: from the box or from the iPad

Settings has **Voice: Box / iPad / Both / Off** (iPad at first), kept on the iPad and sent to the box again whenever
the page reconnects.

- **iPad**: the page speaks each coach tip and jam idea it receives with the browser's speech (an English voice,
  rate 0.95). Like the box's speaker it speaks only the newest waiting tip and drops one older than 3 s. Safari speaks
  only after a tap, so the first tap anywhere turns it on; until then a small "Tap to enable voice" chip shows. The
  box is muted (`POST /api/voice {"box": false}`) so nothing is heard twice.
- **Box**: the `--coach` speaker on the box speaks, the page stays quiet. **Both**: both. **Off**: tips on screen only.
  The box's speaker keeps running while muted; it just does not speak.
- **Test voice** speaks a line from wherever the voice is set to come from.

To hear the iPad's voice in the SamplePad's headphones: the iPad Air has no headphone jack, so use a USB-C to 3.5 mm
adapter and a stereo 3.5 mm cable into the SamplePad's Aux In. Running the iPad on battery while it plays avoids the
ground-loop hum a charger can add.

## The jam coach

`firmware/spadjam.py` listens to free playing:

- **The pulse.** With the metronome on, the unit's own count and surplus put each hit on the grid. With it off, the
  tempo comes from the gaps between onsets: hits within 60 ms are one onset (doubles and chords count once), the
  median gap is refined to the subdivision every gap fits, and of the tempos that fit (say 60 or 120) the one whose
  bars hold the kick on 1 and 3 and the snare on 2 and 4 best is taken. It is smoothed over the bars. How much the
  gaps wander gives "steady", "fairly steady" or "free".
- **The groove.** Hits are put on 16ths and cut into bars. The shortest of 1, 2 and 4 bars that repeats (a bar matches
  another with at most one note more or less) is the phrase; "the groove you're playing" is what most of its repeats
  have. It is named after the closest starter lesson or style (rock beat, half time, four on the floor, 8th or 16th
  hi-hat) by the steps they share.
- **How it is played.** Per pad: timing (ahead, behind, ahead on the &s) and evenness of force; which bar of the phrase
  loosens; whether the tempo creeps.
- **Suggestions.** Rule-based, gentle: something good first, at most one every two phrases, never the same words
  twice, and after two corrections only encouragement until something good is said. Once the groove has repeated twice
  an idea is offered: the groove with one note added or removed (a kick on the & of 3, say).
- **AI (`--ai`).** Every few phrases a compact JSON summary (tempo, steadiness, the groove as a grid, the pads, what was
  said lately) goes to a local LLM (an OpenAI-compatible `/v1/chat/completions` or Ollama's `/api/chat`, as with
  `spadcoach.py --ai`). Its answer can carry one short sentence and a variation of the grid. The variation is shown
  only if it is the same length, playable (at most two hands and a foot at once) and changes exactly one note; the
  sentence only if it is short and not said before.
- **Hear it** sends the idea as MIDI notes, note on and off 40 ms later, to the unit at the jam's tempo for 2 bars, on
  its receive channel (channel 10 when it takes all channels), each note the pad's own NOTE setting (read with `get
  pad`). The unit plays its pads from incoming notes. Hits during the playback are not analysed.

## The feed and Replay

`firmware/spadtake.py` keeps what is played as *takes*: a few bars of hits (ms from each bar's start, the pad, the
velocity) next to the grid they were played against.

- **Jam.** When the jam coach finds a groove that has repeated at least twice, the feed gets the groove with its last
  bars as a take (2 bars of a 1-bar groove, else the phrase), and again every 12 bars while the same groove goes on.
  The grid is the groove the coach heard; the "on time" window is a third of a 16th or so.
- **Lessons.** Each hit of a run is kept by bar against the lesson (with NOTES applied) and the trainer's own timing
  window at that bar; the last 32 finished bars go into the run's line in `--log`.
- **Highlights.** Per bar, each written note is matched with the nearest hit on its pad (no further than half way to
  that pad's next note): on time inside the window, else early or late; a note with no hit is missed; a hit with no
  note is extra, unless it is a bounce: within 120 ms of a matched one, a third of a step at most. The summary praises first and names at most two
  things: a note early or late in at least half the bars it comes in ("kick a touch late on 3"), else the odd one by
  bar, missed notes ("one snare missed in bar 2"), uneven force on a pad, a few extra notes. It never says "wrong".
- **On the unit.** A replay is sent as MIDI notes like Hear it: as played, each hit at its recorded time and velocity;
  as written, each note on its step at the player's own average force for that pad. Hits during the playback are not
  analysed.
- **Kept.** Feed items are lines `{"type": "feed", ...}` in `--log` and come back after a restart; a new page gets the
  last 100 when it connects, and the iPad keeps a copy. Clearing writes a `{"type": "feed_clear"}` line; nothing is
  deleted from the log.

## Progress and the plan

Each practice run is one JSON line in `--log`: the day, the lesson, its kind, NOTES and window, the start and top
tempo, bars, good bars (a bar that passes as graduation counts it), the best streak and the seconds it ran; then what
was played of it: the bars with a hit in them (`played_bars`), the seconds with hits no more than 10 s apart
(`played_s`), and for each tempo in turn `[BPM, bars played, good bars, best streak]` (`tempos`). A run went well with 8
bars or more played and at least 70 % of them good. The plan takes the first rudiment (lessons 1 to 9) not yet
done well twice at 1/16, at the note value last played (1/4 at first), and the first groove (10 to 24) not yet done
well twice in Graduation; it only ever suggests the next value, the next lesson or Graduation.

## The last session, measured

`firmware/spadinsight.py` reads the practice log (`GET /api/insights`). Each lesson run keeps `stats` in its line: blocks
of up to 8 played bars at one tempo, as sums of what was measured for every stroke of the run, not only the recorded
bars. An older line is measured from its recording. A session is one day's lesson runs.

- **On the click.** The trainer's `GENTLE` window is wide on purpose, so that a bar passes: with 8th notes it covers 60 %
  of the time at 40 BPM and about 90 % at 74. The page's green is narrower: the `EASY` window, a quarter of a step at
  most. Amber is the rest of the trainer's window: it counts, it is just not on the click. This changes the colours
  and the numbers here, not what passes a lesson.
- **The numbers**: strokes on the click, early or late on average, the spread, double touches in 100 strokes.
- **What keeps coming back**, something good first, then at most two to look at: a top tempo that was a bit quick, strokes
  that are even with each other but slide off the click and back, double touches, always early or late, one hand
  softer or later than the other (lessons with a sticking in the name that uses both hands alike).
- **Good to play next**: one lesson, note value and tempo, always Guided, where the click keeps one tempo. Three
  quarters of the strokes on the click and few double touches: 2 BPM up. Looser at the top tempo: back to the one
  that was steady. Loose all through: a little slower. With under 24 strokes it says nothing but to go on.

## Where you left off

spadweb remembers each lesson. Nothing extra is stored for it: `lesson_memory()` works it out from the runs in `--log`
each time, so a restart or another iPad loses nothing, older logs work, and a line that cannot be read is skipped. For
each lesson it gives the last day, mode, NOTES and window, the tempo to go on from, the last tempo, the best tempo
played well, minutes, runs and a status:

| Status | When |
|---|---|
| new | not played yet |
| learning | played |
| going well | one of its last 3 runs of 8 bars or more went well, so one harder day does not change it |
| done | 4 good bars in a row at the goal tempo, as written or in shorter notes; it stays done |

**The tempo to go on from.** A tempo is *played well* with 4 good bars in a row: what Graduation asks before it steps
up.

- Go on 4 BPM under the tempo last played well, which is two Graduation steps or one press of Slower. Played well up
  to 60, the next start is 56.
- A run that went well at the tempo it began at, or faster, never lowers the next start below where it began. Otherwise
  the start would slip 4 BPM each time in the modes that do not raise the tempo.
- After a later run of 8 bars or more that never got 4 good bars in a row, go on 4 BPM under that run's last tempo.
- Never under the lesson's start, never over its goal. Each NOTES value has its own tempo: 1/8 says nothing about 1/16.

**When nobody is playing.** A lesson that runs on by itself changes nothing. Four good bars in a row have to be played,
and the minutes and the share of good bars count only what was played. A run with no hits at all is left out. Runs
logged before `tempos` existed have totals only, so for them this is an estimate:

- The bars played are taken as the notes on time divided by the notes in a bar. Missed notes make a run look shorter,
  and a larger share of it good, than it was.
- The tempos come from the recording of the last 32 bars, or from Graduation's own rule: it stepped up, so the tempo
  before that was played well. With the tempo moved by hand and no recording, only the start tempo is sure.

Two things cannot be told from playing in any run: a rest inside a bar that has a hit, and a pad touched by accident.
Wait for me scores no bars, so it counts as played but says nothing about the tempo.

**Started on the unit.** With its own keys the unit starts a lesson at the lesson's start tempo. spadweb then sends the
remembered tempo once, in the count-in, and the page says "Going on at 56 BPM", with a button back to the start. Nothing
is sent when the count-in is over or the tempo is no longer the lesson's start, and never twice in a run: a tempo changed
by hand stays. Settings, **Go on where I stopped**, turns it off. The change is safe in all four modes
([firmware.md](firmware.md)): the count-in scores no bar, the trainer reads the tempo afresh for every step, Graduation
steps up from whatever the tempo is and stops at the goal, and training ends with the tempo from before it, which was
saved earlier. `test_forge_patch.py` checks this on the emulated firmware; it has not been checked on a unit.

**The unit's settings.** The unit forgets the timing window, NOTES, pulse, accent and drop-out when it is switched off.
The last ones chosen, on the page or on the unit, are kept as `{"type": "settings"}` lines in `--log`. When the unit
comes online and its uptime says it was switched on since, each one still at its power-on value is put back; one changed
since is left as it is. It waits while a lesson runs. These are globals 18 to 22, in the unit's memory only: no kit is
touched and nothing is written to the card or the flash.

## API

| | |
|---|---|
| `GET /events` | Server-Sent Events, one JSON object per `data:` line with a `type`: `status`, `state`, `train`, `clock`, `hit`, `bar`, `run`, `run_end`, `tip`, `news`, `jam`, `feed` (the kept feed, first on connect; `"cleared": true` when cleared), `feed_item`, `kits`, `unit_lessons`, `settings`. A new page gets the latest of each kept kind first |
| `GET /api/snapshot`, `/api/lessons`, `/api/progress`, `/api/plan` | the latest events, the parsed lesson files, the runs in the log (`"replay": true` when a recording is kept), today's plan |
| `GET /api/memory` | each lesson as remembered (`lessons`), the one last played (`last`), what moved this week (`moved`) |
| `GET /api/feed`, `/api/take?id=ID` | the jam feed (each groove's take with its highlights); one recording (a feed item's or a run's id) with its highlights |
| `POST /api/train/start` | `{"lesson": 12, "kind": "guided"\|"wait"\|"grad"\|"free", "notes": "as_written"\|"1/4"\|"1/8"\|"1/16", "bpm": 44}` (notes and bpm optional) |
| `POST /api/train/stop`, `/api/notes`, `/api/window`, `/api/metro`, `/api/tempo`, `/api/boost`, `/api/kit`, `/api/help` | `{}`, `{"value": "1/8"}`, `{"value": "gentle"}`, `{"on": true}`, `{"bpm": 72}` or `{"step": 1}`, `{"value": "full"}`, `{"number": 5}` or `{"step": -1}`, `{"name": "dropout", "on": true}` |
| `POST /api/jam/hear` | `{"rows": {"HH": "x-x-...", "SN": "...", "KK": "..."}, "bpm": 72, "bars": 2}` |
| `POST /api/replay` | `{"id": ID, "which": "played"\|"right", "first": 0, "count": 2}`: plays bars first.. of a recording on the unit |
| `POST /api/feed/clear` | `{"confirm": true}` |
| `POST /api/coach` | `{"voice": false, "often": "calm"\|"more", "ai": true, "resume": true}`; `resume`: go on at the remembered tempo in a lesson started on the unit |
| `POST /api/voice` | `{"box": true}` mutes (false) or unmutes the box's speaker; `"test": true` also speaks a test line |

Errors come back as `{"ok": false, "error": ...}`: 400 for bad input, 409 when the unit refuses (its reason), 503 while
the unit is offline.

## Bitwig and other DAWs

spadweb holds the unit's own MIDI port, so a DAW cannot open it at the same time. Instead spadweb offers an ALSA
sequencer port, **"SamplePad Forge"** (client "SamplePad Forge"): in the DAW, pick it as the MIDI input (and output,
to play the unit's pads from the DAW) instead of the SamplePad's own port.

Some DAWs list only rawmidi devices, not sequencer ports: Bitwig on Linux is one, and shows the SamplePad's own port as
busy. For them, load the kernel's virtual rawmidi module, `snd-virmidi` (`modprobe snd-virmidi midi_devs=1`, or at
boot from `/etc/modules-load.d`). It adds a rawmidi device "VirMIDI N-0" whose other side is a sequencer port of the
same name. spadweb finds that port, connects "SamplePad Forge" to it both ways, and looks again every 5 seconds, so a
module loaded later is picked up. In the DAW, pick "VirMIDI N-0" as the input and output.

- Everything the unit sends goes through except SysEx: notes on and off, CC, aftertouch, program change, pitch bend,
  clock. The firmware's SysEx (replies, state, the debug log) is left out, so the DAW sees plain MIDI. A thread of its
  own forwards it as it comes, in order; the tests measure well under 2 ms added.
- What the DAW sends to the port goes to the unit: notes, CC, program change, aftertouch, pitch bend; SysEx and clock
  from the DAW are not passed on.
- The port stays while the unit is off USB (a card swap), so the DAW keeps its connection; forwarding picks up when the
  unit is back.
- It needs libasound (`libasound.so.2`) and `/dev/snd/seq`; without them spadweb says so once and runs on without the
  port. `--no-seq` leaves it out.

## In another room

The unit does not have to be on the box's USB. With the SamplePad on an iPad's USB (USB-B on the unit to USB-C on
the iPad), a bridge app on the iPad (midimittr, for one) sends its MIDI over Wi-Fi as RTP-MIDI, and rtpmidid on the box
shows that session as a sequencer port. spadweb then connects to that port and uses it both ways, SysEx included
(SysEx split over several sequencer events is joined again):

```
python3 firmware/spadweb.py                          # auto: USB when the unit is there, else a port named *SamplePad*
python3 firmware/spadweb.py --source seq:midimittr   # always that network port
```

With `auto`, spadweb looks again while it waits: if the unit leaves the box's USB and a matching network port is
there, it goes on over the network, and back to USB when the unit returns. The top bar says which: "Unit on USB" or
"Unit over network". The page and the voice stay on the iPad as usual, and "SamplePad Forge" works the same for a DAW.

Expect a little Wi-Fi latency. What it changes: the trainer scores lessons on the unit itself, and for a counted hit
(metronome on) the early or late shown on the page comes from the firmware's own count and surplus, so network jitter
does not move those, nor the replay of a lesson run. What it does move: the playhead's place on the page and the jam
coach (its feed and replays included), which go by when hits arrive at the box.

## Security

There is no login. Anyone who can reach the port can start lessons, change the tempo and the kit, read the
practice log and the jam feed, and clear the feed. Run it on a home network only, bind it to the LAN address (`--bind`), and do not forward the port to the
internet. It changes nothing on the card and nothing outside the unit's own settings.

## Tests

`firmware/test_spadweb.py` (a fake unit, no MIDI) and `firmware/test_spadweb_page.js` (the page in a browser):
[testing.md](testing.md#spadweb).
