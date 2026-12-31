"""Jam: listens to free playing (no lesson) and works out the pulse, the groove and what to suggest.

Used by spadweb.py; no MIDI of its own. Hits go in (time, location, velocity, and the unit's metronome count and
surplus when the metronome timed them); a bar at a time an analysis comes out:

- the pulse: with the metronome on, the unit's own count and surplus put each hit on the grid; with it off, the
  tempo is inferred from the gaps between onsets (hits within 60 ms are one onset, so doubles and chords do not
  count twice), as the median gap refined to the subdivision that fits them all, folded into 50..130 BPM and
  smoothed over updates. How much the gaps wander gives "steady", "fairly steady" or "free";
- the bars: hits quantised to 16ths, the bar line where the kick falls most on 1 (and the snare on 2 and 4);
- the phrase: the shortest of 1, 2 and 4 bars that repeats (a bar matches another with at most one note more or
  less), and "the groove you're playing" as the notes most of its repeats have;
- a name: the closest starter lesson (lessons/) or style (rock, half time, four on the floor, 8th or 16th hi-hat),
  by how many steps they share;
- how it is played: per pad timing (ahead, behind, ahead on the &s) and evenness of force, where in the phrase it
  loosens, and whether the tempo creeps;
- suggestions: gentle, rule-based, at most one every few phrases, never the same words twice, something good said
  first; an AI (a local LLM, as spadcoach.py's --ai) may add one sentence and a small variation of the groove,
  which is checked (same length, playable, exactly one note changed) before it is shown.
"""
import json, math, re, threading, time
from collections import deque

STEPS = 16                                            # 16ths in a bar of 4/4
CHORD_S = 0.06                                        # hits closer than this are one onset
TAKE_BARS = 8                                         # a jam take: up to this many bars
DOUBLE_S = 0.06                                       # the same pad again within this: a double, not a note
ROLE = {1: 'CR', 2: 'RD', 3: 'T1', 4: 'T2', 5: 'FT', 6: 'KK', 7: 'SN', 8: 'HH', 9: 'E1', 10: 'E1', 11: 'E2',
        12: 'KK', 13: 'HH', 14: 'HH', 15: 'HH', 17: 'CR'}   # the hi-hat pedal (16) is not a note
# A pad's role from the note its kit gives it: core16 bank B (52-67, the card kits) over General MIDI (35-51, the
# factory kits). The stick click (56, sidestick) has none: it is not scored.
NOTE_ROLE = {35: 'KK', 36: 'KK', 37: 'SN', 38: 'SN', 39: 'SN', 40: 'SN', 41: 'FT', 42: 'HH', 43: 'FT', 44: 'HH',
             45: 'T2', 46: 'HH', 47: 'T2', 48: 'T1', 49: 'CR', 50: 'T1', 51: 'RD',
             52: 'CR', 53: 'KK', 54: 'KK', 55: 'CR', 57: 'SN', 58: 'SN', 59: 'SN', 60: 'HH', 61: 'HH', 62: 'HH',
             63: 'RD', 64: 'T1', 65: 'T2', 66: 'FT', 67: 'CR'}
ROLE_ORDER = ['CR', 'RD', 'HH', 'T1', 'T2', 'SN', 'FT', 'KK', 'E1', 'E2']
NAMES = {'CR': 'crash', 'RD': 'ride', 'HH': 'hi-hat', 'T1': 'tom 1', 'T2': 'tom 2', 'SN': 'snare', 'FT': 'floor tom',
         'KK': 'kick', 'E1': 'ext 1', 'E2': 'ext 2'}
HANDS = {'CR', 'RD', 'HH', 'T1', 'T2', 'SN', 'FT', 'E1', 'E2'}


def grid_set(rows):
    """{'HH': 'x-x-', ...} -> {(step, role)} of the notes."""
    return {(i, r) for r, cells in rows.items() for i, c in enumerate(cells) if c not in '-.'}


def rows_of(cells, steps):
    """{(step, role)} -> {'HH': 'x-x-...'} with the roles in lane order."""
    out = {}
    for r in ROLE_ORDER:
        if any(rr == r for _, rr in cells):
            out[r] = ''.join('x' if (i, r) in cells else '-' for i in range(steps))
    return out


