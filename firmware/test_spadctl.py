"""Unit tests for spadctl.py's message building and parsing (no MIDI port needed).

    python3 firmware/test_spadctl.py
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import spadctl as C

fails = 0
def check(name, got, want):
    global fails
    ok = got == want
    fails += not ok
    print(('PASS ' if ok else 'FAIL ') + name)
    if not ok:
        print('   got ', got); print('   want', want)

def frm(tag, *body, seq=5): return [0xF0, 0x7D, 0x53, seq, ord(tag), *body, 0xF7]

check('build: hello', C.build('hello'), bytes([0xF0, 0x7D, 0x43, 0x01, 0xF7]))
check('build: tempo 200 as two 7-bit bytes', C.build('tempo', *C.u14(200)), bytes([0xF0, 0x7D, 0x43, 0x21, 1, 72, 0xF7]))
check('build: kit by name', C.build('kitname', b'SALAMNDR'), bytes([0xF0, 0x7D, 0x43, 0x11]) + b'SALAMNDR' + b'\xF7')
try:
    C.build('kit', 200); check('build: a data byte over 127 refused', False, True)
except ValueError:
    check('build: a data byte over 127 refused', True, True)
check('hex', C.tohex(C.build('state')), 'F0 7D 43 02 F7')

dump = 'F0 7D 53 01 72 21 00 01 48 F7\nF8 F0 7D 53 02 4B 00 00 01 00 00 10 F7\nF0 7D 53 03 72 21 F8 00 01 48 F7 F0 7D 53 90 F7'
ms = C.split(dump)
check('split: three whole messages, a clock inside one skipped, one cut by a status byte dropped', len(ms), 3)
check('replies: only the r replies to that command', C.replies(ms, 'tempo'), [(0, [1, 72]), (0, [1, 72])])
check('parse: a debug log message', C.parse(ms[1])[:2], ('log', 'K'))
sp = C.Splitter()
check('splitter: a message over two pieces', (sp.feed('F0 7D 53 01 65 02'), sp.feed(' 00 01 F7')), ([], [frm('e', 2, 0, 1, seq=1)]))
check('parse: event lock on', C.parse(frm('e', 2, 0, 1)), ('e', 2, 1))
check('parse: hit 2& +6 in time', C.parse(frm('h', 1, 90, 0, 1, 6, 4, 6)),
      ('h', {'loc': 1, 'vel': 90, 'layer': 'A', 'counted': True, 'out_of_time': False, 'count': 6, 'surplus_ms': 6}))
check('parse: hit -3 ms', C.parse(frm('h', 1, 90, 1, 1, 6, 3, 125))[1]['surplus_ms'], -3)
check('parse: not ours', C.parse([0xF0, 0x7E, 0x7F, 0x06, 0x01, 0xF7]), None)
check('count names', [C.count_name(c) for c in (0, 1, 2, 3, 4, 15)], ['1', '1e', '1&', '1a', '2', '4a'])

st = [16, 1, 1, 1, 0, 1, 0, 96, 3, 2, 2, 1, 1, 12, 0, 0, 0, 1, 10, 0, 4, 16, 0, 33, 97, 2] + list(b'SMDRUMS'.ljust(12, b'\0')) * 2
s = C.decode_state(st)
check('state: kit, lock, tempo, Ext. Clock, pedal, uptime, flags, names',
      (s['kit'], s['lock'], s['tempo'], s['ext_clock'], s['pedal_mode'], s['pedal_raw'], s['uptime_s'], s['events'], s['kit_name'], s['atlock_name']),
      (16, 1, 96, 'RECEIVE', 'VARIABLE', 140, 4321, 1, 'SMDRUMS', 'SMDRUMS'))
check('state (0.8): the mirror after the names; a 0.6 reply has none', (C.decode_state(st + [1])['mirror'], 'mirror' in s), (1, False))
check('parse: event mirror on (0.8)', (C.parse(frm('e', 9, 0, 1)), C.EVENT[9]), (('e', 9, 1), 'mirror'))
# 0.9 training
check('build: train start 3, wait for me (0.9)', C.build('tstart', 3, 1), bytes([0xF0, 0x7D, 0x43, 0x61, 3, 1, 0xF7]))
check('parse: event train (0.9): a guided run, lesson 3', (C.parse(frm('e', 10, 0, 4 | 2 << 3)), C.EVENT[10], C.train_event(4 | 2 << 3)),
      (('e', 10, 20), 'train', {'mode': 'run', 'lesson': 3, 'kind': 'guided', 'passed': 0}))
check('event train (0.9A): graduation of lesson 24, passed', C.train_event(4 | 23 << 3 | 2 << 8 | 1 << 10), {'mode': 'run', 'lesson': 24, 'kind': 'grad', 'passed': 1})
ts = [4, 3, 12, 1, 0, 0, 0, 0, 60, 0, 60, 0, 110, 4, 16, 2, 5, 12, 14] + [0, 3, 0, 40, 0, 2, 0, 1, 0, 0, 0, 42] + [6, 1, 0, 0] + list(b'ROCK BEAT 1'.ljust(16, b'\0'))
t = C.decode_train(ts)
check('train state (0.9)', (t['mode'], t['lesson'], t['lessons'], t['kind'], t['error'], t['tempo'], t['bpm_goal'], t['steps_per_bar'],
      t['step'], t['last_bar'], t['total_on_time'], t['total_expected'], t['bar_on_time'], t['bar_early'], t['name']),
      ('run', 3, 12, 'wait', 'none', 60, 110, 16, 5, '12/14', 40, 42, 6, 1, 'ROCK BEAT 1'))
t = C.decode_train(ts[:3] + [2] + ts[4:] + [1, 3, 0, 1, 5])
check('train state (0.9A): graduation, passed, bars in a row, hits scored; a 0.9 reply has none', (t['kind'], t['passed'], t['pass_streak'], t['low_streak'], t['hits_scored'], 'passed' in C.decode_train(ts)),
      ('grad', 1, 3, 0, 133, False))
te = C.decode_train([0, 1, 1, 0, 5, 0, 7] + [0] * 28 + [0] * 16)
check('train state: a rejected lesson, its error and line; no step', (te['mode'], te['error'], te['error_line'], te['step']), ('off', 'bad cell', 7, 0))
check('build: mirror on / query (0.8)', (C.build('mirror', 1), C.build('mirror', C.QUERY)), (bytes([0xF0, 0x7D, 0x43, 0x32, 1, 0xF7]), bytes([0xF0, 0x7D, 0x43, 0x32, 0x7F, 0xF7])))
check('pad: decode', C.decode_pad([1, 67, 4, 5, 62, 4, 49, 1, 2, 0, 89, 90, 127, 1]),
      {'loc': 1, 'tune': 3, 'sens': 4, 'level': 5, 'pan': -2, 'reverb': 4, 'note': 49, 'mode': 1, 'mgroup': 2,
       'vel_a_min': 0, 'vel_a_max': 89, 'vel_b_min': 90, 'vel_b_max': 127, 'card': 1})
check('pad values: pan L2, R4, C, tune -4, mode LOOP, level 9', [C.pad_value(f, v) for f, v in (('pan', 'L2'), ('pan', 'R4'), ('pan', 'C'), ('tune', '-4'), ('mode', 'loop'), ('level', '9'))],
      [62, 68, 64, 60, 2, 9])
check('locations', (C.location('1'), C.location('kick'), C.location('HH_PEDAL')), (1, 12, 16))
g = [17] + sum((C.u14(v) for v in [2, 120, 7, 4, 4, 1, 2, 4, 100, 20, 16, 9, 0, 1, 2, 3, 1]), [])
gl = C.decode_globals(g)
check('globals: decode', (gl['metro_sound'], gl['tempo'], gl['hh_open'], gl['rx_channel'], gl['auto_shutdown']), (2, 120, 100, 16, 1))
check('globals: shown as the unit shows them', [C.show_global(i, gl[n]) for i, (n, _, _) in enumerate(C.GLOBALS)],
      ['CLAVES', '120', '7', '4', '4', 'NEXT KIT', 'PREV KIT', 'CLICK', '100', '20', 'ALL', '10', 'YES', 'NO', 'RECEIVE', '4', '15 MIN'])
check('globals: values from names and shown numbers', [C.global_value(n, v) for n, v in (('footswitch2', 'tempo'), ('rx_channel', 'all'), ('tx_channel', '16'), ('pad_curve', '1'), ('ext_clock', 'receive'), ('auto_shutdown', '60_min'), ('metro_sound', 'cowbell'))],
      [(7, 3), (11, 16), (12, 15), (16, 0), (15, 2), (17, 2), (1, 4)])
summary = [0, 0, 2, 0, 0, 100, 0, 0, 7, 0, 0, 1, 0, 0, 0, 0, 0, 0]
item = [1, 0, 0, 3, 0, 0, 1, 112, 100, 0, 0, 2, 0, 0, 1, 0, 0, 0, 54]
m = C.decode_metrics([(0, summary), (0x7F, item)])
check('metrics: summary and an item', (m['loads'], m['last_load_ms'], m['commands'], m['naks'], m['locations'][0]),
      (2, 100, 7, 1, {'loc': 1, 'hits': 3, 'vel_sum': 240, 'vel_max': 100, 'in_time': 2, 'out_of_time': 1, 'abs_surplus_ms': 54}))
check('the command bytes match the firmware', C.CMD, {'hello': 0x01, 'state': 0x02, 'kits': 0x03, 'kit': 0x10, 'kitname': 0x11, 'kitnext': 0x12, 'kitprev': 0x13,
      'lock': 0x14, 'metro': 0x20, 'tempo': 0x21, 'tstep': 0x22, 'mpage': 0x23, 'transport': 0x24, 'boost': 0x30, 'grid': 0x31, 'mirror': 0x32,
      'getpad': 0x40, 'setpad': 0x41, 'getglob': 0x42, 'setglob': 0x43, 'save': 0x44, 'metrics': 0x50, 'mreset': 0x51, 'stream': 0x52, 'events': 0x53,
      'tlist': 0x60, 'tstart': 0x61, 'tstop': 0x62, 'tstate': 0x63, 'keys': 0x70, 'hit': 0x71, 'screen': 0x72})
raw = bytes(range(0, 256, 3))[:80] + bytes([0xFF, 0x80, 0x7F] * 54)[:160]
packed, k = [], 0
while k < len(raw):
    g = raw[k:k + 7]; packed += [sum((x >> 7) << i for i, x in enumerate(g))] + [x & 0x7F for x in g]; k += 7
check('screen band (0.10): 240 bytes in 275, unpacked again', (len(packed), C.unpack7(packed, 240)), (275, raw))
check('screen band (0.10): band, frame u14, bytes', C.decode_band([3, 1, 2] + packed), (3, 130, raw))
try:
    import forge_patch as B
    check('the globals and pad fields match the firmware tables', ([g[0] for g in C.GLOBALS], [(n, i + 1) for i, (n, *_) in enumerate(B.PADF + [(v,) for v in B.VELF])]),
          ([g[0] for g in B.GLOB], [(n, f) for n, f, _ in C.PADF]))
    check('the command bytes and event names match the firmware (0.8)', (C.CMD['mirror'], C.CMD['boost'], C.CMD['grid'], [C.EVENT[i + 1] for i in range(len(B.EVFIELDS))]),
          (B.C_MIRROR, B.C_BOOST, B.C_GRID, B.EVFIELDS))
    check('the training kinds match the firmware (0.9A)', C.TKINDS, B.KINDS)
    check('the training commands, status and error names match the firmware (0.9)',
          ([C.CMD[k] for k in ('tlist', 'tstart', 'tstop', 'tstate')], C.STATUS[B.ST_BAD].split()[:2], [e.lower() for e in B.ERRNAMES]),
          ([B.C_TLIST, B.C_TSTART, B.C_TSTOP, B.C_TSTATE], ['lesson', 'rejected'], C.TERRORS[1:]))
    check('the test hook commands and event match the firmware (0.10)', ([C.CMD[k] for k in ('keys', 'hit', 'screen')], C.EVENT[11]),
          ([B.C_KEYS, B.C_HIT, B.C_SCREEN], B.EVFIELDS[10]))
except ImportError:
    print('SKIP firmware table check (keystone not installed)')

print('ALL PASS' if not fails else 'SOME FAILED')
sys.exit(1 if fails else 0)
