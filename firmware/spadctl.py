"""Control a SamplePad Pro running the HomeLab Forge patch (0.6 or later) over MIDI SysEx.

    python3 spadctl.py version
    python3 spadctl.py kit 15            kit SALAMNDR       next / prev
    python3 spadctl.py lock on|off       metro on|off       tempo 96 / tempo +1
    python3 spadctl.py clock on|off|send boost on|off  grid on|off   (boost: S+, the +3 sensitivity boost)
    python3 spadctl.py mirror on|off|toggle|query            (0.8: left/right pan flip)
    python3 spadctl.py train list|start N [guided|wait|grad|free]|stop|state  (0.9: lessons from KITS/TRAIN)
    python3 spadctl.py get pad 1         set pad 1 sens 6   set pad 1 pan L2
    python3 spadctl.py set pad 1 sample 130                  (1.0RC3: a built-in sound, by the number on the unit's screen)
    python3 spadctl.py set pad 1 location int|card          (1.0RC4: card only in a card kit that loaded a sample for it)
    python3 spadctl.py backup FILE.json  restore FILE.json [--dry-run]   (1.0RC3: the current kit's pad settings; restore
                                           reads every field back and never saves: it prints the unit's Save Kit keys)
    python3 spadctl.py drive put FILE... CARD_FOLDER [--go]  drive get CARD_PATH... FOLDER [--go]  drive on SECONDS [--go]
                       drive why      (1.0RC4: the SD card through the unit, in USB storage mode: spaddrive.py)
    python3 spadctl.py get globals       set global hh_open 100
    python3 spadctl.py set window gentle|easy|normal|tight   set pulse|accent|dropout on|off  (0.11: metronome help;
                                           power-on: gentle (0.16; easy before), pulse, accent and dropout off;
                                           0.13: also in the metronome menu)
    python3 spadctl.py set notes as_written|1/4|1/8|1/16   (0.17: each lesson step as that note, from the next start)
    python3 spadctl.py set vcurve linear|soft|vsoft|weak|full   (0.18: the velocity curve the sound and MIDI out get;
                                           power-on: linear; Up+Down on the unit steps it)
    python3 spadctl.py state             kits               metrics [reset]
    python3 spadctl.py stream on|off     events on|off      watch
    python3 spadctl.py keys left+down --ms 1200   keys left>down   hit sn 90   screen [--out FILE.png] [--text] [--half]  (0.10)
    python3 spadctl.py test smoke [--shots DIR]   (0.10: a scenario from scenarios/, docs/testing.md)

It sends with `amidi -p PORT -S HEX` and reads the reply in the same call (`-d -t SECONDS`). The port is the
first `amidi -l` line naming "SamplePad Pro" unless -p is given. Only one program can hold the port: a DAW with
a SamplePad controller enabled (Bitwig, for one) keeps it, so switch that controller off first.

Commands go out as F0 7D 43 <cmd> <data...> F7 and come back as F0 7D 53 <seq> 'r' <cmd> <status> <data...> F7.
The 0.6 section of docs/firmware.md is the protocol.
"""
import argparse, os, re, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))   # spadtest beside it, also under python3 -I

MAKER, TO_UNIT, FROM_UNIT = 0x7D, 0x43, 0x53
QUERY = 0x7F
CMD = {'hello': 0x01, 'state': 0x02, 'kits': 0x03, 'kit': 0x10, 'kitname': 0x11, 'kitnext': 0x12, 'kitprev': 0x13,
       'lock': 0x14, 'metro': 0x20, 'tempo': 0x21, 'tstep': 0x22, 'mpage': 0x23, 'transport': 0x24,
       'boost': 0x30, 'grid': 0x31, 'mirror': 0x32, 'getpad': 0x40, 'setpad': 0x41, 'getglob': 0x42, 'setglob': 0x43,
       'save': 0x44, 'drive': 0x45, 'metrics': 0x50, 'mreset': 0x51, 'stream': 0x52, 'events': 0x53,
       'tlist': 0x60, 'tstart': 0x61, 'tstop': 0x62, 'tstate': 0x63,
       'keys': 0x70, 'hit': 0x71, 'screen': 0x72}   # 0.10: test hooks (docs/firmware.md, 0.10)
CMDNAME = {v: k for k, v in CMD.items()}
STATUS = {0: 'ok', 1: 'unknown command', 2: 'wrong length', 3: 'out of range', 4: 'busy (not on the home page, '
          'or a kit request or load in progress)', 5: 'not found', 6: 'not supported',
          7: 'lesson rejected (train state has the error and its line)', 0x7F: 'item'}
EVENT = {1: 'kit', 2: 'lock', 3: 'boost', 4: 'grid', 5: 'metro', 6: 'tempo', 7: 'ext_clock', 8: 'pedal_mode', 9: 'mirror',
         10: 'train', 11: 'keys'}
# 0.9 training: modes, and the lesson file errors (docs/lessons.md)
TMODES = ['off', 'list', 'demo', 'mode', 'run', 'settings']   # 0.9A: 2 the mode screen with the demo playing, 3 without; 0.11: 5
TKINDS = ['guided', 'wait', 'grad', 'free']        # 0.9A: the kind of run (0.9: guided, wait for me)
TERRORS = ['none', 'no lessons', 'read failed', 'syntax', 'unknown name', 'bad cell', 'bad value', 'rows differ',
           'too long', 'no rows', 'kit loading']

