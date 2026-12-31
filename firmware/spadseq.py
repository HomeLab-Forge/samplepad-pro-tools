"""spadseq: the unit's MIDI for a DAW, and the unit reached over the network, for spadweb.

A DAW port. spadweb holds the unit's MIDI (only one program can), so a DAW such as Bitwig cannot open it too. This
module gives the DAW an ALSA sequencer port instead, "SamplePad Forge" (client "SamplePad Forge"):

    unit ──MIDI──> spadweb ──every message but SysEx──> "SamplePad Forge" ──> the DAW
    unit <──MIDI── spadweb <──notes, CC, ... ─────────── "SamplePad Forge" <── the DAW

A DAW that opens only rawmidi devices (Bitwig on Linux) never lists a sequencer port. For it the box loads
snd-virmidi, a virtual rawmidi device whose sequencer side is the port "VirMIDI N-0": spadweb keeps "SamplePad Forge"
connected to it both ways (RawLinker), and the DAW opens "VirMIDI N-0" like a hardware port.

The SysEx the firmware sends (replies, state, the debug log) is dropped, so the DAW sees plain MIDI. The port stays
while the unit is away, so the DAW keeps its connection, and forwarding picks up when the unit is back.

Where the unit is. On the box's USB the unit is its rawmidi device ("on USB"). In another room it can sit on an
iPad's USB, with a bridge app sending its MIDI over Wi-Fi as RTP-MIDI to the box, where rtpmidid shows it as a
sequencer port ("over network"): spadweb then connects to that port and uses it both ways, SysEx included.

The sequencer is reached through libasound with ctypes (Python 3 standard library only). Without libasound or
/dev/snd/seq spadweb runs on without the DAW port and the network source, and says why.
"""
import ctypes, ctypes.util, os, queue, select, sys, threading, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import spadctl as C

NAME = 'SamplePad Forge'
LINK_NAME = 'SamplePad Forge link'

# bytes each status takes, with the status (channel messages by high nibble; system common by byte)
CHANNEL_LEN = {0x80: 3, 0x90: 3, 0xA0: 3, 0xB0: 3, 0xC0: 2, 0xD0: 2, 0xE0: 3}
COMMON_LEN = {0xF1: 2, 0xF2: 3, 0xF3: 2, 0xF6: 1}


class MidiParser:
    """A MIDI byte stream -> whole messages, in order: running status written out, real-time bytes (clock, start,
    stop ...) passed at once even inside another message, SysEx dropped, a message split across reads joined."""

    def __init__(self):
        self.status = None            # the running status (channel messages only)
        self.msg = []                 # the message being gathered
        self.need = 0
        self.in_sysex = False

    def feed(self, data):
        out = []
        for b in bytes(data):
            if b >= 0xF8:                                   # real-time: passes through, changes nothing
                if b not in (0xF9, 0xFD):
                    out.append(bytes([b]))
                continue
            if b == 0xF0:
                self.in_sysex, self.msg, self.status = True, [], None
                continue
            if b == 0xF7:
                self.in_sysex = False
                continue
            if self.in_sysex:
                if not b & 0x80:
                    continue
                self.in_sysex = False                       # a status ends a SysEx that lost its F7
            if b & 0x80:
                if b in COMMON_LEN:
                    self.status, self.msg, self.need = None, [b], COMMON_LEN[b]
                elif b >= 0xF0:                             # F4, F5: undefined
                    self.status, self.msg, self.need = None, [], 0
                    continue
                else:
                    self.status, self.msg, self.need = b, [b], CHANNEL_LEN[b & 0xF0]
            else:
                if not self.msg:
                    if self.status is None:                 # a data byte with no status: nothing to attach it to
                        continue
                    self.msg, self.need = [self.status], CHANNEL_LEN[self.status & 0xF0]
                self.msg.append(b)
            if self.msg and len(self.msg) >= self.need:
                out.append(bytes(self.msg))
                self.msg = []
        return out


