"""Tests for spadcoach.py: synthetic hit streams through a fake unit and clock (no MIDI port, nothing spoken).

    python3 firmware/test_spadcoach.py
"""
import json, os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import spadctl as C
import spadcoach as K

fails = 0
def check(name, got, want):
    global fails
    ok = got == want
    fails += not ok
    print(('PASS ' if ok else 'FAIL ') + name)
    if not ok:
        print('   got ', got); print('   want', want)

def frm(tag, *body, seq=5): return [0xF0, 0x7D, 0x53, seq, ord(tag), *body, 0xF7]
def u14(v): return [v >> 7 & 0x7F, v & 0x7F]

# lesson 01BEAT (GRID=8) as 16th counts: hi-hat every 8th (open on 4&), snare on 2 and 4, kick on 1, 3 and 3&
BEAT = [(c, 15 if c != 14 else 13, 'hh') for c in range(0, 16, 2)] + [(4, 7, 'sn'), (12, 7, 'sn')] + \
       [(0, 6, 'kk'), (8, 6, 'kk'), (10, 6, 'kk')]


class Unit:
    """A unit that answers state, train state, stream, events and metro, keeps the switches, and streams the hits a
    test plays. Its clock moves only when slept."""
    timed = True

    def __init__(self, tempo=60, beats=4, metro=1, stream=0, training=False, kind=0):
        self.t, self.inbox, self.times, self.sw = 0.0, [], [], {'stream': stream, 'events': 1, 'metro': metro}
        self.tempo, self.beats = tempo, beats
        self.tr = {'mode': 4 if training else 0, 'kind': kind, 'tot': [0] * 6, 'passed': 0}
        self.cmds = []

    def now(self): return self.t
    def sleep(self, s): self.t += max(0, s)
    def close(self): pass
    def put(self, m, t=None): self.inbox.append(m); self.times.append(self.t if t is None else t)

    def transact(self, msg, cmd=None, n=1, wait=1.0):
        c, d = msg[3], list(msg[4:-1])
        name = C.CMDNAME[c]
        self.cmds.append((name, d))
        if name == 'state':
            data = [1, 0, 0, 0, 1, self.sw['metro']] + u14(self.tempo) + [self.beats, 0, 0, 0, 0, 0, 0, 0, 0, 1, 3, 0,
                    0, 0, 0, 0, 0, self.sw['stream'] | self.sw['events'] << 1] + [0] * 24 + [0]
        elif name == 'tstate':
            t = self.tr
            data = [t['mode'], 1, 10, t['kind'], 0] + u14(0) + u14(self.tempo) + u14(60) + u14(120) + \
                   [self.beats, 8, 1, 127, 0, 0] + sum((u14(v) for v in t['tot']), []) + [0, 0, 0, 0] + \
                   list(b'BEAT 1'.ljust(16, b'\0')) + [t['passed'], 0, 0] + u14(0)
        elif name in self.sw:
            if d and d[0] != C.QUERY:
                self.sw[name] = d[0]
            data = [self.sw[name]]
        else:
            data = []
        r = frm('r', c, 0, *data)
        self.put(r)
        return [r]

    def score(self, on_time=0, early=0, late=0, wrong=0, expected=0):
        """The trainer finishes a bar: its totals move (bars, on time, early, late, wrong, expected)."""
        for i, v in enumerate((1, on_time, early, late, wrong, expected)):
            self.tr['tot'][i] += v


def session(unit=None, every=3, mode='auto', log=None, **kw):
    u = unit or Unit(**kw)
    said = []
    s = K.Session(u, K.Coach(every), said.append, mode, log, out=lambda t: None)
    s.start()
    return u, s, said