MODES = ['MONO', 'POLY', 'LOOP', 'STOP', 'TMP', 'CLK', 'HAT']
# pad fields: (name, firmware field, signed: sent + 64)
PADF = [('tune', 1, True), ('sens', 2, False), ('level', 3, False), ('pan', 4, True), ('reverb', 5, False),
        ('note', 6, False), ('mode', 7, False), ('mgroup', 8, False), ('vel_a_min', 9, False),
        ('vel_a_max', 10, False), ('vel_b_min', 11, False), ('vel_b_max', 12, False)]
VELF = ['vel_a_min', 'vel_a_max', 'vel_b_min', 'vel_b_max']
LOCF = 14                    # 1.0RC4: field 14, decode_pad's `card`: 0 built-in (INT), 1 the card
SAMPLEF, NSAMPLE = 13, 200   # 1.0RC3: field 13, a built-in sound's number 1..200 as a u14
SOUNDS = ['VOICE', 'METRONOME', 'CLAVES', 'STICKS', 'COWBELL', 'BEEP']
FOOT = ['STOP ALL', 'NEXT KIT', 'PREV KIT', 'TEMPO', 'CLICK']
YESNO = ['YES', 'NO']
CLOCK = ['OFF', 'SEND', 'RECEIVE']
SHUTDOWN = ['OFF', '15 MIN', '60 MIN']
WINDOWS = ['EASY', 'NORMAL', 'TIGHT', 'GENTLE']   # 0.11: the timing window (raw 0..2; 0.16: GENTLE 3, twice EASY)
ONOFF0 = ['ON', 'OFF']
NOTES = ['AS WRITTEN', '1/4', '1/8', '1/16']   # 0.17: the training NOTES setting
VCURVES = ['LINEAR', 'SOFT', 'VSOFT', 'WEAK', 'FULL']   # 0.18: the velocity curve (forge_patch.VCURVES)
# globals in id order: (name, names of the raw values or None, raw -> shown offset). Channels and the pad curve
# are 0-based in the unit and shown 1-based as on its screen
GLOBALS = [('metro_sound', SOUNDS, 0), ('tempo', None, 0), ('metro_level', None, 0), ('tsig_beats', None, 0),
           ('tsig_note', None, 0), ('footswitch1', FOOT, 0), ('footswitch2', FOOT, 0), ('simultaneous', FOOT, 0),
           ('hh_open', None, 0), ('hh_close', None, 0), ('rx_channel', None, 1), ('tx_channel', None, 1),
           ('rx_program', YESNO, 0), ('tx_program', YESNO, 0), ('ext_clock', CLOCK, 0), ('pad_curve', None, 1),
           ('auto_shutdown', SHUTDOWN, 0),
           # 0.11: the metronome help (pulse and accent are kept as 'off' flags: raw 0 is on)
           ('window', WINDOWS, 0), ('pulse', ONOFF0, 0), ('accent', ONOFF0, 0), ('dropout', ['OFF', 'ON'], 0),
           ('notes', NOTES, 0),   # 0.17: global 22
           ('vcurve', VCURVES, 0)]   # 0.18: global 23
SETTINGS = ('window', 'pulse', 'accent', 'dropout', 'notes', 'vcurve')   # 0.11: `set NAME VALUE` (0.17: notes, 0.18: vcurve)
LOCS = ['pad1', 'pad2', 'pad3', 'pad4', 'pad5', 'pad6', 'pad7', 'pad8', 'ext1a', 'ext1b', 'ext2', 'kick',
        'hh_open', 'hh_mid', 'hh_closed', 'hh_pedal', 'hh_splash']


# --- messages ------------------------------------------------------------------------------------------------

def u14(v): return [v >> 7 & 0x7F, v & 0x7F]
def get14(b, i): return b[i] << 7 | b[i + 1]
def get21(b, i): return b[i] << 14 | b[i + 1] << 7 | b[i + 2]
def get28(b, i): return b[i] << 21 | b[i + 1] << 14 | b[i + 2] << 7 | b[i + 3]
def unpack7(b, n):
    """0.10: n bytes from groups of a top-bits byte (bit i = byte i's bit 7) and up to 7 low-7-bit bytes."""
    out, i = [], 0
    while len(out) < n:
        hi, grp = b[i], b[i + 1:i + 8][:n - len(out)]
        out += [x | (hi >> k & 1) << 7 for k, x in enumerate(grp)]
        i += 1 + len(grp)
    return bytes(out)
def decode_band(d):
    """0.10: the data of a screen reply (after the status) -> (band 0..14, frame counter, its 240 framebuffer bytes)."""
    return d[0], get14(d, 1), unpack7(d[3:], 240)
def name(b): return bytes(b).split(b'\0')[0].decode('ascii', 'replace').rstrip()


def build(cmd, *data):
    """The SysEx bytes for a command: F0 7D 43 cmd data F7, all data 7-bit."""
    c = CMD[cmd] if isinstance(cmd, str) else cmd
    out = [0xF0, MAKER, TO_UNIT, c]
    for d in data:
        if isinstance(d, (bytes, bytearray)):
            out += list(d)
        elif isinstance(d, (list, tuple)):
            out += list(d)
        else:
            out.append(d)
    if any(not 0 <= x <= 0x7F for x in out[1:]):
        raise ValueError('data bytes must be 0..127')
    return bytes(out + [0xF7])


def tohex(msg): return ' '.join('%02X' % x for x in msg)


