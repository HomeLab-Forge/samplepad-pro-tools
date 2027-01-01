"""Tests for spadinsight.py and the honest marks it rests on (spadtake.py). No unit, no network: made-up bars only."""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import spadinsight as I, spadtake as T, spadweb as W

fails = 0


def check(name, got, want):
    global fails
    ok = got == want
    fails += not ok
    print(('PASS ' if ok else 'FAIL ') + name + ('' if ok else '\n   got  %r\n   want %r' % (got, want)))


LESSONS = W.load_lessons(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'lessons'))


def bars(n, bpm, off=0, vel=(60, 60), extra=(), spb=8):
    """n bars of lesson 2 (L R L R) in 8ths: off ms from the click (a number, or one per step), vel for L and R,
    extra [(ms after step 0's stroke)] in each bar."""
    ms = 240000.0 / bpm
    offs = off if isinstance(off, (list, tuple)) else [off] * spb
    return [{'ms': ms, 'lb': 0, 'w': W.window_ms('GENTLE', bpm, ms / spb),
             'hits': sorted([[s * ms / spb + offs[s], 'SN', vel[s % 2]] for s in range(spb)]
                            + [[offs[0] + x, 'SN', 20] for x in extra])} for _ in range(n)]


def take(bs, title='SINGLES L R L R', rows=None, spb=8):
    return {'kind': 'run', 'title': title, 'beats': 4, 'steps_per_bar': spb, 'window': 'GENTLE', 'rows': rows or {'SN': 'xxxx'}, 'bars': bs}


def rec(day, bs, n=2, notes='1/8', **kw):
    return dict({'id': day, 'day': day, 'file': n, 'lesson': n, 'name': 'SINGLES L R L R', 'kind': 'guided', 'notes': notes,
                 'window': 'GENTLE', 'bars': len(bs), 'good_bars': len(bs), 'best_streak': len(bs), 'on_time': 8 * len(bs),
                 'expected': 8 * len(bs), 'bpm_start': 40, 'bpm_top': 60, 'seconds': 200, 'take': take(bs)}, **kw)


def ask(recs): return I.insights(recs, LESSONS, W.lesson_memory(recs, LESSONS, '2026-12-21'))


# --- the marks: green only on the click, a bounce never green, one stroke per note
check('a step of 441 ms at 68 BPM: green to 95 ms, though 189 counts', round(T.click_ms(189.3, 68, 441.2)), 95)
check('short steps: green to a quarter of the step', T.click_ms(80, 90, 166.0), 41.5)
check('never wider than the trainer\'s window', T.click_ms(30, 60, 500), 30)
check('a bounce: 120 ms, or a third of a short step', (T.double_ms(500), T.double_ms(150)), (120, 50))
ns, xs = T.match_bar(take(bars(1, 60, [0, 120, 60, 0, 0, 0, 0, 0])), 0)
check('120 ms off at 60 BPM counts but is near; 60 ms is on', [(n['st'], n['near']) for n in ns[:3]], [('on', False), ('on', True), ('on', False)])
ns, xs = T.match_bar(take(bars(1, 60, extra=(100,))), 0)
check('a bounce 100 ms on: not extra, not missed', (len(xs), sum(n['st'] == 'missed' for n in ns)), (0, 0))
ns, xs = T.match_bar(take(bars(1, 60, extra=(180,))), 0)
check('a second stroke 180 ms on: extra', len(xs), 1)

# --- the hands of a rudiment
by = {L['number']: L for L in LESSONS}
check('sticking: L . R . and L R L R', (I.sticking(by[1]), I.sticking(by[2])), (['L', None, 'R', None], ['L', 'R', 'L', 'R']))
check('sticking: the paradiddle', ''.join(I.sticking(by[5])), 'LRLLRLRR')
check('sticking: none for half a pattern, a groove', (I.sticking(by[7]), I.sticking(by[8]), I.sticking(by[12])), (None, None, None))