def play(u, s, bars, offset=None, vel=None, pattern=BEAT, first=0, t0=1.0, score=None, skip=()):
    """Play `bars` bars of the pattern from bar `first` (bar 0 starts at t0): offset(role, bar) ms off the click,
    vel(role, bar) its velocity, score(bar) the trainer's verdict for that bar. -> {bar: tip text}"""
    tips = {}
    bar_s = u.beats * 60.0 / u.tempo
    hits = []
    for b in range(first, first + bars):
        for c, loc, role in pattern:
            if (role, b) in skip:
                continue
            ms = offset(role, b) if offset else 0
            grid = t0 + b * bar_s + c * bar_s / (4 * u.beats)
            tol = K.tolerance(u.tempo)
            k, sur = c, round(ms)
            hits.append((grid + ms / 1000.0, frm('h', loc, vel(role, b) if vel else 90, 0, 1 | (abs(sur) > tol) << 1,
                                                 k, *u14(sur + 512))))
    hits.sort(key=lambda x: x[0])
    end = t0 + (first + bars) * bar_s + 0.5
    scored = set()
    while u.t < end:
        while hits and hits[0][0] <= u.t:
            t, m = hits.pop(0)
            u.put(m, t)
        b_end = int((u.t - t0) // bar_s) - 1      # the trainer scores a bar right at its end
        if score and b_end >= first and b_end not in scored and b_end < first + bars:
            scored.add(b_end)
            u.score(**score(b_end))
        for tip in s.poll():
            tips[tip['bar']] = tip['text']
        u.sleep(0.02)
    return tips


check('tolerance: the unit\'s window (0.4A) at 30, 60, 120, 150, 200, 280 BPM',
      [K.tolerance(b) for b in (30, 60, 120, 150, 200, 280)], [50, 50, 44, 35, 26, 19])
check('ignore: half the window, 25 ms at 60 BPM', (K.ignore_ms(60), K.ignore_ms(120)), (25, 22))

# steady and on time: no correction, praise for the streak
u, s, said = session()
tips = play(u, s, 8)
check('on time: no correction; "locked in" after four good bars, more praise at eight',
      (tips, said), ({3: 'locked in', 7: 'eight good bars, great'}, ['locked in', 'eight good bars, great']))
check('free mode found, stream switched on, metronome left on', (s.mode, u.sw['stream'], u.sw['metro']), ('free', 1, 1))
s.stop()
check('stop puts the stream back off', u.sw['stream'], 0)

u, s, said = session(every=3)
s.coach.last_bar = 1                       # a tip at bar 1: bar 3 (the 4th good bar) is inside the rate limit
tips = play(u, s, 6)
check('a streak milestone inside the rate limit is said at the next chance', tips, {4: 'locked in'})

# small errors are ignored at 60 BPM
u, s, said = session()
tips = play(u, s, 6, offset=lambda r, b: -15)
check('15 ms early at 60 BPM: under the 25 ms that counts, no rushing tip', [t for t in tips.values() if 'early' in t], [])

# rushing: gentle, then firmer, never twice the same, at most one every 3 bars
u, s, said = session()
tips = play(u, s, 16, offset=lambda r, b: -40)
bars = sorted(tips)
check('rushing: the first tip says early, gently', tips[bars[0]], 'a little early, relax')
check('rushing: escalates', [tips[b] for b in bars[:3]],
      ['a little early, relax', "you're rushing, listen for the click on one", 'rushing: play softer and let the click lead'])
check('rate limit: tips at least 3 bars apart', all(b - a >= 3 for a, b in zip(bars, bars[1:])), True)
check('no tip twice in a row', all(a != b for a, b in zip(said, said[1:])), True)
check('the speaker got exactly the tips', said, [tips[b] for b in bars])

# dragging
u, s, said = session()
tips = play(u, s, 6, offset=lambda r, b: 40)
check('dragging: late, stay with the click', list(tips.values())[:1], ['a little late, stay with the click'])

# kick late, then fixed: praise
u, s, said = session()
tips = play(u, s, 3, offset=lambda r, b: 45 if r == 'kk' else 0)
check('kick late on its own: "kick late"', list(tips.values()), ['kick late'])
tips = play(u, s, 6, first=3)
check('kick on time again: "good, kick on time now"', list(tips.values())[:1], ['good, kick on time now'])

# every=2 lets tips come closer
u, s, said = session(every=2)
tips = play(u, s, 10, offset=lambda r, b: -40)
bars = sorted(tips)
check('--every 2: tips 2 bars apart', [b - a for a, b in zip(bars, bars[1:])][:2], [2, 2])

# drifting ahead: each bar earlier than the last
u, s, said = session()
tips = play(u, s, 6, offset=lambda r, b: -8 - 12 * b)
check('drifting: each bar earlier: "drifting ahead"', list(tips.values())[:1], ["you're drifting ahead of the click"])

# velocity balance
u, s, said = session()
tips = play(u, s, 4, vel=lambda r, b: 110 if r == 'hh' else 70)
check('hi-hat louder than the backbeat', list(tips.values())[:1], ['hi-hat softer, snare louder on two and four'])
GHOST = BEAT + [(7, 7, 'gh'), (15, 7, 'gh')]
u, s, said = session()
tips = play(u, s, 4, pattern=GHOST, vel=lambda r, b: 95 if r == 'gh' else 100)
check('ghost notes (snare on an e or a) too loud', list(tips.values())[:1], ['ghost notes softer, just a tap'])

# training: wrong pads, misses, lost
u, s, said = session(training=True)
check('training mode found from train state', s.mode, 'training')
tips = play(u, s, 4, score=lambda b: dict(on_time=11, wrong=3, expected=13))
check('training: wrong pads', list(tips.values())[:1], ['wrong pads, watch the lights'])
u, s, said = session(training=True)
tips = play(u, s, 4, score=lambda b: dict(on_time=4, wrong=4, expected=13))
check('training: half the notes wrong or missed: lost the one', list(tips.values())[:1],
      ['lost the one? listen for four clicks and come back in on one'])
u, s, said = session(training=True)
tips = play(u, s, 4, score=lambda b: dict(on_time=9, expected=13), skip={('kk', b) for b in range(4)})
check('training: notes missed', list(tips.values())[:1], ['missing notes, keep the hi-hat going'])
u, s, said = session(training=True)
tips = play(u, s, 3, score=lambda b: dict(on_time=10, wrong=3, expected=13))
tips = play(u, s, 4, first=3, score=lambda b: dict(on_time=13, expected=13))
check('training: right pads again: praise', list(tips.values())[:1], ['right pads now, good'])
check('train state read once a bar, not more', sum(1 for c, _ in u.cmds if c == 'tstate'), 1 + 7)

# graduation: the tempo steps up, said at the next bar even inside the rate limit
u, s, said = session(training=True, kind=2)
tips = play(u, s, 2, score=lambda b: dict(on_time=13, expected=13))
u.put(frm('e', 6, *u14(65)))
tips = play(u, s, 1, first=2, score=lambda b: dict(on_time=13, expected=13))
check('graduation: "tempo up, 65" at the next bar', list(tips.values()), ['tempo up, 65'])
check('the bar clock follows the new tempo', s.clock.tempo, 65)

# free mode switches the metronome on and back off
u, s, said = session(metro=0)
check('free mode: the metronome switched on', u.sw['metro'], 1)
s.stop()
check('free mode: the metronome back off at the end', (u.sw['metro'], u.sw['stream']), (0, 0))

# a silence: the clock waits for the next hit, no tips to nobody
u, s, said = session()
play(u, s, 2)
for _ in range(1000):
    u.sleep(0.02); s.poll()
check('after four bars of silence the clock waits for the next hit', s.clock.anchor, None)

# the bar clock: a hit just before a bar's 1 belongs to that bar
bc = K.BarClock(60, 4)
h = lambda c, ms: {'counted': True, 'count': c, 'surplus_ms': ms}
check('bar clock: the first hit sets bar 0; a hit 30 ms early on the next 1 is bar 1; 3& of bar 1 is bar 1',
      (bc.hit(h(0, 0), 1.0), bc.hit(h(0, -30), 4.97), bc.hit(h(10, 20), 5.0 + 2.5 + 0.02), bc.index(8.9), bc.index(9.1)),
      (0, 1, 1, 1, 2))
bc.retime(6.0, tempo=120)
check('bar clock: a new tempo keeps the bar\'s start (5 s), bars are 2 s from there', (bc.index(6.9), bc.index(7.1), bc.index(9.1)), (1, 2, 3))

# speech: the queue never waits, drops stale tips, keeps the newest
now = [0.0]
sp = K.Speaker(lambda t: None, stale=3.0, clock=lambda: now[0], start=False)
sp.say('old'); now[0] = 5.0
check('speaker: a tip older than --stale is dropped', (sp.step(), sp.dropped), (None, ['old']))
sp.say('one'); sp.say('two')
check('speaker: a newer tip replaces the one waiting', (sp.step(), sp.dropped), ('two', ['old', 'one']))
import threading
gate, seen = threading.Event(), []
sp = K.Speaker(lambda t: (gate.wait(2), seen.append(t)), stale=10.0)
sp.say('a'); import time as _t; _t.sleep(0.1); sp.say('b'); sp.say('c')
gate.set(); sp.close(2.0)
check('speaker: a thread speaks while say() returns at once; tips that waited behind a slow one collapse to the newest',
      (seen, sp.dropped), (['a', 'c'], ['b']))

# the --say template: {text} as an argument, or stdin
d = tempfile.mkdtemp()
out = os.path.join(d, 'o')
K.template_speaker('%s -c "import sys; open(sys.argv[1], \'w\').write(sys.argv[2])" %s {text}' % (sys.executable, out))('kick late')
a = open(out).read()
K.template_speaker('%s -c "import sys; open(sys.argv[1], \'w\').write(sys.stdin.read())" %s' % (sys.executable, out))('kick late')
check('--say: {text} as an argument, else on stdin', (a, open(out).read()), ('kick late', 'kick late\n'))
check('player: pw-play --target, aplay -D', (K.player('NODE', 'pw-play'), K.player('DEV', 'aplay')),
      (['pw-play', '--target', 'NODE'], ['aplay', '-q', '-D', 'DEV']))

# the log and the report
log = os.path.join(d, 'coach.jsonl')
with open(log, 'w') as f:
    u, s, said = session(log=f)
    play(u, s, 6, offset=lambda r, b: 45 if r == 'kk' else 0)
rows = [json.loads(l) for l in open(log)]
check('log: one JSON line a bar, with the per-pad numbers and the tip', (len(rows), rows[0]['roles']['kick']['mean_ms'],
      rows[0]['roles']['kick']['n'], any(r['tip'] == 'kick late' for r in rows)), (6, 45.0, 3, True))
lines = []
K.report(log, out=lines.append)
check('report: bars, the tempo, per pad early and late', (lines[0].split(',')[0], [l.split()[:2] for l in lines[1:4]]),
      ('6 bars (6 with hits)', [['pad', 'hits'], ['hi-hat', '48'], ['kick', '18']]))

print('ALL PASS' if not fails else 'SOME FAILED')
sys.exit(1 if fails else 0)