class Splitter:
    """Complete SysEx messages (lists of bytes) from `amidi -d` hex text fed in pieces."""
    def __init__(self): self.cur = None

    def feed(self, text): return self.feed_bytes(int(t, 16) for t in re.findall(r'\b[0-9A-Fa-f]{2}\b', text))

    def feed_bytes(self, data):
        """The same from raw bytes (a rawmidi device read)."""
        out = []
        for x in data:
            if x == 0xF0:
                self.cur = [x]
            elif self.cur is not None:
                if x >= 0xF8:
                    continue                  # realtime bytes may sit inside a message
                if x >= 0x80 and x != 0xF7:
                    self.cur = None           # any other status byte ends it unfinished
                    continue
                self.cur.append(x)
                if x == 0xF7:
                    out.append(self.cur)
                    self.cur = None
        return out


def split(text): return Splitter().feed(text)


def parse(m):
    """One message from the unit: ('r', cmd, status, data), ('e', field, value), ('h', dict), ('log', tag, seq) or None."""
    if len(m) < 6 or m[:3] != [0xF0, MAKER, FROM_UNIT] or m[-1] != 0xF7:
        return None
    seq, tag, body = m[3], chr(m[4]), m[5:-1]
    if tag == 'r' and len(body) >= 2:
        return ('r', body[0], body[1], body[2:])
    if tag == 'e' and len(body) == 3:
        return ('e', body[0], get14(body, 1))
    if tag == 'h' and len(body) == 7:
        return ('h', {'loc': body[0], 'vel': body[1], 'layer': 'AB'[body[2] & 1], 'counted': bool(body[3] & 1),
                      'out_of_time': bool(body[3] & 2), 'count': body[4], 'surplus_ms': get14(body, 5) - 512})
    return ('log', tag, seq)


def replies(msgs, cmd):
    """The 'r' replies to one command: [(status, data), ...]; a NAK or a single reply is one entry."""
    c = CMD[cmd] if isinstance(cmd, str) else cmd
    return [(p[2], p[3]) for p in map(parse, msgs) if p and p[0] == 'r' and p[1] == c]