def to_unit(msg):
    """What the DAW may send to the unit: channel messages only (notes, CC, program, pressure, pitch bend)."""
    return bool(msg) and 0x80 <= msg[0] < 0xF0 and len(msg) == CHANNEL_LEN[msg[0] & 0xF0]


class Bridge:
    """Unit -> DAW on its own thread, DAW -> unit as it comes. seq: an AlsaSeq (or a stand-in with write(bytes),
    start(on_message) and close()). set_unit(send) when the unit is open, set_unit(None) when it is gone."""

    def __init__(self, seq, out=print):
        self.seq, self.out = seq, out
        self.parser = MidiParser()
        self.q = queue.Queue()
        self.send_unit = None
        self.lock = threading.Lock()
        self.alive = True
        self.forwarded = self.received = self.dropped = 0
        self.t = threading.Thread(target=self._forward, daemon=True, name='spadseq-forward')
        self.t.start()
        seq.start(self.from_daw)

    # unit -> DAW
    def from_unit(self, data):
        """Bytes as the unit's transport read them (called on its reader thread): queued, not waited on."""
        self.q.put(bytes(data))

    def _forward(self):
        while self.alive:
            data = self.q.get()
            if data is None:
                break
            if isinstance(data, tuple):                      # the unit changed: start clean
                self.parser = MidiParser()
                continue
            for m in self.parser.feed(data):
                try:
                    self.seq.write(m)
                    self.forwarded += 1
                except OSError as e:
                    self.dropped += 1
                    self.out('spadweb: MIDI to the DAW failed: %s' % e)

    # DAW -> unit
    def set_unit(self, send):
        """The unit's send(), or None while it is away; a message cut off half way is not finished by the next."""
        self.send_unit = send
        self.q.put(('reset',))

    def from_daw(self, msg):
        if not to_unit(msg):
            return
        send = self.send_unit
        if send is None:
            self.dropped += 1
            return
        try:
            send(msg)
            self.received += 1
        except OSError:
            self.dropped += 1

    def close(self):
        self.alive = False
        self.q.put(None)
        self.t.join(0.5)
        self.seq.close()


# --- the unit's transports: its rawmidi device, or a sequencer port (over the network) ------------------------------------

class RawUnit(C.RawMidi):
    """spadctl's RawMidi that also hands every byte it reads to on_bytes (for the DAW port)."""
    via = 'usb'

    def __init__(self, port, on_bytes=None):
        self.on_bytes = on_bytes
        super().__init__(port)

    def _read(self):
        while self.alive:
            r, _, _ = select.select([self.fd], [], [], 0.1)
            if not r:
                continue
            try:
                data = self.os.read(self.fd, 4096)
            except OSError:
                break
            if self.on_bytes:
                self.on_bytes(data)
            ms = self.split.feed_bytes(data)
            if ms:
                with self.cv:
                    self.inbox += ms
                    self.times += [time.monotonic()] * len(ms)
                    self.cv.notify_all()


class SeqUnit(C.RawMidi):
    """The unit behind a sequencer port (an rtpmidid session, say): connected both ways, read on a thread like
    RawMidi, SysEx split over several sequencer events joined again. Stops (its reader ends) when the port goes."""
    via = 'network'

    def __init__(self, target, seq=None, on_bytes=None, check_every=1.0):
        self.target = target                                  # (client, port, name)
        self.seq = seq if seq is not None else AlsaSeq(LINK_NAME, caps=CAP_LINK)
        self.seq.connect_from(target[0], target[1])
        self.seq.connect_to(target[0], target[1])
        self.on_bytes, self.check_every = on_bytes, check_every
        self.inbox, self.cv, self.split, self.alive = [], threading.Condition(), C.Splitter(), True
        self.times = []
        self.t = threading.Thread(target=self._read, daemon=True, name='spadseq-unit')
        self.t.start()

    def _read(self):
        fds = self.seq.fds()
        checked = time.monotonic()
        while self.alive:
            select.select(fds, [], [], 0.05)
            for data in self.seq.read():
                self.got(data)
            if time.monotonic() - checked >= self.check_every:
                checked = time.monotonic()
                if not self.seq.exists(self.target[0], self.target[1]):
                    break                                     # the session ended: the link sees the reader gone

    def got(self, data):
        if self.on_bytes:
            self.on_bytes(data)
        ms = self.split.feed_bytes(data)
        if ms:
            with self.cv:
                self.inbox += ms
                self.times += [time.monotonic()] * len(ms)
                self.cv.notify_all()

    def send(self, msg):
        self.seq.write(bytes(msg))

    def close(self):
        self.alive = False
        if self.t is not threading.current_thread():
            self.t.join(0.5)
        self.seq.close()


