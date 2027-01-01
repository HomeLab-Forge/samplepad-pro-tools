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
      (('e', 10, 20), 'train', {'mode': 'run', 'lesson': 3, 'kind': 'guided', 'passed': 0, 'goal': 0}))
check('event train (0.9A): graduation of lesson 24, passed', C.train_event(4 | 23 << 3 | 2 << 8 | 1 << 10), {'mode': 'run', 'lesson': 24, 'kind': 'grad', 'passed': 1, 'goal': 1})
check('event train (0.11): the goal reached in EASY (bit 11): goal, not passed; the settings screen is mode 5', (C.train_event(4 | 2 << 8 | 2 << 10), C.train_event(5)['mode']),
      ({'mode': 'run', 'lesson': 1, 'kind': 'grad', 'passed': 0, 'goal': 1}, 'settings'))
ts = [4, 3, 12, 1, 0, 0, 0, 0, 60, 0, 60, 0, 110, 4, 16, 2, 5, 12, 14] + [0, 3, 0, 40, 0, 2, 0, 1, 0, 0, 0, 42] + [6, 1, 0, 0] + list(b'ROCK BEAT 1'.ljust(16, b'\0'))
t = C.decode_train(ts)
check('train state (0.9)', (t['mode'], t['lesson'], t['lessons'], t['kind'], t['error'], t['tempo'], t['bpm_goal'], t['steps_per_bar'],
      t['step'], t['last_bar'], t['total_on_time'], t['total_expected'], t['bar_on_time'], t['bar_early'], t['name']),
      ('run', 3, 12, 'wait', 'none', 60, 110, 16, 5, '12/14', 40, 42, 6, 1, 'ROCK BEAT 1'))
t = C.decode_train(ts[:3] + [2] + ts[4:] + [1, 3, 0, 1, 5])
check('train state (0.9A): graduation, passed, bars in a row, hits scored; a 0.9 reply has none', (t['kind'], t['passed'], t['pass_streak'], t['low_streak'], t['hits_scored'], 'passed' in C.decode_train(ts)),
      ('grad', 1, 3, 0, 133, False))
t2 = C.decode_train(ts[:3] + [2] + ts[4:] + [2, 3, 0, 1, 5])
check('train state (0.11): passed 2 is the goal reached in EASY: goal 1, passed 0', (t2['passed'], t2['goal'], t['goal']), (0, 1, 1))
te = C.decode_train([0, 1, 1, 0, 5, 0, 7] + [0] * 28 + [0] * 16)
check('train state: a rejected lesson, its error and line; no step', (te['mode'], te['error'], te['error_line'], te['step']), ('off', 'bad cell', 7, 0))
check('build: mirror on / query (0.8)', (C.build('mirror', 1), C.build('mirror', C.QUERY)), (bytes([0xF0, 0x7D, 0x43, 0x32, 1, 0xF7]), bytes([0xF0, 0x7D, 0x43, 0x32, 0x7F, 0xF7])))
check('pad: decode', C.decode_pad([1, 67, 4, 5, 62, 4, 49, 1, 2, 0, 89, 90, 127, 1]),
      {'loc': 1, 'tune': 3, 'sens': 4, 'level': 5, 'pan': -2, 'reverb': 4, 'note': 49, 'mode': 1, 'mgroup': 2,
       'vel_a_min': 0, 'vel_a_max': 89, 'vel_b_min': 90, 'vel_b_max': 127, 'card': 1})
check('pad values: pan L2, R4, C, tune -4, mode LOOP, level 9', [C.pad_value(f, v) for f, v in (('pan', 'L2'), ('pan', 'R4'), ('pan', 'C'), ('tune', '-4'), ('mode', 'loop'), ('level', '9'))],
      [62, 68, 64, 60, 2, 9])
check('locations', (C.location('1'), C.location('kick'), C.location('HH_PEDAL')), (1, 12, 16))
g = [23] + sum((C.u14(v) for v in [2, 120, 7, 4, 4, 1, 2, 4, 100, 20, 16, 9, 0, 1, 2, 3, 1, 0, 1, 0, 1, 2, 3]), [])
gl = C.decode_globals(g)
check('globals: decode', (gl['metro_sound'], gl['tempo'], gl['hh_open'], gl['rx_channel'], gl['auto_shutdown']), (2, 120, 100, 16, 1))
check('globals: shown as the unit shows them', [C.show_global(i, gl[n]) for i, (n, _, _) in enumerate(C.GLOBALS)],
      ['CLAVES', '120', '7', '4', '4', 'NEXT KIT', 'PREV KIT', 'CLICK', '100', '20', 'ALL', '10', 'YES', 'NO', 'RECEIVE', '4', '15 MIN',
       'EASY', 'OFF', 'ON', 'ON', '1/8', 'WEAK'])
