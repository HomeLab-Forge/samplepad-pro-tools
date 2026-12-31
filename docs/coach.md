# The practice coach

`firmware/spadcoach.py` listens to the unit while you play and speaks short
tips into your headphones: "a little early, relax", "kick late", "locked in".
It needs firmware 0.6 or later (the hit stream), and 0.9 or later to follow a
training run.

## What it does

- Holds the unit's MIDI port (the ALSA rawmidi device of the first
  `amidi -l` port named "SamplePad Pro", or `-p hw:C,D`), switches the hit
  stream and events on, and in free mode the metronome. Ctrl-C (or SIGTERM)
  puts back what it switched.
- Each hit carries the unit's own timing against the metronome: the 16th it
  landed on and the surplus in ms ([firmware.md, 0.4A](firmware.md#04a)).
  The coach turns these into bars: a hit at count `c` with surplus `s` sits
  `c` 16ths after its bar's start, so the latest hit says where the bars fall,
  and the tempo (from `state` and the tempo event) says how long they are.
- At each bar's end it sums the bar: per pad, the mean timing error and its
  spread, the velocities (hi-hat, snare on 2 and 4, snare on an e or a), and
  in a training run the trainer's own score for the bar (`train state`, read
  once a bar: on time, early, late, wrong, expected; missed is the rest).
- The rules below pick at most one tip, then the coach waits `--every` bars
  (default 8 in gentle mode, 3 with `--firm`) before the next. A tip is only decided at a bar's end, never
  the same words twice in a row. A problem that keeps coming gets firmer
  words, and when a problem it spoke about has stayed away for two bars it
  says so ("good, kick on time now").
- Speech runs in its own thread: reading MIDI never waits for it. Only the
  newest tip waits to be spoken, and one not spoken within `--stale` seconds
  (default 3) is dropped.
- Four bars without a hit and it waits quietly for the next one.

Errors under half the unit's out-of-time window are not worth a word: 25 ms
at 60 BPM, 22 at 120, 13 at 200. The window itself is the unit's,
min(50 ms, 35 % of a 16th).

### Gentle (the default) and firm

The coach starts gentle, for players starting out or with limited fine motor
control, for whom tight timing and even force are hard and a voice repeating
the same correction only adds to the frustration. `--firm` brings back the
stricter coach described in the tables below.

| | Gentle (default) | `--firm` |
|---|---|---|
| Timing that counts | twice the unit's window | the unit's window |
| Rate | at most one line every 8 bars, AI every 16 | every 3 bars, AI every 8 |
| Repeats | never: each phrase at most once a session; a problem gets two soft phrases, then is left alone | never twice in a row; a lasting problem gets firmer words |
| Balance | at most two corrections, then only good news until something good is said | none |
| Quiet stretches | an encouraging word after 12 bars without one ("you're doing fine, keep going") | silence |
| Missed notes | never mentioned | "missing notes, keep the hi-hat going" |
| A good bar | most notes played and at most one wrong pad (training); the mean inside twice the ignore line (free) | as below |
| AI prompt | `GENTLE_PROMPT`: warm, one sentence of at most 12 words, prefers what went well, relaxed physical cues, never about misses, never rewords a recent tip | `TIP_PROMPT` |

The gentle phrases are `GENTLE_TIPS`, `GENTLE_PRAISE`, `GENTLE_STREAK`,
`GENTLE_NEWS` and `ENCOURAGE` in `spadcoach.py`. In either mode a model's
answer that shares most of its words with a recent tip is dropped.

### Modes

| `--mode` | What it follows |
|---|---|
| `auto` (default) | `training` while a run is going (`train state` mode `run`), else `free`; it switches when training starts or stops |
| `training` | The run on the unit: guided, wait, graduation or free. The trainer's score adds the wrong-pad, missed-note and lost-the-one tips, and graduation's tempo steps are announced |
| `free` | Free play to the metronome, which it switches on (and off again at the end) |

## Wiring the voice in

The SamplePad Pro mixes its **Aux In** (3.5 mm stereo jack on the back) into
its headphone and main outputs, with its own level (the stock Aux volume).
So the coach's voice reaches the drummer's headphones with no second pair:

1. A 3.5 mm stereo cable from the computer's audio output (a headphone jack,
   or a small USB audio adapter) into the unit's Aux In.
2. Turn the unit's Aux volume up until the voice is clear over the kit, and
   keep the computer's output well below clipping.
3. Point the coach at that output: `--target` is the PipeWire node name or
   id (`pw-cli ls Node` or `wpctl status` list them) for `pw-play`, or the
   ALSA device for `aplay` (`aplay -L`).

The cable carries only the voice; MIDI stays on USB.

## Running it

```sh
# see the tips, nothing spoken
python3 firmware/spadcoach.py --dry-run

# piper, played on a PipeWire sink, a log of every bar
python3 firmware/spadcoach.py --piper "python3 -m piper" --voice VOICE_MODEL \
    --data-dir VOICE_DIR --target SINK_NAME --log practice.jsonl

# any program that speaks: {text} is the tip, or it goes on stdin
python3 firmware/spadcoach.py --say 'espeak-ng {text}'
python3 firmware/spadcoach.py --say 'spd-say -w {text}' --every 4

# after the session
python3 firmware/spadcoach.py report practice.jsonl
```

Without `--say`, the coach uses piper when `--piper` and `--voice` are both
given (rendered to a temporary WAV, played with `pw-play`, or `aplay` with
`--player aplay`), and `spd-say` otherwise. As with every `spadctl.py`
command, no other program can hold the port, so switch off a DAW's
SamplePad controller first.

`report` prints the bars played, the tempo range, the best run of good
bars, each pad's hits, mean error and how many were early or late past the
window, the training totals, and how often each tip came.