def choose(source, raw_port, seq_ports, match):
    """Where to find the unit now: ('raw', 'hw:C,D') or ('seq', (client, port, name)) or None.
    source: 'auto' (USB first, else a sequencer port whose name has `match`), 'raw', or 'seq:NAME'.
    seq_ports: [(client, port, 'client name:port name')], our own left out."""
    def seq_named(text):
        t = text.lower()
        return next((p for p in seq_ports if t in p[2].lower()), None)
    if source == 'raw':
        return ('raw', raw_port) if raw_port else None
    if source.startswith('seq:'):
        p = seq_named(source[4:])
        return ('seq', p) if p else None
    if raw_port:
        return ('raw', raw_port)
    p = seq_named(match) if match else None
    return ('seq', p) if p else None


def make_opener(source='auto', match='SamplePad', raw_port=None, scan_raw=None, scan_seq=None, on_bytes=None,
                open_raw=None, open_seq=None):
    """-> open(): the unit's transport as choose() finds it (looked for again at each call), or None."""
    def open_():
        raw = raw_port
        if raw is None and source != 'seq' and not source.startswith('seq:') and scan_raw:
            raw = scan_raw()
            if raw and not os.path.exists(C.rawpath(raw)):
                raw = None
        ports = scan_seq() if scan_seq and source != 'raw' else []
        got = choose(source, raw, ports, match)
        if not got:
            return None
        if got[0] == 'raw':
            return (open_raw or (lambda p: RawUnit(p, on_bytes)))(got[1])
        return (open_seq or (lambda t: SeqUnit(t, on_bytes=on_bytes)))(got[1])
    return open_


# --- ALSA sequencer through libasound ------------------------------------------------------------------------------------

EVENT_SIZE = 28                        # sizeof(snd_seq_event_t): the kernel's ABI
SND_SEQ_OPEN_DUPLEX = 3
SND_SEQ_NONBLOCK = 1
CAP_READ, CAP_WRITE, CAP_DUPLEX, CAP_SUBS_READ, CAP_SUBS_WRITE, CAP_NO_EXPORT = 1, 2, 0x10, 0x20, 0x40, 0x80
CAP_DAW = CAP_READ | CAP_WRITE | CAP_DUPLEX | CAP_SUBS_READ | CAP_SUBS_WRITE
CAP_LINK = CAP_READ | CAP_WRITE | CAP_DUPLEX | CAP_NO_EXPORT        # ours alone: not offered to others
PORT_TYPE = (1 << 1) | (1 << 20)         # MIDI_GENERIC, APPLICATION
QUEUE_DIRECT, ADDRESS_SUBSCRIBERS, ADDRESS_UNKNOWN = 253, 254, 253
POLLIN = 1


class SeqError(Exception):
    pass


_lib = None