check('globals (0.18): the velocity curve from names: linear 0, soft 1, vsoft 2, weak 3, full 4 (global 23); a 0.17 reply has none',
      ([C.global_value('vcurve', v) for v in ('linear', 'soft', 'vsoft', 'weak', 'full')], 'vcurve' in C.decode_globals([22] + [0] * 44)),
      ([(23, 0), (23, 1), (23, 2), (23, 3), (23, 4)], False))
check('globals (0.11): the metronome help from names: window tight, pulse off, accent on, dropout on; a 0.10 reply has none of them',
      ([C.global_value(n, v) for n, v in (('window', 'tight'), ('window', 'easy'), ('pulse', 'off'), ('accent', 'on'), ('dropout', 'on'))],
       'window' in C.decode_globals([17] + g[1:1 + 2 * 17]) or 17),
      ([(18, 2), (18, 0), (19, 1), (20, 0), (21, 1)], 17))
s11 = C.decode_state(st + [1] + [2, 1, 0, 1, 3, 5, 3] + C.u14(8192 - 15) + [7] + C.u14(8192 + 22))
check('state (0.11): after the mirror the window, pulse, accent, drop-out, the settings row, the bar, the two drifts; 0.8 has none',
      ({k: s11[k] for k in ('window', 'pulse', 'accent', 'dropout', 'settings_row', 'bar', 'drift_hits', 'drift_ms', 'run_drift_hits', 'run_drift_ms')},
       'window' in C.decode_state(st + [1])),
      ({'window': 'TIGHT', 'pulse': 0, 'accent': 1, 'dropout': 1, 'settings_row': 3, 'bar': 5, 'drift_hits': 3, 'drift_ms': -15,
        'run_drift_hits': 7, 'run_drift_ms': 22}, False))
check('globals: values from names and shown numbers', [C.global_value(n, v) for n, v in (('footswitch2', 'tempo'), ('rx_channel', 'all'), ('tx_channel', '16'), ('pad_curve', '1'), ('ext_clock', 'receive'), ('auto_shutdown', '60_min'), ('metro_sound', 'cowbell'))],
      [(7, 3), (11, 16), (12, 15), (16, 0), (15, 2), (17, 2), (1, 4)])
summary = [0, 0, 2, 0, 0, 100, 0, 0, 7, 0, 0, 1, 0, 0, 0, 0, 0, 0]
item = [1, 0, 0, 3, 0, 0, 1, 112, 100, 0, 0, 2, 0, 0, 1, 0, 0, 0, 54]
m = C.decode_metrics([(0, summary), (0x7F, item)])
check('metrics: summary and an item', (m['loads'], m['last_load_ms'], m['commands'], m['naks'], m['locations'][0]),
      (2, 100, 7, 1, {'loc': 1, 'hits': 3, 'vel_sum': 240, 'vel_max': 100, 'in_time': 2, 'out_of_time': 1, 'abs_surplus_ms': 54}))
check('the command bytes match the firmware', C.CMD, {'hello': 0x01, 'state': 0x02, 'kits': 0x03, 'kit': 0x10, 'kitname': 0x11, 'kitnext': 0x12, 'kitprev': 0x13,
      'lock': 0x14, 'metro': 0x20, 'tempo': 0x21, 'tstep': 0x22, 'mpage': 0x23, 'transport': 0x24, 'boost': 0x30, 'grid': 0x31, 'mirror': 0x32,
      'getpad': 0x40, 'setpad': 0x41, 'getglob': 0x42, 'setglob': 0x43, 'save': 0x44, 'drive': 0x45, 'metrics': 0x50, 'mreset': 0x51, 'stream': 0x52, 'events': 0x53,
      'tlist': 0x60, 'tstart': 0x61, 'tstop': 0x62, 'tstate': 0x63, 'keys': 0x70, 'hit': 0x71, 'screen': 0x72})
raw = bytes(range(0, 256, 3))[:80] + bytes([0xFF, 0x80, 0x7F] * 54)[:160]
packed, k = [], 0
while k < len(raw):
    g = raw[k:k + 7]; packed += [sum((x >> 7) << i for i, x in enumerate(g))] + [x & 0x7F for x in g]; k += 7