def count_name(c):
    """A 0.4A metronome count (beat x 4 + 16th) as the play view shows it: 1, 1e, 1&, 1a, 2 ..."""
    return '%d%s' % (c // 4 + 1, ['', 'e', '&', 'a'][c % 4])


def decode_state(d):
    s = {'kit': d[0], 'card_kit': d[1], 'lock': d[2], 'boost': d[3], 'grid': d[4], 'metro': d[5],
         'tempo': get14(d, 6), 'beats': d[8], 'ext_clock': CLOCK[d[9]] if d[9] < 3 else d[9],
         'pedal_mode': ['none', 'SWITCH', 'VARIABLE'][d[10]] if d[10] < 3 else d[10],
         'pedal_state': ['open', 'mid', 'closed'][d[11]] if d[11] < 3 else d[11], 'pedal_raw': get14(d, 12),
         'loading': d[14], 'loading_input': d[15], 'loading_pct': d[16], 'card': d[17], 'card_kits': d[18],
         'page': d[19], 'atlock_state': d[20], 'atlock_kit': d[21], 'uptime_s': get21(d, 22), 'flags': d[25],
         'kit_name': name(d[26:38]), 'atlock_name': name(d[38:50])}
    if len(d) > 50:                       # 0.8: the pan mirror
        s['mirror'] = d[50]
    if len(d) > 62:                       # 0.11: the metronome help, the bar count, the last bar's drift (free play, the run)
        s['window'] = WINDOWS[d[51]] if d[51] < len(WINDOWS) else d[51]
        s['pulse'], s['accent'], s['dropout'] = 1 - d[52], 1 - d[53], d[54]
        s['settings_row'], s['bar'] = d[55], d[56]
        s['drift_hits'], s['drift_ms'] = d[57], get14(d, 58) - 8192
        s['run_drift_hits'], s['run_drift_ms'] = d[60], get14(d, 61) - 8192
    if len(d) > 63:                       # 0.18: the velocity curve
        s['vcurve'] = VCURVES[d[63]] if d[63] < len(VCURVES) else d[63]
    s['stream'], s['events'], s['transport'] = s['flags'] & 1, s['flags'] >> 1 & 1, s['flags'] >> 2 & 1
    return s


def decode_train(d):
    """The 0.9 TSTATE reply."""
    t = {'mode': TMODES[d[0]] if d[0] < len(TMODES) else d[0], 'lesson': d[1], 'lessons': d[2],
         'kind': TKINDS[d[3]] if d[3] < len(TKINDS) else d[3],
         'error': TERRORS[d[4]] if d[4] < len(TERRORS) else d[4], 'error_line': get14(d, 5), 'tempo': get14(d, 7),
         'bpm_start': get14(d, 9), 'bpm_goal': get14(d, 11), 'beats': d[13], 'steps_per_bar': d[14], 'bars': d[15],
         'step': None if d[16] == 127 else d[16], 'last_bar': '%d/%d' % (d[17], d[18])}
    for i, k in enumerate(('bars_done', 'on_time', 'early', 'late', 'wrong', 'expected')):
        t['total_' + k] = get14(d, 19 + 2 * i)
    for i, k in enumerate(('on_time', 'early', 'late', 'wrong')):
        t['bar_' + k] = d[31 + i]
    t['name'] = name(d[35:51])
    if len(d) > 55:                       # 0.9A: graduation passed, bars in a row, the hits the scorer took
        t['passed'], t['pass_streak'], t['low_streak'], t['hits_scored'] = int(d[51] == 1), d[52], d[53], get14(d, 54)
        t['goal'] = int(d[51] in (1, 2))   # 0.11: the goal tempo reached with 4 passing bars (1.0RC5: 8 in GENTLE); passed only with NORMAL or TIGHT (0.16: GENTLE as EASY)
    return t


def train_event(v):
    """An event 10 value: the training mode | the lesson index (0-based) << 3 | the kind << 8 | passed << 10 (0.9A)
    | the goal reached in EASY << 11 (0.11)."""
    k = v >> 8 & 3
    return {'mode': TMODES[v & 7] if v & 7 < len(TMODES) else v & 7, 'lesson': (v >> 3 & 31) + 1, 'kind': TKINDS[k],
            'passed': v >> 10 & 1, 'goal': int(v >> 10 & 3 != 0)}


def decode_pad(d):
    p = {'loc': d[0]}
    for (n, f, signed), v in zip(PADF, d[1:13]):
        p[n] = v - 64 if signed else v
    p['card'] = d[13]
    if len(d) > 15:                       # 1.0RC3: the built-in sound's number, 0 for a card sample
        p['sample'] = get14(d, 14)
    return p


def decode_globals(d):
    n = d[0]
    return {GLOBALS[i][0]: get14(d, 1 + 2 * i) for i in range(min(n, len(GLOBALS)))}


def decode_metrics(rs):
    """The METRICS replies: the summary, then one item per location."""
    (st, s), items = rs[0], rs[1:]
    out = {'loads': get21(s, 0), 'last_load_ms': get21(s, 3), 'commands': get21(s, 6), 'naks': get21(s, 9),
           'log_drops': get14(s, 12), 'hit_drops': get14(s, 14), 'ring_drops': get14(s, 16), 'locations': []}
    for _, d in items:
        out['locations'].append({'loc': d[0], 'hits': get21(d, 1), 'vel_sum': get28(d, 4), 'vel_max': d[8],
                                 'in_time': get21(d, 9), 'out_of_time': get21(d, 12), 'abs_surplus_ms': get28(d, 15)})
    return out


def show_global(i, raw):
    n, names, off = GLOBALS[i]
    if n == 'rx_channel' and raw == 16:
        return 'ALL'
    if names and raw < len(names):
        return names[raw]
    return str(raw + off)


def global_value(n, text):
    """A value for `set global`: a name from its list, or a number as the unit shows it."""
    i = [g[0] for g in GLOBALS].index(n)
    _, names, off = GLOBALS[i]
    t = text.upper().replace('_', ' ')
    if n == 'rx_channel' and t == 'ALL':
        return i + 1, 16
    if names:
        for k, v in enumerate(names):
            if t == v.strip() or (len(t) >= 3 and v.startswith(t)):
                return i + 1, k
    return i + 1, int(text) - off


def pad_value(field, text):
    """A value for `set pad`: pan L4..C..R4 or -4..4, tune -4..4, mode by name, the rest as numbers."""
    t = text.upper()
    if field == 'pan':
        if t in ('C', '0'):
            return 64
        if t[0] in 'LR':
            return 64 + (int(t[1:]) * (-1 if t[0] == 'L' else 1))
    if field == 'mode' and t in MODES:
        return MODES.index(t)
    v = int(text)
    signed = dict((n, s) for n, _, s in PADF)[field]
    return v + 64 if signed else v


# the lesson roles (docs/lessons.md) as locations; HH is the closed hi-hat
ROLES = {'cr': 1, 'rd': 2, 't1': 3, 't2': 4, 'ft': 5, 'kk': 6, 'sn': 7, 'e1a': 9, 'e1b': 10, 'e2': 11, 'kp': 12,
         'hh': 15}


def location(text):
    t = text.lower()
    if t in LOCS:
        return LOCS.index(t) + 1
    if t in ROLES:
        return ROLES[t]
    return int(text)


# 0.10 keys: the bits of 70's mask
KEYBITS = {'up': 1, 'down': 2, 'right': 4, 'left': 8}


def keymask(text):
    """'left+down', 'up', '12' or 'none' -> the mask for 70."""
    t = text.lower()
    if t.isdigit():
        v = int(t)
    elif t in ('none', '0', 'release'):
        v = 0
    else:
        try:
            v = sum(KEYBITS[k] for k in set(t.split('+')))
        except KeyError:
            raise ValueError('keys: up, down, right, left joined by +, or a number 0..15')
    if not 0 <= v <= 15:
        raise ValueError('keys: 0..15')
    return v


def keyseq(text):
    """0.10A: 'left>down' -> [8, 10]: Left pressed, then Down with Left still held (each step adds its keys)."""
    out, v = [], 0
    for part in text.split('>'):
        v |= keymask(part)
        out.append(v)
    return out


def keynames(v): return '+'.join(k for k, b in KEYBITS.items() if v & b) or 'none'


# 0.10 screen: 240 x 120, 1 bit a pixel, 1 = dark; byte band * 240 + x, bit y & 7
W, H = 240, 120


def pixel(fb, x, y): return fb[(y >> 3) * W + x] >> (y & 7) & 1


def screen_text(fb, half=False):
    """The screen as '#' (dark) and '.' lines; halved: a 2 x 2 block is dark if any of its pixels is."""
    s = 2 if half else 1
    return '\n'.join(''.join('#' if any(pixel(fb, x + i, y + j) for i in range(s) for j in range(s)) else '.'
                             for x in range(0, W, s)) for y in range(0, H, s))


def screen_png(fb, scale=2):
    """A PNG (8-bit grey) of the screen, with the standard library only."""
    import struct, zlib
    rows = b''
    for y in range(H):
        line = b'\0' + bytes(0 if pixel(fb, x, y) else 255 for x in range(W) for _ in range(scale))
        rows += line * scale
    def chunk(t, d): return struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d))
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', W * scale, H * scale, 8, 0, 0, 0, 0)) +
            chunk(b'IDAT', zlib.compress(rows)) + chunk(b'IEND', b''))