def load_asound():
    """libasound, or SeqError saying why not."""
    global _lib
    if _lib:
        return _lib
    path = ctypes.util.find_library('asound') or 'libasound.so.2'
    try:
        lib = ctypes.CDLL(path)
    except OSError as e:
        raise SeqError('libasound not found (%s)' % e)
    P, I, L, S, U = ctypes.c_void_p, ctypes.c_int, ctypes.c_long, ctypes.c_char_p, ctypes.c_uint
    sig = {'snd_seq_open': (I, [ctypes.POINTER(P), S, I, I]), 'snd_seq_close': (I, [P]),
           'snd_seq_set_client_name': (I, [P, S]), 'snd_seq_client_id': (I, [P]),
           'snd_seq_create_simple_port': (I, [P, S, U, U]),
           'snd_seq_event_output_direct': (I, [P, P]), 'snd_seq_event_input': (I, [P, ctypes.POINTER(P)]),
           'snd_seq_poll_descriptors_count': (I, [P, ctypes.c_short]),
           'snd_seq_poll_descriptors': (I, [P, P, U, ctypes.c_short]),
           'snd_seq_connect_from': (I, [P, I, I, I]), 'snd_seq_connect_to': (I, [P, I, I, I]),
           'snd_midi_event_new': (I, [ctypes.c_size_t, ctypes.POINTER(P)]), 'snd_midi_event_free': (None, [P]),
           'snd_midi_event_encode': (L, [P, P, L, P]), 'snd_midi_event_decode': (L, [P, P, L, P]),
           'snd_midi_event_reset_encode': (None, [P]), 'snd_midi_event_no_status': (None, [P, I]),
           'snd_seq_client_info_malloc': (I, [ctypes.POINTER(P)]), 'snd_seq_client_info_free': (None, [P]),
           'snd_seq_client_info_set_client': (None, [P, I]), 'snd_seq_client_info_get_client': (I, [P]),
           'snd_seq_client_info_get_name': (S, [P]), 'snd_seq_query_next_client': (I, [P, P]),
           'snd_seq_port_info_malloc': (I, [ctypes.POINTER(P)]), 'snd_seq_port_info_free': (None, [P]),
           'snd_seq_port_info_set_client': (None, [P, I]), 'snd_seq_port_info_set_port': (None, [P, I]),
           'snd_seq_port_info_get_port': (I, [P]), 'snd_seq_port_info_get_name': (S, [P]),
           'snd_seq_port_info_get_capability': (U, [P]), 'snd_seq_query_next_port': (I, [P, P]),
           'snd_seq_get_any_port_info': (I, [P, I, I, P]), 'snd_strerror': (S, [I])}
    for name, (res, args) in sig.items():
        fn = getattr(lib, name)
        fn.restype, fn.argtypes = res, args
    _lib = lib
    return lib