check('screen band (0.10): 240 bytes in 275, unpacked again', (len(packed), C.unpack7(packed, 240)), (275, raw))
check('screen band (0.10): band, frame u14, bytes', C.decode_band([3, 1, 2] + packed), (3, 130, raw))
# 0.10 the host side of the test hooks
check('keys (0.10): names, numbers, none; the names back', ([C.keymask(t) for t in ('left+down', 'up', 'Down+Up', '12', 'none')], C.keynames(10), C.keynames(0)),
      ([10, 1, 3, 12, 0], 'down+left', 'none'))
for bad in ('lft', '16'):
    try:
        C.keymask(bad); check('keys: %r refused' % bad, False, True)
    except ValueError:
        check('keys: %r refused' % bad, True, True)
check('locations by lesson role (0.10): SN pad 7, HH the closed hi-hat, KP the kick input', (C.location('sn'), C.location('HH'), C.location('kp'), C.location('e1b')), (7, 15, 12, 10))
fb = bytearray(3600); fb[1 * 240 + 3] = 1 << 1          # the pixel (3, 9)
txt = C.screen_text(bytes(fb)).split('\n')
check('screen text (0.10): 120 lines of 240, the pixel (3, 9) a #, halved 60 of 120', (len(txt), len(txt[0]), txt[9][3], txt[9].count('#'), [len(x) for x in C.screen_text(bytes(fb), True).split('\n')][:1], C.screen_text(bytes(fb), True).split('\n')[4][1]),
      (120, 240, '#', 1, [120], '#'))
png, pbm = C.screen_png(bytes(fb)), C.screen_pbm(bytes(fb))
check('screen files (0.10): a PNG 480 x 240, a PBM 240 x 120 with that bit set', (png[:8], png[16:24], pbm[:11], len(pbm), pbm[11 + 9 * 30] >> 4 & 1),
      (b'\x89PNG\r\n\x1a\n', bytes([0, 0, 1, 0xE0, 0, 0, 0, 0xF0]), b'P4\n240 120\n', 11 + 3600, 1))
check('splitter (0.10): raw bytes as amidi text', C.Splitter().feed_bytes(bytes([0xF0, 0x7D, 0x53, 1, 0x72, 0x21, 0, 0xF8, 1, 0xF7])), [[0xF0, 0x7D, 0x53, 1, 0x72, 0x21, 0, 1, 0xF7]])

class Fake:
    """Canned replies, one list of messages a transact."""
    timed = False
    def __init__(self, *answers): self.answers, self.inbox, self.sent = list(answers), [], []
    def transact(self, msg, cmd=None, n=1, wait=1.0):
        self.sent.append(bytes(msg)); got = self.answers.pop(0); self.inbox += got; return got
    def now(self): return 0.0
    def sleep(self, s): pass
def band(b, fr, data):
    packed, k = [], 0
    while k < 240:
        g = data[k:k + 7]; packed += [sum((x >> 7) << i for i, x in enumerate(g))] + [x & 0x7F for x in g]; k += 7
    return frm('r', 0x72, 0, b, fr >> 7, fr & 0x7F, *packed)
pic = bytes((x * 7) & 0xFF for x in range(3600))
dump = lambda frames: [band(b, frames[b], pic[b * 240:b * 240 + 240]) for b in range(15)]
u = C.Unit(Fake([frm('r', 0x43, 0, 18, 0, 2)]))
check('setting (0.11): set window tight -> SETGLOB 18 = 2, shown TIGHT', (u.setting('window', 'tight'), u.tr.sent), ('TIGHT', [C.build('setglob', 18, 0, 2)]))
u = C.Unit(Fake([frm('r', 0x43, 0, 22, 0, 2)]))
check('setting (0.17): set notes 1/8 -> SETGLOB 22 = 2, shown 1/8; as_written is 0, 1/16 is 3; a 0.16 globals reply has no notes',
      (u.setting('notes', '1/8'), u.tr.sent, C.global_value('notes', 'as_written'), C.global_value('notes', '1/16'), C.show_global(21, 3),
       'notes' in C.decode_globals([21] + [0] * 42)),
      ('1/8', [C.build('setglob', 22, 0, 2)], (22, 0), (22, 3), '1/16', False))
