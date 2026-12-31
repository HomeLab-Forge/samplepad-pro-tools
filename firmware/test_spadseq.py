"""Tests for spadseq.py: the DAW port's forwarding and the unit over a sequencer port, with a fake sequencer layer;
with libasound and /dev/snd/seq present, also against the real ALSA sequencer (skipped cleanly otherwise). The unit's
own MIDI port is never opened.

    python3 firmware/test_spadseq.py
"""
import ctypes.util, os, sys, threading, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import spadctl as C
import spadseq as Q
import spadweb as W

fails = 0
def check(name, got, want):
    global fails
    ok = got == want
    fails += not ok
    print(('PASS ' if ok else 'FAIL ') + name)
    if not ok:
        print('   got ', got); print('   want', want)

H = lambda s: bytes.fromhex(s.replace(' ', ''))


class FakeSeq:
    """The DAW side of a sequencer port: write() keeps what goes to the DAW (with when), daw() plays the DAW sending."""
    def __init__(self): self.out, self.on, self.closed = [], None, False
    def write(self, m): self.out.append((time.monotonic(), bytes(m)))
    def start(self, on): self.on = on
    def daw(self, m): self.on(bytes(m))
    def close(self): self.closed = True


class FakeLinkSeq:
    """The sequencer client a SeqUnit uses: events the remote port sends (as MIDI byte chunks) and what it is sent."""
    def __init__(self, answer=None):
        self.events, self.sent, self.connected, self.gone, self.closed = [], [], [], False, False
        self.lock = threading.Lock()
        self.answer = answer
    def connect_from(self, c, p): self.connected.append(('from', c, p))
    def connect_to(self, c, p): self.connected.append(('to', c, p))
    def fds(self): return []
    def read(self):
        with self.lock:
            out, self.events = self.events, []
        return out
    def push(self, *chunks):
        with self.lock:
            self.events += [bytes(c) for c in chunks]
    def write(self, m):
        self.sent.append(bytes(m))
        if self.answer:
            self.push(*self.answer(bytes(m)))
    def exists(self, c, p): return not self.gone
    def close(self): self.closed = True