def screen_pbm(fb):
    """A binary PBM (P4), 1 = black as in the framebuffer."""
    rows = b''.join(bytes(sum(pixel(fb, x + k, y) << (7 - k) for k in range(8)) for x in range(0, W, 8)) for y in range(H))
    return b'P4\n%d %d\n' % (W, H) + rows


def save_screen(fb, path):
    data = screen_pbm(fb) if path.lower().endswith('.pbm') else screen_png(fb)
    with open(path, 'wb') as f:
        f.write(data)


def onoff(text):
    t = text.lower()
    if t in ('on', '1', 'yes'):
        return 1
    if t in ('off', '0', 'no'):
        return 0
    if t in ('?', 'query'):
        return QUERY
    raise ValueError('on, off, ?')


# --- amidi ---------------------------------------------------------------------------------------------------

def find_port():
    out = subprocess.run(['amidi', '-l'], capture_output=True, text=True).stdout
    for line in out.splitlines():
        if 'SamplePad Pro' in line:
            for tok in line.split():
                if tok.startswith('hw:'):
                    return tok
    sys.exit('no "SamplePad Pro" port in amidi -l (is it plugged in, and not held by another program?)')


def transact(port, msg, wait=1.0):
    """Send one message and return the messages that came back within `wait` seconds."""
    p = subprocess.run(['amidi', '-p', port, '-S', tohex(msg), '-d', '-t', str(wait)], capture_output=True, text=True)
    if p.returncode and 'busy' in p.stderr.lower():
        sys.exit('the port is busy: another program (a DAW controller script?) holds it')
    return split(p.stdout)


# --- transports (0.10) ---------------------------------------------------------------------------------------
# A transport sends messages and keeps every message that comes back in `inbox`, in order:
#   transact(msg, cmd, n, wait) -> the messages that came in after msg went out (all of them, events too), at most
#                                  `wait` s, or less once n replies to cmd are in (n None: until 0.25 s after the last)
#   send(msg)                   -> no wait (a hit in time)
#   now(), sleep(s)             -> seconds; the emulator's transport (test_forge_patch.py) keeps its own clock
#   timed                       -> True if replies arrive as they happen (needed to play in time)

class SpadError(Exception):
    pass


class Amidi:
    """One `amidi` call a command, as before 0.10: replies after `wait` s of quiet."""
    timed = False

    def __init__(self, port): self.port, self.inbox = port, []
    def now(self): return time.monotonic()
    def sleep(self, s): time.sleep(max(0, s))
    def close(self): pass

    def transact(self, msg, cmd=None, n=1, wait=1.0):
        got = transact(self.port, msg, wait)
        self.inbox += got
        return got

    def send(self, msg): subprocess.run(['amidi', '-p', self.port, '-S', tohex(msg)], capture_output=True)


def rawpath(port):
    """hw:C,D[,S] -> /dev/snd/midiCcDd (the subdevice is the first free one)."""
    m = re.match(r'hw:(\d+),(\d+)', port)
    if not m:
        raise SpadError('raw: the port must look like hw:C,D (as amidi -l lists it)')
    return '/dev/snd/midiC%sD%s' % m.groups()


class RawMidi:
    """The ALSA rawmidi device opened once, read by a thread: replies as they come, hits sent in time."""
    timed = True

    def __init__(self, port):
        import os, threading
        self.os = os
        try:
            self.fd = os.open(rawpath(port), os.O_RDWR)
        except OSError as e:
            raise SpadError('cannot open %s: %s (another program holding it?)' % (rawpath(port), e.strerror))
        self.inbox, self.cv, self.split, self.alive = [], threading.Condition(), Splitter(), True
        self.times = []                   # 0.10A: when each message in inbox came (monotonic s)
        self.t = threading.Thread(target=self._read, daemon=True)
        self.t.start()

    def _read(self):
        import select
        while self.alive:
            r, _, _ = select.select([self.fd], [], [], 0.1)
            if not r:
                continue
            try:
                data = self.os.read(self.fd, 4096)
            except OSError:
                break
            ms = self.split.feed_bytes(data)
            if ms:
                with self.cv:
                    self.inbox += ms
                    self.times += [time.monotonic()] * len(ms)
                    self.cv.notify_all()

    def now(self): return time.monotonic()
    def sleep(self, s): time.sleep(max(0, s))
    def send(self, msg): self.os.write(self.fd, bytes(msg))

    def transact(self, msg, cmd=None, n=1, wait=1.0):
        c = CMD[cmd] if isinstance(cmd, str) else cmd
        with self.cv:
            mark = len(self.inbox)
        self.send(msg)
        end = last = time.monotonic() + 0
        end += wait
        count = mark
        with self.cv:
            while True:
                now = time.monotonic()
                if len(self.inbox) != count:
                    count, last = len(self.inbox), now
                got = self.inbox[mark:]
                k = len(replies(got, c)) if c is not None else 0
                if (n and k >= n) or now >= end or (n is None and k and now - last >= 0.25):
                    return got
                self.cv.wait(0.05)

    def close(self):
        self.alive = False
        self.t.join(0.5)
        self.os.close(self.fd)