# --- measuring
b = I.measure(take(bars(10, 60, -20, (70, 50)) + [{'ms': 4000.0, 'lb': 0, 'hits': []}] + bars(2, 62)))
check('blocks: 8 bars at most, one tempo each, a rest left out', [(x['bpm'], x['bars']) for x in b], [(60, 8), (60, 2), (62, 2)])
a = I.add_up(b[:2])
check('the sums: all on, 20 ms early, no spread', (a['strokes'], a['on'], a['bias'], a['spread'], a['bounces'], a['missed']), (80, 100, -20, 0, 0, 0))
check('each hand on its own', (a['L'], a['R']), ({'n': 40, 'bias': -20, 'vel': 70}, {'n': 40, 'bias': -20, 'vel': 50}))
check('nothing played: None', (I.add_up([]), I.add_up(I.measure(take([])))), (None, None))
check('bounces in 100 strokes', I.add_up(I.measure(take(bars(8, 60, extra=(90,)))))['bounces'], 12)

# --- what it says
keys = lambda x: [(p['key'], p['good']) for p in x['patterns']]
x = ask([rec('2026-12-21', bars(16, 60))])
check('even playing: only good news', all(g for _, g in keys(x)), True)
check('and a small step up, Guided', (x['next']['bpm'], x['next']['kind'], x['next']['notes']), (62, 'guided', '1/8'))
loose = [150, -130, 140, -150, 130, 160, -140, 150]
x = ask([rec('2026-12-21', bars(24, 60) + bars(8, 66, loose))])
check('it came apart at the top tempo: said, and back to the steady one', (('faded', False) in keys(x), x['next']['bpm']), (True, 60))
check('something good first', x['patterns'][0]['good'], True)
x = ask([rec('2026-12-21', bars(16, 60, -45))])
check('always early: the bias', ('bias', False) in keys(x), True)
wave = [-90, -60, -30, 0, 30, 60, 90, 120]
slid = [w for k in range(8) for w in (bars(1, 60, wave) + bars(1, 60, wave[::-1]))]
x = ask([rec('2026-12-21', slid)])
check('even strokes that slide off the click: said, first of what to look at', [p['key'] for p in x['patterns'] if not p['good']][0], 'slide')
check('loose both ways is not a slide', 'slide' in [k for k, _ in keys(ask([rec('2026-12-21', bars(16, 60, loose))]))], False)
x = ask([rec('2026-12-21', bars(16, 60, 0, (80, 55)))])
check('one hand softer: named by {R}', [p['text'] for p in x['patterns'] if p['key'] == 'force'][0].startswith('Your {R} hand plays softer'), True)
x = ask([rec('2026-12-21', bars(16, 60, extra=(80,)))])
check('bounces: named, and no step up', (('bounces', False) in keys(x), x['next']['bpm']), (True, 60))
x = ask([rec('2026-12-21', bars(16, 60, loose))])
check('loose all through: a little slower', x['next']['bpm'] < 60, True)
x = ask([rec('2026-12-21', bars(16, 80), bpm_top=80, bpm_start=80)])
check('the goal tempo sits well: the next lesson from its start', (x['next']['lesson'], x['next']['bpm'], x['next']['notes']), (3, 40, '1/4'))
x = ask([rec('2026-12-20', bars(16, 60, 50)), rec('2026-12-21', bars(2, 60))])
check('16 strokes: too few to judge', (x['patterns'], x['next']['title'], x['usual']['bias']), ([], 'Go on here', 50))
check('no log, or only old totals: nothing', (ask([]), ask([{k: v for k, v in rec('2026-12-21', bars(9, 60)).items() if k != 'take'}])), (None, None))
odd = [dict(rec('2026-12-21', bars(9, 60)), stats=[{'hit': 'x'}]), dict(rec('2026-12-21', bars(9, 60)), day=None), {'file': 2}, rec('2026-12-20', bars(9, 60))]
check('lines that make no sense are left out', ask(odd)['day'], '2026-12-20')
full = rec('2026-12-21', bars(4, 60), stats=I.measure(take(bars(40, 60))))
check('whole-run measurements win over the recording', (ask([full])['strokes'], ask([full])['part']), (320, False))
many = I.course(I.measure(take(bars(300, 60))))
check('the course: 12 columns at most', len(many) <= 12 and many[0]['on'] == 100, True)

print('ALL PASS' if not fails else '%d FAILED' % fails)
sys.exit(bool(fails))