u = C.Unit(Fake([frm('r', 0x43, 0, 18, 0, 3)]))
check('setting (0.16): set window gentle -> SETGLOB 18 = 3, shown GENTLE; state and globals show raw 3 as GENTLE',
      (u.setting('window', 'gentle'), u.tr.sent, C.decode_state(st + [1] + [3, 1, 0, 1, 3, 5, 3] + C.u14(8192) + [7] + C.u14(8192))['window'],
       C.show_global(17, 3), C.global_value('window', 'gen')),
      ('GENTLE', [C.build('setglob', 18, 0, 3)], 'GENTLE', 'GENTLE', (18, 3)))
u = C.Unit(Fake(dump([5] * 15)))
check('screen (0.10): 15 bands, one frame: the picture', u.screen(), pic)
u = C.Unit(Fake(dump([5] * 7 + [6] * 8), dump([6] * 14 + [7])))
check('screen (0.10): torn twice, but the same picture both times: taken', (u.screen(), len(u.tr.sent)), (pic, 2))
u = C.Unit(Fake(*[dump([5] * 7 + [6] * 8)[:-1]] * 4))
try:
    u.screen(); check('screen (0.10): a band missing every time: an error', False, True)
except C.SpadError as e:
    check('screen (0.10): a band missing every time: an error', 'not all 15' in str(e), True)
u = C.Unit(Fake([frm('r', 0x71, 0, 7, 90, 7, 1)], [frm('r', 0x71, 0, 7, 90, 6, 1)], [frm('r', 0x70, 0, 10, 9, 48)]))
check('hit (0.10): the reply checked: the input the location names, the velocity stage ran', u.hit(7, 90), [7, 90, 7, 1])
try:
    u.hit(7, 90); check('hit (0.10): another input taken: an error', False, True)
except C.SpadError:
    check('hit (0.10): another input taken: an error', True, True)
check('keys (0.10): left+right for 1200 ms -> the keys and the ms left', (u.keys(12, 1200), u.tr.sent[-1]), ((10, 1200), bytes([0xF0, 0x7D, 0x43, 0x70, 12, 9, 48, 0xF7])))

# the scenario runner's files (the runs themselves are checked on the emulated unit, test_forge_patch.py)
import spadtest as T
L = T.lesson(open(os.path.join(T.LESSONS, '13KICK3A.TXT')).read())
check('lesson file (0.10): 13KICK3A: 8 steps, step 0 kick and closed hat, step 2 snare, step 5 kick, step 7 the hat alone',
      (L['name'], L['grid'], L['bars'], sorted(L['steps'][0]), sorted(L['steps'][2]), sorted(L['steps'][5]), L['steps'][7]),
      ('KICK ON 3 AND', 8, 1, [(6, 96), (15, 96)], [(7, 96), (15, 96)], [(6, 96), (15, 96)], [(15, 96)]))
L = T.lesson(open(os.path.join(T.LESSONS, '19OPENHH.TXT')).read())
check('lesson file: 19OPENHH: the open hat on step 7, accents and ghosts as velocities (23GHOST)',
      (L['steps'][7], sorted(T.lesson(open(os.path.join(T.LESSONS, '23GHOST.TXT')).read())['steps'][3])), ([(13, 96)], [(7, 40)]))
LF = sorted(f for f in os.listdir(T.LESSONS) if f.upper().endswith('.TXT'))
AD = os.path.join(T.LESSONS, 'advanced')
ls = [T.lesson(open(os.path.join(T.LESSONS, f)).read()) for f in LF] + [T.lesson(open(os.path.join(AD, f)).read()) for f in sorted(os.listdir(AD))]
check('lesson files (0.10): every starter lesson parses, steps = grid x bars, every note a location 1..17',
      [x['name'] for x in ls if len(x['steps']) != x['grid'] * x['bars'] or any(not 1 <= l <= 17 for st in x['steps'] for l, _ in st)], [])
VERBS = set(T.VERBS)
sc = {n: T.parse(open(T.find(n)).read()) for n in T.names()}
check('scenarios (0.10A, 0.10C chords, 0.11 metronome, 0.13 metro-menu, 0.17 notes, 1.0RC3 sample): each with steps, every step a known verb', (sorted(sc), [n for n, (st, re_) in sc.items() if not st or any(w[0] not in VERBS for _, w in st + re_)]),
      (['chick', 'chords', 'ext1', 'free', 'graduation', 'guided', 'hotkeys', 'metro-menu', 'metronome', 'notes', 'sample', 'smoke', 'solo', 'training-menu'], []))
check('scenario text (0.10): comments, blank lines, the restore section', T.parse('# x\npress up\n\nwait 10  # ms\nrestore:\nset tempo 90\n'),
      ([(2, ['press', 'up']), (4, ['wait', '10'])], [(6, ['set', 'tempo', '90'])]))