class AlsaSeq:
    """A sequencer client with one duplex port: write() sends a MIDI message (SysEx included) to whoever is connected;
    start(on_message) delivers what is written to it, as MIDI bytes, on a thread (or read() it yourself)."""

    def __init__(self, name=NAME, caps=CAP_DAW, lib=None):
        if not os.path.exists('/dev/snd/seq'):
            raise SeqError('no /dev/snd/seq (the ALSA sequencer is not available here)')
        self.lib = lib or load_asound()
        self.h = ctypes.c_void_p()
        self.check(self.lib.snd_seq_open(ctypes.byref(self.h), b'default', SND_SEQ_OPEN_DUPLEX, SND_SEQ_NONBLOCK), 'open')
        self.lib.snd_seq_set_client_name(self.h, name.encode())
        self.port = self.check(self.lib.snd_seq_create_simple_port(self.h, name.encode(), caps, PORT_TYPE), 'create port')
        self.client = self.lib.snd_seq_client_id(self.h)
        self.enc, self.dec = ctypes.c_void_p(), ctypes.c_void_p()
        self.check(self.lib.snd_midi_event_new(1024, ctypes.byref(self.enc)), 'encoder')
        self.check(self.lib.snd_midi_event_new(1024, ctypes.byref(self.dec)), 'decoder')
        self.lib.snd_midi_event_no_status(self.dec, 1)          # every message with its status byte
        self.ev = ctypes.create_string_buffer(EVENT_SIZE)
        self.buf = ctypes.create_string_buffer(1024)
        self.wlock, self.rlock = threading.Lock(), threading.Lock()
        self.alive, self.t = True, None

    def check(self, r, what):
        if r < 0:
            raise SeqError('%s: %s' % (what, self.lib.snd_strerror(r).decode()))
        return r

    def write(self, msg):
        with self.wlock:
            if not self.h:
                raise OSError(9, 'sequencer closed')
            ctypes.memset(self.ev, 0, EVENT_SIZE)
            self.lib.snd_midi_event_reset_encode(self.enc)
            n = self.lib.snd_midi_event_encode(self.enc, msg, len(msg), self.ev)
            if n <= 0 or self.ev.raw[0] == 0:                    # nothing whole to send
                return
            self.ev[3] = bytes([QUEUE_DIRECT])
            self.ev[13] = bytes([self.port])                     # the source port; the kernel fills in the client
            self.ev[14], self.ev[15] = bytes([ADDRESS_SUBSCRIBERS]), bytes([ADDRESS_UNKNOWN])
            r = self.lib.snd_seq_event_output_direct(self.h, self.ev)
            if r < 0:
                raise OSError(-r, self.lib.snd_strerror(r).decode())

    def connect_from(self, client, port):
        return self.check(self.lib.snd_seq_connect_from(self.h, self.port, client, port), 'connect from %d:%d' % (client, port))

    def connect_to(self, client, port):
        return self.check(self.lib.snd_seq_connect_to(self.h, self.port, client, port), 'connect to %d:%d' % (client, port))

    def ports(self):
        """Every other client's ports: [(client, port, 'client name:port name')]."""
        L = self.lib
        ci, pi = ctypes.c_void_p(), ctypes.c_void_p()
        L.snd_seq_client_info_malloc(ctypes.byref(ci))
        L.snd_seq_port_info_malloc(ctypes.byref(pi))
        out = []
        try:
            L.snd_seq_client_info_set_client(ci, -1)
            while L.snd_seq_query_next_client(self.h, ci) >= 0:
                c = L.snd_seq_client_info_get_client(ci)
                if c in (0, self.client):
                    continue
                cname = (L.snd_seq_client_info_get_name(ci) or b'').decode('utf-8', 'replace')
                L.snd_seq_port_info_set_client(pi, c)
                L.snd_seq_port_info_set_port(pi, -1)
                while L.snd_seq_query_next_port(self.h, pi) >= 0:
                    caps = L.snd_seq_port_info_get_capability(pi)
                    if caps & CAP_NO_EXPORT:
                        continue
                    pname = (L.snd_seq_port_info_get_name(pi) or b'').decode('utf-8', 'replace')
                    out.append((c, L.snd_seq_port_info_get_port(pi), '%s:%s' % (cname, pname)))
        finally:
            L.snd_seq_client_info_free(ci)
            L.snd_seq_port_info_free(pi)
        return out

    def exists(self, client, port):
        pi = ctypes.c_void_p()
        self.lib.snd_seq_port_info_malloc(ctypes.byref(pi))
        try:
            return self.lib.snd_seq_get_any_port_info(self.h, client, port, pi) >= 0
        finally:
            self.lib.snd_seq_port_info_free(pi)

    def fds(self):
        n = self.lib.snd_seq_poll_descriptors_count(self.h, POLLIN)
        buf = ctypes.create_string_buffer(8 * max(1, n))            # struct pollfd: int fd, short events, short revents
        n = self.lib.snd_seq_poll_descriptors(self.h, buf, n, POLLIN)
        return [int.from_bytes(buf.raw[8 * i:8 * i + 4], 'little', signed=True) for i in range(n)]

    def read(self):
        """Every event waiting now, as MIDI bytes (a long SysEx may come in pieces; events that are not MIDI skipped)."""
        out = []
        p = ctypes.c_void_p()
        with self.rlock:
            while self.h:
                r = self.lib.snd_seq_event_input(self.h, ctypes.byref(p))
                if r < 0 or not p.value:
                    break
                n = self.lib.snd_midi_event_decode(self.dec, self.buf, 1024, p)
                if n > 0:
                    out.append(self.buf.raw[:n])
        return out

    def start(self, on_message):
        def loop():
            fds = self.fds()
            while self.alive:
                r, _, _ = select.select(fds, [], [], 0.2)
                if r and self.alive:
                    for m in self.read():
                        on_message(m)
        self.t = threading.Thread(target=loop, daemon=True, name='spadseq-in')
        self.t.start()

    def close(self):
        self.alive = False
        if self.t:
            self.t.join(0.5)
        with self.wlock, self.rlock:
            if self.h:
                self.lib.snd_midi_event_free(self.enc)
                self.lib.snd_midi_event_free(self.dec)
                self.lib.snd_seq_close(self.h)
                self.h = None