def style(**rows):
    return {k: v for k, v in rows.items()}


STYLES = [
    ('Rock beat', style(HH='x-x-x-x-x-x-x-x-', SN='----x-------x---', KK='x-------x-------')),
    ('Half time', style(HH='x-x-x-x-x-x-x-x-', SN='--------x-------', KK='x---------------')),
    ('Four on the floor', style(HH='--x---x---x---x-', SN='----x-------x---', KK='x---x---x---x---')),
    ('Hi-hat 8ths', style(HH='x-x-x-x-x-x-x-x-')),
    ('Hi-hat 16ths', style(HH='xxxxxxxxxxxxxxxx')),
    ('Quarter notes', style(SN='x---x---x---x---')),
]


def lesson_templates(lessons):
    """The starter lessons as 16-step bars (4/4 lessons whose grid divides 16), first bar."""
    out = []
    for L in lessons or ():
        if L.get('error') or L.get('beats') != 4 or STEPS % L.get('grid', 0) or L.get('number') is None:
            continue
        k = STEPS // L['grid']
        rows = {}
        for r, cells in L['rows'].items():
            r = 'KK' if r == 'KP' else r
            bar = cells[:L['grid']]
            rows[r] = ''.join((c if c not in 'cChHoOgX' else 'x') + '-' * (k - 1) for c in bar)
        out.append(('lesson %d' % L['number'], L['name'], rows, L['number']))
    return out


def jaccard(a, b):
    u = a | b
    return len(a & b) / len(u) if u else 0.0


def match(a, b):
    """Two bars are the same groove when they differ by at most one note (or 15 % of a busy bar)."""
    return len(a ^ b) <= max(1, int(0.15 * max(len(a), len(b))))


def median(xs):
    s = sorted(xs)
    n = len(s)
    return (s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2) if n else 0.0


def mean(xs): return sum(xs) / len(xs) if xs else 0.0


def sd(xs):
    if len(xs) < 2:
        return 0.0
    m = mean(xs)
    return math.sqrt(sum((x - m) ** 2 for x in xs) / (len(xs) - 1))


def norm(t): return ' '.join(''.join(c for c in (t or '').lower() if c.isalnum() or c == ' ').split())


# --- the pulse -------------------------------------------------------------------------------------------------------------

def onsets(hits):
    """Hits [(t, role, vel)] sorted -> onset times: hits within CHORD_S of the first of a group are one onset."""
    out = []
    for t, *_ in hits:
        if not out or t - out[-1] > CHORD_S:
            out.append(t)
    return out


def infer_tempo(ts, lo=50, hi=130):
    """Onset times -> (BPM, the subdivision in s, the gaps' wander in ms) or None with too few onsets.
    The median gap is taken as the subdivision and refined to the one every gap is a whole number of; the beat is
    that doubled or halved into lo..hi BPM."""
    gaps = [b - a for a, b in zip(ts, ts[1:]) if b - a > CHORD_S]
    gaps = [g for g in gaps if g < 2.5]
    if len(gaps) < 6:
        return None
    sub = median(gaps)
    for _ in range(3):
        kept = [(g, max(1, round(g / sub))) for g in gaps]
        kept = [(g, k) for g, k in kept if abs(g / k - sub) < 0.25 * sub]
        if len(kept) < 4:
            return None
        sub = sum(g for g, _ in kept) / sum(k for _, k in kept)
    resid = [(g - k * sub) * 1000 for g, k in kept]
    beat = sub
    while 60 / beat >= hi:
        beat *= 2
    while 60 / beat < lo:
        beat /= 2
    return 60 / beat, sub, sd(resid)


def phase_of(ts, step):
    """A point of the grid of `step` s that sits best under the onsets (the circular mean of each onset's place in a
    step), near the first onset: times stay small, so a tempo change does not move far-off bar lines."""
    if not ts:
        return 0.0
    ref = ts[0]
    c = sum(math.cos(2 * math.pi * ((t - ref) % step) / step) for t in ts)
    s = sum(math.sin(2 * math.pi * ((t - ref) % step) / step) for t in ts)
    return ref + (math.atan2(s, c) / (2 * math.pi)) % 1 * step


