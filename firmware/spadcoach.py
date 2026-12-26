"""A practice coach: listens to the SamplePad Pro's hit stream (firmware 0.6 or later) and speaks short tips.

    python3 spadcoach.py [--mode auto|training|free] [--every 3] [--dry-run] [--log FILE] [speech options]
    python3 spadcoach.py report FILE

It holds the unit's MIDI port (the ALSA rawmidi device, as `spadctl.py test` does), turns the hit stream and
events on, and puts back what it changed when it stops (Ctrl-C). Each hit carries the unit's own timing against the
metronome (the 0.4A count and surplus); with a training run going, `train state` is read once a bar for its on
time, early, late, wrong and expected counts. At each bar's end the rules below pick at most one tip, at most one
every --every bars, never the same words twice in a row, and the speaker says it in a thread of its own so reading
MIDI never waits for speech. docs/coach.md has the wiring (a cable into the unit's Aux In) and the tip list.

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


def good_bar(s):
    """In time, even, and (training) the right pads with no misses."""
    t = s.get('train')
    if t:
        return t['expected'] > 0 and t['on_time'] >= 0.8 * t['expected'] and t['wrong'] == 0 and t['missed'] == 0
    return s['timed'] >= 2 and abs(s['mean_ms']) <= ignore_ms(s['tempo']) and s['in_time'] >= 0.8 * s['timed']


# --- the rules -------------------------------------------------------------------------------------------------------

class Coach:
    """Bar summaries in, at most one tip out. No clock of its own: bars are counted."""

    def __init__(self, every=3, window=3):
        self.every, self.window = every, window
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
        ign, tol = ignore_ms(tempo), tolerance(tempo)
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
        if len(allv) >= 6 and sd(allv) > max(0.6 * tol, 15) and abs(mean(allv)) <= ign:
            out.append(('uneven', None))
        if t and t['wrong'] >= 2:
            out.append(('wrong', None))
        if t and t['expected'] and t['missed'] >= max(2, 0.25 * t['expected']):
            out.append(('missed', None))
        if cur['hihat_n'] >= 2 and cur['backbeat_n'] >= 1 and cur['hihat_vel'] > cur['backbeat_vel'] + 10:
            out.append(('hihat_loud', None))
        if cur['ghost_n'] >= 1 and cur['ghost_vel'] > max(60, 0.7 * (cur['backbeat_vel'] or 127)):
            out.append(('ghost_loud', None))
        return out

    def phrase(self, key, role):
        """The words for a problem at its level: the phrases in turn, then the last two alternating."""
        ps, n = TIPS[key], self.level.get(key, 0)
        i = n if n < len(ps) else len(ps) - 1 - (n - len(ps) + 1) % 2 * (len(ps) > 1)
        return ps[i].format(role=role or '')

    def bar(self, s):
        """A finished bar's summary -> a tip ('text', 'key') or None. Empty bars (no hits, no score) are skipped."""
        news = s.pop('news', None)
        if s['hits'] == 0 and not s.get('train'):
            self.streak = self.praised = 0
            return self._say(news, 'news', s['bar']) if news else None
        self.bars = (self.bars + [s])[-8:]
        problems = self.detect(self.bars)
        seen = {k for k, _ in problems}
        for k, _ in problems:
            if k in self.spoken:
                self.spoken[k] = (self.spoken[k][0], s['bar'])
        for k in list(self.level):          # a problem gone is a fresh start next time
            if k not in seen:
                del self.level[k]
        self.streak = self.streak + 1 if good_bar(s) and not problems else 0
        if not self.streak:
            self.praised = 0
        self.best = max(self.best, self.streak)
        if news:
            return self._say(news, 'news', s['bar'])
        if s['bar'] - self.last_bar < self.every:
            return None
        cands = []
        for k, (role, seen_at) in sorted(self.spoken.items(), key=lambda x: x[1][1]):
            if k not in seen and s['bar'] - seen_at >= FIXED_BARS:
                cands.append(('praise', k, role, PRAISE[k].format(role=role or '')))
        for k, role in problems:
            if k in self.spoken and self.spoken[k][0] != role:
                self.level.pop(k, None)      # another pad with the same trouble: start gentle again
            cands.append(('tip', k, role, self.phrase(k, role)))
        due = [m for m in sorted(STREAK) if self.praised < m <= self.streak]
        if due:                              # a milestone passed inside the rate limit is said at the next chance
            cands.append(('streak', due[-1], None, STREAK[due[-1]]))
        for kind, k, role, text in cands:
            if text == self.last_text:
                continue
            if kind == 'praise':
                del self.spoken[k]
            elif kind == 'streak':
                self.praised = k
            elif kind == 'tip':
                self.level[k] = self.level.get(k, 0) + 1
                self.spoken[k] = (role, s['bar'])
            self.last_bar = s['bar']
            return self._say(text, k, s['bar'])
        return None

    def _say(self, text, key, bar):
        self.last_text = text
        return {'text': text, 'key': key, 'bar': bar}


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


