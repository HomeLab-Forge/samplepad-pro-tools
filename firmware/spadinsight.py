"""spadinsight: what the practice log says about how someone plays, and what to play next.

measure() turns a run's bars (a take, see spadtake.py) into short blocks of sums, small enough to keep in the run's log
line for the whole run. insights() reads those blocks (an older line without them: its recording) and answers with the
last session's numbers, its course, what keeps coming back in it, and one suggestion. Pure functions: the same log
always gives the same answer. Good news comes first, nothing is called wrong. Python 3 standard library only.
"""
import datetime, math
import spadtake as T

BLOCK = 8                # played bars in a block: half a minute or so
ENOUGH = 24              # strokes needed before anything is said about them
STEADY, LOOSE = 75, 55   # % of strokes on the click: ready for a little more / better a little slower
BOUNCY = 8               # bounces in 100 strokes worth a word


def sticking(lesson):
    """The hand of each cell of a one-pad rudiment from the letters in its name ('L', 'R' or None), or None. Only a
    sticking with as many L as R: the others are the first half of a pattern that swaps hands."""
    rows = lesson.get('rows') or {}
    if len(rows) != 1:
        return None
    letters = ''.join(w for w in str(lesson.get('name') or lesson.get('title') or '').split() if not w.strip('LR.')).replace('.', '')
    cells = next(iter(rows.values()))
    notes = sum(map(T.is_note, cells))
    if not letters or letters.count('L') != letters.count('R') or not notes or notes % len(letters):
        # the letters may run over more cells than are written (L R L R on 2 cells): no
        return None
    out, k = [], 0
    for c in cells:
        out.append(letters[k % len(letters)] if T.is_note(c) else None)
        k += T.is_note(c)
    return out


def measure(take):
    """A take's bars -> blocks of up to BLOCK played bars at one tempo: {'bpm', 'bars', 'notes' written, 'hit' of them,
    'on' the click, 'off' and 'off2' sums of ms and ms squared, 'gaps' [how many, sum of ms squared]: how far each
    stroke moved from the one before it, 'dbl' bounces, 'ext' extra strokes, 'L' and 'R'
    [strokes, sum of ms, sum of velocity]}. A bar nobody played in is a rest and is left out."""
    hands = sticking(take)
    out = []
    for b, bar in enumerate(take['bars']):
        if not bar['hits']:
            continue
        bpm = round((take.get('beats') or 4) * 60000.0 / bar['ms'])
        if not out or out[-1]['bpm'] != bpm or out[-1]['bars'] >= BLOCK:
            out.append({'bpm': bpm, 'bars': 0, 'notes': 0, 'hit': 0, 'on': 0, 'off': 0, 'off2': 0, 'gaps': [0, 0], 'dbl': 0, 'ext': 0,
                        'L': [0, 0, 0], 'R': [0, 0, 0]})
        s = out[-1]
        notes, extras = T.match_bar(take, b)
        hit = [n for n in notes if n['st'] != 'missed']
        s['bars'] += 1
        s['notes'] += len(notes)
        s['hit'] += len(hit)
        s['ext'] += len(extras)
        s['dbl'] += len(bar['hits']) - len(hit) - len(extras)
        for p, n in zip(hit, hit[1:]):
            s['gaps'][0] += 1
            s['gaps'][1] += (n['off'] - p['off']) ** 2
        for n in hit:
            s['on'] += n['st'] == 'on' and not n.get('near')
            s['off'] += n['off']
            s['off2'] += n['off'] ** 2
            hand = hands and hands[((bar.get('lb') or 0) * take['steps_per_bar'] + n['s']) % len(hands)]
            if hand:
                h = s[hand]
                h[0] += 1
                h[1] += n['off']
                h[2] += n['v']
    return out


def add_up(blocks):
    """Blocks -> {'strokes', 'on' %, 'bias' ms (early below 0), 'spread' ms, 'uneven' ms
    from stroke to stroke (as a spread, so the two compare), 'bounces' in 100 strokes, 'missed' %,
    'L' and 'R': {'n', 'bias', 'vel'} or None}, or None with no strokes at all."""
    hit = sum(b['hit'] for b in blocks)
    if not hit:
        return None
    off = sum(b['off'] for b in blocks)
    bias = off / hit
    out = {'strokes': hit, 'on': round(100 * sum(b['on'] for b in blocks) / hit), 'bias': round(bias),
           'spread': round(math.sqrt(max(0.0, sum(b['off2'] for b in blocks) / hit - bias * bias))),
           'bounces': round(100 * sum(b['dbl'] for b in blocks) / hit),
           'missed': round(100 * (1 - hit / max(hit, sum(b['notes'] for b in blocks))))}
    gn, g2 = (sum(b['gaps'][i] for b in blocks) for i in range(2))
    out['uneven'] = round(math.sqrt(g2 / gn / 2)) if gn else None
    for h in 'LR':
        n, o, v = (sum(b[h][i] for b in blocks) for i in range(3))
        out[h] = {'n': n, 'bias': round(o / n), 'vel': round(v / n)} if n else None
    return out


