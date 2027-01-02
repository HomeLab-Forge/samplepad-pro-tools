"""Tests for spadweb.py and spadjam.py: the server against a fake unit, the jam analysis on synthetic hit streams
(no MIDI port is opened, nothing is spoken, no model is asked).

    python3 firmware/test_spadweb.py
    python3 firmware/test_spadweb.py --serve PORT [--log FILE]   the server on 127.0.0.1:PORT with a fake unit in real
                                                                 time, driven by lines on stdin (the page test uses it)
    python3 firmware/test_spadweb.py --demo-feed web/demo-feed.js   the made-up feed and replay of the page's ?demo

The fake unit answers the commands spadweb sends (hello, state, globals, kits, pads, the lesson list, train state,
the switches, tempo, kit, train start/stop), keeps a metronome and a training run on its own clock, streams the hits
a test plays with the count and surplus the firmware would give them (docs/firmware.md, 0.6 and 0.9), and keeps the
MIDI notes sent to it.
"""
import http.client, json, math, os, random, sys, tempfile, threading, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import spadctl as C
import spadjam as J
import spadtake as T
import spadweb as W

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LESSONS = W.load_lessons(os.path.join(ROOT, 'lessons'))

fails = 0
def check(name, got, want):
    global fails
    ok = got == want
    fails += not ok
    print(('PASS ' if ok else 'FAIL ') + name)
    if not ok:
        print('   got ', got); print('   want', want)

def u14(v): return [v >> 7 & 0x7F, v & 0x7F]
def frm(tag, *body, seq=5): return [0xF0, 0x7D, 0x53, seq, ord(tag), *body, 0xF7]
def nm(s, n): return list(s.encode('ascii')[:n].ljust(n, b'\0'))

PAD_NOTES = {1: 49, 2: 51, 3: 48, 4: 45, 5: 43, 6: 36, 7: 38, 8: 46, 9: 60, 10: 61, 11: 62, 12: 35, 13: 46, 14: 44, 15: 42,
             16: 44, 17: 55}


class Reader:
    """Stands in for RawMidi's reader thread: is_alive() goes False when the unit is unplugged."""
    def __init__(self, unit): self.unit = unit
    def is_alive(self): return not self.unit.gone