# --- the session -------------------------------------------------------------------------------------------------------

class Session:
    """The unit, the bar clock, the coach and the speaker together. tr is a spadctl transport that keeps every message
    in `inbox` (and, raw, their arrival times in `times`); poll() reads what came since the last call."""

    def __init__(self, tr, coach, say, mode='auto', log=None, out=print, grace=0.15):
        self.tr, self.u, self.coach, self.say, self.mode_opt = tr, C.Unit(tr), coach, say, mode
        self.log, self.out, self.grace = log, out, grace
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
        return self.close_bars(now)

    def event(self, field, value, t):
        name = C.EVENT.get(field)
        if name == 'tempo' and value != self.clock.tempo:
            old = self.clock.tempo
            self.clock.retime(t, tempo=value)
            if self.mode == 'training' and self.train_before and self.train_before.get('kind') == 'grad':
                k = self.clock.index(t)
                self.news = (k, NEWS['tempo_up' if value > old else 'tempo_down'].format(bpm=value))
        elif name == 'train':
            ev = C.train_event(value)
            if ev['passed'] and not self.passed:
                self.news = (self.clock.index(t), NEWS['passed'])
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
        tip = self.coach.bar(s)
        s['streak'], s['tip'] = self.coach.streak, tip and tip['text']
        if self.log:
            rec = dict(s)
            rec.pop('surplus', None)
            self.log.write(json.dumps(rec, sort_keys=True) + '\n')
            self.log.flush()
        if tip:
            self.say(tip['text'])
            return [tip]
        return []

    def run(self, period=0.02, until=None):
        while until is None or self.tr.now() < until:
            for tip in self.poll():
                self.out('bar %d: %s' % (tip['bar'], tip['text']))
            self.tr.sleep(period)


# --- the report ----------------------------------------------------------------------------------------------------------

def report(path, out=print):
    bars = [json.loads(l) for l in open(path) if l.strip()]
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


# --- main --------------------------------------------------------------------------------------------------------------

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('words', nargs='*', help='nothing to coach, or: report FILE')
    ap.add_argument('-p', '--port', help='amidi port hw:C,D (default: the "SamplePad Pro" one)')
    ap.add_argument('--mode', choices=('auto', 'training', 'free'), default='auto',
                    help='training: follow the run\'s score; free: the metronome on, free play; auto (default): '
                    'training while a run is going')
    ap.add_argument('--every', type=int, default=3, help='at most one tip every N bars (default 3)')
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
    a = ap.parse_args(argv)
    if a.words[:1] == ['report']:
        if len(a.words) != 2:
            ap.error('report FILE')
        report(a.words[1])
        return 0
    if a.words:
        ap.error('unknown command %r' % a.words[0])
    try:
        if a.dry_run:
            speak, how = (lambda text: print('  say: %s' % text, flush=True)), 'dry run (printed)'
        else:
            speak, how = default_speaker(a)
        print('speech: %s' % how)
        tr = C.RawMidi(a.port or C.find_port())
    except C.SpadError as e:
        sys.exit(str(e))
    speaker = Speaker(speak, a.stale)
    log = open(a.log, 'a') if a.log else None
    s = Session(tr, Coach(a.every), speaker.say, a.mode, log, out=lambda t: print(t, flush=True))
    def interrupt(*_): raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, interrupt)
    try:
        s.start()
        s.run()
    except KeyboardInterrupt:
        print('stopping')
    except C.SpadError as e:
        print(str(e), file=sys.stderr)
    finally:
        try:
            s.stop()
        finally:
            speaker.close(2.0)
            tr.close()
            if log:
                log.close()
    return 0


if __name__ == '__main__':
    sys.exit(main())