def open_bridge(out=print, name=NAME):
    """The DAW port and its bridge, or None (said once) when the sequencer cannot be had."""
    try:
        seq = AlsaSeq(name)
    except SeqError as e:
        out('spadweb: no "%s" port for a DAW: %s' % (name, e))
        return None
    out('spadweb: MIDI for a DAW on the sequencer port "%s" (%d:%d)' % (name, seq.client, seq.port))
    return Bridge(seq, out)


RAW_MATCH = 'VirMIDI'


class RawLinker:
    """Keeps the DAW port connected both ways to a virtual rawmidi port (snd-virmidi's "VirMIDI N-0"): what the unit
    plays reaches a DAW that opens the rawmidi device, and what the DAW sends reaches the unit. step() looks once;
    start() looks every `every` seconds on a thread, so a port that comes later (the module loaded after spadweb
    started) or comes back is linked too. seq: the DAW port's AlsaSeq (or a stand-in with ports(), exists(),
    connect_to(), connect_from())."""

    def __init__(self, seq, match=RAW_MATCH, out=print, every=5.0):
        self.seq, self.match, self.out, self.every = seq, match, out, every
        self.linked, self.said_none = set(), False
        self.stop_ev, self.t = threading.Event(), None

    def step(self):
        lock = getattr(self.seq, 'wlock', None) or threading.Lock()
        with lock:
            self.linked = {cp for cp in self.linked if self.seq.exists(*cp)}
            found = [(c, p, n) for c, p, n in self.seq.ports() if self.match in n]
            for c, p, n in found:
                if (c, p) in self.linked:
                    continue
                try:
                    self.seq.connect_to(c, p)
                    self.seq.connect_from(c, p)
                except SeqError as e:
                    self.out('spadweb: cannot link the DAW port to "%s": %s' % (n, e))
                    continue
                self.linked.add((c, p))
                self.out('spadweb: DAW port linked to the rawmidi port "%s" (%d:%d)' % (n, c, p))
        if not found and not self.said_none:
            self.out('spadweb: no "%s" port yet (snd-virmidi), so a DAW that opens only rawmidi devices does not see '
                     'the unit; looking again every %gs' % (self.match, self.every))
            self.said_none = True
        return sorted(self.linked)

    def start(self):
        def run():
            while not self.stop_ev.is_set():
                try:
                    self.step()
                except (OSError, SeqError) as e:
                    self.out('spadweb: rawmidi link: %s' % e)
                self.stop_ev.wait(self.every)
        self.t = threading.Thread(target=run, daemon=True, name='spadseq-rawlink')
        self.t.start()
        return self

    def close(self):
        self.stop_ev.set()
        if self.t:
            self.t.join(1.0)


def seq_scanner(out=print):
    """-> scan(): the sequencer's ports through a client of our own (opened once), or [] without a sequencer."""
    state = {'seq': None, 'said': False}
    def scan():
        if state['seq'] is None:
            try:
                state['seq'] = AlsaSeq('SamplePad Forge scan', caps=CAP_LINK)
            except SeqError as e:
                if not state['said']:
                    out('spadweb: no network source: %s' % e)
                    state['said'] = True
                return []
        try:
            return [p for p in state['seq'].ports() if not p[2].startswith(NAME)]
        except OSError:
            return []
    return scan