class FakeUnit:
    """A transport and a unit in one: transact() answers as firmware 0.17 does; the clock is stepped by sleep()
    (real=False) or is time.monotonic() (real=True)."""
    timed = True

    def __init__(self, tempo=60, real=False, lessons=LESSONS):
        self.real, self._t = real, 1000.0
        self.inbox, self.times, self.cmds, self.raw, self.sent = [], [], [], [], []
        self.gone = False
        self.booted = time.monotonic() - 10                # uptime counts from here
        self.t = Reader(self)
        self.lessons = lessons
        self.sw = {'stream': 0, 'events': 1, 'metro': 0, 'boost': 0, 'lock': 0, 'grid': 1, 'mirror': 0, 'transport': 0}
        self.g = [0] * 22
        self.g[10] = 16                                    # receive on all channels
        self.g[17] = 3                                     # window GENTLE (raw 3)
        self.g[18] = self.g[19] = 0                        # pulse and accent on (kept as 'off' flags)
        self.tempo, self.beats, self.kit = tempo, 4, 3
        self.kits = ['BIGRUSTY', 'DRSKIT', 'MULDJORD', 'NAKED', 'SALAMNDR', 'SMDRUMS', 'TR808', 'UNRULY', 'USER_001',
                     'VIRTUOSO', 'ROCKKIT']
        self.m0 = self.now()                               # a metronome bar start
        self.run = None
        self.hits = []                                     # (time, loc) of the hits played
        self.lock = threading.Lock()

    # the clock
    def now(self): return time.monotonic() if self.real else self._t
    def sleep(self, s):
        if self.real:
            time.sleep(max(0, s))
        else:
            self._t += max(0, s)
    def close(self): pass
    @property
    def bar_s(self): return self.beats * 60.0 / self.tempo

    def put(self, m, t=None):
        with self.lock:
            self.inbox.append(m)
            self.times.append(self.now() if t is None else t)

    def send(self, msg):
        if self.gone:
            raise OSError(19, 'No such device')
        self.sent.append((self.now(), bytes(msg)))

    def uptime(self):
        n = max(0, int(time.monotonic() - self.booted))
        return [n >> 14 & 0x7F, n >> 7 & 0x7F, n & 0x7F]

    def power_on(self):
        """Switched on again just now: the training settings are the firmware's own (0.17)."""
        self.booted = time.monotonic()
        self.g[17], self.g[18], self.g[19], self.g[20], self.g[21] = 3, 1, 1, 0, 0
        return self

    def event(self, field, value): self.put(frm('e', field, *u14(value)))

    # the metronome and the run
    def retempo(self, bpm):
        now, old = self.now(), self.bar_s
        self.m0 = now - ((now - self.m0) / old) * (self.beats * 60.0 / bpm)
        if self.run:
            self.run['t0'] = now - ((now - self.run['t0']) / old) * (self.beats * 60.0 / bpm)
        self.tempo = bpm
        self.event(6, bpm)

    def train_start(self, n, kind):
        L = self.lessons[n - 1]
        notes = {1: '1/4', 2: '1/8', 3: '1/16'}.get(self.g[21], 'as_written')
        e = W.expand(L, notes)
        spb, bars, total = e['steps_per_bar'], e['bars'], e['total']
        exp = [0] * bars
        for i in range(total):
            exp[i // spb] += sum(1 for r in L['rows'].values() if r[i % L['steps']] not in '-.')
        self.beats = L['beats']
        self.tempo = L['bpm_start']
        if not self.sw['metro']:
            self.sw['metro'] = 1
            self.m0 = self.now()
            self.event(5, 1)
        now = self.now()
        t0 = self.m0 + math.ceil((now - self.m0) / self.bar_s + 1e-9) * self.bar_s   # after a count-in to the bar line
        self.run = {'lesson': n, 'kind': kind, 't0': t0, 'spb': spb, 'bars': bars, 'exp': exp, 'scored': 0,
                    'tot': [0] * 6, 'last': (0, 0), 'name': L['name']}
        self.event(10, 4 | (n - 1) << 3 | kind << 8)

    def score(self):
        r = self.run
        done = int((self.now() - r['t0']) / self.bar_s) if self.now() >= r['t0'] else 0
        while r['scored'] < done:
            b = r['scored']
            a, z = r['t0'] + b * self.bar_s, r['t0'] + (b + 1) * self.bar_s
            n = sum(1 for t, loc in self.hits if a - 0.05 <= t < z - 0.05)
            e = r['exp'][b % r['bars']]
            on, wrong = min(n, e), max(0, n - e)
            for i, v in enumerate((1, on, 0, 0, wrong, e)):
                r['tot'][i] += v
            r['last'] = (on, e)
            r['scored'] += 1

    def step(self):
        r = self.run
        if not r or self.now() < r['t0']:
            return 127
        return int((self.now() - r['t0']) / (self.bar_s / r['spb'])) % (r['spb'] * r['bars'])

    # hits
    def hit(self, loc, vel=90, t=None):
        """A hit at t (default now), counted against the metronome as 0.4A does: its 16th and surplus."""
        t = self.now() if t is None else t
        self.hits.append((t, loc))
        if not self.sw['stream']:
            return
        counted = 1 if self.sw['metro'] else 0
        s16 = self.bar_s / (4 * self.beats)
        k = round((t - self.m0) / s16)
        sur = round((t - (self.m0 + k * s16)) * 1000)
        count = k % (4 * self.beats)
        tol = W.tolerance(self.tempo)
        flags = counted | ((abs(sur) > tol) << 1 if counted else 0)
        self.put(frm('h', loc, vel, 0, flags, count if counted else 0, *u14((sur if counted else 0) + 512)), t)

    # the commands
    def transact(self, msg, cmd=None, n=1, wait=1.0):
        if self.gone:
            raise OSError(19, 'No such device')
        self.raw.append(bytes(msg))
        c, d = msg[3], list(msg[4:-1])
        name = C.CMDNAME.get(c, c)
        self.cmds.append((name, d))
        out = [frm('r', c, *self.reply(name, d))]
        if name == 'kits':
            start, cnt = d
            sel = self.kits[start - 1:start - 1 + cnt]
            out = [frm('r', c, 0, len(self.kits), start, len(sel))] + \
                  [frm('r', c, 0x7F, start + i, int(start + i > 10), *nm(k, 12)) for i, k in enumerate(sel)]
        elif name == 'tlist':
            out = [frm('r', c, 0, len(self.lessons), 0)] + \
                  [frm('r', c, 0x7F, L['number'], int(bool(L['error'])), *nm(L['name'], 16)) for L in self.lessons]
        for m in out:
            self.put(m)
        return out

    def reply(self, name, d):
        """-> [status, data...]"""
        q = not d or d[0] == C.QUERY
        if name == 'hello':
            return [0, 1] + u14(0x0417) + list(b'0.17')
        if name == 'state':
            flags = self.sw['stream'] | self.sw['events'] << 1 | self.sw['transport'] << 2
            return [0, self.kit, int(self.kit > 10), self.sw['lock'], self.sw['boost'], self.sw['grid'], self.sw['metro']] + \
                u14(self.tempo) + [self.beats, 0, 2, 2] + u14(0) + [0, 0, 0, 1, 1, 0, 4, 0] + self.uptime() + [flags] + \
                nm(self.kits[self.kit - 1], 12) + nm('', 12) + [self.sw['mirror'], self.g[17], self.g[18], self.g[19],
                                                               self.g[20], 0, 0, 0] + u14(8192) + [0] + u14(8192)
        if name == 'getglob':
            return [0, len(self.g)] + sum((u14(v) for v in self.g), [])
        if name == 'setglob':
            i, v = d[0], d[1] << 7 | d[2]
            if not 1 <= i <= len(self.g):
                return [3]
            self.g[i - 1] = v
            return [0, i] + u14(v)
        if name == 'getpad':
            loc = d[0]
            return [0, loc, 64, 6, 10, 64, 0, PAD_NOTES[loc], 0, 0, 0, 127, 0, 127, 0]
        if name == 'tstate':
            r = self.run
            if r:
                self.score()
                L = self.lessons[r['lesson'] - 1]
                on, e = r['last']
                data = [4, r['lesson'], len(self.lessons), r['kind'], 0] + u14(0) + u14(self.tempo) + \
                    u14(L['bpm_start']) + u14(L['bpm_goal']) + [self.beats, r['spb'], r['bars'], self.step(), on, e] + \
                    sum((u14(v) for v in r['tot']), []) + [0, 0, 0, 0] + nm(L['name'], 16) + [0, 0, 0] + u14(0)
            else:
                data = [0, 0, len(self.lessons), 0, 0] + u14(0) + u14(self.tempo) + u14(0) + u14(0) + \
                    [self.beats, 0, 0, 127, 0, 0] + [0] * 12 + [0] * 4 + nm('', 16) + [0, 0, 0] + u14(0)
            return [0] + data
        if name in self.sw:
            if not q:
                self.sw[name] = d[0]
                if name == 'metro' and d[0]:
                    self.m0 = self.now()
            return [0, self.sw[name]]
        if name == 'tempo':
            if d:
                bpm = d[0] << 7 | d[1]
                if not 30 <= bpm <= 280:
                    return [3]
                self.retempo(bpm)
            return [0] + u14(self.tempo)
        if name == 'tstep':
            self.retempo(min(280, max(30, self.tempo + (1 if d[0] else -1))))
            return [0] + u14(self.tempo)
        if name in ('kit', 'kitnext', 'kitprev'):
            k = d[0] if name == 'kit' else self.kit + (1 if name == 'kitnext' else -1)
            if not 1 <= k <= len(self.kits):
                return [3]
            self.kit = k
            self.event(1, k)
            return [0, k]
        if name == 'tstart':
            n, kind = d[0], (d[1] if len(d) > 1 else 0)
            if not 1 <= n <= len(self.lessons):
                return [5]
            if kind > 3:
                return [3]
            self.train_start(n, kind)
            return [0, n]
        if name == 'tstop':
            self.run = None
            self.event(10, 0)
            return [0]
        return [1]


# --- helpers ------------------------------------------------------------------------------------------------------------

class Opener:
    """Hands out the units of a test in turn; None while 'unplugged'."""
    def __init__(self, *units): self.units, self.plugged = list(units), True
    def __call__(self):
        if not self.plugged or not self.units:
            return None
        return self.units.pop(0)


class Events:
    """An SSE reader on its own thread: every event of /events in .got."""
    def __init__(self, port):
        self.got = []
        self.c = http.client.HTTPConnection('127.0.0.1', port, timeout=10)
        self.c.request('GET', '/events')
        self.r = self.c.getresponse()
        self.ctype = self.r.getheader('Content-Type')
        threading.Thread(target=self.read, daemon=True).start()

    def read(self):
        try:
            for line in self.r:
                if line.startswith(b'data: '):
                    self.got.append(json.loads(line[6:]))
        except (OSError, ValueError):
            pass

    def wait(self, pred, timeout=3.0):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            for e in list(self.got):
                if pred(e):
                    return e
            time.sleep(0.01)
        return None

    def of(self, kind): return [e for e in list(self.got) if e['type'] == kind]
    def close(self): self.c.close()


def post(port, path, body=None):
    c = http.client.HTTPConnection('127.0.0.1', port, timeout=10)
    c.request('POST', path, json.dumps(body or {}), {'Content-Type': 'application/json'})
    r = c.getresponse()
    out = (r.status, json.loads(r.read()))
    c.close()
    return out


def get(port, path):
    c = http.client.HTTPConnection('127.0.0.1', port, timeout=10)
    c.request('GET', path)
    r = c.getresponse()
    out = (r.status, r.getheader('Content-Type'), r.read())
    c.close()
    return out


def setup(units, log=None, coach=None, speak=None):
    hub = W.Hub()
    op = Opener(*units)
    link = W.Link(hub, op, log, coach, out=lambda t: None, lessons=LESSONS, speak=speak)
    app = W.App(hub, link, os.path.join(ROOT, 'web'), LESSONS, log)
    srv = W.serve(app, '127.0.0.1', 0)
    return hub, op, link, srv, srv.server_address[1]


def advance(link, unit, seconds, dt=0.02, hits=()):
    """Run the link for `seconds` of the fake unit's time; hits [(t, loc)] are played as their time comes."""
    hits = sorted(hits)
    end = unit.now() + seconds
    while unit.now() < end:
        while hits and hits[0][0] <= unit.now():
            t, loc = hits.pop(0)[:2]
            unit.hit(loc, 90, t)
        link.step()
        unit.sleep(dt)


def lesson_hits(unit, bars, off=lambda b, i: 0.0, first=0):
    """The notes of the run's lesson for `bars` bars from bar `first`, as (time, loc), off(bar, step) ms off."""
    r, L = unit.run, unit.lessons[unit.run['lesson'] - 1]
    loc = {'HH': 15, 'SN': 7, 'KK': 6, 'KP': 12, 'CR': 1, 'RD': 2, 'T1': 3, 'T2': 4, 'FT': 5}
    step_s = unit.bar_s / r['spb']
    out = []
    for b in range(first, first + bars):
        for j in range(r['spb']):
            i = (b * r['spb'] + j) % (r['spb'] * r['bars'])
            for role, cells in L['rows'].items():
                if cells[i % L['steps']] not in '-.':
                    out.append((r['t0'] + (b * r['spb'] + j) * step_s + off(b, j) / 1000.0, loc[role]))
    return out


GROOVES = {'rock': {'HH': [0, 2, 4, 6, 8, 10, 12, 14], 'SN': [4, 12], 'KK': [0, 8]},
           'half': {'HH': [0, 2, 4, 6, 8, 10, 12, 14], 'SN': [8], 'KK': [0]},
           'four': {'HH': [2, 6, 10, 14], 'SN': [4, 12], 'KK': [0, 4, 8, 12]},
           'fill': {'HH': [0, 2, 4, 6, 8, 10, 12, 14], 'SN': [4, 12], 'KK': [0, 8]}}
GLOC = {'HH': 15, 'SN': 7, 'KK': 6, 'T1': 3, 'FT': 5}


def groove_hits(name, bpm, bars, t0=100.0, jitter=0.012, doubles=0.0, seed=1, fill_every=0, drop=0.0, vel=(75, 105)):
    """A groove played `bars` bars from t0: (t, loc, vel), with Gaussian jitter (s), a share of doubled hits 25-50 ms
    after the first, notes left out, and every `fill_every`-th bar a tom fill in its second half."""
    rnd = random.Random(seed)
    step = 60.0 / bpm / 4
    out = []
    for b in range(bars):
        pat = GROOVES[name]
        if fill_every and b % fill_every == fill_every - 1:
            pat = {'HH': [0, 2, 4, 6], 'SN': [4], 'KK': [0], 'T1': [8, 10], 'FT': [12, 14]}
        for r, steps in pat.items():
            for s in steps:
                if rnd.random() < drop:
                    continue
                t = t0 + (b * 16 + s) * step + rnd.gauss(0, jitter)
                v = rnd.randint(*vel)
                out.append((t, GLOC[r], v))
                if rnd.random() < doubles:
                    out.append((t + rnd.uniform(0.025, 0.05), GLOC[r], v - 20))
    return sorted(out)


def run_jam(jam, hits, until=None, dt=0.02):
    """Feed hits to a Jam in time order and tick it; -> the analyses."""
    res = []
    now = hits[0][0] - 0.1
    end = until or hits[-1][0] + 1.0
    i = 0
    while now < end:
        while i < len(hits) and hits[i][0] <= now:
            t, loc, v = hits[i]
            jam.hit(t, loc, v)
            i += 1
        r = jam.tick(now)
        if r:
            res.append(r)
        now += dt
    return res


# --- the tests ------------------------------------------------------------------------------------------------------------

def test_lessons():
    check('lessons: 24 starter lessons, all good', (len(LESSONS), [L['file'] for L in LESSONS if L['error']]), (24, []))
    table = {}
    for line in open(os.path.join(ROOT, 'docs', 'lessons.md')):
        cols = [c.strip(' `') for c in line.strip().strip('|').split('|')]
        if len(cols) == 6 and cols[0].endswith('.TXT') and ',' in cols[5]:
            table[cols[0]] = (cols[1], tuple(int(x) for x in cols[5].split(',')))
    got = {L['file']: (L['name'], tuple(W.expand(L, n)['bars'] for n in ('1/4', '1/8', '1/16'))) for L in LESSONS}
    check('lessons: names and bars at 1/4, 1/8, 1/16 as in the docs table', got, table)
    L12 = LESSONS[11]
    check('lesson 12 parsed: rows, grid, tempo', (L12['rows'], L12['grid'], L12['bpm_start'], L12['bpm_goal'], L12['bars']),
          ({'HH': 'xxxxxxxx', 'SN': '--x---x-', 'KK': 'x---x---'}, 8, 40, 90, 1))
    check('lesson parse errors: a bad cell, an unknown role, rows differ, a hi-hat cell off HH',
          [W.parse_lesson(t)['error'] for t in ('SN : xxq-', 'ZZ : x---', 'SN : x---\nKK : x-', 'SN : o---')],
          ["bad cell 'q' (line 1)", 'unknown name ZZ (line 1)', 'rows differ', "bad cell 'o' (line 1)"])
    check('lesson: spaces around = and :, NAME last, bars marked with |, a row continued',
          (lambda L: (L['name'], L['beats'], L['grid'], L['rows']))(
              W.parse_lesson('sig = 3/4 GRID=6 NAME = waltz  \n sn: x-x | -x-\nSN : xxxxxx')),
          ('waltz', 3, 6, {'SN': 'x-x-x-xxxxxx'}))
    check('advanced lessons parse too', [L['error'] for L in W.load_lessons(os.path.join(ROOT, 'lessons', 'advanced'))],
          [None] * 6)
    check('windows at 60 and 120 BPM: GENTLE 200/120, EASY 100/60, NORMAL 50/44, TIGHT 25/22',
          [(round(W.window_ms(w, 60)), round(W.window_ms(w, 120))) for w in ('GENTLE', 'EASY', 'NORMAL', 'TIGHT')],
          [(200, 120), (100, 60), (50, 44), (25, 22)])
    check('a window is never over half a step', W.window_ms('GENTLE', 60, 250), 125)
    check('verdicts: on the click, near (it counts), loose (no fail)', [W.verdict(x, 100, 50) for x in (0, -50, 80, -101, 300)],
          ['on', 'on', 'near', 'loose', 'loose'])


def test_server():
    u = FakeUnit()
    hub, op, link, srv, port = setup([u])
    ev = Events(port)
    check('SSE: text/event-stream', ev.ctype, 'text/event-stream')
    check('connect: the unit answers', link.connect(), True)
    check('connect: hit stream switched on, events left on', (u.sw['stream'], u.sw['events']), (1, 1))
    st = ev.wait(lambda e: e['type'] == 'status' and e['online'])
    check('SSE: status online with the version', (bool(st), st and st['version']), (True, '0.17'))
    s = ev.wait(lambda e: e['type'] == 'state')
    check('SSE: state: kit, tempo, window, notes, help switches, receive channel',
          s and (s['kit_name'], s['tempo'], s['window'], s['notes'], s['pulse'], s['accent'], s['dropout'], s['rx_channel']),
          ('MULDJORD', 60, 'GENTLE', 'AS WRITTEN', 1, 1, 0, 16))
    k = ev.wait(lambda e: e['type'] == 'kits')
    check('SSE: the kit list', k and [x['name'] for x in k['kits']][:3] + [len(k['kits'])], ['BIGRUSTY', 'DRSKIT', 'MULDJORD', 11])
    ul = ev.wait(lambda e: e['type'] == 'unit_lessons')
    check('SSE: the unit\'s lesson list', ul and (len(ul['lessons']), ul['lessons'][0]['name']), (24, 'SINGLES L . R .'))
    check('connect: each pad\'s note read for "Hear it", its role from the note (closed hat first)', link.pad_notes,
          {'CR': 49, 'RD': 51, 'T1': 48, 'T2': 45, 'FT': 43, 'KK': 36, 'SN': 38, 'HH': 42})
    check('connect: roles from the kit\'s notes, not from pad numbers', (link.loc_role[1], link.loc_role[6], link.loc_role[15]),
          ('CR', 'KK', 'HH'))
    se = ev.wait(lambda e: e['type'] == 'settings')
    check('SSE: settings: voice on, calm, no speaker, no AI', se and (se['voice'], se['often'], se['speech'], se['ai_available']),
          (True, 'calm', False, False))

    u.hit(7, 100)
    link.step()
    h = ev.wait(lambda e: e['type'] == 'hit')
    check('SSE: a hit: pad 7, the snare, its velocity, not timed (metronome off)',
          h and (h['loc'], h['role'], h['vel'], h['counted'], 'step' in h), (7, 'SN', 100, False, False))

    def sent(path, body):
        u.raw.clear()
        code, out = post(port, path, body)
        cmds = [r for r in u.raw if r[3] not in (C.CMD['state'], C.CMD['getglob'], C.CMD['tstate'], C.CMD['getpad'])]
        return code, out.get('ok'), [C.tohex(m) for m in cmds]
    H = lambda *a: C.tohex(C.build(*a))
    check('POST notes 1/8 -> set global 22 = 2', sent('/api/notes', {'value': '1/8'}), (200, True, [H('setglob', 22, 0, 2)]))
    check('POST window easy -> set global 18 = 0', sent('/api/window', {'value': 'easy'}), (200, True, [H('setglob', 18, 0, 0)]))
    check('POST window gentle -> set global 18 = 3', sent('/api/window', {'value': 'gentle'}), (200, True, [H('setglob', 18, 0, 3)]))
    check('POST help dropout on / accent off -> globals 21, 20 (accent kept as an off flag)',
          (sent('/api/help', {'name': 'dropout', 'on': True}), sent('/api/help', {'name': 'accent', 'on': False})),
          ((200, True, [H('setglob', 21, 0, 1)]), (200, True, [H('setglob', 20, 0, 1)])))
    check('POST metro on -> 20 01', sent('/api/metro', {'on': True}), (200, True, [H('metro', 1)]))
    check('POST tempo 72 -> 21 u14', sent('/api/tempo', {'bpm': 72}), (200, True, [H('tempo', 0, 72)]))
    check('POST tempo step +1 / -1 -> 22 01 / 22 00', (sent('/api/tempo', {'step': 1}), sent('/api/tempo', {'step': -1})),
          ((200, True, [H('tstep', 1)]), (200, True, [H('tstep', 0)])))
    check('POST boost full / off -> 30 02 / 30 00', (sent('/api/boost', {'value': 'full'}), sent('/api/boost', {'value': 'off'})),
          ((200, True, [H('boost', 2)]), (200, True, [H('boost', 0)])))
    check('POST kit 5 -> 10 05; kit step +1 -> 12', (sent('/api/kit', {'number': 5}), sent('/api/kit', {'step': 1})),
          ((200, True, [H('kit', 5)]), (200, True, [H('kitnext')])))
    check('POST train/start lesson 3, graduation, 1/4, 44 BPM -> NOTES, 61 03 02, tempo',
          sent('/api/train/start', {'lesson': 3, 'kind': 'grad', 'notes': '1/4', 'bpm': 44}),
          (200, True, [H('setglob', 22, 0, 1), H('tstart', 3, 2), H('tempo', 0, 44)]))
    check('POST train/stop -> 62', sent('/api/train/stop', {}), (200, True, [H('tstop')]))
    check('POST train/start guided sends no kind byte', sent('/api/train/start', {'lesson': 12})[2], [H('tstart', 12)])
    post(port, '/api/train/stop')
    check('POST coach: voice off, more often: no SysEx, settings change',
          (sent('/api/coach', {'voice': False, 'often': 'more'})[:3:2], link.voice, link.jam.every), ((200, []), False, 1))
    post(port, '/api/coach', {'voice': True, 'often': 'calm'})
    check('bad input: 400, nothing sent', (sent('/api/train/start', {'lesson': 1, 'kind': 'fast'}), sent('/api/tempo', {'bpm': 500}),
          sent('/api/notes', {'value': '1/3'}), sent('/api/help', {'name': 'volume', 'on': 1})),
          ((400, False, []), (400, False, []), (400, False, []), (400, False, [])))
    check('an unknown command: 404', post(port, '/api/selfdestruct', {})[0], 404)
    code, out = post(port, '/api/train/start', {'lesson': 30})
    check('a NAK comes back as 409 with the reason', (code, out['ok'], 'not found' in out['error']), (409, False, True))

    # a guided run of lesson 12: the grid's clock, hits placed on their steps, bar scores
    ev.got.clear()
    u.sleep(0.37)
    post(port, '/api/notes', {'value': 'as_written'})
    check('start lesson 12 guided', post(port, '/api/train/start', {'lesson': 12})[0], 200)
    t = ev.wait(lambda e: e['type'] == 'train' and e['mode'] == 'run')
    check('SSE: train: run, lesson 12, its file, 8 steps a bar, the window in ms',
          t and (t['lesson'], t['file'], t['name'], t['kind'], t['steps_per_bar'], t['bars'], t['window_ms']),
          (12, 12, 'BASIC ROCK', 'guided', 8, 1, 227))
    advance(link, u, u.run['t0'] - u.now() + 1.6)          # the count-in and two steps of bar 0, no hits
    c = ev.wait(lambda e: e['type'] == 'clock')
    d = c and ((c['bar_start'] / 1000.0 - link.ms(u.run['t0']) / 1000.0) % u.bar_s)
    check('SSE: clock from the trainer\'s step before any hit: within 0.12 s of the bar line, 8 steps a bar',
          c and (min(d, u.bar_s - d) < 0.12, c['steps_per_bar'], c['bars']), (True, 8, 1))
    offs = {0: 0, 1: 30, 2: -150, 3: 300}
    hits = lesson_hits(u, 4, off=lambda b, j: offs.get(j, 0) if b == 1 else 10, first=1)
    advance(link, u, u.run['t0'] + 5 * u.bar_s + 0.3 - u.now(), hits=hits)
    time.sleep(0.3)
    hs = [e for e in ev.of('hit') if 'step' in e]
    check('hits during the run carry a step, an offset and a calm verdict', len(hs), len(hits))
    first = {}
    for e in hs[:7]:
        first.setdefault(e['step'], (round(e['offset_ms']), e['verdict']))
    check('bar 1: +30 and -150 ms on time (window 227 ms at 40 BPM), 300 ms late on step 3 near',
          (first.get(1), first.get(2), first.get(3)), ((30, 'on'), (-150, 'near'), (300, 'loose')))
    later = [(e['step'], round(e['offset_ms']), e['verdict']) for e in hs if abs(e['offset_ms'] - 10) < 1][:3]
    check('later bars: each hit on its step, 10 ms late, on time', [x[1:] for x in later], [(10, 'on')] * 3)
    bars = ev.of('bar')
    check('SSE: a bar event a bar, good bars counted', (len(bars) >= 4, bars[-1]['good'], bars[-1]['good_bars'] >= 3),
          (True, True, True))
    r = ev.wait(lambda e: e['type'] == 'run' and e.get('active') and e['bars'] >= 4)
    check('SSE: the run so far: bars, good bars, streak', r and (r['name'], r['good_bars'] >= 3, r['streak'] >= 3),
          ('BASIC ROCK', True, True))
    check('no jam analysis during a lesson', [e for e in ev.of('jam')], [])

    u.run['kind'] = 2
    link.t_train = 0
    advance(link, u, 0.3)
    u.retempo(42)
    advance(link, u, 0.3)
    n = ev.wait(lambda e: e['type'] == 'news')
    check('SSE: news when graduation raises the tempo', n and n['text'], 'Tempo up to 42. Nice work.')
    post(port, '/api/train/stop')
    advance(link, u, 0.3)
    end = ev.wait(lambda e: e['type'] == 'run_end')
    check('stop: run_end with the record', end and (end['record']['name'], end['record']['bars'] >= 4,
          end['record']['good_bars'] >= 3, end['record']['bpm_top']), ('BASIC ROCK', True, True, 42))

    # Practice's "Slower" is a tempo 4 down, "Easier" a restart with the longer note value
    post(port, '/api/notes', {'value': '1/8'})
    post(port, '/api/train/start', {'lesson': 5, 'notes': '1/8'})
    u.raw.clear()
    post(port, '/api/tempo', {'bpm': u.tempo - 4})
    post(port, '/api/train/start', {'lesson': 5, 'notes': '1/4', 'bpm': 36})
    check('Slower (tempo 36), Easier (NOTES 1/4 and a restart at the same tempo)',
          [C.tohex(m) for m in u.raw if m[3] in (C.CMD['tempo'], C.CMD['setglob'], C.CMD['tstart'])],
          [H('tempo', 0, 36), H('setglob', 22, 0, 1), H('tstart', 5), H('tempo', 0, 36)])
    post(port, '/api/train/stop')
    ev.close()
    stop_all(srv, link, hub)


def test_log_and_files():
    d = tempfile.mkdtemp(prefix='spadweb-test-')
    log = os.path.join(d, 'log.jsonl')
    u = FakeUnit()
    hub, op, link, srv, port = setup([u], log=log)
    link.connect()
    post(port, '/api/train/start', {'lesson': 1})
    link.step()
    u.sleep(12)
    link.t_train = 0
    link.step()
    post(port, '/api/train/stop')
    recs = [r for r in map(json.loads, open(log)) if not r.get('type')]
    check('--log: a JSON line a run (lesson, notes, seconds)', [(r['lesson'], r['name'], r['notes'], r['seconds'] >= 0) for r in recs],
          [(1, 'SINGLES L . R .', 'AS WRITTEN', True)])
    code, ctype, body = get(port, '/api/progress')
    check('GET /api/progress: the records', (code, [r['id'] for r in json.loads(body)['records']]), (200, [recs[0]['id']]))
    code, ctype, body = get(port, '/api/plan')
    p = json.loads(body)
    check('GET /api/plan: warm-up, rudiment, groove, jam', (code, [s.get('lesson') for s in p['steps']], p['steps'][-1]['type']),
          (200, [1, 1, 10, None], 'jam'))
    code, ctype, body = get(port, '/')
    check('GET /: the page, full screen on the Home Screen', (code, ctype.startswith('text/html'),
          b'apple-mobile-web-app-capable' in body, b'apple-touch-icon' in body, b'manifest.webmanifest' in body),
          (200, True, True, True, True))
    check('GET manifest, service worker, script, icon', [get(port, p)[:2] for p in ('/manifest.webmanifest', '/sw.js', '/app.js', '/icons/icon-192.png')],
          [(200, 'application/manifest+json'), (200, 'text/javascript; charset=utf-8'), (200, 'text/javascript; charset=utf-8'),
           (200, 'image/png')])
    check('no way out of web/', [get(port, p)[0] for p in ('/../firmware/spadweb.py', '/%2e%2e/README.md', '/nope.html')],
          [404, 404, 404])
    code, ctype, body = get(port, '/api/lessons')
    j = json.loads(body)
    check('GET /api/lessons: 24 with rows for the grid', (code, len(j['lessons']), j['lessons'][11]['rows']['SN']), (200, 24, '--x---x-'))
    stop_all(srv, link, hub)


def test_plan():
    def rec(n, notes, good, bars=10, kind='guided', day='2026-12-20', sec=300):
        return {'file': n, 'lesson': n, 'notes': notes, 'good_bars': good, 'bars': bars, 'kind': kind, 'day': day,
                'seconds': sec, 'bpm_top': 44}
    P = lambda recs, today='2026-12-27': W.make_plan(recs, LESSONS, today)
    p = P([])
    check('plan, nothing played: lesson 1 at 1/4 twice (warm-up, then the lesson), lesson 10, jam; no hints',
          [(s.get('lesson'), s.get('notes'), s.get('kind'), s['hint']) for s in p['steps']],
          [(1, '1/4', 'guided', None), (1, '1/4', 'guided', None), (10, 'as_written', 'guided', None), (None, None, None, None)])
    p = P([rec(1, '1/4', 8), rec(1, '1/4', 9)])
    check('plan: 1/4 went well twice: suggests 1/8 but keeps 1/4', (p['steps'][1]['notes'], p['steps'][1]['hint']['text'],
          p['steps'][1]['hint']['notes']), ('1/4', '1/4 went well twice. Try 1/8?', '1/8'))
    p = P([rec(1, '1/4', 8), rec(1, '1/4', 9), rec(1, '1/8', 3)])
    check('plan: once 1/8 was chosen, the lesson stays at 1/8 (no hint until it goes well twice)',
          (p['steps'][1]['notes'], p['steps'][1]['hint']), ('1/8', None))
    p = P([rec(1, '1/16', 9), rec(1, '1/16', 9), rec(2, '1/4', 3)])
    check('plan: a rudiment done at 1/16 twice moves the plan to the next, the warm-up to the one before',
          (p['steps'][0]['lesson'], p['steps'][1]['lesson']), (1, 2))
    p = P([rec(2, '1/16', 9), rec(2, '1/16', 9)] + [rec(1, '1/16', 9)] * 2 + [rec(2, '1/16', 2)])
    check('plan: a bad run does not count against good ones', p['steps'][1]['lesson'], 3)
    p = P([rec(10, 'AS WRITTEN', 9), rec(10, 'AS WRITTEN', 8)])
    check('plan: the groove went well twice in Guided: suggests Graduation, keeps Guided',
          (p['steps'][2]['kind'], p['steps'][2]['hint']['kind']), ('guided', 'grad'))
    p = P([rec(1, '1/4', 2, day='2026-12-27', sec=120), rec(1, '1/4', 5, day='2026-12-26', sec=600)])
    check('plan: a step played today is done; yesterday and the week summed',
          (p['steps'][0]['done'], p['yesterday'], p['week']), (True, {'minutes': 10, 'good_bars': 5, 'bpm': 44},
                                                              {'days': 2, 'minutes': 12}))


def test_reconnect():
    u1, u2 = FakeUnit(), FakeUnit()
    hub, op, link, srv, port = setup([u1, u2])
    ev = Events(port)
    link.connect()
    post(port, '/api/train/start', {'lesson': 12})
    u1.gone = True
    op.plugged = False
    try:
        link.step()
        gone = None
    except W.Offline as e:
        gone = str(e)
        link.drop(gone)
    check('unplugged: step() raises Offline', gone is not None, True)
    off = ev.wait(lambda e: e['type'] == 'status' and not e['online'])
    check('SSE: status offline, with why', bool(off and off['why']), True)
    check('a command while offline: 503', post(port, '/api/metro', {'on': True})[0], 503)
    check('the port waited for: still offline while unplugged', (link.connect(), link.online), (False, False))
    op.plugged = True
    check('plugged in again: online', link.connect(), True)
    check('the new unit has the stream on', u2.sw['stream'], 1)
    check('SSE: online again', bool(ev.wait(lambda e: e['type'] == 'status' and e['online'] and e['ts'] >= off['ts'])), True)
    check('commands work again', post(port, '/api/metro', {'on': True})[0], 200)
    ev.close()
    stop_all(srv, link, hub)

    u3, u4 = FakeUnit(real=True), FakeUnit(real=True)
    hub, op, link, srv, port = setup([u3, u4])
    link.BEAT_EVERY, link.RETRY_EVERY = 0.2, 0.2
    ev = Events(port)
    threading.Thread(target=link.run, daemon=True).start()
    ok1 = ev.wait(lambda e: e['type'] == 'status' and e['online'])
    u3.gone = True
    off = ev.wait(lambda e: e['type'] == 'status' and not e['online'] and ok1 and e['ts'] >= ok1['ts'], 4)
    ok2 = ev.wait(lambda e: e['type'] == 'status' and e['online'] and off and e['ts'] >= off['ts'] and e is not ok1, 4)
    check('run(): online, offline when the unit goes, online again with the next one',
          (bool(ok1), bool(off), bool(ok2), u4.sw['stream']), (True, True, True, 1))
    ev.close()
    stop_all(srv, link, hub)


def test_coach():
    import spadcoach as K
    u = FakeUnit()
    said = []
    hub = W.Hub()
    coach = W.CoachHost(hub, every=3, out=lambda t: None)
    link = W.Link(hub, Opener(u), None, coach, out=lambda t: None, lessons=LESSONS, speak=said.append)
    q = hub.subscribe()
    check('coach: connect with the coach attached; it leaves the metronome alone', (link.connect(), u.sw['metro']), (True, 0))
    link.command('train/start', {'lesson': 12})
    advance(link, u, u.run['t0'] - u.now() + 0.05)
    advance(link, u, 6 * u.bar_s + 0.5, hits=lesson_hits(u, 6))
    tips = [e for e in iter(lambda: q.get() if not q.empty() else None, None) if e['type'] == 'tip']
    check('coach: lesson tips on the page, the same words spoken', ([t['by'] for t in tips][:1], [t['text'] for t in tips] == said,
          len(said) >= 1), (['coach'], True, True))
    check('coach: gentle: the first words are encouraging', said[0] in K.ENCOURAGE + list(K.GENTLE_STREAK.values()), True)
    link.command('coach', {'voice': False})
    n = len(said)
    link.say('quiet please')
    check('coach: voice off: tips on the page only', len(said), n)
    link.close()
    check('coach: stop puts the stream back off', u.sw['stream'], 0)


def test_jam():
    # the pulse
    for bpm, jit, dbl, name in ((72, 0.012, 0.0, 'rock 72'), (60, 0.02, 0.15, 'rock 60, jitter 20 ms, 15 % doubles'),
                                (96, 0.01, 0.0, 'rock 96'), (45, 0.025, 0.1, 'half time 45, jitter'),
                                (120, 0.008, 0.0, 'four on the floor 120')):
        g = 'half' if 'half' in name else 'four' if 'four' in name else 'rock'
        got = run_jam(J.Jam(LESSONS), groove_hits(g, bpm, 8, jitter=jit, doubles=dbl))[-1]['tempo']
        check('tempo inferred within 2 BPM: %s' % name, (round(got) if abs(got - bpm) >= 2 else bpm), bpm)
    hs = groove_hits('rock', 72, 8, jitter=0.03, seed=3)
    check('a looser player reads as less steady', J.steady_word(J.infer_tempo(J.onsets([(t, J.ROLE[l], v) for t, l, v in hs]))[2]),
          'free')
    jam = J.Jam(LESSONS)
    for t, l, v in [(1.0, 7, 90), (1.03, 7, 70), (1.2, 7, 90), (1.21, 15, 90)]:
        jam.hit(t, l, v)
    check('a double on one pad within 60 ms is dropped; two pads at once are both kept',
          [(round(t, 2), r) for t, r, *_ in jam.hits], [(1.0, 'SN'), (1.2, 'SN'), (1.21, 'HH')])

    # phrases, the groove and its name
    res = run_jam(J.Jam(LESSONS), groove_hits('rock', 72, 10, doubles=0.1))
    r = res[-1]
    check('rock at 72: about 72, steady, a 1-bar phrase, named, like lesson 12',
          (r['bpm'], r['steady'], r['phrase'], r['groove']['name'], r['groove']['like_lesson'], r['groove']['rows']),
          (72, 'steady', 1, 'Rock beat', 12, {'HH': 'x-x-x-x-x-x-x-x-', 'SN': '----x-------x---', 'KK': 'x-------x-------'}))
    r = run_jam(J.Jam(LESSONS), groove_hits('rock', 72, 10, drop=0.06, seed=5))[-1]
    check('a note left out here and there: still the same groove', (r['phrase'], r['groove']['name']), (1, 'Rock beat'))
    r = run_jam(J.Jam(LESSONS), groove_hits('half', 70, 10))[-1]
    check('half time named', (r['groove']['name'], r['groove']['like_lesson']), ('Half time', 17))
    r = run_jam(J.Jam(LESSONS), groove_hits('four', 110, 10))[-1]
    check('four on the floor named', r['groove']['name'], 'Four on the floor')
    r = run_jam(J.Jam(LESSONS), groove_hits('fill', 72, 12, fill_every=2))[-1]
    fill = '--------x-x-----'
    check('a groove with a fill every 2nd bar: a 2-bar phrase, the fill in one of its bars',
          (r['phrase'], r['groove']['steps'], r['groove']['rows'].get('T1') in (fill + '-' * 16, '-' * 16 + fill)), (2, 32, True))
    r = run_jam(J.Jam(LESSONS), groove_hits('fill', 72, 16, fill_every=4))[-1]
    check('a fill every 4th bar: a 4-bar phrase', r['phrase'], 4)
    hs = [(t + (0.06 if l == 15 and round((t - 100.0) / (60 / 72 / 4)) % 4 == 2 else 0), l, v)
          for t, l, v in groove_hits('rock', 72, 10, jitter=0.005)]
    r = run_jam(J.Jam(LESSONS), sorted(hs))[-1]
    check('hi-hat late on the &s: said calmly', r['stats']['HH']['words'], 'a touch behind on the &s')

    # with the metronome: the unit's count and surplus place the hits, no inference
    jam = J.Jam(LESSONS)
    jam.set_metro(True, 80)
    step = 60 / 80 / 4
    for t, l, v in groove_hits('rock', 80, 8, t0=50.0, jitter=0.0):
        k = round((t - 50.0) / step)
        jam.hit(t + 0.02, l, v, True, k % 16, 20)
    r = jam.tick(50.0 + 8 * 16 * step + 0.2)
    check('metronome on: tempo and bar line from the unit', (r['source'], r['bpm'], r['groove']['name']), ('metronome', 80, 'Rock beat'))

    # suggestions: something good first, never the same words twice, at most one every two phrases
    jam = J.Jam(LESSONS, every=2)
    res = run_jam(jam, groove_hits('rock', 72, 24, seed=9))
    tips = [r['suggestion'] for r in res if r.get('suggestion')]
    check('suggestions: the first one is praise', tips[0]['kind'], 'praise')
    check('suggestions: never the same words twice', len({t['text'] for t in tips}), len(tips))
    bars = [i for i, r in enumerate(res) if r.get('suggestion')]
    check('suggestions: at least 4 bars apart', all(b - a >= 4 for a, b in zip(bars, bars[1:])), True)
    v = res[-1]['variation']
    check('a variation once the groove repeats: one note, checked', (v['text'], v['by'], J.validate_variation(res[-1]['groove']['rows'], v['rows'])[0]),
          ('Kick on the & of 3', 'rules', True))

    # variations are checked before they are shown
    G = {'HH': 'x-x-x-x-x-x-x-x-', 'SN': '----x-------x---', 'KK': 'x-------x-------'}
    V = lambda **kw: dict(G, **kw)
    check('validate: one note added', J.validate_variation(G, V(KK='x-------x-x-----')),
          (True, {'step': 10, 'role': 'KK', 'added': True}))
    check('validate: one note removed', J.validate_variation(G, V(HH='x-x-x-x-x-x-x---'))[0], True)
    check('validate: refused: two changes, no change, wrong length, unknown pad, bad cell, three hands',
          [J.validate_variation(G, x)[1] for x in (V(KK='x-x-----x-x-----'), dict(G), V(KK='x---'), V(ZZ='x' * 16),
                                                  V(KK='x-------x-q-----'), V(T1='----x-----------'))],
          ['2 changes, not one', '0 changes, not one', 'not 16 steps', 'unknown pad ZZ', 'bad cell', 'more than two hands at once'])
    G2 = {'HH': G['HH'] * 2, 'SN': G['SN'] * 2, 'KK': G['KK'] * 2}
    check('validate: in a 2-bar groove the same note in both bars is one change',
          J.validate_variation(G2, dict(G2, KK='x-------x-x-----' * 2))[0], True)

    # the AI's answer: JSON with a tip and a grid, checked
    tip, var = J.parse_answer('<think>hm</think> {"tip": "Lovely groove, keep it loose.", "variation": {"HH": "x-x-x-x-x-x-x-x-", '
                              '"SN": "----x-------x---", "KK": "x-------x-x-----"}}')
    check('AI answer parsed: tip and variation', (tip, J.validate_variation(G, var)[0]), ('Lovely groove, keep it loose.', True))
    check('AI answer: plain text is a tip, no grid', J.parse_answer('Relax your shoulders.'), ('Relax your shoulders.', None))

    class FakeAsk:
        def __init__(self, answer): self.answer, self.seen = answer, []
        def __call__(self, text):
            self.seen.append(json.loads(text))
            return self.answer
    ask = FakeAsk(json.dumps({'tip': 'Nice and steady, try a softer hi-hat.', 'variation': V(KK='x-------x-----x-')}))
    jam = J.Jam(LESSONS, ai=J.JamAI(ask, threaded=False), ai_every=2)
    res = run_jam(jam, groove_hits('rock', 72, 20, seed=11))
    ai_tips = [r['suggestion']['text'] for r in res if r.get('suggestion') and r['suggestion']['kind'] == 'ai']
    check('AI: asked with the groove grid and the pads, its tip said once', (ask.seen[0]['groove']['grid']['KK'], 'pads' in ask.seen[0],
          ai_tips), ('x-------x-------', True, ['Nice and steady, try a softer hi-hat.']))
    check('AI: its variation shown once checked', (res[-1]['variation']['by'], res[-1]['variation']['text']), ('ai', 'Kick on the & of 4'))
    bad = FakeAsk(json.dumps({'tip': 'Try this.', 'variation': V(KK='xxxxxxxxxxxxxxxx')}))
    jam = J.Jam(LESSONS, ai=J.JamAI(bad, threaded=False), ai_every=2)
    res = run_jam(jam, groove_hits('rock', 72, 20, seed=11))
    check('AI: a variation with many changes is not shown (the rules\' idea stays)', res[-1]['variation']['by'], 'rules')

    # "Hear it": note on/off on channel 10, each pad's note, in time
    out = J.hear_notes({'HH': 'x-x-x-x-x-x-x-x-', 'SN': '----x-------x---', 'KK': 'x-------x-x-----'}, 60,
                       {'HH': 42, 'SN': 38, 'KK': 36}, bars=2, channel=9)
    ons = [(round(t, 3), m.hex()) for t, m in out if m[0] == 0x99]
    offs0 = sorted(m.hex() for t, m in out if m[0] == 0x89 and abs(t - 0.04) < 1e-9)
    check('hear_notes: 2 bars, 13 notes a bar; note on 99 nn 64 (kick and hi-hat on 1), note off 89 nn 00 40 ms later',
          (len(ons), sorted(ons[:2]), ons[2], offs0), (26, [(0.0, '992464'), (0.0, '992a64')], (0.5, '992a64'), ['892400', '892a00']))
    offs = [t for t, m in out if m[0] == 0x89 and m[1] == 0x26]
    check('hear_notes: the snare on 2 and 4 of both bars (1, 3, 5, 7 s at 60 BPM), off 40 ms after',
          [round(t, 2) for t in offs], [1.04, 3.04, 5.04, 7.04])

    # through the server: free play feeds the jam; Hear it sends the notes to the unit
    u = FakeUnit(real=True)
    hub, op, link, srv, port = setup([u])
    link.connect()
    ev = Events(port)
    code, out = post(port, '/api/jam/hear', {'rows': {'HH': 'x-x-x-x-x-x-x-x-', 'SN': '----x-------x---', 'KK': 'x-------x-x-----'},
                                            'bpm': 120})
    time.sleep(4.3)
    ons = [(round(t - u.sent[0][0], 2), m.hex()) for t, m in u.sent if m[0] == 0x99]
    check('POST jam/hear: 26 notes on channel 10, at 120 BPM, each pad\'s own note', (code, out['notes'], out['channel'], len(ons),
          sorted(ons[:2]), ons[-1]), (200, 26, 10, 26, [(0.0, '992464'), (0.0, '992a64')], (3.75, '992a64')))
    check('POST jam/hear: bad rows refused', [post(port, '/api/jam/hear', b)[0] for b in ({'rows': {'HH': 'x-'}}, {'rows': {'ZZ': 'x' * 16}},
          {'rows': {'HH': 'x' * 16}, 'bpm': 999})], [400, 400, 400])
    L1 = LESSONS[0]
    u.sent.clear()
    code, out = post(port, '/api/lesson/demo', {'lesson': 1, 'notes': '1/8', 'bpm': 120})
    time.sleep(out.get('seconds', 0) + 0.4)
    ons = [m for t, m in u.sent if m[0] == 0x99]
    check('POST lesson/demo: lesson 1 at 1/8, 120 BPM, two bars or more, every note sent', (code, out['bars'] >= 2,
          len(ons) == out['notes_played'] > 0), (200, True, True))
    check('POST lesson/demo: unknown lesson and bad tempo refused',
          [post(port, '/api/lesson/demo', b)[0] for b in ({'lesson': 99}, {'lesson': 1, 'bpm': 999})], [400, 400])
    u.sent.clear()
    post(port, '/api/lesson/demo', {'lesson': 1, 'bpm': 40})
    time.sleep(0.3)
    code, out = post(port, '/api/lesson/demo/stop', {})
    n = len(u.sent)
    time.sleep(1.2)
    check('POST lesson/demo/stop: the demo playing stops', (code, len(u.sent) == n), (200, True))
    u.sent.clear()
    code, out = post(port, '/api/demo', {'name': 'groove', 'bpm': 120, 'bars': 4, 'delay': 0})
    time.sleep(out['seconds'] + 0.5)
    ons = [m for t, m in u.sent if m[0] == 0x99]
    check('POST demo: the groove is played on the unit, one note per hit', (code, out['hits'], len(ons)),
          (200, out['hits'], out['hits']))
    check('POST demo: bad name and delay refused',
          [post(port, '/api/demo', b)[0] for b in ({'name': 'x'}, {'name': 'groove', 'delay': 99})], [400, 400])
    stop_all(srv, link, hub)
    ev.close()

    u = FakeUnit()
    hub, op, link, srv, port = setup([u])
    link.connect()
    ev = Events(port)
    hs = [(t - 100.0 + u.now() + 0.2, l) for t, l, v in groove_hits('rock', 72, 10)]
    advance(link, u, 10 * 16 * 60 / 72 / 4 + 1, hits=hs)
    time.sleep(0.3)
    js = ev.of('jam')
    tips = [e for e in ev.of('tip') if e.get('by') == 'jam']
    check('server: free play (metronome off) gives jam analyses: 72 BPM, Rock beat, a jam tip',
          (len(js) > 3, js[-1]['bpm'], js[-1]['groove']['name'], len(tips) >= 1), (True, 72, 'Rock beat', True))
    stop_all(srv, link, hub)
    ev.close()


def test_voice():
    said = []
    u = FakeUnit()
    hub, op, link, srv, port = setup([u], speak=said.append)
    ev = Events(port)
    link.say('one')
    check('voice: the box speaks tips by default', said, ['one'])
    code, out = post(port, '/api/voice', {'box': False})
    link.say('two')
    check('POST voice box false: the box is muted, the tip still goes to the page, the speaker is not called',
          (code, out['box'], said, bool(ev.wait(lambda e: e['type'] == 'tip' and e['text'] == 'two'))), (200, False, ['one'], True))
    check('voice: muted needs no unit (works while it is offline)', link.online, False)
    s = ev.wait(lambda e: e['type'] == 'settings' and e['voice'] is False)
    check('SSE: settings say the box is muted', bool(s), True)
    code, out = post(port, '/api/voice', {'box': True, 'test': True})
    link.say('three')
    check('POST voice box true with test: unmuted, a test line spoken, then tips again',
          (code, out['spoke'], said[1].startswith('This is the coach'), said[2:]), (200, True, True, ['three']))
    check('POST voice: bad input refused', [post(port, '/api/voice', b)[0] for b in ({}, {'box': 'yes'})], [400, 400])
    post(port, '/api/voice', {'box': False})
    code, out = post(port, '/api/voice', {'box': False, 'test': True})
    check('POST voice test while muted: nothing spoken', (out['spoke'], len(said)), (False, 3))
    ev.close()
    stop_all(srv, link, hub)


ROCK = {'HH': 'x-x-x-x-x-x-x-x-', 'SN': '----x-------x---', 'KK': 'x-------x-------'}


def take_of(bars, rows=ROCK, ms=2000.0, window='NORMAL', w=None, kind='jam', spb=16):
    """A take from {bar: {(step, role): offset ms or None (left out)}}, extra hits as ('x', t ms, role, vel)."""
    out = []
    step = ms / spb
    for changes in bars:
        hs = []
        for r, cells in rows.items():
            for j, c in enumerate(cells[:spb]):
                if c in '-.':
                    continue
                off = changes.get((j, r), 0)
                if off is None:
                    continue
                hs.append([j * step + off, r, changes.get(('v', j, r), 90)])
        hs += [[t, r, v] for k, t, r, v in changes.get('x', [])]
        b = {'ms': ms, 'lb': 0, 'hits': sorted(hs)}
        if w:
            b['w'] = w
        out.append(b)
    return {'id': 'tk', 'kind': kind, 'title': 'Test', 'beats': 4, 'steps_per_bar': spb, 'window': window, 'rows': rows,
            'bars': out}


def test_replay():
    # the highlights: on time, early, late, missed, extra, a double not counted
    tk = take_of([{(8, 'KK'): 70, (2, 'HH'): -45}, {(12, 'SN'): None, 'x': [('x', 1062.0, 'T1', 60), ('x', 530.0, 'SN', 50)],
                  (10, 'KK'): None}], w=30)
    m = T.classify(tk)
    b0, b1 = m['bars']
    st = lambda b, s, r: next(n['st'] for n in b['notes'] if (n['s'], n['r']) == (s, r))
    check('classify: kick 70 ms late, hi-hat 45 ms early (window 30 ms), the rest on time',
          (st(b0, 8, 'KK'), st(b0, 2, 'HH'), st(b0, 0, 'KK'), sum(1 for n in b0['notes'] if n['st'] == 'on')), ('late', 'early', 'on', 10))
    check('classify: a snare left out is missed; a tom nobody asked for is extra; a snare 30 ms after one is a bounce, not extra',
          (st(b1, 12, 'SN'), [(x['r'], x['t']) for x in b1['extras']]), ('missed', [('T1', 1062.0)]))
    check('classify: the summary is calm and says the two things to look at',
          m['windows'][0]['summary'], 'Nearly all on time (21 of 24). Hi-hat a touch early on the & of 1, kick a little late on 3.')
    tk = take_of([{(4, 'SN'): None}, {}], w=30)
    check('classify: one snare missed in bar 1', T.classify(tk)['windows'][0]['summary'],
          'Nearly all on time (23 of 24). One snare missed in bar 1.')
    check('classify: every note on time', T.classify(take_of([{}, {}], w=30))['windows'][0]['summary'], 'Every note on time. Lovely.')
    tk = take_of([{(8, 'KK'): 40}] * 2, w=30)
    check('classify: the same note late in both bars is said once, as one place', T.classify(tk)['windows'][0]['summary'],
          'Nearly all on time (22 of 24). Kick a touch late on 3.')
    tk = take_of([{('v', j, 'HH'): v for j, v in zip(range(0, 16, 2), (40, 120, 50, 115, 45, 120, 40, 118))}], w=30)
    check('classify: uneven force on the hi-hat said gently', T.classify(tk)['windows'][0]['summary'],
          'Every note on time. Hi-hat force a little uneven.')
    words = ' '.join(w['summary'] for w in m['windows']).lower()
    check('classify: never "wrong", "fail" or "bad"', any(x in words for x in ('wrong', 'fail', 'bad')), False)
    run = take_of([{}] * 6 + [{(0, 'KK'): None, (4, 'SN'): None}] + [{}] * 3, kind='run', w=30)
    m = T.classify(run)
    check('classify: a run in windows of 2 bars (16ths), the one with most to look at opened first',
          ([(w['first'], w['count']) for w in m['windows']], m['show']), ([(0, 2), (2, 2), (4, 2), (6, 2), (8, 2)], 3))
    check('place: as a drummer counts', [T.place(j, 16, 4) for j in (0, 2, 6, 15)] + [T.place(3, 8, 4), T.place(2, 4, 4)],
          ['on 1', 'on the & of 1', 'on the & of 2', 'on the a of 4', 'on the & of 2', 'on 3'])

    # the MIDI for "On the unit": as played (recorded times and force), as written (each note on its step)
    tk = take_of([{(0, 'KK'): -20, (4, 'SN'): 35, ('v', 4, 'SN'): 110}, {}], ms=2000.0, w=30)
    notes = {'HH': 42, 'SN': 38, 'KK': 36}
    played = [(round(t, 3), m.hex()) for t, m in T.replay_notes(tk, notes, 'played') if m[0] == 0x99]
    right = [(round(t, 3), m.hex()) for t, m in T.replay_notes(tk, notes, 'right') if m[0] == 0x99]
    check('replay as played: the early kick first (everything shifted 20 ms so it is not in the past), snare 35 ms late at 110',
          (played[0], [x for x in played if x[1].startswith('9926')][0], len(played)), ((0.0, '99245a'), (0.555, '99266e'), 24))
    check('replay as written: on the steps, at the player\'s own force for each pad',
          ([x for x in right if x[1].startswith('9926')][:2], right[0][0], len(right)), ([(0.5, '99265f'), (1.5, '99265f')], 0.0, 24))
    offs = [t for t, m in T.replay_notes(tk, notes, 'right') if m[0] == 0x89 and m[1] == 36]
    check('replay: note off 40 ms after each note on', [round(t, 3) for t in offs], [0.04, 1.04, 2.04, 3.04])
    check('replay: a window of bars (the second bar alone)', len([1 for t, m in T.replay_notes(tk, notes, 'right', first=1, count=1)
          if m[0] == 0x99]), 12)

    # the jam feed through the server: phrases with their takes, ideas, tips; kept across a restart; cleared on purpose
    d = tempfile.mkdtemp(prefix='spadweb-feed-')
    log = os.path.join(d, 'log.jsonl')
    u = FakeUnit()
    hub, op, link, srv, port = setup([u], log=log)
    link.connect()
    ev = Events(port)
    hs = groove_hits('rock', 72, 26, seed=9)
    step = 60 / 72 / 4
    hs = [(t - 100.0 + u.now() + 0.2, l) for t, l, v in hs if not (l == 7 and round((t - 100.0) / step) == 16 * 20 + 12)]
    advance(link, u, 26 * 16 * step + 1, hits=hs)
    time.sleep(0.3)
    items = [e['item'] for e in ev.of('feed_item')]
    kinds = [i['kind'] for i in items]
    check('feed: phrases, an idea and tips, each once', ('phrase' in kinds, 'idea' in kinds, kinds.count('tip') >= 2,
          len({i['id'] for i in items}) == len(items)), (True, True, True, True))
    ph = [i for i in items if i['kind'] == 'phrase']
    check('feed: a phrase comes with its take (2 bars of the rock beat at 72) and its highlights',
          (ph[0]['name'], ph[0]['take']['id'] == ph[0]['id'], len(ph[0]['take']['bars']), ph[0]['take']['rows']['SN'],
           'summary' in ph[0]['take']['marks']['windows'][0]), ('Rock beat', True, 2, '----x-------x---', True))
    check('feed: the same groove again later gets a fresh take, nothing is replaced', len(ph) >= 2, True)
    logged = [json.loads(l) for l in open(log)]
    check('feed: every item a line in --log', [r['id'] for r in logged if r.get('type') == 'feed'], [i['id'] for i in items])
    code, ctype, body = get(port, '/api/feed')
    check('GET /api/feed: the same items', [i['id'] for i in json.loads(body)['items']], [i['id'] for i in items])
    code, ctype, body = get(port, '/api/take?id=' + ph[-1]['id'])
    check('GET /api/take: a phrase\'s take, classified', (code, json.loads(body)['take']['marks']['windows'][0]['notes']), (200, 24))
    check('GET /api/take: an unknown one is 404', get(port, '/api/take?id=nope')[0], 404)
    code, out = post(port, '/api/replay', {'id': ph[-1]['id'], 'which': 'right'})
    check('POST replay: plays the take on the unit (24 notes, channel 10)', (code, out['notes'], out['channel'], out['count']),
          (200, 24, 10, 2))
    check('POST replay: bad input refused', [post(port, '/api/replay', b)[0] for b in ({'id': 'nope'}, {'id': ph[-1]['id'], 'which': 'loud'},
          {'id': ph[-1]['id'], 'first': 9})], [400, 400, 400])
    check('progress and the plan ignore the feed\'s lines', json.loads(get(port, '/api/progress')[2])['records'], [])
    ev.close()
    stop_all(srv, link, hub)

    u2 = FakeUnit()
    hub, op, link, srv, port = setup([u2], log=log)
    ev = Events(port)
    first = ev.wait(lambda e: e['type'] == 'feed')
    check('restart: a new page gets the kept feed first, with the takes', (first and [i['id'] for i in first['items']][-5:],
          first and first['items'][0]['take']['marks']['windows'][0]['count']) if first else None,
          ([i['id'] for i in items][-5:], 2))
    check('clear: refused without {"confirm": true}', post(port, '/api/feed/clear', {})[0], 400)
    code, out = post(port, '/api/feed/clear', {'confirm': True})
    check('clear: done on purpose; the page is told', (code, out['cleared'] == len(items),
          bool(ev.wait(lambda e: e['type'] == 'feed' and e.get('cleared')))), (200, True, True))
    ev.close()
    stop_all(srv, link, hub)
    hub, op, link, srv, port = setup([FakeUnit()], log=log)
    check('clear: still clear after a restart, and nothing was deleted from the log',
          (link.feed.recent(), len([1 for l in open(log) if '"feed"' in l]) == len(items)), ([], True))
    stop_all(srv, link, hub)

    # a lesson run is recorded bar by bar; its replay opens on the bars to look at
    log2 = os.path.join(d, 'runs.jsonl')
    u = FakeUnit()
    hub, op, link, srv, port = setup([u], log=log2)
    link.connect()
    ev = Events(port)
    post(port, '/api/train/start', {'lesson': 12})
    advance(link, u, u.run['t0'] - u.now() + 0.05)
    sp = u.bar_s / u.run['spb']
    hs = [h for h in lesson_hits(u, 6, off=lambda b, j: 260 if (b, j) == (3, 4) else 0)
          if not (h[1] == 7 and abs(h[0] - (u.run['t0'] + 4 * u.bar_s + 2 * sp)) < 0.01)]
    advance(link, u, 6 * u.bar_s + 0.3, hits=hs)
    post(port, '/api/train/stop')
    advance(link, u, 0.3)
    time.sleep(0.3)
    end = ev.wait(lambda e: e['type'] == 'run_end')
    tk = end and end['take']
    check('run: recorded bar by bar against the lesson (6 bars, 12 notes each, the window as played)',
          tk and (len(tk['bars']), [len(b['hits']) for b in tk['bars']], tk['rows'], tk['bars'][0]['w']),
          (6, [12, 12, 12, 12, 11, 12], LESSONS[11]['rows'], 226.7))
    w = tk['marks']['windows']
    check('run: highlights in windows of 4 bars (8ths), the one with most to look at opened first',
          ([(x['first'], x['count']) for x in w], tk['marks']['show'], w[0]['summary'], w[1]['summary']),
          ([(0, 4), (4, 2)], 0, 'Nearly all on time (46 of 48). Hi-hat and kick a touch late in bar 4.',
           'Nearly all on time (23 of 24). One snare missed in bar 1.'))
    check('run: the kick 260 ms late in bar 4 (window 227 ms) marked late',
          [n['st'] for n in tk['marks']['bars'][3]['notes'] if (n['s'], n['r']) == (4, 'KK')], ['late'])
    recs = json.loads(get(port, '/api/progress')[2])['records']
    check('progress: the run says it can be replayed, without the take itself', (recs[-1]['replay'], 'take' in recs[-1]), (True, False))
    code, ctype, body = get(port, '/api/take?id=' + recs[-1]['id'])
    check('GET /api/take: the run\'s take from --log', (code, len(json.loads(body)['take']['bars'])), (200, 6))
    u.sent.clear()
    code, out = post(port, '/api/replay', {'id': recs[-1]['id'], 'which': 'played', 'first': 4, 'count': 2})
    check('POST replay: the run\'s bars 5 and 6 as played: 23 notes', (code, out['notes'], out['first']), (200, 23, 4))
    ev.close()
    stop_all(srv, link, hub)

    # the replay's timing on the unit, in real time: as played vs as written
    u = FakeUnit(real=True)
    hub, op, link, srv, port = setup([u], log=log2)
    link.connect()
    rid = recs[-1]['id']
    for which in ('played', 'right'):
        u.sent.clear()
        code, out = post(port, '/api/replay', {'id': rid, 'which': which, 'first': 3, 'count': 1})
        time.sleep(out['seconds'] + 0.4)
        got = [t - u.sent[0][0] for t, m in u.sent if m[0] == 0x99]
        want = [t for t, m in T.replay_notes(link.find_take(rid), link.pad_notes, which, 9, 3, 1) if m[0] == 0x99]
        check('POST replay %s: the notes reach the unit at their times (within 30 ms)' % which,
              (len(got), max(abs(a - b) for a, b in zip(got, want)) < 0.03), (len(want), True))
    late = [t for t, m in T.replay_notes(link.find_take(rid), link.pad_notes, 'played', 9, 3, 1) if m[:2] == bytes([0x99, 36])]
    right = [t for t, m in T.replay_notes(link.find_take(rid), link.pad_notes, 'right', 9, 3, 1) if m[:2] == bytes([0x99, 36])]
    check('replay: the late kick 260 ms after where it is written', round((late[1] - right[1]) * 1000), 260)
    stop_all(srv, link, hub)


def stop_all(srv, link, hub):
    srv.stopping = True
    hub.close()
    link.alive = False
    if link.tr:
        link.drop('test over')
    srv.shutdown()
    srv.server_close()


# --- the fake unit in real time, for the page test ----------------------------------------------------------------------------

def serve(port, log=None):
    """The real server on 127.0.0.1:PORT with a real-time fake unit. Lines on stdin drive it:
    hit LOC VEL [MS]   a hit now                      play BARS [SPREAD]   the run's notes, played (SPREAD ms jitter)
    jam BARS BPM [DROP]  a rock groove, metronome off (DROP: share of notes left out)
    unplug / plug        the unit leaves USB / comes back
    tip TEXT           a coach tip                    quit"""
    units = []
    plugged = [True]
    def opener():
        if not plugged[0]:
            return None
        u = FakeUnit(real=True)
        units.append(u)
        return u
    hub = W.Hub()
    link = W.Link(hub, opener, log, None, out=lambda t: print(t, flush=True), lessons=LESSONS, speak=None)
    link.RETRY_EVERY = 0.5
    app = W.App(hub, link, os.path.join(ROOT, 'web'), LESSONS, log)
    srv = W.serve(app, '127.0.0.1', port)
    threading.Thread(target=link.run, daemon=True).start()
    print('serving on http://127.0.0.1:%d/' % srv.server_address[1], flush=True)
    rnd = random.Random(7)
    def player(hs, u):
        for t, loc, *v in sorted(hs):
            time.sleep(max(0, t - u.now()))
            if not u.gone:
                u.hit(loc, v[0] if v else rnd.randint(70, 120), t)
    for line in sys.stdin:
        w = line.split()
        if not w:
            continue
        u = units[-1] if units else None
        if w[0] == 'hit' and u:
            u.hit(int(w[1]), int(w[2]), u.now() + (float(w[3]) / 1000 if len(w) > 3 else 0))
        elif w[0] == 'play' and u and u.run:
            spread = float(w[2]) if len(w) > 2 else 25
            first = max(0, math.ceil((u.now() - u.run['t0']) / u.bar_s))
            hs = lesson_hits(u, int(w[1]), off=lambda b, j: rnd.gauss(0, spread), first=first)
            threading.Thread(target=player, args=(hs, u), daemon=True).start()
        elif w[0] == 'jam' and u:
            bars, bpm = int(w[1]), float(w[2])
            drop = float(w[3]) if len(w) > 3 else 0.0
            hs = [(t - 100.0 + u.now() + 0.1, l, v) for t, l, v in groove_hits('rock', bpm, bars, jitter=0.012, seed=4, drop=drop)]
            threading.Thread(target=player, args=(hs, u), daemon=True).start()
        elif w[0] == 'unplug':
            plugged[0] = False
            if u:
                u.gone = True
        elif w[0] == 'plug':
            plugged[0] = True
        elif w[0] == 'tip':
            link.say(line.split(None, 1)[1].strip(), 'coach')
        elif w[0] == 'quit':
            break
        print('ok', w[0], flush=True)
    stop_all(srv, link, hub)


def demo_feed(path):
    """web/demo-feed.js: a few made-up feed items and a lesson replay, classified, for the page's ?demo."""
    rnd = random.Random(3)
    def wobble(bars, spb=16, rows=ROCK):
        out = []
        for ch in bars:
            d = dict(ch)
            for r, cells in rows.items():
                for j, c in enumerate(cells[:spb]):
                    if c not in '-.':
                        d.setdefault((j, r), round(rnd.gauss(0, 9)))
                        d.setdefault(('v', j, r), rnd.randint(78, 108))
            out.append(d)
        return out
    rock = take_of(wobble([{(8, 'KK'): 52}, {(8, 'KK'): 48, (12, 'SN'): None}]), ms=2500.0, window='JAM', w=37.0)
    rock.update(title='Rock beat', bpm=96)
    half = take_of(wobble([{}, {(6, 'HH'): -40}], rows={'HH': 'x-x-x-x-x-x-x-x-', 'SN': '--------x-------', 'KK': 'x---------------'}),
                   ms=3429.0, window='JAM', w=50.0, rows={'HH': 'x-x-x-x-x-x-x-x-', 'SN': '--------x-------', 'KK': 'x---------------'})
    half.update(title='Half time', bpm=70)
    L = LESSONS[11]['rows']
    run = take_of(wobble([{}, {(4, 'KK'): 260}, {(2, 'SN'): None}, {}], spb=8, rows=L), ms=6000.0, window='GENTLE', w=226.7,
                  kind='run', rows=L, spb=8)
    run.update(id='demo-run', title='BASIC ROCK', lesson=12, bpm=40, notes='AS WRITTEN')
    var = dict(ROCK, KK='x-------x-x-----')
    items = [
        {'id': 'demo-1', 'kind': 'phrase', 'ago': 610, 'name': 'Half time', 'like_lesson': 17, 'bpm': 70, 'phrase': 1, 'steady': 'steady',
         'rows': half['rows'], 'take': dict(half, id='demo-1')},
        {'id': 'demo-2', 'kind': 'tip', 'ago': 560, 'bpm': 70, 'text': 'lovely half time, steady'},
        {'id': 'demo-3', 'kind': 'phrase', 'ago': 300, 'name': 'Rock beat', 'like_lesson': 12, 'bpm': 96, 'phrase': 1,
         'steady': 'fairly steady', 'rows': ROCK, 'take': dict(rock, id='demo-3')},
        {'id': 'demo-4', 'kind': 'idea', 'ago': 280, 'bpm': 96, 'text': 'Kick on the & of 3', 'name': 'Rock beat', 'rows': var,
         'base': ROCK, 'by': 'rules'},
        {'id': 'demo-5', 'kind': 'tip', 'ago': 240, 'bpm': 96, 'text': 'kick a touch behind, no worries, relax into the beat'},
        {'id': 'demo-6', 'kind': 'tip', 'ago': 120, 'bpm': 96, 'text': 'when you feel ready, try the idea on screen'},
    ]
    items = [T.with_marks(i) for i in items]
    with open(path, 'w') as f:
        f.write('// Made-up feed items and a lesson replay for ?demo, written by firmware/test_spadweb.py --demo-feed.\n')
        f.write('window.DemoFeed = ' + json.dumps({'items': items, 'run': T.with_marks({'take': run})['take']},
                                                   separators=(',', ':')) + ';\n')


def test_run_take_window_gap():
    """A run longer than the take window whose window would start on a bar with no hits (the crash of 2026-12-29)."""
    unit = FakeUnit()
    hub, op, link, srv, port = setup([unit])
    try:
        link.tr = None
        bar = {'ms': 1000.0, 'lb': 0, 'w': 100.0, 'hits': [[0.0, 'HH', 90]]}
        last = 45
        link.take_bars = {k: dict(bar, lb=k % 4) for k in range(3, last + 1) if k != last - T.MAX_RUN_BARS + 1}
        link.run_geom = {'spb': 8, 'bars': 4, 'beats': 4, 'file': 1, 'kind': 'grad', 'window': 1, 'bpm': 60}
        take = link.run_take({'id': 'gap', 'name': 'n', 'lesson': LESSONS[0]['name'], 'notes': []})
        check('take after a gap at the window start', take is not None, True)
        check('take starts on the first bar with hits', take and len(take['bars']), T.MAX_RUN_BARS - 1)
    finally:
        srv.shutdown()


# --- the memory of each lesson ------------------------------------------------------------------------------------------------

def run(n, segs, day='2026-12-20', notes='1/8', kind='guided', start=None, played_s=None, **kw):
    """A run as the log has it now: segs [(bpm, bars played, good bars, best streak)] in the order played."""
    played = sum(s[1] for s in segs)
    return dict({'id': '%s-%d' % (day, n), 'day': day, 'file': n, 'lesson': n, 'name': LESSONS[n - 1]['name'], 'kind': kind,
                 'notes': notes, 'window': 'GENTLE', 'bpm_start': start or segs[0][0], 'bpm_top': max(s[0] for s in segs),
                 'bars': played, 'good_bars': sum(s[2] for s in segs), 'best_streak': max(s[3] for s in segs),
                 'on_time': 0, 'expected': 0, 'seconds': 300, 'played_bars': played,
                 'played_s': 300 if played_s is None else played_s, 'tempos': [list(s) for s in segs]}, **kw)


def old_run(n, bars, good, streak, on_time, expected, lo=40, hi=40, **kw):
    """A run as older logs have it: totals only, and maybe a take."""
    return dict({'id': 'old-%d' % n, 'day': '2026-12-20', 'file': n, 'lesson': n, 'name': LESSONS[n - 1]['name'],
                 'kind': 'guided', 'notes': '1/8', 'window': 'GENTLE', 'bpm_start': lo, 'bpm_top': hi, 'bars': bars,
                 'good_bars': good, 'best_streak': streak, 'on_time': on_time, 'expected': expected, 'seconds': 300}, **kw)


def mem(recs, n=2, today='2026-12-21'):
    return W.lesson_memory(recs, LESSONS, today)['lessons'][n - 1]


def test_memory():
    climb = [(b, 4, 4, 4) for b in range(40, 62, 2)] + [(62, 5, 1, 1)]
    m = mem([])
    check('memory: a lesson never played is new, and starts at its start', (m['status'], m['bpm'], m['last_bpm'], m['runs']),
          ('new', 40, None, 0))
    m = mem([run(2, climb, kind='grad', notes='1/8')])
    check('memory: worked up to 60, 62 not yet: go on from 56; mode, notes, window, day kept',
          (m['bpm'], m['best_bpm'], m['last_bpm'], m['kind'], m['notes'], m['window'], m['day'], m['runs'], m['minutes']),
          (56, 60, 62, 'grad', '1/8', 'gentle', '2026-12-20', 1, 5))
    check('memory: never below the start', mem([run(2, [(42, 9, 9, 9)], start=40)])['bpm'], 40)
    check('memory: never above the goal', mem([run(2, [(120, 9, 9, 9)])])['bpm'], 80)
    a = run(2, [(68, 20, 18, 12)])
    check('memory: a tempo that went well from the start is kept: it does not creep down run after run',
          (mem([a])['bpm'], mem([a, a, a])['bpm']), (68, 68))
    check('memory: slowed down by hand and then it went well: from there',
          mem([run(2, [(70, 9, 0, 0), (60, 9, 9, 9)])])['bpm'], 56)
    hard = run(2, [(68, 12, 2, 1)], day='2026-12-21')
    check('memory: a run that did not settle asks for a little less next time; a short one changes nothing',
          (mem([a, hard])['bpm'], mem([a, run(2, [(68, 5, 0, 0)])])['bpm']), (64, 68))
    check('memory: nothing ever settled: the start', mem([hard])['bpm'], 40)
    m = mem([a, run(2, [(44, 9, 9, 9)], day='2026-12-21', notes='1/16')])
    check('memory: each NOTES value has its own tempo; the last one played is the lesson\'s',
          (m['notes'], m['bpm'], m['by_notes']), ('1/16', 44, {'1/8': 68, '1/16': 44}))

    idle = run(2, [(150, 0, 0, 0)], day='2026-12-21', played_s=0, kind='free', notes='1/4', seconds=900)
    check('memory: a run nobody played in changes nothing', mem([a, idle]), mem([a]))
    long = run(2, [(68, 20, 18, 12)], bars=300, seconds=1500)
    check('memory: the lesson ran on with no one playing: still going well, only played time counts',
          (mem([long])['status'], mem([long])['minutes'], mem([long])['bpm']), ('going well', 5, 68))

    check('status: learning until a run goes well', mem([run(2, [(40, 20, 9, 3)])])['status'], 'learning')
    check('status: one harder day does not take "going well" away', mem([a, hard])['status'], 'going well')
    check('status: done at the goal, and it stays done', [mem([run(2, [(80, 9, 9, 9)]), x])['status'] for x in (a, hard)],
          ['done', 'done'])
    check('status: the goal in longer notes than written is not done yet',
          [mem([run(12, [(90, 9, 9, 9)], notes=v)], 12)['status'] for v in ('1/4', '1/8', 'AS WRITTEN')],
          ['going well', 'done', 'done'])
    w = run(2, [(40, 0, 0, 0)], kind='wait', played_s=90)
    check('memory: Wait for me has no bars to judge: played, learning, from the start',
          (mem([w])['status'], mem([w])['kind'], mem([w])['bpm'], mem([w])['minutes']), ('learning', 'wait', 40, 2))

    r = W.lesson_memory([run(1, [(50, 9, 9, 9)]), a, idle], LESSONS, '2026-12-21')
    check('last: the lesson last really played', (r['last']['lesson'], r['last']['bpm'], r['last']['kind']), (2, 68, 'guided'))
    check('last: none on a fresh log', W.lesson_memory([], LESSONS, '2026-12-21')['last'], None)
    junk = [None, 7, [], {}, {'file': 'x'}, {'file': 99, 'bars': 4}, dict(a, bars='many', tempos='?'), dict(a, tempos=[[1]]), dict(a, day=None),
            dict(a, seconds=None, played_s=None)]
    check('memory: lines that make no sense are skipped', mem(junk + [a]), mem([a]))

    def moved(recs, today='2026-12-21'):
        return [(m['lesson'], m['text']) for m in W.lesson_memory(recs, LESSONS, today)['moved']]
    b4 = '2026-12-10'
    check('moved: a higher tempo, in plain words', moved([run(2, [(60, 9, 9, 9)], day=b4), a]), [(2, 'from 60 to 68 BPM at 1/8 notes')])
    check('moved: a lower tempo is never said, only the time played', moved([run(2, [(70, 9, 9, 9)], day=b4), a]), [(2, '5 more minutes')])
    check('moved: shorter notes', moved([run(2, [(60, 9, 9, 9)], day=b4, notes='1/4'), a]), [(2, 'now in 1/8 notes')])
    check('moved: a new lesson, the goal reached', moved([run(1, [(80, 9, 9, 9)]), a]),
          [(1, 'goal tempo reached: 80 BPM'), (2, 'new this week, already at 68 BPM')])
    check('moved: a quiet week says nothing', moved([a], '2027-02-01'), [])


def test_memory_old_logs():
    def take(bars, notes='1/8', window='GENTLE'):
        """bars: [(bpm, notes hit of 8)]"""
        out = []
        for bpm, n in bars:
            ms = 240000.0 / bpm
            out.append({'ms': round(ms, 1), 'lb': 0, 'w': 150.0, 'hits': [[j * ms / 8, 'SN', 80] for j in range(n)]})
        return {'bars': out, 'beats': 4, 'bpm': bars[0][0], 'steps_per_bar': 8, 'window': window, 'rows': {'SN': 'xxxx'},
                'notes': notes, 'kind': 'run'}
    g = old_run(2, 200, 90, 8, 800, 1600, 40, 60, kind='grad')
    m = mem([g])
    check('old log, Graduation 40 to 60: 58 was played well (the unit only steps up after 4 good bars), so 54',
          (m['bpm'], m['best_bpm'], m['last_bpm'], m['status']), (54, 58, 60, 'going well'))
    t = take([(56, 8)] * 5 + [(58, 8)] * 2 + [(60, 3)])
    check('old log: the recording of its last bars does not undercut the unit\'s own step up', mem([dict(g, take=t)])['bpm'], 54)
    t = take([(60, 3)] + [(50, 8)] * 6)
    check('old log: slowed down by hand after the climb: from there', mem([dict(g, take=t)])['bpm'], 46)
    check('old log: minutes only for the share that was played', m['minutes'], round(300 * 100 / 200 / 60))
    check('old log: a top tempo the good bars cannot explain was set by hand: not taken', mem([dict(g, good_bars=20)])['bpm'], 40)
    t = take([(60, 8)] * 2 + [(66, 8)] * 6 + [(70, 1)])
    m = mem([old_run(2, 48, 40, 20, 330, 384, 40, 70, take=t)])
    check('old log: the tempo moved by hand: the recording says where it went well', (m['best_bpm'], m['bpm'], m['last_bpm']), (66, 62, 70))
    check('old log: moved by hand and no recording: only the start is sure', mem([old_run(2, 48, 40, 20, 330, 384, 50, 70)])['bpm'], 50)
    check('old log: a run with no hits heard is not a run', [mem([old_run(2, 20, 0, 0, 0, 80)])[k] for k in ('status', 'runs')], ['new', 0])
    d = tempfile.mkdtemp(prefix='spadweb-test-')
    log = os.path.join(d, 'log.jsonl')
    with open(log, 'w') as f:
        f.write(json.dumps(g) + '\n{"file": 2, "bars": \n\n[1,2]\n' + json.dumps({'type': 'feed', 'id': 'x', 'ts': 1, 'kind': 'tip', 'text': 'hi'}) + '\n')
    hub, op, link, srv, port = setup([FakeUnit()], log=log)
    code, ctype, body = get(port, '/api/memory')
    j = json.loads(body)
    check('GET /api/memory: from the log alone, broken lines skipped', (code, j['last']['lesson'], j['last']['bpm'], len(j['lessons'])),
          (200, 2, 54, 24))
    p = json.loads(get(port, '/api/progress')[2])['records']
    check('GET /api/progress: what was played of each run', [(r['played_bars'], r['played_s']) for r in p], [(100, 150)])
    check('GET /api/plan still answers', get(port, '/api/plan')[0], 200)
    stop_all(srv, link, hub)


def test_memory_live():
    """What a run leaves in the log: the tempos it was played at, the bars and time with hits."""
    log = os.path.join(tempfile.mkdtemp(prefix='spadweb-test-'), 'log.jsonl')
    u = FakeUnit()
    hub, op, link, srv, port = setup([u], log=log)
    link.connect()
    post(port, '/api/train/start', {'lesson': 2, 'notes': '1/4', 'bpm': 60})
    advance(link, u, u.run['t0'] + 5 * u.bar_s + 0.3 - u.now(), hits=lesson_hits(u, 5))
    advance(link, u, 20 * u.bar_s)                         # nobody plays for 20 bars
    post(port, '/api/train/start', {'lesson': 1, 'notes': '1/8'})   # another lesson, with no stop between
    advance(link, u, 1)
    post(port, '/api/train/stop')
    recs = [r for r in map(json.loads, open(log)) if not r.get('type')]
    r = recs[0]
    check('a run\'s line: 5 bars played of 25 at 60, in one tempo, from the tempo it was started at',
          (len(recs), r['lesson'], r['bpm_start'], r['bars'] >= 24, r['played_bars'], r['tempos'], 15 <= r['played_s'] <= 35),
          (1, 2, 60, True, 5, [[60, 5, 5, 5]], True))
    check('its memory: 60 went well from the start; the silence after it takes nothing away',
          [W.lesson_memory(recs, LESSONS, r['day'])['lessons'][1][k] for k in ('bpm', 'best_bpm', 'runs')], [60, 60, 1])
    stop_all(srv, link, hub)


def test_resume_on_unit():
    def start(kind, log_recs, notes=2, settle=None, hand=None, resume=True, late=0.0):
        log = os.path.join(tempfile.mkdtemp(prefix='spadweb-test-'), 'log.jsonl')
        with open(log, 'w') as f:
            f.writelines(json.dumps(r) + '\n' for r in log_recs)
        u = FakeUnit()
        hub, op, link, srv, port = setup([u], log=log)
        q = hub.subscribe()
        link.connect()
        if not resume:
            post(port, '/api/coach', {'resume': False})
        u.g[21] = notes                                    # set with the unit's own keys
        advance(link, u, 0.3)
        u.raw.clear()
        u.train_start(2, kind)
        if hand:
            u.retempo(hand)
        u.sleep(late)
        advance(link, u, 1)
        return hub, link, srv, port, u, q
    def tempos(u): return [C.get14(m, 4) for m in u.raw if m[3] == C.CMD['tempo'] and len(m) > 5]
    def done(x): stop_all(x[2], x[1], x[0])
    past = [run(2, [(66, 4, 4, 4), (68, 4, 4, 4), (70, 4, 4, 4), (72, 4, 4, 4)], kind='grad', start=40)]
    for name, k in (('guided', 0), ('wait', 1), ('graduation', 2), ('free', 3)):
        x = start(k, past)
        check('started on the unit, %s: 68 sent once, in the count-in' % name, (tempos(x[4]), x[4].tempo, x[4].step()), ([68], 68, 127))
        if k == 2:
            evs = [e for e in iter(lambda: x[5].get() if not x[5].empty() else None, None) if e['type'] == 'news']
            check('a short note, with the way back to the start; not a "tempo up"', [(e['key'], e['bpm'], e['start']) for e in evs], [('resume', 68, 40)])
            u, link = x[4], x[1]
            u.retempo(52)
            advance(link, u, u.run['t0'] + 5 * u.bar_s + 0.3 - u.now(), hits=lesson_hits(u, 5))
            check('a tempo then changed by hand stays for the rest of the run', (tempos(u), u.tempo), ([68], 52))
            check('scoring: every bar after the count-in counted in full', (u.run['tot'][0], u.run['tot'][1] == u.run['tot'][5]), (5, True))
            post(x[3], '/api/train/stop')
            r = [r for r in map(json.loads, open(link.log)) if not r.get('type')][-1]
            check('the run is logged from the tempo it really began at', (r['bpm_start'], r['tempos'][0][0]), (52, 52))
        done(x)
    for name, kw in (('the tempo already changed by hand', dict(hand=50)), ('the setting off', dict(resume=False)),
                     ('another NOTES value, never played', dict(notes=3)), ('seen only after the count-in', dict(late=14.0))):
        x = start(2, past, **kw)
        check('started on the unit: nothing sent: ' + name, tempos(x[4]), [])
        done(x)
    x = start(2, [])
    check('started on the unit: nothing sent: nothing remembered', tempos(x[4]), [])
    done(x)
    x = start(2, past)
    post(x[3], '/api/train/stop')
    x[4].raw.clear()
    post(x[3], '/api/train/start', {'lesson': 2, 'kind': 'grad'})
    advance(x[1], x[4], 1)
    check('started from the page without a tempo: the lesson\'s start, as asked', (tempos(x[4]), x[4].tempo), ([], 40))
    done(x)


def test_settings_kept():
    log = os.path.join(tempfile.mkdtemp(prefix='spadweb-test-'), 'log.jsonl')
    SETTINGS = {C.CMD['setglob']}
    def sets(u): return [(m[4], m[6]) for m in u.raw if m[3] in SETTINGS]
    def last(): return [r for r in map(json.loads, open(log)) if r.get('type') == 'settings'][-1]
    def session(u, *then):
        n = len(sets(u))
        hub, op, link, srv, port = setup([u], log=log)
        link.connect()
        before = sets(u)[n:]
        for f in then:
            f(link, u, port)
        link.alive = False
        stop_all(srv, link, hub)
        return before
    beats = lambda link, u, port: advance(link, u, 2.5)
    u = FakeUnit().power_on()
    check('settings: a unit as it powers on: nothing to put back', session(u, beats), [])
    check('settings: nothing chosen, nothing written', [l for l in open(log)] if os.path.exists(log) else [], [])
    def choose(link, u, port):
        post(port, '/api/window', {'value': 'easy'})
        post(port, '/api/help', {'name': 'pulse', 'on': True})
        u.g[21] = 2                                        # NOTES 1/8, with the unit's own keys
        advance(link, u, 2.5)
    session(u, choose)
    v = last()['values']
    check('settings: what was chosen is kept, from the page and from the unit\'s keys', (v['window'], v['pulse'], v['accent'], v['dropout'], v['notes']),
          ('EASY', 1, 0, 0, '1/8'))
    check('settings: the box restarted, the unit was on all along: nothing sent', session(u), [])
    def age():                                             # as if chosen yesterday
        lines = [json.loads(l) for l in open(log)]
        for r in lines:
            if r.get('type') == 'settings': r['at'] -= 86400
        with open(log, 'w') as f: f.writelines(json.dumps(r) + '\n' for r in lines)
    age()
    u2 = FakeUnit().power_on()
    def by_hand(link, u, port):
        u.raw.clear()
        u.g[17] = 3                                        # back to GENTLE on the unit's menu
        advance(link, u, 5)
    check('settings: switched off and on: EASY, pulse and 1/8 put back, nothing else', sorted(session(u2, by_hand)), [(18, 0), (19, 0), (22, 2)])
    check('settings: a change by hand afterwards stays, even to the power-on value', (sets(u2), last()['values']['window'], u2.g[17]), ([], 'GENTLE', 3))
    age()
    u3 = FakeUnit().power_on()
    u3.g[21] = 3                                           # chosen on the unit before USB was plugged in
    check('settings: one already changed on the unit since it was switched on is left alone', (session(u3), u3.g[21], last()['values']['notes']),
          ([(19, 0)], 3, '1/16'))
    u3.g[18], u3.g[20] = 1, 1                              # changed while the box was away, the unit still on
    check('settings: changed while the box was away: the unit is right', (session(u3), last()['values']['pulse'], last()['values']['dropout']), ([], 0, 1))
    allowed = {C.CMD[c] for c in ('hello', 'state', 'getglob', 'kits', 'getpad', 'tlist', 'tstate', 'stream', 'events', 'setglob')}
    check('settings: only reads, the stream switches and globals 18 to 22 are ever sent: no save, no kit, no pad',
          ({m[3] for x in (u2, u3) for m in x.raw} - allowed, {g for x in (u2, u3) for g, _ in sets(x)} <= {18, 19, 20, 21, 22}), (set(), True))
    def off(link, u, port): post(port, '/api/coach', {'resume': False})
    session(u3, off)
    hub, op, link, srv, port = setup([FakeUnit()], log=log)
    check('settings: "go on where you stopped" off is kept over a restart', link.resume_on, False)
    stop_all(srv, link, hub)


if __name__ == '__main__':
    if sys.argv[1:2] == ['--demo-feed']:
        demo_feed(sys.argv[2])
        sys.exit(0)
    if sys.argv[1:2] == ['--serve']:
        serve(int(sys.argv[2]), sys.argv[4] if sys.argv[3:4] == ['--log'] else None)
        sys.exit(0)
    for t in (test_lessons, test_server, test_log_and_files, test_plan, test_reconnect, test_coach, test_jam, test_replay, test_voice, test_run_take_window_gap,
              test_memory, test_memory_old_logs, test_memory_live, test_resume_on_unit, test_settings_kept):
        t()
    print('ALL PASS' if not fails else '%d FAILED' % fails)
    sys.exit(1 if fails else 0)