def bar_score(hits, step, origin):
    """How well bars of 16 `step`s hold a groove, for each place the bar line could be: the kick on 1 (3 points) and
    3 (1.5), the snare on 2 and 4 (2 each), or on 3 in a bar with no snare on 2 or 4 (half time, 1.5); a crash on 1
    (1) and toms in the second half (0.5 each), where a fill ends a bar.
    -> (points a bar at the best place, that place, the totals for every place)."""
    if not hits:
        return 0.0, 0, [0.0] * STEPS
    gs = [(round((t - origin) / step), r) for t, r, *_ in hits if r in ('KK', 'SN', 'T1', 'T2', 'FT', 'CR')]
    totals = [0.0] * STEPS
    for d in range(STEPS):
        bars = {}
        for g, r in gs:
            bars.setdefault((g - d) // STEPS, set()).add(((g - d) % STEPS, r))
        pts = 0.0
        for cells in bars.values():
            pts += 3 * ((0, 'KK') in cells) + 1.5 * ((8, 'KK') in cells) + 2 * ((4, 'SN') in cells) + \
                2 * ((12, 'SN') in cells)
            if (8, 'SN') in cells and (4, 'SN') not in cells and (12, 'SN') not in cells:
                pts += 1.5
            pts += 1 * ((0, 'CR') in cells)            # a crash on 1, and a fill at the end of the bar
            pts += 0.5 * sum(1 for s, r in cells if r in ('T1', 'T2', 'FT') and s >= 8)
        totals[d] = pts
    best = max(range(STEPS), key=lambda d: (totals[d], -d))
    span = (hits[-1][0] - hits[0][0]) / (STEPS * step) + 1
    return totals[best] / max(1.0, span), best, totals


def steady_word(ms):
    return 'steady' if ms < 20 else 'fairly steady' if ms < 40 else 'free'


# --- variations ---------------------------------------------------------------------------------------------------------------

def playable(cells, steps):
    """At most two hands and a foot at once."""
    for i in range(steps):
        at = [r for s, r in cells if s == i]
        if sum(1 for r in at if r in HANDS) > 2 or len(at) > 3:
            return False
    return True


def validate_variation(groove, var):
    """A variation (rows) against the groove (rows): -> (True, the one change) or (False, why)."""
    if not isinstance(var, dict) or not var:
        return False, 'not a grid'
    steps = len(next(iter(groove.values()))) if groove else STEPS
    for r, cells in var.items():
        if r not in NAMES:
            return False, 'unknown pad %s' % r
        if not isinstance(cells, str) or len(cells) != steps:
            return False, 'not %d steps' % steps
        if any(c not in 'x-.X' for c in cells):
            return False, 'bad cell'
    a, b = grid_set(groove), grid_set(var)
    diff = a ^ b
    kinds = {(s % STEPS, r) for s, r in diff}
    if len(kinds) != 1:
        return False, '%d changes, not one' % len(kinds)
    if len(b) < 2:
        return False, 'too few notes'
    if not playable(b, steps):
        return False, 'more than two hands at once'
    (s, r), = kinds
    return True, {'step': s, 'role': r, 'added': bool(diff & b)}


def count_word(s):
    """A 16th in the bar as a drummer says it: 1, the e of 1, the & of 1, the a of 1 ..."""
    beat, k = s // 4 + 1, s % 4
    return str(beat) if k == 0 else 'the %s of %d' % (['', 'e', '&', 'a'][k], beat)


def change_text(ch):
    where = count_word(ch['step'])
    return '%s %s %s' % (NAMES[ch['role']].capitalize(), 'on' if ch['added'] else 'off', where)


IDEAS = [((10, 'KK'), True, lambda g: (8, 'KK') in g), ((14, 'KK'), True, lambda g: (8, 'KK') in g),
         ((6, 'KK'), True, lambda g: (0, 'KK') in g), ((12, 'SN'), True, lambda g: (4, 'SN') in g),
         ((4, 'SN'), True, lambda g: (12, 'SN') in g), ((15, 'SN'), True, lambda g: (12, 'SN') in g),
         ((14, 'HH'), False, lambda g: (14, 'HH') in g and (12, 'HH') in g),
         ((0, 'KK'), True, lambda g: any(r == 'HH' for _, r in g)), ((8, 'KK'), True, lambda g: (0, 'KK') in g)]


def rule_variation(groove, avoid=()):
    """A one-note idea for the groove (rows): -> (rows, change) or None."""
    cells = grid_set(groove)
    steps = len(next(iter(groove.values()))) if groove else STEPS
    one = {(s, r) for s, r in cells if s < STEPS}
    for (s, r), add, fits in IDEAS:
        if not fits(one) or (((s, r) in one) == add) or (s, r) in avoid:
            continue
        new = set(cells)
        for b in range(0, steps, STEPS):
            (new.add if add else new.discard)((b + s, r))
        rows = rows_of(new, steps)
        for k in groove:
            rows.setdefault(k, '-' * steps)
        ok, ch = validate_variation(groove, rows)
        if ok:
            return rows, ch
    return None


# --- the AI ----------------------------------------------------------------------------------------------------------------

JAM_PROMPT = (
    "You are a warm, patient drum teacher listening to a player starting out, for whom fine motor control is hard, "
    "jam freely on an electronic kit. You get JSON: the tempo they keep, how steady it is, the groove they repeat as "
    "a grid (16 steps a bar, one string per pad: x a note, - a rest; HH hi-hat, SN snare, KK kick), how each pad is "
    "played, where it loosens, and recent_tips already said. Answer with JSON only: {\"tip\": one spoken sentence of "
    "at most 12 words, relaxed and encouraging, never mentioning mistakes, \"variation\": the same grid with exactly "
    "one note added or removed that would be fun and easy to try, or null}. Never repeat recent_tips.")


def parse_answer(raw):
    """The model's answer -> (tip text or None, variation rows or None)."""
    t = raw or ''
    if '</think>' in t:
        t = t.rsplit('</think>', 1)[1]
    m = re.search(r'\{.*\}', t, re.S)
    if m:
        try:
            d = json.loads(m.group(0))
            var = d.get('variation')
            return (d.get('tip') or None), (var if isinstance(var, dict) else None)
        except ValueError:
            pass
    return t.strip() or None, None


class JamAI:
    """One request at a time in a thread; result() picks the answer up."""

    def __init__(self, ask, timeout=20.0, threaded=True):
        self.ask, self.timeout, self.threaded = ask, timeout, threaded
        self.job = None

    def busy(self): return self.job is not None

    def request(self, summary):
        job = {'at': time.monotonic(), 'res': None}
        text = json.dumps(summary, separators=(',', ':'), sort_keys=True)

        def work():
            try:
                job['res'] = ('ok', self.ask(text))
            except Exception as e:
                job['res'] = ('error', '%s: %s' % (type(e).__name__, str(e)[:200]))
        self.job = job
        if self.threaded:
            threading.Thread(target=work, daemon=True).start()
        else:
            work()

    def result(self):
        """-> None (nothing yet), or ('ok', raw) / ('error', why)."""
        job = self.job
        if not job:
            return None
        if job['res'] is None:
            if time.monotonic() - job['at'] > self.timeout:
                self.job = None
                return ('error', 'timeout')
            return None
        self.job = None
        return job['res']


# --- the jam ------------------------------------------------------------------------------------------------------------------

PRAISE_FIRST = ["lovely, that's a nice groove", "nice playing, sounding good", "good, keep that going"]
ENCOURAGE = ["you're sounding good, keep going", "nice and relaxed, lovely", "good, enjoy it",
             "that's it, nice and easy", "lovely playing", "nice, stay loose"]


class Jam:
    """Hits in (hit()), an analysis out each time a bar has ended (tick()). No clock of its own: times come in."""

    def __init__(self, lessons=(), every=2, ai=None, ai_every=4, clean=None):
        self.hits = deque(maxlen=600)                 # (t, role, vel, grid time or None, count or None)
        self.templates = lesson_templates(lessons)
        self.every, self.ai, self.ai_every = every, ai, ai_every
        self.clean = clean or (lambda t, recent: t)
        self.metro = None                             # (tempo, beats) while the metronome is on
        self.bpm = None                               # the smoothed tempo (inferred)
        self.down = None                              # the bar line: 16th offset under the grid
        self.down_t = None                            # ... as a time, kept from one analysis to the next
        self.last_tick = None                         # when the last analysis was made
        self.done_bar = None                          # ... and when the bar it read ended
        self.phrases_since = 0
        self.bars_since_tip = 0
        self.said = set()
        self.recent = []
        self.tips_in_a_row = 0
        self.ideas = set()
        self.variation = None
        self.result = None
        self.ai_on = ai is not None
        self.ai_since = 0

    # input
    def set_metro(self, on, tempo=None, beats=4):
        self.metro = (tempo, beats) if on and tempo else None

    def hit(self, t, loc, vel, counted=False, count=0, surplus_ms=0, role=None):
        r = role if role is not None else ROLE.get(loc)
        if r is None:
            return
        for pt, pr, *_ in reversed(self.hits):       # a double: the same pad within 60 ms counts once
            if t - pt > DOUBLE_S:
                break
            if pr == r:
                return
        g = t - surplus_ms / 1000.0 if counted and self.metro else None
        self.hits.append((t, r, vel, g, count if g is not None else None))

    def reset(self):
        self.hits.clear()
        self.bpm = self.down = self.down_t = self.last_tick = self.done_bar = None

    # the grid
    def grid(self, now):
        """-> (step s, origin: a time on the grid where 16th 0 of some bar falls, tempo, how steady in ms, source)."""
        recent = [h for h in self.hits if now - h[0] < 12.0]
        timed = [h for h in recent if h[3] is not None]
        if self.metro and len(timed) >= 2:
            tempo = self.metro[0]
            step = 60.0 / tempo / 4
            g, c = timed[-1][3], timed[-1][4]
            origin = g - c * step
            wander = sd([(h[0] - h[3]) * 1000 for h in timed])
            return step, origin, tempo, wander, 'metronome'
        inf = infer_tempo(onsets(recent))
        if not inf:
            return None
        bpm, sub, wander = inf
        # the gaps alone cannot tell 60 from 120: take the tempo whose bars hold the kick and snare best
        best = None
        for f in (1, 0.5, 2):
            b = bpm * f
            if not 40 <= b <= 160:
                continue
            step = 60.0 / b / 4
            score = bar_score(recent, step, phase_of(onsets(recent[-48:]), step))[0]
            if best is None or score > best[1] * 1.05:
                best = (b, score)
        bpm = best[0]
        if self.bpm and abs(bpm - self.bpm) / self.bpm < 0.12:
            bpm = 0.7 * self.bpm + 0.3 * bpm
        self.bpm = bpm
        step = 60.0 / bpm / 4
        origin = phase_of(onsets(recent[-48:]), step)
        return step, origin, bpm, wander, 'inferred'

    def bar_line(self, hits, step, origin, timed):
        """The 16th under the grid where bars start: the metronome's when it timed the hits, else where the kick
        lands most on 1 (and 3) and the snare on 2 and 4. Kept unless another fits clearly better."""
        if timed:
            return 0
        per, best, scores = bar_score(hits, step, origin)
        if self.down_t is not None:
            prev = round((self.down_t - origin) / step) % STEPS
            if scores[prev] >= 0.9 * scores[best]:
                return prev
        return best

    # one analysis
    def tick(self, now):
        """-> the analysis when a bar has ended since the last call (a dict, see analyse()), else None."""
        g = self.grid(now)
        if not g:
            return None
        step, origin, tempo, wander, source = g
        timed = source == 'metronome'
        hits = [h for h in self.hits if now - h[0] < 16 * STEPS * step + 1]
        bar_s = STEPS * step
        down = self.bar_line(hits, step, origin, timed)
        # the last bar that has ended: its last 16th, even half a step late, is in, so read it now, not a bar later
        cur = math.floor((now - origin - down * step + step / 2) / bar_s) - 1
        ended = origin + down * step + (cur + 1) * bar_s          # when that bar ended (the bar number is relative
        if self.done_bar is not None and now - self.last_tick < 4 * bar_s:   # to origin, which moves; the time does not)
            if ended < self.done_bar + bar_s / 2:
                return None                           # one analysis a bar, as soon as it has ended
            new_bars = max(1, round((ended - self.done_bar) / bar_s))
        else:
            new_bars = 1
        self.last_tick, self.done_bar = now, ended
        self.down = down
        self.down_t = origin + self.down * step
        res = self.analyse(hits, step, origin, tempo, wander, source, cur)
        if res is None:
            return None
        self.bars_since_tip += new_bars
        self.suggest(res, new_bars)
        self.result = res
        return res

    def analyse(self, hits, step, origin, tempo, wander, source, last):
        """The last (up to) 8 bars that have ended: bars, the phrase, the groove, its name, how it is played."""
        self.geom = (hits, step, origin, last)
        bars = {}
        offs = {}
        vel = {}
        for t, r, v, *_ in hits:
            gi = round((t - origin) / step) - self.down
            b, s = gi // STEPS, gi % STEPS
            if b > last or b < last - 7:
                continue
            bars.setdefault(b, set()).add((s, r))
            off = (t - (origin + (gi + self.down) * step)) * 1000
            offs.setdefault(r, []).append((s, off, b))
            vel.setdefault(r, []).append(v)
        idx = [b for b in range(last - 7, last + 1) if b in bars]
        if len(idx) < 2:
            return None
        first = idx[0]
        seq = [bars.get(b, set()) for b in range(first, last + 1)]
        n = len(seq)
        phrase, best = None, 0.0
        for L in (1, 2, 4):
            if n < 2 * L:
                break
            m = [match(seq[i], seq[i - L]) for i in range(L, n)]
            frac = sum(m) / len(m)
            if frac >= 0.75:
                phrase, best = L, frac
                break
            if frac > best:
                phrase, best = L, frac
        out = {'tempo': round(tempo, 1), 'bpm': int(round(tempo)), 'steady_ms': round(wander, 1),
               'steady': steady_word(wander), 'source': source, 'bars': n, 'step_ms': round(step * 1000, 1)}
        if phrase is None or best < 0.5:
            out.update({'phrase': None, 'groove': None})
            out['stats'] = self.stats(offs, vel, step)
            return out
        L = phrase
        k = n // L
        tail = seq[n - k * L:]
        canon = set()
        for p in range(L):
            occ = [tail[j * L + p] for j in range(k)]
            cnt = {}
            for bar in occ:
                for c in bar:
                    cnt[c] = cnt.get(c, 0) + 1
            canon |= {(p * STEPS + s, r) for (s, r), c in cnt.items() if c * 2 >= len(occ) and c >= 1}
        want = [{(s % STEPS, r) for s, r in canon if s // STEPS == p} for p in range(L)]
        reps = 0
        for j in range(k - 1, -1, -1):
            if not all(match(want[p], tail[j * L + p]) for p in range(L)):
                break
            reps += 1
        weakest = None
        if L > 1 and k >= 2:
            rate = [sum(match(want[p], tail[j * L + p]) for j in range(k)) / k for p in range(L)]
            p = min(range(L), key=lambda q: rate[q])
            if rate[p] < 0.6:
                weakest = p + 1
        rows = rows_of(canon, L * STEPS)
        name, like, score = self.name(canon)
        out.update({'phrase': L, 'repeats': reps, 'loosens_at_bar': weakest,
                    'groove': {'steps': L * STEPS, 'rows': rows, 'name': name, 'like_lesson': like,
                               'match': round(score, 2)}})
        out['stats'] = self.stats(offs, vel, step)
        half = len(idx) // 2
        if half >= 2:
            early = [o for r in offs for s, o, b in offs[r] if b < idx[half]]
            late = [o for r in offs for s, o, b in offs[r] if b >= idx[half]]
            d = mean(late) - mean(early)
            out['drift_ms'] = round(d, 1)
            out['drift'] = 'speeding up a little' if d < -30 else 'slowing a little' if d > 30 else None
        return out

    def take(self, res):
        """The last bars as played, against the groove (a take, see spadtake.py): whole phrases, up to 8 bars (the
        analysis window), at least 2. None without a groove."""
        g = res.get('groove') if res else None
        if not g or not getattr(self, 'geom', None):
            return None
        hits, step, origin, last = self.geom
        L = res['phrase']
        span = max(L, 2, L * (min(res['bars'], TAKE_BARS) // L))
        if span > res['bars']:
            return None
        first = last - span + 1
        bars = []
        for b in range(first, last + 1):
            start = origin + (b * STEPS + self.down) * step
            hs = [[round((t - start) * 1000, 1), r, v] for t, r, v, *_ in hits
                  if (round((t - origin) / step) - self.down) // STEPS == b]
            bars.append({'ms': round(STEPS * step * 1000, 1), 'lb': (b - first) % L, 'hits': hs})
        return {'kind': 'jam', 'title': g['name'], 'bpm': res['bpm'], 'beats': 4, 'steps_per_bar': STEPS,
                'window': 'JAM', 'rows': dict(g['rows']), 'bars': bars}

    def name(self, canon):
        bar0 = {(s, r if r != 'RD' else 'HH') for s, r in canon if s < STEPS}
        best = (None, None, 0.0)
        for nm, rows in STYLES:
            j = jaccard(bar0, grid_set(rows))
            if j > best[2]:
                best = (nm, None, j)
        lesson = None
        for _, nm, rows, number in self.templates:
            j = jaccard(bar0, grid_set(rows))
            if j >= 0.8 and (lesson is None or j > lesson[1]):
                lesson = ((number, nm.title() if nm.isupper() else nm), j)
        if lesson and lesson[1] > best[2]:
            best = (lesson[0][1], lesson[0][0], lesson[1])
        elif lesson:
            best = (best[0], lesson[0][0], best[2])
        if best[2] < 0.6:
            return 'Your own groove', best[1], best[2]
        return best

    def stats(self, offs, vel, step):
        """Per pad: n, timing (mean, spread), velocity (mean, spread) and a few calm words."""
        out = {}
        lim = max(20.0, 0.12 * step * 1000)
        for r in ROLE_ORDER:
            if r not in offs or len(offs[r]) < 3:
                continue
            o = [x[1] for x in offs[r]]
            v = vel[r]
            d = {'n': len(o), 'mean_ms': round(mean(o)), 'sd_ms': round(sd(o)), 'vel': round(mean(v)),
                 'vel_sd': round(sd(v))}
            words = []
            on = [x[1] for x in offs[r] if x[0] % 4 == 0]
            off = [x[1] for x in offs[r] if x[0] % 4 == 2]
            if len(on) >= 3 and len(off) >= 3 and abs(mean(off) - mean(on)) > lim:
                words.append('a touch %s on the &s' % ('ahead' if mean(off) < mean(on) else 'behind'))
            elif abs(d['mean_ms']) > lim:
                words.append('a touch %s' % ('ahead' if d['mean_ms'] < 0 else 'behind'))
            if d['vel_sd'] > 16:
                words.append('force a little uneven')
            if not words:
                words.append('even' if r in ('SN', 'HH', 'RD') else 'steady')
            d['words'] = ', '.join(words)
            out[r] = d
        return out

    # suggestions
    def fresh(self, texts):
        return next((t for t in texts if t and norm(t) not in self.said), None)

    def say(self, res, text, kind):
        self.said.add(norm(text))
        self.recent = (self.recent + [text])[-12:]
        self.tips_in_a_row = self.tips_in_a_row + 1 if kind == 'tip' else 0
        self.bars_since_tip = 0
        res['suggestion'] = {'text': text, 'kind': kind}

    def rule_tip(self, res):
        """One gentle sentence for this analysis, or None."""
        g, st = res.get('groove'), res.get('stats', {})
        cands = []
        if not self.said:
            cands.append(('praise', '%s, about %d BPM' % (self.fresh(PRAISE_FIRST) or 'nice', res['bpm'])))
        if self.tips_in_a_row < 2:
            if res.get('loosens_at_bar'):
                cands.append(('tip', 'bar %d of the phrase is the tricky one, take it slowly' % res['loosens_at_bar']))
            for r, d in st.items():
                if 'on the &s' in d['words']:
                    ahead = 'ahead' in d['words']
                    cands.append(('tip', 'let the %s %s on the &s' % (NAMES[r], 'sit back a little' if ahead else 'come a bit sooner')))
                elif d['words'].startswith('a touch'):
                    cands.append(('tip', '%s %s, no worries, relax into the beat' % (NAMES[r], d['words'])))
                if 'uneven' in d['words']:
                    cands.append(('tip', 'small relaxed strokes on the %s, let the stick bounce' % NAMES[r]))
            if res.get('drift'):
                cands.append(('tip', '%s, breathe and settle back' % res['drift']))
        if g and res.get('repeats', 0) >= 2 and self.variation:
            cands.append(('idea', 'when you feel ready, try the idea on screen'))
        if g:
            cands.append(('praise', 'lovely %s, %s' % (g['name'].lower(), res['steady']) if res['steady'] != 'free'
                          else 'nice %s, take your time' % g['name'].lower()))
        cands.append(('encourage', self.fresh(ENCOURAGE)))
        for kind, text in cands:
            if text and norm(text) not in self.said:
                return kind, text
        return None

    def suggest(self, res, new_bars):
        """At most one suggestion every `every` phrases; a variation offered once the groove has repeated twice."""
        L = res.get('phrase') or 1
        res['suggestion'] = None
        g = res.get('groove')
        if g and (not self.variation or self.variation['from'] != g['rows']) and res.get('repeats', 0) >= 2:
            v = rule_variation(g['rows'], self.ideas)
            if v:
                self.ideas.add((v[1]['step'], v[1]['role']))
                self.variation = {'from': g['rows'], 'rows': v[0], 'change': v[1], 'text': change_text(v[1]), 'by': 'rules'}
        if self.ai and self.ai_on:
            got = self.ai.result()
            if got and got[0] == 'ok':
                tip, var = parse_answer(got[1])
                tip = self.clean(tip, self.recent) if tip else None
                if var and g:
                    ok, ch = validate_variation(g['rows'], var)
                    if ok:
                        self.variation = {'from': g['rows'], 'rows': {k: var.get(k, '-' * g['steps']) for k in
                                          set(var) | set(g['rows'])}, 'change': ch, 'text': change_text(ch), 'by': 'ai'}
                if tip and norm(tip) not in self.said and self.tips_in_a_row < 2:
                    self.say(res, tip, 'ai')
            self.ai_since += new_bars
            if not self.ai.busy() and self.ai_since >= self.ai_every * L and g:
                self.ai_since = 0
                self.ai.request(self.summary(res))
        res['variation'] = self.variation if g and self.variation and self.variation['from'] == g['rows'] else None
        if res['suggestion'] is None and self.bars_since_tip >= max(4, self.every * L):
            t = self.rule_tip(res)
            if t:
                self.say(res, t[1], t[0])

    def summary(self, res):
        g = res.get('groove') or {}
        return {'tempo': res['bpm'], 'steady': res['steady'], 'groove': {'name': g.get('name'), 'bars': res.get('phrase'),
                'grid': g.get('rows')}, 'pads': {NAMES[r]: d['words'] for r, d in res.get('stats', {}).items()},
                'loosens_at_bar': res.get('loosens_at_bar'), 'drift': res.get('drift'), 'recent_tips': self.recent[-6:]}


def hear_notes(rows, bpm, notes, bars=2, channel=9, vel=100):
    """A grid -> [(seconds from now, MIDI bytes)]: note on and, 40 ms later, note off for each note, `bars` bars
    (the grid repeated or cut) at bpm, on `channel` (0-based; 9 is MIDI channel 10). notes: role -> note number."""
    steps = len(next(iter(rows.values())))
    step = 60.0 / bpm / 4
    out = []
    for i in range(bars * STEPS):
        for r, cells in rows.items():
            c = cells[i % steps]
            if c in '-.' or r not in notes:
                continue
            t = i * step
            v = 127 if c == 'X' else vel
            out.append((t, bytes([0x90 | channel, notes[r] & 0x7F, v])))
            out.append((t + 0.04, bytes([0x80 | channel, notes[r] & 0x7F, 0])))
    return sorted(out, key=lambda x: x[0])
