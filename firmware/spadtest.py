"""Run a test scenario against a SamplePad Pro on 0.10 (`spadctl.py test NAME`). docs/testing.md is the guide.

A scenario is a text file in scenarios/, one step a line; `#` starts a comment. The steps after a line `restore:`
always run at the end, pass or fail, and after them the runner puts back what it saved at the start (keys
released, training stopped, metronome, tempo, lock, S+, play view, mirror, hit stream, events).
"""
import os, re
import spadctl as C

HERE = os.path.dirname(os.path.abspath(__file__))
SCENARIOS = os.path.join(HERE, 'scenarios')
LESSONS = os.path.join(os.path.dirname(HERE), 'lessons')
PATTERNS = os.path.join(HERE, 'patterns')
SWITCHES = ('metro', 'lock', 'boost', 'grid', 'mirror', 'stream', 'events')
VERBS = ('press', 'hold', 'hit', 'wait', 'set', 'train', 'metrics', 'mark', 'expect', 'play', 'beat', 'pattern', 'screenshot',
         'echo')
OPS = ('==', '!=', '<=', '>=', '<', '>', 'in')
SETTLE = 0.25                 # s after a timed key press is due, for the stock to act on the release
FLAM = 0.030                  # s a flam's grace note comes before its main note (pattern files)


class Fail(Exception):
    pass


# --- scenario files ------------------------------------------------------------------------------------------

def parse(text):
    """-> (steps, restore): lists of (line number, the words)."""
    steps, restore, cur = [], [], None
    cur = steps
    for n, line in enumerate(text.splitlines(), 1):
        line = line.split('#', 1)[0].strip()
        if not line:
            continue
        if line.lower() == 'restore:':
            cur = restore
            continue
        cur.append((n, line.split()))
    return steps, restore


def find(name):
    for p in (name, os.path.join(SCENARIOS, name), os.path.join(SCENARIOS, name + '.txt')):
        if os.path.isfile(p):
            return p
    raise Fail('no scenario %r (scenarios: %s)' % (name, ', '.join(names())))


def names(): return sorted(f[:-4] for f in os.listdir(SCENARIOS) if f.endswith('.txt'))


# --- lessons -------------------------------------------------------------------------------------------------

