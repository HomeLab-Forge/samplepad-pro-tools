"""spadtake: recorded takes for spadweb's Replay, and the jam feed that keeps them.

A take is a few bars as they were played, next to the grid they were played against:

    {'id', 'kind': 'jam' | 'run', 'ts': ms, 'title', 'beats', 'steps_per_bar', 'window': 'GENTLE' ... | 'JAM',
     'rows': {ROLE: cells},                      the expected pattern; bar b reads it from step lb * steps_per_bar
     'bars': [{'ms': bar length, 'lb': lesson bar, 'hits': [[ms from the bar's start, ROLE, velocity], ...]}]}

classify() lays each bar's hits against its expected notes (on time, early, late, missed, extra) and words it gently
per window of bars; replay_notes() turns a take into MIDI notes, as played or as written, for the unit to play.
Python 3 standard library only.
"""
import json, math, os, threading, time
from collections import deque

ALIAS = {'KP': 'KK', 'E1A': 'E1', 'E1B': 'E1'}         # one lane and one pad note for the same instrument
WORD = {'CR': 'crash', 'RD': 'ride', 'HH': 'hi-hat', 'T1': 'tom 1', 'T2': 'tom 2', 'SN': 'snare', 'FT': 'floor tom',
        'KK': 'kick', 'E1': 'ext 1', 'E2': 'ext 2'}
NUM = ['no', 'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine', 'ten']
DOUBLE_MS = 120                                        # the same pad again within this: a bounce, never an extra
MAX_RUN_BARS = 32


def lane(r): return ALIAS.get(r, r)
def is_note(c): return c not in '-.'
def num(n): return NUM[n] if 0 <= n < len(NUM) else str(n)
def plural(word, n): return word if n == 1 else word + 's'


def window_bars(take):
    """How many bars the replay shows at once: 2 of 16ths, 4 of anything coarser."""
    return 2 if take['steps_per_bar'] >= 12 else 4


def double_ms(step):
    """How soon after a stroke the same pad again is a bounce of the stick: a third of a step at most, as the trainer."""
    return min(DOUBLE_MS, step / 3.0)


def click_ms(w, bpm, step):
    """How close a stroke must be to be drawn as on the click (green). The trainer's GENTLE window is wide, so that a
    bar passes; at 8ths it covers most of the time there is. What is inside it but not this close is 'near' (amber)."""
    return min(w, max(40.0, (420 - 2 * bpm) / 3.0), step / 4.0)