class Unit:
    """The commands as calls; errors raise SpadError."""
    def __init__(self, tr, wait=1.0): self.tr, self.wait = tr, wait

    def ask(self, cmd, *data, many=False, n=1, wait=None):
        rs = replies(self.tr.transact(build(cmd, *data), cmd, None if many else n, wait or self.wait), cmd)
        if not rs:
            raise SpadError('no reply to %s (is the unit on 0.6 or later, and on a page that reads SysEx?)' % cmd)
        if rs[0][0] not in (0, 0x7F):
            raise SpadError('NAK to %s: %s' % (cmd, STATUS.get(rs[0][0], rs[0][0])))
        return rs if many or n != 1 else rs[0][1]

    def version(self):
        d = self.ask('hello')
        return {'protocol': d[0], 'ver': get14(d, 1), 'name': bytes(d[3:]).decode('ascii', 'replace')}

    def state(self): return decode_state(self.ask('state'))
    def train(self): return decode_train(self.ask('tstate'))
    def metrics(self): return decode_metrics(self.ask('metrics', many=True))
    def onoff(self, verb, v=QUERY): return self.ask(verb, v)[0]
    def tempo(self, bpm=None): return get14(self.ask('tempo', *([] if bpm is None else u14(bpm))), 0)

    def setting(self, n, text=None):
        """0.11: a metronome help setting (SETTINGS) set from a name (easy, on, ...) or queried -> the name it has"""
        i = [g[0] for g in GLOBALS].index(n)
        if text is not None:
            k, v = global_value(n, text)
            return show_global(i, get14(self.ask('setglob', k, *u14(v)), 1))
        return show_global(i, decode_globals(self.ask('getglob'))[n])

    def pad(self, loc): return decode_pad(self.ask('getpad', loc))

    def setpad(self, loc, field, v):
        """A pad field set to its value as decode_pad gives it -> the value the unit has then."""
        if field == 'sample':
            return get14(self.ask('setpad', loc, SAMPLEF, *u14(v)), 2)
        if field == 'card':
            return self.ask('setpad', loc, LOCF, v)[2]
        num, signed = next((n, s) for f, n, s in PADF if f == field)
        return self.ask('setpad', loc, num, v + 64 if signed else v)[2] - (64 if signed else 0)

    def drive(self, secs=None, token=None):
        """1.0RC4: USB storage mode: () -> why the last stay ended; (seconds) -> a token, good for 10 s and one try;
        (seconds, token) starts it."""
        if secs is None:
            return self.ask('drive')[0]
        try:
            return get14(self.ask('drive', *u14(secs), *(u14(token) if token is not None else ())), 0)
        except SpadError as e:
            raise SpadError('%s%s' % (e, ' (no card with kits in the unit, or the token is used up)' if 'not found' in str(e) else
                                      ' (or training is on)' if 'busy' in str(e) else ''))

    def keys(self, mask=None, ms=0):
        """0.10: inject keys (held ms, 0 until released), or query: -> (keys, ms left)."""
        d = self.ask('keys', *([] if mask is None else [mask] + (u14(ms) if ms else [])))
        return d[0], get14(d, 1)

    def press(self, seq, ms, gap=0.06):
        """0.10A: keys pressed in order (keyseq): each step held `gap` s (a scan or more) before the next is added,
        the last held `ms` ms, then all released by the unit. A combination whose order matters (Left, then Down:
        the play view) needs this: keys set in one scan reach the stock in its scan order."""
        for v in seq[:-1]:
            self.keys(v, 0)
            self.tr.sleep(gap)
        return self.keys(seq[-1], ms)

    def hit(self, loc, vel):
        d = self.ask('hit', loc, vel)
        if d[:2] != [loc, vel] or d[2] != loc or d[3] != 1:
            raise SpadError('hit %d %d: the unit took input %d, velocity stage %s' % (loc, vel, d[2] - 1, 'ran' if d[3] else 'did not run'))
        return d

    def screen(self, tries=4):
        """0.10: the 3600 framebuffer bytes. Bands with different frame counters were read while the LCD was pushed
        (it may tear): then it is asked again, and taken when two reads in a row are the same picture."""
        frames, last = set(), None
        for _ in range(tries):
            rs = self.ask('screen', n=15, wait=max(self.wait, 3.0) if self.tr.timed else self.wait)
            bands = {}
            for st, d in rs:
                if st == 0 and len(d) >= 3:
                    b, fr, data = decode_band(d)
                    bands[b] = (fr, data)
            if len(bands) == 15:
                frames = {fr for fr, _ in bands.values()}
                fb = b''.join(bands[b][1] for b in range(15))
                if len(frames) == 1 or fb == last:
                    return fb
                last = fb
        raise SpadError('screen: %s' % ('the picture changed between every two reads (frames %s)' % sorted(frames) if frames
                                         else 'not all 15 bands came back'))


def open_transport(via, port):
    return RawMidi(port) if via == 'raw' else Amidi(port)


# --- the commands ------------------------------------------------------------------------------------------

def run(args, port, wait, tr=None):
    a = args.words
    verb = a[0]
    # the unit's MIDI port goes away under drive: no open device then
    tr = tr or open_transport('amidi' if verb == 'drive' else getattr(args, 'via', None) or ('raw' if verb in ('test', 'backup', 'restore') else 'amidi'), port)
    u = Unit(tr, wait)
    try:
        return commands(args, a, verb, u, port, wait)
    finally:
        tr.close()


