"""spadweb: a web companion for the SamplePad Pro (HomeLab Forge firmware 0.17), for a tablet on a stand at the kit.

    python3 spadweb.py [--bind 0.0.0.0] [--port 8765] [-p hw:C,D] [--lessons DIR] [--log FILE]
    python3 spadweb.py --coach [--say CMD | --piper CMD --voice MODEL ...] [--coach-log FILE]
    python3 spadweb.py --cert FILE --key FILE      (HTTPS: the service worker and offline start need it)
    python3 spadweb.py --source seq:NAME           (the unit over the network: an rtpmidid port, say)

A browser on a tablet has no MIDI (Safari on iPad has no Web MIDI), so this program holds the unit's MIDI port (the
ALSA rawmidi device, as `spadctl.py test` and `spadcoach.py` do) and serves the page in web/ to the tablet over the
LAN. The page gets the unit's hits, events and training state as Server-Sent Events (GET /events) and sends commands
as POST /api/... requests, each one a spadctl command the firmware already has: start or stop a lesson, the NOTES
value, the timing window, the metronome and its tempo, full level (S+), the kit. Only one program can hold the port,
so with --coach the practice coach (spadcoach.py, gentle) runs inside this process and its tips also go to the page.

The unit can leave USB at any time (a card swap, switched off): the page is told "unit offline", the port is waited
for and opened again, and what was switched on (the hit stream, events) is switched on again. Practice runs are kept
as JSON lines in --log (default: spadweb-log.jsonl beside the program's working directory) and shown on the page,
with their last bars as played; the jam coach's grooves, ideas and tips are kept there too, as the page's feed, and
any recording can be replayed on the page and on the unit (spadtake.py).

A DAW gets the unit's MIDI (SysEx left out) on the sequencer port "SamplePad Forge", since the unit's own port is
held here; and with --source the unit can be reached over the network instead of USB (spadseq.py).

There is no login: anyone on the network who can reach the port can start lessons and change the tempo. Bind to the
LAN only (docs/web.md). Python 3 standard library only.
"""
import argparse, json, math, os, queue, re, ssl, subprocess, sys, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlsplit
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import spadctl as C
import spadjam as J
import spadinsight as I
import spadtake as T
import spaddemo as D
import spadseq as Q

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

# --- lessons (docs/lessons.md) -------------------------------------------------------------------------------------------

ROLE_ORDER = ['CR', 'RD', 'HH', 'T1', 'T2', 'SN', 'FT', 'KK', 'KP', 'E1A', 'E1B', 'E2']   # the grid's lanes, top down
ROLE_NAMES = {'CR': 'Crash', 'RD': 'Ride', 'HH': 'Hi-hat', 'T1': 'Tom 1', 'T2': 'Tom 2', 'SN': 'Snare',
              'FT': 'Floor tom', 'KK': 'Kick', 'KP': 'Kick pedal', 'E1A': 'Ext 1A', 'E1B': 'Ext 1B', 'E2': 'Ext 2'}
CELLS = set('-.gxX')
HH_CELLS = set('cChHoO')
KINDS = {'guided': 0, 'wait': 1, 'grad': 2, 'free': 3}          # train start N [kind] (0.9A)
NOTES_VALUES = {'as_written': 'AS WRITTEN', '1/4': '1/4', '1/8': '1/8', '1/16': '1/16'}
NOTES_STEPS = {'1/4': 1, '1/8': 2, '1/16': 4}                    # steps a beat
WINDOW_VALUES = ('gentle', 'easy', 'normal', 'tight')
# where a hit lands: location (spadctl.LOCS, 1-based) -> the lesson role it plays (the trainer's matching, 0.9)
LOC_ROLE = {1: 'CR', 2: 'RD', 3: 'T1', 4: 'T2', 5: 'FT', 6: 'KK', 7: 'SN', 9: 'E1A', 10: 'E1B', 11: 'E2', 12: 'KP',
            13: 'HH', 14: 'HH', 15: 'HH'}


def parse_lesson(text, fname='?'):
    """A lesson file -> {'file', 'name', 'bpm_start', 'bpm_goal', 'beats', 'grid', 'rows': {ROLE: cells}, 'steps',
    'bars', 'error'}. The rules are the firmware's (docs/lessons.md); 'error' is None for a good file."""
    L = {'file': fname, 'name': os.path.splitext(os.path.basename(fname))[0].upper(), 'bpm_start': 60, 'bpm_goal': 60,
         'beats': 4, 'grid': 16, 'rows': {}, 'steps': 0, 'bars': 0, 'error': None}
    goal = None
    def bad(msg, n):
        L['error'] = '%s (line %d)' % (msg, n) if n else msg
        return L
    for n, line in enumerate(text.replace('\r\n', '\n').replace('\r', '\n').split('\n'), 1):
        s = line.lstrip(' \t').rstrip()
        if not s or s.startswith('#'):
            continue
        m = re.match(r'([A-Za-z0-9]+)\s*:(.*)$', s)
        if m and '=' not in m.group(1):
            role = m.group(1).upper()
            if role not in ROLE_NAMES:
                return bad('unknown name %s' % role, n)
            cells = ''.join(c for c in m.group(2) if c not in ' \t|')
            for c in cells:
                if c not in CELLS and not (role == 'HH' and c in HH_CELLS):
                    return bad('bad cell %r' % c, n)
            L['rows'][role] = L['rows'].get(role, '') + cells
            continue
        s = re.sub(r'\s*=\s*', '=', s)
        name = None
        if re.search(r'(^|\s)NAME=', s, re.I):
            k = re.search(r'(^|\s)NAME=', s, re.I)
            name, s = s[k.end():], s[:k.start()]
        for tok in s.split():
            if '=' not in tok:
                return bad('syntax', n)
            k, v = tok.split('=', 1)
            k = k.upper()
            try:
                if k == 'BPM':
                    a, _, b = v.partition('-')
                    L['bpm_start'] = int(a)
                    goal = int(b) if b else None
                elif k == 'SIG':
                    a, _, b = v.partition('/')
                    if b != '4':
                        return bad('bad value SIG', n)
                    L['beats'] = int(a)
                elif k == 'GRID':
                    L['grid'] = int(v)
                else:
                    return bad('unknown name %s' % k, n)
            except ValueError:
                return bad('bad value %s' % k, n)
        if name is not None:
            L['name'] = name[:15].rstrip()
    L['bpm_goal'] = goal if goal is not None else L['bpm_start']
    if not (30 <= L['bpm_start'] <= 280 and L['bpm_start'] <= L['bpm_goal'] <= 280):
        return bad('bad value BPM', 0)
    if not 1 <= L['beats'] <= 9 or not 1 <= L['grid'] <= 32 or L['grid'] % L['beats']:
        return bad('bad value SIG or GRID', 0)
    if not L['rows']:
        return bad('no rows', 0)
    lens = {len(r) for r in L['rows'].values()}
    if len(lens) != 1 or not lens.pop() or len(next(iter(L['rows'].values()))) % L['grid']:
        return bad('rows differ', 0)
    L['steps'] = len(next(iter(L['rows'].values())))
    L['bars'] = L['steps'] // L['grid']
    if L['steps'] > 128 or L['bars'] > 4:
        return bad('too long', 0)
    return L


def load_lessons(d):
    """The lessons in a folder as the unit lists them: the .TXT files (no sub-folders), sorted by name, up to 24."""
    out = []
    names = sorted(f for f in os.listdir(d) if f.upper().endswith('.TXT') and os.path.isfile(os.path.join(d, f))) \
        if d and os.path.isdir(d) else []
    for i, fn in enumerate(names[:24], 1):
        try:
            with open(os.path.join(d, fn), encoding='ascii', errors='replace') as f:
                L = parse_lesson(f.read(4095), fn)
        except OSError as e:
            L = {'file': fn, 'name': fn, 'rows': {}, 'error': 'read failed: %s' % e.strerror}
        L['number'] = i
        out.append(L)
    return out


