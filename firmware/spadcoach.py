"""A practice coach: listens to the SamplePad Pro's hit stream (firmware 0.6 or later) and speaks short tips.

    python3 spadcoach.py [--mode auto|training|free] [--every 3] [--dry-run] [--log FILE] [speech options]
    python3 spadcoach.py report FILE [--ai ...]
    python3 spadcoach.py --ai --llm-url URL --llm-model MODEL [--llm-api openai|ollama] [--ai-every 8] [...]

It holds the unit's MIDI port (the ALSA rawmidi device, as `spadctl.py test` does), turns the hit stream and
events on, and puts back what it changed when it stops (Ctrl-C). Each hit carries the unit's own timing against the
metronome (the 0.4A count and surplus); with a training run going, `train state` is read once a bar for its on
time, early, late, wrong and expected counts. At each bar's end the rules below pick at most one tip, at most one
every --every bars, never the same words twice in a row, and the speaker says it in a thread of its own so reading
MIDI never waits for speech. docs/coach.md has the wiring (a cable into the unit's Aux In) and the tip list.

AI (--ai, off by default): every --ai-every bars, and once when the drummer pauses, a small JSON summary of the
patterns (features(): timing by pad and by place in the beat, velocities, drift, fills, recovery, hands, fatigue)
goes to a local LLM (--llm-url, --llm-model, --llm-api openai|ollama) in a thread; its one-sentence suggestion is
said at a later bar's end, a rule tip giving way to it at most once every --ai-every bars. `report FILE --ai` asks
for a practice plan.

Speech: --say CMD runs CMD for each tip, the text in place of {text}, or on its stdin when CMD has no {text}.
Without --say: piper (--piper CMD, --voice MODEL, --data-dir DIR) into a temporary WAV, played with pw-play
(--target is a PipeWire node name or id) or aplay (--target an ALSA device); without piper, spd-say.
"""
import argparse, json, math, os, shlex, shutil, signal, subprocess, sys, tempfile, threading, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import spadctl as C

# --- what the pads are called ------------------------------------------------------------------------------------
# Locations (spadctl.LOCS) by the lessons' roles (docs/lessons.md): pad 6 is the kick pad, the Kick input the pedal.
# The hi-hat pedal (16) is left out of the timing, as the trainer leaves it out of the score.
NAMES = {1: 'crash', 2: 'ride', 3: 'tom one', 4: 'tom two', 5: 'floor tom', 6: 'kick', 7: 'snare', 8: 'pad eight',
         9: 'ext one', 10: 'ext one', 11: 'ext two', 12: 'kick', 13: 'hi-hat', 14: 'hi-hat', 15: 'hi-hat',
         17: 'splash'}
SNARE, HIHAT = 'snare', 'hi-hat'

# --- the tips ------------------------------------------------------------------------------------------------------
# One entry a problem: the phrases from gentle to firm. A problem seen again before it went away takes the next
# phrase (the last one repeats, alternating with the one before so that the same words never come twice in a row).
# {role} is the pad's name. Edit freely: the keys are what the rules below detect.
TIPS = {
    'lost':       ["lost the one? listen for four clicks and come back in on one",
                   "stop, count one two three four with the click, then start on one",
                   "simplify: just kick on one until it feels solid"],
    'drift_early': ["you're drifting ahead of the click",
                    "drifting ahead: let the click lead, you follow"],
    'drift_late': ["you're drifting behind the click",
                   "drifting behind: lean into the click"],
    'rushing':    ["a little early, relax",
                   "you're rushing, listen for the click on one",
                   "rushing: play softer and let the click lead"],
    'dragging':   ["a little late, stay with the click",
                   "you're dragging, push a little",
                   "dragging: hit right on the click, not after it"],
    'role_early': ["{role} early",
                   "{role} is early, wait for the click"],
    'role_late':  ["{role} late",
                   "{role} is late, hit it with the click"],
    'uneven':     ["keep it even, small steady motions",
                   "uneven: think of a clock, every note the same distance"],
    'wrong':      ["wrong pads, watch the lights",
                   "slow down and check the pads"],
    'missed':     ["missing notes, keep the hi-hat going",
                   "missing notes: keep it simple and keep going"],
    'hihat_loud': ["hi-hat softer, snare louder on two and four"],
    'ghost_loud': ["ghost notes softer, just a tap"],
}
# Said once a problem that was spoken about has stayed away for FIXED_BARS bars.
PRAISE = {
    'lost': "back on the one, good", 'drift_early': "steady with the click now", 'drift_late': "steady with the click now",
    'rushing': "better, right on the click now", 'dragging': "good, caught up with the click",
    'role_early': "good, {role} on time now", 'role_late': "good, {role} on time now",
    'uneven': "nice and even now", 'wrong': "right pads now, good", 'missed': "all the notes, nice",
    'hihat_loud': "nice balance", 'ghost_loud': "nice soft ghost notes",
}
STREAK = {4: "locked in", 8: "eight good bars, great", 16: "sixteen good bars, excellent", 32: "thirty two bars, superb"}
NEWS = {'tempo_up': "tempo up, {bpm}", 'tempo_down': "tempo down to {bpm}, relax", 'passed': "lesson passed, well done"}
FIXED_BARS = 2

# --- gentle mode (the command line's default; --firm for the tables above) -------------------------------------------
# For players for whom tight timing and even force are hard. Twice the unit's timing window before anything counts;
# no nagging: a phrase is said at most once a session, a problem gets its own few phrases and is then left alone,
# at most MAX_TIPS_IN_A_ROW corrections before something encouraging, and an encouraging word when all is quiet.
# Missed notes are never mentioned.
GENTLE_TIPS = {
    'lost':        ["take a breath, and come back in on one when you're ready",
                    "no hurry, just listen to the click for a bar"],
    'drift_early': ["drifting a little ahead, let the click lead",
                    "ease off a touch, the click will wait for you"],
    'drift_late':  ["drifting a little behind, that's fine, catch the next one",
                    "lean in a little toward the click"],
    'rushing':     ["a touch early, relax your shoulders",
                    "slow breath, let the click come to you"],
    'dragging':    ["a touch late, that's fine, stay with the click",
                    "small light strokes, right on the click"],
    'role_early':  ["{role} a touch early, no worries",
                    "let the {role} wait for the click"],
    'role_late':   ["{role} a touch late, no worries",
                    "{role} a little sooner, nice and easy"],
    'uneven':      ["small relaxed strokes, let the stick bounce",
                    "loose grip, let the stick do the work"],
    'wrong':       ["watch the lights, there's no rush"],
    'hihat_loud':  ["hi-hat a little softer"],
    'ghost_loud':  ["ghost notes, just a tap"],
}
GENTLE_PRAISE = {
    'lost': ["back on the one, lovely", "there it is, nice"],
    'drift_early': ["steady with the click now, nice", "right with the click, good"],
    'drift_late': ["steady with the click now, nice", "right with the click, good"],
    'rushing': ["better, right on the click", "nice, sitting with the click now"],
    'dragging': ["good, right with the click", "nice, caught up"],
    'role_early': ["{role} on time now, nice", "good {role}"],
    'role_late': ["{role} on time now, nice", "good {role}"],
    'uneven': ["nice and even now", "lovely even strokes"],
    'wrong': ["right pads, good"], 'hihat_loud': ["nice balance"], 'ghost_loud': ["nice soft ghost notes"],
}
GENTLE_STREAK = {2: "two good bars, nice", 4: "four good bars, well done", 8: "eight in a row, lovely",
                 16: "sixteen bars, really steady", 32: "thirty two bars, brilliant"}
GENTLE_NEWS = {'tempo_up': "tempo up to {bpm}, nice work", 'tempo_down': "a bit slower now, {bpm}, take it easy",
               'passed': "lesson passed, really well done"}
ENCOURAGE = ["you're doing fine, keep going", "nice, stay relaxed", "good, keep the shoulders loose",
             "that's it, just enjoy it", "steady, nice work", "lovely, keep breathing", "good playing, take your time",
             "you're getting there", "nice and easy, that's the way", "good, one bar at a time",
             "well done for sticking with it", "relaxed hands, sounding good"]