## The tips

The phrases live in `TIPS`, `PRAISE`, `STREAK` and `NEWS` at the top of
`spadcoach.py`; edit them freely. In the order the rules try them:

| Rule | When | Says (first, then firmer) |
|---|---|---|
| news | graduation tempo step, lesson passed (said at the next bar, outside `--every`) | "tempo up, 65", "tempo down to 60, relax", "lesson passed, well done" |
| praise | a problem it spoke about gone for 2 bars | "better, right on the click now", "good, kick on time now", "right pads now, good" ... |
| lost | training: half the bar's notes wrong or missed | "lost the one? listen for four clicks and come back in on one", "stop, count one two three four with the click, then start on one", "simplify: just kick on one until it feels solid" |
| drift | 4 bars each earlier (or later) than the last, by more than 60 % of the window in all | "you're drifting ahead of the click" / "behind the click" |
| rushing | the last 3 bars on average and this bar early past the ignore line | "a little early, relax", "you're rushing, listen for the click on one", "rushing: play softer and let the click lead" |
| dragging | the same, late | "a little late, stay with the click", "you're dragging, push a little", "dragging: hit right on the click, not after it" |
| one pad | one pad (3 hits or more over 2 bars) off on its own | "kick late", "snare is early, wait for the click" |
| uneven | the mean fine but the spread wide (over 60 % of the window, 15 ms at least) | "keep it even, small steady motions" |
| wrong | training: 2 or more wrong pads in the bar | "wrong pads, watch the lights", "slow down and check the pads" |
| missed | training: a quarter of the notes missed (2 at least) | "missing notes, keep the hi-hat going" |
| hi-hat loud | the hi-hat 10 or more louder than the snare on 2 and 4 | "hi-hat softer, snare louder on two and four" |
| ghost loud | snare notes on an e or a louder than 60 and 70 % of the backbeat | "ghost notes softer, just a tap" |
| streak | 4, 8, 16, 32 good bars in a row | "locked in", "eight good bars, great" ... |

A good bar: in training, 80 % of its notes on time and none wrong or missed;
in free play, the mean inside the ignore line and 80 % of the hits in time.

## AI suggestions

With `--ai` the coach also asks a local LLM for a suggestion based on how you
play over time. The rule tips above stay as they are; the model adds one
sentence now and then ("Your off-beat hi-hats rush, play them lighter and let
them sit later.").

- Every `--ai-every` bars played (default 8), and once when you stop for 4
  seconds, it sums the last 8 bars and the session so far: per pad the mean
  timing, spread and trend; timing and velocity on the 1, the other beats,
  the e, & and a; the &s against the beats per pad; the backbeat, ghost notes
  and hi-hat; drift from bar to bar, rushing when loud, fills against the
  groove; whether a bad bar is followed by another; groove notes left out in
  some bars; the trainer's wrong and missed notes; every other note softer or
  off (one hand weaker); and, after two minutes, getting softer or less
  accurate. Those are numbers and short notes in a JSON object of about 1 KB,
  with the last three tips said. No hits and nothing else leave the machine.
- It goes to `--llm-url`, any server with an OpenAI-compatible
  `POST /v1/chat/completions` (`--llm-api openai`, the default:
  `reasoning_effort: none`, `temperature: 0`) or Ollama's `POST /api/chat`
  (`--llm-api ollama`, `think: false`). The prompt (`TIP_PROMPT` in
  `spadcoach.py`) asks for one spoken sentence of 15 words or fewer with one
  cue, or `NONE`.
- The request runs in its own thread and is given up after `--ai-timeout`
  seconds (default 20), so MIDI never waits for it. An answer that is empty,
  `NONE`, longer than 18 words or the same as a recent tip is dropped. A good
  one is said at a later bar's end when no rule tip is due (or during the
  pause); it takes a rule tip's place at most once every `--ai-every` bars,
  never the news, praise or "lost the one", and is dropped if not said within
  4 bars.
- With `--log`, each request (its summary) and answer is a line of its own
  (`"ai": "request"`, `"response"`, `"said"`).

```sh
python3 firmware/spadcoach.py --ai --llm-url http://127.0.0.1:11434 --llm-model MODEL \
    --piper "python3 -m piper" --voice VOICE_MODEL --target SINK_NAME --log practice.jsonl

# after the session: the numbers, then a 3 to 5 point practice plan (tempo, lesson names from lessons/)
python3 firmware/spadcoach.py report practice.jsonl --ai --llm-url http://127.0.0.1:11434 --llm-model MODEL
```

There is no default server: the coach talks to whatever `--llm-url` names.

## The log

`--log FILE` appends one JSON line per bar: the bar, the tempo, the window,
the hits, the mean and spread, per pad (`n`, `mean_ms`, `sd_ms`, `vel`,
`early`, `late`), the velocities, the trainer's score in training, the
streak, the tip said, if any (`tip_by: ai` for the model's), and the bar's
hits as `h`: `[loc, count, vel, surplus_ms, counted]` each.

## Tests

```sh
python3 firmware/test_spadcoach.py
```

A fake unit and clock play lesson 1's groove with chosen timing, velocity
and trainer scores, and check the tips: rushing, dragging, drifting, kick
late and the praise after, wrong pads, misses, lost the one, velocity
balance, the tempo step, the rate limit, no repeats, the escalation; the
bar clock; the speaker's queue (stale tips dropped, the newest kept, speech
on its own thread); the `--say` template; the log and the report; and that
the stream and metronome are put back. For the AI: the patterns from
synthetic bars (off-beats rushing, one hand weaker, fatigue, fills rushing,
drift, dropped notes, slow recovery), and a fake LLM server for both APIs:
the request, trimming, `NONE`, timeouts, repeats, the schedule, the pause
and `report --ai`.