def lesson(text):
    """A lesson file (docs/lessons.md) -> {'name', 'beats', 'grid', 'bars', 'steps': [[(location, velocity)], ...]}."""
    hdr, rows = {'NAME': '', 'SIG': '4/4', 'GRID': '16'}, {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith('#'):
            continue
        if ':' in line and '=' not in line.split(':')[0]:
            role, cells = line.split(':', 1)
            rows.setdefault(role.strip().lower(), []).extend(c for c in cells if c not in ' \t|')
            continue
        if line.upper().startswith('NAME'):
            hdr['NAME'] = line.split('=', 1)[1].strip()[:15].rstrip()
            continue
        for kv in line.split():
            if '=' in kv:
                k, v = kv.split('=', 1)
                hdr[k.strip().upper()] = v.strip()
    beats, grid = int(hdr['SIG'].split('/')[0]), int(hdr['GRID'])
    n = max(len(r) for r in rows.values())
    steps = [[] for _ in range(n)]
    for role, cells in rows.items():
        for i, c in enumerate(cells):
            if c in '-.':
                continue
            vel = {'g': 40, 'x': 96, 'c': 96, 'h': 96, 'o': 96}.get(c, 127 if c.isupper() else 96)
            loc = C.ROLES[role]
            if role == 'hh':
                loc = {'h': 14, 'o': 13}.get(c.lower(), 15)
            steps[i].append((loc, vel))
    return {'name': hdr['NAME'], 'beats': beats, 'grid': grid, 'bars': n // grid, 'steps': steps}


# --- pattern files (0.10A) ----------------------------------------------------------------------------------

PVEL = {'g': 30, 'x': 90, 'X': 120}
PROLES = {'ho': 13, 'hm': 14, 'ck': 16, 'sp': 17}   # beyond the lesson roles: hi-hat open, half, the pedal chick, splash


def pattern(text):
    """A pattern file -> {'tempo', 'beats', 'events': [(beat, seconds offset, location, velocity)], 'length' (beats)}.

    `tempo N` and `beats N` set the tempo and the beats a bar (for the bar numbers in errors). Every other line is
    SPAN ROLE CELLS [ROLE CELLS ...]: the next SPAN beats (2, 1/2, 3.5), each ROLE's cells spread evenly across them,
    so 4 cells in a beat are 16ths, 6 sextuplets, 5 and 4 on one line 5 over 4. A line starting with + adds
    layers to the span of the line before. Cells: . rest, g ghost (30), x (90), X accent (120), f flam (a grace
    of 40, FLAM s before a main note of 115); | inside the cells is ignored."""
    from fractions import Fraction
    out = {'tempo': 120, 'beats': 4, 'events': []}
    pos, span = Fraction(0), None
    for n, line in enumerate(text.splitlines(), 1):
        w = line.split('#', 1)[0].split()
        if not w:
            continue
        if w[0].lower() in ('tempo', 'beats'):
            out[w[0].lower()] = int(w[1])
            continue
        if w[0] == '+':
            if span is None:
                raise Fail('pattern line %d: + with no line before' % n)
            pos -= span
        else:
            try:
                span = Fraction(w[0])
            except ValueError:
                raise Fail('pattern line %d: SPAN ROLE CELLS ..., SPAN in beats' % n)
        if len(w) < 3 or len(w) % 2 == 0:
            raise Fail('pattern line %d: SPAN then ROLE CELLS pairs' % n)
        for role, cells in zip(w[1::2], w[2::2]):
            try:
                loc = PROLES.get(role.lower()) or C.location(role)
            except ValueError:
                raise Fail('pattern line %d: unknown role %r' % (n, role))
            cells = cells.replace('|', '')
            for i, c in enumerate(cells):
                b = float(pos + span * i / len(cells))
                if c == '.':
                    continue
                if c == 'f':
                    out['events'] += [(b, -FLAM, loc, 40), (b, 0.0, loc, 115)]
                elif c in PVEL:
                    out['events'].append((b, 0.0, loc, PVEL[c]))
                else:
                    raise Fail('pattern line %d: cell %r (. g x X f)' % (n, c))
        pos += span
    out['length'] = float(pos)
    return out


def median(v):
    v = sorted(v)
    return (v[len(v) // 2] + v[(len(v) - 1) // 2]) / 2


# --- the runner ----------------------------------------------------------------------------------------------

def literal(t):
    t = t.strip()
    low = t.lower()
    if low in ('on', 'yes', 'true'):
        return 1
    if low in ('off', 'no', 'false', 'none'):
        return 0
    if re.fullmatch(r'-?\d+', t):
        return int(t)
    return t


class Runner:
    def __init__(self, unit, shots='shots', lessons=LESSONS, out=print):
        self.u, self.tr, self.shots, self.lessons, self.out = unit, unit.tr, shots, lessons, out
        self.marks, self.saved = {}, None
        self.keymark = 0             # the messages that had come when the last press or hold began

    # values
    def source(self, src):
        u = self.u
        if src == 'state':
            return u.state()
        if src == 'train':
            return u.train()
        if src == 'version':
            return u.version()
        if src == 'metrics':
            m = u.metrics()
            v = {k: x for k, x in m.items() if k != 'locations'}
            v['hits'] = sum(x['hits'] for x in m['locations'])
            v['vel_max'] = max([x['vel_max'] for x in m['locations']] or [0])
            v['vel_avg'] = sum(x['vel_sum'] for x in m['locations']) // max(1, v['hits'])
            for x in m['locations']:
                n = C.LOCS[x['loc'] - 1]
                v[n + '_hits'], v[n + '_vel_max'] = x['hits'], x['vel_max']
                v[n + '_vel_avg'] = x['vel_sum'] // max(1, x['hits'])
            return v
        if src == 'seen':
            if not self.tr.timed:
                raise Fail('seen needs the messages as they come: not with --via amidi')
            got = [x[1] for x in map(C.parse, self.tr.inbox[self.keymark:]) if x and x[0] == 'e']
            return {name: got.count(k) for k, name in C.EVENT.items()}
        if src == 'screen':
            fb = u.screen()
            return {'ink': sum(bin(b).count('1') for b in fb)}
        if src in SWITCHES:
            return {'': u.onoff(src)}
        if src in C.LOCS:
            return u.pad(C.location(src))
        if src == 'tempo':
            return {'': u.tempo()}
        if src == 'keys':
            return {'': u.keys()[0]}
        raise Fail('unknown source %r (state, train, metrics, version, tempo, keys, seen, screen, a location, %s)' % (src, ', '.join(SWITCHES)))

    def get(self, ref):
        marked = ref.startswith('@')
        src, _, field = ref.lstrip('@').partition('.')
        vals = self.marks.get(src) if marked else self.source(src)
        if vals is None:
            raise Fail('%s: nothing marked (mark %s first)' % (ref, src))
        if field not in vals:
            raise Fail('%s: no field %r (%s)' % (ref, field, ', '.join(k for k in vals if k)))
        return vals[field]

    def value(self, t):
        """The right side of an expect: a literal, SRC.FIELD, @SRC.FIELD (marked), either +/- N."""
        m = re.fullmatch(r'(@?[a-z][a-z0-9_]*(?:\.[a-z0-9_]+)?)\s*(?:([+-])\s*(\d+))?', t.strip())
        if m and (m.group(1).startswith('@') or '.' in m.group(1)):
            v = self.get(m.group(1))
            return v + (int(m.group(3)) * (1 if m.group(2) == '+' else -1) if m.group(2) else 0)
        return literal(t)

    def expect(self, w):
        within = 0
        if len(w) > 2 and w[-2] == 'within':
            within, w = int(w[-1]) / 1000, w[:-2]
        if len(w) < 3 or w[1] not in OPS:
            raise Fail('expect SRC.FIELD OP VALUE [within MS]; OP one of ' + ' '.join(OPS))
        ref, op, rhs = w[0], w[1], ' '.join(w[2:])
        end = self.tr.now() + within
        while True:
            got = self.get(ref)
            if isinstance(got, str):
                got = literal(got)
            if op == 'in':
                want = [self.value(x) for x in rhs.split(',')]
                ok = got in want
            else:
                want = self.value(rhs)
                try:
                    ok = {'==': got == want, '!=': got != want, '<': got < want, '<=': got <= want,
                          '>': got > want, '>=': got >= want}[op]
                except TypeError:
                    ok = False
            if ok:
                return 'got %s' % (got,)
            if self.tr.now() >= end:
                raise Fail('got %s, wanted %s %s' % (got, op, want))
            self.tr.sleep(0.05)

    # keys
    def press(self, keys, ms):
        seq = C.keyseq(keys)
        if not seq[0] or not 0 < ms < 16384:
            raise Fail('press KEYS [MS], keys not none, 1..16383 ms')
        self.keymark = len(self.tr.inbox)
        if len(seq) > 1:
            self.u.press(seq, ms)           # left>down: Left, a scan later Down with it
        else:
            self.u.keys(seq[0], ms)
        self.tr.sleep(ms / 1000 + SETTLE)

    # playing in time
    def sync(self, t):
        """The time a training run's next bar starts, from the moment its step changes (polled)."""
        s0 = prev = None
        step_s = 60 * t['beats'] / (t['tempo'] * t['steps_per_bar'])
        end = self.tr.now() + 2 * 60 * t['beats'] / t['tempo'] + 2 * step_s + 1  # count-in: rest of the bar + a bar (0.12), then a step
        while self.tr.now() < end:
            a = self.tr.now(); s = self.u.train()['step']; b = self.tr.now()
            mid = (a + b) / 2
            if s0 is not None and s is not None and s != s0:
                edge = (prev + mid) / 2                        # it changed between the two replies
                k = s + 1 + (-(s + 1)) % t['steps_per_bar']   # the next bar's first step, at least one step ahead
                return edge + (k - s) * step_s
            s0, prev = s, mid
            self.tr.sleep(0.002)
        raise Fail('the training step did not move (is a guided, graduation or free run going?)')

    def perform(self, events, bar_s, t0, period, offset=0.0, tempo=120, stop=None):
        """Send hits at t0 + (bar + frac) x bar_s: events [(bar, frac, location, velocity)]. With the hit stream on,
        each hit the unit times against the metronome gives its error to the nearest step (period ms); the later
        hits are moved by the median of the last 8 errors (as if uncorrected; 0.11: less the offset asked for, which
        0.10A's correction took back out), within 40 % of a step and 150 ms.
        A stream message is paired with the oldest hit sent at its location (counted or not: one message a hit), an
        error more than max(20 ms, period / 8) off the median is dropped, and 4 dropped in a row start it afresh.
        stop(msg) true for a message: no more hits from the next bar on (a graduation's tempo step)."""
        if not self.tr.timed:
            raise Fail('playing in time needs replies as they come: run with --via raw')
        six_ms, bar_ms = 15000 / tempo, bar_s * 1000
        lim, dev = min(0.4 * period, 150), max(20, period / 8)
        st = {'mark': len(self.tr.inbox), 'out': 0, 'uncounted': 0, 'stop_bar': None}
        pending, raw, seen, sent = [], [], [], 0

        def take(bar):
            for msg in self.tr.inbox[st['mark']:]:
                p = C.parse(msg)
                if stop and st['stop_bar'] is None and stop(p):
                    st['stop_bar'] = bar + 1
                if not (p and p[0] == 'h'):
                    continue
                h = p[1]
                i = next((i for i, x in enumerate(pending) if x[0] == h['loc']), None)
                if i is None:
                    continue
                pl, pf, pc = pending.pop(i)
                if not h['counted']:
                    st['uncounted'] += 1
                    continue
                got = h['count'] * six_ms + h['surplus_ms']
                e = (got - pf * bar_ms + period / 2) % period - period / 2
                r = e - pc * 1000 - offset * 1000          # as if not corrected, against the offset asked for (0.11)
                if len(raw) >= 3 and abs(r - median(raw[-8:])) > dev:
                    st['out'] += 1
                    if st['out'] >= 4:
                        del raw[:]
                    continue
                st['out'] = 0
                seen.append(e)
                raw.append(r)
            st['mark'] = len(self.tr.inbox)

        for bar, frac, loc, vel in sorted(events, key=lambda e: (e[0] + e[1], e[2])):
            take(bar)
            if st['stop_bar'] is not None and bar >= st['stop_bar']:
                break
            corr = max(-lim, min(lim, -median(raw[-8:]))) / 1000 if raw else 0
            due = t0 + (bar + frac) * bar_s + offset + corr
            wait = due - self.tr.now()
            if wait > 0:
                self.tr.sleep(wait)
            self.tr.send(C.build('hit', loc, vel))
            pending.append((loc, frac, corr))
            sent += 1
        self.tr.sleep(0.3)
        take(None)
        rs = C.replies(self.tr.inbox, 'hit')[-sent:] if sent else []
        bad = [r for r in rs if r[0] != 0 or r[1][3] != 1]
        if len(rs) < sent or bad:
            raise Fail('%d hits sent, %d replies, %d not taken' % (sent, len(rs), len(bad)))
        note = 'hits %d' % sent
        if seen:
            note += ', %d timed by the unit, mean %+.1f ms, worst %+.1f ms' % (len(seen), sum(seen) / len(seen), max(seen, key=abs))
        if st['uncounted']:
            note += ', %d not counted' % st['uncounted']
        if st['stop_bar'] is not None:
            note += ', stopped at bar %d: the tempo stepped' % (st['stop_bar'] + 1)
        return note

    def with_stream(self, fn):
        was = self.u.onoff('stream')
        if not was:
            self.u.onoff('stream', 1)
        try:
            return fn()
        finally:
            if not was:
                self.u.onoff('stream', 0)

    def play(self, w):
        """play LESSON|current [BARS] [offset MS]: the lesson's notes, on time, from the next bar of the run."""
        name = w[0] if w else 'current'
        bars = int(w[1]) if len(w) > 1 and w[1].isdigit() else 1
        offset = int(w[w.index('offset') + 1]) / 1000 if 'offset' in w else 0.0
        t = self.u.train()
        if t['mode'] != 'run' or t['kind'] == 'wait':
            raise Fail('play needs a guided, graduation or free run going (train mode %s, kind %s)' % (t['mode'], t['kind']))
        if name == 'current':
            files = sorted(f for f in os.listdir(self.lessons) if f.upper().endswith('.TXT'))
            if not 0 < t['lesson'] <= len(files):
                raise Fail('lesson %d: lessons/ has %d' % (t['lesson'], len(files)))
            name = files[t['lesson'] - 1]
        path = name if os.path.isfile(name) else os.path.join(self.lessons, name)
        L = lesson(open(path, encoding='ascii', errors='replace').read())
        if (L['name'].upper(), L['grid'], L['bars']) != (t['name'].upper(), t['steps_per_bar'], t['bars']):
            raise Fail('the run is %r (%d steps a bar, %d bars), %s is %r (%d, %d)' % (t['name'], t['steps_per_bar'], t['bars'],
                       os.path.basename(path), L['name'], L['grid'], L['bars']))
        spb = L['grid']
        bar_s = 60 * t['beats'] / t['tempo']

        def go():
            t0 = self.sync(t)
            ev = [(k // spb, (k % spb) / spb, loc, vel) for k in range(bars * spb)
                  for loc, vel in L['steps'][k % len(L['steps'])]]
            # the tempo is read once: a graduation's step (event 6) ends the playing at the next bar
            return self.perform(ev, bar_s, t0, bar_s * 1000 / spb, offset, t['tempo'],
                                stop=lambda p: bool(p) and p[0] == 'e' and p[1] == 6 and p[2] != t['tempo'])
        return self.with_stream(go)

    def beat(self, w):
        """beat LOC[,LOC..] every DIV for N [bars] [vel V]: DIV notes a bar; synced to a run if one is going."""
        try:
            locs = [C.location(x) for x in w[0].split(',')]
            div, bars = int(w[w.index('every') + 1]), int(w[w.index('for') + 1])
            vel = int(w[w.index('vel') + 1]) if 'vel' in w else 96
        except (ValueError, IndexError):
            raise Fail('beat LOC[,LOC..] every DIV for N bars [vel V]')
        t = self.u.train()
        if t['mode'] == 'run' and t['kind'] != 'wait':
            tempo, beats, sync = t['tempo'], t['beats'], lambda: self.sync(t)
        else:
            s = self.u.state()
            tempo, beats, sync = s['tempo'], s['beats'] or 4, lambda: self.tr.now() + 0.2
        bar_s = 60 * beats / tempo

        def go():
            t0 = sync()
            ev = [(b, k / div, loc, vel) for b in range(bars) for k in range(div) for loc in locs]
            return self.perform(ev, bar_s, t0, bar_s * 1000 / div, 0.0, tempo)
        return self.with_stream(go)

    def pattern(self, w):
        """pattern FILE [bpm N]: a pattern file (patterns/), its hits sent on schedule from now without waiting for
        each reply; then every hit must have been answered and taken. Marks `pattern` (hits, the locations used)."""
        if not w:
            raise Fail('pattern FILE [bpm N]')
        if not self.tr.timed:
            raise Fail('a pattern needs replies as they come: run with --via raw')
        path = next((p for p in (w[0], os.path.join(PATTERNS, w[0]), os.path.join(PATTERNS, w[0] + '.txt'))
                     if os.path.isfile(p)), None)
        if not path:
            raise Fail('no pattern %r in %s' % (w[0], PATTERNS))
        P = pattern(open(path, encoding='ascii', errors='replace').read())
        bpm = int(w[w.index('bpm') + 1]) if 'bpm' in w else P['tempo']
        beat_s = 60 / bpm
        ev = sorted((b * beat_s + dt, loc, vel) for b, dt, loc, vel in P['events'])
        mark, t0, sends, late = len(self.tr.inbox), self.tr.now() + 0.2 + FLAM, [], 0.0
        for t, loc, vel in ev:
            wait = t0 + t - self.tr.now()
            if wait > 0:
                self.tr.sleep(wait)
            late = max(late, -wait)
            sends.append(self.tr.now())
            self.tr.send(C.build('hit', loc, vel))
        self.tr.sleep(0.5)
        got = [(i, C.parse(m)) for i, m in enumerate(self.tr.inbox[mark:], mark)]
        rs = [(i, p) for i, p in got if p and p[0] == 'r' and p[1] == C.CMD['hit']]
        bad = sum(1 for (i, p), (_, loc, vel) in zip(rs, ev) if p[2] != 0 or p[3][:4] != [loc, vel, loc, 1])
        self.marks['pattern'] = {'hits': len(ev), 'locations': len({loc for _, loc, _ in ev})}
        if len(rs) != len(ev) or bad:
            raise Fail('%d hits sent, %d replies, %d not as sent or not taken' % (len(ev), len(rs), bad))
        note = 'hits %d in %.1f s at %d BPM, %d locations, sends at most %.0f ms late' % (
            len(ev), ev[-1][0] - ev[0][0], bpm, self.marks['pattern']['locations'], late * 1000)
        times = getattr(self.tr, 'times', None)
        if times is not None and len(times) >= len(self.tr.inbox):
            lag = [(times[i] - s0) * 1000 for (i, _), s0 in zip(rs, sends)]
            note += ', replies %.0f ms after the send at the median, %.0f ms at most' % (median(lag), max(lag))
        return note

    # the steps
    def step(self, w):
        v, a = w[0].lower(), w[1:]
        u = self.u
        if v in ('press', 'hold'):
            if v == 'hold' and len(a) < 2:
                raise Fail('hold KEYS MS')
            self.press(a[0], int(a[1]) if len(a) > 1 else 150)
        elif v == 'hit':
            u.hit(C.location(a[0]), int(a[1]))
            self.tr.sleep(0.05)
        elif v == 'wait':
            self.tr.sleep(int(a[0]) / 1000)
        elif v == 'set':
            if a[0] == 'tempo':
                u.tempo(int(a[1]))
            elif a[0] in C.LOCS:                # 1.0RC3: set LOCATION FIELD VALUE, the restore steps put it back
                u.setpad(C.location(a[0]), a[1], self.value(a[2]))
            elif a[0] in SWITCHES:
                u.onoff(a[0], C.onoff(a[1]))
            elif a[0] in C.SETTINGS:
                u.setting(a[0], a[1])          # 0.11: set window easy|normal|tight (0.16: gentle), set pulse|accent|dropout on|off
            else:
                raise Fail('set tempo N | set LOCATION FIELD VALUE | set %s on|off | set window gentle|easy|normal|tight | set pulse|accent|dropout on|off | set notes as_written|1/4|1/8|1/16 | set vcurve linear|soft|vsoft|weak|full' % '|'.join(SWITCHES))
        elif v == 'train':
            if a[0] == 'start':
                k = a[2].lower() if len(a) > 2 else 'guided'
                u.ask('tstart', int(a[1]), *([C.TKINDS.index(k)] if k != 'guided' else []))
            elif a[0] == 'stop':
                u.ask('tstop')
            else:
                raise Fail('train start N [kind] | train stop')
        elif v == 'metrics' and a[:1] == ['reset']:
            u.ask('mreset')
        elif v == 'mark':
            for src in a or ['state', 'train']:
                self.marks[src] = self.source(src)
        elif v == 'expect':
            return self.expect(a)
        elif v == 'play':
            return self.play(a)
        elif v == 'beat':
            return self.beat(a)
        elif v == 'pattern':
            return self.pattern(a)
        elif v == 'screenshot':
            fb = u.screen()
            os.makedirs(self.shots, exist_ok=True)
            p = os.path.join(self.shots, (a[0] if a else 'screen') + '.png')
            C.save_screen(fb, p)
            return p
        elif v == 'echo':
            return ' '.join(a)
        else:
            raise Fail('unknown step %r' % v)

    def snapshot(self):
        self.saved = {k: self.u.onoff(k) for k in SWITCHES}
        self.saved['tempo'] = self.u.tempo()
        g = C.decode_globals(self.u.ask('getglob'))     # 0.11: the metronome help settings (none on a unit before 0.11)
        self.saved['settings'] = {k: g[k] for k in C.SETTINGS if k in g}
        return self.saved

    def put_back(self):
        """Keys released, training stopped, then each saved switch and the tempo as they were."""
        u, s = self.u, self.saved
        u.keys(0)
        if u.train()['mode'] != 'off':
            u.ask('tstop')
            self.tr.sleep(0.3)
        for k in SWITCHES:
            if u.onoff(k) != s[k]:
                u.onoff(k, s[k])
        if u.tempo() != s['tempo']:
            u.tempo(s['tempo'])
        for k, raw in s['settings'].items():
            i = [g[0] for g in C.GLOBALS].index(k)
            if C.decode_globals(u.ask('getglob'))[k] != raw:
                u.ask('setglob', i + 1, *C.u14(raw))
        g = C.decode_globals(u.ask('getglob'))
        changed = [k for k in SWITCHES if u.onoff(k) != s[k]] + (['tempo'] if u.tempo() != s['tempo'] else [])
        changed += [k for k, raw in s['settings'].items() if g[k] != raw]
        if changed:
            raise Fail('not put back: ' + ', '.join(changed))

    def run(self, steps, restore, title='scenario'):
        """Run the steps (stopping at the first failure), then the restore steps and put_back. -> failures."""
        fails = passes = 0
        bad = [(n, w[0]) for n, w in steps + restore if w[0].lower() not in VERBS]
        if bad:                                   # before anything is sent
            self.out('FAIL  unknown steps: %s' % ', '.join('line %d %r' % b for b in bad))
            return 1
        try:
            self.snapshot()
        except (C.SpadError, Fail) as e:
            self.out('FAIL  start: %s' % e)
            return 1
        try:
            for i, (n, w) in enumerate(steps):
                try:
                    note = self.step(w)
                    passes += 1
                    self.out('PASS  %3d  %s%s' % (n, ' '.join(w), '  (%s)' % note if note else ''))
                except (C.SpadError, Fail, ValueError, IndexError, KeyError) as e:
                    fails += 1
                    self.out('FAIL  %3d  %s  -- %s' % (n, ' '.join(w), e))
                    for n2, w2 in steps[i + 1:]:
                        self.out('SKIP  %3d  %s' % (n2, ' '.join(w2)))
                    break
        finally:
            for n, w in restore:
                try:
                    self.step(w)
                    self.out('PASS  %3d  restore: %s' % (n, ' '.join(w)))
                except (C.SpadError, Fail, ValueError, IndexError, KeyError) as e:
                    fails += 1
                    self.out('FAIL  %3d  restore: %s  -- %s' % (n, ' '.join(w), e))
            try:
                self.put_back()
                self.out('PASS       put back: keys, training, %s' % ', '.join(SWITCHES + ('tempo',) + tuple(self.saved['settings'])))
            except (C.SpadError, Fail) as e:
                fails += 1
                self.out('FAIL       put back: %s' % e)
        self.out('%s: %s, %d steps passed, %d failed' % (title, 'PASS' if not fails else 'FAIL', passes, fails))
        return fails


def main(unit, words, shots=None):
    """spadctl.py test NAME [NAME ...] | test list -> exit code."""
    if not words or words[0] == 'list':
        print('\n'.join(names()))
        return 0
    fails = 0
    for name in words:
        try:
            path = find(name)
        except Fail as e:
            print(e)
            return 2
        title = os.path.basename(path)[:-4] if path.endswith('.txt') else path
        steps, restore = parse(open(path).read())
        fails += Runner(unit, shots or os.path.join('shots', title)).run(steps, restore, title)
    return 1 if fails else 0