def course(blocks, most=12):
    """A session's course: its blocks joined to at most `most` columns, [{'bpm', 'on', 'strokes'}]."""
    blocks = [b for b in blocks if b['hit'] >= 4]
    size = max(1, math.ceil(len(blocks) / most))
    parts = [blocks[i:i + size] for i in range(0, len(blocks), size)]
    return [{'bpm': p[-1]['bpm'], 'on': add_up(p)['on'], 'strokes': add_up(p)['strokes']} for p in parts]


def comfortable(blocks):
    """The highest tempo with ENOUGH strokes within 2 BPM of it and STEADY % of them on the click, or None."""
    best = None
    for bpm in sorted({b['bpm'] for b in blocks}):
        a = add_up([b for b in blocks if abs(b['bpm'] - bpm) <= 2])
        if a and a['strokes'] >= ENOUGH and a['on'] >= STEADY:
            best = bpm
    return best


def patterns(now, blocks):
    """What keeps coming back in a session (now: all of it, blocks: its last lesson's), as (key, good news?, text), good news first. {L} and {R} stand for the
    hands: the page puts in left and right for the hand that leads."""
    good, look = [], []
    n = len(blocks)
    if now['on'] >= STEADY:
        good.append(('on', True, '%d of 100 strokes right on the click. Lovely.' % now['on']))
    if now['spread'] <= 45:
        good.append(('even', True, 'Your strokes land evenly, within about %d ms.' % now['spread']))
    if n >= 4:
        third = max(1, n // 3)
        a, z = add_up(blocks[:third]), add_up(blocks[-third:])
        if a and z and min(a['strokes'], z['strokes']) >= ENOUGH:
            if z['on'] - a['on'] >= 12:
                good.append(('warmed', True, 'You warmed up well: %d %% on the click at first, %d %% at the end.' % (a['on'], z['on'])))
            elif a['on'] - z['on'] >= 15:
                top, calm = blocks[-1]['bpm'], comfortable(blocks)
                look.append((a['on'] - z['on'], 'faded', '%d BPM was steady. %d was a bit quick for now.' % (calm, top)
                             if calm and top > calm
                             else 'The last part was looser than the first. Shorter rounds with a pause may feel better.'))
    if now['spread'] >= 50 and now['uneven'] is not None and now['uneven'] <= 0.6 * now['spread']:
        look.append((60 + now['spread'], 'slide', 'Your strokes are even with each other, but they slide away from the click and '
                     'back. Longer notes (1/4) leave more time to hear it.'))
    if now['bounces'] >= BOUNCY:
        look.append((3 * now['bounces'], 'bounces', 'The stick often touches twice: %d times in 100 strokes. Try a looser '
                     'grip and a lower, slower stroke.' % now['bounces']))
    if abs(now['bias']) >= 25:
        early = now['bias'] < 0
        look.append((abs(now['bias']), 'bias', 'You play a little %s the click, about %d ms. %s' % (
            'ahead of' if early else 'behind', abs(now['bias']),
            'Try letting the click come to you.' if early else 'Try starting the stroke a little sooner.')))
    L, R = now['L'], now['R']
    if L and R and min(L['n'], R['n']) >= ENOUGH // 2:
        if abs(L['vel'] - R['vel']) >= 8:
            look.append((2 * abs(L['vel'] - R['vel']), 'force', 'Your %s hand plays softer. A few strokes with it alone can even that out.'
                         % ('{L}' if L['vel'] < R['vel'] else '{R}')))
        elif abs(L['bias'] - R['bias']) >= 25:
            late = '{L}' if L['bias'] > R['bias'] else '{R}'
            look.append((abs(L['bias'] - R['bias']), 'hands', 'Your %s hand lands a little later than the other.' % late))
        elif not look:
            good.append(('hands', True, 'Both hands play alike. Nice.'))
    if not good:                                       # something good first: the best stretch
        best = max((b for b in blocks if b['hit'] >= 16), key=lambda b: b['on'] / b['hit'], default=None)
        if best and 100 * best['on'] >= STEADY * best['hit']:
            good.append(('best', True, 'Your best stretch: %d of 100 strokes on the click, at %d BPM.' % (
                round(100 * best['on'] / best['hit']), best['bpm'])))
    look.sort(key=lambda x: -x[0])
    return good[:2] + [(k, False, t) for _, k, t in look]


def suggest(lesson, memory, blocks, notes, names):
    """One thing to play next: {'lesson', 'kind', 'notes', 'bpm', 'title', 'why'}. Always Guided: there the click stays
    at one tempo. blocks: the last session's, of this lesson at this NOTES value."""
    a = add_up(blocks)
    start, goal = lesson['bpm_start'], lesson['bpm_goal']
    fit = lambda bpm: max(start, min(goal, int(round(bpm))))
    out = {'lesson': lesson['number'], 'kind': 'guided', 'notes': notes, 'bpm': fit(memory['bpm'])}
    if not a or a['strokes'] < ENOUGH:
        return dict(out, title='Go on here', why='A few more minutes and there is more to say.')
    last = blocks[-1]['bpm']
    ok = comfortable(blocks)
    if memory['status'] == 'done' and a['on'] >= STEADY and names:
        n = names[0]
        return {'lesson': n['number'], 'kind': 'guided', 'notes': 'as_written' if n['number'] > 9 else '1/4',
                'bpm': n['bpm_start'], 'title': 'Ready for the next one', 'why': 'This one sits well at its goal tempo.'}
    if ok and last > ok + 2:
        return dict(out, bpm=fit(ok), title='Back to where it was steady', why='%d BPM went well. Let it settle there before going up.' % ok)
    if ok and a['on'] >= STEADY and a['bounces'] < BOUNCY:
        up = fit(ok + 2)
        return dict(out, bpm=up, title='A small step up' if up > ok else 'Enjoy it once more',
                    why='%d BPM was steady.' % ok)
    if ok:
        return dict(out, bpm=fit(ok), title='Stay where it was steady', why='%d BPM went best. Let it settle there.' % ok)
    if a['on'] < LOOSE:
        return dict(out, bpm=fit(min(last, memory['bpm']) - 6), title='A little slower', why='More room between the strokes makes the click easier to meet.')
    return dict(out, bpm=fit(min(last, memory['bpm'])), title='Stay at this tempo', why='It is coming together. A few calm minutes more.')


def run_blocks(r):
    """A log line's blocks: kept with it, else from its recording (the last bars only)."""
    if isinstance(r.get('stats'), list):
        return r['stats']
    return measure(r['take']) if r.get('take') else []


def insights(records, lessons, memory):
    """-> None with nothing measured yet, else {'day', 'strokes', 'minutes', 'part' (only recorded bars were counted),
    'now': the last session (add_up), 'usual': the up to 5 sessions before it or None, 'course', 'patterns': [{'key',
    'good', 'text'}], 'next': suggest()}. A session is a day's lesson runs. memory: lesson_memory()'s answer."""
    good = {L['number']: L for L in lessons if L.get('rows')}
    days = {}
    for r in records:
        try:
            if r.get('type') or r.get('file') not in good:
                continue
            datetime.date.fromisoformat(r['day'])
            blocks = run_blocks(r)
            add_up(blocks)                                     # a line that makes no sense raises here
            if sum(b['hit'] for b in blocks):
                days.setdefault(r['day'], []).append((r, blocks))
        except (KeyError, TypeError, ValueError, IndexError, AttributeError, ZeroDivisionError):
            continue
    if not days:
        return None
    order = sorted(days)
    flat = lambda runs: [b for _, bs in runs for b in bs]
    runs = days[order[-1]]
    blocks = flat(runs)
    now = add_up(blocks)
    before = add_up([b for d in order[-6:-1] for b in flat(days[d])])
    last = runs[-1][0]
    L = good[last['file']]
    m = next(x for x in memory['lessons'] if x['lesson'] == L['number'])
    known = last.get('notes') if last.get('notes') in ('1/4', '1/8', '1/16') else 'as_written'
    same = [b for r, bs in runs if r['file'] == last['file'] and r.get('notes') == last.get('notes') for b in bs]
    later = [good[n] for n in sorted(good) if n > L['number']]
    found = patterns(now, same) if now['strokes'] >= ENOUGH else []
    return {'day': order[-1], 'strokes': now['strokes'], 'part': any('stats' not in r for r, _ in runs),
            'now': now, 'usual': before if before and before['strokes'] >= ENOUGH else None, 'course': course(blocks),
            'patterns': [{'key': k, 'good': g, 'text': t} for k, g, t in found],
            'next': suggest(L, m, same, known, later)}