def commands(args, a, verb, u, port, wait):
    ask = u.ask
    if verb == 'keys':
        # 0.10: keys as if pressed: keys MASK|NAMES [--ms N]; no keys: a query; none: release
        if len(a) == 1:
            k, left = u.keys()
        elif '>' in a[1]:
            k, left = u.press(keyseq(a[1]), args.ms or 200)
        else:
            k, left = u.keys(keymask(a[1]), args.ms)
        print('keys', keynames(k), '(%d ms left)' % left if left else '')
    elif verb == 'hit':
        # 0.10: a hit as if played: hit LOC VEL (a number, a location name or a lesson role)
        d = u.hit(location(a[1]), int(a[2]))
        print('hit', LOCS[d[0] - 1], d[1])
    elif verb == 'screen':
        fb = u.screen()
        if args.out:
            save_screen(fb, args.out)
            print('screen', args.out)
        if args.text or not args.out:
            print(screen_text(fb, half=args.half))
    elif verb == 'test':
        import spadtest
        sys.exit(spadtest.main(u, a[1:], shots=args.shots))
    elif verb == 'version':
        d = ask('hello')
        print('protocol %d, %s (VER %#06x)' % (d[0], bytes(d[3:]).decode('ascii', 'replace'), get14(d, 1)))
    elif verb == 'state':
        for k, v in decode_state(ask('state')).items():
            print('%-14s %s' % (k, v))
    elif verb == 'kits':
        start = 1
        while True:
            rs = ask('kits', start, 16, many=True)
            total, _, n = rs[0][1][:3]
            for _, d in rs[1:]:
                print('%2d %s %s' % (d[0], 'card' if d[1] else '    ', name(d[2:])))
            start += n
            if n == 0 or start > total:
                break
    elif verb == 'kit':
        if a[1].isdigit():
            print('kit', ask('kit', int(a[1]))[0])
        else:
            print('kit', ask('kitname', a[1].encode('ascii'))[0])
    elif verb in ('next', 'prev'):
        print('kit', ask('kitnext' if verb == 'next' else 'kitprev')[0])
    elif verb in ('lock', 'metro', 'boost', 'grid', 'stream', 'events', 'transport'):
        v = onoff(a[1]) if len(a) > 1 else QUERY
        print(verb, ['off', 'on'][ask(verb, v)[0]])
    elif verb == 'mirror':
        # 0.8: every location's pan played negated (L4 <-> R4), the kit's own values kept
        w = a[1].lower() if len(a) > 1 else 'query'
        v = QUERY if w == 'query' else 1 - ask('mirror')[0] if w == 'toggle' else onoff(w)
        print('mirror', ['off', 'on'][ask('mirror', v)[0]])
    elif verb == 'train':
        # 0.9: training mode (docs/lessons.md)
        w = a[1].lower() if len(a) > 1 else 'state'
        if w == 'list':
            rs = ask('tlist', many=True)
            n, err = rs[0][1][:2]
            if err:
                print('error:', TERRORS[err] if err < len(TERRORS) else err)
            for _, d in rs[1:]:
                print('%2d %s %s' % (d[0], 'BAD ' if d[1] else '    ', name(d[2:])))
        elif w == 'start':
            k = a[3].lower() if len(a) > 3 else 'guided'
            if k not in TKINDS:
                sys.exit('train start N [guided|wait|grad|free]')
            print('train lesson', ask('tstart', int(a[2]), *([TKINDS.index(k)] if k != 'guided' else []))[0], k)
        elif w == 'stop':
            ask('tstop')
            print('train off')
        elif w == 'state':
            for k, v in decode_train(ask('tstate')).items():
                print('%-18s %s' % (k, v))
        else:
            sys.exit('train list|start N [guided|wait|grad|free]|stop|state')
    elif verb == 'tempo':
        if len(a) == 1:
            print('tempo', get14(ask('tempo'), 0))
        elif a[1] in ('+1', '-1', '+', '-'):
            print('tempo', get14(ask('tstep', 1 if a[1][0] == '+' else 0), 0))
        else:
            print('tempo', get14(ask('tempo', *u14(int(a[1]))), 0))
    elif verb == 'mpage':
        ask('mpage'); print('metronome page')
    elif verb == 'clock':
        # the stock Ext. Clock setting (Options, MIDI): RECEIVE makes the stock follow incoming clock
        v = {'on': 2, 'receive': 2, 'off': 0, 'send': 1}[a[1].lower()]
        ask('setglob', 15, *u14(v)); print('ext_clock', CLOCK[v])
    elif verb == 'get' and a[1] == 'pad':
        p = decode_pad(ask('getpad', location(a[2])))
        p['mode'] = MODES[p['mode']] if p['mode'] < len(MODES) else p['mode']
        p['pan'] = 'C' if p['pan'] == 0 else ('L%d' % -p['pan'] if p['pan'] < 0 else 'R%d' % p['pan'])
        for k, v in p.items():
            if not (k == 'sample' and p['card']):
                print('%-10s %s' % (k, v))
    elif verb == 'set' and a[1] == 'pad':
        f = a[3].lower()
        if f == 'sample':
            print(f, u.setpad(location(a[2]), f, int(a[4])))
            return
        if f in ('location', 'card'):
            v = {'int': 0, 'card': 1, '0': 0, '1': 1}.get(a[4].lower())
            if v is None:
                raise ValueError('set pad N location int|card')
            print('location', ['int', 'card'][u.setpad(location(a[2]), 'card', v)])
            return
        num = dict((n, x) for n, x, _ in PADF)[f]
        d = ask('setpad', location(a[2]), num, pad_value(f, a[4]))
        print(f, d[2] - 64 if dict((n, s) for n, _, s in PADF)[f] else d[2])
    elif verb == 'get' and a[1] == 'globals':
        for i, (k, v) in enumerate(decode_globals(ask('getglob')).items()):
            print('%-14s %s' % (k, show_global(i, v)))
    elif verb == 'set' and a[1] in SETTINGS:
        # 0.11: set window easy|normal|tight (0.16: gentle), set pulse|accent|dropout on|off
        print(a[1], u.setting(a[1], a[2]))
    elif verb == 'set' and a[1] == 'global':
        i, v = global_value(a[2], a[3])
        d = ask('setglob', i, *u14(v))
        print(a[2], show_global(i - 1, get14(d, 1)))
    elif verb in ('backup', 'restore') and len(a) == 2:
        # 1.0RC3: the current kit's pad settings as JSON (spadkit.py)
        import spadkit
        spadkit.main(u, verb, a[1], dry=args.dry_run)
    elif verb == 'drive':
        import spaddrive
        spaddrive.main(u, a[1:], spaddrive.Host(args.port), go=args.go, replace=args.replace, rate=args.rate)
    elif verb == 'save' and a[1] == 'globals':
        ask('save', 1); print('globals saved (the stock Save Global Settings)')
    elif verb == 'metrics':
        if len(a) > 1 and a[1] == 'reset':
            ask('mreset'); print('metrics reset')
            return
        m = decode_metrics(ask('metrics', many=True))
        print(' '.join('%s=%s' % (k, v) for k, v in m.items() if k != 'locations'))
        print('%-10s %6s %7s %4s %7s %7s %9s' % ('location', 'hits', 'vel avg', 'max', 'in', 'out', '|ms| avg'))
        for x in m['locations']:
            if x['hits']:
                timed = x['in_time'] + x['out_of_time']
                print('%-10s %6d %7.1f %4d %7d %7d %9s' % (LOCS[x['loc'] - 1], x['hits'], x['vel_sum'] / x['hits'],
                      x['vel_max'], x['in_time'], x['out_of_time'], '%.1f' % (x['abs_surplus_ms'] / timed) if timed else '-'))
    elif verb == 'watch':
        watch(port)
    elif verb == 'send':
        for m in u.tr.transact(bytes(int(x, 16) for x in a[1:]), None, None, wait):
            print(tohex(m))
    else:
        sys.exit('unknown command; see --help')