GENTLE_EVERY, GENTLE_AI_EVERY, GENTLE_SCALE, QUIET_BARS, MAX_TIPS_IN_A_ROW = 8, 16, 2.0, 12, 2


# --- thresholds ----------------------------------------------------------------------------------------------------

def tolerance(bpm):
    """The unit's out-of-time limit (0.4A): min(50 ms, 35 % of a 16th), in ms."""
    bpm = max(30, bpm or 120)
    return min(50, (35 * 150 + bpm // 2) // bpm)


def ignore_ms(bpm):
    """Errors under this are not worth a word: half the unit's window (25 ms at 60 BPM, 22 at 120, 13 at 200)."""
    return tolerance(bpm) / 2


def mean(xs): return sum(xs) / len(xs) if xs else 0.0


def sd(xs):
    if len(xs) < 2:
        return 0.0
    m = mean(xs)
    return math.sqrt(sum((x - m) ** 2 for x in xs) / (len(xs) - 1))


# --- one bar ---------------------------------------------------------------------------------------------------------

def bar_stats(index, hits, tempo, beats, train=None):
    """A bar's summary (what --log writes): hits [{'loc', 'vel', 'count', 'surplus_ms', 'counted', ...}]."""
    timed = [h for h in hits if h['counted'] and h['loc'] in NAMES]
    roles = {}
    for h in hits:
        if h['loc'] in NAMES:
            roles.setdefault(NAMES[h['loc']], []).append(h)
    s = {'bar': index, 'tempo': tempo, 'beats': beats, 'tol_ms': tolerance(tempo), 'hits': len(hits),
         'timed': len(timed), 'mean_ms': round(mean([h['surplus_ms'] for h in timed]), 1),
         'sd_ms': round(sd([h['surplus_ms'] for h in timed]), 1),
         'in_time': sum(1 for h in timed if not h['out_of_time']),
         'roles': {}, 'surplus': [h['surplus_ms'] for h in timed]}
    for r, hs in sorted(roles.items()):
        t = [h['surplus_ms'] for h in hs if h['counted']]
        s['roles'][r] = {'n': len(hs), 'timed': len(t), 'mean_ms': round(mean(t), 1), 'sd_ms': round(sd(t), 1),
                         'vel': round(mean([h['vel'] for h in hs]), 1),
                         'early': sum(1 for x in t if x < -tolerance(tempo)),
                         'late': sum(1 for x in t if x > tolerance(tempo))}
    # velocity balance: the snare on 2 and 4 (count beat x 4 + 16th), the snare on an e or a (ghost notes), the hi-hat
    sn = [h for h in hits if NAMES.get(h['loc']) == SNARE and h['counted']]
    s['backbeat_vel'] = round(mean([h['vel'] for h in sn if h['count'] % 4 == 0 and h['count'] // 4 % 2 == 1]), 1)
    s['backbeat_n'] = sum(1 for h in sn if h['count'] % 4 == 0 and h['count'] // 4 % 2 == 1)
    ghosts = [h['vel'] for h in sn if h['count'] % 2 == 1]
    s['ghost_vel'], s['ghost_n'] = round(mean(ghosts), 1), len(ghosts)
    hh = [h['vel'] for h in hits if NAMES.get(h['loc']) == HIHAT]
    s['hihat_vel'], s['hihat_n'] = round(mean(hh), 1), len(hh)
    if train:
        s['train'] = train
    return s


def train_diff(before, after):
    """The bar(s) the trainer scored between two `train state` reads: on time, early, late, wrong, expected, missed."""
    d = {k: after['total_' + k] - before['total_' + k] for k in ('bars_done', 'on_time', 'early', 'late', 'wrong', 'expected')}
    if d['bars_done'] <= 0 or min(d.values()) < 0:       # no bar scored yet (count-in), or the run restarted
        return None
    d['missed'] = max(0, d['expected'] - d['on_time'] - d['early'] - d['late'])
    return d


def good_bar(s, gentle=False):
    """In time, even, and (training) the right pads with no misses. Gentle: most notes on time is good enough."""
    t = s.get('train')
    if gentle:
        if t:
            return t['expected'] > 0 and t['on_time'] + t['early'] + t['late'] >= 0.6 * t['expected'] and t['wrong'] <= 1
        return s['timed'] >= 2 and abs(s['mean_ms']) <= GENTLE_SCALE * ignore_ms(s['tempo'])
    if t:
        return t['expected'] > 0 and t['on_time'] >= 0.8 * t['expected'] and t['wrong'] == 0 and t['missed'] == 0
    return s['timed'] >= 2 and abs(s['mean_ms']) <= ignore_ms(s['tempo']) and s['in_time'] >= 0.8 * s['timed']


# --- the rules -------------------------------------------------------------------------------------------------------

class Coach:
    """Bar summaries in, at most one tip out. No clock of its own: bars are counted."""

    def __init__(self, every=3, window=3, gentle=False):
        self.every, self.window, self.gentle = every, window, gentle
        self.scale = GENTLE_SCALE if gentle else 1.0
        self.tips, self.news = (GENTLE_TIPS, GENTLE_NEWS) if gentle else (TIPS, NEWS)
        self.streaks = GENTLE_STREAK if gentle else STREAK
        self.ever = set()                 # gentle: every text said this session (never said again)
        self.row = 0                      # gentle: corrections since the last encouraging word
        self.bars = []                    # the summaries of bars with hits (or with a trainer's score)
        self.last_text = None
        self.last_bar = -10 ** 9          # the bar the last tip (not news) was spoken at
        self.level = {}                   # problem -> times spoken while it lasted
        self.spoken = {}                  # problem -> (its role, the bar it was last seen) for praise when it is gone
        self.streak = self.best = self.praised = 0   # praised: the last streak milestone said

    def detect(self, bars):
        """The problems in the latest bars, most important first: [(key, role)]."""
        if not bars:
            return []
        cur, out = bars[-1], []
        tempo = cur['tempo']
        ign, tol = self.scale * ignore_ms(tempo), self.scale * tolerance(tempo)
        t = cur.get('train')
        if t and t['expected'] and (t['wrong'] + t['missed']) >= 0.5 * t['expected']:
            out.append(('lost', None))
        timed = [b for b in bars[-self.window:] if b['timed'] >= 2]
        means = [b['mean_ms'] for b in timed]
        last4 = [b['mean_ms'] for b in bars[-4:] if b['timed'] >= 2]
        if len(last4) == 4 and abs(last4[-1]) > ign and abs(last4[-1] - last4[0]) > 0.6 * tol:
            if all(a > b for a, b in zip(last4, last4[1:])):
                out.append(('drift_early', None))
            elif all(a < b for a, b in zip(last4, last4[1:])):
                out.append(('drift_late', None))
        if len(means) >= 2 and cur['timed'] >= 2:
            avg = mean(means)
            if avg < -ign and cur['mean_ms'] < -ign:
                out.append(('rushing', None))
            elif avg > ign and cur['mean_ms'] > ign:
                out.append(('dragging', None))
        # one pad off on its own, over the last two bars
        two = bars[-2:]
        pool = {}
        for b in two:
            for r, rs in b['roles'].items():
                if rs['timed']:
                    p = pool.setdefault(r, [0, 0.0])
                    p[0] += rs['timed']
                    p[1] += rs['mean_ms'] * rs['timed']
        allv = [x for b in two for x in b['surplus']]
        worst = None
        for r, (n, tot) in pool.items():
            m = tot / n
            on = sum(n2 for r2, (n2, _) in pool.items() if r2 != r)
            om = sum(t2 for r2, (_, t2) in pool.items() if r2 != r) / on if on else 0.0
            if n >= 3 and abs(m) > ign and abs(m - om) > 0.6 * ign and (worst is None or abs(m) > abs(worst[1])):
                worst = (r, m)
        if worst:
            out.append(('role_early' if worst[1] < 0 else 'role_late', worst[0]))
        if len(allv) >= 6 and sd(allv) > max(0.6 * tol, 15 * self.scale) and abs(mean(allv)) <= ign:
            out.append(('uneven', None))
        if t and t['wrong'] >= 2:
            out.append(('wrong', None))
        if t and t['expected'] and t['missed'] >= max(2, 0.25 * t['expected']):
            out.append(('missed', None))
        if cur['hihat_n'] >= 2 and cur['backbeat_n'] >= 1 and cur['hihat_vel'] > cur['backbeat_vel'] + 10:
            out.append(('hihat_loud', None))
        if cur['ghost_n'] >= 1 and cur['ghost_vel'] > max(60, 0.7 * (cur['backbeat_vel'] or 127)):
            out.append(('ghost_loud', None))
        return [(k, r) for k, r in out if k in self.tips]

    def phrase(self, key, role):
        """The words for a problem at its level: the phrases in turn, then the last two alternating."""
        if self.gentle:                     # the first phrase not said yet, else nothing
            return self.fresh(p.format(role=role or '') for p in self.tips[key])
        ps, n = TIPS[key], self.level.get(key, 0)
        i = n if n < len(ps) else len(ps) - 1 - (n - len(ps) + 1) % 2 * (len(ps) > 1)
        return ps[i].format(role=role or '')

    def restart(self):
        """A new run of bars (after the unit came back): bar numbers start again; what was said is remembered."""
        self.bars, self.level, self.spoken = [], {}, {}
        self.last_bar, self.streak, self.praised = -10 ** 9, 0, 0

    def fresh(self, texts):
        """The first text not said this session, or None."""
        return next((t for t in texts if norm(t) not in self.ever), None)

    def praise_text(self, key, role):
        if self.gentle:
            return self.fresh(p.format(role=role or '') for p in GENTLE_PRAISE[key])
        return PRAISE[key].format(role=role or '')

    def bar(self, s):
        """A finished bar's summary -> a tip ('text', 'key') or None. Empty bars (no hits, no score) are skipped."""
        news = s.pop('news', None)
        if s['hits'] == 0 and not s.get('train'):
            self.streak = self.praised = 0
            return self._say(news, 'news', s['bar'], 'news') if news else None
        self.bars = (self.bars + [s])[-8:]
        problems = self.detect(self.bars)
        seen = {k for k, _ in problems}
        for k, _ in problems:
            if k in self.spoken:
                self.spoken[k] = (self.spoken[k][0], s['bar'])
        for k in list(self.level):          # a problem gone is a fresh start next time
            if k not in seen:
                del self.level[k]
        self.streak = self.streak + 1 if good_bar(s, self.gentle) and not problems else 0
        if not self.streak:
            self.praised = 0
        self.best = max(self.best, self.streak)
        if news:
            return self._say(news, 'news', s['bar'], 'news')
        if s['bar'] - self.last_bar < self.every:
            return None
        cands = []
        for k, (role, seen_at) in sorted(self.spoken.items(), key=lambda x: x[1][1]):
            if k not in seen and s['bar'] - seen_at >= FIXED_BARS:
                cands.append(('praise', k, role, self.praise_text(k, role)))
        for k, role in problems:
            if k in self.spoken and self.spoken[k][0] != role:
                self.level.pop(k, None)      # another pad with the same trouble: start gentle again
            cands.append(('tip', k, role, self.phrase(k, role)))
        due = [m for m in sorted(self.streaks) if self.praised < m <= self.streak]
        if due:                              # a milestone passed inside the rate limit is said at the next chance
            cands.append(('streak', due[-1], None, self.streaks[due[-1]]))
        if self.gentle:
            if self.row >= MAX_TIPS_IN_A_ROW:     # enough corrections: only good news until something good is said
                cands = [c for c in cands if c[0] != 'tip']
            if s['bar'] - self.last_bar >= QUIET_BARS:
                cands.append(('encourage', None, None, self.fresh(ENCOURAGE)))
        for kind, k, role, text in cands:
            if not text or text == self.last_text or (self.gentle and norm(text) in self.ever):
                if kind == 'praise' and not text:
                    del self.spoken[k]           # gentle: nothing new left to say about it
                continue
            if kind == 'praise':
                del self.spoken[k]
            elif kind == 'streak':
                self.praised = k
            elif kind == 'tip':
                self.level[k] = self.level.get(k, 0) + 1
                self.spoken[k] = (role, s['bar'])
            self.last_bar = s['bar']
            return self._say(text, k, s['bar'], kind)
        return None

    def _say(self, text, key, bar, kind='tip'):
        self.last_text = text
        self.ever.add(norm(text))
        self.row = self.row + 1 if kind in ('tip', 'ai') else 0
        return {'text': text, 'key': key, 'bar': bar, 'kind': kind}


# --- the bar clock ---------------------------------------------------------------------------------------------------

class BarClock:
    """Bars from the hits: a counted hit at time t, count c, surplus s sits on the grid point t - s, which is c 16ths
    after its bar's start. The latest hit sets where bar starts fall; the tempo and the beats a bar set their length."""

    def __init__(self, tempo=120, beats=4):
        self.tempo, self.beats = tempo, beats
        self.anchor = None                # (time of a bar start, its index)

    @property
    def bar_s(self): return self.beats * 60.0 / self.tempo

    def index(self, t):
        """The bar index a time falls in, or None before the first counted hit."""
        if self.anchor is None:
            return None
        return self.anchor[1] + math.floor((t - self.anchor[0]) / self.bar_s)

    def start(self, k): return self.anchor[0] + (k - self.anchor[1]) * self.bar_s

    def hit(self, h, t):
        """-> the bar index of this hit (None for a hit the metronome did not time, before the first timed one)."""
        if not h['counted']:
            return self.index(t)
        grid = t - h['surplus_ms'] / 1000.0
        start = grid - h['count'] * self.bar_s / (4 * self.beats)
        if self.anchor is None:
            self.anchor = (start, 0)
        k = self.anchor[1] + round((start - self.anchor[0]) / self.bar_s)
        self.anchor = (start, k)
        return k

    def retime(self, t, tempo=None, beats=None):
        """A new tempo or bar: the current bar keeps its start, the next ones follow the new length."""
        k = self.index(t)
        start = self.start(k) if k is not None else None
        self.tempo, self.beats = tempo or self.tempo, beats or self.beats
        if k is not None:
            self.anchor = (start, k)

    def reset(self): self.anchor = None


# --- speech -----------------------------------------------------------------------------------------------------------

class Speaker:
    """A queue and a thread: say() never waits. A tip older than `stale` s when its turn comes is dropped, and only
    the newest waiting tip is kept (a newer one replaces it)."""

    def __init__(self, speak, stale=3.0, clock=time.monotonic, start=True):
        self.speak, self.stale, self.clock = speak, stale, clock
        self.cv, self.pending, self.alive, self.said, self.dropped = threading.Condition(), None, True, [], []
        self.busy = False
        self.t = threading.Thread(target=self._run, daemon=True)
        if start:
            self.t.start()

    def say(self, text):
        with self.cv:
            if self.pending:
                self.dropped.append(self.pending[0])
            self.pending = (text, self.clock())
            self.cv.notify()

    def step(self):
        """Take the waiting tip and speak it (or drop it as stale). -> what was said, or None. The thread calls this."""
        with self.cv:
            if not self.pending:
                return None
            text, at = self.pending
            self.pending = None
            if self.clock() - at > self.stale:
                self.dropped.append(text)
                return None
            self.busy = True
        try:
            self.speak(text)
        except Exception as e:           # speech is best effort: say why once a tip, keep coaching
            print('speech failed: %s' % e, file=sys.stderr)
        finally:
            with self.cv:
                self.busy = False
        self.said.append(text)
        return text

    def _run(self):
        while True:
            with self.cv:
                while self.alive and not self.pending:
                    self.cv.wait(0.2)
                if not self.alive:
                    return
            self.step()

    def close(self, wait=5.0):
        end = time.monotonic() + wait
        while (self.pending or self.busy) and time.monotonic() < end and self.t.is_alive():
            time.sleep(0.05)
        with self.cv:
            self.alive = False
            self.cv.notify()


def run_cmd(argv, text=None):
    p = subprocess.run(argv, input=text, text=True, capture_output=True, timeout=30)
    if p.returncode:
        raise RuntimeError('%s exited %d: %s' % (argv[0], p.returncode, (p.stderr or '').strip()[:200]))


def template_speaker(cmd):
    """--say CMD: {text} in an argument is replaced by the tip; without {text} the tip goes on stdin."""
    argv = shlex.split(cmd)
    if any('{text}' in a for a in argv):
        return lambda text: run_cmd([a.replace('{text}', text) for a in argv])
    return lambda text: run_cmd(argv, text + '\n')


def player(target=None, which=None):
    """The argv that plays a WAV: pw-play [--target T] or aplay [-D T]."""
    which = which or ('pw-play' if shutil.which('pw-play') else 'aplay' if shutil.which('aplay') else None)
    if which == 'pw-play':
        return ['pw-play'] + (['--target', target] if target else [])
    if which == 'aplay':
        return ['aplay', '-q'] + (['-D', target] if target else [])
    return None


def piper_speaker(piper, voice, data_dir=None, target=None, which=None):
    """piper renders the tip to a temporary WAV (text on stdin), the player plays it."""
    play = player(target, which)
    if not play:
        raise RuntimeError('no pw-play or aplay to play piper\'s WAV')
    base = shlex.split(piper) + ['-m', voice] + (['--data-dir', data_dir] if data_dir else [])

    def speak(text):
        fd, wav = tempfile.mkstemp(suffix='.wav', prefix='spadcoach-')
        os.close(fd)
        try:
            run_cmd(base + ['-f', wav], text + '\n')
            run_cmd(play + [wav])
        finally:
            os.unlink(wav)
    return speak


def default_speaker(a):
    """--say, else piper (with --piper and --voice), else spd-say, else an error."""
    if a.say:
        return template_speaker(a.say), 'command: ' + a.say
    if a.piper and a.voice:
        return piper_speaker(a.piper, a.voice, a.data_dir, a.target, a.player), 'piper, played by %s' % ' '.join(player(a.target, a.player) or ['?'])
    if shutil.which('spd-say'):
        return (lambda text: run_cmd(['spd-say', '-w', text])), 'spd-say'
    raise C.SpadError('no speech: give --say CMD, or --piper CMD and --voice MODEL, or install spd-say (or use --dry-run)')


# --- patterns ------------------------------------------------------------------------------------------------------------
# A bar record (what finish() logs) carries its hits as 'h': [loc, count, vel, surplus_ms, counted]. features() reads
# only those records, so the live coach and `report --ai` see the same numbers.

TOMS = {'tom one', 'tom two', 'floor tom'}


def pos_name(c):
    """A 16th count's place: '1' (the bar's first beat), 'beat' (the other beats), 'e', '&' or 'a'."""
    return '1' if c == 0 else ('beat', 'e', '&', 'a')[c % 4]


def slope(xs, ys):
    """The least-squares slope of ys over xs (0 with fewer than 3 points or no spread)."""
    if len(xs) < 3:
        return 0.0
    mx, my = mean(xs), mean(ys)
    den = sum((x - mx) ** 2 for x in xs)
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / den if den else 0.0


def corr(xs, ys):
    if len(xs) < 3 or sd(xs) == 0 or sd(ys) == 0:
        return 0.0
    mx, my = mean(xs), mean(ys)
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / ((len(xs) - 1) * sd(xs) * sd(ys))


def bar_hits(b):
    return [{'loc': h[0], 'count': h[1], 'vel': h[2], 'ms': h[3], 'counted': bool(h[4]), 'role': NAMES.get(h[0]),
             'bar': b['bar'], 'beats': b.get('beats', 4)} for h in b.get('h', [])]


def is_fill(hs):
    toms = sum(1 for h in hs if h['role'] in TOMS)
    return toms >= 3 or (toms >= 2 and toms >= 0.3 * len(hs))


def bad_bar(b):
    t = b.get('train')
    if t and t['expected']:
        return t['wrong'] + t['missed'] >= 0.3 * t['expected'] or t['on_time'] < 0.6 * t['expected']
    return b['timed'] >= 2 and b['in_time'] < 0.6 * b['timed']


def r0(x): return int(round(x))


def features(bars, window=8):
    """The patterns in the last `window` bars with hits (all of them with window=None): a dict of small numbers and
    'notes', the findings in words ({key: detail}). Pure: bar records in, nothing else read."""
    played = [b for b in bars if b.get('hits')]
    if window:
        played = played[-window:]
    if not played:
        return {'bars': 0, 'notes': {}}
    cur = played[-1]
    tempo, beats = cur['tempo'], cur.get('beats', 4)
    tol, ign = tolerance(tempo), ignore_ms(tempo)
    per = [(b, bar_hits(b)) for b in played]
    rows = [h for _, hs in per for h in hs]
    timed = [h for h in rows if h['counted'] and h['role']]
    ms = [h['ms'] for h in timed]
    notes = {}
    f = {'bars': len(played), 'tempo': tempo, 'beats': beats, 'tol_ms': tol, 'hits': len(rows),
         'mean_ms': r0(mean(ms)), 'sd_ms': r0(sd(ms)),
         'in_time_pct': r0(100.0 * sum(1 for x in ms if abs(x) <= tol) / len(ms)) if ms else None}

    # per pad: timing, spread, trend (ms a bar), velocity
    f['roles'] = {}
    for r in sorted({h['role'] for h in rows if h['role']}):
        hs = [h for h in rows if h['role'] == r]
        t = [h for h in hs if h['counted']]
        f['roles'][r] = {'n': len(hs), 'mean_ms': r0(mean([h['ms'] for h in t])), 'sd_ms': r0(sd([h['ms'] for h in t])),
                         'trend': round(slope([h['bar'] for h in t], [h['ms'] for h in t]), 1),
                         'vel': r0(mean([h['vel'] for h in hs]))}
        m = mean([h['ms'] for h in t])
        if len(t) >= 6 and abs(m) > ign and abs(m - f['mean_ms']) > 0.5 * ign:
            notes['%s_%s' % (r.replace(' ', '_'), 'early' if m < 0 else 'late')] = '%s %s by %d ms on average' % (
                r, 'early' if m < 0 else 'late', abs(r0(m)))

    # by place in the beat: the 1, the other beats, e, &, a
    f['pos'] = {}
    for p in ('1', 'beat', 'e', '&', 'a'):
        hs = [h for h in timed if pos_name(h['count']) == p]
        if len(hs) >= 3:
            f['pos'][p] = {'n': len(hs), 'mean_ms': r0(mean([h['ms'] for h in hs])), 'vel': r0(mean([h['vel'] for h in hs]))}
    one = f['pos'].get('1')
    if one and abs(one['mean_ms']) > ign and abs(one['mean_ms'] - f['mean_ms']) > 0.5 * ign:
        notes['one_' + ('early' if one['mean_ms'] < 0 else 'late')] = 'the 1 of the bar comes %s' % (
            'early' if one['mean_ms'] < 0 else 'late')
    for r in f['roles']:                   # 8th off-beats against the beats, per pad (the hi-hat rushing its &s)
        on = [h['ms'] for h in timed if h['role'] == r and h['count'] % 4 == 0]
        off = [h['ms'] for h in timed if h['role'] == r and h['count'] % 4 == 2]
        if len(on) >= 4 and len(off) >= 4:
            d = mean(off) - mean(on)
            if abs(d) > 0.6 * ign and abs(mean(off)) > 0.5 * ign:
                notes['%s_offbeats_%s' % (r.replace(' ', '_'), 'early' if d < 0 else 'late')] = \
                    '%s on the &s %d ms %s than on the beats' % (r, abs(r0(d)), 'earlier' if d < 0 else 'later')

    # velocity: the backbeat (snare on 2 and 4), ghost notes (snare on an e or a), the hi-hat
    sn = [h for h in rows if h['role'] == SNARE and h['counted']]
    bb = [h['vel'] for h in sn if h['count'] % 4 == 0 and h['count'] // 4 % 2 == 1]
    gh = [h['vel'] for h in sn if h['count'] % 2 == 1]
    hh = [h['vel'] for h in rows if h['role'] == HIHAT]
    f['vel'] = {k: r0(mean(v)) for k, v in (('backbeat', bb), ('ghost', gh), ('hihat', hh)) if v}
    if len(bb) >= 2 and len(hh) >= 4 and mean(hh) > mean(bb) + 10:
        notes['hihat_over_backbeat'] = 'hi-hat louder than the snare on 2 and 4'
    if len(gh) >= 2 and mean(gh) > max(60, 0.7 * (mean(bb) if bb else 127)):
        notes['ghosts_loud'] = 'ghost notes nearly as loud as the backbeat'

    # hands: a pad played on every 16th (or every 8th) - every other note differs: one hand weaker
    for r in f['roles']:
        seq = sorted(((h['bar'] * h['beats'] * 4 + h['count'], h) for h in timed if h['role'] == r), key=lambda t: t[0])
        if len(seq) < 8:
            continue
        gaps = [b[0] - a[0] for a, b in zip(seq, seq[1:])]
        g = max((1, 2), key=gaps.count)
        if gaps.count(g) < 0.7 * len(gaps):
            continue
        a = [h for p, h in seq if (p // g) % 2 == 0]
        b = [h for p, h in seq if (p // g) % 2 == 1]
        dv = mean([h['vel'] for h in a]) - mean([h['vel'] for h in b])
        dt = mean([h['ms'] for h in a]) - mean([h['ms'] for h in b])
        f.setdefault('hands', {})[r] = {'grid': '16th' if g == 1 else '8th', 'vel_diff': r0(dv), 'ms_diff': r0(dt)}
        if abs(dv) >= 12 or (g == 1 and abs(dt) > 0.8 * ign):
            notes['%s_uneven_hands' % r.replace(' ', '_')] = '%s %ss: every other note %s (one hand weaker?)' % (
                r, '16th' if g == 1 else '8th', '%d softer' % abs(r0(dv)) if abs(dv) >= 12 else '%d ms off' % abs(r0(dt)))

    # tempo stability: bar to bar, drift, loud passages, fills
    means = [(b['bar'], b['mean_ms'], mean([h['vel'] for h in hs])) for b, hs in per if b['timed'] >= 2]
    if len(means) >= 3:
        s = slope([m[0] for m in means], [m[1] for m in means])
        f['drift_ms_bar'] = round(s, 1)
        f['bar_sd_ms'] = r0(sd([m[1] for m in means]))
        if abs(s) * (means[-1][0] - means[0][0]) > 0.6 * tol and abs(means[-1][1]) > ign:
            notes['drifting_' + ('early' if s < 0 else 'late')] = 'each bar a little %s than the one before' % (
                'earlier' if s < 0 else 'later')
        elif f['bar_sd_ms'] > 0.5 * tol:
            notes['unsteady'] = 'timing jumps around from bar to bar'
        c = corr([m[2] for m in means], [m[1] for m in means])
        if c < -0.6 and sd([m[2] for m in means]) >= 8:
            notes['rushes_when_loud'] = 'speeds up when playing louder'
    fills = [h['ms'] for b, hs in per if is_fill(hs) for h in hs if h['counted']]
    groove = [h['ms'] for b, hs in per if not is_fill(hs) for h in hs if h['counted']]
    if fills and len(groove) >= 8:
        f['fill_ms'], f['groove_ms'] = r0(mean(fills)), r0(mean(groove))
        if abs(mean(fills) - mean(groove)) > ign:
            notes['fills_' + ('rush' if mean(fills) < mean(groove) else 'drag')] = 'fills %s (%d ms off the groove)' % (
                'rush' if mean(fills) < mean(groove) else 'drag', abs(r0(mean(fills) - mean(groove))))

    # recovery after a bad bar
    bad = [bad_bar(b) for b in played]
    if sum(bad[:-1]) >= 2:
        after = [bad[i + 1] for i in range(len(bad) - 1) if bad[i]]
        f['bad_bars'], f['bad_after_bad'] = sum(bad), round(sum(after) / len(after), 2)
        if f['bad_after_bad'] >= 0.5:
            notes['slow_recovery'] = 'after a bad bar the next one stays off'

    # notes the groove has most bars but drops in some (fills left out), and the trainer's misses
    groove_bars = [hs for b, hs in per if not is_fill(hs)]
    if len(groove_bars) >= 4:
        slots = {}
        for hs in groove_bars:
            for k in {(h['role'], h['count']) for h in hs if h['counted'] and h['role'] not in TOMS}:
                slots[k] = slots.get(k, 0) + 1
        drop = sorted(k for k, n in slots.items() if 0.4 <= n / len(groove_bars) < 0.85)
        if drop:
            f['dropped'] = ['%s on %s' % (r, C.count_name(c)) for r, c in drop[:4]]
            notes['drops_notes'] = 'sometimes leaves out ' + ', '.join(f['dropped'])
    tr = [b['train'] for b in played if b.get('train')]
    if tr:
        f['train'] = {k: sum(t[k] for t in tr) for k in ('expected', 'on_time', 'early', 'late', 'wrong', 'missed')}
        if f['train']['wrong'] >= 3:
            notes['wrong_pads'] = 'hits wrong pads'
        if f['train']['missed'] >= max(3, 0.15 * f['train']['expected']):
            notes['misses'] = 'misses notes of the lesson'
    f['notes'] = notes
    return f


def fatigue(bars):
    """The whole session, first third against last third: velocity and timing. -> dict (empty when too short)."""
    played = [b for b in bars if b.get('hits') and b['timed'] >= 2 and 't' in b]
    if len(played) < 12 or played[-1]['t'] - played[0]['t'] < 120:
        return {}
    n = len(played) // 3
    def part(bs):
        hs = [h for b in bs for h in bar_hits(b)]
        t = [abs(h['ms']) for h in hs if h['counted']]
        return mean([h['vel'] for h in hs]), mean(t)
    (v0, e0), (v1, e1) = part(played[:n]), part(played[-n:])
    out = {'minutes': round((played[-1]['t'] - played[0]['t']) / 60, 1), 'vel_change': r0(v1 - v0),
           'abs_ms_change': r0(e1 - e0)}
    tol = tolerance(played[-1]['tempo'])
    if v1 - v0 <= -8 or (e1 - e0 >= 0.4 * tol and e1 - e0 >= 8):
        out['note'] = 'getting %s as the session goes on' % ('softer' if v1 - v0 <= -8 else 'less accurate')
    return out


def summary(bars, window=8, recent=(), lessons=None):
    """The small JSON-ready dict the AI gets: the window's features, the session's, the tips said lately."""
    f = features(bars, window)
    whole = features(bars, None) if window else f
    out = {'player': 'beginner', 'window': f, 'session': {'bars': whole['bars'], 'mean_ms': whole.get('mean_ms'),
           'in_time_pct': whole.get('in_time_pct'), 'notes': whole['notes']}}
    fat = fatigue(bars)
    if fat:
        out['session']['fatigue'] = fat
    if recent:
        out['recent_tips'] = list(recent)[-8:]
    if lessons:
        out['lessons'] = lessons
    return out


# --- the AI ----------------------------------------------------------------------------------------------------------------
# A local LLM behind an OpenAI-compatible /v1/chat/completions (or Ollama's /api/chat). It gets summary(), never raw
# hits, and answers one sentence; the rules above keep giving the instant tips.

TIP_PROMPT = (
    "You are a patient drum teacher coaching a beginner through headphones while they play to a click. "
    "You get a JSON summary of their last bars: timing in ms (negative = early, positive = late, within tol_ms is on "
    "time), velocities 1-127, and 'notes' naming the patterns found; 'session' is the whole practice so far. "
    "Pick the ONE thing that helps most right now: the notes first, then the 1, timing before loudness. "
    "Answer with ONE spoken sentence of at most 15 words with one concrete physical or listening cue, "
    "for example: Your off-beat hi-hats rush, play them lighter and let them sit later. "
    "No greetings, no lists, no quotes, no numbers unless they help, and do not repeat recent_tips. "
    "If there is nothing worth saying, answer exactly NONE.")
GENTLE_PROMPT = (
    "You are a warm, patient drum teacher speaking through headphones to an adult beginner with limited fine motor "
    "control: holding the sticks, even force and tight timing are hard for them, and they get frustrated easily. "
    "You get a JSON summary of their last bars: timing in ms (negative = early, positive = late, within tol_ms is on "
    "time), velocities 1-127, 'notes' naming the patterns found, 'session' the whole practice so far, and "
    "recent_tips, what was said lately. Answer with ONE spoken sentence of at most 12 words. Prefer naming something "
    "that went well; correct only when one thing clearly stands out, and then with a relaxed physical cue such as a "
    "loose grip, small strokes, breathing, or letting the stick bounce. Never mention missed or wrong notes, never "
    "sound disappointed, and never repeat or reword recent_tips. No greetings, lists, quotes or numbers. "
    "If nothing would help, answer exactly NONE.")
PLAN_PROMPT = (
    "You are a patient drum teacher. You get a JSON summary of a beginner's whole practice session on an electronic "
    "kit with a click: timing in ms (negative = early, positive = late, within tol_ms is on time), velocities 1-127, "
    "'notes' naming the patterns found, and 'lessons', the lessons on their unit. Write a short practice plan: 3 to 5 "
    "lines, each starting with '- ', each one concrete thing to practise next, at which tempo in BPM (slower than "
    "the session's while the timing is off), and the lesson by its exact name when one fits. Nothing before or after "
    "the lines.")


def chat_request(url, model, api, system, user, max_tokens, temperature=0):
    """-> (the endpoint, the JSON body) for one chat call."""
    msgs = [{'role': 'system', 'content': system}, {'role': 'user', 'content': user}]
    if api == 'ollama':
        return url.rstrip('/') + '/api/chat', {'model': model, 'messages': msgs, 'stream': False, 'think': False,
                                               'options': {'temperature': temperature, 'num_predict': max_tokens}}
    return url.rstrip('/') + '/v1/chat/completions', {'model': model, 'messages': msgs, 'temperature': temperature,
                                                      'max_tokens': max_tokens, 'reasoning_effort': 'none',
                                                      'stream': False}


def make_ask(url, model, api='openai', timeout=20.0, system=TIP_PROMPT, max_tokens=60, temperature=0):
    """-> ask(user_text) -> the model's answer (raises on HTTP errors and timeouts)."""
    import urllib.request

    def ask(user):
        ep, body = chat_request(url, model, api, system, user, max_tokens, temperature)
        req = urllib.request.Request(ep, json.dumps(body).encode(), {'Content-Type': 'application/json'})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            d = json.loads(r.read().decode())
        if api == 'ollama':
            return d['message']['content']
        return d['choices'][0]['message']['content']
    return ask


def norm(t): return ' '.join(''.join(c for c in (t or '').lower() if c.isalnum() or c == ' ').split())


def similar(t, others, limit=0.6):
    """True when t is the same as, or shares most of its words with, one of the others."""
    a = set(norm(t).split())
    for o in others:
        b = set(norm(o).split()) if o else set()
        if b and (a == b or len(a & b) / len(a | b) >= limit):
            return True
    return False


def clean_tip(raw, recent=(), max_words=18):
    """The model's answer -> one short sentence, or None (NONE, empty, too long, or said lately)."""
    t = raw or ''
    if '</think>' in t:
        t = t.rsplit('</think>', 1)[1]
    lines = [l.strip() for l in t.strip().splitlines() if l.strip()]
    if not lines:
        return None
    t = ' '.join(lines[0].strip(' -*•"\'`').split()).strip('"\'')
    if not t or norm(t).startswith('none'):
        return None
    if len(t.split()) > max_words or len(t) > 140:
        return None
    if similar(t, recent):
        return None
    return t


class AI:
    """Asks the model every `every` bars with hits, or once a pause of `pause` s, in a thread of its own; collect()
    picks up the answer. One request at a time; one not answered within `timeout` s is given up."""

    def __init__(self, ask, every=8, pause=4.0, timeout=20.0, keep=4, threaded=True, clock=time.monotonic):
        self.ask, self.every, self.pause, self.timeout, self.keep = ask, every, pause, timeout, keep
        self.threaded, self.clock = threaded, clock
        self.job, self.ready, self.since, self.n = None, None, 0, 0
        self.last_spoken = -10 ** 9           # the bar the last AI tip was said at

    def request(self, summ, bar, trigger):
        """Start asking. -> the log record."""
        self.n += 1
        self.since = 0
        job = {'id': self.n, 'bar': bar, 'trigger': trigger, 'at': self.clock(), 'result': None}
        text = json.dumps(summ, separators=(',', ':'), sort_keys=True)

        def work():
            t0 = time.monotonic()
            try:
                job['result'] = ('ok', self.ask(text), time.monotonic() - t0)
            except Exception as e:
                job['result'] = ('error', '%s: %s' % (type(e).__name__, str(e)[:200]), time.monotonic() - t0)
        self.job = job
        if self.threaded:
            job['thread'] = threading.Thread(target=work, daemon=True)
            job['thread'].start()
        else:
            work()
        return {'ai': 'request', 'id': job['id'], 'bar': bar, 'trigger': trigger, 'summary': summ}

    def collect(self, bar, recent=()):
        """An answer in (or a request given up)? -> its log record, else None. A good answer waits in `ready`."""
        job = self.job
        if not job:
            return None
        res = job['result']
        if res is None:
            if self.clock() - job['at'] <= self.timeout:
                return None
            self.job = None
            return {'ai': 'response', 'id': job['id'], 'bar': bar, 'error': 'timeout', 'tip': None}
        self.job = None
        rec = {'ai': 'response', 'id': job['id'], 'bar': bar, 'ms': r0(res[2] * 1000), 'tip': None}
        if res[0] == 'ok':
            rec['answer'] = (res[1] or '')[:200]
            tip = clean_tip(res[1], recent)
            if tip:
                self.ready = {'text': tip, 'bar': bar}
                rec['tip'] = tip
        else:
            rec['error'] = res[1]
        return rec

    def join(self, wait=5.0):
        t = self.job and self.job.get('thread')
        if t:
            t.join(wait)


def lesson_names(d=None):
    """The NAME= of each lesson in lessons/ (the repo's own by default)."""
    d = d or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'lessons')
    out = []
    for fn in sorted(os.listdir(d)) if os.path.isdir(d) else []:
        try:
            for l in open(os.path.join(d, fn), errors='replace'):
                if l.startswith('NAME='):
                    out.append(l[5:].strip())
                    break
        except OSError:
            pass
    return out


# --- the session -------------------------------------------------------------------------------------------------------

class Session:
    """The unit, the bar clock, the coach and the speaker together. tr is a spadctl transport that keeps every message
    in `inbox` (and, raw, their arrival times in `times`); poll() reads what came since the last call."""

    def __init__(self, tr, coach, say, mode='auto', log=None, out=print, grace=0.15, ai=None, window=8):
        self.tr, self.u, self.coach, self.say, self.mode_opt = tr, C.Unit(tr), coach, say, mode
        self.log, self.out, self.grace, self.ai, self.window = log, out, grace, ai, window
        self.played, self.recent, self.paused_for = [], [], None   # bar records with hits; the tips said lately
        self.cursor, self.restore, self.pending, self.done = 0, [], {}, None
        self.train_before, self.news, self.passed, self.last_hit = None, None, 0, 0.0

    # setup and teardown
    def start(self):
        st = self.u.state()
        self.clock = BarClock(st['tempo'] or 120, st['beats'] if 1 <= st['beats'] <= 9 else 4)
        tr = self.u.train()
        self.mode = self.mode_opt if self.mode_opt != 'auto' else ('training' if tr['mode'] == 'run' else 'free')
        self.train_before = tr if tr['mode'] == 'run' else None
        for verb in ('stream', 'events'):
            was = self.u.onoff(verb)
            if not was:
                self.u.onoff(verb, 1)
                self.restore.append((verb, was))
        if self.mode == 'free' and not st['metro']:
            self.u.onoff('metro', 1)
            self.restore.append(('metro', 0))
        self.cursor = len(self.tr.inbox)
        self.out('coach: %s mode, %d BPM, %d beats a bar%s' % (self.mode, self.clock.tempo, self.clock.beats,
                 ', lesson %s' % tr['name'] if self.mode == 'training' and tr['name'] else ''))

    def stop(self):
        for verb, was in reversed(self.restore):
            try:
                self.u.onoff(verb, was)
            except C.SpadError as e:
                self.out('could not put %s back: %s' % (verb, e))
        self.restore = []

    # the stream
    def poll(self, now=None):
        """Read the new messages, then close the bars that have ended. -> the tips decided."""
        now = self.tr.now() if now is None else now
        times = getattr(self.tr, 'times', None)
        end = min(len(self.tr.inbox), len(times)) if times is not None else len(self.tr.inbox)
        msgs = self.tr.inbox[self.cursor:end]        # (the reader thread adds a message, then its time)
        ts = times[self.cursor:end] if times is not None else [now] * len(msgs)
        self.cursor = end
        for m, t in zip(msgs, ts):
            p = C.parse(m)
            if not p:
                continue
            if p[0] == 'h':
                k = self.clock.hit(p[1], t)
                self.last_hit = t
                if k is not None and (self.done is None or k > self.done):
                    self.pending.setdefault(k, []).append(p[1])
            elif p[0] == 'e':
                self.event(p[1], p[2], t)
        tips = self.close_bars(now)
        if self.ai:
            tips += self.ai_pause(now)
        return tips

    def event(self, field, value, t):
        name = C.EVENT.get(field)
        if name == 'tempo' and value != self.clock.tempo:
            old = self.clock.tempo
            self.clock.retime(t, tempo=value)
            if self.mode == 'training' and self.train_before and self.train_before.get('kind') == 'grad':
                k = self.clock.index(t)
                self.news = (k, self.coach.news['tempo_up' if value > old else 'tempo_down'].format(bpm=value))
        elif name == 'train':
            ev = C.train_event(value)
            if ev['passed'] and not self.passed:
                self.news = (self.clock.index(t), self.coach.news['passed'])
            self.passed = ev['passed']
            if self.mode_opt == 'auto':
                mode = 'training' if ev['mode'] == 'run' else 'free'
                if mode != self.mode:
                    self.mode = mode
                    self.train_before = None
                    self.out('coach: %s mode' % mode)
        elif name == 'metro' and not value:
            self.clock.reset()

    def close_bars(self, now):
        """Finish every bar that ended `grace` s ago or more. Four bars without a hit: wait for the next one."""
        k = self.clock.index(now - self.grace)       # the bar still going; the ones before it are over
        if k is None:
            return []
        if self.done is None:
            self.done = self.clock.index(now) - 1   # the bar the first hit came in is the first one finished
        self.done = max(self.done, k - 5)            # after a long gap only the last bars are worth a look
        tips = []
        while self.done < k - 1:
            self.done += 1
            tips += self.finish(self.done, now)
        if now - self.last_hit > 4 * self.clock.bar_s:
            self.clock.reset()
            self.done, self.pending = None, {}
        return tips

    def finish(self, b, now):
        hits = self.pending.pop(b, [])
        for kk in [kk for kk in self.pending if kk < b]:
            del self.pending[kk]
        train = None
        if self.mode == 'training':
            try:
                t = self.u.train()
                if t['mode'] == 'run':
                    if self.train_before:
                        train = train_diff(self.train_before, t)
                    self.train_before = t
            except C.SpadError as e:
                self.out('train state: %s' % e)
        s = bar_stats(b, hits, self.clock.tempo, self.clock.beats, train)
        s['t'] = round(now, 3)
        s['mode'] = self.mode
        news = self.news
        if news and (news[0] is None or news[0] <= b + 1):
            s['news'] = news[1]
            self.news = None
        s['h'] = [[h['loc'], h['count'], h['vel'], h['surplus_ms'], int(h['counted'])] for h in hits]
        tip = self.coach.bar(s)
        if s['hits']:
            self.played = (self.played + [s])[-4000:]
        if self.ai:
            tip = self.ai_bar(s, tip, now)
        s['streak'], s['tip'] = self.coach.streak, tip and tip['text']
        if tip and tip.get('kind') == 'ai':
            s['tip_by'] = 'ai'
        self.write(s)
        if tip:
            self.said(tip['text'])
            return [tip]
        return []

    def write(self, s):
        if self.log:
            rec = dict(s)
            rec.pop('surplus', None)
            self.log.write(json.dumps(rec, sort_keys=True) + '\n')
            self.log.flush()

    def said(self, text):
        self.say(text)
        self.recent = (self.recent + [text])[-20:]

    # the AI: its answer at a bar's end, a rule tip giving way to it at most once every ai.every bars
    def ai_take(self, b):
        r = self.ai.ready
        if r and b - r['bar'] > self.ai.keep:            # waited too long: stale
            self.ai.ready = r = None
        if r and (similar(r['text'], self.recent + [self.coach.last_text]) or
                  (self.coach.gentle and (norm(r['text']) in self.coach.ever or self.coach.row >= MAX_TIPS_IN_A_ROW))):
            self.ai.ready = r = None
        return r

    def ai_say(self, r, b):
        self.ai.ready = None
        self.ai.last_spoken = b
        self.coach.last_bar = b
        return self.coach._say(r['text'], 'ai', b, 'ai')

    def ai_bar(self, s, tip, now):
        b = s['bar']
        rec = self.ai.collect(b, self.recent)
        if rec:
            self.write(rec)
        r = self.ai_take(b)
        if r:
            protected = tip and (tip.get('kind') in ('news', 'praise', 'streak') or tip['key'] == 'lost')
            if tip is None and s['hits'] and b - self.coach.last_bar >= 2:
                tip = self.ai_say(r, b)
            elif tip and not protected and b - self.ai.last_spoken >= self.ai.every:
                tip = self.ai_say(r, b)
        if s['hits']:
            self.ai.since += 1
            if self.ai.job is None and self.ai.since >= self.ai.every:
                self.write(self.ai.request(summary(self.played, self.window, self.recent), b, 'bars'))
        return tip

    def ai_pause(self, now):
        """The drummer stopped for ai.pause s: ask once, and say an answer that is in while the pause lasts."""
        tips = []
        if not self.played or not self.last_hit or now - self.last_hit < self.ai.pause:
            return tips
        b = self.played[-1]['bar']
        if self.ai.job:
            rec = self.ai.collect(b, self.recent)
            if rec:
                self.write(rec)
        if self.paused_for != self.last_hit and self.ai.job is None and self.ai.since >= 1:
            self.paused_for = self.last_hit
            self.write(self.ai.request(summary(self.played, self.window, self.recent), b, 'pause'))
            rec = self.ai.collect(b, self.recent)     # (an unthreaded ask has its answer already)
            if rec:
                self.write(rec)
        r = self.ai_take(b)
        if r:
            tip = self.ai_say(r, b)
            self.write({'ai': 'said', 'bar': b, 'tip': tip['text']})
            self.said(tip['text'])
            tips.append(tip)
        return tips

    def run(self, period=0.02, until=None):
        while until is None or self.tr.now() < until:
            for tip in self.poll():
                self.out('bar %d%s: %s' % (tip['bar'], ' (ai)' if tip.get('kind') == 'ai' else '', tip['text']))
            self.tr.sleep(period)


# --- the report ----------------------------------------------------------------------------------------------------------

def report(path, out=print, ask=None, lessons=None):
    """The session's numbers; with ask (make_ask(system=PLAN_PROMPT)), a practice plan from the model after them."""
    bars = [b for b in (json.loads(l) for l in open(path) if l.strip()) if 'ai' not in b and 'hits' in b]
    if not bars:
        out('no bars in %s' % path)
        return
    played = [b for b in bars if b['hits']]
    out('%d bars (%d with hits), %s to %s BPM, best streak %d good bars, %d tips' % (
        len(bars), len(played), min(b['tempo'] for b in bars), max(b['tempo'] for b in bars),
        max(b.get('streak', 0) for b in bars), sum(1 for b in bars if b.get('tip'))))
    roles = {}
    for b in played:
        for r, s in b['roles'].items():
            a = roles.setdefault(r, [0, 0, 0.0, 0, 0, 0.0])
            a[0] += s['n']; a[1] += s['timed']; a[2] += s['mean_ms'] * s['timed']
            a[3] += s['early']; a[4] += s['late']; a[5] += s['vel'] * s['n']
    out('%-10s %6s %9s %7s %7s %5s' % ('pad', 'hits', 'mean ms', 'early', 'late', 'vel'))
    for r, (n, t, tot, e, l, v) in sorted(roles.items(), key=lambda x: -x[1][0]):
        m = tot / t if t else 0.0
        out('%-10s %6d %+9.1f %7d %7d %5.0f' % (r, n, m, e, l, v / n if n else 0))
    tr = [b['train'] for b in bars if b.get('train')]
    if tr:
        tot = {k: sum(t[k] for t in tr) for k in ('on_time', 'early', 'late', 'wrong', 'expected', 'missed')}
        out('training: %(on_time)d of %(expected)d notes on time, %(early)d early, %(late)d late, %(missed)d missed, '
            '%(wrong)d wrong' % tot)
    tips = {}
    for b in bars:
        if b.get('tip'):
            tips[b['tip']] = tips.get(b['tip'], 0) + 1
    for t, n in sorted(tips.items(), key=lambda x: -x[1]):
        out('  %3d x %s' % (n, t))
    if ask:
        out('practice plan:')
        for l in plan(bars, ask, lesson_names() if lessons is None else lessons):
            out(l)


def plan(bars, ask, lessons=()):
    """The whole session's summary to the model -> 3 to 5 '- ' lines (or why there are none)."""
    summ = summary(bars, None, lessons=list(lessons))
    try:
        raw = ask(json.dumps(summ, separators=(',', ':'), sort_keys=True))
    except Exception as e:
        return ['  (no plan: %s: %s)' % (type(e).__name__, str(e)[:200])]
    if '</think>' in (raw or ''):
        raw = raw.rsplit('</think>', 1)[1]
    lines = [l.strip() for l in (raw or '').splitlines() if l.strip()]
    pts = [l.lstrip('-*•0123456789.) ').strip() for l in lines if l[:1] in '-*•' or l[:1].isdigit()]
    pts = [p for p in pts if p][:5]
    if not pts:
        return ['  ' + ' '.join(lines)[:600]] if lines else ['  (no plan: empty answer)']
    return ['  - ' + p[:200] for p in pts]


# --- main --------------------------------------------------------------------------------------------------------------

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('words', nargs='*', help='nothing to coach, or: report FILE')
    ap.add_argument('-p', '--port', help='amidi port hw:C,D (default: the "SamplePad Pro" one)')
    ap.add_argument('--mode', choices=('auto', 'training', 'free'), default='auto',
                    help='training: follow the run\'s score; free: the metronome on, free play; auto (default): '
                    'training while a run is going')
    ap.add_argument('--firm', action='store_true', help='the stricter coach: the unit\'s own timing window, firmer '
                    'phrases that repeat while a problem lasts (default: gentle, docs/coach.md)')
    ap.add_argument('--every', type=int, help='at most one tip every N bars (default 8 gentle, 3 firm)')
    ap.add_argument('--dry-run', action='store_true', help='print the tips, do not speak')
    ap.add_argument('--log', help='write each bar\'s numbers as a JSON line to FILE (for report)')
    ap.add_argument('--say', help='speak with CMD: {text} is replaced by the tip, or the tip goes on stdin')
    ap.add_argument('--piper', help='the piper command, e.g. "python3 -m piper" or a path to piper')
    ap.add_argument('--voice', help='piper\'s voice model (-m)')
    ap.add_argument('--data-dir', help='piper\'s --data-dir (where the voice models are)')
    ap.add_argument('--target', help='where to play: a PipeWire node name or id (pw-play), or an ALSA device (aplay)')
    ap.add_argument('--player', choices=('pw-play', 'aplay'), help='the WAV player (default: pw-play if installed)')
    ap.add_argument('--stale', type=float, default=3.0, help='drop a tip not spoken within S seconds (default 3)')
    ap.add_argument('-t', '--wait', type=float, default=1.0, help='seconds to wait for a reply (default 1)')
    g = ap.add_argument_group('AI suggestions (a local LLM; docs/coach.md)')
    g.add_argument('--ai', action='store_true', help='add a model\'s suggestions to the rule tips (and a plan to report)')
    g.add_argument('--llm-url', help='the server, e.g. http://127.0.0.1:11434')
    g.add_argument('--llm-model', help='the model name the server knows')
    g.add_argument('--llm-api', choices=('openai', 'ollama'), default='openai',
                   help='openai: POST /v1/chat/completions (default); ollama: POST /api/chat')
    g.add_argument('--ai-every', type=int, help='ask every N bars played (default 16 gentle, 8 firm), and once a pause')
    g.add_argument('--ai-timeout', type=float, default=20.0, help='give a request up after S seconds (default 20)')
    a = ap.parse_args(argv)
    gentle = not a.firm
    a.every = a.every or (GENTLE_EVERY if gentle else 3)
    a.ai_every = a.ai_every or (GENTLE_AI_EVERY if gentle else 8)
    if a.ai and not (a.llm_url and a.llm_model):
        ap.error('--ai needs --llm-url and --llm-model')
    if a.words[:1] == ['report']:
        if len(a.words) != 2:
            ap.error('report FILE')
        ask = make_ask(a.llm_url, a.llm_model, a.llm_api, max(a.ai_timeout, 60), PLAN_PROMPT, 300) if a.ai else None
        report(a.words[1], ask=ask)
        return 0
    if a.words:
        ap.error('unknown command %r' % a.words[0])
    if a.dry_run:
        speak, how = (lambda text: print('  say: %s' % text, flush=True)), 'dry run (printed)'
    else:
        try:
            speak, how = default_speaker(a)
        except C.SpadError as e:
            sys.exit(str(e))
    print('speech: %s' % how)
    speaker = Speaker(speak, a.stale)
    log = open(a.log, 'a') if a.log else None
    ai = None
    if a.ai:
        ask = (make_ask(a.llm_url, a.llm_model, a.llm_api, a.ai_timeout, GENTLE_PROMPT, temperature=0.6) if gentle
               else make_ask(a.llm_url, a.llm_model, a.llm_api, a.ai_timeout))
        ai = AI(ask, a.ai_every, timeout=a.ai_timeout)
        print('ai: %s every %d bars and at a pause, via %s (%s)' % (a.llm_model, a.ai_every, a.llm_url, a.llm_api))
    print('coach: %s, at most one tip every %d bars' % ('gentle' if gentle else 'firm', a.every))
    coach = Coach(a.every, gentle=gentle)       # kept across reconnects: no phrase twice in a session
    def interrupt(*_): raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, interrupt)
    try:
        while True:                             # the unit switched off or unplugged (a card swap): wait, go on
            port = a.port or wait_port()
            try:
                tr = C.RawMidi(port)
            except (C.SpadError, OSError) as e:
                print('cannot open %s: %s' % (port, e), file=sys.stderr)
                time.sleep(2)
                continue
            coach.restart()
            s = Session(tr, coach, speaker.say, a.mode, log, out=lambda t: print(t, flush=True), ai=ai)
            try:
                s.start()
                s.run()
                return 0
            except (OSError, C.SpadError) as e:
                print('unit gone (%s): waiting for it' % e, flush=True)
            finally:
                try:
                    s.stop()
                except (OSError, C.SpadError):
                    pass
                tr.close()
            time.sleep(2)
    except KeyboardInterrupt:
        print('stopping')
    finally:
        speaker.close(2.0)
        if log:
            log.close()
    return 0


def wait_port(every=2.0):
    """The "SamplePad Pro" port, waiting while the unit is off or unplugged."""
    said = False
    while True:
        out = subprocess.run(['amidi', '-l'], capture_output=True, text=True).stdout
        for line in out.splitlines():
            if 'SamplePad Pro' in line:
                return next(t for t in line.split() if t.startswith('hw:'))
        if not said:
            print('waiting for the SamplePad on USB', flush=True)
            said = True
        time.sleep(every)


if __name__ == '__main__':
    sys.exit(main())