def wait(pred, timeout=2.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if pred():
            return True
        time.sleep(0.005)
    return False


def test_parser():
    P = Q.MidiParser()
    got = P.feed(H('90 24 64  F0 7D 53 05 68 07 64 00 01 00 04 00 F7  80 24 00'))
    check('parser: notes through, the firmware\'s SysEx dropped', got, [H('902464'), H('802400')])
    got = P.feed(H('90 26 50 28 60 2A 00'))
    check('parser: running status written out', got, [H('902650'), H('902860'), H('902a00')])
    P = Q.MidiParser()
    got = P.feed(H('99 24')) + P.feed(H('64 B0')) + P.feed(H('07')) + P.feed(H('7F'))
    check('parser: messages split across reads joined', got, [H('992464'), H('b0077f')])
    P = Q.MidiParser()
    check('parser: clock inside a note passes at once, the note after it', P.feed(H('90 24 F8 64 FA')), [H('f8'), H('902464'), H('fa')])
    check('parser: SysEx split across reads still dropped, then running status is not kept from before it',
          P.feed(H('F0 7D 53')) + P.feed(H('01 02')) + P.feed(H('F7 24 64 C0 05 D0 40 E0 00 40')),
          [H('c005'), H('d040'), H('e00040')])
    P = Q.MidiParser()
    check('parser: a SysEx cut off by a status ends there', P.feed(H('F0 7D 53 01 90 24 64')), [H('902464')])
    check('parser: data with no status, undefined F4 dropped', Q.MidiParser().feed(H('24 64 F4 90 24 64')), [H('902464')])
    check('to the unit: channel messages only', [Q.to_unit(H(x)) for x in ('902464', 'b0077f', 'c005', 'f07d4301f7', 'f8', '9024')],
          [True, True, True, False, False, False])


def test_bridge():
    seq = FakeSeq()
    b = Q.Bridge(seq, out=lambda t: None)
    sent = []
    t0 = time.monotonic()
    b.from_unit(H('F0 7D 53 05 72 01 00 F7 99 24 64'))
    b.from_unit(H('26 50 89 24 00'))
    wait(lambda: len(seq.out) == 3)
    check('unit -> DAW: in order, SysEx dropped, running status written out', [m for _, m in seq.out],
          [H('992464'), H('992650'), H('892400')])
    lat = []
    for i in range(200):
        t = time.monotonic()
        b.from_unit(bytes([0x99, 0x24, i % 128]))
        wait(lambda: len(seq.out) == 4 + i)
        lat.append(seq.out[-1][0] - t)
    lat.sort()
    check('unit -> DAW: the forwarding thread adds little (median under 2 ms, 95 %% under 10 ms; median %.2f ms)' % (lat[100] * 1000),
          (lat[100] < 0.002, lat[190] < 0.010), (True, True))
    seq.daw(H('992464'))
    check('DAW -> unit while the unit is away: dropped, nothing raised', (sent, b.dropped), ([], 1))
    b.set_unit(sent.append)
    for m in ('992464', 'b0077f', 'f07d43010001f7', 'f8', 'c005'):
        seq.daw(H(m))
    check('DAW -> unit: notes, CC and program change sent; SysEx and clock not', sent, [H('992464'), H('b0077f'), H('c005')])
    b.from_unit(H('99 24'))
    b.set_unit(None)
    b.set_unit(sent.append)
    b.from_unit(H('64 99 26 50'))
    wait(lambda: seq.out[-1][1] == H('992650'))
    check('a message cut off when the unit went is not finished by the next unit\'s bytes', seq.out[-1][1], H('992650'))
    check('the port stays while the unit is away (not closed)', seq.closed, False)
    b.close()
    check('close closes the port', seq.closed, True)


def test_seq_unit():
    # a unit that answers hello over the sequencer, its reply split in three events
    hello = C.build('hello')
    reply = [0xF0, 0x7D, 0x53, 5, ord('r'), hello[3], 0, 1, 0x08, 0x17, *b'0.17', 0xF7]
    def answer(m):
        if m == bytes(hello):
            return [bytes(reply[:5]), bytes(reply[5:9]), bytes(reply[9:])]
        return []
    seq = FakeLinkSeq(answer)
    got = []
    u = Q.SeqUnit((128, 0, 'rtpmidid:SamplePad'), seq=seq, on_bytes=got.append, check_every=0.05)
    check('seq unit: connected both ways to the port', seq.connected, [('from', 128, 0), ('to', 128, 0)])
    v = C.Unit(u, wait=1.0).version()
    check('seq unit: SysEx split over three sequencer events joined: the reply read', v['name'], '0.17')
    seq.push(H('F0 7D 53 05 68 07'), H('64 00 01 00 04 00 F7'), H('99 24 64'))
    wait(lambda: len(u.inbox) >= 2)
    check('seq unit: a hit in two events is one message; the bytes also go to the DAW port',
          (C.parse(u.inbox[-1])[0], b''.join(got[-3:])), ('h', H('F0 7D 53 05 68 07 64 00 01 00 04 00 F7 99 24 64')))
    u.send([0x99, 0x24, 0x64])
    check('seq unit: notes sent to the port', seq.sent[-1], H('992464'))
    check('seq unit: the reader runs', u.t.is_alive(), True)
    seq.gone = True
    check('seq unit: the network port gone -> the reader ends (spadweb sees the unit offline)', wait(lambda: not u.t.is_alive()), True)
    u.close()
    check('seq unit: close closes its client', seq.closed, True)


def test_choose():
    ports = [(20, 0, 'Midi Through:Midi Through Port-0'), (128, 1, 'rtpmidid:SamplePad Pro (midimittr)')]
    check('auto: USB first', Q.choose('auto', 'hw:3,0', ports, 'SamplePad'), ('raw', 'hw:3,0'))
    check('auto: no USB -> the network port whose name matches', Q.choose('auto', None, ports, 'SamplePad'), ('seq', ports[1]))
    check('auto: neither -> None (waits)', Q.choose('auto', None, ports[:1], 'SamplePad'), None)
    check('raw: only USB', (Q.choose('raw', None, ports, 'SamplePad'), Q.choose('raw', 'hw:1,0', ports, 'x')), (None, ('raw', 'hw:1,0')))
    check('seq:NAME: by name, any case, USB ignored', Q.choose('seq:MIDIMITTR', 'hw:3,0', ports, 'SamplePad'), ('seq', ports[1]))

    # failover: the USB device goes, a network port is there; then USB is back
    state = {'raw': 'hw:3,0', 'ports': ports}
    opened = []
    op = Q.make_opener('auto', 'SamplePad', scan_raw=lambda: state['raw'], scan_seq=lambda: state['ports'],
                       open_raw=lambda p: opened.append(('raw', p)) or 'R', open_seq=lambda t: opened.append(('seq', t[0])) or 'S')
    os_exists = os.path.exists
    os.path.exists = lambda p: True if p.startswith('/dev/snd/midi') else os_exists(p)
    try:
        r1 = op()
        state['raw'] = None
        r2 = op()
        state['ports'] = ports[:1]
        r3 = op()
        state['raw'] = 'hw:3,0'
        r4 = op()
    finally:
        os.path.exists = os_exists
    check('failover: USB, then the network port when USB goes, nothing while neither, USB again', (r1, r2, r3, r4, opened),
          ('R', 'S', None, 'R', [('raw', 'hw:3,0'), ('seq', 128), ('raw', 'hw:3,0')]))


def test_link():
    # spadweb with the DAW port: the bridge gets the unit's send when it is online and None when it goes
    import test_spadweb as T
    class Br:
        def __init__(self): self.units = []
        def set_unit(self, s): self.units.append(s)
        def from_unit(self, d): pass
    br = Br()
    u = T.FakeUnit()
    u.via = 'network'
    hub = W.Hub()
    link = W.Link(hub, T.Opener(u), None, None, out=lambda t: None, lessons=T.LESSONS, bridge=br)
    q = hub.subscribe()
    link.connect()
    st = [e for e in iter(lambda: q.get() if not q.empty() else None, None) if e['type'] == 'status']
    check('link: online over the network, the page told; the DAW port gets the unit',
          (st[-1]['online'], st[-1]['via'], st[-1]['daw'], br.units[-1] == u.send), (True, 'network', True, True))
    link.drop('test')
    check('link: offline -> the DAW port keeps going without a unit', br.units[-1], None)


def test_alsa():
    if not ctypes.util.find_library('asound') or not os.path.exists('/dev/snd/seq'):
        print('SKIP ALSA sequencer: %s' % ('no libasound' if not ctypes.util.find_library('asound') else 'no /dev/snd/seq'))
        return
    daw = Q.AlsaSeq('spadseq test DAW')
    bridge = Q.open_bridge(out=lambda t: None, name='SamplePad Forge test')
    try:
        daw.connect_from(bridge.seq.client, bridge.seq.port)
        daw.connect_to(bridge.seq.client, bridge.seq.port)
        bridge.from_unit(H('F0 7D 53 05 72 01 00 F7 99 24 64'))
        got = []
        wait(lambda: got.extend(daw.read()) or got)
        check('ALSA: a note from the unit read back by another client on "SamplePad Forge", SysEx left out', got, [H('992464')])
        sent = []
        bridge.set_unit(sent.append)
        daw.write(H('b0077f'))
        check('ALSA: CC from the other client reaches the unit', wait(lambda: sent == [H('b0077f')]), True)
        names = [p[2] for p in daw.ports()]
        check('ALSA: the port is listed by name', any(n.startswith('SamplePad Forge test') for n in names), True)
        # the unit over a sequencer port: a client standing in for an rtpmidid session
        net = Q.AlsaSeq('spadseq test network unit')
        u = Q.SeqUnit((net.client, net.port, 'test'), check_every=0.2)
        frame = H('F0 7D 53 05 68 07 64 00 01 00 04 00 F7')
        net.write(frame)
        check('ALSA: SysEx from a network port reaches the unit transport whole', wait(lambda: u.inbox and bytes(u.inbox[-1]) == frame), True)
        u.send(C.build('hello'))
        got = []
        wait(lambda: got.extend(net.read()) or got)
        check('ALSA: SysEx to the network port', b''.join(got), bytes(C.build('hello')))
        u.close()
        net.close()
    finally:
        bridge.close()
        daw.close()


class FakePorts:
    """The DAW port's client as RawLinker sees it: other clients' ports, and the connections made."""
    def __init__(self, ports): self.list, self.conn, self.fail = list(ports), [], set()
    def ports(self): return list(self.list)
    def exists(self, c, p): return any((c, p) == (x[0], x[1]) for x in self.list)
    def connect_to(self, c, p):
        if (c, p) in self.fail:
            raise Q.SeqError('connect to %d:%d: Device or resource busy' % (c, p))
        self.conn.append(('to', c, p))
    def connect_from(self, c, p): self.conn.append(('from', c, p))


def test_rawlink():
    said = []
    fp = FakePorts([(14, 0, 'Midi Through:Midi Through Port-0'), (28, 0, 'SamplePad Pro:SamplePad Pro MIDI 1')])
    rl = Q.RawLinker(fp, out=said.append, every=0.05)
    check('rawlink: no virmidi yet links nothing', rl.step(), [])
    check('rawlink: says once that it is missing', sum('no "VirMIDI" port' in t for t in said), 1)
    rl.step()
    check('rawlink: does not say it again', sum('no "VirMIDI" port' in t for t in said), 1)
    fp.list.append((40, 0, 'Virtual Raw MIDI 10-0:VirMIDI 10-0'))
    check('rawlink: links the virmidi port when it comes', rl.step(), [(40, 0)])
    check('rawlink: both ways', fp.conn, [('to', 40, 0), ('from', 40, 0)])
    rl.step()
    check('rawlink: links once', len(fp.conn), 2)
    fp.list.pop()
    check('rawlink: forgets a port that went', rl.step(), [])
    fp.list.append((41, 0, 'Virtual Raw MIDI 10-0:VirMIDI 10-0'))
    check('rawlink: links it again when it is back', rl.step(), [(41, 0)])
    fp.fail.add((42, 0)); fp.list.append((42, 0, 'Virtual Raw MIDI 11-0:VirMIDI 11-0'))
    check('rawlink: a failed link is said and retried later', (rl.step(), any('cannot link' in t for t in said)),
          ([(41, 0)], True))
    fp.fail.clear()
    rl.start()
    check('rawlink: the thread links it', wait(lambda: (42, 0) in rl.linked), True)
    rl.close()
    check('rawlink: the thread stops', rl.t.is_alive(), False)


if __name__ == '__main__':
    for t in (test_parser, test_bridge, test_seq_unit, test_choose, test_link, test_rawlink, test_alsa):
        t()
    print('ALL PASS' if not fails else '%d FAILED' % fails)
    sys.exit(1 if fails else 0)