def watch(port):
    """Print events and hits as they come (amidi -d until Ctrl-C)."""
    p = subprocess.Popen(['amidi', '-p', port, '-d'], stdout=subprocess.PIPE, text=True)
    t0, sp = time.time(), Splitter()
    try:
        for line in p.stdout:
            for m in sp.feed(line):
                x = parse(m)
                if not x:
                    continue
                t = '%8.3f' % (time.time() - t0)
                if x[0] == 'e':
                    print(t, 'event', EVENT.get(x[1], x[1]), train_event(x[2]) if x[1] == 10 else x[2], flush=True)
                elif x[0] == 'h':
                    h = x[1]
                    extra = ' %s %+d ms%s' % (count_name(h['count']), h['surplus_ms'], ' OUT' if h['out_of_time'] else '') if h['counted'] else ''
                    print(t, 'hit', LOCS[h['loc'] - 1], h['vel'], h['layer'] + extra, flush=True)
                elif x[0] == 'r':
                    print(t, 'reply', CMDNAME.get(x[1], x[1]), STATUS.get(x[2], x[2]), list(x[3]), flush=True)
    except KeyboardInterrupt:
        p.terminate()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('-p', '--port', help='amidi port (default: the "SamplePad Pro" one)')
    ap.add_argument('-t', '--wait', type=float, default=1.0, help='seconds to wait for replies (default 1)')
    ap.add_argument('--via', choices=('amidi', 'raw'), help='amidi (one call a command; the default) or raw (the '
                    'ALSA device held open; the default for test, which needs it to play in time, backup and restore)')
    ap.add_argument('--ms', type=int, default=0, help='keys: release after N ms (default: held until keys none)')
    ap.add_argument('--out', help='screen: write a PNG (or a PBM if the name ends in .pbm)')
    ap.add_argument('--text', action='store_true', help='screen: print it as # and . (the default without --out)')
    ap.add_argument('--half', action='store_true', help='screen: the text at half size (120 x 60)')
    ap.add_argument('--shots', help='test: the folder for screenshots (default: shots/SCENARIO)')
    ap.add_argument('--dry-run', action='store_true', help='restore: print the changes, write nothing')
    ap.add_argument('--go', action='store_true', help='drive: do it (without it only the plan is printed)')
    ap.add_argument('--replace', action='store_true', help='drive put: overwrite files that differ')
    ap.add_argument('--rate', type=int, help='drive: the KB/s to count with (default 50)')
    ap.add_argument('words', nargs='+')
    args = ap.parse_args()
    if args.words[0] == 'test' and args.words[1:2] in ([], ['list']):
        import spadtest
        sys.exit(spadtest.main(None, []))
    try:
        run(args, args.port or find_port(), args.wait)
    except (SpadError, ValueError) as e:
        sys.exit(str(e))


if __name__ == '__main__':
    main()