def on_ms(take, bar):
    """The 'on time' window for a bar, in ms: the trainer's for a lesson run, for the jam a third of a 16th or so."""
    spb, beats = take['steps_per_bar'], take.get('beats') or 4
    step = bar['ms'] / spb
    if bar.get('w'):                                   # as the trainer had it when the bar was played
        return min(bar['w'], step / 2.0)
    bpm = beats * 60000.0 / bar['ms']
    w = (take.get('window') or 'GENTLE').upper()
    easy = max(40.0, (420 - 2 * bpm) / 3.0)
    tol = min(50.0, (35 * 150 + int(bpm) // 2) // max(30, int(bpm)))
    ms = {'GENTLE': max(80.0, 2 * easy), 'EASY': easy, 'NORMAL': tol, 'TIGHT': tol / 2.0,
          'JAM': min(easy, 0.35 * bar['ms'] / 16)}.get(w, easy)
    return min(ms, step / 2.0)


def expected(take, b):
    """Bar b's notes as written: [(step, ROLE, cell)]."""
    spb, lb = take['steps_per_bar'], take['bars'][b].get('lb') or 0
    out = []
    for r, cells in take['rows'].items():
        n = len(cells)
        for j in range(spb):
            c = cells[(lb * spb + j) % n] if n else '-'
            if is_note(c):
                out.append((j, r, c))
    return sorted(out)


def match_bar(take, b):
    """-> (notes, extras): each expected note {'s', 'r', 'st': on|early|late|missed, 'off', 'v', 't'}, each hit that
    matched nothing {'t', 'r', 'v'}. The closest pairs on the same lane go first, within half the way to that pad's
    next note (at least half a step, at most half a beat)."""
    bar = take['bars'][b]
    spb = take['steps_per_bar']
    step = bar['ms'] / spb
    w = on_ms(take, bar)
    close = click_ms(w, (take.get('beats') or 4) * 60000.0 / bar['ms'], step)
    exp = expected(take, b)
    hits = sorted(bar['hits'])
    beat = spb / float(take.get('beats') or 4)
    at = {}
    for j, r, c in exp:
        at.setdefault(lane(r), []).append(j)
    pairs = []
    for ei, (j, r, c) in enumerate(exp):
        near = [abs(j - k) for k in at[lane(r)] if k != j]
        reach = max(0.5, min(min(near) / 2.0 if near else beat, beat / 2.0)) * step   # half way to the next note on
        for hi, (t, hr, v) in enumerate(hits):                                     # that pad, at most half a beat
            off = t - j * step
            if lane(hr) == lane(r) and abs(off) < reach:
                pairs.append((abs(off), ei, hi, off))
    pairs.sort()
    e_used, h_used = {}, {}
    for _, ei, hi, off in pairs:
        if ei in e_used or hi in h_used:
            continue
        e_used[ei], h_used[hi] = (hi, off), ei
    notes = []
    for ei, (j, r, c) in enumerate(exp):
        if ei in e_used:
            hi, off = e_used[ei]
            t, hr, v = hits[hi]
            st = 'on' if abs(off) <= w else 'early' if off < 0 else 'late'
            notes.append({'s': j, 'r': r, 'st': st, 'off': round(off), 'v': v, 't': round(t, 1), 'far': abs(off) > 2 * w,
                          'near': st == 'on' and abs(off) > close})
        else:
            notes.append({'s': j, 'r': r, 'st': 'missed'})
    extras = []
    kept = [hits[hi] for hi in h_used]
    for hi, (t, hr, v) in enumerate(hits):
        if hi in h_used:
            continue
        if any(lane(kr) == lane(hr) and abs(kt - t) <= double_ms(step) for kt, kr, _ in kept):
            continue                                   # a bounce or a flam: not counted against anyone
        extras.append({'t': round(t, 1), 'r': hr, 'v': v})
        kept.append((t, hr, v))
    return notes, extras


def place(j, spb, beats):
    """Where a step falls, as a drummer says it: 'on 3', 'on the & of 2', 'on the e of 1'."""
    sub = spb // beats if beats and spb % beats == 0 else 0
    if not sub:
        return 'on step %d' % (j + 1)
    beat, i = j // sub + 1, j % sub
    if i == 0:
        return 'on %d' % beat
    if sub == 2 or (sub == 4 and i == 2):
        return 'on the & of %d' % beat
    if sub == 4:
        return 'on the %s of %d' % ('e' if i == 1 else 'a', beat)
    return 'just after %d' % beat


def and_list(xs):
    return xs[0] if len(xs) == 1 else ', '.join(xs[:-1]) + ' and ' + xs[-1]


def words(take, bars, first):
    """A short, calm summary of some bars: what went well first, then at most two things to look at."""
    spb, beats = take['steps_per_bar'], take.get('beats') or 4
    notes = [(i, n) for i, (ns, _) in enumerate(bars) for n in ns]
    extras = sum(len(x) for _, x in bars)
    total = len(notes)
    on = sum(1 for _, n in notes if n['st'] == 'on')
    if not total:
        return 'Nothing written in these bars.'
    details = []
    # timing: the same note early or late in at least half the bars it comes in
    occ, off = {}, {}
    for i, n in notes:
        k = (lane(n['r']), n['s'])
        occ[k] = occ.get(k, 0) + 1
        if n['st'] in ('early', 'late'):
            off.setdefault((k, n['st']), []).append(n)
    groups = {}
    for (k, st), ns in off.items():
        if len(ns) * 2 >= occ[k]:
            groups.setdefault((k[0], st), []).append((len(ns), k[1], ns))
    timing = []
    for (ln, st), gs in groups.items():
        gs.sort(key=lambda g: (-g[0], g[1]))
        far = any(n.get('far') for g in gs for n in g[2])
        how = ('a little ' if far else 'a touch ') + st
        n = sum(g[0] for g in gs)
        if len(gs) >= 3:
            timing.append((n, '%s %s in places' % (WORD.get(ln, ln), how)))
        else:
            spots = [place(s, spb, beats) for _, s, _ in sorted(gs, key=lambda g: g[1])]
            spots = [spots[0]] + [x[3:] if x.startswith('on ') else x for x in spots[1:]]
            timing.append((n, '%s %s %s' % (WORD.get(ln, ln), how, and_list(spots))))
    details += [t for _, t in sorted(timing, key=lambda x: -x[0])]
    if not timing:                                     # nothing that keeps coming back: the odd note, by bar
        single = {}
        for i, n in notes:
            if n['st'] in ('early', 'late'):
                g = single.setdefault((i, n['st']), [])
                w = WORD.get(lane(n['r']), n['r'])
                if w not in g:
                    g.append(w)
        if 0 < len(single) <= 2:
            for (i, st), ws in sorted(single.items()):
                details.append('%s a touch %s in bar %d' % (and_list(ws), st, i + 1))
    # missed notes
    missed = [(i, lane(n['r'])) for i, n in notes if n['st'] == 'missed']
    if missed:
        in_bars = sorted({i for i, _ in missed})
        lanes = sorted({ln for _, ln in missed})
        if len(in_bars) == 1:
            where = ' in bar %d' % (in_bars[0] + 1)
        else:
            where = ''
        if len(lanes) == 1:
            w = WORD.get(lanes[0], lanes[0])
            n = len(missed)
            details.append(('%s %s missed%s' % (num(n) if n < 3 or where else 'a few', plural(w, n), where)))
        else:
            details.append('%s notes missed%s' % (num(len(missed)) if len(missed) <= 10 else 'a few', where))
    # force
    vel = {}
    for _, n in notes:
        if 'v' in n:
            vel.setdefault(lane(n['r']), []).append(n['v'])
    for ln, vs in sorted(vel.items(), key=lambda x: -len(x[1])):
        if len(vs) >= 4:
            m = sum(vs) / len(vs)
            sd = math.sqrt(sum((v - m) ** 2 for v in vs) / len(vs))
            if sd > 18:
                details.append('%s force a little uneven' % WORD.get(ln, ln))
                break
    near = sum(1 for _, n in notes if n.get('near'))
    if near * 4 >= total:
        details.append('%d of those close to the click rather than on it' % near)
    if extras >= 2:
        details.append('a couple of extra notes' if extras == 2 else 'a few extra notes')
    ratio = on / total
    if on == total and not details:
        return 'Every note on time. Lovely.'
    if on == total:
        lead = 'Every note on time.'
    else:
        lead = ('Nearly all on time (%d of %d).' if ratio >= 0.85 else 'Mostly on time (%d of %d).' if ratio >= 0.6
                else 'A good start: %d of %d on time.') % (on, total)
    if not details:
        return lead + ' Lovely.'
    text = ', '.join(details[:2])
    return '%s %s.' % (lead, text[0].upper() + text[1:])


def classify(take):
    """-> {'bars': [{'notes', 'extras'}], 'windows': [{'first', 'count', 'summary', 'on', 'notes', 'missed',
    'extras', 'off'}], 'show': the window to open first (the one with most to look at)}."""
    bars = [match_bar(take, b) for b in range(len(take['bars']))]
    size = window_bars(take)
    wins = []
    for first in range(0, max(1, len(bars)), size):
        part = bars[first:first + size]
        ns = [n for b in part for n in b[0]]
        c = {'first': first, 'count': len(part), 'summary': words(take, part, first),
             'notes': len(ns), 'on': sum(1 for n in ns if n['st'] == 'on'),
             'off': sum(1 for n in ns if n['st'] in ('early', 'late')),
             'missed': sum(1 for n in ns if n['st'] == 'missed'), 'extras': sum(len(b[1]) for b in part)}
        wins.append(c)
    show = 0
    if take.get('kind') == 'run' and wins:
        show = max(range(len(wins)), key=lambda i: (wins[i]['notes'] - wins[i]['on'] + wins[i]['extras'], i))
        if wins[show]['notes'] == wins[show]['on'] and not wins[show]['extras']:
            show = len(wins) - 1
    return {'bars': [{'notes': n, 'extras': x} for n, x in bars], 'windows': wins, 'show': show}


def replay_notes(take, pad_notes, which='played', channel=9, first=0, count=None):
    """A take -> [(seconds from now, MIDI bytes)]: note on and, 40 ms later, note off, for bars first.. (count of them),
    as played (each hit at its time and velocity) or as written ('right': each note on its step, at the player's own
    average force for that pad). pad_notes: ROLE -> note number (the unit's pad settings)."""
    bars = take['bars'][first:first + count if count else None]
    spb = take['steps_per_bar']
    vs = {}
    for bar in take['bars']:
        for _, r, v in bar['hits']:
            vs.setdefault(lane(r), []).append(v)
    avg = {k: int(round(sum(v) / len(v))) for k, v in vs.items()}
    events, t0 = [], 0.0
    for b, bar in enumerate(bars, first):
        if which == 'played':
            for t, r, v in bar['hits']:
                events.append((t0 + t / 1000.0, lane(r), max(1, min(127, int(v)))))
        else:
            step = bar['ms'] / spb / 1000.0
            for j, r, c in expected(take, b):
                v = 127 if c in 'XCHO' else 50 if c == 'g' else avg.get(lane(r), 96)
                events.append((t0 + j * step, lane(r), v))
        t0 += bar['ms'] / 1000.0
    if not events:
        return []
    lead = max(0.0, -min(e[0] for e in events))
    out = []
    for t, r, v in events:
        n = pad_notes.get(r)
        if n is None:
            continue
        out.append((t + lead, bytes([0x90 | channel, n & 0x7F, v])))
        out.append((t + lead + 0.04, bytes([0x80 | channel, n & 0x7F, 0])))
    return sorted(out, key=lambda x: x[0])


def with_marks(item):
    """A feed item or a run's take, ready for the page: its take classified."""
    tk = item.get('take')
    if not tk:
        return item
    return dict(item, take=dict(tk, marks=classify(tk)))


# --- the jam feed ------------------------------------------------------------------------------------------------------------

class Feed:
    """What the jam coach found, kept: phrases (with their take), tips and ideas, newest last. Each item is a line
    {"type": "feed", ...} in the log; a {"type": "feed_clear"} line clears what came before it. Nothing is deleted
    from the log."""
    LIMIT = 300

    def __init__(self, log=None, publish=None, out=print):
        self.log, self.publish, self.out = log, publish or (lambda kind, data: None), out
        self.items = deque(maxlen=self.LIMIT)
        self.lock = threading.Lock()
        self.n = 0
        self.cleared_at = 0
        for rec in read_log(log):
            if rec.get('type') == 'feed_clear':
                self.items.clear()
                self.cleared_at = rec.get('ts', 0)
            elif rec.get('type') == 'feed':
                rec.pop('type', None)
                self.items.append(rec)

    def write(self, rec):
        if not self.log:
            return
        try:
            with open(self.log, 'a') as f:
                f.write(json.dumps(rec, sort_keys=True, separators=(',', ':')) + '\n')
        except OSError as e:
            self.out('spadweb: cannot write %s: %s' % (self.log, e.strerror))

    def add(self, kind, **data):
        now = time.time()
        with self.lock:
            self.n += 1
            id_ = '%d-%s-%d' % (int(now * 1000), kind, self.n)
            item = dict(data, id=id_, kind=kind, ts=int(now * 1000))
            if item.get('take'):
                item['take'] = dict(item['take'], id=id_)
            self.items.append(item)
        self.write(dict(item, type='feed'))
        self.publish('feed_item', {'item': with_marks(item)})
        return item

    def clear(self):
        with self.lock:
            n = len(self.items)
            self.items.clear()
            self.cleared_at = int(time.time() * 1000)
        self.write({'type': 'feed_clear', 'ts': self.cleared_at})
        self.publish('feed', {'items': [], 'cleared': True})
        return n

    def recent(self, n=100):
        with self.lock:
            items = list(self.items)[-n:]
        return [with_marks(i) for i in items]

    def find(self, id_):
        with self.lock:
            return next((i for i in reversed(self.items) if i['id'] == id_), None)


def read_log(path):
    """Every JSON line of a log; lines that do not parse are skipped."""
    if not path or not os.path.exists(path):
        return []
    out = []
    with open(path, errors='replace') as f:
        for line in f:
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            if isinstance(rec, dict):
                out.append(rec)
    return out