check('values (0.10): on/off as 1/0, numbers, words', [T.literal(x) for x in ('on', 'OFF', '-3', 'list', '0.10')], [1, 0, -3, 'list', '0.10'])
out = []
check('scenario (0.10): an unknown step fails before anything is sent', (T.Runner(C.Unit(Fake()), out=out.append).run(*T.parse('wait 1\npres up\n')), out),
      (1, ["FAIL  unknown steps: line 2 'pres'"]))
r = T.Runner(C.Unit(Fake()), out=lambda *a: None); r.marks['train'] = {'lesson': 3}
check('values (0.10): @marked field minus N, a literal', (r.value('@train.lesson - 1'), r.value('@train.lesson+2'), r.value('guided')), (2, 5, 'guided'))
class Clock(Fake):
    """A unit on a 120 BPM grid from `origin` (host seconds), hits landing `late` s after they are sent; each hit
    answered and streamed with its 16th and surplus, as 0.6's hit stream does."""
    timed = True
    def __init__(self, origin, late, jitter=0.0, uncounted=(), lost=(), spikes=(), spike=0.080):
        super().__init__(); self.t, self.origin, self.late, self.err = 10.0, origin, late, []
        import random
        self.jitter, self.rng, self.uncounted, self.lost, self.spikes, self.spike = jitter, random.Random(3), uncounted, lost, spikes, spike
    def now(self): return self.t
    def sleep(self, s): self.t += max(0, s)
    def send(self, msg):
        loc, vel, i = msg[4], msg[5], len(self.err)
        late = self.late + self.rng.uniform(-self.jitter, self.jitter) + (self.spike if i in self.spikes else 0)
        ms = (self.t + late - self.origin) * 1000
        k = round(ms / 125); sur = round(ms - k * 125); self.err.append(ms - k * 125)
        self.inbox.append(frm('r', 0x71, 0, loc, vel, loc, 1))
        if i not in self.lost:     # the stream's queue full: no message for this hit
            self.inbox.append(frm('h', loc, vel, 0, 0 if i in self.uncounted else 1, k % 16, *divmod(sur + 512, 128)))
tr = Clock(origin=12.0, late=0.035)
r = T.Runner(C.Unit(tr), out=lambda *a: None)
note = r.perform([(b, k / 8, 7, 96) for b in range(2) for k in range(8)], 2.0, 12.0, 2000 / 8, tempo=120)
check('play timing (0.10): hits 35 ms late (latency) are pulled onto the grid from the second on, by the stream\'s surplus',
      (note.split(',')[0], round(tr.err[0]), [round(e) for e in tr.err[1:]] == [0] * 15), ('hits 16', 35, True))
# 0.10A: ordered presses, the pattern files, python3 -I
check('keys (0.10A): left>down is Left, then Left + Down; up+right>left adds Left to both', (C.keyseq('left>down'), C.keyseq('up+right>left'), C.keyseq('up')),
      ([8, 10], [5, 13], [1]))
f = Fake([frm('r', 0x70, 0, 8, 0, 0)], [frm('r', 0x70, 0, 10, 1, 72)])
check('keys (0.10A): press sends Left held, then Left + Down for the ms asked', (C.Unit(f).press([8, 10], 200), f.sent),
      ((10, 200), [bytes(C.build('keys', 8)), bytes(C.build('keys', 10, 1, 72))]))
P = T.pattern('tempo 132\n1 SN x.g.\n+ KP X\n1 T1 xxxxxx\n1/2 FT f\n2 CR xxxxx KK xxxx\n')
ev = sorted(P['events'])
check('pattern (0.10A): tempo, 16ths, a layer on the same beat, sextuplets, a flam (grace 30 ms early), 5 over 4',
      (P['tempo'], P['length'], [e for e in ev if e[0] < 1], [round(e[0], 3) for e in ev if e[2] == 3][:3], [e for e in ev if e[2] == 5],
       [round(e[0], 2) for e in ev if e[2] == 1], [e[0] for e in ev if e[2] == 6]),
      (132, 4.5, [(0.0, 0.0, 7, 90), (0.0, 0.0, 12, 120), (0.5, 0.0, 7, 30)], [1.0, 1.167, 1.333], [(2.0, -0.03, 5, 40), (2.0, 0.0, 5, 115)],
       [2.5, 2.9, 3.3, 3.7, 4.1], [2.5, 3.0, 3.5, 4.0]))