def expand(L, notes='as_written'):
    """How the unit plays a lesson with a NOTES value (0.17): {'steps_per_bar', 'bars', 'total'}. A pattern of N steps
    takes N steps of the note value and repeats until it ends on a bar line."""
    n, beats = L['steps'], L['beats']
    if notes not in NOTES_STEPS:
        return {'steps_per_bar': L['grid'], 'bars': L['bars'], 'total': n}
    spb = beats * NOTES_STEPS[notes]
    total = n * spb // math.gcd(n, spb)
    return {'steps_per_bar': spb, 'bars': total // spb, 'total': total}


# --- timing ---------------------------------------------------------------------------------------------------------------

def tolerance(bpm):
    """The 0.4A window: min(50 ms, 35 % of a 16th)."""
    bpm = max(30, bpm or 120)
    return min(50, (35 * 150 + bpm // 2) // bpm)


def window_ms(window, bpm, step_ms=None):
    """The trainer's timing window in ms for a WINDOW setting (docs/lessons.md, Scoring), never over half a step."""
    w = (window or 'GENTLE').upper()
    easy = max(40.0, (420 - 2 * (bpm or 60)) / 3.0)
    ms = {'GENTLE': max(80.0, 2 * easy), 'EASY': easy, 'NORMAL': float(tolerance(bpm)),
          'TIGHT': tolerance(bpm) / 2.0}.get(w, easy)
    return min(ms, step_ms / 2.0) if step_ms else ms


def verdict(off_ms, w, close=None):
    """A calm word for how far a hit was off: 'on' the click (within close), 'near' (inside the trainer's window, so it
    counts) or 'loose'."""
    a = abs(off_ms)
    return 'on' if a <= (w if close is None else close) else 'near' if a <= w else 'loose'


def good_bar(d, window):
    """A bar passes as graduation counts it (0.16): 90 % on time and at most 10 % wrong, in GENTLE 70 % and 20 %."""
    if not d or not d.get('expected'):
        return False
    on, wrong = (0.7, 0.2) if (window or '').upper() == 'GENTLE' else (0.9, 0.1)
    return d['on_time'] >= on * d['expected'] and d['wrong'] <= wrong * d['expected']


class BarClock:
    """Where the metronome's bars fall, in the transport's seconds: from counted hits (a hit at t with count c and
    surplus s sits on the grid point t - s, c 16ths after its bar's start), or roughly from the trainer's step."""

    def __init__(self, tempo=60, beats=4):
        self.tempo, self.beats, self.anchor, self.exact = tempo, beats, None, False

    @property
    def bar_s(self): return self.beats * 60.0 / self.tempo

    def index(self, t):
        if self.anchor is None:
            return None
        return self.anchor[1] + math.floor((t - self.anchor[0]) / self.bar_s + 1e-9)

    def start(self, k): return self.anchor[0] + (k - self.anchor[1]) * self.bar_s

    def hit(self, h, t):
        """A counted hit -> its bar index (the anchor moves to it)."""
        grid = t - h['surplus_ms'] / 1000.0
        start = grid - h['count'] * self.bar_s / (4 * self.beats)
        k = 0 if self.anchor is None else self.anchor[1] + round((start - self.anchor[0]) / self.bar_s)
        self.anchor, self.exact = (start, k), True
        return k

    def rough(self, start):
        """A bar start from the trainer's step (accurate to a poll): taken only with no hit to go by."""
        if self.anchor is None or not self.exact:
            k = 0 if self.anchor is None else self.anchor[1] + round((start - self.anchor[0]) / self.bar_s)
            self.anchor = (start, k)
            return True
        return False

    def retime(self, t, tempo=None, beats=None):
        k = self.index(t)
        start = self.start(k) if k is not None else None
        self.tempo, self.beats = tempo or self.tempo, beats or self.beats
        if k is not None:
            self.anchor = (start, k)

    def reset(self): self.anchor, self.exact = None, False


# --- the page's events ------------------------------------------------------------------------------------------------------

class Hub:
    """Server-Sent Events to every page: publish() queues an event for each listener; the latest of each kept kind
    is what a new page gets first."""
    KEEP = ('status', 'state', 'train', 'clock', 'kits', 'unit_lessons', 'tip', 'run', 'coach', 'jam', 'settings')

    def __init__(self):
        self.lock, self.subs, self.last = threading.Lock(), [], {}

    def publish(self, kind, data):
        ev = dict(data, type=kind, ts=int(time.time() * 1000))
        with self.lock:
            if kind in self.KEEP:
                self.last[kind] = ev
            for q in list(self.subs):
                try:
                    q.put_nowait(ev)
                except queue.Full:            # a page that stopped reading: drop it, it reconnects
                    self.subs.remove(q)
        return ev

    def subscribe(self):
        q = queue.Queue(maxsize=2000)
        with self.lock:
            for k in self.KEEP:
                if k in self.last:
                    q.put_nowait(self.last[k])
            self.subs.append(q)
        return q

    def unsubscribe(self, q):
        with self.lock:
            if q in self.subs:
                self.subs.remove(q)

    def snapshot(self):
        with self.lock:
            return dict(self.last)

    def close(self):
        with self.lock:
            for q in self.subs:
                try:
                    q.put_nowait(None)
                except queue.Full:
                    pass
            self.subs = []


# --- the unit ----------------------------------------------------------------------------------------------------------------

class Offline(Exception):
    pass


def scan_port():
    """The "SamplePad Pro" port in `amidi -l`, or None (unplugged, off, or no amidi)."""
    try:
        out = subprocess.run(['amidi', '-l'], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    for line in out.splitlines():
        if 'SamplePad Pro' in line:
            for tok in line.split():
                if tok.startswith('hw:'):
                    return tok
    return None


def port_opener(port=None, source='auto', match='SamplePad', scan_seq=None, on_bytes=None):
    """-> open(): the unit's transport, looked for at each call, or None while there is none: its rawmidi device
    (given, or found in amidi -l), else (source auto or seq:NAME) a sequencer port by name (spadseq.make_opener)."""
    return Q.make_opener(source, match, raw_port=port, scan_raw=scan_port, scan_seq=scan_seq, on_bytes=on_bytes)


# The unit's training settings that it forgets when it is switched off, as it has them at power-on (0.17). All are
# globals in its RAM (set global 18..22): putting them back writes nothing to the card or the flash.
POWER_ON = {'window': 'GENTLE', 'notes': 'AS WRITTEN', 'pulse': 0, 'accent': 0, 'dropout': 0}
SETTING_VALUES = {'window': tuple(w.upper() for w in WINDOW_VALUES), 'notes': tuple(NOTES_VALUES.values()),
                  'pulse': (0, 1), 'accent': (0, 1), 'dropout': (0, 1)}


class Link:
    """Holds the unit: opens it, switches the hit stream and events on, reads what comes, polls the trainer, runs
    the coach if there is one, and tells the hub. step() is one pass (the tests call it); run() loops in a thread."""
    TRAIN_EVERY, BEAT_EVERY, RETRY_EVERY = 0.2, 2.0, 2.0

    def __init__(self, hub, opener, log=None, coach=None, out=print, lessons=(), jam=None, speak=None, bridge=None):
        self.hub, self.opener, self.log, self.coach, self.out = hub, opener, log, coach, out
        self.bridge = bridge                            # the DAW port (spadseq.Bridge), or None
        self.lessons = list(lessons)
        self.jam = jam if jam is not None else J.Jam(self.lessons)
        self.speak, self.voice, self.often = speak, True, 'calm'
        self.pad_notes, self.hear_until = {}, 0.0
        self.demo_q, self.demo_gen = [], 0                 # demo hits due: [(t, hit)], sorted
        self.state = {}
        self.lock = threading.RLock()             # every exchange with the unit, from here and from the page
        self.tr = self.u = self.session = None
        self.alive, self.online, self.said_waiting = True, False, False
        self.next_try = 0.0
        self.run_rec = None
        self.good_total = 0
        self.feed = T.Feed(log, hub.publish, out)       # the jam feed, kept in --log
        self.run_bars, self.struck = {}, {}
        self.take_bars, self.run_geom = {}, None        # the bars of the run being played, for its replay
        self.last_phrase, self.last_idea, self.jam_bars = None, None, 0
        self.resume_on, self.from_page = True, False    # go on at the remembered tempo; the run was started by the page
        self.chosen, self.chosen_at, self.put_back_tries = dict(POWER_ON), 0.0, 0
        self.load_settings()

    # --- time: the transport's clock, published as wall-clock ms
    def now(self): return self.tr.now() if self.tr else time.monotonic()
    def ms(self, t): return int(round((t + self.base) * 1000))

    # --- connecting
    def status(self, online, why=''):
        self.online = online
        self.hub.publish('status', {'online': online, 'why': why, 'version': getattr(self, 'version', None),
                                    'via': getattr(self.tr, 'via', None) if online else None,
                                    'daw': bool(self.bridge)})

    def connect(self):
        """Try to open the unit once. -> True when it is ready."""
        try:
            tr = self.opener()
        except (C.SpadError, OSError) as e:
            tr = None
            why = str(e)
        else:
            why = 'waiting for the unit on USB'
        if tr is None:
            if not self.said_waiting:
                self.out('spadweb: %s' % why)
                self.said_waiting = True
            self.status(False, why)
            return False
        with self.lock:
            self.tr, self.u = tr, C.Unit(tr, wait=1.0)
            self.base = time.time() - tr.now()
            self.restore, self.cursor, self.misses = [], len(tr.inbox), 0
            try:
                v = self.u.version()
                self.version = '%s' % v['name']
                for verb in ('stream', 'events'):
                    was = self.u.onoff(verb)
                    if not was:
                        self.u.onoff(verb, 1)
                        self.restore.append((verb, was))
                st = self.read_state()
                self.clock = BarClock(st['tempo'] or 60, st['beats'] if 1 <= st['beats'] <= 9 else 4)
                self.train = None
                self.prev_train = None
                self.lbar = None
                self.last_step = None
                self.read_train()
                self.put_back_tries = 0
                self.sync_settings()
                self.read_kits()
                self.read_pad_notes()
                if self.train and self.train['mode'] == 'off':
                    self.read_unit_lessons()
                if self.coach:
                    self.coach.attach(self)
            except (C.SpadError, OSError) as e:
                self.out('spadweb: the unit did not answer (%s)' % e)
                self.drop('the unit did not answer')
                return False
            self.cursor = len(tr.inbox)
            self.t_train = self.t_beat = self.now()
        self.said_waiting = False
        if self.bridge:
            self.bridge.set_unit(tr.send)
        self.out('spadweb: unit online (%s%s)' % (self.version, {'usb': ', on USB', 'network': ', over the network'}.get(
            getattr(tr, 'via', None), '')))
        self.status(True)
        self.publish_settings()
        return True

    def drop(self, why):
        """The unit is gone (or will not answer): close the port, finish the run, tell the page."""
        with self.lock:
            if self.coach:
                self.coach.detach()
            if self.tr:
                if self.online:
                    for verb, was in reversed(self.restore):
                        try:
                            self.u.onoff(verb, was)
                        except (C.SpadError, OSError):
                            break
                try:
                    self.tr.close()
                except OSError:
                    pass
            self.tr = self.u = None
        if self.bridge:
            self.bridge.set_unit(None)
        self.end_run()
        if self.online or not self.said_waiting:
            self.out('spadweb: unit offline (%s)' % why)
            self.said_waiting = True
        self.status(False, why)
        self.hub.publish('train', {'mode': 'off', 'offline': True})

    def close(self):
        self.alive = False
        if self.tr:
            self.drop('stopped')

    # --- reading the unit
    def read_state(self):
        st = self.u.state()
        g = C.decode_globals(self.u.ask('getglob'))
        notes = g.get('notes', 0)
        self.state = {'kit': st['kit'], 'kit_name': st['kit_name'], 'metro': st['metro'], 'tempo': st['tempo'],
                      'beats': st['beats'], 'boost': st['boost'], 'window': st.get('window', 'GENTLE'),
                      'notes': C.NOTES[notes] if notes < len(C.NOTES) else notes, 'card': st['card'],
                      'loading': st['loading'], 'lock': st['lock'], 'pulse': st.get('pulse', 0),
                      'accent': st.get('accent', 0), 'dropout': st.get('dropout', 0),
                      'rx_channel': g.get('rx_channel', 16)}
        self.booted = time.time() - st['uptime_s']
        if not isinstance(self.state['window'], str):
            self.state['window'] = 'GENTLE'
        self.jam.set_metro(self.state['metro'], self.state['tempo'], self.state['beats'])
        self.publish_state()
        if getattr(self, 'roles_kit', None) is not None and st['kit'] != self.roles_kit:
            self.read_pad_notes()                          # a new kit: its layout may differ
        if getattr(self, 'train', None):
            self.sync_settings()
        return st

    # --- the settings the unit forgets when it is switched off, kept as {"type": "settings"} lines in --log
    def load_settings(self):
        for rec in T.read_log(self.log):
            v = rec.get('values')
            if rec.get('type') != 'settings' or not isinstance(v, dict):
                continue
            self.chosen.update({k: v[k] for k in POWER_ON if v.get(k) in SETTING_VALUES[k]})
            self.chosen_at = rec['at'] if isinstance(rec.get('at'), (int, float)) else 0.0
            self.resume_on = v.get('resume') is not False

    def save_settings(self):
        self.feed.write({'type': 'settings', 'ts': int(time.time() * 1000), 'at': round(self.chosen_at, 1),
                         'values': dict(self.chosen, resume=self.resume_on)})

    def sync_settings(self):
        """The training settings as the unit has them, against the ones last chosen. Switched on since they were chosen:
        each that is at its power-on value is put back (not during a run); one the player has changed since is theirs.
        Otherwise whatever the unit has is what the player chose, on the page or with the unit's own keys."""
        now = {k: self.state[k] for k in POWER_ON if self.state.get(k) in SETTING_VALUES[k]}
        fresh = self.booted > self.chosen_at + 2             # the unit counts whole seconds
        back = {k: self.chosen[k] for k, v in now.items() if fresh and v == POWER_ON[k] and self.chosen[k] != v}
        if back:
            if self.train and self.train['mode'] == 'run' or self.put_back_tries >= 3:
                return
            self.put_back_tries += 1
            for k, v in back.items():
                try:
                    self.u.setting(k, v if isinstance(v, str) else ('on' if v else 'off'))
                except C.SpadError as e:
                    self.out('spadweb: could not put %s back (%s)' % (k, e))
                    return                                   # tried again at the next read
                self.state[k] = now[k] = v
            self.out('spadweb: settings put back: %s' % ', '.join('%s %s' % x for x in back.items()))
            self.publish_state()
        if back or any(self.chosen[k] != v for k, v in now.items()):
            self.chosen.update(now)
            self.chosen_at = time.time()
            self.save_settings()

    def read_pad_notes(self):
        """The MIDI note of every location in the kit (the home screen's NOTE field). Each location's role follows
        from its note (spadjam.NOTE_ROLE), so a layout change needs only the kit; "Hear it" plays each role on the
        first location that has it, pads first."""
        self.pad_notes, self.loc_role = {}, {}
        for loc in (15, 1, 2, 3, 4, 5, 6, 7, 8, 12, 13, 14, 9, 10, 11, 17):   # the closed hat first for HH
            try:
                note = C.decode_pad(self.u.ask('getpad', loc))['note']
            except C.SpadError:
                continue
            role = J.NOTE_ROLE.get(note)
            if role is None:
                continue
            self.loc_role[loc] = role
            self.pad_notes.setdefault(role, note)
        self.roles_kit = self.state.get('kit')

    def publish_settings(self):
        c = self.coach
        self.hub.publish('settings', {'voice': self.voice, 'often': self.often, 'speech': bool(self.speak),
                                      'coach': bool(c), 'ai': bool(self.jam.ai and self.jam.ai_on),
                                      'ai_available': bool(self.jam.ai), 'resume': self.resume_on})

    def say(self, text, by='jam'):
        """A tip for the page and, with a speaker and the voice on, for the headphones."""
        self.hub.publish('tip', {'text': text, 'by': by})
        if self.speak and self.voice:
            self.speak(text)

    def publish_state(self):
        if getattr(self, 'state_sent', None) != self.state:
            self.state_sent = dict(self.state)
            self.hub.publish('state', self.state)

    def read_kits(self):
        kits, start = [], 1
        while start <= 99:
            rs = self.u.ask('kits', start, 16, many=True)
            total, _, n = rs[0][1][:3]
            kits += [{'number': d[0], 'card': d[1], 'name': C.name(d[2:])} for _, d in rs[1:]]
            start += n
            if n == 0 or start > total:
                break
        self.hub.publish('kits', {'kits': kits})

    def read_unit_lessons(self):
        rs = self.u.ask('tlist', many=True)
        n, err = rs[0][1][:2]
        items = [{'number': d[0], 'bad': d[1], 'name': C.name(d[2:])} for _, d in rs[1:]]
        self.hub.publish('unit_lessons', {'lessons': items, 'error': C.TERRORS[err] if err < len(C.TERRORS) else err})

    def lesson_file(self, t):
        """The lesson file the run is on: the same position in --lessons, if its name matches; else by name."""
        name = (t.get('name') or '').upper().strip()
        n = t.get('lesson') or 0
        if 0 < n <= len(self.lessons) and self.lessons[n - 1].get('name', '').upper() == name:
            return n
        for L in self.lessons:
            if L.get('name', '').upper() == name:
                return L['number']
        return n if 0 < n <= len(self.lessons) else None

    def read_train(self):
        t = self.u.train()
        now = self.now()
        t['file'] = self.lesson_file(t)
        prev, self.train = self.train, t
        run = t['mode'] == 'run'
        page, self.from_page = self.from_page, False
        if run and prev and prev['mode'] == 'run' and (t['lesson'] != prev['lesson'] or t['total_bars_done'] < prev['total_bars_done']):
            prev = self.prev_train = None                     # another run began between two reads
        if run and (not prev or prev['mode'] != 'run'):
            self.prev_train = None
            if not page:
                self.read_state()                             # NOTES may have been set on the unit just before
                self.resume(t)
            self.start_run(t)
        elif not run and prev and prev['mode'] == 'run':
            self.end_run()
        if run:
            if t['tempo'] and t['tempo'] != self.clock.tempo:    # a run starts at its lesson's tempo
                self.bar_retimed(now, t)
                self.clock.retime(now, tempo=t['tempo'])
                self.clock_last = None
            self.track_step(t, now)
            if self.prev_train and self.prev_train['mode'] == 'run':
                self.bar_done(self.prev_train, t)
            self.prev_train = t
            r = self.run_rec
            if r and t['kind'] != 'wait' and not t['total_bars_done'] and t['step'] is None:
                r['bpm_start'] = r['bpm_top'] = self.run_geom['bpm'] = t['tempo']   # the count-in: not begun yet
            if r:
                r['bpm_top'] = max(r['bpm_top'], t['tempo'])
        else:
            self.prev_train = None
            self.lbar = None
        pub = {k: v for k, v in t.items()}
        pub['window_ms'] = round(window_ms(self.state['window'], t['tempo'] or self.state['tempo'],
                                           self.step_s(t) * 1000 if t['steps_per_bar'] else None))
        if getattr(self, 'train_sent', None) != pub:
            self.train_sent = pub
            self.hub.publish('train', pub)
        return t

    def resume(self, t):
        """A run started with the unit's own keys goes on at the remembered tempo: sent once, while the count-in lasts
        and the tempo is still the lesson's start (so a tempo the player set is left alone). In the count-in no bar is
        scored, in any kind of run, and Graduation steps from whatever the tempo is (docs/firmware.md, 0.9A, 0.11)."""
        L = next((x for x in self.lessons if x['number'] == t.get('file')), None)
        if not self.resume_on or not L or t['step'] is not None or t['total_bars_done'] or t['tempo'] != t['bpm_start']:
            return
        m = lesson_memory(T.read_log(self.log), [L], time.strftime('%Y-%m-%d'))['lessons']
        bpm = m[0]['by_notes'].get(notes_key(self.state['notes'])) if m else None
        if not bpm or not t['bpm_start'] < bpm <= max(t['bpm_start'], t['bpm_goal']):
            return
        try:
            t['tempo'] = self.state['tempo'] = self.u.tempo(bpm)
        except C.SpadError as e:
            self.out('spadweb: the tempo was not taken (%s)' % e)
            return
        self.hub.publish('news', {'key': 'resume', 'text': 'Going on at %d BPM' % bpm, 'bpm': bpm, 'start': t['bpm_start']})

    def step_s(self, t=None):
        t = t or self.train
        spb = (t or {}).get('steps_per_bar') or 4
        return self.clock.bar_s / spb

    def track_step(self, t, now):
        """The trainer's step, read now: which lesson bar the metronome's bar is, and (no hits yet) where bars fall."""
        spb, s, bars = t['steps_per_bar'], t['step'], max(1, t['bars'])
        if t['beats'] and t['beats'] != self.clock.beats:
            self.clock.retime(now, beats=t['beats'])
        if s is None or not spb or t['kind'] == 'wait':
            self.last_step = None
            return
        changed = False
        if self.last_step and self.last_step[1] != s:
            edge = (self.last_step[0] + now) / 2                 # the step began between the two reads
            changed = self.clock.rough(edge - (s % spb) * self.clock.bar_s / spb)
        self.last_step = (now, s)
        k = self.clock.index(now)
        if k is None:
            return
        pos = (now - self.clock.start(k)) / self.clock.bar_s * spb  # where in the bar, by the clock
        mid = spb < 4 or 0 < s % spb < spb - 1
        if mid and abs(pos - (s % spb + 0.5)) < spb / 2:
            lb = (s // spb) % bars
            new = (k, lb)
            if self.lbar is None or (self.lbar[1] + k - self.lbar[0]) % bars != lb:
                self.lbar = new
                changed = True
        if changed:
            self.publish_clock()

    def publish_clock(self):
        if self.clock.anchor is None or not self.train or self.lbar is None:
            return
        k0, lb0 = self.lbar
        self.hub.publish('clock', {'bar_start': self.ms(self.clock.start(k0)), 'bar_ms': round(self.clock.bar_s * 1000, 3),
                                   'beats': self.clock.beats, 'steps_per_bar': self.train['steps_per_bar'],
                                   'bars': self.train['bars'], 'lesson_bar': lb0, 'exact': self.clock.exact})

    def lesson_bar(self, k):
        if self.lbar is None or not self.train:
            return None
        return (self.lbar[1] + k - self.lbar[0]) % max(1, self.train['bars'])

    def bar_done(self, before, after):
        """The trainer finished one or more bars between two reads: one 'bar' event with that bar's counts."""
        n = after['total_bars_done'] - before['total_bars_done']
        if n <= 0:
            return
        d = {k: after['total_' + k] - before['total_' + k] for k in ('on_time', 'early', 'late', 'wrong', 'expected')}
        if min(d.values()) < 0:
            return
        good = good_bar(d, self.state['window'])
        r = self.run_rec
        if r:
            r['bars'] += n
            r['good_bars'] += good
            r['streak'] = r['streak'] + 1 if good else 0
            r['best_streak'] = max(r['best_streak'], r['streak'])
            for k in ('on_time', 'expected'):
                r[k] += d[k]
            played = n if d['on_time'] + d['early'] + d['late'] + d['wrong'] else 0
            r['played_bars'] += played
            segs, bpm = r['tempos'], before['tempo']          # the bar's own tempo: Graduation steps at its end
            if not segs or segs[-1][0] != bpm:
                segs.append([bpm, 0, 0, 0])
                self.seg_streak = 0
            self.seg_streak = self.seg_streak + 1 if good else 0
            s = segs[-1]
            segs[-1] = [bpm, s[1] + played, s[2] + good, max(s[3], self.seg_streak)]
        self.good_total += good
        self.hub.publish('bar', dict(d, good=good, bars=after['total_bars_done'], tempo=after['tempo'],
                                     good_bars=r['good_bars'] if r else int(good), streak=r['streak'] if r else 0,
                                     pass_streak=after.get('pass_streak', 0)))
        if r:
            self.publish_run()

    # --- a practice run: one record a run, kept in --log and sent to the page
    def start_run(self, t):
        self.end_run()
        self.jam.reset()
        now = time.time()
        self.run_rec = {'id': '%d-%d' % (int(now * 1000), t['lesson']), 'start': round(now, 3),
                        'day': time.strftime('%Y-%m-%d', time.localtime(now)), 'lesson': t['lesson'],
                        'file': t.get('file'), 'name': t['name'], 'kind': t['kind'], 'notes': self.state['notes'],
                        'window': self.state['window'], 'bpm_start': t['tempo'], 'bpm_top': t['tempo'],
                        'bars': 0, 'good_bars': 0, 'streak': 0, 'best_streak': 0, 'on_time': 0, 'expected': 0,
                        'seconds': 0, 'played_bars': 0, 'played_s': 0.0, 'tempos': []}
        self.heard_t = self.now()
        self.take_bars, self.run_bars, self.struck = {}, {}, {}
        self.run_geom = {'spb': t['steps_per_bar'], 'bars': max(1, t['bars'] or 1), 'beats': t['beats'] or 4,
                         'file': t.get('file'), 'kind': t['kind'], 'window': self.state['window'], 'bpm': t['tempo']}
        self.publish_run()

    def publish_run(self):
        r = self.run_rec
        self.hub.publish('run', {'active': bool(r), **({} if not r else {
            'name': r['name'], 'lesson': r['lesson'], 'bars': r['bars'], 'good_bars': r['good_bars'],
            'streak': r['streak'], 'best_streak': r['best_streak'], 'bpm_top': r['bpm_top'], 'start': r['start']})})

    def end_run(self):
        r, self.run_rec = self.run_rec, None
        if not r:
            return
        r['seconds'] = round(time.time() - r['start'])
        r['played_s'] = math.ceil(r['played_s'])
        r.pop('streak', None)
        r['stats'] = self.run_stats()
        take = self.run_take(r)
        if take:
            r['take'] = take
        if r['seconds'] >= 10 or r['bars']:
            if self.log:
                try:
                    with open(self.log, 'a') as f:
                        f.write(json.dumps(r, sort_keys=True) + '\n')
                except OSError as e:
                    self.out('spadweb: cannot write %s: %s' % (self.log, e.strerror))
            rec = {k: v for k, v in r.items() if k not in ('take', 'stats')}
            rec['replay'] = bool(take)
            self.hub.publish('run_end', {'record': rec, 'take': T.with_marks({'take': take})['take'] if take else None})
        self.publish_run()

    def bar_retimed(self, now, t):
        """Graduation steps the tempo on a bar's first click, and the next read sees it a moment later: the hits kept
        since then were laid out at the old tempo. Lay them out at the new one."""
        k, b = self.clock.index(now), None
        if k is not None and t['kind'] == 'grad' and self.run_geom:
            b = self.take_bars.get(k)
        if not b:
            return
        ms, spb = self.clock.beats * 60000.0 / t['tempo'], self.run_geom['spb']
        for x in b['hits']:
            x[0] = round(x[0] + round(x[0] * spb / b['ms']) * (ms - b['ms']) / spb, 1)
        b.update(ms=round(ms, 1), w=round(window_ms(self.state['window'], t['tempo'], ms / spb), 1))

    def run_stats(self):
        """All the run's played bars measured (spadinsight.measure), not only the ones its recording keeps."""
        bars, self.run_bars = self.run_bars, {}
        g = self.run_geom
        L = self.lessons[g['file'] - 1] if g and g['file'] and 0 < g['file'] <= len(self.lessons) else None
        if not bars or g['kind'] == 'wait' or not g['spb'] or not L or not L.get('rows'):
            return []
        return I.measure({'title': L['name'], 'beats': g['beats'], 'steps_per_bar': g['spb'], 'window': g['window'],
                          'rows': L['rows'], 'bars': [bars[k] for k in sorted(bars)]})

    def run_take(self, r):
        """The run's last bars as played, against its lesson (a take, see spadtake.py), or None."""
        tb, g = self.take_bars, self.run_geom
        self.take_bars, self.run_geom = {}, None
        if not tb or not g or g['kind'] == 'wait' or not g['spb']:
            return None
        L = self.lessons[g['file'] - 1] if g['file'] and 0 < g['file'] <= len(self.lessons) else None
        if not L or not L.get('rows'):
            return None
        ks = sorted(tb)
        if self.tr and self.clock.anchor is not None:       # a bar the run stopped in is not finished: leave it out
            while ks and self.clock.start(ks[-1]) + tb[ks[-1]]['ms'] / 1000.0 > self.now() + 0.05:
                ks.pop()
        if not ks:
            return None
        bars, prev = [], None
        first = min(k for k in ks if k >= ks[-1] - T.MAX_RUN_BARS + 1)   # start on a bar with hits: an empty bar copies the one before
        for k in range(first, ks[-1] + 1):
            b = tb.get(k)
            if b is None:                                   # a bar with no hits: every note in it missed
                b = dict(prev, hits=[], lb=(prev['lb'] + 1) % g['bars'])
            bars.append(b)
            prev = b
        return {'id': r['id'], 'kind': 'run', 'title': r['name'], 'lesson': r['lesson'], 'bpm': g['bpm'],
                'beats': g['beats'], 'steps_per_bar': g['spb'], 'window': g['window'], 'rows': dict(L['rows']),
                'notes': r['notes'], 'bars': bars}

    def find_take(self, id_):
        """A take by its id: a jam phrase in the feed, else a run in --log."""
        item = self.feed.find(id_)
        if item and item.get('take'):
            return item['take']
        for rec in reversed(T.read_log(self.log)):
            if rec.get('id') == id_ and not rec.get('type') and rec.get('take'):
                return rec['take']
        return None

    def jam_feed(self, res):
        """What a jam analysis found that the feed keeps: a groove (again every 8 bars, with a fresh take), a new
        idea, a suggestion."""
        g = res.get('groove')
        self.jam_bars += 1
        if g and res.get('repeats', 0) >= 2:
            key = (g['name'], json.dumps(g['rows'], sort_keys=True))
            if key != self.last_phrase or self.jam_bars >= J.TAKE_BARS:
                tk = self.jam.take(res)
                if tk:
                    self.last_phrase, self.jam_bars = key, 0
                    self.feed.add('phrase', name=g['name'], like_lesson=g.get('like_lesson'), bpm=res['bpm'],
                                  phrase=res['phrase'], steady=res['steady'], rows=g['rows'], take=tk)
        v = res.get('variation')
        if v:
            key = json.dumps(v['rows'], sort_keys=True)
            if key != self.last_idea:
                self.last_idea = key
                self.feed.add('idea', text=v['text'], rows=v['rows'], base=v['from'], by=v['by'], bpm=res['bpm'],
                              name=g['name'] if g else None)
        s = res.get('suggestion')
        if s:
            self.feed.add('tip', text=s['text'], tip=s['kind'], bpm=res['bpm'], name=g['name'] if g else None)

    # --- the stream
    def read_inbox(self):
        tr = self.tr
        times = getattr(tr, 'times', None)
        end = min(len(tr.inbox), len(times)) if times is not None else len(tr.inbox)
        msgs, ts = tr.inbox[self.cursor:end], (times[self.cursor:end] if times is not None else None)
        now = self.now()
        self.cursor = end
        for i, m in enumerate(msgs):
            p = C.parse(m)
            if not p:
                continue
            t = ts[i] if ts is not None else now
            if p[0] == 'h':
                self.on_hit(p[1], t)
            elif p[0] == 'e':
                self.on_event(p[1], p[2], t)
        self.trim()

    def trim(self):
        """Keep the transport's inbox short: what every reader has read goes."""
        tr = self.tr
        n = self.cursor
        if self.coach and self.coach.session:
            n = min(n, self.coach.session.cursor)
        if n < 4000:
            return
        cv = getattr(tr, 'cv', None)
        with cv if cv is not None else self.lock:
            del tr.inbox[:n]
            if getattr(tr, 'times', None) is not None:
                del tr.times[:n]
        self.cursor -= n
        if self.coach and self.coach.session:
            self.coach.session.cursor -= n

    def on_hit(self, h, t):
        role = getattr(self, 'loc_role', {}).get(h['loc']) or (LOC_ROLE.get(h['loc']) if not getattr(self, 'loc_role', None) else None)
        ev = {'loc': h['loc'], 'name': C.LOCS[h['loc'] - 1] if 0 < h['loc'] <= len(C.LOCS) else str(h['loc']),
              'role': role, 'vel': h['vel'], 'layer': h['layer'], 'counted': h['counted'],
              'out_of_time': h['out_of_time'], 'count': h['count'], 'count_name': C.count_name(h['count']),
              'surplus_ms': h['surplus_ms'], 't': self.ms(t)}
        if self.run_rec is not None and role and not h.get('demo'):
            self.run_rec['played_s'] += min(10.0, max(0.1, t - self.heard_t))   # a pause over 10 s is not playing
            self.heard_t = t
        tr = self.train
        if not (tr and tr['mode'] == 'run') and self.now() >= self.hear_until:
            self.jam.hit(t, h['loc'], h['vel'], h['counted'], h['count'], h['surplus_ms'], role=role and role[:2])
        if h['counted'] and h['loc'] not in (16,):
            k = self.clock.hit(h, t)
            if tr and tr['mode'] == 'run' and tr['steps_per_bar'] and tr['kind'] != 'wait':
                step_s = self.step_s()
                x = t - self.clock.start(k)
                j = int(round(x / step_s))
                off = (x - j * step_s) * 1000
                spb, bars = tr['steps_per_bar'], max(1, tr['bars'])
                if self.lbar is None:            # no step read yet: the trainer's step now says which bar this is
                    self.lbar = (k, ((tr['step'] or 0) // spb) % bars)
                lb = self.lesson_bar(k)
                w = window_ms(self.state['window'], self.clock.tempo, step_s * 1000)
                v = verdict(off, w, T.click_ms(w, self.clock.tempo, step_s * 1000))
                again = self.again(role, t, k * spb + j, step_s * 1000)
                ev.update({'step': ((lb * spb + j) % (spb * bars)), 'offset_ms': round(off, 1),
                           'window_ms': round(w), 'verdict': again or v})
                if self.run_rec is not None and role:
                    self.record(k, x, j, spb, w, role, h['vel'])
            if not getattr(self, 'clock_sent_exact', False) or self.clock_moved(k):
                self.publish_clock()
        self.hub.publish('hit', ev)

    def again(self, role, t, note, step_ms):
        """A stroke that follows another on the same pad: 'double' (a bounce of the stick), 'extra' (a second one on a
        note already played) or None. Neither takes the note's place, and the first one stays what it was."""
        last = self.struck.get(T.lane(role)) if role else None
        if last and 0 <= (t - last[0]) * 1000 <= T.double_ms(step_ms):
            return 'double'
        if last and last[1] == note:
            return 'extra'
        if role:
            self.struck[T.lane(role)] = (t, note)
        return None

    def record(self, k, x, j, spb, w, role, vel):
        """A hit of the run, kept by bar for the replay: ms from its bar's start (a hit on a bar's last half step
        belongs to the next bar, early)."""
        if j >= spb:
            k, x = k + 1, x - self.clock.bar_s
        b = self.take_bars.get(k)
        if b is None:
            lb = self.lesson_bar(k)
            b = self.take_bars[k] = self.run_bars[k] = {'ms': round(self.clock.bar_s * 1000, 1), 'lb': lb or 0, 'w': round(w, 1), 'hits': []}
            if len(self.take_bars) > T.MAX_RUN_BARS + 8:
                del self.take_bars[min(self.take_bars)]
        b['hits'].append([round(x * 1000, 1), role, vel])

    def clock_moved(self, k):
        """A hit's anchor more than 8 ms from the one the page has: send the clock again."""
        a = (self.clock.start(k), self.clock.bar_s)
        last = getattr(self, 'clock_last', None)
        self.clock_last = a
        self.clock_sent_exact = True
        if not last:
            return True
        drift = (a[0] - last[0]) % last[1]
        return min(drift, last[1] - drift) > 0.008 or abs(a[1] - last[1]) > 1e-6

    def on_event(self, field, value, t):
        name = C.EVENT.get(field)
        if name == 'tempo':
            old = self.state['tempo']
            self.state['tempo'] = value
            self.clock.retime(t, tempo=value)
            self.jam.set_metro(self.state['metro'], value, self.state['beats'])
            self.clock_last = None
            self.publish_clock()
            tr = self.train
            if tr and tr['mode'] == 'run' and tr['kind'] == 'grad' and value > (old or 0) \
                    and self.run_rec and self.run_rec['bars']:        # not the tempo a run is started at
                self.hub.publish('news', {'key': 'tempo_up', 'text': 'Tempo up to %d. Nice work.' % value, 'bpm': value})
        elif name == 'metro':
            self.state['metro'] = value
            if not value:
                self.clock.reset()
            self.jam.set_metro(value, self.state['tempo'], self.state['beats'])
        elif name == 'kit':
            self.state['kit'] = value
            self.t_beat = 0                                   # read the name at the next pass
        elif name == 'boost':
            self.state['boost'] = value
        elif name == 'lock':
            self.state['lock'] = value
        elif name == 'train':
            ev = C.train_event(value)
            if self.train and ev['goal'] and not self.train.get('goal'):
                self.hub.publish('news', {'key': 'goal', 'text': 'Goal tempo reached. Well done!'})
            if self.train:
                self.train['goal'] = ev['goal']
            self.t_train = 0                                  # read the trainer now
        self.publish_state()

    # --- one pass
    def step(self):
        """One pass: read the stream, poll as due, run the coach. Raises Offline when the unit has gone."""
        with self.lock:
            if not self.tr:
                raise Offline('no unit')
            reader = getattr(self.tr, 't', None)
            if reader is not None and not reader.is_alive():
                raise Offline('the MIDI port closed')
            try:
                self.read_inbox()
                self.feed_demo()
                now = self.now()
                running = self.train and self.train['mode'] in ('run', 'demo', 'mode')
                if now - self.t_train >= (self.TRAIN_EVERY if running else self.BEAT_EVERY):
                    self.t_train = now
                    was = self.train['mode'] if self.train else None
                    t = self.read_train()
                    if t['mode'] == 'off' and was not in (None, 'off'):
                        self.read_unit_lessons()
                if now - self.t_beat >= self.BEAT_EVERY:
                    self.t_beat = now
                    self.read_state()
                self.misses = 0
                if self.coach:
                    self.coach.poll(now)
                if not (self.train and self.train['mode'] == 'run'):
                    res = self.jam.tick(now)
                    if res:
                        if self.jam.down_t is not None:          # where bar 0 starts, so the page can place live hits
                            res['bar0'] = self.ms(self.jam.down_t)
                        self.hub.publish('jam', res)
                        self.jam_feed(res)
                        if res.get('suggestion'):
                            self.say(res['suggestion']['text'])
            except OSError as e:
                raise Offline(str(e) or 'the MIDI port closed')
            except C.SpadError as e:
                if 'no reply' not in str(e):
                    self.out('spadweb: %s' % e)
                    return
                self.misses += 1
                self.t_beat = self.t_train = self.now() - self.BEAT_EVERY + 0.5   # ask again soon
                if self.misses >= 2:
                    raise Offline('no reply from the unit')

    def run(self, period=0.02):
        while self.alive:
            if not self.tr:
                if time.monotonic() >= self.next_try:
                    self.next_try = time.monotonic() + self.RETRY_EVERY
                    self.connect()
                time.sleep(0.1)
                continue
            try:
                self.step()
            except Offline as e:
                self.drop(str(e))
                self.next_try = time.monotonic() + self.RETRY_EVERY
                continue
            time.sleep(period)

    # --- the page's commands
    def call(self, fn):
        """Run fn(unit) with the unit held; then read the state and the trainer again for the page."""
        with self.lock:
            if not self.tr or not self.online:
                raise Offline('unit offline')
            try:
                out = fn(self.u)
                self.read_state()
                self.read_train()
            except OSError as e:
                raise Offline(str(e))
            return out

    def command(self, name, body):
        """A POST /api/NAME -> a dict for the page. Each is a spadctl command the firmware has (docs/firmware.md)."""
        def need(k, kinds=None):
            if k not in body:
                raise ValueError('missing %s' % k)
            v = body[k]
            if kinds and v not in kinds:
                raise ValueError('%s: one of %s' % (k, ', '.join(map(str, kinds))))
            return v
        if name == 'train/start':
            lesson = int(need('lesson'))
            kind = body.get('kind', 'guided')
            if kind not in KINDS:
                raise ValueError('kind: one of %s' % ', '.join(KINDS))
            notes = body.get('notes')
            if notes is not None and notes not in NOTES_VALUES:
                raise ValueError('notes: one of %s' % ', '.join(NOTES_VALUES))
            bpm = body.get('bpm')
            if bpm is not None and not 30 <= int(bpm) <= 280:
                raise ValueError('bpm: 30..280')
            def go(u):
                if notes is not None:
                    u.setting('notes', notes)
                u.ask('tstart', lesson, *([KINDS[kind]] if kind != 'guided' else []))
                self.from_page = True
                self.end_run()                                # one still going is its own record
                self.train = self.prev_train = None
                if bpm is not None:
                    u.tempo(int(bpm))
                return {'lesson': lesson, 'kind': kind}
            return self.call(go)
        if name == 'train/stop':
            return self.call(lambda u: (u.ask('tstop'), {'stopped': True})[1])
        if name == 'notes':
            v = need('value', NOTES_VALUES)
            return self.call(lambda u: {'notes': u.setting('notes', v)})
        if name == 'window':
            v = need('value', WINDOW_VALUES)
            return self.call(lambda u: {'window': u.setting('window', v)})
        if name == 'metro':
            on = 1 if need('on') else 0
            return self.call(lambda u: {'metro': u.onoff('metro', on)})
        if name == 'tempo':
            if 'step' in body:
                up = 1 if int(body['step']) > 0 else 0
                return self.call(lambda u: {'tempo': C.get14(u.ask('tstep', up), 0)})
            bpm = int(need('bpm'))
            if not 30 <= bpm <= 280:
                raise ValueError('bpm: 30..280')
            return self.call(lambda u: {'tempo': u.tempo(bpm)})
        if name == 'boost':
            v = need('value', ('off', 'on', 'full'))
            return self.call(lambda u: {'boost': ['off', 'on', 'full'][u.onoff('boost', C.onoff(v))]})
        if name == 'help':
            which = need('name', ('pulse', 'accent', 'dropout'))
            on = 'on' if need('on') else 'off'
            return self.call(lambda u: {which: u.setting(which, on)})
        if name == 'coach':
            if 'voice' in body:
                self.voice = bool(body['voice'])
            if 'often' in body:
                self.often = need('often', ('calm', 'more'))
                self.jam.every = 2 if self.often == 'calm' else 1
                if self.coach:
                    self.coach.coach.every = 8 if self.often == 'calm' else 4
            if 'ai' in body:
                self.jam.ai_on = bool(body['ai']) and self.jam.ai is not None
            if 'resume' in body:
                self.resume_on = bool(body['resume'])
                self.save_settings()
            self.publish_settings()
            return {'voice': self.voice, 'often': self.often, 'ai': self.jam.ai_on, 'resume': self.resume_on}
        if name == 'voice':
            if not isinstance(body.get('box'), bool):
                raise ValueError('box: true or false')
            self.voice = body['box']
            spoke = False
            if body.get('test') and self.voice and self.speak:
                self.speak('This is the coach, from the box. Nice and easy, you are doing well.')
                spoke = True
            self.publish_settings()
            return {'box': self.voice, 'spoke': spoke}
        if name == 'demo':
            return self.start_demo(body.get('name', 'mistakes'), int(body.get('bpm', 80)), int(body.get('bars', 12)),
                                   float(body.get('delay', 0)))
        if name == 'demo/stop':
            with self.lock:
                n, self.demo_q = len(self.demo_q), []
                self.demo_gen += 1
            return {'stopped': n}
        if name == 'lesson/demo/stop':
            with self.lock:
                self.play_gen = getattr(self, 'play_gen', 0) + 1
                self.hear_until = 0.0
            return {'stopped': True}
        if name == 'lesson/demo':
            return self.lesson_demo(int(need('lesson')), body.get('notes', 'as_written'), body.get('bpm'))
        if name == 'jam/hear':
            return self.hear(need('rows'), body.get('bpm'), int(body.get('bars', 2)))
        if name == 'replay':
            tk = self.find_take(str(need('id')))
            if not tk:
                raise ValueError('no such recording')
            which = body.get('which', 'played')
            if which not in ('played', 'right'):
                raise ValueError('which: played or right')
            first, count = int(body.get('first', 0)), int(body.get('count') or T.window_bars(tk))
            if not 0 <= first < len(tk['bars']) or not 1 <= count <= 8:
                raise ValueError('first: 0..%d, count: 1..8' % (len(tk['bars']) - 1))
            ch = self.channel()
            notes = T.replay_notes(tk, self.pad_notes, which, ch, first, count)
            self.play(notes)
            return {'notes': len(notes) // 2, 'which': which, 'first': first, 'count': count, 'channel': ch + 1,
                    'seconds': round(notes[-1][0], 2) if notes else 0}
        if name == 'feed/clear':
            if body.get('confirm') is not True:
                raise ValueError('clearing the feed needs {"confirm": true}')
            return {'cleared': self.feed.clear()}
        if name == 'kit':
            if 'step' in body:
                verb = 'kitnext' if int(body['step']) > 0 else 'kitprev'
                return self.call(lambda u: {'kit': u.ask(verb)[0]})
            n = int(need('number'))
            return self.call(lambda u: {'kit': u.ask('kit', n)[0]})
        raise KeyError(name)

    def hear(self, rows, bpm=None, bars=2):
        """Play a grid on the unit: a note on (and off) per note, on the unit's receive channel (channel 10 when it
        takes all), each pad's own note number, `bars` bars at bpm. The unit plays its pads from incoming notes."""
        if not isinstance(rows, dict) or not rows:
            raise ValueError('rows: {"HH": "x-x-...", ...}')
        steps = {len(v) if isinstance(v, str) else -1 for v in rows.values()}
        if len(steps) != 1 or steps.pop() not in (16, 32, 48, 64) or any(r not in J.NAMES for r in rows):
            raise ValueError('rows: 16 to 64 steps a pad, pads %s' % ' '.join(J.NAMES))
        if not 1 <= bars <= 4:
            raise ValueError('bars: 1..4')
        res = self.jam.result or {}
        bpm = int(bpm or res.get('bpm') or self.state.get('tempo') or 60)
        if not 30 <= bpm <= 280:
            raise ValueError('bpm: 30..280')
        ch = self.channel()
        notes = J.hear_notes({r: c for r, c in rows.items() if r in self.pad_notes}, bpm, self.pad_notes, bars, ch)
        self.play(notes)
        return {'notes': len(notes) // 2, 'bpm': bpm, 'bars': bars, 'channel': ch + 1}

    def start_demo(self, name, bpm=80, bars=12, delay=0.0):
        """Play a demo groove on the unit and feed the same hits to Jam, the feed and Replay at the same moments, as
        if played on the pads (the unit sounds notes it is sent but does not report them as hits)."""
        if not 0 <= delay <= 30:
            raise ValueError('delay: 0..30 s')
        ev = D.demo(name, bpm, bars)
        with self.lock:
            if not self.tr or not self.online:
                raise Offline('unit offline')
            tr = self.tr
            self.demo_gen += 1
            gen = self.demo_gen
            start = self.now() + delay
            self.jam.reset()
            self.last_phrase, self.jam_bars = None, 0
            self.demo_q = [(start + t, {'loc': loc, 'vel': v, 'layer': 'A', 'counted': False, 'out_of_time': False,
                                        'count': 0, 'surplus_ms': 0, 'demo': True}) for t, loc, v in ev]
            notes = D.notes(ev, self.channel())
        if delay:
            self.hub.publish('news', {'key': 'demo', 'text': 'Demo starts in %d seconds.' % round(delay)})
        def go():
            for dt, msg in notes:
                if self.demo_gen != gen:
                    return
                tr.sleep(start + dt - tr.now())
                if self.demo_gen != gen:
                    return
                try:
                    tr.send(msg)
                except OSError:
                    return
        threading.Thread(target=go, daemon=True).start()
        return {'name': name, 'bpm': bpm, 'bars': bars, 'hits': len(ev), 'delay': delay,
                'seconds': round(ev[-1][0], 1) if ev else 0}

    def feed_demo(self):
        """Hand the demo hits that are due to on_hit, as the unit's own would be."""
        now = self.now()
        while self.demo_q and self.demo_q[0][0] <= now:
            t, h = self.demo_q.pop(0)
            self.on_hit(h, t)

    def lesson_demo(self, number, notes='as_written', bpm=None):
        """Play a lesson on the unit as it would run: its pattern with the NOTES value, at bpm (its start tempo by
        default), at least two bars and at most four. A new demo or replay cuts off the one playing."""
        L = next((x for x in self.lessons if x.get('number') == number), None)
        if not L or L.get('error') or not L.get('rows'):
            raise ValueError('no such lesson')
        bpm = int(bpm or L['bpm_start'])
        if not 30 <= bpm <= 280:
            raise ValueError('bpm: 30..280')
        e = expand(L, notes)
        spb, n = e['steps_per_bar'], L['steps']
        step = 60.0 / bpm * L['beats'] / spb
        length = min(4 * spb, max(2 * spb, e['total']))
        ch, pads = self.channel(), dict(D.NOTE, **self.pad_notes)
        out = []
        for i in range(length):
            for r, cells in L['rows'].items():
                c, note = cells[i % n], pads.get(r)
                if c in '-.' or note is None:
                    continue
                v = 127 if c in 'XOH' else 45 if c == 'g' else 100
                out.append((i * step, bytes([0x90 | ch, note & 0x7F, v])))
                out.append((i * step + 0.04, bytes([0x80 | ch, note & 0x7F, 0])))
        out.sort(key=lambda x: x[0])
        self.play(out)
        return {'lesson': number, 'notes': notes, 'bpm': bpm, 'bars': length // spb, 'notes_played': len(out) // 2,
                'seconds': round(length * step, 2)}

    def channel(self):
        """The channel the unit takes notes on, 0-based: its receive channel, 9 (MIDI channel 10) when it takes all."""
        rx = self.state.get('rx_channel', 16)
        return 9 if rx >= 16 else rx

    def play(self, notes):
        """Send [(seconds from now, MIDI bytes)] to the unit on a thread; the jam does not listen meanwhile."""
        with self.lock:
            if not self.tr or not self.online:
                raise Offline('unit offline')
            tr = self.tr
            start = tr.now() + 0.05
            self.hear_until = start + (notes[-1][0] if notes else 0) + 0.3
            self.play_gen = getattr(self, 'play_gen', 0) + 1
            gen = self.play_gen
        def go():
            for dt, msg in notes:
                if self.play_gen != gen:                       # a newer demo or replay took over
                    return
                tr.sleep(start + dt - tr.now())
                if self.play_gen != gen:
                    return
                try:
                    tr.send(msg)
                except OSError:
                    return
        threading.Thread(target=go, daemon=True).start()


# --- the plan of the day --------------------------------------------------------------------------------------------------

NOTES_ORDER = ['1/4', '1/8', '1/16']


def went_well(r):
    """A run that went well: 8 bars or more played, at least 70 % of them good. Bars nobody played in do not count."""
    played = r.get('played_bars', r.get('bars', 0))
    return played >= 8 and r.get('good_bars', 0) >= 0.7 * played


# --- the memory of each lesson, read from the practice log ----------------------------------------------------------------

SETTLED = 4              # good bars in a row that show a tempo is played well: what Graduation asks before it steps up
GRAD_STEP = 2            # BPM a step in Graduation (0.16)
BELOW = 4                # go on this far under a tempo worked up to: two Graduation steps, one press of Slower


def notes_key(notes): return notes if notes in NOTES_STEPS else 'as_written'
def played_seconds(r): return r.get('played_s', r.get('seconds', 0))


def take_tempos(take):
    """A recording's bars by tempo, as a run's 'tempos': [[bpm, bars with hits, good bars, best streak], ...]."""
    out, streak = [], 0
    for b, bar in enumerate(take['bars']):
        bpm = round((take.get('beats') or 4) * 60000.0 / bar['ms'])
        if not out or out[-1][0] != bpm:
            out.append([bpm, 0, 0, 0])
            streak = 0
        notes, extras = T.match_bar(take, b)
        good = good_bar({'expected': len(notes), 'on_time': sum(n['st'] == 'on' for n in notes), 'wrong': len(extras)},
                        take.get('window'))
        streak = streak + 1 if good else 0
        s = out[-1]
        out[-1] = [bpm, s[1] + bool(bar['hits']), s[2] + good, max(s[3], streak)]
    return out


def run_facts(r):
    """What one run shows: {'played': bars with hits, 'played_s', 'well': the tempo it last settled at (SETTLED good
    bars in a row) or None, 'best': the highest such tempo, 'last': the tempo it ended at, 'start'}. A run logged by
    this version has 'tempos' and 'played_s'. An older one has totals only, so its played bars are worked out
    from the notes on time, and its tempos from the recording of its last bars, else from Graduation's own rule.
    Raises on a record that makes no sense."""
    bars, good, start, top = int(r['bars']), int(r['good_bars']), int(r['bpm_start']), int(r['bpm_top'])
    if 'tempos' in r:
        segs = [(int(t), int(p), int(g), int(k)) for t, p, g, k in r['tempos']]
        well = [t for t, _, _, k in segs if k >= SETTLED]
        return {'played': int(r['played_bars']), 'played_s': float(r['played_s']), 'start': start,
                'well': well[-1] if well else None, 'best': max(well, default=None), 'last': segs[-1][0] if segs else start}
    take, expected, on, secs = r.get('take'), r.get('expected') or 0, r.get('on_time') or 0, r.get('seconds') or 0
    streak = r.get('best_streak') or 0
    if expected and bars:
        played = min(bars, max(good, math.ceil(on * bars / expected)))    # at least this many: a missed note hides some
        played_s = secs * played / bars if on or take else 0
    else:
        played, played_s = bars, secs
    last, well = (top if r.get('kind') == 'grad' else start), []
    if take:
        segs = take_tempos(take)
        last = segs[-1][0]
        well = [t for t, _, _, k in segs if k >= SETTLED]
    climbed = r.get('kind') == 'grad' and good >= SETTLED * (top - start) / GRAD_STEP
    best = list(well)
    if streak >= SETTLED:
        sure = max(start, top - GRAD_STEP) if climbed and top > start else start
        best.append(sure)
        if not well or climbed and last == top:              # the unit's own count, over the recording's estimate
            well = [sure]
    return {'played': played, 'played_s': played_s, 'start': start, 'well': well[-1] if well else None,
            'best': max(best, default=None), 'last': last}


def measured(r):
    """A run's record with 'played_bars' and 'played_s' worked out if an older log left them out."""
    try:
        f = run_facts(r)
        return dict(r, played_bars=f['played'], played_s=round(f['played_s']))
    except (KeyError, TypeError, ValueError, IndexError, AttributeError, ZeroDivisionError):
        return dict(r)


def go_on_from(runs, start, goal):
    """The tempo to go on from, from runs (facts) at one NOTES value, oldest first: BELOW under the tempo last played
    well, but not under the tempo that run began at if it went well there too. A later run of 8 bars or more that never
    settled asks for BELOW less than it was played at. Never under the lesson's start nor over its goal."""
    bpm = None
    for f in runs:
        if f['well']:
            bpm = f['well'] - BELOW
            if bpm < f['start'] <= f['well']:
                bpm = f['start']
        elif bpm is not None and f['played'] >= 8:
            bpm = min(bpm, f['last'] - BELOW)
    return start if bpm is None else max(start, min(goal, bpm))


def lesson_memory(records, lessons, today):
    """What the practice log says about each lesson -> {'lessons': [...], 'last': the one last played or None, 'moved':
    what moved this week}. A lesson: 'status' (new, learning, going well, done), 'day', 'kind', 'notes' and 'window' as
    last played, 'bpm' to go on from (and 'by_notes', one for each NOTES value played), 'last_bpm', 'best_bpm' (the
    highest played well), 'minutes', 'runs'. Pure: the same log always gives the same memory. A run nobody played in is
    left out, and so is a record that makes no sense."""
    import datetime
    good = {L['number']: L for L in lessons if L.get('rows')}
    runs = []
    for r in records:
        try:
            if r.get('type') or r.get('file') not in good:
                continue
            f = run_facts(r)
            datetime.date.fromisoformat(r['day'])
            if f['played_s'] <= 0:
                continue
            well = f['played'] >= 8 and int(r['good_bars']) >= 0.7 * f['played']
            runs.append(dict(f, file=r['file'], day=r['day'], kind=r['kind'] if r['kind'] in KINDS else 'guided',
                             notes=notes_key(r.get('notes')), window=str(r.get('window') or 'GENTLE').lower(), went_well=well))
        except (KeyError, TypeError, ValueError, IndexError, AttributeError, ZeroDivisionError):
            continue

    def recall(L, rs):
        start, goal = L['bpm_start'], L['bpm_goal']
        m = {'lesson': L['number'], 'name': L['name'], 'status': 'new', 'bpm': start, 'start': start, 'goal': goal,
             'last_bpm': None, 'best_bpm': None, 'minutes': 0, 'runs': 0, 'by_notes': {}, 'best_by_notes': {},
             'day': None, 'kind': None, 'notes': None, 'window': None}
        if not rs:
            return m
        for v in sorted({r['notes'] for r in rs}):
            same = [r for r in rs if r['notes'] == v]
            m['by_notes'][v] = go_on_from(same, start, goal)
            m['best_by_notes'][v] = max((r['best'] for r in same if r['best']), default=None)
        last = rs[-1]
        written = L['grid'] / L['beats']
        full = [b for v, b in m['best_by_notes'].items() if b and NOTES_STEPS.get(v, written) >= written]
        m.update({k: last[k] for k in ('day', 'kind', 'notes', 'window')}, bpm=m['by_notes'][last['notes']],
                 last_bpm=last['last'], best_bpm=max(filter(None, m['best_by_notes'].values()), default=None),
                 minutes=max(1, round(sum(r['played_s'] for r in rs) / 60)), runs=len(rs))
        judged = [r for r in rs if r['played'] >= 8][-3:]
        m['status'] = ('done' if full and max(full) >= goal else
                       'going well' if any(r['went_well'] for r in judged) else 'learning')
        return m

    week = (datetime.date.fromisoformat(today) - datetime.timedelta(days=6)).isoformat()
    out, moved = [], []
    for n, L in sorted(good.items()):
        rs = [r for r in runs if r['file'] == n]
        m = recall(L, rs)
        out.append(m)
        now = [r for r in rs if r['day'] >= week]
        if not now:
            continue
        was = recall(L, [r for r in rs if r['day'] < week])
        v = m['notes']
        best, before = m['best_by_notes'][v], was['best_by_notes'].get(v)
        if m['status'] == 'done' and was['status'] != 'done':
            rank, text = 0, 'goal tempo reached: %d BPM' % L['bpm_goal']
        elif best and before and best > before:
            rank, text = 1, 'from %d to %d BPM' % (before, best) + (' at %s notes' % v if v in NOTES_STEPS else '')
        elif was['runs'] and v in NOTES_STEPS and was['notes'] in NOTES_STEPS and NOTES_STEPS[v] > NOTES_STEPS[was['notes']]:
            rank, text = 2, 'now in %s notes' % v
        elif not was['runs']:
            rank, text = 3, 'new this week' + (', already at %d BPM' % best if best and best > L['bpm_start'] else '')
        else:
            mins = max(1, round(sum(r['played_s'] for r in now) / 60))
            rank, text = 4, '%d more minute%s' % (mins, '' if mins == 1 else 's')
        moved.append((rank, n, {'lesson': n, 'name': L['name'], 'text': text}))
    last = next((m for m in out if runs and m['lesson'] == runs[-1]['file']), None)
    return {'day': today, 'lessons': out, 'last': last, 'moved': [x[2] for x in sorted(moved, key=lambda x: x[:2])]}


def make_plan(records, lessons, today):
    """The plan of the day from the practice log: a warm-up, the rudiment being learned, the groove being learned and
    a jam. It only suggests moving on ("1/4 went well twice. Try 1/8?"): each step keeps what was played last
    until the player picks the suggestion."""
    recs = [r for r in records if isinstance(r, dict) and r.get('file') and r.get('played_s') != 0]   # 0: nobody played
    def runs(n, notes=None, kind=None):
        return [r for r in recs if r['file'] == n and (notes is None or r.get('notes') == notes)
                and (kind is None or r.get('kind') == kind)]
    def well(n, notes=None, kind=None): return sum(1 for r in runs(n, notes, kind) if went_well(r))
    names = {L['number']: L['name'] for L in lessons}
    def step(n, kind, notes, minutes, hint=None, what=None):
        key = notes if notes in NOTES_ORDER else 'as_written'
        shown = notes if notes in NOTES_ORDER else 'AS WRITTEN'
        done = any(r.get('day') == today and r['file'] == n and r.get('notes') == shown and played_seconds(r) >= 60
                   for r in recs)
        return {'type': 'lesson', 'lesson': n, 'name': names.get(n, 'Lesson %d' % n), 'kind': kind, 'notes': key,
                'minutes': minutes, 'done': done, 'hint': hint, 'what': what}
    rud = [n for n in range(1, 10) if n in names]
    groove = [n for n in range(10, 25) if n in names]
    plan = []
    if rud:
        cur = next((n for n in rud if well(n, '1/16') < 2), rud[-1])
        played = [v for v in NOTES_ORDER if runs(cur, v)]
        value = played[-1] if played else '1/4'
        hint = None
        if well(cur, value) >= 2:
            i = NOTES_ORDER.index(value)
            if i + 1 < len(NOTES_ORDER):
                nxt = NOTES_ORDER[i + 1]
                hint = {'text': '%s went well twice. Try %s?' % (value, nxt), 'notes': nxt, 'label': 'Try %s' % nxt,
                        'keep': 'Keep %s' % value}
            elif cur + 1 in names and cur + 1 < 10:
                hint = {'text': 'This one went well twice. Ready for the next?', 'lesson': cur + 1,
                        'label': 'Next lesson', 'keep': 'Stay here'}
        warm = cur - 1 if cur > 1 else cur
        plan.append(step(warm, 'guided', '1/4', 3, what='Warm up'))
        plan.append(step(cur, 'guided', value, 4, hint))
    if groove:
        g = next((n for n in groove if well(n, 'AS WRITTEN', 'grad') < 2), groove[-1])
        kind = 'grad' if runs(g, 'AS WRITTEN', 'grad') else 'guided'
        hint = None
        if kind == 'guided' and well(g, 'AS WRITTEN', 'guided') >= 2:
            hint = {'text': 'Guided went well twice. Try Graduation?', 'kind': 'grad', 'label': 'Try Graduation',
                    'keep': 'Keep Guided'}
        plan.append(step(g, kind, 'as_written', 5, hint))
    plan.append({'type': 'jam', 'name': 'Jam: play anything you like', 'minutes': 3, 'done': False, 'hint': None,
                 'what': 'The coach listens and suggests'})
    days = {}
    for r in recs:
        d = days.setdefault(r.get('day'), {'seconds': 0, 'good_bars': 0, 'bpm': 0})
        d['seconds'] += played_seconds(r)
        d['good_bars'] += r.get('good_bars', 0)
        d['bpm'] = max(d['bpm'], r.get('bpm_top', 0))
    import datetime
    t = datetime.date.fromisoformat(today)
    y = days.get((t - datetime.timedelta(days=1)).isoformat())
    week = [days[k] for k in days if k and 0 <= (t - datetime.date.fromisoformat(k)).days < 7]
    return {'day': today, 'steps': plan, 'minutes': sum(s['minutes'] for s in plan),
            'yesterday': y and {'minutes': round(y['seconds'] / 60), 'good_bars': y['good_bars'], 'bpm': y['bpm']},
            'week': {'days': len(week), 'minutes': round(sum(d['seconds'] for d in week) / 60)}}


# --- the coach inside (spadcoach.py, gentle) --------------------------------------------------------------------------------

class CoachHost:
    """spadcoach's Session on the Link's transport: it reads the same inbox with its own cursor and asks the trainer
    through the same lock. Its tips are spoken (if a speaker is set up) and sent to the page."""

    def __init__(self, hub, every=None, log=None, out=print):
        import spadcoach as K
        self.K, self.hub, self.log, self.out = K, hub, log, out
        self.coach = K.Coach(every or K.GENTLE_EVERY, gentle=True)   # kept across reconnects: no phrase twice
        self.session = self.link = None

    def say(self, text):
        """Lesson tips only: outside a run the jam coach speaks, so the two never talk over each other."""
        link = self.link
        if link and link.train and link.train['mode'] == 'run':
            link.say(text, 'coach')

    def attach(self, link):
        self.link = link
        self.coach.restart()
        self.session = self.K.Session(link.tr, self.coach, self.say, 'training', self.log,
                                      out=lambda t: self.out('spadweb: %s' % t))
        self.session.start()
        self.hub.publish('coach', {'on': True})

    def poll(self, now):
        if self.session:
            self.session.poll(now)

    def detach(self):
        s, self.session = self.session, None
        if s:
            try:
                s.stop()
            except (C.SpadError, OSError):
                pass


# --- HTTP --------------------------------------------------------------------------------------------------------------------

TYPES = {'.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8', '.css': 'text/css; charset=utf-8',
         '.webmanifest': 'application/manifest+json', '.json': 'application/json', '.png': 'image/png',
         '.svg': 'image/svg+xml', '.ico': 'image/x-icon', '.txt': 'text/plain; charset=utf-8'}


class App:
    def __init__(self, hub, link, web, lessons, log=None):
        self.hub, self.link, self.web, self.lessons, self.log = hub, link, os.path.realpath(web), lessons, log

    def progress(self, limit=5000):
        """The practice runs in --log (not the feed's lines), without their takes: 'replay' says one is kept."""
        out = []
        for rec in T.read_log(self.log):
            if rec.get('type'):
                continue
            rec = measured(rec)                                # needs the take of an older run
            tk = rec.pop('take', None)
            rec.pop('stats', None)
            rec['replay'] = bool(tk)
            out.append(rec)
        return out[-limit:]

    def memory(self):
        """Each lesson as the log remembers it (lesson_memory)."""
        return lesson_memory(T.read_log(self.log), self.lessons, time.strftime('%Y-%m-%d'))


    def insights(self):
        """The last session measured, what keeps coming back in it and one suggestion (spadinsight.py)."""
        return {'insights': I.insights(T.read_log(self.log), self.lessons, self.memory())}


class Handler(BaseHTTPRequestHandler):
    server_version = 'spadweb'
    protocol_version = 'HTTP/1.1'

    def log_message(self, fmt, *a):
        if self.server.verbose:
            sys.stderr.write('spadweb: %s %s\n' % (self.address_string(), fmt % a))

    @property
    def app(self): return self.server.app

    def send(self, code, body, ctype='application/json', cache='no-cache'):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', cache)
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(data)

    def do_HEAD(self): self.do_GET()

    def do_GET(self):
        path = urlsplit(self.path).path
        if path == '/events':
            return self.events()
        if path == '/api/snapshot':
            return self.send(200, self.app.hub.snapshot())
        if path == '/api/lessons':
            return self.send(200, {'lessons': self.app.lessons, 'roles': ROLE_ORDER, 'role_names': ROLE_NAMES})
        if path == '/api/progress':
            return self.send(200, {'records': self.app.progress()})
        if path == '/api/plan':
            return self.send(200, make_plan(self.app.progress(), self.app.lessons, time.strftime('%Y-%m-%d')))
        if path == '/api/insights':
            return self.send(200, self.app.insights())
        if path == '/api/memory':
            return self.send(200, self.app.memory())
        if path == '/api/feed':
            return self.send(200, {'items': self.app.link.feed.recent(T.Feed.LIMIT)})
        if path == '/api/take':
            q = dict(p.split('=', 1) for p in urlsplit(self.path).query.split('&') if '=' in p)
            tk = self.app.link.find_take(unquote(q.get('id', '')))
            if not tk:
                return self.send(404, {'ok': False, 'error': 'no such recording'})
            return self.send(200, {'ok': True, 'take': T.with_marks({'take': tk})['take']})
        self.static(path)

    def static(self, path):
        rel = 'index.html' if path in ('', '/') else path.lstrip('/')
        full = os.path.realpath(os.path.join(self.app.web, rel))
        if not full.startswith(self.app.web + os.sep) or not os.path.isfile(full):
            return self.send(404, b'not found\n', 'text/plain')
        with open(full, 'rb') as f:
            data = f.read()
        self.send(200, data, TYPES.get(os.path.splitext(full)[1].lower(), 'application/octet-stream'))

    def events(self):
        q = self.app.hub.subscribe()
        try:
            self.send_response(200)
            self.send_header('Content-Type', 'text/event-stream')
            self.send_header('Cache-Control', 'no-cache')
            self.send_header('X-Accel-Buffering', 'no')
            self.end_headers()
            self.wfile.write(b'retry: 2000\n\n')
            f = self.app.link.feed
            feed = {'type': 'feed', 'items': f.recent(100), 'cleared_at': f.cleared_at, 'ts': int(time.time() * 1000)}
            self.wfile.write(b'data: ' + json.dumps(feed, separators=(',', ':')).encode() + b'\n\n')
            self.wfile.flush()
            while not self.server.stopping:
                try:
                    ev = q.get(timeout=10)
                except queue.Empty:
                    self.wfile.write(b': ping\n\n')
                    self.wfile.flush()
                    continue
                if ev is None:
                    break
                self.wfile.write(b'data: ' + json.dumps(ev, separators=(',', ':')).encode() + b'\n\n')
                self.wfile.flush()
        except (OSError, ValueError):
            pass
        finally:
            self.app.hub.unsubscribe(q)
            self.close_connection = True

    def do_POST(self):
        path = urlsplit(self.path).path
        if not path.startswith('/api/'):
            return self.send(404, {'ok': False, 'error': 'not found'})
        try:
            n = int(self.headers.get('Content-Length') or 0)
            body = json.loads(self.rfile.read(n) or b'{}') if n else {}
            if not isinstance(body, dict):
                raise ValueError('a JSON object, please')
            out = self.app.link.command(path[5:], body)
            self.send(200, dict(out, ok=True))
        except KeyError:
            self.send(404, {'ok': False, 'error': 'no such command'})
        except (ValueError, TypeError) as e:
            self.send(400, {'ok': False, 'error': str(e)})
        except Offline as e:
            self.send(503, {'ok': False, 'error': str(e)})
        except C.SpadError as e:
            self.send(409, {'ok': False, 'error': str(e)})


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, addr, app, verbose=False):
        super().__init__(addr, Handler)
        self.app, self.verbose, self.stopping = app, verbose, False


def serve(app, bind='0.0.0.0', port=8765, cert=None, key=None, verbose=False):
    """Start the HTTP(S) server in a thread. -> the server (server.server_address has the port)."""
    srv = Server((bind, port), app, verbose)
    if cert:
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(cert, key)
        srv.socket = ctx.wrap_socket(srv.socket, server_side=True)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def stop(srv, link, hub):
    srv.stopping = True
    hub.close()
    link.close()
    srv.shutdown()
    srv.server_close()


# --- main ----------------------------------------------------------------------------------------------------------------

def main(argv=None, opener=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--bind', default='0.0.0.0', help='the address to listen on (default 0.0.0.0: every interface)')
    ap.add_argument('--port', type=int, default=8765, help='the TCP port (default 8765)')
    ap.add_argument('-p', '--midi-port', help='amidi port hw:C,D (default: the "SamplePad Pro" one, waited for)')
    ap.add_argument('--lessons', default=os.path.join(ROOT, 'lessons'),
                    help='the lessons the card has in KITS/TRAIN, for the grid (default: the repo\'s lessons/)')
    ap.add_argument('--web', default=os.path.join(ROOT, 'web'), help='the page (default: the repo\'s web/)')
    ap.add_argument('--source', default='auto',
                    help='where the unit is: auto (USB, else a sequencer port matching --seq-match), raw (USB only), '
                         'seq:NAME (the sequencer port whose name has NAME, e.g. an rtpmidid session)')
    ap.add_argument('--seq-match', default='SamplePad', help='for --source auto: the network port\'s name has this')
    ap.add_argument('--no-seq', action='store_true', help='no "SamplePad Forge" port for a DAW, no network source')
    ap.add_argument('--daw-raw', default=Q.RAW_MATCH,
                    help='keep the DAW port linked to the sequencer port whose name has this (snd-virmidi\'s "VirMIDI", '
                         'which a DAW that opens only rawmidi devices can use); empty: no link')
    ap.add_argument('--log', default='spadweb-log.jsonl', help='practice runs as JSON lines (default spadweb-log.jsonl)')
    ap.add_argument('--cert', help='serve HTTPS with this certificate (PEM)')
    ap.add_argument('--key', help='the certificate\'s private key (PEM)')
    ap.add_argument('-v', '--verbose', action='store_true', help='log every request')
    g = ap.add_argument_group('the coach (spadcoach.py, gentle) inside this process')
    g.add_argument('--coach', action='store_true', help='run the practice coach; its tips go to the page')
    g.add_argument('--every', type=int, help='at most one tip every N bars (default 8)')
    g.add_argument('--coach-log', help='the coach\'s bar records (spadcoach.py report FILE reads them)')
    g.add_argument('--say', help='speak with CMD: {text} is replaced by the tip, or the tip goes on stdin')
    g.add_argument('--piper', help='the piper command'); g.add_argument('--voice', help='piper\'s voice model')
    g.add_argument('--data-dir', help='piper\'s --data-dir'); g.add_argument('--target', help='PipeWire node or ALSA device')
    g.add_argument('--player', choices=('pw-play', 'aplay'), help='the WAV player')
    g.add_argument('--silent', action='store_true', help='tips on the page only, never spoken')
    g = ap.add_argument_group('AI suggestions in Jam (a local LLM, as spadcoach.py --ai)')
    g.add_argument('--ai', action='store_true', help='ask the model for a jam tip and a groove variation')
    g.add_argument('--llm-url', help='the server, e.g. http://127.0.0.1:11434')
    g.add_argument('--llm-model', help='the model name the server knows')
    g.add_argument('--llm-api', choices=('openai', 'ollama'), default='openai', help='openai (default) or ollama')
    g.add_argument('--ai-every', type=int, default=4, help='ask every N phrases (default 4)')
    g.add_argument('--ai-timeout', type=float, default=20.0, help='give a request up after S seconds (default 20)')
    a = ap.parse_args(argv)
    if a.ai and not (a.llm_url and a.llm_model):
        ap.error('--ai needs --llm-url and --llm-model')
    if a.source not in ('auto', 'raw') and not a.source.startswith('seq:'):
        ap.error('--source: auto, raw or seq:NAME')
    if a.no_seq and a.source.startswith('seq:'):
        ap.error('--source seq:NAME needs the sequencer (leave out --no-seq)')
    if bool(a.cert) != bool(a.key):
        ap.error('--cert and --key go together')
    lessons = load_lessons(a.lessons)
    print('spadweb: %d lessons from %s' % (len(lessons), a.lessons), flush=True)
    hub = Hub()
    coach = speaker = clog = speak = None
    import spadcoach as K
    if a.coach:
        if not a.silent:
            try:
                fn, how = K.default_speaker(a)
                speaker = K.Speaker(fn, 3.0)
                speak = speaker.say
                print('spadweb: coach speech: %s' % how, flush=True)
            except C.SpadError as e:
                print('spadweb: coach tips on the page only (%s)' % e, flush=True)
        clog = open(a.coach_log, 'a') if a.coach_log else None
        coach = CoachHost(hub, a.every, clog)
    ai = None
    if a.ai:
        ai = J.JamAI(K.make_ask(a.llm_url, a.llm_model, a.llm_api, a.ai_timeout, J.JAM_PROMPT, 200, 0.6), a.ai_timeout)
        print('spadweb: jam suggestions from %s via %s (%s)' % (a.llm_model, a.llm_url, a.llm_api), flush=True)
    jam = J.Jam(lessons, ai=ai, ai_every=a.ai_every, clean=lambda t, recent: K.clean_tip(t, recent))
    say = lambda t: print(t, flush=True)
    bridge = None if a.no_seq else Q.open_bridge(say)
    rawlink = Q.RawLinker(bridge.seq, a.daw_raw, say).start() if bridge and a.daw_raw else None
    scan_seq = None if a.no_seq or a.source == 'raw' else Q.seq_scanner(say)
    link = Link(hub, opener or port_opener(a.midi_port, a.source, a.seq_match, scan_seq,
                                           bridge.from_unit if bridge else None),
                a.log, coach, out=say, lessons=lessons, jam=jam, speak=speak, bridge=bridge)
    app = App(hub, link, a.web, lessons, a.log)
    srv = serve(app, a.bind, a.port, a.cert, a.key, a.verbose)
    print('spadweb: serving %s on %s://%s:%d/' % (a.web, 'https' if a.cert else 'http', a.bind, srv.server_address[1]),
          flush=True)
    import signal
    def interrupt(*_): raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, interrupt)
    try:
        link.run()
    except KeyboardInterrupt:
        print('spadweb: stopping', flush=True)
    finally:
        stop(srv, link, hub)
        if rawlink:
            rawlink.close()
        if bridge:
            bridge.close()
        if speaker:
            speaker.close(2.0)
        if clog:
            clog.close()
    return 0


if __name__ == '__main__':
    sys.exit(main())