for bad in ('1 SN xq', '1 ZZ x', 'x SN x', '+ SN x', '1 SN'):
    try:
        T.pattern(bad); check('pattern: %r refused' % bad, False, True)
    except T.Fail:
        pass
P = T.pattern(open(os.path.join(T.PATTERNS, 'solo.txt')).read())
ts = sorted(b * 60 / P['tempo'] + dt for b, dt, _, _ in P['events'])
check('pattern (0.10A): solo.txt: 132 BPM, 76 beats (about 34.5 s), 468 hits on 12 locations, 30 ms apart at the closest',
      (P['tempo'], P['length'], len(ts), len({e[2] for e in P['events']}), round(min(b - a for a, b in zip(ts, ts[1:]) if b - a > 1e-6) * 1000)),
      (132, 76.0, 468, 12, 30))
import subprocess
r = subprocess.run([sys.executable, '-I', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'spadctl.py'), 'test', 'list'], capture_output=True, text=True)
check('python3 -I spadctl.py test list finds spadtest (0.10A)', (r.returncode, 'solo' in r.stdout.split()), (0, True))
# 0.10A: USB jitter of +-6 ms on 30 ms, every third hit not counted, two stream messages lost, two 80 ms spikes;
# on the 4-step lesson grid (two locations, one a 16th later): the correction keeps to the grid and does not run away
tr = Clock(origin=12.0, late=0.030, jitter=0.006, uncounted=range(0, 64, 3), lost=(9, 30), spikes=(12, 40))
r = T.Runner(C.Unit(tr), out=lambda *a: None)
ev = [(b, k / 16, 7 if k % 2 else 15, 96) for b in range(4) for k in range(0, 16, 2)] + [(b, k / 16, 6, 96) for b in range(4) for k in (1, 9)]
note = r.perform(ev, 2.0, 12.0, 2000 / 16, tempo=120)
late = [round(e) for i, e in enumerate(tr.err) if i > 2 and i not in (12, 40)]
check('play timing (0.10A): with jitter, uncounted hits, lost stream messages and spikes every later hit within 10 ms',
      (note.split(',')[0], max(map(abs, late)) <= 10, 'not counted' in note), ('hits 40', True, True))
tr = Clock(origin=12.0, late=0.010, spikes=range(8, 40), spike=0.040)   # the latency jumps by 40 ms and stays
r = T.Runner(C.Unit(tr), out=lambda *a: None)
r.perform([(b, k / 8, 7, 96) for b in range(5) for k in range(8)], 2.0, 12.0, 2000 / 8, tempo=120)
check('play timing (0.10A): a lasting jump in latency is taken up after 4 outliers (the median started afresh)',
      [round(e) for e in tr.err[16:40]] == [0] * 24, True)
# 1.0RC3: the built-in sound's number, kit files
check('pad (1.0RC3): the built-in sound after the card byte; an older unit sends none', ([C.decode_pad([1, 67, 4, 5, 62, 4, 49, 1, 2, 0, 89, 90, 127, 0] + x).get('sample') for x in ([1, 2], [])]), [130, None])
check('pad (1.0RC3): the mode names in the stock\'s order', [C.pad_value('mode', x) for x in ('mono', 'poly', 'hat')], [0, 1, 6])
f = Fake([frm('r', 0x41, 0, 7, 13, 1, 2)])
check('pad (1.0RC3): set sample 130 goes out as field 13 and a u14', (C.Unit(f).setpad(7, 'sample', 130), f.sent), (130, [bytes(C.build('setpad', 7, 13, 1, 2))]))
import spadkit as K
kf = lambda **fs: {'format': 'spad-kit', 'version': 1, 'kit': {'number': 1}, 'locations': {'pad1': fs}}
check('kit file (1.0RC3): location and mode names, comments left out; 1.0RC4: the location (card) is a wish too', K.check(kf(mode='POLY', sens=2, card=0, _sound='Claves')), {1: {'mode': 1, 'sens': 2, 'card': 0}})
def refuses(d):
    try: K.check(d); return False
    except C.SpadError: return True
check('kit file (1.0RC3): refused: not an object, another format, a true or text value, sens 0, sample 201, tune 5, a range upside down',
      [refuses(d) for d in ([], {'format': 'x'}, kf(level=True), kf(level='5'), kf(sens=0), kf(sample=201), kf(tune=5), kf(vel_a_min=9, vel_a_max=8))], [True] * 8)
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
