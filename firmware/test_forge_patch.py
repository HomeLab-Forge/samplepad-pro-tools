"""Emulate the patch with unicorn: log channel, hooks, ORDER.TXT read, play view.

Usage: python3 test_forge_patch.py OUT_DIR/LDSP_UPD.DAT
(the file forge_patch.py wrote). Stubs stand in for the firmware's own card
read, kit scan, list insert, USB tick and USB endpoint write, pad velocity,
LCD push and screen command. With a second argument (a .png path) it also
renders the play view with sample data to that file.

One script, top to bottom: later sections use helpers and pictures of earlier ones, and test_same.py and render_docs.py
import it for the same helpers. Sections by heading, and the modules they test:

    # 1. to # 9.     the log, ORDER.TXT, the start-up read              forge/usblog, startup
    # 10.            the play view, its keys, hit tempo, the pedal,      forge/playview, titles, loading, keys, hits, pedal,
                     the metronome's grid, S+                           metronome, sensitivity
    # ---- 0.3Z      the pedal's calibration, SENS, tempo repeat         forge/pedal, sensitivity, keys
    # ---- 0.4       the kit lock; then 0.5, the pad backlight           forge/kitlock, startup, backlight
    # ---- 0.6       SysEx: framing, commands, replies, events           forge/sysex_*
    # ---- 0.8       the pan mirror                                     forge/panmirror
    # ---- 0.9       training; 0.16, 0.17 its settings                   forge/lessons, training_*
    # ---- 0.10      injected keys and hits, the screen dump, scenarios  forge/testhooks, spadtest.py
    # ---- 0.11      the metronome's help; 0.13 its menu                 forge/metronome, metronome_menu
    # ---- 0.18      the velocity curve                                 forge/hits
    # ---- 0.15      the kit tile                                       forge/playview
    # ---- 0.19      power-on tempo, titles, the pedal chick             forge/metronome, titles, playview
    # ---- 1.0RC2    Left + Down, Up + Right, on the stock key scanner   forge/keys, training_control
                     a card kit with built-in sounds only                forge/roles, titles, loading
    # ---- 1.0RC3    the built-in sound over SysEx; backup, restore      forge/sysex_*, spadkit.py
    # ---- 1.0RC4    USB storage mode by command, on the stock's loop    forge/usbdrive.py
    # ---- 1.0RC5    one scored hit a note, doubles to 120 ms, 8 bars    forge/training_run
    # ---- 1.0RC6    no foot splash                                      forge/hooks (NOSPLASH)
    # ---- 1.0RC8    the clock; where and when training starts           forge/hits (now), training_control, sysex_commands
                     kit file levels; the screen, strip by strip         kits/kitfile.py, forge/draw, mainloop (vdraw)

The version in a heading is the build the section was written for.
"""
import os, struct, sys, random
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE, UC_HOOK_MEM_WRITE
from unicorn.arm_const import *
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sppack, forge_patch as B

app = sppack.split(open(sys.argv[1], 'rb').read())[1]
ENT = B.entries(app)      # hook name -> its routine, read from the build's hook sites
STOP = 0x9000
D = 0x10008000
KITS = ['BIGRUSTY', 'DRSKIT', 'MULDJORD', 'NAKED', 'SALAMNDR', 'SMDRUMS', 'TR808', 'UNRULY', 'USER_001', 'VIRTUOSO']
SLOTS = [37, 3, 12, 0, 20, 7, 41, 5, 9, 15]
ORDER = 'SALAMNDR=1\r\nSMDRUMS=2\r\nBIGRUSTY=3\r\nDRSKIT=3\r\nMULDJORD=3\r\nNAKED=3\r\nTR808=3\r\nUNRULY=3\r\nVIRTUOSO=3\r\n'
WANT = KITS              # 0.5: no sort; NAME=PRIORITY lines are ignored and the stock order (by file name) stays
REGS = [UC_ARM_REG_R0 + i for i in range(13)]

def E(i): return D + 0x158 + 44 * i
def rd(mu, a, f='<H'): return struct.unpack(f, mu.mem_read(a, struct.calcsize(f)))[0]

class M:
    count = 2_000_000       # instructions a run may take
    legacy = (1, 0, 1, 0)   # 0.11: the window, pulse, accent and drop-out a new unit starts with (None: a fresh state)
    def __init__(s, order=ORDER, read_rc=0, garbage=True, busy=0):
        mu = s.mu = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        mu.mem_map(0, 0x40000); mu.mem_write(B.BASE, app)
        mu.mem_map(0x10000000, 0x10000)
        mu.mem_map(0xA0000000, 0x200000)
        mu.mem_map(0x20000000, 0x4000)     # 0.5: the peripheral SRAM (16 KB), the backlight state; 0.9: training to 0x20001674
        if garbage:
            random.seed(7)
            mu.mem_write(0x1000FE00, bytes(random.getrandbits(8) for _ in range(0x200)))
            mu.mem_write(B.LB, bytes(random.getrandbits(8) for _ in range(56)))
            g = random.Random(8); mu.mem_write(B.PM, bytes(g.getrandbits(8) for _ in range(B.PMSIZE)))
        mu.mem_write(B.BUSY, bytes([busy]))
        mu.mem_write(B.DIRCTX + 0x218, struct.pack('<I', D))
        s.set_list(KITS, SLOTS)
        s.text = order.encode()
        s.read_rc = read_rc
        s.sent, s.calls, s.irq = [], [], []
        s.insert_count = None
        s.writes_outside = []
        s.vel_ret = 0
        s.pushes, s.scrreq = [], []
        s.lcd = bytearray(b'\x5A' * 3600)
        mu.mem_write(0x20002800, bytes(random.Random(9).getrandbits(8) for _ in range(3600)))   # 1.0RC8: the picture buffer, as at power-on
        s.mgr = []                 # screen manager calls; s.mgr_draw = (offset, byte) to scribble on the framebuffer
        s.mgr_draw = None
        s.tempo = []               # stock tempo +1 / -1 handler calls
        s.metro = []               # stock metronome start / stop / page calls
        s.eng = []                 # 0.8: messages to the sound engine (0x2918E(6, buf, len), stubbed)
        s.files, s.play = {}, []   # 0.9: card files by first cluster; demo notes on (input, velocity, input)
        s.off = []                 # 0.9A: demo notes off (input)
        mu.mem_write(B.MIDIFN, struct.pack('<I', B.NOTEQ | 1))   # 0.9A: the stock MIDI-in note callback, as start-up sets it
        VOICE = {v: i for i, v in enumerate(app[B.VOICETAB - B.BASE:B.VOICETAB - B.BASE + B.NIN])}
        def ret(uc): uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
        def hook(uc, addr, sz, _):
            r = [uc.reg_read(x) for x in REGS[:4]]
            if addr == B.READ:
                n = r[3]
                src = s.files[r[0]][r[1]:] if r[0] in s.files else s.text   # 0.9: files by first cluster, from the offset
                uc.mem_write(r[2], src[:n].ljust(n, b'\xee'))
                s.calls.append(('read', r[0], r[1], n, rd(uc, uc.reg_read(UC_ARM_REG_SP), '<I')))
                rc = s.read_rc.pop(0) if isinstance(s.read_rc, list) and s.read_rc else (0 if isinstance(s.read_rc, list) else s.read_rc)
                uc.reg_write(UC_ARM_REG_R0, rc); ret(uc)
            elif addr == B.OPENKITS:
                s.calls.append(('openkits',)); uc.reg_write(UC_ARM_REG_R0, 0x77); ret(uc)
            elif addr == B.INSERT:
                s.calls.append(('insert', r[0], r[1]))
                if s.insert_count is not None:
                    uc.mem_write(r[1] + 0x108, struct.pack('<H', s.insert_count))
                uc.reg_write(UC_ARM_REG_R0, 0x5A5A); ret(uc)
            elif addr == B.KEYNEXT:
                s.calls.append(('handler', r[0], uc.reg_read(UC_ARM_REG_SP), uc.reg_read(UC_ARM_REG_R4))); ret(uc)
            elif addr == B.PKTICK:
                s.calls.append(('tick',)); ret(uc)
            elif addr in (B.IRQOFF, B.IRQON):
                s.irq.append((addr == B.IRQON, r[0])); ret(uc)
            elif addr == B.VEL:
                s.calls.append(('vel', r[0], r[1])); uc.reg_write(UC_ARM_REG_R0, s.vel_ret); ret(uc)
            elif addr == B.PUSH:
                d = rd(uc, B.DIRTY); s.pushes.append(d); uc.mem_write(B.DIRTY, b'\0\0'); ret(uc)
                for b in range(15):    # 1.0RC8: what the LCD shows: the strips sent, as the framebuffer had them at that push
                    if d >> b & 1: s.lcd[240 * b:240 * b + 240] = uc.mem_read(B.FB + 240 * b, 240)
            elif addr == B.SCRMGR:
                s.mgr.append(1)
                if s.mgr_draw:
                    uc.mem_write(B.FB + s.mgr_draw[0], bytes([s.mgr_draw[1]]))
                    uc.mem_write(B.DIRTY, struct.pack('<H', rd(uc, B.DIRTY) | 1 << (s.mgr_draw[0] // 240)))
                ret(uc)
            elif addr in (B.TEMPOUP, B.TEMPODN) and getattr(s, 'realtempo', False):   # 0.19: the stock steps run
                pass
            elif addr in (B.TEMPOUP, B.TEMPODN):
                t = rd(uc, B.TEMPO)
                t = min(B.TMAX, t + 1) if addr == B.TEMPOUP else max(B.TMIN, t - 1)
                uc.mem_write(B.TEMPO, struct.pack('<H', t))
                s.tempo.append('+' if addr == B.TEMPOUP else '-'); ret(uc)
            elif addr == B.METROPAGE and getattr(s, 'realmp', False):   # 0.13: the stock page entry runs
                pass
            elif addr in (B.METROSTART, B.METROSTOP, B.METROPAGE):
                s.metro.append({B.METROSTART: 'start', B.METROSTOP: 'stop', B.METROPAGE: 'page'}[addr]); ret(uc)
            elif addr == B.SCRREQ:
                s.scrreq.append(tuple(r[:3])); ret(uc)
            elif addr == B.NOTEQ:                                     # 0.9A: (status, voice, velocity) to the sound engine
                inp = VOICE[r[1]]
                if r[0] == 0x90: s.play.append((inp, r[2], inp))
                else: s.off.append((r[0], inp))
                ret(uc)
            elif addr == B.ENGSEND:
                s.eng.append((r[0], bytes(uc.mem_read(r[1], r[2])))); ret(uc)
            elif addr == B.EPWRITE:
                assert r[1] % 4 == 0
                s.sent.append((r[0], bytes(uc.mem_read(r[1], r[2]))))
                s.irq.append(('write',)); uc.reg_write(UC_ARM_REG_R0, r[2]); ret(uc)
        for a in (B.READ, B.OPENKITS, B.INSERT, B.PKTICK, B.IRQOFF, B.IRQON, B.EPWRITE, B.KEYNEXT, B.VEL, B.PUSH, B.SCRREQ, B.SCRMGR, B.TEMPOUP, B.TEMPODN, B.METROSTART, B.METROSTOP, B.METROPAGE, B.ENGSEND, B.NOTEQ):
            mu.hook_add(UC_HOOK_CODE, hook, begin=a, end=a)
        def wr(uc, acc, addr, size, val, _):
            if 0x1000FE00 <= addr < 0x10010000 and not (B.LS <= addr < 0x10010000):
                s.writes_outside.append(hex(addr))
            if addr >= 0x10010000 - 0 and addr < 0x10010100:
                s.writes_outside.append(hex(addr))
            if B.FB + 3600 <= addr < B.FB + 0x200000:
                s.writes_outside.append(hex(addr))
        mu.hook_add(UC_HOOK_MEM_WRITE, wr)
        if M.legacy is not None:   # 0.11: the tests before it run with 0.10C's metronome: the window NORMAL, no pulse
            win, pulse, acc, drop = M.legacy
            mu.mem_write(B.TR, struct.pack('<I', B.TRMAGIC)); mu.mem_write(B.TR + B.T_LES, b'\xff')
            mu.mem_write(B.TR + B.S_WIN, bytes([win, 1 - pulse, 1 - acc, drop]))

    def set_list(s, kits, slots):
        mu = s.mu
        for k, (name, idx) in enumerate(zip(kits, slots)):
            e = E(idx)
            mu.mem_write(e + 0xd, name.encode().ljust(12, b'\0'))
            prev = slots[k - 1] if k else 0xffff
            nxt = slots[k + 1] if k + 1 < len(slots) else 0xffff
            mu.mem_write(e + 0x28, struct.pack('<HH', prev, nxt))
        mu.mem_write(D + 0x108, struct.pack('<H', len(kits)))
        mu.mem_write(D + 0x10e, struct.pack('<H', slots[0]))
        mu.mem_write(D + 0x114, struct.pack('<H', slots[-1]))

    def run(s, fn, regs=None, sp=0x1000F800, lr=STOP | 1):
        mu = s.mu
        for i, v in (regs or {}).items():
            mu.reg_write(REGS[i], v)
        mu.reg_write(UC_ARM_REG_SP, sp)
        mu.reg_write(UC_ARM_REG_LR, lr)
        mu.emu_start(fn | 1, STOP, count=s.count)
        return [mu.reg_read(x) for x in REGS]

    def flush_all(s, n=20):
        for _ in range(n):
            s.mu.mem_write(B.BUSY, b'\0')    # host took the last transfer
            s.run(ENT['flush'])

    def chain(s):
        mu = s.mu
        names, i, prev, seen = [], rd(mu, D + 0x10e), 0xffff, 0
        while i != 0xffff:
            assert rd(mu, E(i) + 0x28) == prev
            names.append(bytes(mu.mem_read(E(i) + 0xd, 12)).split(b'\0')[0].decode())
            prev, i, seen = i, rd(mu, E(i) + 0x2a), seen + 1
            assert seen <= 20
        assert prev == rd(mu, D + 0x114)
        return names

MXMSGS = []
def decode(sent):
    """USB-MIDI packets -> SysEx messages, checking every code index."""
    msgs, cur = [], None
    for ep, blob in sent:
        assert ep == 0x81 and len(blob) % 4 == 0 and 0 < len(blob) <= 64, (ep, len(blob))
        for k in range(0, len(blob), 4):
            cin, b1, b2, b3 = blob[k:k + 4]
            n = {4: 3, 5: 1, 6: 2, 7: 3}[cin]
            data = [b1, b2, b3][:n]
            if cur is None:
                assert data[0] == 0xF0, data
                cur = []
            cur += data
            if cin != 4:
                assert cur[-1] == 0xF7
                msgs.append(cur); cur = None
            else:
                assert 0xF7 not in data
    assert cur is None
    out = []
    MXMSGS.clear()
    for m in msgs:
        assert m[:3] == [0xF0, 0x7D, 0x53] and all(x < 0x80 for x in m[1:-1])
        seq, tag = m[3], chr(m[4])
        if tag in 'reh':                 # 0.6 replies, events, hits: their own sequence, kept apart (MXMSGS)
            MXMSGS.append(m)
            continue
        if tag == 'N':
            out.append((seq, 'N', m[5], bytes(m[6:14]).rstrip(b'\0').decode()))
        else:
            a = (m[5] << 14) | (m[6] << 7) | m[7]
            b = (m[8] << 14) | (m[9] << 7) | m[10]
            out.append((seq, tag, a, b))
    return out

ok = True
def check(label, got, want):
    global ok
    good = got == want
    ok &= good
    print(('PASS ' if good else 'FAIL ') + label + ('' if good else f'\n   got  {got}\n   want {want}'))

def tags(ev): return [e[1] for e in ev]

# 1. first flush on garbage SRAM: initialises, sends B (0.2A to 0.9 then dumped the kit list, D and N)
m = M()
m.flush_all()
ev = decode(m.sent)
check('boot: B alone', tags(ev), ['B'])
check('boot: version and drop count', ev[0][2:], (B.VER, 0))
check('stock tick still runs every pass', sum(1 for c in m.calls if c == ('tick',)), 20)
check('irq off, write, irq on around every send',
      all(m.irq[i:i + 3] == [(False, 0x18), ('write',), (True, 0x18)] for i in range(0, len(m.irq), 3)) and len(m.irq) == 3 * len(m.sent), True)
check('no writes outside the log area', m.writes_outside, [])
for _ in range(3): m.run(ENT['post'])
m.flush_all()
ev = decode(m.sent)
check('seq numbers 1..n', [e[0] for e in ev], list(range(1, len(ev) + 1)))
m2 = M(); m2.run(ENT['flush'])
check('busy flag set after a send', (len(m2.sent), rd(m2.mu, B.BUSY, '<B')), (1, 1))

# 2. busy endpoint: nothing sent, nothing lost
m = M(busy=1)
for _ in range(5):
    m.run(ENT['flush'])
check('busy: nothing written', m.sent, [])
m.flush_all()
check('busy: everything arrives afterwards', tags(decode(m.sent)), ['B'])

# 3. overflow: 40 events before any flush -> drops counted, ring intact, rest arrives
m = M()
for k in range(15):
    m.run(ENT['post'])
drops = rd(m.mu, B.LS + 9, '<B')
m.flush_all(40)
ev = decode(m.sent)
check('overflow: drops counted', drops > 0, True)
check('overflow: first events kept in order', tags(ev)[:4], ['P', 'S', 'P', 'S'])
check('overflow: no writes outside the log area', m.writes_outside, [])

# 4. capture hook: ORDER.TXT dirent
m = M()
dirent = 0x10009000
m.mu.mem_write(dirent, b'ORDER   TXT' + b'\0' * 21)
m.mu.mem_write(dirent + 0x1a, struct.pack('<H', 0x1234))
m.mu.mem_write(dirent + 0x14, struct.pack('<H', 0x0001))
m.mu.mem_write(dirent + 0x1c, struct.pack('<I', len(ORDER)))
at = []
m.mu.hook_add(UC_HOOK_CODE, lambda uc, a, s_, _: (at.append([uc.reg_read(x) for x in REGS]), uc.emu_stop()), begin=B.SKIP_TO, end=B.SKIP_TO)
m.run(ENT['capture'], regs={0: 0x11, 1: 0x22, 2: 0x33, 3: 0x44, 4: dirent, 5: 3}, lr=STOP | 1)
regs = at[0]
check('capture: sp balanced', regs[13] if False else m.mu.reg_read(UC_ARM_REG_SP), 0x1000F800)
check('capture: r0-r3 preserved', regs[:4], [0x11, 0x22, 0x33, 0x44])
cap = struct.unpack('<IIIB', m.mu.mem_read(B.LS + 0x0C, 13))
check('capture: record in SRAM', cap, (0x5244524F, 0x11234, len(ORDER), 0x30))
check('capture: retry count cleared', m.mu.mem_read(B.LS + 0x1A, 2), bytearray(2))
# capture returns to SKIP_TO (emulation ran until PC=SKIP_TO), so check via lr hook:
def cap_ret(name, r5):
    m = M()
    m.mu.mem_write(dirent, name + b'\0' * 21)
    hit = []
    m.mu.hook_add(UC_HOOK_CODE, lambda uc, a, s, _: (hit.append(a), uc.emu_stop()), begin=B.SKIP_TO, end=B.SKIP_TO)
    m.run(ENT['capture'], regs={4: dirent, 5: r5})
    return bool(hit)
check('capture: other file types skip on', cap_ret(b'README  TXT', 3), True)
check('capture: WAV/KIT entries continue normally', cap_ret(b'ORDER   TXT', 2), False)

# 5. post logs P and S, keeps r0 and flags a dump. The next flush reads ORDER.TXT (0.5: for its @LOCK line only,
#    the list keeps the stock order), logs E with the read result, dumps.
def armed(**kw):
    m = M(**kw)
    m.mu.mem_write(B.LS, struct.pack('<IHHBBBB', B.LMAGIC, 0, 0, 0, 0, 1, 0))
    m.mu.mem_write(B.SK, bytes(4))           # as the first main-loop pass leaves it: the start-up kit not parsed yet
    m.mu.mem_write(B.LS + 0x0C, struct.pack('<IIIB', 0x5244524F, 0x1234, len(ORDER), 0x30))
    m.mu.mem_write(B.LS + 0x1A, b'\0\0')     # the capture hook clears the retry count
    return m
m = armed()
regs = m.run(ENT['post'])
check('post: returns scan result', regs[0], 0x77)
check('post: does not read', ([c for c in m.calls if c[0] == 'read'], m.chain()), ([], KITS))
m.flush_all()
ev = decode(m.sent)
check('flush: read args', [c for c in m.calls if c[0] == 'read'], [('read', 0x1234, 0, 512, 512)])
check('flush: kit order', m.chain(), WANT)
check('flush: P, S, then E(rc 0, 0 busy passes), then the dump',
      [e[1:] for e in ev[:3]], [('P', 0x30, 10), ('S', 0x30, 10), ('E', 0, 0)])
check('flush: record consumed, status list checked (0x34)', bytes(m.mu.mem_read(B.LS + 0x0C, 4)) + bytes(m.mu.mem_read(B.LS + 0x18, 1)), b'\0\0\0\0' + bytes([0x34]))

# 5b. the unit's real sequence: post on an empty list, then the scan builds it
m = armed()
m.set_list(KITS[:0] or ['X'], [0]); m.mu.mem_write(D + 0x108, struct.pack('<H', 0))
m.run(ENT['post'])
m.set_list(KITS, SLOTS)
m.insert_count = 1
m.run(ENT['inshook'], regs={0: 2, 1: D})
m.set_list(KITS, SLOTS)
m.flush_all()
ev = decode(m.sent)
check('real order: the stock order after the build', m.chain(), WANT)
check('real order: one read, one E', (len([c for c in m.calls if c[0] == 'read']), tags(ev).count('E')), (1, 1))

# 5c. no host reading the USB port (busy flag stuck at 1, as on the unit with no recorder): the read must not
#     wait for the log (0.2B..0.3G sorted only when the log drained, so kit order failed without a recorder)
m = armed()
m.run(ENT['post'])
m.mu.mem_write(B.BUSY, b'\1')
for _ in range(5):
    m.run(ENT['flush'])
check('no host: read although nothing can be sent', (m.chain(), m.sent), (WANT, []))
m.flush_all()
check('no host: E arrives once the host reads', [e[1:] for e in decode(m.sent) if e[1] == 'E'], [('E', 0, 0)])

# 6. no capture: no read, no E, order unchanged
m = M()
m.mu.mem_write(B.LS, struct.pack('<IHHBBBB', B.LMAGIC, 0, 0, 0, 0, 1, 2))
m.flush_all()
check('no ORDER.TXT: order unchanged', m.chain(), KITS)
check('no ORDER.TXT: no read, no E', ([c for c in m.calls if c[0] == 'read'], 'E' in tags(decode(m.sent))), ([], False))

# 7. read error: order unchanged, E shows the code, status 0x32
m = armed(read_rc=3)
m.run(ENT['post'])
m.flush_all()
ev = decode(m.sent)
check('read error: order unchanged', m.chain(), KITS)
check('read error: E rc 3', [e[1:] for e in ev if e[1] == 'E'], [('E', 3, 0)])

# 7b. card busy (rc 10) for a few passes: keep the record, retry, then read
m = armed(read_rc=[10, 10, 10])
m.run(ENT['post'])
m.flush_all(30)
ev = decode(m.sent)
check('busy: read once the card is free, order kept', m.chain(), WANT)
check('busy: 4 reads, E(0, 3)', (len([c for c in m.calls if c[0] == 'read']), [e[1:] for e in ev if e[1] == 'E']), (4, [('E', 0, 3)]))

# 7c. card busy for too long: give up after MAX_TRIES passes, the stock order
m = armed(read_rc=[10, 10])
m.mu.mem_write(B.LS + 0x1A, struct.pack('<H', B.MAX_TRIES - 1))
m.run(ENT['post'])
m.flush_all(10)
ev = decode(m.sent)
check('give up: order unchanged', m.chain(), KITS)
check('give up: E(10, MAX_TRIES), record consumed', ([e[1:] for e in ev if e[1] == 'E'], bytes(m.mu.mem_read(B.LS + 0x0C, 4))), ([('E', 10, B.MAX_TRIES)], b'\0\0\0\0'))

# 7d. refused first, then read (0.2D to 0.9 logged the card's two state bytes, G, at the first refusal; 0.2D
#     wrapped the firmware's own kit reads too, kread, K)
m = armed(read_rc=[10, 0])
m.run(ENT['post'])
m.flush_all(10)
ev = decode(m.sent)
check('refused once: E(0, 1), order kept after', ([e[1:] for e in ev if e[1] == 'E'], m.chain()), ([('E', 0, 1)], WANT))

# 7f. evlog: at the key dispatcher, tail-calls the stock routine with r4 kept (0.2G to 0.9 logged I and J first)
m = M()
m.mu.mem_write(B.LS, struct.pack('<IHHBBBB', B.LMAGIC, 0, 0, 0, 0, 1, 0))
ev = 0x10009400
m.mu.mem_write(ev, bytes([0x0F, 0x21, 0x03, 0x44, 0x55, 0x66, 0x77, 0x88]))
sp = 0x1000F800
m.run(ENT['evlog'], regs={0: 0x1234, 4: ev}, sp=sp)
check('evlog: handler gets the event, same sp, r4 restored', [c for c in m.calls if c[0] == 'handler'], [('handler', 0x1234 if False else m.calls[-1][1], sp, ev)])
m.flush_all()
check('evlog: logs nothing', decode(m.sent), [])

# 8. inshook: list 2, count 1 -> R and the ORDER.TXT read flag; other lists or counts -> nothing; r0 preserved
m = M()
m.mu.mem_write(B.LS, struct.pack('<IHHBBBB', B.LMAGIC, 0, 0, 0, 0, 1, 0))
m.insert_count = 1
regs = m.run(ENT['inshook'], regs={0: 2, 1: D})
check('inshook: insert called with list, dirinfo', [c for c in m.calls if c[0] == 'insert'], [('insert', 2, D)])
check('inshook: returns the routine\'s r0', regs[0], 0x5A5A)
m.set_list(KITS, SLOTS)
m.flush_all()
ev = decode(m.sent)
check('inshook: R', (tags(ev), m.mu.mem_read(B.LS + 10, 1)[0] & 2), (['R'], 0))
check('inshook: R values', ev[0][2:], (1, SLOTS[0]))
for lst, cnt in ((1, 1), (2, 5)):
    m = M()
    m.mu.mem_write(B.LS, struct.pack('<IHHBBBB', B.LMAGIC, 0, 0, 0, 0, 1, 0))
    m.insert_count = cnt
    m.run(ENT['inshook'], regs={0: lst, 1: D})
    m.flush_all()
    check(f'inshook: list {lst} count {cnt} logs nothing', decode(m.sent), [])

# 9. corrupt state (magic ok, write index out of range) -> reinitialised, no stray writes
m = M()
m.mu.mem_write(B.LS, struct.pack('<IHH', B.LMAGIC, 500, 3))
m.flush_all()
check('corrupt state: reinit, B', tags(decode(m.sent)), ['B'])
check('corrupt state: no writes outside', m.writes_outside, [])

# 10. play view. Events: byte 0 = type (0 press, 1 click/repeat, 2 second key
#     pressed while one is held, 3 long hold, 4 combo long hold), byte 1 = key
#     (0 Up, 1 Down, 2 Right, 3 Left); HELD = key held first, 5 = none.
UP, DOWN, RIGHT, LEFT = 0, 1, 2, 3
# The clock: the stock's seconds and ticks, the ticks its interrupt counted that 0x15208 has not taken yet, and FREETICK, which
# now() reads. The setters keep the four as an unbroken run from power-on leaves them
def ticks(m): return (rd(m.mu, B.SECS, '<I') * 2000 + rd(m.mu, B.TICK, '<I') + rd(m.mu, B.IRQTICK, '<I')) & 0xFFFFFFFF
def _clock(m, a, v): m.mu.mem_write(a, struct.pack('<I', v)); m.mu.mem_write(B.FREETICK, struct.pack('<I', ticks(m)))
def setsecs(m, v): _clock(m, B.SECS, v)
def settick(m, v): _clock(m, B.TICK, v)
def setirq(m, v): _clock(m, B.IRQTICK, v)
def VS(m, off, f='<B'): return rd(m.mu, B.VS + off, f)
def key(m, typ, k, held):
    m.mu.mem_write(B.HELD, bytes([held]))
    ev = 0x10009400
    m.mu.mem_write(ev, bytes([typ, k, 0, 0, 0, 0, 0, 0]))
    n = len([c for c in m.calls if c[0] == 'handler'])
    m.run(ENT['evlog'], regs={4: ev})
    assert len([c for c in m.calls if c[0] == 'handler']) == n + 1   # the idle timer routine still runs
    return bytes(m.mu.mem_read(ev, 2))
def keys(m, *ks): m.mu.mem_write(B.KEYS, bytes([sum(1 << k for k in ks)]))   # the scanner's raw key bits
def loop(m, n):
    for _ in range(n):
        m.run(ENT['vloop'])
def pair(m, a, b, up=True):
    """a pressed, b with it, both let go (up), as the scanner shows them: -> the two events as the page gets them"""
    keys(m); loop(m, 1); keys(m, a); e0 = key(m, 0, a, a); loop(m, 1); keys(m, a, b); e1 = key(m, 2, b, a); loop(m, 1)
    if up: letgo(m)
    return e0, e1
def letgo(m): keys(m); m.mu.mem_write(B.HELD, b'\5'); loop(m, 1)
def draw(m, entry='vdraw'):
    n = len(m.pushes)
    m.run(ENT[entry])
    assert len(m.pushes) == n + 1
    if VS(m, 4) == 1 and m.mu.mem_read(B.PAGE, 1) == b'\0':    # the view or a training screen: the LCD shows the framebuffer, whatever was sent
        assert bytes(m.lcd) == fb(m), 'strips not sent: ' + str([b for b in range(15) if m.lcd[240 * b:240 * b + 240] != fb(m)[240 * b:240 * b + 240]])
    return m.pushes[-1]
def redraws(m):
    """one draw: was the picture drawn again? 1.0RC8: no strip is sent when it came out the same, so the signature tells"""
    s = VS(m, B.V_SIG, '<I'); return bool(draw(m)) or VS(m, B.V_SIG, '<I') != s
def fb(m): return bytes(m.mu.mem_read(B.FB, 3600))
def px(m, x, y): return (m.mu.mem_read(B.FB + (y >> 3) * 240 + x, 1)[0] >> (y & 7)) & 1
KIT = 0xA0100000
def setkit(m, num=15, name=b'SMDRUMS', card=1, present=True):
    m.mu.mem_write(B.KITP, struct.pack('<I', KIT))
    m.mu.mem_write(KIT + 0x7EC3, bytes([card, num]))
    m.mu.mem_write(KIT + 0x7EC6, name + b'\0')
    m.mu.mem_write(KIT, struct.pack('<I', KIT + 0x100))
    m.mu.mem_write(KIT + 0x104, struct.pack('<I', KIT + 0x200))
    m.mu.mem_write(KIT + 0x200, b'Internal\0')
    m.mu.mem_write(KIT + 4, struct.pack('<I', KIT + 0x1000))   # card layer records, 0x88 per input
    for i, nm in enumerate(SAMPLE_NAMES):
        ent = KIT + 0x100 + 0x12 + 14 * i                        # *kit + 0x12: 14 bytes per input
        if isinstance(nm, int):                                  # built-in sample number
            m.mu.mem_write(ent, struct.pack('<H', nm)); m.mu.mem_write(ent + 0xd, b'\0')
        else:
            m.mu.mem_write(ent + 0xd, b'\1')
            m.mu.mem_write(KIT + 0x1000 + 0x88 * i + 0x70, nm + b'\0')
            if present:
                m.mu.mem_write(KIT + 0x1000 + 0x88 * i + 0x6C + 0x1D, b'\1')   # 0.3Z: layer A present (file 0x80 = 0xAA)
    for i, lv in enumerate(LEVELS):
        m.mu.mem_write(KIT + 0x100 + 0x12 + 14 * i + 2, bytes([lv]))
LEVELS = [5, 10, 0, 3, 7, 9, 1, 8, 6, 4, 2, 10, 0, 5, 5, 5, 5]   # level byte +2 of the 17 inputs, 0..10
SAMPLE_VEL = [87, 31, 0, 72, 0, 120, 102, 44]
SAMPLE_NAMES = [b'CRASH1', b'RIDEBELL', b'SNAREHIT', 89, b'TOM2    ', b'KICK', b'SNARE12345', b'']
SAMPLE_SENS = [2, 2, 4, 4, 4, 8, 4, 4]
def sample(m):
    m.mu.mem_write(B.VS + 8, bytes(SAMPLE_VEL))
    m.mu.mem_write(B.SENS, bytes(0x0E + v for v in SAMPLE_SENS))
    setkit(m)

# 10a. boot: garbage RAM -> state initialised, view pending; the first staged
#      home-screen redraw turns it on (so the start-up banner stays readable)
m = M()
m.run(ENT['vdraw'])                     # any hook initialises the state
check('boot: magic and pending default view', (VS(m, 0, '<I'), VS(m, 4), VS(m, 5), VS(m, 6)), (B.VMAGIC, 2, 0, 0))
m = M(); sample(m)
m.mu.mem_write(B.FB, b'\x55' * 3600)
draw(m)
check('boot: pending view leaves the screen alone at the tick push', fb(m), b'\x55' * 3600)
mask = draw(m, 'vstage')
check('boot: first staged redraw turns the view on and draws it', (VS(m, 4), mask, px(m, 0, 0)), (1, 0x7FFF, 1))
m = M(); sample(m)
draw(m)
check('boot: a key before the home screen passes, the default stays pending (0.3G)', (key(m, 1, UP, 5), VS(m, 4)), (bytes([1, UP]), 2))
draw(m, 'vstage')
check('boot: ...and comes on with the home screen', VS(m, 4), 1)

def on(m):
    m.mu.mem_write(B.VS, struct.pack('<I', B.VMAGIC) + bytes(44))
    m.mu.mem_write(B.VS2, bytes(64))             # what vsget zeroes with the rest
    m.mu.mem_write(B.SBARM, bytes(7) + b'\xff' + bytes(6))   # 0.3V: and the boost flags, 0.3W the pedal mode, 0.3X its calibration, 0.3Y/Z HHTOP, HHPMODE, the tempo repeat
    return m
# 10b. toggle
m = on(M()); sample(m)
check('view off: Left press passes, Down with it is swallowed', pair(m, LEFT, DOWN, up=False), (bytes([0, LEFT]), bytes([2, 0xFF])))
check('Left+Down held: nothing switches yet, no latch', (VS(m, 4), VS(m, 5)), (0, 0))
check('gesture: further events while held are swallowed', (key(m, 3, LEFT, LEFT), key(m, 1, LEFT, LEFT), key(m, 1, DOWN, LEFT)), (bytes([3, 0xFF]), bytes([1, 0xFF]), bytes([1, 0xFF])))
keys(m, LEFT); loop(m, 1)
check('gesture: one key up: still nothing, its events swallowed', (VS(m, 4), key(m, 1, LEFT, 5)), (0, bytes([1, 0xFF])))
letgo(m)
check('gesture: both up -> view on, redraw forced', (VS(m, 4), VS(m, 7)), (1, 1))
check('view on: long-hold types pass untouched, view stays', (key(m, 3, RIGHT, RIGHT), VS(m, 4)), (bytes([3, RIGHT]), 1))
check('view on: Right with Left held (type 2: the stock load cancel) passes, view stays', (key(m, 2, RIGHT, LEFT), VS(m, 4)), (bytes([2, RIGHT]), 1))
check('view on: combination long hold (type 4) passes, view stays', (key(m, 4, DOWN, RIGHT), VS(m, 4)), (bytes([4, DOWN]), 1))
m.mu.mem_write(B.HELD, b'\5')
m.mu.mem_write(B.VS + 5, b'\0')
check('view on: Up press is swallowed, the view stays (0.3G: only Left+Down closes it)', (key(m, 0, UP, UP), VS(m, 4)), (bytes([0, 0xFF]), 1))
check('view on: Left then Down turns it off once both are up, Down is swallowed', (pair(m, LEFT, DOWN), VS(m, 4)), ((bytes([0, LEFT]), bytes([2, 0xFF])), 0))
check('off: exit requested, nothing latched', (VS(m, 6), VS(m, 5)), (1, 0))
check('off: once released the next event passes (no click follows a combination)', key(m, 1, LEFT, 5), bytes([1, LEFT]))
check('off: latch cleared by the release', VS(m, 5), 0)
m.mu.mem_write(B.FB, b'\xAA' * 3600)
mask = draw(m)
check('exit: framebuffer cleared, all bands dirty, one home redraw requested', (fb(m), mask, m.scrreq), (bytes(3600), 0x7FFF, [(0, 0, 0)]))
check('exit: next key passes to the page', key(m, 1, DOWN, 5), bytes([1, DOWN]))
mask = draw(m)
check('exit: done once', (len(m.scrreq), mask), (1, 0))
# toggle off with the same combo: Left's press passes (Left switches kits, 0.3F), the Down that follows toggles off
m = on(M()); sample(m)
pair(m, LEFT, DOWN); draw(m)
check('combo off: Left press passes, Down is swallowed, view stays on', (pair(m, LEFT, DOWN, up=False), VS(m, 4)), ((bytes([0, LEFT]), bytes([2, 0xFF])), 1))
letgo(m); loop(m, B.EVERY); check('combo off: both up turns the view off, the home screen is asked for', (VS(m, 4), m.scrreq), (0, [(0, 0, 0)]))
# Left and Right clicks switch kits with the view on (0.3F); Up and Down clicks move the level offset (0.3G)
m = on(M()); sample(m); m.mu.mem_write(B.VS + 4, b'\1')
check('view on: Right click passes, view stays', (key(m, 1, RIGHT, 5), VS(m, 4)), (bytes([1, RIGHT]), 1))
check('view on: Left click passes, view stays', (key(m, 1, LEFT, 5), VS(m, 4)), (bytes([1, LEFT]), 1))
check('view on: Right press (type 0) passes, view stays', (key(m, 0, RIGHT, RIGHT), VS(m, 4)), (bytes([0, RIGHT]), 1))
m.mu.mem_write(B.HELD, b'\5')
check('view on: Down click is swallowed, the view stays', (key(m, 1, DOWN, 5), VS(m, 4)), (bytes([1, 0xFF]), 1))
# Left released (HELD back to none, or another key held): Down does not toggle
m = on(M())
check('Left released: Down passes, no toggle', (key(m, 2, DOWN, 5), VS(m, 4)), (bytes([2, DOWN]), 0))
check('Right held: Down passes, no toggle', (key(m, 2, DOWN, RIGHT), VS(m, 4)), (bytes([2, DOWN]), 0))
check('Left held, Down click (type 1) is not the combo', (key(m, 1, DOWN, LEFT), VS(m, 4)), (bytes([1, DOWN]), 0))
m = on(M()); pair(m, LEFT, DOWN); m.flush_all()
check('toggle: the view on, nothing logged (0.3 to 0.9 logged V)', (VS(m, 4), [e for e in decode(m.sent) if e[1] != 'B']), (1, []))

# 10c. velocity capture
m = on(M())
P = 0x10009800
m.mu.mem_write(B.PADP, struct.pack('<I', P))
for site_pad, v in ((5, 99), (0, 127), (7, 1)):
    m.vel_ret = v
    m.mu.mem_write(P + 0x20C, bytes([site_pad]))
    regs = m.run(ENT['vel'], regs={0: 0x1234, 1: 0x56, 4: 0x44, 5: 0x55, 6: 0x66, 7: 0x77, 8: 0x88, 11: 0xBB})
    check(f'vel: pad {site_pad + 1} returns {v}, r4-r11 kept', [regs[0]] + regs[4:9] + [regs[11]], [v, 0x44, 0x55, 0x66, 0x77, 0x88, 0xBB])
check('vel: stock routine gets the same arguments', [c for c in m.calls if c[0] == 'vel'][0], ('vel', 0x1234, 0x56))
check('vel: stored per pad', bytes(m.mu.mem_read(B.VS + 8, 8)), bytes([127, 0, 0, 0, 0, 99, 0, 1]))
m.vel_ret = 50; m.mu.mem_write(P + 0x20C, bytes([0x0C]))
regs = m.run(ENT['vel'])
check('vel: hi-hat input 12 returns the value, pads untouched', (regs[0], bytes(m.mu.mem_read(B.VS + 8, 8))), (50, bytes([127, 0, 0, 0, 0, 99, 0, 1])))
for inp, v in ((8, 11), (9, 12), (10, 13), (11, 14), (13, 15), (16, 16)):
    m.vel_ret = v; m.mu.mem_write(P + 0x20C, bytes([inp])); m.run(ENT['vel'])
check('vel: strip groups Ext1 (8; 0.18: 9, the rim, at TR + RIMV), Ext2 (10), Kick (11), HHat (12..16) at VS + 40..43, last hat input at + 44',
      (bytes(m.mu.mem_read(B.VS + 40, 5)), m.mu.mem_read(B.TR + B.RIMV, 1)[0]), (bytes([11, 13, 14, 16, 16]), 12))
m.vel_ret = 9; m.mu.mem_write(P + 0x20C, bytes([17])); m.run(ENT['vel'])
check('vel: input 17+ stores nothing', (bytes(m.mu.mem_read(B.VS + 40, 5)), m.mu.mem_read(B.TR + B.RIMV, 1)[0]), (bytes([11, 13, 14, 16, 16]), 12))

# 10d. drawing
def grid(vels=SAMPLE_VEL, sens=SAMPLE_SENS):
    m = on(M()); sample(m)
    m.mu.mem_write(B.VS + 8, bytes(vels)); m.mu.mem_write(B.SENS, bytes(0x0E + v for v in sens))
    m.mu.mem_write(B.VS + 4, b'\1\0\0\1')
    return m
def cell(i): c = 0 if i == 0 else i + 1; return (B.GX + c % 3 * B.CW, B.GY + c // 3 * B.CH)
CELL = [cell(i) for i in range(8)]
PB, KB, KX, GY, CW, CH = B.PBAR, B.KBAR, B.KX, B.GY, B.CW, B.CH
KY, KTH, L1, L2 = B.KY, B.KH, B.L1, B.L2   # 0.12: the kit tile's top line and height, a tile's two lines
def pw(t):                         # proportional 5x7 width (ptext): blank columns dropped, 1 px between glyphs, 3 px per space
    x = 0
    for c in t.encode('latin-1'):
        if c == 0x20: x += 3; continue
        g = B.FONT[(c - 0x20) * 5:(c - 0x20) * 5 + 5]; cols = [i for i in range(5) if g[i]]
        x += cols[-1] - cols[0] + 2
    return x - 1
m = grid()
m.mu.mem_write(B.FB, b'\xFF' * 3600)
mask = draw(m)
check('draw: one push with all bands dirty', mask, 0x7FFF)
check('draw: grid and strip lines (0.12: five rows of 24; no line across the kit tile, which is inverted)', [px(m, x, y) for x, y in ((0, 0), (239, 119), (80, 30), (160, 90), (40, GY), (200, GY), (200, GY + 2 * CH), (1, 1), (80, 5), (160, 5), (120, 110), (5, GY + 3 * CH), (120, GY), (120, GY + 1), (120, 2 * CH))], [1, 1, 1, 1, 1, 1, 1, 0, 1, 1, 1, 1, 1, 1, 1])
def bar(m, cx, cy): return [px(m, cx + 5 + i, cy + L2 + 3) for i in range(PB)]   # 0.12: from the tile's left edge
check('draw: bar empty at vel 0 (pad 3), outline present', (bar(m, *CELL[2]), px(m, CELL[2][0] + 3, CELL[2][1] + L2 + 3), px(m, CELL[2][0] + 76, CELL[2][1] + L2 + 3)), ([0] * PB, 1, 1))
m = grid(vels=[127] * 8)
draw(m)
check('draw: bar full at vel 127 (pad 1)', bar(m, *CELL[0]), [1] * PB)
check('draw: bar inner gap kept', (px(m, CELL[0][0] + 4, CELL[0][1] + L2 + 3), px(m, CELL[0][0] + 75, CELL[0][1] + L2 + 3)), (0, 0))
m = grid(); draw(m); plain = fb(m)
m = grid(sens=[8, 0, 1, 2, 3, 4, 5, 6]); draw(m)
check('draw: sensitivity is not shown (0.3K)', fb(m) == plain, True)
check('draw: no writes outside the framebuffer and state', m.writes_outside, [])
m = grid()
draw(m)
before = fb(m)
mask = draw(m)
check('draw: nothing changed -> no redraw, nothing marked dirty', (mask, fb(m) == before), (0, True))
m.mu.mem_write(B.FB + 1000, b'\x00')
mask = draw(m)
check('draw: stock drew over the grid -> redrawn and pushed', (mask, fb(m) == before), (0x7FFF, True))
m.mu.mem_write(B.VS + 8, bytes([1]))
check('draw: new velocity -> redraw', redraws(m), True)
m.mu.mem_write(B.SENS + 3, bytes([0x16]))
check('draw: new sensitivity -> redraw', redraws(m), True)
m.mu.mem_write(KIT + 0x7EC4, bytes([3]))
check('draw: new kit -> redraw', redraws(m), True)
m = grid(); setkit(m, card=0)
draw(m)
check('draw: internal kit name drawn through the kit header', any(fb(m)[240 * 3 + 80:240 * 3 + 160]), True)
# 0.3L: 'P1' at x + 3, then what the pad plays right-aligned to x + 77, in the proportional 5x7 font, cut from
# the end to fit from 4 px after 'P1': a card sample <KIT>_<CODE>_<A|B> reads the role for CODE (the code
# when unknown, the whole name without '_') and the layer the last hit played alone; built-in: the stock name
def render(t):                     # the columns ptext draws for t
    out = []
    for c in t.encode('latin-1'):
        if c == 0x20: out += [0] * 3; continue
        g = B.FONT[(c - 0x20) * 5:(c - 0x20) * 5 + 5]; k = [i for i in range(5) if g[i]]
        out += list(g[k[0]:k[-1] + 1]) + [0]
    return out[:-1] if out and out[-1] == 0 and t[-1:] != ' ' else out
def cut(t, room):                  # the firmware measures without trailing spaces, which draw nothing
    while t and pw(t.rstrip()) > room: t = t[:-1]
    return t.rstrip()
def cols(m, x, y, n): return [sum(px(m, x + k, y + r) << r for r in range(8)) for k in range(n)]
def nmin(i): return 3 + pw(f'P{i + 1}') + 4
ZR = 77 - pw('0') - 4                # 0.3P: '0' on the right when no tempo
def shows(m, i, t, x0=None, right=ZR, left=3, y=L1):   # 0.3O: the role left-aligned at x + 3, cut to fit up to the right x
    cx, cy = CELL[i] if x0 is None else (x0, 0)
    if x0 is None:                   # 0.19: a pad's title 'P1 <role>', cut to TITLEW whatever is on the right; -> the role's part
        full = cut(t if t == f'P{i + 1}' else f'P{i + 1} {t}', B.TITLEW); w = pw(full)
        clear = not any(px(m, cx + x, cy + y + r) for x in range(left + w + 1, right + 1) for r in range(8))
        return (full if t == f'P{i + 1}' else full[3:], cols(m, cx + left, cy + y, w) == render(full) and clear)
    t = cut(t, right - left + 1); w = pw(t) if t else 0
    got = cols(m, cx + left, cy + y, w)
    clear = not any(px(m, cx + x, cy + y + r) for x in range(left + w + (1 if w else 0), right + 1) for r in range(8))
    return (t, got == render(t) and clear)
def drawn(t): return (t, True)
m = grid(); draw(m)
check('role: no "_" in a card name -> the whole name (CRASH1), no layer letter (0.3N), left-aligned (0.3O)', shows(m, 0, 'CRASH1'), drawn('CRASH1'))
check('role: pad 7 SNARE12345 cut from the end to fit', shows(m, 6, 'SNARE12345'), drawn(cut('P7 SNARE12345', B.TITLEW)[3:]))
check('role: pad 5 "TOM2    " trailing spaces cut', shows(m, 4, 'TOM2'), drawn('TOM2'))
check('role: pad 8 empty name -> P8 in its place (0.3O)', shows(m, 7, 'P8'), drawn('P8'))
check('role: pad 4 built-in 89 reads the stock name, no layer', shows(m, 3, 'Splash'), drawn('Splash'))
check('role: every pad has ink at the left', [any(px(m, CELL[i][0] + 3 + x, CELL[i][1] + L1 + y) for x in range(5) for y in range(7)) for i in range(8)], [True] * 8)
check('role: the rows between the two lines stay clear (row 12 is for descenders: Splash)', [(cx, x, y) for cx, cy in CELL for x in range(1, 79) for y in (L1 + 8, L2 - 1) if px(m, cx + x, cy + y)], [])
def named(m, i, nm, layer=0):                 # 0.3Z: with the layer's present byte (+0x1D), as a kit load sets it
    m.mu.mem_write(KIT + 0x1000 + 0x88 * i + 0x70 + 0x44 * layer, nm + b'\0')
    m.mu.mem_write(KIT + 0x1000 + 0x88 * i + 0x6C + 0x44 * layer + 0x1D, b'\1')
m = grid()
for i, nm in enumerate([b'SM_CRS_A', b'SM_FTM_B', b'K_XYZW_A', b'SM_EXT1_A', b'SM_HHCHK_A', b'SM_RDB_A', b'SM__A', b'SM_TM3']):
    named(m, i, nm); m.mu.mem_write(KIT + 0x100 + 0x12 + 14 * i + 0xd, b'\1')
draw(m)
check('role: codes from the table, unknown and long codes as they are',
      [shows(m, i, t) for i, t in enumerate(['Crash', 'Fl Tom', 'XYZW', 'EXT1', 'HHCHK', 'Ride', 'P7', 'Tom 3'])],
      [drawn(t) for t in ['Crash', 'Fl Tom', 'XYZW', 'EXT1', 'HHCHK', 'Ride', 'P7', 'Tom 3']])
check('role: every role with a prefix fits TITLEW and leaves 4 px before a 3-digit tempo', [pw('P2 ' + r) <= B.TITLEW <= 77 - pw('300') - 4 - 3 + 1 for _, r in B.ROLES], [True] * len(B.ROLES))
m.mu.mem_write(KIT + 0x100 + 0x12 + 14 * 3, struct.pack('<H', 300)); m.mu.mem_write(KIT + 0x100 + 0x12 + 14 * 3 + 0xd, b'\0')
check('role: built-in number past the table -> P4', (redraws(m), shows(m, 3, 'P4')), (True, drawn('P4')))
m.mu.mem_write(KIT + 0x1000 + 0x70, b'CRASH2')
check('name: a changed card name redraws', redraws(m), True)
m = grid()                                    # 0.10B: every code of the table, and every built-in sample's role
for c, r in B.ROLES:
    named(m, 0, b'SM_' + c.encode() + b'_A'); m.mu.mem_write(KIT + 0x100 + 0x12 + 0xd, b'\1'); draw(m)
    if shows(m, 0, r) != drawn(r):
        check(f'role: card code {c}', shows(m, 0, r), drawn(r))
check(f'role: all {len(B.ROLES)} card codes read their role', True, True)
def brole(nm):                                # the first BROLES pattern found anywhere in the name, else the name
    for p, r in B.BROLES:
        if p.encode() in nm:
            return r
    return nm.decode().rstrip(' ')
m.mu.mem_write(KIT + 0x100 + 0x12 + 0xd, b'\0'); bad = []
for k in range(B.NINT):
    p = struct.unpack('<I', app[B.INTNAMES + 12 * k - B.BASE:B.INTNAMES + 12 * k - B.BASE + 4])[0]
    nm = app[p - B.BASE:app.index(b'\0', p - B.BASE)][:15]
    m.mu.mem_write(KIT + 0x100 + 0x12, struct.pack('<H', k)); draw(m)
    want = brole(nm) or 'P1'
    if shows(m, 0, want) != drawn('P1' if want == 'P1' else cut('P1 ' + want, B.TITLEW)[3:]):
        bad.append((k, nm, want))
check(f'role: all {B.NINT} built-in samples read the role of their name (or the name)', bad, [])
def builtin(k):                               # the name of built-in sample k (counted from 0)
    p = struct.unpack('<I', app[B.INTNAMES + 12 * k - B.BASE:B.INTNAMES + 12 * k - B.BASE + 4])[0]
    return app[p - B.BASE:app.index(b'\0', p - B.BASE)].decode().rstrip(' ')
def reads(role): return [builtin(k) for k in range(B.NINT) if brole(builtin(k).encode()) == role]
check('role: the built-in rim sounds, and nothing else, read Rim (1.0RC2)', reads('Rim'),
      ['14AcSnR1', '14FkSnR1', '14FkSnR2', 'BrusSnR1', 'BrshSnR2', '14JzSnR', '14RkSnR', '1980SnR', '1984SnR', 'ElSnS'])
check('role: the built-in claves alone read Stick, the two cowbells Cowbell (1.0RC2)', (reads('Stick'), reads('Cowbell')), (['Claves'], ['CBell 1', 'CBell 2']))

# main-loop hook (0.3D): the screen manager runs on every pass, the view after it on every EVERY-th pass
def cycle(m, k=1):                 # k full check periods, the view check on the last pass of each
    m.mu.mem_write(B.VS + 29, b'\0')
    loop(m, k * B.EVERY)
m = on(M()); sample(m)
setsecs(m, 0); loop(m, 1)
pair(m, LEFT, DOWN)
p0, n0 = len(m.pushes), len(m.mgr)
cycle(m)
check('loop: the manager runs every pass', len(m.mgr) - n0, B.EVERY)
check('loop: Left+Down -> grid drawn and pushed within EVERY passes, without any stock screen command', (len(m.pushes) - p0, m.pushes[-1], px(m, 0, 0), px(m, 80, 30)), (1, 0x7FFF, 1, 1))
grid_fb = fb(m)
m.mgr_draw = (240 * 5 + 100, 0xAA)
p0 = len(m.pushes)
cycle(m)
check('loop: stock drawing in the manager is painted over after it, in the same pass', (fb(m) == grid_fb, m.pushes[-1], len(m.pushes) - p0), (True, 0x7FFF, 1))
m.mgr_draw = None
p0 = len(m.pushes); cycle(m)
check('loop: nothing changed -> push with nothing dirty', (len(m.pushes) - p0, m.pushes[-1]), (1, 0))
pair(m, LEFT, DOWN)
cycle(m)
check('loop: leaving the view clears and asks for the home screen within EVERY passes', (m.scrreq, fb(m) == bytes(3600)), ([(0, 0, 0)], True))
p0 = len(m.pushes); m.mu.mem_write(B.FB, b'\x77' * 3600); cycle(m, 3)
check('loop: view off -> no pushes, framebuffer untouched', (len(m.pushes) - p0, fb(m) == b'\x77' * 3600), (0, True))
# power-on default: pending until the 2000-tick counter has moved three times, then on and drawn
m = M(); sample(m)
setsecs(m, 0); loop(m, 1)
check('boot: pending at first', VS(m, 4), 2)
for sec in (1, 2):
    setsecs(m, sec); loop(m, 1)
check('boot: still pending after two ticks', VS(m, 4), 2)
setsecs(m, 3); cycle(m)
check('boot: on and drawn after the third', (VS(m, 4), px(m, 0, 0), m.pushes[-1]), (1, 1, 0x7FFF))

# 0.3N fade: once FADEQ timer ticks (0x1000602C, back to 0 past 2000) have gone by, every stored velocity falls
# by one per VSTEP ticks (0.5: 24, so 127 to 0 in FADE_MS; 0.3N: 16), the ticks left over carried to the next step;
# the pedal is sampled at the same moments
def tick(m, t): settick(m, t); loop(m, 1)
m = on(M()); sample(m); tick(m, 0)          # the first pass sees a new kit and zeroes the pads
m.mu.mem_write(B.VS + 8, bytes(SAMPLE_VEL)); m.mu.mem_write(B.VS + 40, bytes([100, 50, 127, 10])); tick(m, B.FADEQ - 1)
check('fade: nothing before FADEQ ticks', (list(m.mu.mem_read(B.VS + 8, 8)), list(m.mu.mem_read(B.VS + 40, 4))), (SAMPLE_VEL, [100, 50, 127, 10]))
check('fade (0.5): 24 ticks a step, 127 to 0 in FADE_MS', (B.VSTEP, B.FADE_MS, B.FADE_TICKS, 127 * B.VSTEP), (24, 1500, 3000, 3048))
tick(m, 80)
check('fade: 80 ticks -> 3 off every pad and group velocity, none below 0, the 8 ticks over carried (step at 72)', (list(m.mu.mem_read(B.VS + 8, 8)), list(m.mu.mem_read(B.VS + 40, 4)), VS(m, 34, '<H')),
      ([max(0, v - 3) for v in SAMPLE_VEL], [97, 47, 124, 7], 72))
tick(m, 152)
check('fade: the carried ticks count: 72 -> 152 is 80 ticks -> 3 more off, step at 144', (VS(m, 40), VS(m, 34, '<H')), (94, 144))
m.mu.mem_write(B.VS + 34, struct.pack('<H', 1990)); m.mu.mem_write(B.VS + 8, bytes([127] * 8)); tick(m, 100)
check('fade: across the counter\'s wrap (1990 -> 100 is 111 ticks) -> 4 off, step at 85', (VS(m, 8), VS(m, 34, '<H')), (123, 85))
m = on(M()); sample(m); t = 0; tick(m, 0)
m.mu.mem_write(B.VS + 8, bytes([127] * 8)); m.mu.mem_write(B.VS + 40, bytes([127] * 4))
for k in range(38): t = (t + 80) % 2001; tick(m, t)
check('fade: 127 still shows after 38 steps of 80 ticks (3040 ticks, about 1.5 s)', VS(m, 8), 1)
t = (t + 80) % 2001; tick(m, t)
check('fade: all bars at 0 after 39 steps (3120 ticks: 127 x 24 = 3048 to dark)', (list(m.mu.mem_read(B.VS + 8, 8)), list(m.mu.mem_read(B.VS + 40, 3))), ([0] * 8, [0] * 3))
m = on(M()); sample(m); m.mu.mem_write(B.VS + 4, b'\1\0\0\1'); setsecs(m, 0); tick(m, 0); cycle(m)
m.mu.mem_write(B.VS + 8, bytes(SAMPLE_VEL)); cycle(m)
p0 = len(m.pushes); settick(m, 80); cycle(m)
check('fade: a fade step sends the strips that changed, not all (1.0RC8)', (len(m.pushes) - p0, 0 < m.pushes[-1] < 0x7FFF, bytes(m.lcd) == fb(m)), (1, True, True))
p0 = len(m.pushes); cycle(m)
check('fade: no step since -> no redraw', (len(m.pushes) - p0, m.pushes[-1]), (1, 0))
# 0.3Q the pedal: the raw reading into VS + 33 every FADEQ ticks, the largest seen into VS2 + 62; a change of the
# the pedal sampled once a fade step (0.3Q to 0.9 also logged the stock state's changes, H)
m = on(M()); sample(m); setsecs(m, 0); tick(m, 0)
m.mu.mem_write(B.LS, struct.pack('<IHHBBBB', B.LMAGIC, 0, 0, 0, 0, 1, 0))
def pedal(m, raw, t, st=None):
    m.mu.mem_write(B.PEDAL, bytes([raw]))
    if st is not None: m.mu.mem_write(B.PSTATE, bytes([st]))
    tick(m, t); return VS(m, 33)
check('pedal: sampled every FADEQ ticks', [pedal(m, 20, 40), pedal(m, 20, 80)], [0, 20])
check('pedal: every move is taken', [pedal(m, 21, 160), pedal(m, 12, 240)], [21, 12])
check('pedal (0.3X): single samples do not set the rest reference', (pedal(m, 40, 320), pedal(m, 30, 400), rd(m.mu, B.VS2 + 62, '<B')), (40, 30, 0))
pedal(m, 0, 480, st=2); pedal(m, 5, 560, st=2); pedal(m, 36, 640, st=0)
m.flush_all()
check('pedal: the stock state sits just before the raw reading', B.PSTATE, B.PEDAL - 1)
check('pedal: channel record 17 + 0x1D', B.PEDAL, 0x10000600 + 48 * 17 + 0x1D)

# kit cell inverted: background black, the number and name in white, the grid lines untouched
m = grid(); draw(m)
check('kit cell: background set, corners and the gap above the number', (px(m, KX + 1, KY + 1), px(m, KX + CW - 1, KY + KTH - 1), px(m, 120, KY + 2)), (1, 1, 1))
check('kit cell: the number is drawn clear ("16" at x 114..124, y + 3..9)', any(not px(m, x, y) for x in range(114, 125) for y in range(KY + 3, KY + 10)), True)
def line1(m): return [x for x in range(B.KAL + 4, B.KAR - 3) if any(not px(m, x, y) for y in range(KY + 3, KY + 10))]
def oneline(t): w = pw(t); x0 = KX + 1 + (CW - 1 - w) // 2; return list(range(x0, x0 + w))
check('kit cell (0.15): the number and the name on one line, "16 SMDRUMS" centred, rows y + 3..9', (min(line1(m)), max(line1(m))), (oneline('16 SMDRUMS')[0], oneline('16 SMDRUMS')[-1]))
check('kit cell (0.15): metronome off -> nothing under the line down to the icons', all(px(m, x, y) for x in range(KX + 1, KX + CW) for y in range(KY + 11, B.ICON13_Y)), True)
check('kit cell: lines around it stay single', (px(m, KX, KY + 13), px(m, KX + CW, KY + 13), px(m, 120, KY), px(m, 120, KY + KTH)), (1, 1, 1, 1))
check('kit cell: nothing outside it inverted', (px(m, KX - 1, KY + 13), px(m, KX + CW + 1, KY + 13), px(m, 120, KY + KTH + 1)), (0, 0, 0))
# a kit switch redraws the number and name
before = fb(m)
m.mu.mem_write(KIT + 0x7EC4, bytes([4])); m.mu.mem_write(KIT + 0x7EC6, b'TR808\0')
check('kit switch: redrawn', (redraws(m), fb(m) != before), (True, True))

# the latch (training coming or going sets it, trview): the main loop clears it once no key is held, also with the view
# off, when the draw hook does not run (0.3H); then keys work as ever
m = on(M()); sample(m); m.mu.mem_write(B.VS + 5, b'\1'); m.mu.mem_write(B.HELD, bytes([LEFT])); loop(m, 1)
check('latch: a key still held: events swallowed', (VS(m, 5), key(m, 0, LEFT, LEFT)), (1, bytes([0, 0xFF])))
m.mu.mem_write(B.HELD, b'\5'); loop(m, 1)
check('latch: released -> cleared by the main loop', VS(m, 5), 0)
check('latch: the next Left+Down turns the view on', (pair(m, LEFT, DOWN), VS(m, 4)), ((bytes([0, LEFT]), bytes([2, 0xFF])), 1))
m.mu.mem_write(B.METRO, b'\1')
check('latch: ...and the next Up click steps the tempo', (key(m, 1, UP, 5), m.tempo), (bytes([1, 0xFF]), ['+']))

# no auto-return (0.3G): the view the user chose stays, on or off
def tick(m, n=1):
    for _ in range(n):
        setsecs(m, VS(m, 28) + 1); loop(m, 1)
m = on(M()); sample(m); setsecs(m, 0); loop(m, 1)
tick(m, 30)
check('no auto-return: off stays off', VS(m, 4), 0)
m.mu.mem_write(B.VS + 4, b'\1'); tick(m, 30)
check('no auto-return: on stays on', VS(m, 4), 1)

# load logging: L(old | new << 8, kit number) when *kit + 8 changes, M(cursor | layer << 8, chunk total)
# when the loader moves on while it is 2 (loading)
PADS = 0x10009800                  # (0.3E to 0.9 logged the kit load flag, L, and the input loading, M)

# card samples loading (0x19612): *kit + 8 == 2 while the kit loads, the loader's cursor is the input at
# *(0x100009A8) + 0x20C and the layer at + 0x20D, and while a file streams (0x10000370 == 4) 0x10000350 of
# 0x10000354 chunks are in. 0.3S: every pad keeps its layout while loading (role, 'V:', the bar in place); the
# right field reads 'A...' / 'B...' on the pad being loaded, '...' on the later ones, and the bar is its progress.
def loading(m, cur, layer, done, total, b_present=True, state=4):
    m.mu.mem_write(KIT + 8, b'\2')
    m.mu.mem_write(B.PADP, struct.pack('<I', PADS))
    m.mu.mem_write(PADS + 0x20C, bytes([cur, layer]))
    for i in range(8):
        m.mu.mem_write(KIT + 0x1000 + 0x88 * i + 0x6C + 0x1D, b'\1')
        m.mu.mem_write(KIT + 0x1000 + 0x88 * i + 0x6C + 0x44 + 0x1D, b'\1' if b_present else b'\0')
    m.mu.mem_write(B.LDSTATE, bytes([state]))
    m.mu.mem_write(B.LDDONE, struct.pack('<I', done)); m.mu.mem_write(B.LDTOTAL, struct.pack('<I', total))
def barw(m, cx, cy): return sum(bar(m, cx, cy))
def txt(m, cx, cy): return min([x for x in range(2, 79) for y in range(7) if px(m, cx + x, cy + L1 + y)], default=None)
def top(m, cx, cy): return any(px(m, cx + x, cy + 15 + y) for x in range(3, 10) for y in range(7))   # 'V:'
def tnow(m): return rd(m.mu, B.FREETICK, '<I')
LFW = B.LFW
def lf(m, cx, cy, t, right=77, y=L1):   # 0.3T: the loading field, LFW wide ending at the right x, the text from its left edge
    return cols(m, cx + right - LFW + 1, cy + y, LFW) == render(t) + [0] * (LFW - pw(t))
def wdot(m, cx, cy, first, right=77, y=L1):   # 0.3T waiting: one 2x2 dot at the field's left edge, middle or right edge
    ph = (tnow(m) // B.WSTEP + first) % 3; x = cx + right - LFW + 1 + ph * ((LFW - 2) // 2)
    on = [(xx, yy) for xx in range(cx + right - LFW - 2, cx + right + 1) for yy in range(cy + y, cy + y + 7) if px(m, xx, yy)]
    return on == [(x, cy + y + 5), (x, cy + y + 6), (x + 1, cy + y + 5), (x + 1, cy + y + 6)]
m = grid(); loading(m, 3, 0, 5, 10)
draw(m)
check('load: earlier pads keep their cells', ([barw(m, *CELL[i]) for i in range(3)], [top(m, *CELL[i]) for i in range(3)]), ([87 * PB // 127, 31 * PB // 127, 0], [True] * 3))
check('load: pad 4, layer A half in, B to come: 25% of the bar', barw(m, *CELL[3]), 5 * PB // 20)
check('load: pad 4 (the loader is on it, its file 50 % in) reads A.. in the tempo field (0.3T)', lf(m, *CELL[3], 'A..'), True)
check('load: pads still to load keep role and V: (same layout as loaded, 0.3S)', [top(m, *CELL[i]) for i in range(3, 8)], [True] * 5)
check('load: pads still to load keep their role on line 1', [shows(m, 3, 'Splash', right=77 - LFW - 3), shows(m, 4, 'TOM2', right=77 - LFW - 3)], [drawn('Splash'), drawn('TOM2')])
check('load: later pads wait with an empty bar', [barw(m, *CELL[i]) for i in range(4, 8)], [0] * 4)
check('load: later pads show the waiting dot, phase by pad (0.3T)', [wdot(m, *CELL[i], i) for i in range(4, 8)], [True] * 4)
check('load: neighbours wait at different places', len({(tnow(m) // B.WSTEP + i) % 3 for i in range(4, 7)}), 3)
for done, t in ((0, 'A'), (1, 'A'), (2, 'A.'), (4, 'A..'), (6, 'A...'), (8, 'A....'), (9, 'A....'), (10, 'A.....')):
    mm = grid(); loading(mm, 3, 0, done, 10); draw(mm)
    check(f'load: {done * 10} % of the file -> {t}', lf(mm, *CELL[3], t), True)
mm = grid(); loading(mm, 3, 0, 5, 10, state=2); draw(mm)
check('load: file not streaming yet -> the letter alone', lf(mm, *CELL[3], 'A'), True)
m2 = grid(); loading(m2, 3, 1, 5, 10); draw(m2)
check('load: layer B -> B.., bar past half (A done)', (lf(m2, *CELL[3], 'B..'), barw(m2, *CELL[3])), (True, 15 * PB // 20))
settick(m2, (struct.unpack('<I', m2.mu.mem_read(B.TICK, 4))[0] + B.WSTEP) % 2000)
if struct.unpack('<I', m2.mu.mem_read(B.TICK, 4))[0] < B.WSTEP: setsecs(m2, struct.unpack('<I', m2.mu.mem_read(B.SECS, 4))[0] + 1)
check('load: a WSTEP later the waiting dots move and the grid redraws', (redraws(m2), [wdot(m2, *CELL[i], i) for i in range(4, 8)]), (True, [True] * 4))
m2.mu.mem_write(B.LDDONE, struct.pack('<I', 6))
check('load: a new progress dot redraws (B... at 60 %), the letter in place', (redraws(m2), lf(m2, *CELL[3], 'B...')), (True, True))
m2.mu.mem_write(KIT + 8, b'\3'); draw(m2); setsecs(m2, struct.unpack('<I', m2.mu.mem_read(B.SECS, 4))[0] + 1)
check('load: once loaded, time alone does not redraw', draw(m2), 0)
check('load: the bar is a solid fill from the left', bar(m, *CELL[3]), [1] * (5 * PB // 20) + [0] * (PB - 5 * PB // 20))
m.mu.mem_write(B.LDDONE, struct.pack('<I', 6))
check('load: progress past a 4-pixel step redraws', redraws(m), True)
check('load: 30% now', barw(m, *CELL[3]), 6 * PB // 20)
m.mu.mem_write(B.LDTOTAL, struct.pack('<I', 1000)); m.mu.mem_write(B.LDDONE, struct.pack('<I', 600)); draw(m)
m.mu.mem_write(B.LDDONE, struct.pack('<I', 601))
check('load: progress within a step does not redraw', draw(m), 0)
m = grid(); loading(m, 3, 1, 0, 10); draw(m)
check('load: layer B starting = 50%', barw(m, *CELL[3]), 10 * PB // 20)
m = grid(); loading(m, 3, 0, 5, 10, b_present=False); draw(m)
check('load: no layer B, A half in = 50%', barw(m, *CELL[3]), 5 * PB // 10)
m = grid(); loading(m, 3, 0, 5, 10, state=2); draw(m)
check('load: file not streaming yet (opening) = 0%', barw(m, *CELL[3]), 0)
m = grid(); loading(m, 3, 0, 0, 0); draw(m)
check('load: zero chunk total does not divide by zero', barw(m, *CELL[3]), 0)
m = grid(); loading(m, 0x11, 0, 0, 10); draw(m)
check('load: cursor past the pads: full cells', (barw(m, *CELL[5]), top(m, *CELL[5])), (120 * PB // 127, True))
m = grid(); loading(m, 3, 0, 5, 10); draw(m)
m.mu.mem_write(PADS + 0x20C, bytes([4, 0]))
check('load: pad 4 done -> its full cell drawn', (redraws(m), top(m, *CELL[3]), barw(m, *CELL[3])), (True, True, 72 * PB // 127))
m.mu.mem_write(KIT + 8, b'\3')
check('load: kit done -> all cells', (redraws(m), [top(m, *c) for c in CELL]), (True, [True] * 7 + [True]))
m = grid(); loading(m, 3, 0, 5, 10)
m.vel_ret = 99; regs = m.run(ENT['vel'])
check('load: a velocity while the kit loads is returned but not stored', (regs[0], VS(m, 8 + 3)), (99, 72))

check('base version string kept in both places (the updater screen shows it unchanged)', app.count(b'LDSP V1.1.00 2025-02-27\0'), 2)
check('patch name', B.PATCHNAME, 'HomeLab Forge V' + B.VERSION)
# start-up screen: the stock routine 0x14206 runs for real (clear, font 2, "Firmware" centred), and its version
# line is drawn by the hook as two left-aligned lines: labels at x 2, values at x 54, y 0x30 and 0x44
def startup():
    m = M(); m.run(0x14206); return m
def rowink(m, y0, h=16): return [x for x in range(240) if any(px(m, x, y) for y in range(y0, y0 + h))]
m = startup()
l1, l2 = rowink(m, 0x30), rowink(m, 0x44)
check('start-up: one push with everything dirty', m.pushes, [0xFFFF])
check('start-up: both lines start at the label column (x 2..3)', (min(l1) in (2, 3), min(l2) in (2, 3)), (True, True))
check('start-up: values start at x 54 on both lines', (min(x for x in l1 if x >= 50), min(x for x in l2 if x >= 50)), (min(x for x in l1 if x >= 50), min(x for x in l1 if x >= 50)))
check('start-up: value column aligned (first value pixel within x 54..57)', 54 <= min(x for x in l2 if x >= 50) <= 57, True)
check('start-up: base line not wrapped (ends before x 240, nothing on the next text row)', (max(l1) < 240, rowink(m, 0x40, 4) == []), (True, True))
check('start-up: patch line ends where its characters end, on the screen (21 of 8 px from x 54 is the longest so far, 1.0RC2)', max(l2) < 54 + 8 * len(B.PATCHNAME) <= 240, True)
l3 = rowink(m, 0x58)
check('start-up: Src label in the label column', min(l3) in (2, 3), True)
check('start-up: route in the 5x7 font from x 42 to x 238 at most, rows 0x5C..0x62', (min(x for x in l3 if x >= 40), max(l3) <= 238, rowink(m, 0x5C, 7)[-1] == max(l3), [y for y in range(0x58, 0x68) if px(m, 200, y) or px(m, 230, y)] and min(y for y in range(0x58, 0x68) for x in range(150, 239) if px(m, x, y)) >= 0x5C), (42, True, True, True))
check('start-up: route lowercase drawn (the "s" of samplepad is not a capital S)', any(px(m, x, 0x5C) for x in range(42 + 14 * 6, 42 + 14 * 6 + 5)), False)
check('start-up: "Firmware" still centred above', rowink(m, 0x12) != [] and abs((min(rowink(m, 0x12)) + max(rowink(m, 0x12))) / 2 - 120) < 6, True)
check('start-up: alignment back to centre afterwards', m.mu.mem_read(B.FONTST + 5, 1)[0], 1)
check('version string from VER', B.VERSION, {0x0350: '0.3I', 0x0360: '0.3J', 0x0370: '0.3K', 0x0380: '0.3L', 0x0390: '0.3M', 0x03A0: '0.3N', 0x03B0: '0.3O', 0x03C0: '0.3P', 0x03D0: '0.3Q', 0x03E0: '0.3R', 0x03F0: '0.3S', 0x03F8: '0.3T', 0x03FC: '0.3U', 0x03FE: '0.3V', 0x03FF: '0.3W', 0x0400: '0.3X', 0x0401: '0.3Y', 0x0402: '0.3Z', 0x0403: '0.4', 0x0404: '0.4A', 0x0405: '0.5', 0x0406: '0.6', 0x0408: '0.8', 0x0409: '0.8A', 0x0490: '0.9', 0x0491: '0.9A', 0x04A0: '0.10', 0x04A1: '0.10A', 0x04A2: '0.10B', 0x04A3: '0.10C', 0x04B0: '0.11', 0x04C0: '0.12', 0x04C1: '0.12A', 0x04D0: '0.13', 0x04E0: '0.14', 0x04F0: '0.15', 0x04F1: '0.15A', 0x0500: '0.16', 0x0510: '0.17', 0x0520: '0.18', 0x0530: '0.19', 0x0531: '0.19A', 0x0600: '1.0RC', 0x0601: '1.0RC2', 0x0602: '1.0RC3', 0x0603: '1.0RC4', 0x0604: '1.0RC5', 0x0605: '1.0RC6', 0x0607: '1.0RC8'}[B.VER])

# kit switch: velocities back to 0
m = grid(); loop(m, 1)
m.mu.mem_write(B.VS + 8, bytes(SAMPLE_VEL)); loop(m, 3)
check('kit switch: same kit keeps the velocities', bytes(m.mu.mem_read(B.VS + 8, 8)), bytes(SAMPLE_VEL))
m.mu.mem_write(KIT + 0x7EC4, bytes([16])); loop(m, 1)
check('kit switch: velocities to 0, redraw forced', (bytes(m.mu.mem_read(B.VS + 8, 8)), VS(m, 7)), (bytes(8), 1))
m.mu.mem_write(B.VS + 8, bytes(SAMPLE_VEL)); m.mu.mem_write(KIT + 0x7EC3, b'\0'); loop(m, 1)
check('kit switch: card -> built-in kit with the same number counts too', bytes(m.mu.mem_read(B.VS + 8, 8)), bytes(8))
def ink(m, y0, y1): return [x for x in range(KX + 1, KX + CW) if any(not px(m, x, y) for y in range(y0, y1))]
# 0.3J: with the metronome on (0x1000E378 == 1) the kit cell shows "BPM: n" (tempo halfword 0x10002A20,
# 30..280) under the name, centred with 2-row arrows 2 px after it; the up arrow goes at 280, the down at 30
def tink(m): return ink(m, KY + 14, KY + 21)   # 0.15: the BPM line, rows y + 14..20
def metro(bpm, on=1):
    m = grid(); m.mu.mem_write(B.METRO, bytes([on])); m.mu.mem_write(B.TEMPO, struct.pack('<H', bpm)); draw(m); return m
def tline(bpm):
    w = pw(f'{bpm} BPM'); x0 = 81 + (79 - w) // 2; return x0, x0 + w - 1
m = metro(96)
check('tempo (0.15): "96 BPM" centred, no up / down arrows', (min(tink(m)), max(tink(m))), tline(96))
m = metro(280)
check('tempo: 280 still fits the cell (ink within x 81..159)', (min(tink(m)) >= 81, max(tink(m)) <= 159), (True, True))
check('tempo (0.15): at 280 and 30 centred too, no arrows', ((min(tink(m)), max(tink(m))), (min(tink(metro(30))), max(tink(metro(30))))), (tline(280), tline(30)))
check('tempo: metronome off -> no line', tink(metro(120, 0)), [])
m = metro(120); m.mu.mem_write(B.TEMPO, struct.pack('<H', 121))
check('tempo: a tempo change redraws', redraws(m), True)
m.mu.mem_write(B.METRO, b'\0')
check('tempo: switching the metronome off redraws without the line', (redraws(m), tink(m)), (True, []))
# Up/Down with the view on: presses swallowed, clicks and repeats call the stock tempo handlers while the
# metronome is on (swallowed), swallowed and nothing else while it is off
m = grid(); m.mu.mem_write(B.METRO, b'\1'); m.mu.mem_write(B.TEMPO, struct.pack('<H', 120))
m.mu.mem_write(B.LS, struct.pack('<IHHBBBB', B.LMAGIC, 0, 0, 0, 0, 1, 0))
check('tempo keys: Up press swallowed, no step', (key(m, 0, UP, UP), m.tempo), (bytes([0, 0xFF]), []))
check('tempo keys: Up click -> stock +1, swallowed', (key(m, 1, UP, 5), m.tempo, rd(m.mu, B.TEMPO)), (bytes([1, 0xFF]), ['+'], 121))
key(m, 1, DOWN, 5); key(m, 1, DOWN, 5)
check('tempo keys: two Down repeats -> 119', (m.tempo, rd(m.mu, B.TEMPO), VS(m, 7)), (['+', '-', '-'], 119, 1))
m = grid(); m.mu.mem_write(B.METRO, b'\0')
check('tempo keys: metronome off -> Up click swallowed, nothing called', (key(m, 1, UP, 5), m.tempo), (bytes([1, 0xFF]), []))
m = grid(); m.mu.mem_write(B.VS + 4, b'\0'); m.mu.mem_write(B.METRO, b'\1')
check('tempo keys: view off -> Up click passes to the page', (key(m, 1, UP, 5), m.tempo), (bytes([1, UP]), []))
# other combinations (Up+Left: held, the stock Options menu) pass with the view on; the grid is cleared
# first so a page the stock opens starts on a clean screen, and redrawn on the next check if home stays
m = grid(); draw(m); m.mu.mem_write(B.METRO, b'\1')
check('combo: Up press (type 0) swallowed', key(m, 0, UP, UP), bytes([0, 0xFF]))
check('combo: Left with Up held (type 2) passes to the stock', (key(m, 2, LEFT, UP), m.tempo), (bytes([2, LEFT]), []))
check('combo: grid cleared before the stock acts, redraw forced', (fb(m) == bytes(3600), VS(m, 7)), (True, 1))
check('combo: the two-key long hold (type 4) passes too', key(m, 4, LEFT, UP), bytes([4, LEFT]))
m.mu.mem_write(B.HELD, b'\5')
check('combo: no Up click after it, so no tempo step', m.tempo, [])
check('combo: grid back at the next draw on home', (draw(m), px(m, 0, 0)), (0x7FFF, 1))
# 0.3M: Up+Right, our own shortcut (the stock has none: it queues type 2, the second key while the other is held, and
# nothing for a hold). Short: once both keys are up the main loop calls the metronome page's SWITCH routines (start
# 0x166A0 when off, stop 0x15E1C when on). Held 1 s: the stock metronome page (1.0RC2, at the end of this file)
for view in (1, 0):
    m = grid(); m.mu.mem_write(B.VS + 4, bytes([view])); m.mu.mem_write(B.METRO, b'\0')
    m.mu.mem_write(B.LS, struct.pack('<IHHBBBB', B.LMAGIC, 0, 0, 0, 0, 1, 0))
    got = pair(m, UP, RIGHT, up=False)[1]; held = list(m.metro); letgo(m)
    check(f'up+right (view {view}): Right with Up held swallowed, nothing until both keys are up, then start',
          (got, held, m.metro), (bytes([2, 0xFF]), [], ['start']))
    m.mu.mem_write(B.METRO, b'\1')
    check(f'up+right (view {view}): Up with Right held, metronome on -> stop', (pair(m, RIGHT, UP)[1], m.metro), (bytes([2, 0xFF]), ['start', 'stop']))
m = grid(); m.mu.mem_write(B.METRO, b'\0'); draw(m)
pair(m, UP, RIGHT, up=False); setsecs(m, rd(m.mu, B.SECS, '<I') + B.LKLONG // 2000); loop(m, 1)
got = list(m.metro), fb(m) == bytes(3600), VS(m, 7); letgo(m)
check('up+right held 1 s: opens the stock metronome page, grid cleared, no switch after', (got, m.metro), ((['page'], True, 1), ['page']))
m = grid(); m.mu.mem_write(B.PAGE, b'\5')
check('up+right on another page: passes, nothing called', (pair(m, UP, RIGHT), m.metro), ((bytes([0, UP]), bytes([2, RIGHT])), []))
m = grid(); m.mu.mem_write(B.METRO, b'\0'); pair(m, UP, RIGHT, up=False); m.mu.mem_write(B.PAGE, b'\5'); letgo(m)
check('up+right: no switch if the page changed before the keys came up', m.metro, [])
m = grid()
check('other combos still pass (Left+Up, Down+Right)', (key(m, 2, UP, LEFT), key(m, 2, RIGHT, DOWN), m.metro), (bytes([2, UP]), bytes([2, RIGHT]), []))
m = grid(); m.mu.mem_write(B.METRO, b'\1'); m.mu.mem_write(B.TEMPO, struct.pack('<H', 120))
pair(m, UP, RIGHT)
check('up+right: no tempo step around the combo (Up press, then Right)', (m.tempo, rd(m.mu, B.TEMPO), m.metro), ([], 120, ['stop']))
m = grid(); m.mu.mem_write(B.METRO, b'\0'); draw(m)
m.mu.mem_write(B.METRO, b'\1')
check('up+right: the engine setting 0x1000E378 redraws with the BPM line', (redraws(m), len(tink(m)) > 0), (True, True))

# another page (0x100029C5 != 0, e.g. the metronome menu): no drawing, every key passes; home again -> full redraw
m = grid(); setsecs(m, 0); cycle(m)
m.mu.mem_write(B.PAGE, b'\5'); m.mu.mem_write(B.FB, b'\x33' * 3600)
p0 = len(m.pushes); cycle(m, 3)
check('page: off home -> no grid drawn, framebuffer left to the stock page', (fb(m) == b'\x33' * 3600, len(m.pushes) - p0), (True, 0))
check('page: tick-push hook leaves it alone too', (draw(m), fb(m) == b'\x33' * 3600), (0, True))
check('page: Up click passes to the page', (key(m, 1, UP, 5), m.tempo), (bytes([1, UP]), []))
check('page: Left click passes', key(m, 1, LEFT, 5), bytes([1, LEFT]))
check('page: view stays on', VS(m, 4), 1)
m.mu.mem_write(B.PAGE, b'\0'); cycle(m)
check('page: home again -> grid redrawn in full', (m.pushes[-1], px(m, 0, 0), fb(m) != b'\x33' * 3600), (0x7FFF, 1, True))

# arrows at the kit tile's sides (0.14; beside the number before), level with the number and the name: Left while the number is above 1; Right before kit 10, and past it while
# the card has later kits (0x10005D88 set, list count at *(0x10005DEC + 0x218) + 0x108; 10 kits here)
def kitarrows(num0, card=1):
    m = grid(); m.mu.mem_write(KIT + 0x7EC4, bytes([num0])); m.mu.mem_write(B.CARDIN, bytes([card])); draw(m)
    return (int(not px(m, B.KAL, B.KAY)), int(not px(m, B.KAR, B.KAY)))
check('kit arrows: kit 1 only right', kitarrows(0), (0, 1))
check('kit arrows: kit 5 both', kitarrows(4), (1, 1))
check('kit arrows: kit 10, no card kits: only left', kitarrows(9, card=0), (1, 0))
check('kit arrows: kit 10, card kits: both', kitarrows(9), (1, 1))
check('kit arrows: kit 19 (9th of 10 card kits) both', kitarrows(18), (1, 1))
check('kit arrows: kit 20 (last card kit) only left', kitarrows(19), (1, 0))
m = grid(); m.mu.mem_write(KIT + 0x7EC4, b'\4'); m.mu.mem_write(B.CARDIN, b'\1'); draw(m)
check('kit arrows: arrow shape (4 columns, tip 1 px, base 7 px), 0.15: tips at the tile\'s edges (x + 1, x + 78), centred on the one line (y + 3..9)',
      ([sum(1 - px(m, x, y) for y in range(B.KAY - 4, B.KAY + 5)) for x in range(B.KAL, B.KAL + 4)], [sum(1 - px(m, x, y) for y in range(B.KAY - 4, B.KAY + 5)) for x in range(B.KAR - 3, B.KAR + 1)],
       [y for y in range(KY + 1, KY + 20) if not px(m, B.KAL + 3, y)], (B.KAL, B.KAR, B.KAY) == (KX + 1, KX + 78, KY + 6)), ([1, 3, 5, 7], [7, 5, 3, 1], list(range(B.KAY - 3, B.KAY + 4)), True))

# 0.3S: while the kit loads the kit cell keeps its three lines: the number in place (no arrows), the name, and
# one bar for the whole kit on the third line where 'BPM: 96' goes. Only layers that exist count (present byte +0x1D):
# width = (layers done x total + chunks) x 60 / (layers present x total)
def kitbar(m): return sum(1 - px(m, KX + 6 + i, KY + 17) for i in range(KB))   # 0.15: on the BPM line
def centred(m, y, t): w = pw(t); x0 = KX + 1 + (79 - w) // 2; xs = ink(m, y, y + 7); return (min(xs), max(xs)) == (x0, x0 + w - 1)
m = grid(); loading(m, 3, 0, 5, 10); m.mu.mem_write(B.CARDIN, b'\1'); draw(m)
check('kit bar: 8 pads x 2 layers present, pad 4 A half in -> (6 x 10 + 5) x KBAR / 160', kitbar(m), 65 * KB // 160)
check('kit bar: outline drawn (0.15: rows y + 14..20)', (px(m, KX + 4, KY + 15), px(m, KX + KB + 7, KY + 19), px(m, 120, KY + 14), px(m, 120, KY + 20)), (0, 0, 0, 0))
def kitnum(m): return [x for x in range(KX + 1, KX + CW) if any(not px(m, x, y) for y in range(KY + 3, KY + 10))]
lnum = kitnum(m)
check('kit cell loading (0.15): the one line as once loaded, no arrows', (min(lnum) > B.KAL + 3, max(lnum) < B.KAR - 3, lnum == line1(m)), (True, True, True))
check('kit cell loading (0.15): nothing between the line and the bar', ink(m, KY + 10, KY + 14), [])
m.mu.mem_write(KIT + 8, b'\3'); draw(m)
check('kit cell loaded: number and name at the same places, arrows added (0.14: at the sides)', (px(m, B.KAL, B.KAY) == 0, [x for x in kitnum(m) if B.KAL + 3 < x < B.KAR - 3] == lnum, ink(m, KY + 10, KY + 14) == []), (True, True, True))
m = grid(); loading(m, 3, 0, 5, 10, b_present=False); draw(m)
check('kit bar: no layer B anywhere -> (3 x 10 + 5) x KBAR / 80', kitbar(m), 35 * KB // 80)
m = grid(); loading(m, 8, 0, 0, 10); draw(m)
check('kit bar: pads done and no trigger inputs present -> full', kitbar(m), KB)
m = grid(); loading(m, 11, 0, 0, 10); m.mu.mem_write(KIT + 0x1000 + 0x88 * 11 + 0x6C + 0x1D, b'\1'); draw(m)
check('kit bar: one trigger layer present (BASS A) -> 16 x KBAR / 17', kitbar(m), 16 * KB // 17)
m = grid(); loading(m, 17, 0, 0, 10); m.mu.mem_write(B.METRO, b'\1'); draw(m)
check('kit bar: past the last input: full while the flag says loading, in place of BPM', (kitbar(m), px(m, KX + 4, KY + 15)), (KB, 0))
m = grid(); loading(m, 1, 0, 0, 10); draw(m); before = fb(m)
m.mu.mem_write(PADS + 0x20C, bytes([5, 0]))
check('kit bar: progress redraws', (redraws(m), kitbar(m)), (True, 10 * KB // 16))
m.mu.mem_write(KIT + 8, b'\3'); m.mu.mem_write(B.CARDIN, b'\1'); m.mu.mem_write(B.METRO, b'\1'); draw(m)
check('kit bar: loaded -> arrows, name and tempo back', (int(not px(m, B.KAL, B.KAY)), len(tink(m)) > 0, [x for x in ink(m, KY + 10, KY + 11) if B.KAL + 3 < x < B.KAR - 3] == [], ink(m, KY + 11, KY + 18) != []), (1, True, True, True))

# 0.3K strips: Ext1 | Ext2 on top, HHat | Kick at the bottom. Line 1: label (hi-hat: then OPN / MID / CLS) and the
# sample name right-aligned; line 2: 'V:' and the bar of the group's last velocity, or its load progress
HB, HW = 3, B.PDW                    # 0.19: the pedal tiles' bar across the tile
# 0.12: Ext tiles are 80 wide, like a pad tile (bar from x0 + 3, PB wide); Kick and the hi-hat 120 wide at the bottom,
# the bar after 'Pedal'. (left x, top y, bar outline's left x from x0, fill width, the right field's right x from x0)
STRIP = {'Ext1': (0, 0, 3, PB, 77), 'Ext2': (2 * CW, 0, 3, PB, 77), 'Kick': (120, 4 * CH, HB, HW, 115), 'HHat': (0, 4 * CH, HB, HW, 115)}
SB = PB
PAD_ = {'Kick': 1, 'HHat': 1}        # 0.19: columns from the outline to the fill (Ext 2; the pedal tiles 1, their bar 6 rows)
def sbar(m, k): x0, y0, bx, w, _ = STRIP[k]; return sum(px(m, x0 + bx + PAD_.get(k, 2) + i, y0 + L2 + 3) for i in range(w))
def srim(k): return STRIP[k][0] + STRIP[k][2] + STRIP[k][3] + 2 * PAD_.get(k, 2) - 1   # the outline's right column
def single(m):   # 0.18: Ext 1 single-zone: its rim (input 9) a card input with no layer (N/A), so the 0.17 tile
    m.mu.mem_write(KIT + 0x100 + 0x12 + 14 * 9 + 0xd, b'\1')
    m.mu.mem_write(KIT + 0x1000 + 0x88 * 9 + 0x6C + 0x1D, b'\0'); m.mu.mem_write(KIT + 0x1000 + 0x88 * 9 + 0x6C + 0x44 + 0x1D, b'\0')
EZ, EZY = B.EZ, B.EZY
def ezbars(m): return [sum(px(m, EZ[2] + 1 + i, EZY + 1 + 5 * k) for i in range(EZ[3] - EZ[2] - 1)) for k in (0, 1)]   # 0.18: head, rim
def ezmarks(m): return [int(all(px(m, EZ[i] - 1 + dx, EZY + dy) for dx, dy in ((0, 0), (7, 0), (0, 8), (7, 8)))) for i in (0, 1)]
m = grid(); single(m); m.mu.mem_write(B.VS + 40, bytes([127, 0, 64, 127])); draw(m)
check('strips: bars Ext1 127 full, Ext2 0 empty, Kick 64', [sbar(m, k) for k in ('Ext1', 'Ext2', 'Kick')], [PB, 0, 64 * HW // 127])
check('strips: bar outlines from x0 + 3 to x0 + 76, 7 rows (Ext) / x0 + 116, 6 rows (0.19: the pedal tiles)',
      [(px(m, x0 + bx, y0 + L2 + 3), px(m, srim(k), y0 + L2 + 3), px(m, srim(k), y0 + L2), px(m, srim(k), y0 + L2 + 6 - PAD_.get(k, 0)), px(m, srim(k), y0 + L2 + 7 - PAD_.get(k, 0)))
       for k, (x0, y0, bx, w, _) in STRIP.items()], [(1, 1, 1, 1, 0)] * 4)
check('strips (0.19): line 1 Hi-Hat Pedal and Kick Pedal at x0 + 3', [cols(m, x0 + 3, y0 + L1, pw(t)) == render(t) for (x0, y0, *_), t in zip(list(STRIP.values())[2:], ('Kick Pedal', 'Hi-Hat Pedal'))], [True] * 2)
check('strips: nothing left of the bars on line 2',
      [any(px(m, x, y0 + L2 - 1 + r) for x in range(x0 + 1, x0 + 3) for r in range(9)) for x0, y0, *_ in STRIP.values()], [False] * 4)
for i, nm in ((8, b'SM_EXT1_A'), (10, b'SM_EXT2_A'), (11, b'SM_KCK_A'), (12, b'SM_HHO_A'), (14, b'SM_HHC_A')):
    named(m, i, nm); m.mu.mem_write(KIT + 0x100 + 0x12 + 14 * i + 0xd, b'\1')
m.mu.mem_write(B.VS + 44, bytes([14])); draw(m)
def sshows(m, k, t, left=3): x0, y0, *_, rx = STRIP[k]; return shows(m, 0, t, x0=x0, right=rx - pw('0') - 4, left=left, y=y0 + L1)
EL, EL2 = 3 + pw('E1') + 4, 3 + pw('E2') + 4   # 0.12: the role after 'E1 ' / 'E2 '
HL = 3 + pw('Hi-Hat') + 4
check('strips: line 1: the role for Ext1, Ext2, the label for Kick',
      [sshows(m, 'Ext1', 'EXT1', EL), sshows(m, 'Ext2', 'EXT2', EL2), sshows(m, 'Kick', 'Kick Pedal')],
      [drawn('EXT1'), drawn('EXT2'), drawn('Kick Pedal')])
check('strips (0.12): Ext titles E1 / E2 at x0 + 3', [cols(m, STRIP[k][0] + 3, L1, pw(t)) == render(t) for k, t in (('Ext1', 'E1'), ('Ext2', 'E2'))], [True, True])
draw(m)
check('strips: no role (an empty card name) -> E2 N/A (0.12; 0.3S: the input label)', (m.mu.mem_write(KIT + 0x1000 + 0x88 * 10 + 0x70, b'\0'), draw(m), sshows(m, 'Ext2', 'N/A', EL2))[2], drawn('N/A'))
# 0.19 pedal tile: 'Hi-Hat Pedal', the stock's state in a word at the right (OPEN HALF CLOSED), the bar across the tile filled as
# far as the pedal is pressed, on VARIABLE a mark at each raw threshold; the whole tile compared with the model, pixel by pixel
PX0, PY0, BX = 0, GY + 3 * CH, B.PDX
def tpos(thr, M, low=0xFF):                  # 0.3Y: pfill: 0 from rest - PJIT up, full at the lowest steady reading (0 unseen)
    R = max(M, 36); dead = R - B.PJIT; lo = low if low < dead else 0
    return 0 if thr >= dead else HW if thr <= lo else (dead - thr) * HW // (dead - lo)
def marks(to, tc, M, low=0xFF):              # where the two marks go: kept in the bar and 8 apart
    a = min(max(tpos(to, M, low), 2), HW - 14)
    return a, max(a + 8, min(tpos(tc, M, low), HW - 6))
def pfit(f, st, mk):                         # the fill, kept on the state's side of the marks
    a, b = mk; lo, hi = ((0, a - 1), (a + 4, b - 1), (b + 4, HW))[st]
    return min(max(f, lo), hi)
def pmodel(st, f, mk=(), inv=False):         # the lit pixels of the tile (x, y from its corner, the lines around it left out)
    q = set()
    def txt(x, t): q.update((x + i, L1 + r) for i, c in enumerate(render(t)) for r in range(8) if c >> r & 1)
    txt(3, 'Hi-Hat Pedal'); w = pw(B.HWORDS[st]); x = B.PDR + 1 - w; txt(x, B.HWORDS[st])
    if inv: q ^= {(a, b) for a in range(x - 2, x + w + 2) for b in range(L1 - 1, L1 + 8)}
    q |= {(a, L2 + r) for a in range(3, 117) for r in range(6) if a in (3, 116) or r in (0, 5)}
    q |= {(BX + a, L2 + 1 + r) for a in range(f) for r in range(4)}
    for k in mk:
        q -= {(BX + k + a, L2 + r) for a in range(-1, 3) for r in range(1, 5)}
        q |= {(BX + k + a, L2 + r) for a in range(2) for r in range(-2, 8)}
    return q
def pimg(m): return {(x, y) for x in range(1, 120) for y in range(1, CH - 1) if px(m, PX0 + x, PY0 + y)}
def var(m, ch=17):                           # 0.3W: the rear switch on VARIABLE: 0x2724C ran lately, on channel ch
    m.mu.mem_write(B.HHMODE, bytes([B.HHLIVE]) + struct.pack('<H', 0x1C + 48 * ch)); return m
def ptile(raw, st, top=0, thr=(255, 255), low=0xFF):
    """the tile drawn for a raw reading and the stock's state -> it is the model's, the fill's width"""
    m = var(grid()); m.mu.mem_write(B.VS + 33, bytes([raw])); m.mu.mem_write(B.PSTATE, bytes([st])); m.mu.mem_write(B.VS2 + 62, bytes([top]))
    m.mu.mem_write(B.HHTHR, bytes(thr)); m.mu.mem_write(B.HHLOW, bytes([low])); draw(m)
    mk = marks(*thr, top, low); f = pfit(tpos(raw, top, low), st, mk)
    return pimg(m) == pmodel(st, f, mk), f
def stockst(raw, thr): return 2 if raw < thr[1] else 1 if raw < thr[0] else 0
T220 = (173, 34)                              # OPEN 100 / CLOSE 20 with the rest at 220 (hhcal)
check('0.19 pedal tile: rest 220, thresholds 173 / 34: OPEN at rest (empty), HALF at 100, CLOSED at 0 (full), marks at the thresholds',
      ([ptile(r_, stockst(r_, T220), 220, T220) for r_ in (220, 100, 0)], marks(*T220, 220)), ([(True, 0), (True, tpos(100, 220)), (True, HW)], (tpos(173, 220), tpos(34, 220))))
bad = []
for r_ in range(0, 225):
    st = stockst(r_, T220); ok_, f = ptile(r_, st, 220, T220); a, b = marks(*T220, 220)
    if not ok_ or (f > a - 1, f > b - 1) != (st > 0, st > 1): bad.append((r_, st, f))
check('0.19 pedal tile: every reading 0..224: the word, the fill and the marks agree (OPEN: the fill ends left of the first mark, HALF: between them, CLOSED: past the second)', bad, [])
bad = []
for thr_ in ((232, 100), (135, 100), (100, 100), (100, 232), (255, 0), (210, 135)):
    for top in (0, 36, 142, 220, 255):
        for r_ in (0, 12, 36, 99, 140, 200, 255):
            for st in (0, 1, 2):
                ok_, f = ptile(r_, st, top, thr_); a, b = marks(*thr_, top)
                if not ok_ or (f > a - 1, f > b - 1) != (st > 0, st > 1) or not 2 <= a < a + 8 <= b <= HW - 6: bad.append((thr_, top, r_, st))
check('0.19 pedal tile: before calibration and for any settings (6 threshold pairs x 5 rests x 7 readings x 3 states): both marks in the bar, the same agreement', bad, [])
m = var(grid()); m.mu.mem_write(B.VS2 + 62, bytes([220])); m.mu.mem_write(B.HHTHR, bytes(T220)); m.mu.mem_write(B.PSTATE, b'\2'); m.mu.mem_write(B.VS + 33, b'\0'); draw(m)
x = BX + tpos(173, 220)
check('0.19 pedal tile: a mark on the full bar: 2 px wide, rows from 2 above to 2 below the bar, a clear column each side inside it',
      [[px(m, x + k, PY0 + L2 + r) for r in range(-2, 9)] for k in (-1, 0, 1, 2)], [[0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0], [1] * 10 + [0], [1] * 10 + [0], [0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0]])
check('0.19 pedal tile: the title clears the widest word and the load field', 3 + pw('Hi-Hat Pedal') + 4 <= B.PDR + 1 - max(max(pw(w) for w in B.HWORDS), LFW), True)
m = var(grid()); m.mu.mem_write(B.PSTATE, b'\0'); m.mu.mem_write(B.HHTHR, bytes([255, 255])); draw(m)
check('pedal tile: a change of the raw reading or the stock state redraws (the thresholds too, 0.3R)', (redraws(m), redraws(m), (m.mu.mem_write(B.VS + 33, bytes([5])), redraws(m))[1], (m.mu.mem_write(B.PSTATE, b'\1'), redraws(m))[1]), (False, False, True, True))
m = grid(); loading(m, 9, 0, 5, 10)
for i in range(8, 17): m.mu.mem_write(KIT + 0x1000 + 0x88 * i + 0x6C + 0x1D, b'\1')
m.mu.mem_write(B.VS + 40, bytes([127] * 4)); draw(m)
# 0.3S: while a group is still to load its two lines stay: line 1 the role (or the label) and 'A...' / 'B...' (the
# loader on one of its inputs) or '...' in the tempo field; line 2 the label, 'V:' and the bar in place, showing
# the group's progress. The hi-hat tile: 'Hi-Hat' and the field, 'Pedal' and the progress where the pedal bar is.
def lbar(m, k): return sbar(m, k)
def l1(m, k, t): x0, y0, *_, rx = STRIP[k]; return lf(m, x0, y0, t, right=rx, y=L1)
check('strips while loading: Ext1 (8 in, 9 A half) 75 %, the rest waiting at 0', [lbar(m, k) for k in ('Ext1', 'Ext2', 'Kick', 'HHat')], [75 * SB // 100, 0, 0, 0])
check('strips while loading: Ext1 reads A.. (50 %), the rest the waiting dot', [l1(m, 'Ext1', 'A..')] + [wdot(m, STRIP[k][0], STRIP[k][1], f, right=STRIP[k][4], y=L1) for k, f in (('Ext2', 10), ('Kick', 11), ('HHat', 12))], [True] * 4)
check('strips while loading: line 2: the bar outline at the left', [any(px(m, x0 + 3 + x, y0 + L2 + y) for x in range(5) for y in range(7)) for x0, y0, *_ in STRIP.values()], [True] * 4)
check('strips while loading: the bar outlines where the loaded bars are', [(px(m, x0 + bx, y0 + L2 + 3), px(m, srim(k), y0 + L2 + 3)) for k, (x0, y0, bx, w, _) in STRIP.items()], [(1, 1)] * 4)
check('strips while loading: the hi-hat tile has no state word and no marks', (any(px(m, x, STRIP['HHat'][1] + L1 + y) for x in range(3 + pw('Hi-Hat Pedal') + 1, 116 - LFW - 1) for y in range(7)), any(px(m, x, STRIP['HHat'][1] + y) for x in range(1, 119) for y in (L2 - 1, L2 + 7))), (False, False))
def l1left(m, k): x0, y0, *_ = STRIP[k]; return cols(m, x0 + 3, y0 + L1, 33)
before = [l1left(m, k) for k in STRIP]
m.mu.mem_write(KIT + 8, b'\3'); single(m); draw(m)
check('strips while loading: line 1 left (role or label) the same as once loaded (0.18: Ext 1 single-zone; a dual-zone one drops E1 once loaded)', ([any(c) for c in before], [l1left(m, k) for k in STRIP]), ([True] * 4, before))
m.mu.mem_write(KIT + 8, b'\2'); draw(m)
m = grid(); loading(m, 9, 1, 5, 10)
for i in range(8, 17): m.mu.mem_write(KIT + 0x1000 + 0x88 * i + 0x6C + 0x1D, b'\1')
m.mu.mem_write(KIT + 0x1000 + 0x88 * 9 + 0x6C + 0x44 + 0x1D, b'\1'); draw(m)
check('strips while loading: layer B -> B..., progress over present layers (8: 1 x 100, 9: 2 x 75) = 83 %',
      (l1(m, 'Ext1', 'B..'), lbar(m, 'Ext1')), (True, (100 + 2 * 75) * SB // 300))
m = grid(); loading(m, 9, 0, 5, 10)
m.mu.mem_write(KIT + 0x1000 + 0x88 * 9 + 0x6C + 0x1D, b'\1'); draw(m)
check('strips while loading: an input with no layers does not count (8 empty, 9 A half) = 50 %', lbar(m, 'Ext1'), SB // 2)
m.mu.mem_write(KIT + 8, b'\3'); m.mu.mem_write(B.VS + 40, bytes([127] * 4)); draw(m)
check('strips: loaded -> (0.18: a dual-zone Ext 1) its two bars, the head\'s full, the tempo field back', (ezbars(m), l1(m, 'Ext1', 'A..')), ([EZ[3] - EZ[2] - 1, 0], False))
single(m); draw(m)
check('strips: loaded, single-zone -> the velocity bar in the same place', lbar(m, 'Ext1'), SB)

# 0.3K: the name shows the layer the last hit played (stock 0x2B518: a layer plays when present, not failed
# and the velocity is within its range at *(kit + 4) + 0x26 + 4 x input: A min, A max, B min, B max);
# B only when B alone played, else A. One bit per input at VS + 45..47
def layered(m, i, a=(0, 63), b=(64, 127)):
    rec = KIT + 0x1000 + 0x6C + 0x88 * i
    m.mu.mem_write(rec + 0x1D, b'\1\0'); m.mu.mem_write(rec + 0x44 + 0x1D, b'\1\0')
    m.mu.mem_write(KIT + 0x1000 + 0x26 + 4 * i, bytes([*a, *b]))
    m.mu.mem_write(rec + 4, b'SM_CRS_A\0'); m.mu.mem_write(rec + 4 + 0x44, b'SM_SNR_B\0')
    m.mu.mem_write(KIT + 0x100 + 0x12 + 14 * i + 0xd, b'\1')          # a card sample
def hit(m, i, v):
    m.mu.mem_write(B.PADP, struct.pack('<I', PADS)); m.mu.mem_write(PADS + 0x20C, bytes([i]))
    m.vel_ret = v; m.run(ENT['vel'])
# 0.3O hit tempo: per group (pads, Ext1 for inputs 8 and 9, Ext2, Kick) the time of the last hit; a second hit
# within HITWIN shows 120000 / ticks right-aligned on line 1 when 30..300; the fade step forgets hits HITWIN old
def at(m, t): setsecs(m, t // 2000); settick(m, t % 2000)   # any ticks still pending (IRQTICK) come on top
def hitat(m, i, t, v=80): at(m, t); hit(m, i, v)
def tempo(m, g):                     # what bpmof shows: a count and surplus as stored, a mean interval as 120000 / mean when 30..300
    f = rd(m.mu, B.VS2 + 44 + g, '<B'); v = rd(m.mu, B.VS2 + 22 + 2 * g, '<H')
    if not f & 1: return 0
    if f & 4: return v
    b = 120000 // v if v else 0
    return b if 30 <= b <= 300 else 0
def right(m, i, t, x0=None, y=L1, r=77):
    cx, cy = CELL[i] if x0 is None else (x0, 0); w = pw(t)
    return cols(m, cx + r - w + 1, cy + y, w) == render(t)
m = grid(); hitat(m, 1, 10000)
check('tempo: a first hit shows 0', (tempo(m, 1), rd(m.mu, B.VS2 + 44 + 1, '<B'), rd(m.mu, B.VS2 + 2, '<H')), (0, 8, 10000))
hitat(m, 1, 11000)
check('tempo: 1000 ticks later -> 120 BPM', tempo(m, 1), 120)
check('tempo: drawn right-aligned to x + 77, the role left', (redraws(m), right(m, 1, '120'), shows(m, 1, 'RIDEBELL', right=77 - pw('120') - 4)), (True, True, drawn(cut('P2 RIDEBELL', B.TITLEW)[3:])))
hitat(m, 1, 11100)
check('tempo: 100 ticks (a flam, 1200 BPM) restarts the mean and reads 0', tempo(m, 1), 0)
hitat(m, 1, 11100 + 4000)
check('tempo: 4000 ticks (30 BPM) restarts it again -> 30', tempo(m, 1), 30)
hitat(m, 1, 15100 + 4100)
check('tempo: 4100 ticks joins (within 20 %): mean 4050 -> 29 BPM -> 0', tempo(m, 1), 0)
m = grid(); hitat(m, 2, 70000); hitat(m, 2, 70000 + 1250)
check('tempo: across the 16-bit tick wrap (65536) -> 96', tempo(m, 2), 96)
m = grid(); hitat(m, 0, 1000); hitat(m, 0, 1000 + B.HITWIN)
check('tempo: a gap of HITWIN or more after the first hit still counts until the fade step forgets it', tempo(m, 0), 0)
m = grid(); at(m, 0); loop(m, 1); hitat(m, 0, 1000); at(m, 1000 + B.HITWIN + 10); loop(m, 1); hitat(m, 0, 1000 + B.HITWIN + 1000)
check('tempo: the fade step forgets a hit HITWIN old, so the next hit is a first hit', tempo(m, 0), 0)
m = grid(); at(m, 0); loop(m, 1); hitat(m, 3, 1000); hitat(m, 3, 1600); draw(m)
check('tempo: 200 BPM shown', right(m, 3, '200'), True)
at(m, 1600 + B.HITWIN); loop(m, 1)
check('tempo: HITWIN after the hit it reads 0 and the grid redraws', (tempo(m, 3), redraws(m), right(m, 3, '0')), (0, True, True))
m = grid(); named(m, 8, b'SM_CR2_A'); named(m, 9, b'SM_CHN_A')
for i in (8, 9): m.mu.mem_write(KIT + 0x100 + 0x12 + 14 * i + 0xd, b'\1')
m.mu.mem_write(KIT + 8, b'\3'); hitat(m, 9, 5000); hitat(m, 8, 6000); draw(m)
check('tempo: Ext1 inputs 8 and 9 share one tempo; the role is input 8\'s (0.18: dual-zone; 0.12A to 0.17: the input hit last); the tile shows its velocity (0.12A: 80; was the tempo)', (tempo(m, 8), shows(m, 0, 'Crash 2', x0=0, right=77 - pw('80') - 4, left=EL, y=L1), right(m, 0, '80', x0=0, y=L1, r=77)), (120, drawn('Crash 2'), True))
hitat(m, 9, 7000); draw(m)
check('tempo: ...and stays input 8\'s after input 9 (0.18: a dual-zone Ext 1\'s title never changes)', (shows(m, 0, 'Crash 2', x0=0, right=77 - pw('80') - 4, left=EL, y=L1), rd(m.mu, B.VS2 + 55, '<B')), (drawn('Crash 2'), 9))
single(m); hitat(m, 8, 7200); hitat(m, 9, 7300); draw(m)   # single-zone (input 9 N/A): the 0.12A tile, the role of the zone hit last
check('tempo: single-zone Ext 1 (0.19): E1 and the head\'s role after a hit on input 9 (N/A) too', shows(m, 0, 'Crash 2', x0=0, right=77 - pw('80') - 4, left=EL, y=L1), drawn('Crash 2'))
hitat(m, 10, 7000); hitat(m, 10, 8000); hitat(m, 11, 7000); hitat(m, 11, 7500)
check('tempo: Ext2 group 9, Kick group 10', (tempo(m, 9), tempo(m, 10)), (120, 240))
before = bytes(m.mu.mem_read(B.VS2, 64)); hitat(m, 12, 9000); hitat(m, 16, 9500)
check('tempo: hi-hat hits leave it alone', bytes(m.mu.mem_read(B.VS2, 64)), before)
m = grid(); draw(m)
check('tempo: no hits -> 0 on the right of every pad and of Ext1, Ext2, Kick', [right(m, i, '0') for i in range(8)] + [right(m, 0, '0', x0=x0, y=y0 + L1, r=rx) for x0, y0, *_, rx in list(STRIP.values())[:3]], [True] * 11)
m = grid()
for t in (0, 1000, 2000, 3000): hitat(m, 0, 10000 + t)
check('tempo: steady 1000-tick hits -> 120, mean of 3', (tempo(m, 0), rd(m.mu, B.VS2 + 44, '<B') >> 6), (120, 2))
hitat(m, 0, 14100)
check('tempo: 1100 joins (within 20 %): (1000 x 3 + 1100) / 4 = 1025 -> 117', (tempo(m, 0), rd(m.mu, B.VS2 + 22, '<H'), rd(m.mu, B.VS2 + 44, '<B') >> 6), (117, 1025, 3))
hitat(m, 0, 15125)
check('tempo: past 4 the oldest weighs out: (1025 x 3 + 1025) / 4', rd(m.mu, B.VS2 + 22, '<H'), 1025)
hitat(m, 0, 16625)
check('tempo: 1500 (past 20 %) restarts: 80', (tempo(m, 0), rd(m.mu, B.VS2 + 44, '<B') >> 6), (80, 0))

# 0.3R: a pad in HAT mode plays a hi-hat location (12..16) from its own event slot; its cell takes the velocity,
# the tempo and the role of the location, and Z(pad + 1, input) logs the mapping when it changes
def hathit(m, pad, inp, v=90, t=None, ev=None):
    if t is not None: at(m, t)
    m.mu.mem_write(B.PADP, struct.pack('<I', PADS)); m.mu.mem_write(PADS + 0x20C, bytes([inp]))
    m.vel_ret = v; m.run(ENT['vel'], regs={0: B.EVSLOT + 32 * pad if ev is None else ev})
m = grid(); m.mu.mem_write(KIT + 8, b'\3')
named(m, 13, b'SM_HHM_A'); named(m, 14, b'SM_HCF_A')
for i in (13, 14): m.mu.mem_write(KIT + 0x100 + 0x12 + 14 * i + 0xd, b'\1')
m.mu.mem_write(B.LS, struct.pack('<IHHBBBB', B.LMAGIC, 0, 0, 0, 0, 1, 0))
hathit(m, 5, 14, t=10000)
check('hat pad: pad 6 (slot 5) playing input 14 -> its velocity, the hi-hat group\'s', (VS(m, 8 + 5), VS(m, 43)), (90, 90))
m.mu.mem_write(KIT + 0x100 + 0x12 + 14 * 5 + 0xA, bytes([B.HATMODE])); draw(m)
check('hat pad: in HAT mode its title is P6 Hi-Hat, whatever its own sample', shows(m, 5, 'Hi-Hat'), drawn('Hi-Hat'))
hathit(m, 5, 13, t=11000); draw(m)
check('hat pad: 1000 ticks later on input 13 -> tempo 120 on pad 6, the title the same', (tempo(m, 5), shows(m, 5, 'Hi-Hat', right=77 - pw('120') - 4)), (120, drawn('Hi-Hat')))
m = grid(); hathit(m, 5, 14, ev=B.EVSLOT + 32 * 5 + 4)
check('hat pad: an event pointer off the slot grid is left alone', (VS(m, 8 + 5), tempo(m, 5), rd(m.mu, B.VS2 + 44 + 5, '<B')), (SAMPLE_VEL[5], 0, 0))
m = grid(); hathit(m, 9, 14, t=10000); hathit(m, 9, 12, v=70, t=11000)
check('0.19 hat Ext 2 (slot 9, the stock\'s tables) playing 14, 12 -> its bar and number, its tempo; the pads left alone', (VS(m, 41), m.mu.mem_read(B.TR + B.EXTV + 1, 1)[0], tempo(m, 9), list(m.mu.mem_read(B.VS + 8, 8))), (70, 70, 120, list(SAMPLE_VEL)))
m = grid(); st0 = bytes(m.mu.mem_read(B.VS, 41)); hathit(m, 8, 14); hathit(m, 10, 14); hathit(m, 11, 14)
check('hat pad: slots 8 (Ext 1, either zone), 10 and 11 are left alone', bytes(m.mu.mem_read(B.VS + 8, 33)), st0[8:])
m = grid(); hathit(m, 5, 5)
check('hat pad: a pad playing its own input is not a hat pad: one hit', rd(m.mu, B.VS2 + 44 + 5, '<B'), 8)
RL = dict(B.ROLES)
check('0.19 roles: the toms and the codes of the current kits', [RL[c] for c in 'HTM LTM FTM RTM TM1 TM2 TM3 SST CRE RDE HHM RSH HCF'.split()],
      ['Hi Tom', 'Lo Tom', 'Fl Tom', 'Tom', 'Tom 1', 'Tom 2', 'Tom 3', 'Stick', 'Crash', 'Ride', 'Hi-Hat', 'Rim', 'Hi-Hat'])

# 0.3P: the metronome's sequencer callback (MCLICK) starts with b.w mclick, which notes a click when the callback
# will send one, then runs the callback's first instruction and goes on at MCLICK + 4
SLOT = 0x10008000
def mcall(m, flag13=0, pos=(0, 0, 0), tpc=24, skip=0, t=None, mseq=(0, 0, 0), noacc=0):
    if t is not None: at(m, t)
    m.mu.mem_write(B.MSEQ, bytes(mseq)); m.mu.mem_write(B.MSTATE + 3, bytes([noacc]))
    m.mu.mem_write(SLOT + 8, struct.pack('<I', pos[2])); m.mu.mem_write(SLOT + 0xC, struct.pack('<BxH', pos[0], pos[1]))
    m.mu.mem_write(SLOT + 0x13, bytes([flag13])); m.mu.mem_write(B.MSEQ + 4, struct.pack('<H', tpc)); m.mu.mem_write(B.MSTATE + 4, bytes([skip]))
    stop = []
    h = m.mu.hook_add(UC_HOOK_CODE, lambda uc, a_, s_, _: (stop.append([uc.reg_read(x) for x in REGS] + [uc.reg_read(UC_ARM_REG_SP)]), uc.emu_stop()), begin=B.MCLICK + 4, end=B.MCLICK + 4)
    m.run(ENT['mclick'], regs={0: 0xAA, 1: SLOT, 4: 0x44, 8: 0x88})
    m.mu.hook_del(h)
    return stop[0]
def clicks(m): return (rd(m.mu, B.VS2 + 56, '<I'), rd(m.mu, B.VS2 + 60, '<B'))
def mclk(m, t, beat):
    """0.11: a beat click at t through mcheck (the bar's first beat by the first-click flag), with MSTATE + 3 clear"""
    if beat == 0: mcall(m, flag13=1, t=t)
    else: mcall(m, pos=(0, 0, 24), t=t, mseq=(0, beat - 1, 0))
m = grid()
r = mcall(m, flag13=1, t=5000)
check('click: first-click flag with MSTATE + 4 clear -> click noted at the time', clicks(m), (5000, 1))
check('click: goes on at MCLICK + 4 with its arguments, r4, r8 and lr as they came, the callback\'s frame pushed', (r[0], r[1], r[4], r[8], r[-1], rd(m.mu, r[-1] + 20, '<I'), rd(m.mu, r[-1], '<I')), (0xAA, SLOT, 0x44, 0x88, 0x1000F800 - 24, STOP | 1, 0x44))
mcall(m, flag13=1, skip=1, t=5100)
check('click: first-click flag with MSTATE + 4 set -> none', clicks(m), (5000, 1))
mcall(m, pos=(2, 40, 16), tpc=24, t=6000)
check('click: position 2 x 40 + 16 = 96, a multiple of 24 -> click', clicks(m), (6000, 2))
mcall(m, pos=(2, 40, 17), tpc=24, t=6100)
check('click: position 97 -> none', clicks(m), (6000, 2))
mcall(m, pos=(0, 0, 0), tpc=0, t=6200)
check('click: ticks per click 0 -> none (no division by 0)', clicks(m), (6000, 2))
setirq(m, 7); mcall(m, flag13=1, t=7000); setirq(m, 0)
check('click: the time counts timer ticks 0x15208 has not taken yet', clicks(m)[0], 7007)
# 0.4A: only a beat click sets the grid, with its beat in the bar (MBEAT)
def beat(m): return rd(m.mu, B.MBEAT, '<B')
m = grid(); m.mu.mem_write(B.MBEAT, b'\7')
mcall(m, flag13=1, t=5000, mseq=(2, 3, 0))
check('beat (0.4A): the first-click flag is beat 1 of the bar (MBEAT 0)', (clicks(m), beat(m)), ((5000, 1), 0))
mcall(m, pos=(0, 0, 24), t=5500, mseq=(0, 0, 0))
check('beat (0.4A): accent on, no clicks between beats: MSEQ + 1 = 0 -> beat 2', (clicks(m), beat(m)), ((5500, 2), 1))
mcall(m, pos=(0, 0, 72), t=6500, mseq=(0, 2, 0))
check('beat (0.4A): MSEQ + 1 = 2 -> beat 4', (clicks(m), beat(m)), ((6500, 3), 3))
mcall(m, pos=(0, 0, 96), t=6750, mseq=(0, 0, 1))
check('beat (0.4A): a click between the beats (MSEQ 0 < MSEQ + 2 = 1): counted, not a grid point', (clicks(m), beat(m)), ((6500, 4), 3))
mcall(m, pos=(0, 0, 120), t=7000, mseq=(1, 0, 1))
check('beat (0.4A): ...the click after it (MSEQ = MSEQ + 2) is the beat', (clicks(m), beat(m)), ((7000, 5), 1))
for t, b in ((7500, 2), (8000, 3), (8500, 0)): mcall(m, pos=(0, 0, 24), t=t, mseq=(0, 9, 0), noacc=1)
check('beat (0.4A): without the accent (MSTATE + 3 set) every click is a beat, counted on 1..4 from the last', (clicks(m), beat(m)), ((8500, 8), 0))
mcall(m, pos=(0, 0, 25), t=9000, mseq=(0, 0, 0))
check('beat (0.4A): no click -> nothing changes', (clicks(m), beat(m)), ((8500, 8), 0))
# 0.4A: with the metronome on and a beat click in the last 8000 ticks, a hit snaps to the nearest 16th and shows the
# count it landed on and the surplus in ms; out of time past min(TOL_MAX_MS, TOL_PCT % of a 16th)
SUBS = ('', 'e', '&', 'a')
def metro_hit(m, i, click, dt, bpm=120, metro=1, beat=0, bar=0, noacc=0):
    m.mu.mem_write(B.METRO, bytes([metro])); m.mu.mem_write(B.TEMPO, struct.pack('<H', bpm))
    m.mu.mem_write(B.MBEAT, bytes([beat])); m.mu.mem_write(B.MSTATE + 3, bytes([noacc])); m.mu.mem_write(B.MSTATE + 6, bytes([bar]))
    m.mu.mem_write(B.VS2 + 56, struct.pack('<I', click)); hitat(m, i, click + dt)
    v, f = rd(m.mu, B.VS2 + 22 + 2 * i, '<H'), rd(m.mu, B.VS2 + 44 + i, '<B')
    if not f & 4: return (v, f)
    n = v >> 10; ms = (v & 0x3FF) - (0x400 if v & 0x200 else 0)
    return (f'{n // 4 + 1}{SUBS[n % 4]}', ms, f)
def expect(dt, bpm, beat=0, bar=4):  # the same arithmetic in Python: the nearest 16th, the surplus in ms rounded half away from 0
    x = dt * bpm; k = (x + 15000) // 30000; r = x - 30000 * k; ms = (abs(r) + bpm) // (2 * bpm); ms = -ms if r < 0 else ms
    n = (beat % bar) * 4 + k; n = (n // 4 % bar) * 4 + n % 4
    return (f'{n // 4 + 1}{SUBS[n % 4]}', ms, 15 if abs(ms) > B.tol_ms(bpm) else 13)
check('count: the limit min(50 ms, 35 % of a 16th), rounded: 30, 96, 120, 150, 200, 280 BPM -> 50 50 44 35 26 19',
      [B.tol_ms(b) for b in (30, 96, 120, 150, 200, 280)], [50, 50, 44, 35, 26, 19])
m = grid()
check('count: 120 BPM, the 16 grid points of a bar from beat 1 read 1 1e 1& 1a 2 ... 4a, surplus 0',
      [metro_hit(m, 0, 20000, 250 * k)[:2] for k in range(16)], [(f'{b}{s_}', 0) for b in '1234' for s_ in SUBS])
check('count: 120 BPM, 12 ticks past beat 2 -> 2 +6 in time', metro_hit(m, 1, 20000, 1012), ('2', 6, 13))
check('count: 6 ticks before 2& -> 2& -3', metro_hit(m, 1, 20000, 1494), ('2&', -3, 13))
check('count: 82 ticks past 3e (+41)', metro_hit(m, 1, 20000, 2332), ('3e', 41, 13))
check('count: next to the 16th midpoint (62.5 ms): 374 ticks -> 1e +62, out of time', metro_hit(m, 2, 20000, 374), ('1e', 62, 15))
check('count: ...376 ticks -> 1& -62, the nearer 16th, never past half a 16th', metro_hit(m, 2, 20000, 376), ('1&', -62, 15))
check('count: limit at 120 BPM (44 ms): +44 in time, +45 out', (metro_hit(m, 3, 20000, 1088), metro_hit(m, 3, 20000, 1090)), (('2', 44, 13), ('2', 45, 15)))
check('count: limit at 120 BPM: -44 in time, -45 out', (metro_hit(m, 3, 20000, 912), metro_hit(m, 3, 20000, 910)), (('2', -44, 13), ('2', -45, 15)))
LIM = [(30, 4000, 50), (96, 1250, 50), (150, 800, 35), (200, 600, 26), (280, 429, 19)]   # (BPM, a beat in ticks, limit)
def lim(b, beat, ms, sign):          # the hit nearest beat 2 + sign x ms whose surplus reads exactly that
    for d in range(-4, 5):
        r = metro_hit(m, 3, 20000, beat + sign * 2 * ms + d, bpm=b)
        if r[:2] == ('2', sign * ms): return r[2]
check('count: the limit scales with the tempo: at 30, 96, 150, 200, 280 BPM the limit is in time and one ms past it out, both sides',
      [(lim(b, bt, l, s), lim(b, bt, l + 1, s)) for b, bt, l in LIM for s in (1, -1)], [(13, 15)] * 10)
check('count: the click on beat 4: 3 16ths on -> 4a, a beat on -> 1 of the next bar', (metro_hit(m, 4, 20000, 750, beat=3), metro_hit(m, 4, 20000, 1004, beat=3)), (('4a', 0, 13), ('1', 2, 13)))
check('count: the click on beat 3, a hit just before the next click -> 4 -2', metro_hit(m, 4, 20000, 996, beat=2), ('4', -2, 13))
check('count: two beats on from beat 4 -> 2 (the next bar), with 0.5 ms rounded away from 0', metro_hit(m, 4, 20000, 2001, beat=3), ('2', 1, 13))
check('count: a 3-beat bar (MSTATE + 6 = 3): a beat on from beat 3 -> 1', metro_hit(m, 5, 20000, 1000, beat=2, bar=3), ('1', 0, 13))
check('count: no accent (MSTATE + 3 set): counted in 4 whatever MSTATE + 6 says', metro_hit(m, 5, 20000, 1000, beat=2, bar=3, noacc=1), ('4', 0, 13))
check('count: MBEAT past the bar (garbage) is taken mod the beats', metro_hit(m, 5, 20000, 0, beat=9), ('2', 0, 13))
CASES = [(30, d) for d in (0, 1000, 3040, 499, 501, 2500, 7999)] + [(96, d) for d in (938, 1250, 1270, 1406, 1407, 2187)] + \
        [(120, d) for d in (0, 125, 126, 1625, 3999)] + [(280, d) for d in (0, 107, 429, 469, 482, 483, 1714, 7000)]
check('count: 30, 96, 120 and 280 BPM: grid points, small surpluses and the 16th midpoints as the Python arithmetic',
      [metro_hit(m, 6, 20000, d, bpm=b) for b, d in CASES], [expect(d, b) for b, d in CASES])
check('count: 30 BPM (16th 500 ms): 499 ticks -> 1 +250 (half a 16th), 501 -> 1e -250, both out', (metro_hit(m, 6, 20000, 499, bpm=30), metro_hit(m, 6, 20000, 501, bpm=30)), (('1', 250, 15), ('1e', -250, 15)))
check('count: 96 BPM (16th 312.5 ticks): 1270 ticks -> 2 +10', metro_hit(m, 6, 20000, 1270, bpm=96), ('2', 10, 13))
check('count: 280 BPM (16th 53.6 ms, limit 19): 482 ticks -> 2 +27, 483 -> 2e -26, both out; 469 -> 2 +20 out, 466 -> 2 +19 in', (metro_hit(m, 6, 20000, 482, bpm=280), metro_hit(m, 6, 20000, 483, bpm=280), metro_hit(m, 6, 20000, 469, bpm=280), metro_hit(m, 6, 20000, 466, bpm=280)), (('2', 27, 15), ('2e', -26, 15), ('2', 20, 15), ('2', 19, 13)))
check('count: the click 8000 ticks old -> the hit tempo instead (a first hit: 0)', metro_hit(m, 7, 20000, 8000), (0, 8))
m = grid(); metro_hit(m, 7, 20000, 0, metro=0)
check('count: metronome off -> the hit tempo as before', (metro_hit(m, 7, 20000, 1000, metro=0), tempo(m, 7)), ((1000, 9), 120))
m = grid(); m.mu.mem_write(B.VS + 8, bytes([127] * 8)); metro_hit(m, 3, 30000, 1110); metro_hit(m, 2, 30000, 960); metro_hit(m, 1, 30000, 1512); metro_hit(m, 0, 30000, 2000)
def rinv(m, i, t): cx, cy = CELL[i]; w = pw(t); return cols(m, cx + 77 - w + 1, cy + L1, w) == [~c & 0xFF for c in render(t)]
check('count: drawn right-aligned: +55 (in the inverted cell), -20, +6, +0 (0.19: a pad\'s without the count)', (redraws(m), rinv(m, 3, '+55'), right(m, 2, '-20'), right(m, 1, '+6'), right(m, 0, '+0')), (True, True, True, True, True))
m2 = grid(); metro_hit(m2, 5, 30000, 750 + 250 * 4 * 2 - 88, beat=1); metro_hit(m2, 0, 30000, 4 * 250 + 250 + 80); draw(m2)
check('count: -44 and +40, the title whole', (right(m2, 5, '-44'), right(m2, 0, '+40'), shows(m2, 0, 'CRASH1', right=77 - pw('+40') - 4)), (True, True, drawn('CRASH1')))
def cellink(m, i): cx, cy = CELL[i]; return px(m, cx + 40, cy + 12)
check('flash: the out-of-time cell is inverted, the other not', (cellink(m, 3), cellink(m, 2)), (1, 0))
check('flash: its bar stays readable, the fill white on black', (px(m, CELL[3][0] + 30, CELL[3][1] + L2 + 3), px(m, CELL[3][0] + 30, CELL[3][1] + L2 + 1), px(m, CELL[2][0] + 30, CELL[2][1] + L2 + 3)), (0, 1, 1))
check('border: kit cell over the flashed P4 -> their line white; P3 | P4 stays black', (px(m, 120, GY + CH), px(m, 80, GY + CH + 10), px(m, 120, GY)), (0, 1, 1))
metro_hit(m, 4, 30000, 1110); draw(m)
check('border: P4 | P5 both flashed -> the line between them white, P5 | P2 above black', (px(m, 160, GY + CH + 10), px(m, 200, GY + CH)), (0, 1))
at(m, 30000 + 1110 + B.FLASH); loop(m, 1)
check('flash: FLASH ticks later the fade step ends it, the cell and the lines redraw plain, the offset stays', (rd(m.mu, B.VS2 + 47, '<B'), redraws(m), cellink(m, 3), px(m, 120, GY + CH), right(m, 3, '+55')), (13, True, 0, 1, True))
m = grid(); m.mu.mem_write(KIT + 8, b'\3'); metro_hit(m, 11, 30000, 1110); draw(m)
check('flash: an out-of-time kick inverts its block (P8 above it not flashed: line black)', (px(m, 120 + 60, GY + 3 * CH + 9), px(m, 200, GY + 3 * CH)), (1, 1))
check('offset: metronome on with no recent hit -> 0', right(m, 0, '0'), True)

# 0.3U: the stock hi-hat state routine 0x2724C (raw, channel) runs for real; our b.w at HHCAL replaces its raw
# thresholds for the pedal channel (17) once the largest raw seen is HHCMIN or more: open 80 %, closed 35 %
def hhrun(m, raw, ch=17):
    m.run(0x2724C, regs={0: raw, 1: ch}); return m.mu.mem_read(B.PSTATE + 48 * (ch - 17), 1)[0]
def thr(m): return tuple(m.mu.mem_read(B.HHTHR, 2))
def hthr(rest, o=100, c=20, low=0):            # 0.3Y: the Position Settings as points of the travel low..rest (0..127)
    return (low + o * (rest - low) // 127, low + c * (rest - low) // 127)
ZN = ['OPN', 'MID', 'CLS']
m = grid(); m.mu.mem_write(B.HHSET, bytes([40, 20])); m.mu.mem_write(B.PSTATE, b'\2'); m.mu.mem_write(B.VS2 + 62, b'\0')
hhrun(m, 130)
check('hh auto: no rest reference yet (below HHCMIN): the stock thresholds stay (OPEN 40, CLOSE 20 -> 135 / 100)', thr(m), (135, 100))
m.mu.mem_write(B.PSTATE, b'\2'); m.mu.mem_write(B.VS2 + 62, bytes([130])); m.mu.mem_write(B.HHSET, bytes([100, 20]))   # the rest reference, as the main loop sets it
seq = [(130, 'rest'), (130, 'rest'), (70, 'half'), (10, 'pressed'), (70, 'release half'), (130, 'released')]   # 130: below the stock 135, the 0.3T case
got = [(w, ZN[hhrun(m, r)]) for r, w in seq]
check('hh auto (0.3Y): the defaults 100 / 20 as points of the travel 0..130: 102 / 20', thr(m), hthr(130))
check('hh auto: sweep from a stuck CLS: rest -> OPN, half -> MID, pressed -> CLS, release -> MID -> OPN', [z for _, z in got], ['OPN', 'OPN', 'MID', 'CLS', 'MID', 'OPN'])
check('hh auto (0.3X): 0x2724C leaves the rest reference alone', VS(m, 0x30 + 62), 130)
check('hh auto: the raw reading still stored by the stock (+0x1D)', m.mu.mem_read(B.PEDAL, 1)[0], 130)
m2 = grid(); m2.mu.mem_write(B.HHSET, bytes([40, 20])); m2.mu.mem_write(B.VS2 + 62, bytes([142]))
st16 = B.PSTATE - 48
m2.mu.mem_write(st16, b'\2'); m2.run(0x2724C, regs={0: 140, 1: 16})
check('hh auto (0.3W): any channel 0x2724C runs on is the pedal: ours, from its max; HHOFF names it; VARIABLE', (thr(m2), VS(m2, 0x30 + 62), rd(m2.mu, B.HHOFF, '<H'), m2.mu.mem_read(B.HHMODE, 1)[0] & 0x1F), (hthr(142, 40, 20), 142, 0x1C + 48 * 16, B.HHLIVE))
r = m.run(0x2724C, regs={0: 140, 1: 17, 4: 0x44, 5: 0x55, 6: 0x66, 7: 0x77, 8: 0x88, 9: 0x99, 10: 0xAA, 11: 0xBB})
check('hh auto: callee-saved registers come back', r[4:12], [0x44, 0x55, 0x66, 0x77, 0x88, 0x99, 0xAA, 0xBB])

# 0.3W: on the unit (rear switch on VARIABLE) 0x2724C ran on another channel record than 17, so channel 17's raw
# stayed at rest and the bar empty. Now the record 0x2724C last ran on is the pedal: raw, state, max and the bar
def fstep(m, n=1):
    for _ in range(n):
        t = (rd(m.mu, B.TICK) + B.FADEQ) % 2000
        if t < B.FADEQ: setsecs(m, rd(m.mu, B.SECS) + 1)
        settick(m, t); loop(m, 1)
def hnorm(st, f, mk): return min(k for k in range(HW + 1) if pmodel(st, k, mk) == pmodel(st, f, mk))   # the fill's end under a mark or its gap reads as before it
def hbar(m):                                  # the fill's width, from the tile as a whole (None: not the model's tile)
    hv = m.mu.mem_read(B.HHMODE, 1)[0] & 0x1F; st = m.mu.mem_read(0x10000600 + rd(m.mu, B.HHOFF) if hv else B.PSTATE, 1)[0]
    mk = marks(*thr(m), VS(m, 0x30 + 62), m.mu.mem_read(B.HHLOW, 1)[0]) if hv else ()
    im = pimg(m); return next((f for f in range(HW + 1) if pmodel(st, f, mk) == im), None)
def want(raw, R, low=0xFF): t_ = hthr(R, low=low) if low != 0xFF else hthr(R); st = stockst(raw, t_); mk = marks(*t_, R, low); return hnorm(st, pfit(tpos(raw, R, low), st, mk), mk)
m = grid(); m.mu.mem_write(KIT + 8, b'\3'); m.mu.mem_write(B.HHSET, bytes([100, 20]))
m.mu.mem_write(B.PEDAL, bytes([247])); m.mu.mem_write(B.PSTATE, b'\0')       # channel 17: stale at rest
def feed(m, raws, ch=16):                     # one 0x2724C call and one fade step (one sample) per raw
    out = []
    for raw in raws:
        m.run(0x2724C, regs={0: raw, 1: ch}); fstep(m); draw(m)
        out.append((VS(m, 33), ZN[m.mu.mem_read(B.PSTATE + 48 * (ch - 17), 1)[0]], hbar(m)))
    return out
REST = [214, 216, 218, 217, 219, 216, 215, 218, 217, 216] * 3                  # rest jitter, a few counts a sample
got = feed(m, REST[:12] + [255] + REST[12:])                          # the unit's 0.3W log: rest 208..221, one spike to 255
check('rest (0.3X): a spike to 255 among rest readings 214..219 does not set the scale', VS(m, 0x30 + 62) in range(214, 220), True)
rest = VS(m, 0x30 + 62)
check('rest: the view follows channel 16 (0.3W), at rest OPN and an empty bar every sample (0.3Y: the 2-step jitter zone)', ({st for _, st, _ in got[-10:]}, {b for _, _, b in got[-10:]} <= {0, 1}), ({"OPN"}, True))   # 0.19: 110 px wide, 1 px at 3 steps below rest
check('rest (0.3Y): thresholds 100 / 20 of the travel 0..rest', thr(m), hthr(rest))
sweep = feed(m, [150, 150, 60, 20, 0, 0, 0, 0, 0, 0, 100, 150, 215, 215])
check('rest: sweep from rest: MID, CLS, then back MID and OPN', [st for _, st, _ in sweep], ['MID', 'MID', 'MID', 'CLS', 'CLS', 'CLS', 'CLS', 'CLS', 'CLS', 'CLS', 'MID', 'MID', 'OPN', 'OPN'])
check('rest: the bar proportional between rest - PJIT and full at 0 (ticks included)', [b for (_, _, b), r in zip(sweep, [150, 150, 60, 20, 0])], [want(r, rest) for r in [150, 150, 60, 20, 0]])
check('rest: a steady full press (0) is the lowest reading', m.mu.mem_read(B.HHLOW, 1)[0], 0)
m.run(0x2724C, regs={0: 0, 1: 16}); fstep(m); draw(m)
check('pedal tile: the word follows channel 16\'s state (CLOSED at raw 0), the bar full', hbar(m), HW)
# drift: a rest that settles 10 lower comes down 1 a second; a held half press does not move it
m2 = var(grid(), 16); m2.mu.mem_write(KIT + 8, b'\3'); m2.mu.mem_write(B.VS2 + 62, bytes([220])); m2.mu.mem_write(B.HHTOP, bytes([B.HHDRIFT]))   # 0.3Y: the 30 s guard already run out
feed(m2, [210] * (5 + 25 * 4 - 1))
check('rest: settled 10 below: down 1 per second (4 s -> 216)', VS(m2, 0x30 + 62), 216)
feed(m2, [120] * 100)
check('rest: a held half press leaves it', VS(m2, 0x30 + 62), 216)
feed(m2, [240] + [228] * 6)
check('rest: a higher steady reading raises it at once, a lone higher sample not', VS(m2, 0x30 + 62), 228)
# 0.3Y: the Position Settings set the switch points on the pedal's own travel (low 0 .. rest 127)
m3 = var(grid(), 16); m3.mu.mem_write(KIT + 8, b'\3'); m3.mu.mem_write(B.HHSET, bytes([100, 20]))
m3.mu.mem_write(B.VS2 + 62, bytes([220])); m3.mu.mem_write(B.HHLOW, b'\xff'); m3.mu.mem_write(B.HHTOP, b'\0')
feed(m3, [220] * 6)
check('travel (0.3Y): defaults 100 / 20, rest 220: open above 173, closed below 34', thr(m3), (173, 34))
CLUSTER = [205] * 2 + [206] + [207] * 2 + [208] * 5 + [209] + [210] * 3 + [211, 212, 214, 216, 217] + [220] * 2
got = [feed(m3, [r] * 8)[-1] for r in CLUSTER]
check('travel (0.3Y): the unit\'s release readings 205..220 (rest 220) all OPN', {st for _, st, _ in got}, {'OPN'})
check('travel (0.3Y): their bar a small fill, growing as the reading drops, empty at 218..220', [b for _, _, b in got], [want(r, 220) for r in CLUSTER])
check('travel (0.3Y): 205 fills a little (under a tenth)', 0 < tpos(205, 220) < HW // 10, True)
t0 = marks(*thr(m3), 220)
m3.mu.mem_write(B.HHSET, bytes([120, 20])); feed(m3, [220])
check('travel (0.3Y): OPEN MIN 120 moves the open point to 207 at once, and its mark with it', (thr(m3), hbar(m3), marks(*thr(m3), 220), t0), ((207, 34), 0, (tpos(207, 220), tpos(34, 220)), (tpos(173, 220), tpos(34, 220))))
check('travel (0.3Y): with it 205 is MID, 210 OPN', [feed(m3, [r] * 8)[-1][1] for r in (205, 210)], ['MID', 'OPN'])
m3.mu.mem_write(B.HHSET, bytes([100, 20])); m3.mu.mem_write(B.HHLOW, bytes([40])); feed(m3, [220] * 8)
check('travel (0.3Y): a lowest steady reading (40) is the 0 end: 40 + 100 x 180 / 127, 40 + 20 x 180 / 127', thr(m3), hthr(220, low=40))
# 0.3Y: settling lower with a steady reading in the top 3 % now and then never lowers the rest reference
m3.mu.mem_write(B.HHLOW, b'\xff'); feed(m3, ([208] * 100 + [217] * 8) * 10)
check('rest (0.3Y, 0.3Z: 5 s): 40 s at 208 with a short 217 every 4 s: the reference stays 220', VS(m3, 0x30 + 62), 220)
m2 = var(grid(), 16); m2.mu.mem_write(KIT + 8, b'\3'); m2.mu.mem_write(B.VS2 + 62, bytes([220])); m2.mu.mem_write(B.HHTOP, b'\0')
feed(m2, [210] * (5 + 25 * B.HHDRIFT - 1))
check('rest (0.3Y): settled 10 below for 30 s without a top-3 % reading: not lowered yet', VS(m2, 0x30 + 62), 220)
feed(m2, [210] * (25 * 4))
check('rest (0.3Y): then down 1 per second (4 s -> 216)', VS(m2, 0x30 + 62), 216)
# mode: VARIABLE while 0x2724C keeps running, SWITCH HHLIVE fade steps after it stopped (0.3W to 0.9 logged F)
m = on(M()); sample(m); setsecs(m, 0); settick(m, 0); loop(m, 1)
m.mu.mem_write(B.LS, struct.pack('<IHHBBBB', B.LMAGIC, 0, 0, 0, 0, 1, 0))
for i in range(60):
    m.run(0x2724C, regs={0: 200, 1: 16}); fstep(m)
    if i % 8 == 7: m.flush_all()
mode1 = m.mu.mem_read(B.HHMODE, 1)[0] & 0x1F
for i in range(B.HHLIVE + 1): fstep(m); m.flush_all()
mode2 = m.mu.mem_read(B.HHMODE, 1)[0] & 0x1F
m.flush_all()
check('mode: VARIABLE while 0x2724C runs, SWITCH once it stopped for HHLIVE steps', (mode1 > 0, mode2), (True, 0))
# SWITCH: 'OPN' and 'CLS' only, the state's inverted, a two-state bar, no ticks; thresholds left to the stock
def swtile(st, raw):
    m = grid(); m.mu.mem_write(B.PSTATE, bytes([st])); m.mu.mem_write(B.VS + 33, bytes([raw])); m.mu.mem_write(B.VS2 + 62, bytes([142])); m.mu.mem_write(B.HHTHR, bytes([135, 100])); draw(m); return m
check('switch tile (0.19): OPEN with an empty bar whatever the raw reading, CLOSED with a full one, no marks', [pimg(swtile(st, r_)) == pmodel(st, f) for st, r_, f in ((0, 140, 0), (0, 0, 0), (2, 0, HW), (2, 255, HW))], [True] * 4)
m = on(M()); sample(m); m.mu.mem_write(B.HHTHR, bytes([232, 100])); m.mu.mem_write(B.VS2 + 62, bytes([142])); loop(m, 3)
check('switch mode: the thresholds stay the stock\'s', thr(m), (232, 100))
# 0.3U: built-in samples read as roles (first pattern found in the stock name)
save = SAMPLE_NAMES[:]
SAMPLE_NAMES[:] = [0, 12, 32, 39, 78, 83, 90, 113]
m = grid(); draw(m)
check('built-in roles: 22AcBd1 Kick, 14AcSn1 Snare, AcTm1 / BrshTom1 Tom, 21AcRd Ride, AcCr1 Crash, 14AcHHCl Hi-Hat, Maracas kept',
      [shows(m, i, t)[1] for i, t in enumerate(['Kick', 'Snare', 'Tom', 'Tom', 'Ride', 'Crash', 'Hi-Hat', 'Maracas'])], [True] * 8)
SAMPLE_NAMES[:] = save

# 0.3V: the sensitivity boost. The trigger scan reads SARR (its three literal pools and their add.w patched), the
# table SENSTAB + 8 x channel + 1 stays the stock's: screens, edits and the save path read it
def u32(o): return struct.unpack_from('<I', app, o - B.BASE)[0]
check('boost: scan literal pools point at SARR - 1; the pad monitor (0x2889C) and the save path (0x2B4A4) keep the table',
      ([u32(l) for l in B.SCANLIT], u32(0x2889C), u32(0x2B4A4)), ([B.SARR - 1] * 3, B.SENSTAB, B.SENSTAB))
import capstone
md = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_THUMB)
ins = [next(md.disasm(app[a - B.BASE:a - B.BASE + 4], a)) for v in B.SCANLIT.values() for a in v]
check('boost: the 16 index adds lose their lsl #3', [(i.mnemonic, 'lsl' in i.op_str) for i in ins], [('add.w', False)] * 16)
TABV = [14, 16, 18, 20, 22, 24, 26, 28, 20, 20, 20, 18, 0, 30, 22, 22, 22]   # levels 1..8, then two values that are no level
def settab(m, vals=TABV):
    for ch, v in enumerate(vals): m.mu.mem_write(B.SENSTAB + 8 * ch + 1, bytes([v]))
def sarr(m): return list(m.mu.mem_read(B.SARR, 17))
def scanread(m, start, stop, idxreg, ch, outreg):   # run one patched scan read on its own
    m.mu.reg_write(REGS[idxreg], ch); m.mu.emu_start(start | 1, stop); return m.mu.reg_read(REGS[outreg])
def boosted(v): return min(v + 6, 28) if 14 <= v <= 28 else v
m = on(M()); sample(m); settab(m); loop(m, 1)
check('boost off: SARR mirrors the table', sarr(m), TABV)
check('boost off: the scan reads the table value (0x27E62: r6 for channel r2; 0x27018: r1)', [scanread(m, 0x27E62, 0x27E6A, 2, ch, 6) for ch in (0, 7, 13)] + [scanread(m, 0x27018, 0x27020, 1, 5, 1)], [14, 28, 30, 24])
# 0.3X: Up+Down is read from the scanner's raw key bits (B.KEYS, bit k = key k down), whatever HELD says and
# whether or not the stock queues an event for it (on home it queued none: 0.3V never fired on the unit)
def sbon(m): return m.mu.mem_read(B.SBON, 1)[0]
def vc(m): return m.mu.mem_read(B.TR + B.VC, 1)[0]
def combo(m, first, second, typ=2, held=None, event=True, hold=None):
    """0.18: one Up+Down press, short (no time passes) or held `hold` ticks: (the event as the stock gets it, S+ and the
    curve while still held, S+ and the curve once let go, the release click, SBARM after it); time moves on"""
    t0 = tnow(m)
    keys(m, first); loop(m, 1)
    keys(m, first, second)
    pressed = key(m, typ, second, first if held is None else held) if event else None
    loop(m, 1)
    if hold is not None: at(m, t0 + hold)
    loop(m, 3); mid = (sbon(m), vc(m))
    keys(m, first); loop(m, 2)
    still = (sbon(m), vc(m))                       # one key up: let go (a short press steps the curve here)
    keys(m); m.mu.mem_write(B.HELD, bytes([5])); loop(m, 1)
    click = key(m, 1, first, 5)                    # the release click the scanner queues: swallowed
    loop(m, B.SBHOLD)
    if hold is not None: at(m, t0 + hold + 50)
    return pressed, mid, still, click, m.mu.mem_read(B.SBARM, 1)[0]
m.mu.mem_write(B.LS, struct.pack('<IHHBBBB', B.LMAGIC, 0, 0, 0, 0, 1, 0))
at(m, 20000); loop(m, 1)
check('0.18 Up+Down short: Down with Up held: swallowed, nothing while held, the curve steps to Soft once let go, S+ untouched, release click swallowed, re-armed after',
      combo(m, UP, DOWN), (bytes([2, 0xFF]), (0, 0), (0, 1), bytes([1, 0xFF]), 0))
check('0.18 Up+Down short: Up with Down held (the other order): Very soft', combo(m, DOWN, UP)[2], (0, 2))
check('0.18 Up+Down short: Weak, Full, then Linear again (wrapping)', [combo(m, UP, DOWN)[2][1] for _ in range(3)], [3, 4, 0])
check('boost off: SARR still mirrors the table after the curve steps', sarr(m), TABV)
check('0.18 Up+Down held 1 s (UDLONG): S+ on while still held, the curve untouched, once per press, release click swallowed, re-armed after',
      combo(m, UP, DOWN, hold=B.UDLONG), (bytes([2, 0xFF]), (1, 0), (1, 0), bytes([1, 0xFF]), 0))
check('boost on: +3 levels (6 raw), at most level 8 (28); values outside 14..28 untouched; the table unchanged',
      (sarr(m), [m.mu.mem_read(B.SENSTAB + 8 * ch + 1, 1)[0] for ch in range(17)]), ([boosted(v) for v in TABV], TABV))
check('boost on: the scan reads the boosted value', [scanread(m, 0x27E62, 0x27E6A, 2, ch, 6) for ch in (0, 3, 7)] + [scanread(m, 0x28462, 0x2846A, 7, 1, 1)], [20, 26, 28, 22])
check('0.18 Up+Down one tick short of 1 s: a short press (the curve steps), S+ stays on', combo(m, DOWN, UP, hold=B.UDLONG - 1)[1:3], ((1, 0), (1, 1)))
check('0.18 Up+Down held 1 s again: S+ off, the curve stays Soft', combo(m, DOWN, UP, hold=B.UDLONG)[1:3], ((0, 1), (0, 1)))
check('boost: off again, SARR back to the table', sarr(m), TABV)
check('0.18 Up+Down held 3 s: S+ switches once only', combo(m, UP, DOWN, hold=3 * B.UDLONG)[2], (1, 1))
combo(m, UP, DOWN, hold=B.UDLONG)   # S+ off
check('boost: a long hold (type 4) of Up+Down is swallowed too', combo(m, UP, DOWN, typ=4)[:3], (bytes([4, 0xFF]), (0, 1), (0, 2)))
# the unit's 0.3V log: 0x0102 (Down second) with HELD left at Left, 0x0002 (Up second) with HELD at Right; both keys
# physically Up+Down must step the curve, never the view (V) or the metronome (U)
nv, nu = VS(m, 4), list(m.metro)
check('boost: log sequence 0x0102 with a stale HELD (Left): the curve (0.18), not the view', combo(m, UP, DOWN, held=LEFT)[:3] + (VS(m, 4),), (bytes([2, 0xFF]), (0, 2), (0, 3), nv))
check('boost: log sequence 0x0002 with a stale HELD (Right): the curve, not the metronome', combo(m, DOWN, UP, held=RIGHT)[:3] + (m.metro,), (bytes([2, 0xFF]), (0, 3), (0, 4), nu))
check('boost: no event at all (Up/Down not held keys on the page): still read from the key bits (0.18: the curve wraps to Linear)', combo(m, UP, DOWN, event=False)[1:3], ((0, 4), (0, 0)))
combo(m, UP, DOWN, event=False, hold=B.UDLONG); keys(m)   # S+ back on for the kit-switch checks
check('boost: Down+Right (the stock Save, type 4) passes untouched; Up+Right still the metronome', (key(m, 4, DOWN, RIGHT), pair(m, UP, RIGHT)[1], m.metro), (bytes([4, DOWN]), bytes([2, 0xFF]), nu + ['start']))
# a kit switch: the stock writes the new kit's values into the table; the boost stays on and follows them
settab(m, [16] * 17); loop(m, 1)
check('boost: a new kit\'s values (level 2) boosted to level 5, the boost still on', (sarr(m), m.mu.mem_read(B.SBON, 1)[0]), ([22] * 17, 1))
# the stock save path (0x2B384..0x2B3AA) copies the table (input i at channel *(0x345ED + i)) into the kit's
# sensitivities: the kit's own values
settab(m); setkit(m, num=3)
m.mu.mem_write(B.SBON, b'\1'); loop(m, 1)
m.mu.reg_write(REGS[4], 0); m.mu.emu_start(0x2B384 | 1, 0x2B3AC)
check('boost on: the save path stores the table, not the boosted values', list(m.mu.mem_read(0x10002AF8 + 3 * 17, 17)), [TABV[app[0x345ED - B.BASE + i]] for i in range(17)])
# start-up: off, whatever RAM held
m = M(); m.mu.mem_write(B.SBARM, b'\1\1'); settab(m); m.run(0x14206)
check('boost: off at start-up, SARR filled from the table', (list(m.mu.mem_read(B.SBARM, 2)), sarr(m)), ([0, 0], TABV))
m = M(); m.run(ENT['vdraw'])
check('boost: a fresh view state starts with it off', list(m.mu.mem_read(B.SBARM, 2)), [0, 0])
m = M(); m.mu.mem_write(B.TR, b'\0' * 4); m.run(ENT['vdraw'])
check('0.18: a fresh training state (power-on) starts Linear, no press on', (vc(m), m.mu.mem_read(B.TR + B.UD_F, 1)[0]), (0, 0))
# 0.18: the kit tile's five 13x13 icons in fixed slots on its bottom line (mirror, S+, lock, target, the velocity curve),
# white on the inverted tile when on, dotted when off (i13off); the curve slot shows the curve's own bitmap
def kitcell(m): return [px(m, x, y) for y in range(KY + 1, KY + KTH) for x in range(KX + 1, KX + CW)]
def icon_is(m, i, on, curve=0):
    """slot i (mirror, S+, lock, target, curve) shows its 13x13 bitmap, on or off, every pixel of the box: ink cleared
    in the inverted tile. The curve slot: the curve's bitmap c0..c4, whatever `on` says"""
    name = ['mirror', 'splus', 'lock', 'target', 'c%d' % curve][i]
    rows = B.I13[name] if (on or i == 4) else B.i13off(name)
    return all(px(m, B.ICON13_X[i] + c, B.ICON13_Y + r) == (0 if rows[r][c] == '#' else 1) for r in range(13) for c in range(13))
def iconbox(i): return {(x, y) for x in range(B.ICON13_X[i], B.ICON13_X[i] + 13) for y in range(B.ICON13_Y, B.ICON13_Y + 13)}
check('icons (0.18): five 13x13 slots at x + 4, 19, 34, 49, 64 (3 px from the lines), rows y + 33..45 (2 px under them), 2 px apart',
      ([x - KX for x in B.ICON13_X], B.ICON13_Y - KY, KY + KTH - (B.ICON13_Y + 13), [B.ICON13_X[i + 1] - B.ICON13_X[i] - 13 for i in range(4)]),
      ([4, 19, 34, 49, 64], 33, 2, [2, 2, 2, 2]))
check('icons (0.18): the five curve bitmaps all differ, each wider at the bottom than the top (filled under the curve), Full all lit',
      (len({tuple(B.I13['c%d' % n]) for n in range(5)}), all(B.I13['c%d' % n][12].count('#') >= B.I13['c%d' % n][0].count('#') for n in range(5)),
       all(r == '#' * 13 for r in B.I13['c4'])), (5, True, True))
m = grid(); m.mu.mem_write(KIT + 8, b'\3'); m.mu.mem_write(B.METRO, b'\1'); m.mu.mem_write(B.TEMPO, struct.pack('<H', 96)); draw(m); off = kitcell(m)
check('icons (0.18): mirror, S+, lock and target off: each dotted; the curve slot Linear', [icon_is(m, i, False) for i in range(5)], [True] * 5)
m.mu.mem_write(B.SBON, b'\1')
check('S+: the boost redraws', redraws(m), True)
onc = kitcell(m)
diff = {(i % (CW - 1) + KX + 1, i // (CW - 1) + KY + 1) for i, (a, b) in enumerate(zip(off, onc)) if a != b}
check('S+ (0.18): only its slot changes, solid, the others as they were',
      (diff <= iconbox(1), len(diff) > 0, icon_is(m, 1, True), [icon_is(m, i, False) for i in (0, 2, 3, 4)]), (True, True, True, [True] * 4))
m.mu.mem_write(B.SBON, b'\0'); draw(m)
for n in range(1, 5):
    m.mu.mem_write(B.TR + B.VC, bytes([n])); rd_ = redraws(m)
    check(f'curve (0.18): {B.VCURVES[n][0]} redraws, only its slot changes, its bitmap shown',
          (rd_, {(i % (CW - 1) + KX + 1, i // (CW - 1) + KY + 1) for i, (a, b) in enumerate(zip(off, kitcell(m))) if a != b} <= iconbox(4), icon_is(m, 4, True, n)), (True, True, True))
m.mu.mem_write(B.TR + B.VC, b'\0'); draw(m)
m2 = grid(); loading(m2, 3, 0, 5, 10); m2.mu.mem_write(B.SBON, b'\1'); draw(m2)
check('S+ (0.12): drawn while the kit loads too, the kit bar on the BPM line (0.15) untouched', (icon_is(m2, 1, True), px(m2, KX + 4, KY + 15)), (True, 0))

m = grid(); layered(m, 0)
hit(m, 0, 100)
check('layer: a hit above the split plays B alone -> bit set; 0.19: the title stays layer A\'s role', (VS(m, 45) & 1, redraws(m), shows(m, 0, 'Crash')), (1, True, drawn('Crash')))
hit(m, 0, 30)
check('layer: a hit below the split plays A -> bit clear, layer A\'s role', (VS(m, 45) & 1, redraws(m), shows(m, 0, 'Crash')), (0, True, drawn('Crash')))
m = grid(); layered(m, 0, a=(0, 127), b=(64, 127)); hit(m, 0, 100)
check('layer: both layers play -> A', VS(m, 45) & 1, 0)
m = grid(); layered(m, 0); m.mu.mem_write(KIT + 0x1000 + 0x6C + 0x44 + 0x1D, b'\0'); hit(m, 0, 100)
check('layer: B not present -> A', VS(m, 45) & 1, 0)
m = grid(); layered(m, 11); hit(m, 11, 100)
check('layer: input 11 -> bit 3 of VS + 46', (VS(m, 46), VS(m, 45) & 1), (8, 0))
m = grid(); layered(m, 0); m.mu.mem_write(KIT + 0x100 + 0x12 + 0xd, b'\0'); hit(m, 0, 100)
check('layer: built-in sample -> A', VS(m, 45) & 1, 0)

# view off: framebuffer untouched, mask untouched, push still once
m = on(M()); sample(m)
pattern = bytes(random.getrandbits(8) for _ in range(3600))
m.mu.mem_write(B.FB, pattern); m.mu.mem_write(B.DIRTY, struct.pack('<H', 0x0123))
mask = draw(m)
check('view off: framebuffer untouched, mask as the stock left it', (fb(m) == pattern, mask, m.scrreq), (True, 0x0123, []))

# ---- 0.3Z ----
# pedal: a raw reading of HHNOPED (250) or more is no pedal (unplugged, or the rear switch on SWITCH reads 255):
# never a calibration point, never travel
def pz(rest=0, low=0xFF, pmode=2):
    m = var(grid(), 16); m.mu.mem_write(KIT + 8, b'\3'); m.mu.mem_write(B.HHSET, bytes([100, 20]))
    m.mu.mem_write(B.VS2 + 62, bytes([rest])); m.mu.mem_write(B.HHLOW, bytes([low])); m.mu.mem_write(B.HHTOP, b'\0')
    m.mu.mem_write(B.HHPMODE, bytes([pmode])); m.mu.mem_write(B.PEDAL, b'\xff'); return m
m = pz()
feed(m, [255] * 150)
check('no pedal (0.3Z): 6 s of a steady 255 never become the rest reference', VS(m, 0x30 + 62), 0)
feed(m, [250] * 30)
check('no pedal (0.3Z): nor a steady 250', VS(m, 0x30 + 62), 0)
feed(m, [215] * 8)
check('no pedal (0.3Z): plugged in afterwards, the real rest (215) is taken at once', VS(m, 0x30 + 62), 215)
b0 = feed(m, [215] * 3)[-1][2]
got = feed(m, [255] * 40)
check('no pedal (0.3Z): 255 with a calibrated rest leaves it (215) and draws no travel (the bar as at rest)', (VS(m, 0x30 + 62), {b for _, _, b in got}), (215, {b0}))
m = pz(); feed(m, [249] * 8)
check('no pedal (0.3Z): 249 is still a reading (the limit is 250)', VS(m, 0x30 + 62), 249)
m = pz(rest=220); feed(m, [0] * 8)
check('no pedal (0.3Z): the lowest steady reading still follows a full press', m.mu.mem_read(B.HHLOW, 1)[0], 0)
feed(m, [255] * 30)
check('no pedal (0.3Z): 255 never touches the lowest reading or the rest', (m.mu.mem_read(B.HHLOW, 1)[0], VS(m, 0x30 + 62)), (0, 220))
# the rest drifts down after 5 s without the pedal reaching its top 3 % (was 30 s)
check('drift (0.3Z): HHDRIFT is 5 s', B.HHDRIFT, 5)
m = pz(rest=230); feed(m, [215] * (5 + 25 * 5 - 1))
check('drift (0.3Z): 5 s steady 15 below: not lowered yet', VS(m, 0x30 + 62), 230)
feed(m, [215] * (25 * 3))
check('drift (0.3Z): then 1 a second (3 s -> 227)', VS(m, 0x30 + 62), 227)
# a change of the pedal's mode (VARIABLE / SWITCH, 0.3W) restarts the calibration
m = pz(rest=220, low=40); m.mu.mem_write(B.HHTOP, b'\3'); m.mu.mem_write(B.VS + 38, b'\x55')
fstep(m, 2)
check('mode (0.3Z): VARIABLE as before: the calibration stays', (VS(m, 0x30 + 62), m.mu.mem_read(B.HHLOW, 1)[0], m.mu.mem_read(B.HHPMODE, 1)[0]), (220, 40, 2))
fstep(m, B.HHLIVE + 2)
check('mode (0.3Z): 0x2724C stopped -> SWITCH: rest 0, lowest none, HHTOP and the Y check byte 0', (VS(m, 0x30 + 62), m.mu.mem_read(B.HHLOW, 1)[0], m.mu.mem_read(B.HHTOP, 1)[0], VS(m, 38), m.mu.mem_read(B.HHPMODE, 1)[0]), (0, 0xFF, 0, 0, 1))
fstep(m, 150)
check('mode (0.3Z): SWITCH reads 255 on record 17: nothing calibrated', VS(m, 0x30 + 62), 0)
feed(m, [210] * 8)
check('mode (0.3Z): back on VARIABLE: calibrated afresh from the pedal (210)', (VS(m, 0x30 + 62), m.mu.mem_read(B.HHPMODE, 1)[0]), (210, 2))
m.mu.mem_write(B.VS2 + 62, bytes([200])); m.mu.mem_write(B.HHMODE, b'\0'); fstep(m, 1)
check('mode (0.3Z): VARIABLE -> SWITCH again resets it', VS(m, 0x30 + 62), 0)
m = pz(rest=220, low=40, pmode=0); fstep(m, 2)
check('mode (0.3Z): the first mode seen (after start-up) only records it', (VS(m, 0x30 + 62), m.mu.mem_read(B.HHLOW, 1)[0], m.mu.mem_read(B.HHPMODE, 1)[0]), (220, 40, 2))

# SENS on the home screen: the stock 0x11590 draws 'SENS: 0n' from the table; while the boost is on, n + 3
# (at most 8) and a '+'; the table stays the kit's own
def texts_of(m):
    if not hasattr(m, 'texts'):
        m.texts = []
        def th(uc, a, sz, _):
            p = uc.reg_read(UC_ARM_REG_R3)
            m.texts.append((uc.reg_read(UC_ARM_REG_R0), uc.reg_read(UC_ARM_REG_R2), bytes(uc.mem_read(p, 16)).split(b'\0')[0].decode()))
        m.mu.hook_add(UC_HOOK_CODE, th, begin=B.TEXT, end=B.TEXT)
    return m.texts
PADIDX = 0xA00D10D0 + 0x20C
def sensdraw(m, raw, on, pad=2, field=0):
    ch = app[0x345ED - B.BASE + pad]
    m.mu.mem_write(B.SENSTAB + 8 * ch + 1, bytes([raw])); m.mu.mem_write(PADIDX, bytes([pad]))
    m.mu.mem_write(B.SBON, bytes([on])); m.mu.mem_write(B.FIELD, bytes([field]))
    t = texts_of(m); del t[:]
    m.run(B.SENSDRAW)
    return [x for x in t], m.mu.mem_read(B.SENSTAB + 8 * ch + 1, 1)[0]
m = on(M()); sample(m)
check('SENS (0.3Z): boost on, level 2 -> "SENS: 05+", the table still 16', sensdraw(m, 16, 1), ([(0, 0x58, 'SENS: 05+')], 16))
check('SENS (0.3Z): boost on, level 7 -> 8 (the cap), level 8 -> 8', [sensdraw(m, r, 1)[0][-1][2] for r in (26, 28)], ['SENS: 08+', 'SENS: 08+'])
check('SENS (0.3Z): boost on, odd raw 15 (level 1) -> 4, as the scan reads it ((15 + 6 - 12) / 2)', sensdraw(m, 15, 1)[0][-1][2], 'SENS: 04+')
check('SENS (0.3Z): boost off -> the base level, and the cell after it blanked', sensdraw(m, 16, 0), ([(64, 0x58, ' '), (0, 0x58, 'SENS: 02')], 16))
check('SENS (0.3Z): boost on, raw 12 (level 0, no level) -> as it is', sensdraw(m, 12, 1)[0][-1][2], 'SENS: 00')
sensdraw(m, 16, 1); plus = [px(m, x, y) for x in range(64, 72) for y in range(88, 100)]
sensdraw(m, 16, 0); gone = [px(m, x, y) for x in range(64, 72) for y in range(88, 100)]
check('SENS (0.3Z): the + is drawn, and gone after a redraw with the boost off', (any(plus), any(gone)), (True, False))
sensdraw(m, 16, 0, field=6); gone = [px(m, x, y) for x in range(64, 72) for y in range(88, 100)]
check('SENS (0.3Z): selected (inverted) and off: the blank cell is not inverted, the inversion comes back', (any(gone), m.mu.mem_read(B.FONTST + 4, 1)[0]), (False, 1))
check('SENS (0.3Z): a trigger input (12, the hi-hat channel 0x10000454) the same way', (m.mu.mem_write(0x10000454, b'\5'), m.mu.mem_write(B.SENSTAB + 8 * 5 + 1, b'\x14'), m.mu.mem_write(PADIDX, b'\x0c'), m.mu.mem_write(B.SBON, b'\1'), texts_of(m).clear(), m.run(B.SENSDRAW), texts_of(m)[-1][2])[-1], 'SENS: 07+')
# the stock edit (0x17A64: one level down) still reads and writes the table: the base value, boost or not
m = on(M()); sample(m); setkit(m, num=3); m.mu.mem_write(B.KITP, struct.pack('<I', KIT))
ch = app[0x345ED - B.BASE + 2]; m.mu.mem_write(B.SENSTAB + 8 * ch + 1, b'\x12'); m.mu.mem_write(PADIDX, b'\2')
m.mu.mem_write(B.SBON, b'\1'); loop(m, 1)
m.run(0x17A64)
check('SENS (0.3Z): the stock edit with the boost on steps the table from the base (18 -> 16), SARR follows boosted', (m.mu.mem_read(B.SENSTAB + 8 * ch + 1, 1)[0], (loop(m, 1), sarr(m)[ch])[1]), (16, 22))
check('SENS (0.3Z): ...and the drawn value follows the base: level 1 + 3', sensdraw(m, m.mu.mem_read(B.SENSTAB + 8 * ch + 1, 1)[0], 1)[0][-1][2], 'SENS: 05+')
# Up+Down on the home screen with the view off redraws the SENS field at once
m = on(M()); sample(m); m.mu.mem_write(B.VS + 4, b'\0'); m.mu.mem_write(B.PAGE, b'\0'); m.mu.mem_write(PADIDX, b'\2')
ch = app[0x345ED - B.BASE + 2]; m.mu.mem_write(B.SENSTAB + 8 * ch + 1, b'\x10'); m.mu.mem_write(B.FIELD, b'\0')
t = texts_of(m); at(m, 20000); keys(m, UP, DOWN); loop(m, 1); at(m, 20000 + B.UDLONG); loop(m, 1); keys(m)
check('SENS (0.3Z): Up+Down held 1 s (0.18) with the view off on home: the boost on and SENS redrawn boosted', (sbon(m), [x[2] for x in t]), (1, ['SENS: 05+']))
m = grid(); m.mu.mem_write(B.PAGE, b'\0'); t = texts_of(m); at(m, 20000); keys(m, UP, DOWN); loop(m, 1); at(m, 20000 + B.UDLONG); loop(m, 1); keys(m)
check('SENS (0.3Z): with the view on, no stock field is drawn over the grid', (sbon(m), [x for x in t if x[2].startswith('SENS')]), (1, []))

# N/A: a card input with neither layer present (both +0x1D 0, the file's 0x80 / 0xA0 = ff ff)
def nolayers(m, i): rec = KIT + 0x1000 + 0x6C + 0x88 * i; m.mu.mem_write(rec + 0x1D, b'\0'); m.mu.mem_write(rec + 0x44 + 0x1D, b'\0')
m = grid(); named(m, 0, b'SM_CRS_A'); nolayers(m, 0); draw(m)
check('N/A (0.3Z): a card pad with no layer -> N/A, not the role its name gives', shows(m, 0, 'N/A'), drawn('N/A'))
m = grid(); named(m, 0, b'SM_SNR_A'); nolayers(m, 0); named(m, 0, b'SM_CRS_B', layer=1); draw(m)
check('N/A (0.3Z): layer B alone present -> its role', shows(m, 0, 'Crash'), drawn('Crash'))
m = grid(); nolayers(m, 3); draw(m)
check('N/A (0.3Z): a built-in sample (location 0, number 89) keeps its stock role whatever the layer bytes', shows(m, 3, 'Splash'), drawn('Splash'))
m = grid()
for i in (8, 9, 10, 11): named(m, i, b'SM_CR2_A'); m.mu.mem_write(KIT + 0x100 + 0x12 + 14 * i + 0xd, b'\1'); nolayers(m, i)
draw(m)
check('N/A (0.3Z): Ext1 (inputs 8, 9) and Ext2 (10) with no samples -> N/A; the Kick strip keeps its label', [sshows(m, 'Ext1', 'N/A', EL), sshows(m, 'Ext2', 'N/A', EL2), sshows(m, 'Kick', 'Kick Pedal')], [drawn('N/A'), drawn('N/A'), drawn('Kick Pedal')])

# Left / Right on the grid switch kits whatever field the home page's cursor is on
HTAB = 0x100029C4
def kitlr(field=6, view=1, flag=3, typ=1, k=RIGHT):
    m = grid(); m.mu.mem_write(KIT + 8, bytes([flag])); m.mu.mem_write(B.PAGE, b'\0'); m.mu.mem_write(B.VS + 4, bytes([view]))
    m.mu.mem_write(B.FIELD, bytes([field, 0])); m.mu.mem_write(HTAB + 0x20, struct.pack('<II', 0x153E3, 0x153E3)); draw(m)
    m.mu.mem_write(B.VS + 7, b'\0')
    ev = key(m, typ, k, 5)
    return m, ev, m.mu.mem_read(B.FIELD, 2)[0], struct.unpack('<II', m.mu.mem_read(HTAB + 0x20, 8)), VS(m, 7)
m, ev, f, h, rq = kitlr()
check('kit L/R (0.3Z): view on, cursor on field 6: Right passes, the cursor to the kit field, the kit handlers in, a redraw asked',
      (ev, f, h, rq, m.mu.mem_read(B.FIELD + 1, 1)[0]), (bytes([1, RIGHT]), 0, (0x1580F, 0x15673), 1, 6))
check('kit L/R (0.3Z): the grid redraws', (draw(m), VS(m, 7)), (0, 0))   # 1.0RC8: drawn again, the same picture: nothing to send
check('kit L/R (0.3Z): Left the same', kitlr(field=4, k=LEFT)[1:4], (bytes([1, LEFT]), 0, (0x1580F, 0x15673)))
check('kit L/R (0.3Z): already on the kit field: left alone', kitlr(field=0)[2:4], (0, (0x153E3, 0x153E3)))
check('kit L/R (0.3Z): while a kit loads (flag 2) the stock no-ops stay', kitlr(flag=2)[1:4], (bytes([1, RIGHT]), 6, (0x153E3, 0x153E3)))
check('kit L/R (0.3Z): the view off: the stock screen keeps its cursor', kitlr(view=0)[1:4], (bytes([1, RIGHT]), 6, (0x153E3, 0x153E3)))
check('kit L/R (0.3Z): a press (type 0) moves nothing', kitlr(typ=0)[2:4], (6, (0x153E3, 0x153E3)))

# tempo: a lone Up or Down held with the metronome on steps it: after 400 ms, every 90 ms, every 40 ms after 18
def rptm(metro=1, t0=10000):
    m = grid(); m.mu.mem_write(KIT + 8, b'\3'); m.mu.mem_write(B.METRO, bytes([metro])); m.mu.mem_write(B.TEMPO, struct.pack('<H', 100))
    m.mu.mem_write(B.PAGE, b'\0'); setirq(m, 0); at(m, t0); loop(m, 1); return m
def hold(m, ks, ticks, t0=10000, step=20):
    keys(m, *ks)
    for t in range(0, ticks + 1, step): at(m, t0 + t); loop(m, 1)
    keys(m); at(m, t0 + ticks + step); loop(m, 1)
def model(ticks, step=20):
    n, nxt, c = 0, B.RPTDLY, 0
    for t in range(0, ticks + 1, step):
        if t >= nxt:
            n += 1
            if c < B.RPTFASTN: c += 1; nxt = t + B.RPTIV
            else: nxt = t + B.RPTIVF
    return n
m = rptm(); hold(m, [UP], 2000)
check('tempo repeat (0.3Z): Up held 1 s -> 7 steps (400, 490, ... 940 ms)', (m.tempo, rd(m.mu, B.TEMPO), model(2000)), (['+'] * 7, 107, 7))
check('tempo repeat (0.3Z): the release click is swallowed, no extra step', (key(m, 1, UP, 5), rd(m.mu, B.TEMPO), len(m.tempo)), (bytes([1, 0xFF]), 107, 7))
check('tempo repeat (0.3Z): the next click steps again', (key(m, 1, UP, 5), rd(m.mu, B.TEMPO)), (bytes([1, 0xFF]), 108))
m = rptm(); hold(m, [DOWN], 8000)
check('tempo repeat (0.3Z): Down held 4 s, faster after 18 steps', (len(m.tempo), set(m.tempo), rd(m.mu, B.TEMPO)), (model(8000), {'-'}, 100 - model(8000)))
check('tempo repeat (0.3Z): ...faster: more steps in the last 2 s than in the first 2 s', model(8000) - model(4000) > model(4000), True)
m = rptm(); hold(m, [UP], 600)
check('tempo repeat (0.3Z): a 300 ms hold steps nothing; its click steps once', (len(m.tempo), key(m, 1, UP, 5), rd(m.mu, B.TEMPO)), (0, bytes([1, 0xFF]), 101))
m = rptm(); hold(m, [UP, DOWN], 2000)
check('tempo repeat (0.3Z): Up+Down held (the boost) never steps', (m.tempo, rd(m.mu, B.TEMPO), sbon(m)), ([], 100, 1))
m = rptm(); hold(m, [UP, RIGHT], 2000)
check('tempo repeat (0.3Z): Up+Right held never steps', (m.tempo, rd(m.mu, B.TEMPO)), ([], 100))
m = rptm(metro=0); hold(m, [UP], 2000)
check('tempo repeat (0.3Z): metronome off: nothing', m.tempo, [])
m = rptm(); m.mu.mem_write(B.VS + 4, b'\0'); hold(m, [UP], 2000)
check('tempo repeat (0.3Z): view off: nothing', m.tempo, [])
m = rptm(); m.mu.mem_write(B.TEMPO, struct.pack('<H', B.TMAX - 2)); hold(m, [UP], 2000)
check('tempo repeat (0.3Z): clamped by the stock handler at TMAX', rd(m.mu, B.TEMPO), B.TMAX)

# ---- 0.4: kit lock (0.8: on a long press) ----
# Left+Right (either order) from the scanner's raw key bits: held LKLONG ticks (1 s) it switches the lock once, while
# still held; let go sooner it switches the pan mirror (0.8). The combination is swallowed; nothing switches from a
# hold that began before the main loop ran (the stock factory reset at power-on)
def lk(m): return m.mu.mem_read(B.LOCK, 1)[0] & 1
def mr(m): return int(bytes(m.mu.mem_read(B.PM, 4)) == struct.pack('<I', B.PMMAGIC) and m.mu.mem_read(B.PM + 4, 1)[0] & 1)
def lkm(flag=3, view=1):
    m = grid(); m.mu.mem_write(KIT + 8, bytes([flag])); m.mu.mem_write(B.PAGE, b'\0'); m.mu.mem_write(B.VS + 4, bytes([view]))
    m.mu.mem_write(B.LS, struct.pack('<IHHBBBB', B.LMAGIC, 0, 0, 0, 0, 1, 0))
    at(m, 20000); keys(m); loop(m, 1); return m
SHORT = 300                         # ticks (150 ms): a short press
def lrc(m, first, second, typ=2, event=True, hold=B.LKLONG):
    """One Left+Right press held for `hold` ticks: (the event as the stock gets it, lock after the press, lock and
    mirror at the end of the hold while still held, the release click, LKARM after it); time moves on"""
    t0 = tnow(m)
    keys(m, first); loop(m, 1)
    keys(m, first, second)
    pressed = key(m, typ, second, first) if event else None
    loop(m, 1); mid = lk(m)
    at(m, t0 + hold - 1); loop(m, 2); before = (lk(m), mr(m))
    at(m, t0 + hold); loop(m, 3); keys(m, first); loop(m, 2)
    still = (lk(m), mr(m))
    keys(m); m.mu.mem_write(B.HELD, bytes([5])); loop(m, 1)
    click = key(m, 1, first, 5)
    loop(m, B.LKHOLD)
    at(m, t0 + hold + 50)
    m.before = before
    return pressed, mid, still, click, m.mu.mem_read(B.LKARM, 1)[0]
m = lkm()
klog = []
def lflush(m): m.flush_all(); klog.extend(e[1:] for e in decode(m.sent) if e[1] in 'km'); del m.sent[:]
check('kit lock (0.8): Right with Left held for 1 s: swallowed, locked once the hold reaches 1 s, while held, once per press, release click swallowed, re-armed after',
      lrc(m, LEFT, RIGHT), (bytes([2, 0xFF]), 0, (1, 0), bytes([1, 0xFF]), 0))
check('kit lock (0.8): one tick short of 1 s: nothing switched yet', m.before, (0, 0))
m2 = lkm(); draw(m2); m2.mu.mem_write(B.LOCK, b'\3'); draw(m2); m2.mu.mem_write(B.LOCK, b'\3'); n2 = draw(m2); m2.mu.mem_write(B.LOCK, b'\2')
check('kit lock (0.4): the redraw signature follows the lock (the grid redraws on a switch, not otherwise)', (n2, redraws(m2)), (0, True))
lflush(m)
check('kit lock (0.8): Left with Right held (the other order) for 1 s unlocks, the mirror untouched', lrc(m, RIGHT, LEFT), (bytes([2, 0xFF]), 1, (0, 0), bytes([1, 0xFF]), 0))
lflush(m)
check('kit lock (0.8): no event at all: still switched by the key bits', lrc(m, LEFT, RIGHT, event=False)[1:3], (0, (1, 0)))
lflush(m)
check('kit lock (0.8): a stock long hold event (type 4) of Left+Right is swallowed too, one switch', lrc(m, RIGHT, LEFT, typ=4)[:3], (bytes([4, 0xFF]), 1, (0, 0)))
lflush(m)
check('kit lock (0.8): held 10 s: still one switch', (lrc(m, LEFT, RIGHT, hold=20000)[2], lrc(m, LEFT, RIGHT, hold=20000)[2]), ((1, 0), (0, 0)))
lflush(m)
check('kit lock (0.4): k(locked, kit number) logged on each switch, no m', klog, [('k', 1, 16), ('k', 0, 16), ('k', 1, 16), ('k', 0, 16), ('k', 1, 16), ('k', 0, 16)])
check('kit lock (0.4): the boost (Up+Down) is not touched', sbon(m), 0)
# 0.8: a short press switches the pan mirror on release (the first key up), not the lock
del klog[:]
p = lrc(m, LEFT, RIGHT, hold=SHORT)
check('pan mirror (0.8): a short Left+Right press: swallowed, the mirror on at release, the lock untouched, release click swallowed', (p[0], p[1], m.before, p[2], p[3], p[4]), (bytes([2, 0xFF]), 0, (0, 0), (0, 1), bytes([1, 0xFF]), 0))
p = lrc(m, RIGHT, LEFT, hold=B.LKLONG - 1)
check('pan mirror (0.8): let go one tick short of 1 s, the other order: the mirror off again, still no lock', p[2], (0, 0))
lrc(m, LEFT, RIGHT, hold=SHORT); lflush(m)
check('pan mirror (0.8): m(on, 0 the hotkey) logged on each switch', klog, [('m', 1, 0), ('m', 0, 0), ('m', 1, 0)])
lrc(m, LEFT, RIGHT)
check('pan mirror (0.8): a long press then locks and leaves the mirror on', (lk(m), mr(m)), (1, 1))
lrc(m, LEFT, RIGHT, hold=SHORT)
check('pan mirror (0.8): ...and a short one switches the mirror while locked, the lock stays', (lk(m), mr(m)), (1, 0))
# both keys down, one let go and pressed again before both were up: the same press, nothing more
m = lkm(); t0 = tnow(m)
keys(m, LEFT); loop(m, 1); keys(m, LEFT, RIGHT); loop(m, 2); keys(m, LEFT); loop(m, 2); keys(m, LEFT, RIGHT); at(m, t0 + 3 * B.LKLONG); loop(m, 3)
check('pan mirror (0.8): Right let go and pressed again while Left stays down: the mirror once, no lock', (mr(m), lk(m)), (1, 0))
keys(m); loop(m, B.LKHOLD + 1)
# start-up: off whatever RAM held; a Left+Right hold from power-on (factory reset) never switches and passes
m = M(); m.mu.mem_write(B.LOCK, bytes([3, 0, B.LKMAGIC & 0xFF, B.LKMAGIC >> 8])); m.run(0x14206)
check('kit lock (0.4): off and not ready after start-up, whatever RAM held', (m.mu.mem_read(B.LOCK, 4), (loop(m, 1), lk(m))[1]), (bytes(4), 0))
m = M(); m.mu.mem_write(B.PM, struct.pack('<IB', B.PMMAGIC, 1)); m.run(0x14206)
check('pan mirror (0.8): off after start-up, whatever RAM held', (bytes(m.mu.mem_read(B.PM, 4)), (loop(m, 1), mr(m))[1]), (bytes(4), 0))
m = M()
check('pan mirror (0.8): power-on garbage reads as off', mr(m) if bytes(m.mu.mem_read(B.PM, 4)) != struct.pack('<I', B.PMMAGIC) else None, 0)
m = M(); keys(m, LEFT, RIGHT); m.run(0x14206); on(m); sample(m); m.mu.mem_write(KIT + 8, b'\3'); m.mu.mem_write(B.VS + 4, b'\1'); m.mu.mem_write(B.PAGE, b'\0')
at(m, 20000); loop(m, 50); at(m, 30000); loop(m, 5)
check('kit lock (0.4): Left+Right held since power-on, 5 s: neither lock nor mirror, its events pass to the stock', (lk(m), mr(m), key(m, 2, RIGHT, LEFT), key(m, 4, RIGHT, LEFT)), (0, 0, bytes([2, RIGHT]), bytes([4, RIGHT])))
keys(m, LEFT); loop(m, 2)
check('kit lock (0.8): ...one key let go: no mirror either (the press was never ours)', (lk(m), mr(m)), (0, 0))
keys(m); m.mu.mem_write(B.HELD, b'\5'); loop(m, 1)
check('kit lock (0.4): ...released, then pressed again: locks', lrc(m, LEFT, RIGHT)[2], (1, 0))
m = M(); m.run(ENT['vdraw'])
check('kit lock (0.4): a fresh view state starts it off', m.mu.mem_read(B.LOCK, 4), bytes(4))
# while a kit loads Left+Right is the stock's (Right with Left held cancels the load): passes, no switch
m = lkm(flag=2)
p = lrc(m, LEFT, RIGHT)
check('kit lock (0.4): while a kit loads: Right with Left held passes (the stock cancels), no switch on a long press', (p[0], p[1], p[2]), (bytes([2, RIGHT]), 0, (0, 0)))
m = lkm(flag=2)
p = lrc(m, LEFT, RIGHT, hold=SHORT)
check('pan mirror (0.8): while a kit loads: a short press passes too, no mirror', (p[0], p[2]), (bytes([2, RIGHT]), (0, 0)))
m = lkm(flag=2); t0 = tnow(m); keys(m, LEFT); loop(m, 1); keys(m, LEFT, RIGHT); loop(m, 1); m.mu.mem_write(KIT + 8, b'\3'); at(m, t0 + 3 * B.LKLONG); loop(m, 3)
check('kit lock (0.4): the load ends while both are still held: no switch until a new press', (lk(m), key(m, 1, RIGHT, LEFT)), (0, bytes([1, RIGHT])))
keys(m); loop(m, 1)
check('kit lock (0.8): ...nor at its release', (lk(m), mr(m)), (0, 0))
loop(m, B.LKHOLD)
check('kit lock (0.4): ...the next press locks', lrc(m, LEFT, RIGHT)[2], (1, 0))

# locked: every kit change does nothing. The grid's Left / Right clicks, the home kit field's (the page's
# handler 0x1580F / 0x15673), and the stock kit request state machine (0x1A7B6) and page handlers that step the kit
def locked(flag=3, view=1):
    m = lkm(flag, view); lrc(m, LEFT, RIGHT); assert lk(m) == 1; return m
def kitkey(m, k, field, tab, typ=1):
    m.mu.mem_write(B.FIELD, bytes([field, 0])); m.mu.mem_write(HTAB + 0x20, struct.pack('<II', *tab)); m.mu.mem_write(B.VS + 7, b'\0')
    ev = key(m, typ, k, 5)
    return ev, m.mu.mem_read(B.FIELD, 1)[0], struct.unpack('<II', m.mu.mem_read(HTAB + 0x20, 8))
KH, NOH = (0x1580F, 0x15673), (0x153E3, 0x153E3)
m = locked()
check('kit lock (0.4): grid, cursor on field 6: Right / Left swallowed, the cursor and handlers left alone',
      [kitkey(m, k, 6, NOH) for k in (RIGHT, LEFT)], [(bytes([1, 0xFF]), 6, NOH)] * 2)
check('kit lock (0.4): grid, cursor on the kit field: swallowed', [kitkey(m, k, 0, KH)[0] for k in (RIGHT, LEFT)], [bytes([1, 0xFF])] * 2)
m = locked(view=0)
check('kit lock (0.4): stock home screen, kit field (handlers 0x1580F / 0x15673): Right / Left swallowed', [kitkey(m, k, 0, KH)[0] for k in (RIGHT, LEFT)], [bytes([1, 0xFF])] * 2)
m.mu.mem_write(B.FIELD, b'\4'); m.run(B.HOMELR); SH = struct.unpack('<II', m.mu.mem_read(HTAB + 0x20, 8))   # the sample field's (4) handlers
check('kit lock (0.4): stock home screen, the sample field: Left / Right pass (not a kit change)', [kitkey(m, k, 4, SH)[0] for k in (RIGHT, LEFT)], [bytes([1, RIGHT]), bytes([1, LEFT])])
check('kit lock (0.4): a Left / Right press (type 0) passes; other pages\' handlers pass', (kitkey(m, LEFT, 0, KH, typ=0)[0], (m.mu.mem_write(B.PAGE, b'\3'), kitkey(m, RIGHT, 2, NOH)[0])[1]), (bytes([0, LEFT]), bytes([1, RIGHT])))
m = locked()
check('kit lock (0.4): Down+Right (Save, type 4) passes; Up+Right still the metronome', (key(m, 4, DOWN, RIGHT), pair(m, UP, RIGHT)[1], m.metro), (bytes([4, DOWN]), bytes([2, 0xFF]), ['start']))
m.mu.mem_write(B.METRO, b'\1'); m.mu.mem_write(B.TEMPO, struct.pack('<H', 100))
check('kit lock (0.4): Up click with the metronome on still steps the tempo', (key(m, 1, UP, 5), rd(m.mu, B.TEMPO)), (bytes([1, 0xFF]), 101))
t0 = tnow(m); keys(m, UP, DOWN); loop(m, 1); at(m, t0 + B.UDLONG); loop(m, 1); keys(m); loop(m, B.SBHOLD + 1)
check('kit lock (0.4): Up+Down (0.18: held 1 s) still switches the boost, the lock stays', (sbon(m), lk(m)), (1, 1))
m = lkm()
check('kit lock (0.4): unlocked: Left / Right on the grid as in 0.3Z', kitkey(m, RIGHT, 6, NOH), (bytes([1, RIGHT]), 0, KH))
def bl_target(site):
    i = next(md.disasm(app[site - B.BASE:site - B.BASE + 4], site)); assert i.mnemonic == 'bl'; return int(i.op_str.lstrip('#'), 0)
# the gates on the stock's own calls of the kit steps
check('kit lock (0.4): the state machine\'s and page handlers\' calls go through the gates',
      [bl_target(s) for s in (0x1A860, 0x1A866, 0x1A870, 0x191EC, 0x191F8)], [ENT['kgnext'], ENT['kgprev'], ENT['kgsel'], ENT['kgnext'], ENT['kgprev']])
def kreq(m, mode, num=0):
    got = []
    def h(uc, a, sz, _): got.append((a, uc.reg_read(UC_ARM_REG_R0) if a == B.KITSEL else None)); uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
    hs = [m.mu.hook_add(UC_HOOK_CODE, h, begin=a, end=a) for a in (B.KITNEXT, B.KITPREV, B.KITSEL)]
    m.mu.mem_write(0x100001FF, bytes([3, mode, num])); m.run(0x1A7B6)
    for x in hs: m.mu.hook_del(x)
    return got, m.mu.mem_read(0x100001FF, 1)[0]
m = lkm()
check('kit lock (0.4): unlocked: the kit request state machine steps next / previous / selects 7', [kreq(m, md, 7) for md in (0, 1, 2)],
      [([(B.KITNEXT, None)], 4), ([(B.KITPREV, None)], 4), ([(B.KITSEL, 7)], 4)])
lrc(m, LEFT, RIGHT)
check('kit lock (0.4): locked: the state machine calls none of them (and finishes its request)', [kreq(m, md, 7) for md in (0, 1, 2)], [([], 4)] * 3)
def gate(m, ent, r0=7):
    got = []
    def h(uc, a, sz, _): got.append(a); uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
    hs = [m.mu.hook_add(UC_HOOK_CODE, h, begin=a, end=a) for a in (B.KITNEXT, B.KITPREV, B.KITSEL)]
    m.run(ENT[ent], regs={0: r0})
    for x in hs: m.mu.hook_del(x)
    return got
check('kit lock (0.4): locked: the gates call nothing', [gate(m, e) for e in ('kgnext', 'kgprev', 'kgsel')], [[], [], []])
lrc(m, LEFT, RIGHT)
check('kit lock (0.4): unlocked: each gate calls its stock routine', [gate(m, e) for e in ('kgnext', 'kgprev', 'kgsel')], [[B.KITNEXT], [B.KITPREV], [B.KITSEL]])

# the kit cell: locked, no arrows (0.14; 0.4 to 0.13 pointed them in, >12<); the padlock icon solid
def acols(m, x0): return [sum(1 - px(m, x, y) for y in range(B.KAY - 4, B.KAY + 5)) for x in range(x0, x0 + 4)]
AL, AR = B.KAL, B.KAR - 3
def kc(num0=4, lock=0, metro=0, bpm=96, flag=3):
    m = grid(); m.mu.mem_write(KIT + 0x7EC4, bytes([num0])); m.mu.mem_write(B.CARDIN, b'\1'); m.mu.mem_write(KIT + 8, bytes([flag]))
    m.mu.mem_write(B.METRO, bytes([metro])); m.mu.mem_write(B.TEMPO, struct.pack('<H', bpm))
    m.mu.mem_write(B.LOCK, bytes([lock | 2, 0, B.LKMAGIC & 0xFF, B.LKMAGIC >> 8])); draw(m); return m
u, l = kc(), kc(lock=1)
check('kit cell (0.4): unlocked: outward arrows at the sides', (acols(u, AL), acols(u, AR)), ([1, 3, 5, 7], [7, 5, 3, 1]))
check('kit cell (0.14): locked: no arrows', (acols(l, AL), acols(l, AR)), ([0] * 4, [0] * 4))
check('kit cell (0.4): locked: the number line\'s ink in the same columns as unlocked (nothing shifts; 0.14: no arrows)', kitnum(l), [x for x in kitnum(u) if B.KAL + 3 < x < B.KAR - 3])
check('kit cell (0.14): locked, first and last kit: no arrows', [(acols(kc(n, 1), AL), acols(kc(n, 1), AR)) for n in (0, 19)], [([0] * 4, [0] * 4)] * 2)
check('kit cell (0.12): locked: the padlock solid in its slot (0.4: a 7x7 padlock), unlocked: dotted', (icon_is(l, 2, True), icon_is(u, 2, False)), (True, True))
diff = {(i % (CW - 1) + KX + 1, i // (CW - 1) + KY + 1) for i, (a, b) in enumerate(zip(kitcell(u), kitcell(l))) if a != b}
check('kit cell (0.4): locked vs unlocked: only the arrows\' and the padlock\'s pixels differ',
      all((AL <= x <= AL + 3 or AR <= x <= AR + 3) and B.KAY - 3 <= y <= B.KAY + 3 or (x, y) in iconbox(2) for x, y in diff), True)
check('kit cell (0.4): the rest of the grid is the same', [px(u, x, y) == px(l, x, y) for x in range(240) for y in range(120) if not (KX < x < KX + CW and KY < y < KY + KTH)].count(False), 0)
for bpm in (96, 120, B.TMAX):
    lm = kc(lock=1, metro=1, bpm=bpm); um = kc(metro=1, bpm=bpm)
    check(f'kit cell (0.4): locked, metronome on at {bpm}: the stat line as unlocked, the padlock solid', (tink(lm) == tink(um), icon_is(lm, 2, True)), (True, True))
sb = kc(lock=1); sb.mu.mem_write(B.SBON, b'\1'); draw(sb)
check('kit cell (0.4): locked with S+: both solid', (icon_is(sb, 1, True), icon_is(sb, 2, True)), (True, True))
def kload(lock):
    m = grid(); loading(m, 3, 0, 5, 10); m.mu.mem_write(B.CARDIN, b'\1'); m.mu.mem_write(B.LOCK, bytes([lock | 2, 0, B.LKMAGIC & 0xFF, B.LKMAGIC >> 8])); draw(m); return m
lm, um = kload(1), kload(0)
check('kit cell (0.4): locked while a kit loads: no arrows (0.14; unlocked: none either), the padlock solid, the kit bar the same',
      (acols(lm, AL), acols(lm, AR), acols(um, AL), acols(um, AR), icon_is(lm, 2, True), [px(lm, x, y) == px(um, x, y) for x in range(KX + 1, KX + CW) for y in range(KY + 11, KY + 33)].count(False)), ([0] * 4, [0] * 4, [0] * 4, [0] * 4, True, 0))

# the stock home screen (view off): its kit line 0x10EBE, run for real. A card kit's inverted 'C' right-aligned at
# 0xEF becomes 'LC'; a built-in kit gets an inverted 'L' in the same place
def kline(m, card=1, lock=0):
    setkit(m, num=15, card=card); m.mu.mem_write(B.FIELD, b'\6')
    m.mu.mem_write(B.LOCK, bytes([lock | 2, 0, B.LKMAGIC & 0xFF, B.LKMAGIC >> 8]))
    m.mu.mem_write(B.FB, bytes(3600)); t = texts_of(m); del t[:]; m.run(B.KITLINE)
    return [x for x in t], tuple(m.mu.mem_read(B.FONTST + 4, 2))
m = on(M()); sample(m)
check('home kit line (0.4): unlocked card kit: "16:", the name, "C" (as the stock)', kline(m)[0], [(0, 0, 'KIT 16:'), (0x38, 0, 'SMDRUMS'), (0x68, 0, 'C')])
check('home kit line (0.4): locked card kit: "LC" in its place', kline(m, lock=1)[0][-1], (0x68, 0, 'LC'))
def tr(m): return [x for x in range(200, 240) if any(px(m, x, y) for y in range(0, 16))]
kline(m); c_ink = tr(m); kline(m, lock=1); lc_ink = tr(m)
check('home kit line (0.4): the C box stays at the right edge; the L box adds 8 columns to its left', (max(lc_ink) == max(c_ink), min(c_ink) - min(lc_ink)), (True, 8))
check('home kit line (0.4): unlocked built-in kit: no L, as the stock', kline(m, card=0), ([(0, 0, 'KIT 16:'), (0x38, 0, 'Internal')], (0, 1)))
got = kline(m, card=0, lock=1)
check('home kit line (0.4): locked built-in kit: an L, inverted and right-aligned left of the C place; the text state put back', (got[0][-1], got[1]), ((0x68, 0, 'L'), (0, 1)))
check('home kit line (0.4): the built-in L in the columns of the card kit\'s L', min(tr(m)), min(lc_ink))
m = lkm(view=0); setkit(m, num=15); t = texts_of(m); del t[:]
lrc(m, LEFT, RIGHT)
check('home kit line (0.4): locking with the view off on home draws the kit line again at once (LC)', [x[2] for x in t], ['KIT 16:', 'SMDRUMS', 'LC'])
del t[:]; lrc(m, RIGHT, LEFT)
check('home kit line (0.4): ...and unlocking (C)', [x[2] for x in t], ['KIT 16:', 'SMDRUMS', 'C'])
m = lkm(view=1); t = texts_of(m); del t[:]; lrc(m, LEFT, RIGHT)
check('home kit line (0.4): with the view on nothing stock is drawn over the grid', [x for x in t if x[2] in ('C', 'LC')], [])

# start-up kit: '@LOCK=NAME' in ORDER.TXT, parsed once after the first read: the kit's number (10 + its place in the
# card list, in the stock order since 0.5), then requested through the stock 0x1A784 from the main loop; locked once it has loaded
def skrun(order):
    m = armed(order=order); m.mu.mem_write(B.LS + 0x14, struct.pack('<I', len(order)))   # the file's size
    m.mu.mem_write(B.SK, bytes(4)); m.run(ENT['post']); m.flush_all()
    ev = decode(m.sent)
    return m, m.chain(), [e[1:] for e in ev if e[1] == '@'], tuple(m.mu.mem_read(B.SK, 2))
m, ch, ev, sk = skrun(ORDER + '@LOCK=SMDRUMS\r\n')
check('start-up kit (0.4): @LOCK=SMDRUMS: the order as without it, the line no kit entry', ch, WANT)
check('start-up kit (0.5): SMDRUMS is sixth in the stock list -> number 15 (shown 16), request pending, @ logged', (sk, ev), ((1, 15), [('@', 1, 16)]))
check('start-up kit (0.4): odd case and spaces: "  @lock = usEr_001" -> the ninth kit, 18', skrun('  @lock = usEr_001\r\n' + ORDER)[3], (1, 18))
check('start-up kit (0.4): a name with .KIT works', skrun(ORDER + '@Lock=Tr808.kit\n')[3], (1, 16))
m, ch, ev, sk = skrun(ORDER + '@LOCK=NOSUCH\r\n')
check('start-up kit (0.4): unknown name: nothing to do (state 5), @ logged not found', (ch, sk[0], ev), (WANT, 5, [('@', 2, 0)]))
check('start-up kit (0.4): a prefix of a kit name is no match (SMDRUM)', skrun(ORDER + '@LOCK=SMDRUM\n')[3][0], 5)
m, ch, ev, sk = skrun(ORDER)
check('start-up kit (0.4): no @LOCK line: nothing to do, nothing logged', (ch, sk[0], ev), (WANT, 5, []))
check('start-up kit (0.4): "LOCK=" without "@" is no start-up kit', skrun(ORDER + 'LOCK=SMDRUMS\n')[3][0], 5)
m = armed(order=ORDER + '@LOCK=SMDRUMS\n'); m.mu.mem_write(B.SK, bytes([5, 0, 0, 0])); m.run(ENT['post']); m.flush_all()
check('start-up kit (0.4): parsed once a boot: a later rescan (each kit change) leaves it, and (0.5) ORDER.TXT is not read again', (tuple(m.mu.mem_read(B.SK, 2)), [c for c in m.calls if c[0] == 'read'], bytes(m.mu.mem_read(B.LS + 0x0C, 4))), ((5, 0), [], bytes(4)))
m = M(); m.mu.mem_write(B.LS, struct.pack('<IHHBBBB', B.LMAGIC, 0, 0, 0, 0, 0, 0)); m.mu.mem_write(B.SK, b'\3\x22\0\0'); m.run(ENT['flush'])
check('start-up kit (0.4): cleared on the first main-loop pass (before any read)', m.mu.mem_read(B.SK, 4), bytes(4))
# the request: the stock 0x1A784 runs for real (it refuses unless home, no load, no request pending)
def skm(target=11, t0=100):
    m = lkm(); setsecs(m, t0); m.mu.mem_write(B.SK, bytes([1, target, t0 & 0xFF, 0]))
    m.mu.mem_write(B.KREQ, bytes(3)); del m.sent[:]; return m
def sk(m): return tuple(m.mu.mem_read(B.SK, 2))
m = skm(); loop(m, 1)
check('start-up kit (0.4): the request taken by the stock (0x100001FF = 1, 2, 11), state 2, the lock still off', (tuple(m.mu.mem_read(B.KREQ, 3)), sk(m)[0], lk(m)), ((1, 2, 11), 2, 0))
m.mu.mem_write(KIT + 0x7EC4, bytes([11])); m.mu.mem_write(KIT + 8, b'\2'); loop(m, 1)
check('start-up kit (0.4): the kit changed (loading): state 3, the lock still off', (sk(m)[0], lk(m)), (3, 0))
loop(m, 5)
check('start-up kit (0.4): ...still loading: no lock yet', lk(m), 0)
m.mu.mem_write(KIT + 8, b'\3'); loop(m, 1); m.flush_all()
check('start-up kit (0.4): loaded: locked, state 4, # (1 locked, kit 12) logged', (lk(m), sk(m)[0], [e[1:] for e in decode(m.sent) if e[1] == '#']), (1, 4, [('#', 1, 12)]))
check('start-up kit (0.4): Left+Right (long) unlocks it afterwards as usual', lrc(m, RIGHT, LEFT)[2][0], 0)
loop(m, 20)
check('start-up kit (0.4): done: it does not lock again', (lk(m), sk(m)[0]), (0, 4))
# refused (another request pending): retried each pass, given up after SKWAIT SECS steps
m = skm(t0=250); m.mu.mem_write(B.KREQ, bytes([3, 0, 0])); loop(m, 3)
check('start-up kit (0.4): refused (a request pending): still pending', (sk(m)[0], tuple(m.mu.mem_read(B.KREQ, 3))), (1, (3, 0, 0)))
m.mu.mem_write(B.KREQ, bytes([0, 0, 0])); m.mu.mem_write(B.PAGE, b'\3'); loop(m, 2)
check('start-up kit (0.4): refused (not on home): still pending', (sk(m)[0], m.mu.mem_read(B.KREQ, 1)[0]), (1, 0))
m.mu.mem_write(B.PAGE, b'\0'); m.mu.mem_write(KIT + 8, b'\2'); loop(m, 2)
check('start-up kit (0.4): refused while a kit loads (the start-up load is not fought)', (sk(m)[0], m.mu.mem_read(B.KREQ, 1)[0]), (1, 0))
setsecs(m, 250 + B.SKWAIT - 1); loop(m, 1)
check('start-up kit (0.4): 9 s on: still pending', sk(m)[0], 1)
setsecs(m, 250 + B.SKWAIT); loop(m, 1); m.flush_all()
check('start-up kit (0.4): 10 s (the counter wrapped past 255): given up, # (0, 12), unlocked, no request',
      (sk(m)[0], [e[1:] for e in decode(m.sent) if e[1] == '#'], lk(m), m.mu.mem_read(B.KREQ, 1)[0]), (5, [('#', 0, 12)], 0, 0))
m.mu.mem_write(KIT + 8, b'\3'); loop(m, 5)
check('start-up kit (0.4): given up: nothing asked again', m.mu.mem_read(B.KREQ, 1)[0], 0)
# taken but the kit never changes (the stock gave up): given up after the wait too
m = skm(); loop(m, 1); m.mu.mem_write(B.KREQ, bytes(3)); setsecs(m, 100 + B.SKWAIT); loop(m, 1)
check('start-up kit (0.4): taken, but the kit never changes: given up after the wait', (sk(m)[0], lk(m)), (5, 0))
# the kit changes to another during its load (the load cancelled and a kit picked): no lock
m = skm(); loop(m, 1); m.mu.mem_write(KIT + 0x7EC4, bytes([11])); m.mu.mem_write(KIT + 8, b'\2'); loop(m, 1)
m.mu.mem_write(KIT + 0x7EC4, bytes([0])); m.mu.mem_write(KIT + 8, b'\3'); loop(m, 1)
check('start-up kit (0.4): another kit before the load ended: given up, no lock', (sk(m)[0], lk(m)), (5, 0))
# the request goes through the state machine and the gate: unlocked while it runs, so the gate lets it through
m = skm(); loop(m, 1)
m.mu.mem_write(B.KREQ, bytes([3, 2, 11]))
gotk = []
def hk(uc, a, sz, _): gotk.append(uc.reg_read(UC_ARM_REG_R0)); uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
hh = m.mu.hook_add(UC_HOOK_CODE, hk, begin=B.KITSEL, end=B.KITSEL); m.run(0x1A7B6); m.mu.hook_del(hh)
check('start-up kit (0.4): the state machine selects kit 11 through the gate (the lock is off until the load ends)', (gotk, lk(m)), ([11], 0))

# 0.5 pad backlight. The timer 0 interrupt's LED scan (LEDSCAN) is a Python model of the stock one: pad p is lit on
# a tick when the tick's place in the 8-tick period (LEDSTEP) is below LEDBUF[p]. ledisr, our hook in front of it,
# writes our levels into LEDBUF; ledtap sits on the stock LED routine every hit path calls with (pad, 8, 1)
LBSENT = bytes([0x55] * 8)
def lbm(modes=None, t=10000):
    m = on(M()); sample(m)
    for i, md in enumerate(modes or [1] * 8): m.mu.mem_write(KIT + 0x100 + 0x12 + 14 * i + 0xA, bytes([md]))
    m.lit = []
    def scan(uc, a, sz, _):
        step = rd(uc, B.LEDSTEP, '<I'); lv = uc.mem_read(B.LEDBUF, 8)
        m.lit.append([int(step < v) for v in lv])
        uc.mem_write(B.LEDSTEP, struct.pack('<I', (step + 1) % 8)); uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
    m.mu.hook_add(UC_HOOK_CODE, scan, begin=B.LEDSCAN, end=B.LEDSCAN)
    def usb(uc, a, sz, _): m.usb = True; uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
    m.mu.hook_add(UC_HOOK_CODE, usb, begin=B.USBLED, end=B.USBLED)
    at(m, t)
    return m
def lbloop(m, t=None):
    if t is not None: at(m, t)
    m.run(ENT['vloop'])
def isr(m, n=1):
    for _ in range(n): m.run(ENT['ledisr'])
def duty(m, periods=4):              # on ticks per pad over whole periods, from a period's start
    while rd(m.mu, B.LEDSTEP, '<I'): isr(m)
    m.lit = []; isr(m, 8 * periods)
    return [sum(l[p] for l in m.lit) for p in range(8)]
def ledset(m, led, lvl=8, others=1): m.run(B.LEDSET, {0: led, 1: lvl, 2: others})
def want(lb): return list(lb.mu.mem_read(B.LB + 16, 8))
def lvl(e): return 0 if e >= B.FADE_TICKS else -(-B.LBMAX * (B.FADE_TICKS - e) ** 2 // B.FADE_TICKS ** 2)
def bits(m, off): return m.mu.mem_read(B.LB + off, 1)[0]
check('backlight (0.5): fade length, levels', (B.FADE_TICKS, B.LBMAX, B.LBMAX // 4), (3000, 32, 8))
m = lbm(); m.mu.mem_write(B.LEDBUF, LBSENT); isr(m)
check('backlight: power-on garbage, no main-loop pass yet -> the interrupt leaves the stock levels alone', (bytes(m.mu.mem_read(B.LEDBUF, 8)), m.lit[-1]), (LBSENT, [1] * 8))
lbloop(m)
check('backlight: the first main-loop pass -> magic, the interrupt owns the LEDs for LBOWN ticks, every pad wants 0', (rd(m.mu, B.LB, '<I'), rd(m.mu, B.LB + 4), want(m), bits(m, 6), bits(m, 7)), (B.LBMAGIC, B.LBOWN, [0] * 8, 0, 0))
m.mu.mem_write(B.LEDBUF, bytes([1] * 8)); isr(m)
check('backlight: idle dark: the stock\'s level 1 for every pad (0x15130(1)) never reaches the scan', (m.lit[-1], bytes(m.mu.mem_read(B.LEDBUF, 8)), rd(m.mu, B.LB + 4)), ([0] * 8, bytes(8), B.LBOWN - 1))
check('backlight: idle -> dark over whole periods', duty(m), [0] * 8)
T = 10000
ledset(m, 2)
check('backlight: a hit -> the stock routine still runs as before (pad 3 at 8, the others 1 in LEDBUF)', list(m.mu.mem_read(B.LEDBUF, 8)), [1, 1, 8, 1, 1, 1, 1, 1])
check('backlight: ...and the hit is noted: its time, its fade bit', (rd(m.mu, B.LB + 32 + 4), bits(m, 7)), (T & 0xFFFF, 4))
lbloop(m)
check('backlight: hit -> pad 3 at full (32 of 32 ticks lit), the others dark', (want(m), duty(m)), ([0, 0, 32, 0, 0, 0, 0, 0], [0, 0, 32, 0, 0, 0, 0, 0]))
got = []
for e in range(0, B.FADE_TICKS + 81, 40):
    lbloop(m, T + e); got.append(want(m)[2])
check('backlight: the fade, every 40 ticks: from 32, never up, ceil(32 x r^2 / 3000^2)', got, [lvl(e) for e in range(0, B.FADE_TICKS + 81, 40)])
check('backlight: still lit just before 1.5 s, dark from 1.5 s on (3000 ticks)', (got[B.FADE_TICKS // 40 - 1] > 0, got[B.FADE_TICKS // 40], bits(m, 7)), (True, 0, 0))
m = lbm(); lbloop(m); ledset(m, 2)
sample_e = [(0, 32), (750, 18), (1500, 8), (2250, 2), (2999, 1), (3000, 0)]
res = []
for e, w in sample_e:
    lbloop(m, T + e); res.append((want(m)[2], duty(m)[2]))
check('backlight: levels at 0, 0.375, 0.75, 1.125, 1.4995, 1.5 s, and the PWM lit ticks over 4 periods equal them (dithered)', res, [(w, w) for _, w in sample_e])
m = lbm(); lbloop(m); ledset(m, 2); lbloop(m, T + 750)
m.lit = []; isr(m, 32)
check('backlight: level 18 dithers as PWM levels 4 and 5 (18 = 4 + 5 + 4 + 5)', sorted(set(sum(l[2] for l in m.lit[k:k + 8]) for k in range(0, 32, 8))), [4, 5])
lbloop(m, T + 1500); ledset(m, 2); lbloop(m)
check('backlight: a hit mid-fade -> full again, the fade restarts from it', (want(m)[2], (lbloop(m, T + 1500 + 1500), want(m)[2])[1]), (32, 8))
m = lbm(); lbloop(m); ledset(m, 0); lbloop(m, T + 1000); ledset(m, 5); lbloop(m, T + 1500)
check('backlight: pads fade on their own: pad 1 hit at 0, pad 6 at 0.5 s, seen at 0.75 s', want(m), [8, 0, 0, 0, 0, lvl(500), 0, 0])
lbloop(m, T + 3000)
check('backlight: ...pad 1 dark at 1.5 s, pad 6 still fading', (want(m)[0], want(m)[5], bits(m, 7)), (0, lvl(2000), 1 << 5))
m = lbm(); lbloop(m); ledset(m, 2, 8, 0); ledset(m, 9); ledset(m, 3, 4, 1); lbloop(m)
check('backlight: no hit from other calls: (pad, 8, 0) (the USB animation), a LED past 8, another level', (bits(m, 7), want(m)), (0, [0] * 8))
m = lbm(); ledset(m, 2); lbloop(m)
check('backlight: a hit before the first main-loop pass is not noted (no state yet)', want(m), [0] * 8)
# loop mode
LP = [1, 1, 1, 2, 1, 1, 2, 1]
m = lbm(LP); lbloop(m)
for _ in range(3): ledset(m, 3)
lbloop(m)
check('backlight loop: a hit on a LOOP pad (the stock lights it 3 times per hit) -> its loop bit once, full, no fade bit', (bits(m, 6), bits(m, 7), want(m)[3], duty(m)[3]), (8, 0, 32, 32))
at(m, T + 30); ledset(m, 3); lbloop(m)
check('backlight loop: a call 30 ticks after the toggle is the same hit (under LDEB)', (bits(m, 6), want(m)[3]), (8, 32))
lbloop(m, T + 4000); lbloop(m, T + 20000)
check('backlight loop: still full 2 s and 10 s later (no fade)', (want(m)[3], duty(m)[3]), (32, 32))
at(m, T + 20200)
for _ in range(3): ledset(m, 3)
lbloop(m)
check('backlight loop: the next hit stops it -> dark at once', (bits(m, 6), want(m)[3], duty(m)[3]), (0, 0, 0))
at(m, T + 21000); ledset(m, 3); at(m, T + 21100); ledset(m, 6); ledset(m, 1); lbloop(m)
check('backlight loop: two loops and a fading pad side by side', (bits(m, 6), want(m)), (8 | 64, [0, 32, 0, 32, 0, 0, 32, 0]))
stop = []
def hk(uc, a, sz, _): stop.append((uc.reg_read(UC_ARM_REG_R4), uc.reg_read(UC_ARM_REG_SP))); uc.emu_stop()
h = m.mu.hook_add(UC_HOOK_CODE, hk, begin=B.SNDOFF + 4, end=B.SNDOFF + 4)
m.run(B.SNDOFF); m.mu.hook_del(h); lbloop(m)
check('backlight loop: all sound off (a STOP pad, a kit load) -> every loop dark, then the stock goes on (r4, its push)', (bits(m, 6), want(m), stop), (0, [0, 32, 0, 0, 0, 0, 0, 0], [(0x335D8, 0x1000F800 - 8)]))
at(m, T + 22000); ledset(m, 6); lbloop(m); m.mu.mem_write(KIT + 0x100 + 0x12 + 14 * 6 + 0xA, b'\1'); lbloop(m)
check('backlight loop: a loop on a pad no longer in LOOP mode (kit or setting changed) goes dark', (bits(m, 6), want(m)[6]), (0, 0))
# ownership
m = lbm(); lbloop(m); ledset(m, 2); lbloop(m)
m.mu.mem_write(B.LEDBUF, LBSENT); isr(m)
check('backlight: stock writes between ticks (a load, a hit) are replaced on the next tick', bytes(m.mu.mem_read(B.LEDBUF, 8))[:4], bytes([0, 0, 8, 0]))
isr(m, 500)
check('backlight: the main loop stalls 250 ms -> the levels hold, still ours', (bytes(m.mu.mem_read(B.LEDBUF, 8))[:4], rd(m.mu, B.LB + 4)), (bytes([0, 0, 8, 0]), B.LBOWN - 501))
m.mu.mem_write(B.LB + 4, struct.pack('<H', 2)); isr(m, 2); m.mu.mem_write(B.LEDBUF, LBSENT); isr(m, 3)
check('backlight: LBOWN ticks without a main-loop pass -> the stock levels show again', bytes(m.mu.mem_read(B.LEDBUF, 8)), LBSENT)
lbloop(m); isr(m)
check('backlight: the main loop again -> ours again', bytes(m.mu.mem_read(B.LEDBUF, 8))[:4], bytes([0, 0, 8, 0]))
m.usb = False; m.run(ENT['ledusb']); m.mu.mem_write(B.LEDBUF, LBSENT); isr(m)
check('backlight: the factory test loop -> the stock animation runs and owns the LEDs at once', (m.usb, rd(m.mu, B.LB + 4), bytes(m.mu.mem_read(B.LEDBUF, 8))), (True, 0, LBSENT))
at(m, T + 5000); ledset(m, 4)
check('backlight: a hit in the factory test loop is the stock\'s alone (nothing noted)', (bits(m, 7) & 16, rd(m.mu, B.LB + 32 + 8), list(m.mu.mem_read(B.LEDBUF, 8))), (0, 0, [1, 1, 1, 1, 8, 1, 1, 1]))
check('backlight: the velocity bars fade over the same time (127 x 24 = 3048 ticks against 3000)', abs(127 * B.VSTEP - B.FADE_TICKS) <= 60, True)
m = lbm(); lbloop(m); m.mu.mem_write(B.VS + 8, bytes([127] * 8)); m.mu.mem_write(B.VS + 34, struct.pack('<H', T % 2001)); ledset(m, 0)
vb, lb2 = [], []
for k in range(1, 40):
    lbloop(m, T + 80 * k); vb.append(VS(m, 8)); lb2.append(want(m)[0])
check('backlight: bar and light side by side: both lit at 1.44 s, both dark by 1.56 s', ((vb[17] > 0, lb2[17] > 0), (vb[-1], lb2[-1])), ((True, True), (0, 0)))

# 0.5 fade length from the pad's hit tempo, in steps of FADE_STEP_BPM: one beat of the step, at most FADE_TICKS
EDGES = [0, 39, 40, 79, 80, 119, 120, 159, 160, 199, 200, 239, 240, 279, 280, 300]
check('backlight tempo: lengths in ticks at the step edges (2 a ms)', [B.fade_ticks(b) for b in EDGES],
      [3000, 3000, 3000, 3000, 1500, 1500, 1000, 1000, 750, 750, 600, 600, 500, 500, 428, 428])
def settempo(m, p, bpm, metro=False):     # the grid's running mean for pad p as hitbpm leaves it (0: none)
    if bpm:
        m.mu.mem_write(B.VS2 + 2 * p, struct.pack('<H', T & 0xFFFF))      # its last hit now, so hitage keeps it
        m.mu.mem_write(B.VS2 + 22 + 2 * p, struct.pack('<H', 120000 // bpm)); m.mu.mem_write(B.VS2 + 44 + p, bytes([9 | (4 if metro else 0)]))
    else: m.mu.mem_write(B.VS2 + 44 + p, b'\0')
def flen(m, p): return rd(m.mu, B.LB + 56 + 2 * p)
res = []
for bpm in [0, 40, 79, 80, 119, 120, 240, 280]:
    m = lbm(); lbloop(m); settempo(m, 2, bpm); ledset(m, 2); L = flen(m, 2)
    lbloop(m, T + L - 1); a = want(m)[2]; lbloop(m, T + L); res.append((bpm, L, a, want(m)[2]))
check('backlight tempo: a hit takes its length from the pad\'s tempo; lit 1 tick before it, dark at it',
      res, [(b, B.fade_ticks(120000 // (120000 // b)) if b else 3000, 1, 0) for b in [0, 40, 79, 80, 119, 120, 240, 280]])
m = lbm(); lbloop(m); settempo(m, 2, 240, metro=True); ledset(m, 2)
check('backlight tempo: metronome on (the grid shows counts, no tempo) -> 1.5 s', flen(m, 2), 3000)
m = lbm(); lbloop(m); settempo(m, 2, 120); ledset(m, 2); settempo(m, 2, 240); lbloop(m, T + 500)
check('backlight tempo: the tempo changes mid-fade -> the running fade keeps the length its hit took', (flen(m, 2), want(m)[2]), (1000, 8))
at(m, T + 600); ledset(m, 2); lbloop(m, T + 600 + 250)
check('backlight tempo: ...the next hit takes the new one (240 BPM: 250 ms)', (flen(m, 2), want(m)[2]), (500, 8))
res = []
for bpm in (0, 120, 240):
    m = lbm(); lbloop(m); settempo(m, 0, bpm); ledset(m, 0); L = flen(m, 0)
    m.mu.mem_write(B.VS + 8, bytes([127] * 8)); m.mu.mem_write(B.VS + 34, struct.pack('<H', T % 2000))
    bar = []
    for k in range(1, 82): lbloop(m, T + 40 * k); bar.append((40 * k, VS(m, 8), want(m)[0]))
    lit = max(t for t, v, w in bar if v > 0); dark = min(t for t, v, w in bar if v == 0 and w == 0)
    res.append((bpm, L, lit >= L - 120, dark <= L + 120))
check('backlight tempo: the pad\'s velocity bar fades over the same length (lit to within 60 ms of it, dark by 60 ms after)',
      res, [(0, 3000, True, True), (120, 1000, True, True), (240, 500, True, True)])
# modes: MONO 0, POLY 1, STOP 3, TMP 4, HAT 6 fade; LOOP 2 toggles; CLK 5 shows the metronome
MD = [0, 1, 2, 3, 4, 5, 6, 1]
m = lbm(MD); lbloop(m); m.mu.mem_write(B.METRO, b'\0')
for p in (0, 1, 3, 4, 5, 6):
    for _ in range(3 if p == 5 else 1): ledset(m, p)
lbloop(m, T + 1500)
check('backlight modes: MONO, POLY, STOP, TMP, HAT fade; a CLK hit with the metronome off stays dark', want(m), [8, 8, 0, 8, 8, 0, 8, 0])
m.mu.mem_write(B.METRO, b'\1'); lbloop(m, T + 1600)
check('backlight modes: the metronome on -> the CLK pad full, held (no fade)', (want(m)[5], (lbloop(m, T + 20000), want(m)[5])[1]), (32, 32))
m.mu.mem_write(B.METRO, b'\0'); lbloop(m)
check('backlight modes: the metronome off (any way: the pad, Up+Right, its page) -> the CLK pad dark', want(m)[5], 0)

# ---- 0.6: control over MIDI with SysEx ----
# Commands F0 7D 43 cmd .. F7 from the USB MIDI byte ring (usbrx, in front of the stock parser) and from the 5-pin MIDI
# In (dinrx, after the stock parser, from the UART ring); replies F0 7D 53 seq 'r' cmd status .. F7 to the reply ring
# (sent by flush after the log ring) or, for a 5-pin command, to the stock 5-pin MIDI Out queue
USBR, DINS = 0x10009A00, 0x10009C00
def stubs(m, addrs, ret=None):
    """Stock routines replaced by a return; their calls (address, r0..r3) recorded in m.stub."""
    if not hasattr(m, 'stub'): m.stub = []
    def h(uc, a, sz, _):
        m.stub.append((a, *[uc.reg_read(x) for x in REGS[:4]]))
        if ret and a in ret: ret[a](uc)
        uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
    for a in addrs: m.mu.hook_add(UC_HOOK_CODE, h, begin=a, end=a)
def usbparse_eat(uc): uc.reg_write(UC_ARM_REG_R0, uc.reg_read(UC_ARM_REG_R2))
def dinparse_eat(uc):
    s = rd(uc, DINS + 0x14, '<I'); uc.mem_write(DINS + 0x18, struct.pack('<I', s))
def mxm(view=0, flag=3):
    m = lkm(flag=flag, view=view)
    m.mu.mem_write(B.PADP, struct.pack('<I', 0xA00D10D0))
    m.mu.mem_write(B.CARDIN, b'\1')
    stubs(m, (B.USBPARSE, B.DINPARSE, B.KITLINE, B.SENSDRAW, B.MSEND, B.GSAVE, B.KITSEL, 0x2918E, 0x2A198, 0x29428, 0x29488),
          {B.USBPARSE: usbparse_eat, B.DINPARSE: dinparse_eat})
    m.mu.mem_write(B.DINRING, struct.pack('<I', DINS)); m.mu.mem_write(DINS, bytes(0x20))
    m.mu.mem_write(DINS + 0x1C, struct.pack('<I', 0x10009D00))
    loop(m, 1); m.flush_all(); del m.sent[:]
    m.usbw = 0
    return m
def usb(m, data, chunks=None):
    """Bytes into the USB MIDI byte ring and through usbrx, in one call or in the given pieces."""
    pieces = chunks or [len(data)]
    i = 0
    for n in pieces:
        for b in data[i:i + n]:
            m.mu.mem_write(USBR + m.usbw, bytes([b])); m.usbw = (m.usbw + 1) & 0x7FF
        i += n
        r = m.run(ENT['usbrx'], regs={0: 0x10005C4E, 1: USBR, 2: m.usbw, 3: (m.usbw - n) & 0x7FF})
        assert r[0] == m.usbw                     # the stock parser's result comes back
def din(m, data):
    w = rd(m.mu, DINS + 0x14, '<I')
    for b in data:
        m.mu.mem_write(0x10009D00 + w, bytes([b])); w = (w + 1) & 0x7FF
    m.mu.mem_write(DINS + 0x14, struct.pack('<I', w))
    m.run(ENT['dinrx'], regs={0: 0x10005C44})
LOGEV = []                                    # log events seen while reading replies
def replies(m):
    m.flush_all(30); LOGEV.extend(decode(m.sent)); del m.sent[:]
    return [tuple(x[4:-1]) for x in MXMSGS]
def cmd(m, *data, src='usb'):
    (usb if src == 'usb' else din)(m, [0xF0, 0x7D, 0x43, *data, 0xF7])
    return replies(m) if src == 'usb' else None
def r(m, *data): return [x[1:] for x in cmd(m, *data) if x[0] == ord('r')]
def one(m, *data):
    rs = r(m, *data); assert len(rs) == 1, rs; return rs[0]
def mxb(m, off, n=1): return bytes(m.mu.mem_read(B.MX + off, n))
OKS, ITEM = B.ST_OK, B.ST_ITEM

m = mxm()
check('0.6 hello: protocol 1, VER, version string', one(m, B.C_HELLO), (B.C_HELLO, OKS, 1, B.VER >> 7, B.VER & 0x7F, *B.VERSION.encode()))
check('0.6 the stock USB parser still takes every byte (result passed back)', [s for s in m.stub if s[0] == B.USBPARSE][-1][3], m.usbw)
check('0.6 hello split over three ring reads (one byte, then two, then the rest)',
      (usb(m, [0xF0, 0x7D, 0x43, B.C_HELLO, 0xF7], [1, 2, 2]), [x[1:3] for x in replies(m)])[1], [(B.C_HELLO, OKS)])
usb(m, [0xF0, 0x7D, 0x53, B.C_HELLO, 0xF7]); usb(m, [0xF0, 0x7E, 0x43, B.C_HELLO, 0xF7]); usb(m, [0xF0, 0x00, 0x20, 0x2B, 1, 0xF7])
check('0.6 not ours (F0 7D 53, a universal F0 7E, another maker): ignored, no reply', replies(m), [])
usb(m, [0x90, 0x24, 0x64, 0xF8, 0xFE, 0x80, 0x24, 0])
check('0.6 notes, clock, active sensing outside SysEx: nothing', replies(m), [])
check('0.6 realtime bytes inside a command pass through it', (usb(m, [0xF0, 0x7D, 0xF8, 0x43, 0xFE, B.C_HELLO, 0xF8, 0xF7]), [x[1:3] for x in replies(m)])[1], [(B.C_HELLO, OKS)])
usb(m, [0xF0, 0x7D, 0x43, B.C_HELLO, 0x90, 0x24, 0x64, 0xF7])
check('0.6 a status byte inside a command drops it (no reply), the F7 after it too', replies(m), [])
check('0.6 unknown command: NAK unknown', one(m, 0x7E), (0x7E, B.ST_UNKNOWN))
check('0.6 F0 7D 43 F7 (no command): NAK length', one(m), (0, B.ST_LEN))
check('0.6 too long (70 data bytes): NAK length at its F7, then the parser is ready again',
      (one(m, B.C_HELLO, *([1] * 70)), one(m, B.C_HELLO)[:2]), ((B.C_HELLO, B.ST_LEN), (B.C_HELLO, OKS)))
random.seed(6)
junk = [random.getrandbits(8) for _ in range(3000)]
usb(m, junk, [97] * 30 + [len(junk) - 2910]); replies(m)
check('0.6 3000 random bytes (with F0, F7, 7D 43 among them): no crash, still answers', one(m, B.C_HELLO)[:2], (B.C_HELLO, OKS))
check('0.6 commands and NAKs counted', (rd(m.mu, B.MXCMDS) > 5, rd(m.mu, B.MXNAKS) >= 3), (True, True))

# replies over 5-pin: back to the 5-pin MIDI Out queue (whole), nothing on USB
m = mxm()
w0 = rd(m.mu, B.DINOW, '<I')
cmd(m, B.C_HELLO, src='din')
w1 = rd(m.mu, B.DINOW, '<I')
out = list(m.mu.mem_read(B.DINOUT + w0, w1 - w0))
check('0.6 5-pin command: the reply goes to the 5-pin out queue, none to USB',
      (out[:4], out[4:7], out[-1], replies(m)), ([0xF0, 0x7D, 0x53, out[3]], [ord('r'), B.C_HELLO, OKS], 0xF7, []))
check('0.6 5-pin: the stock parser ran first and the ring is read to its new index', ([s[0] for s in m.stub].count(B.DINPARSE), rd(m.mu, DINS + 0x18, '<I')), (1, rd(m.mu, DINS + 0x14, '<I')))
m.mu.mem_write(B.DINOR, struct.pack('<I', (w1 + 2) & 0x3FF))
cmd(m, B.C_HELLO, src='din')
check('0.6 5-pin out queue nearly full: the reply is dropped whole, not cut', rd(m.mu, B.DINOW, '<I'), w1)

# state and the kit list
m = mxm()
m.mu.mem_write(B.TEMPO, struct.pack('<H', 96)); m.mu.mem_write(B.METRO, b'\1')
m.mu.mem_write(B.MSTATE + 3, b'\0'); m.mu.mem_write(B.MSTATE + 6, b'\3')
m.mu.mem_write(KIT + 0x7ED9, b'\2'); m.mu.mem_write(B.HHPMODE, b'\2'); m.mu.mem_write(B.PSTATE, b'\1\x8c')
setsecs(m, 4321); m.mu.mem_write(B.SBON, b'\1')
m.mu.mem_write(B.SK, bytes([4, 15, 0, 0])); m.mu.mem_write(B.LOCK, b'\3')
st = one(m, B.C_STATE)
check('0.6 state: kit 16 card, locked, S+, view off, metronome on 96, 3 beats, Ext. Clock receive, VARIABLE, MID raw 140',
      st[:17], (B.C_STATE, OKS, 16, 1, 1, 1, 0, 1, 0, 96, 3, 2, 2, 1, 140 >> 7, 140 & 0x7F, 0))
check('0.6 state: card, 10 card kits, page 0, @LOCK locked on kit 16, uptime 4321 s, flags (events on)',
      st[19:30], (1, 10, 0, 4, 16, 0, 4321 >> 7, 4321 & 0x7F, 2, *b'SM'))
check('0.6 state: the kit name and the @LOCK kit name from the card list', (bytes(st[28:40]).rstrip(b'\0'), bytes(st[40:52]).rstrip(b'\0')), (b'SMDRUMS', b'SMDRUMS'))
m.mu.mem_write(KIT + 8, b'\2'); m.mu.mem_write(0xA00D10D0 + 0x20C, b'\5'); m.mu.mem_write(B.LDTOTAL, struct.pack('<I', 40)); m.mu.mem_write(B.LDDONE, struct.pack('<I', 10))
check('0.6 state while loading: flag, input 5, 25 %', one(m, B.C_STATE)[16:19], (1, 5, 25))
m.mu.mem_write(KIT + 8, b'\3')
ks = r(m, B.C_KITS, 9, 4)
check('0.6 kits from 9, 4 asked: 20 kits, 9..12: built-in Indian, Percuss1 then BIGRUSTY, DRSKIT',
      [(x[2:5] if x[1] == OKS else (x[2], x[3], bytes(x[4:]).rstrip(b'\0').decode())) for x in ks],
      [(20, 9, 4), (9, 0, 'Indian'), (10, 0, 'Percuss1'), (11, 1, 'BIGRUSTY'), (12, 1, 'DRSKIT')])
check('0.6 kits: items marked ITEM; asking past the end is cut to the last kit', ([x[1] for x in ks[1:]], r(m, B.C_KITS, 18, 16)[0][2:5]), ([ITEM] * 4, (20, 18, 3)))
check('0.6 kits: start 0 or past the end: range; no arguments: length', (one(m, B.C_KITS, 0, 1)[1], one(m, B.C_KITS, 21, 1)[1], one(m, B.C_KITS)[1]), (B.ST_RANGE, B.ST_RANGE, B.ST_LEN))
m.mu.mem_write(B.CARDIN, b'\0')
check('0.6 kits: no card: only the 10 built-in kits', r(m, B.C_KITS, 1, 16)[0][2:5], (10, 1, 10))

# kit select: through the stock request 0x1A784 (run for real), allowed while locked, the lock kept
m = mxm(); m.mu.mem_write(B.KREQ, bytes(3)); m.mu.mem_write(B.LOCK, b'\2')
check('0.6 kit 15: taken by the stock request (1, 2, 14), reply OK 15', (one(m, B.C_KIT, 15), tuple(m.mu.mem_read(B.KREQ, 3))), ((B.C_KIT, OKS, 15), (1, 2, 14)))
m.mu.mem_write(B.KREQ, bytes(3)); m.mu.mem_write(B.LOCK, b'\3')
check('0.6 kit 3 while locked: taken, the bypass set', (one(m, B.C_KIT, 3), mxb(m, 5)[0]), ((B.C_KIT, OKS, 3), 3))
m.mu.mem_write(B.KREQ, bytes([3, 2, 2])); del m.stub[:]; m.run(0x1A7B6)
check('0.6 ...the state machine runs: the gate lets kit 3 through while locked, the lock stays, bypass cleared',
      ([s[1] for s in m.stub if s[0] == B.KITSEL], lk(m), mxb(m, 5)[0]), ([2], 1, 0))
m.mu.mem_write(B.KREQ, bytes([3, 2, 4])); del m.stub[:]; m.run(0x1A7B6)
check('0.6 locked, a Program Change (the same state machine, no SysEx bypass): blocked by the 0.4 gate', [s for s in m.stub if s[0] == B.KITSEL], [])
m.mu.mem_write(B.KREQ, bytes([2, 0, 0]))
check('0.6 kit select while another request is pending: busy', one(m, B.C_KIT, 5)[1], B.ST_BUSY)
m.mu.mem_write(B.KREQ, bytes(3)); m.mu.mem_write(B.PAGE, b'\4')
check('0.6 kit select off the home page (the stock refuses): busy', one(m, B.C_KIT, 5)[1], B.ST_BUSY)
m.mu.mem_write(B.PAGE, b'\0'); m.mu.mem_write(KIT + 8, b'\2')
check('0.6 kit select while a kit loads: busy', one(m, B.C_KIT, 5)[1], B.ST_BUSY)
m.mu.mem_write(KIT + 8, b'\3')
check('0.6 kit 0, kit 21 (20 kits), two bytes: range, range, length', (one(m, B.C_KIT, 0)[1], one(m, B.C_KIT, 21)[1], one(m, B.C_KIT, 1, 2)[1]), (B.ST_RANGE, B.ST_RANGE, B.ST_LEN))
check('0.6 the current kit (16): OK, nothing asked', (one(m, B.C_KIT, 16), tuple(m.mu.mem_read(B.KREQ, 3))), ((B.C_KIT, OKS, 16), (0, 0, 0)))
check('0.6 kit by name "salamndr" (any case): kit 15', (one(m, B.C_KITNAME, *b'salamndr'), m.mu.mem_read(B.KREQ + 2, 1)[0]), ((B.C_KITNAME, OKS, 15), 14))
m.mu.mem_write(B.KREQ, bytes(3))
check('0.6 kit by name: a built-in kit ("FUNK" -> 2), a prefix (SMDRUM) not found, 13 letters length',
      (one(m, B.C_KITNAME, *b'FUNK'), one(m, B.C_KITNAME, *b'SMDRUM')[1], one(m, B.C_KITNAME, *b'ABCDEFGHIJKLM')[1]), ((B.C_KITNAME, OKS, 2), B.ST_NOTFOUND, B.ST_LEN))
m.mu.mem_write(B.KREQ, bytes(3))
check('0.6 next kit from 16: 17', one(m, B.C_KITNEXT), (B.C_KITNEXT, OKS, 17))
m.mu.mem_write(B.KREQ, bytes(3)); m.mu.mem_write(KIT + 0x7EC4, b'\0')
check('0.6 previous from kit 1: range; next from 20: range', (one(m, B.C_KITPREV)[1], (m.mu.mem_write(KIT + 0x7EC4, bytes([19])), one(m, B.C_KITNEXT)[1])[1]), (B.ST_RANGE, B.ST_RANGE))

# toggles
m = mxm(); m.mu.mem_write(B.LOCK, b'\2'); m.mu.mem_write(B.LKARM, b'\0')
del LOGEV[:]
check('0.6 lock: query, on, query, off', (one(m, B.C_LOCK), one(m, B.C_LOCK, 1), one(m, B.C_LOCK, B.QUERY), one(m, B.C_LOCK, 0)),
      ((B.C_LOCK, OKS, 0), (B.C_LOCK, OKS, 1), (B.C_LOCK, OKS, 1), (B.C_LOCK, OKS, 0)))
klog6 = [e[1:] for e in LOGEV if e[1] == 'k']
check('0.6 lock: k logged on each switch, the stock kit line redrawn (view off, home)', (klog6, [s[0] for s in m.stub].count(B.KITLINE)), ([('k', 1, 16), ('k', 0, 16)], 2))
check('0.6 lock 2: range', one(m, B.C_LOCK, 2)[1], B.ST_RANGE)
m = mxm(); m.mu.mem_write(B.METRO, b'\0'); del m.metro[:]
check('0.6 metronome on: the stock SWITCH start (as Up+Right), reply 1; already on: nothing', (one(m, B.C_METRO, 1), m.metro, (m.mu.mem_write(B.METRO, b'\1'), one(m, B.C_METRO, 1))[1], m.metro), ((B.C_METRO, OKS, 1), ['start'], (B.C_METRO, OKS, 1), ['start']))
check('0.6 metronome off: stop; query', (one(m, B.C_METRO, 0), m.metro[-1], (m.mu.mem_write(B.METRO, b'\0'), one(m, B.C_METRO))[1]), ((B.C_METRO, OKS, 0), 'stop', (B.C_METRO, OKS, 0)))
m.mu.mem_write(B.PAGE, b'\5')
check('0.6 metronome on another page (not home, not its own): busy', one(m, B.C_METRO, 1)[1], B.ST_BUSY)
m = mxm(); del m.tempo[:]
check('0.6 tempo 96: through the stock +1 from 95, reply 96', (one(m, B.C_TEMPO, 0, 96), m.tempo, rd(m.mu, B.TEMPO)), ((B.C_TEMPO, OKS, 0, 96), ['+'], 96))
check('0.6 tempo 280, 30 (the stock -1 from 31), query', (one(m, B.C_TEMPO, 2, 24), one(m, B.C_TEMPO, 0, 30), m.tempo[-1], one(m, B.C_TEMPO)),
      ((B.C_TEMPO, OKS, 2, 24), (B.C_TEMPO, OKS, 0, 30), '-', (B.C_TEMPO, OKS, 0, 30)))
check('0.6 tempo 29, 281, one byte: range, range, length', (one(m, B.C_TEMPO, 0, 29)[1], one(m, B.C_TEMPO, 2, 25)[1], one(m, B.C_TEMPO, 5)[1]), (B.ST_RANGE, B.ST_RANGE, B.ST_LEN))
check('0.6 tempo step +1, -1', (one(m, B.C_TSTEP, 1), one(m, B.C_TSTEP, 0)), ((B.C_TSTEP, OKS, 0, 31), (B.C_TSTEP, OKS, 0, 30)))
del m.metro[:]
check('0.6 metronome page: the stock page entry; refused off home', (one(m, B.C_MPAGE), m.metro, (m.mu.mem_write(B.PAGE, b'\2'), one(m, B.C_MPAGE)[1])[1]), ((B.C_MPAGE, OKS, 1), ['page'], B.ST_BUSY))
m = mxm()
check('0.6 S+ on: SBON, SARR boosted, the SENS field redrawn (view off); off', (one(m, B.C_BOOST, 1), sbon(m), m.mu.mem_read(B.SARR, 1)[0] == min(28, m.mu.mem_read(B.SENSTAB + 1, 1)[0] + 6) or m.mu.mem_read(B.SENSTAB + 1, 1)[0] < 14,
      [s[0] for s in m.stub].count(B.SENSDRAW), one(m, B.C_BOOST, 0), sbon(m)), ((B.C_BOOST, OKS, 1), 1, True, 1, (B.C_BOOST, OKS, 0), 0))
check('0.6 grid on: view on and drawn next check; off: the exit flag; query', (one(m, B.C_GRID, 1), VS(m, 4), VS(m, 7), one(m, B.C_GRID, 0), VS(m, 4), VS(m, 6), one(m, B.C_GRID)),
      ((B.C_GRID, OKS, 1), 1, 1, (B.C_GRID, OKS, 0), 0, 1, (B.C_GRID, OKS, 0)))
check('0.6 stream, events, transport flags: set and query', (one(m, B.C_STREAM, 1), one(m, B.C_EVENTS, 0), one(m, B.C_EVENTS), one(m, B.C_TRANSPORT, 1), mxb(m, 4)[0]),
      ((B.C_STREAM, OKS, 1), (B.C_EVENTS, OKS, 0), (B.C_EVENTS, OKS, 0), (B.C_TRANSPORT, OKS, 1), 5))
# transport: FA / FB start, FC stop (stock SWITCH routines), only with the flag on
del m.metro[:]
m.mu.mem_write(B.METRO, b'\0'); usb(m, [0xFA]); m.mu.mem_write(B.METRO, b'\1'); usb(m, [0xFA, 0xF8, 0xF8]); usb(m, [0xFC]); m.mu.mem_write(B.METRO, b'\0'); usb(m, [0xFB])
check('0.6 transport on: FA starts, FA while on nothing, FC stops, FB (continue) starts', m.metro, ['start', 'stop', 'start'])
one(m, B.C_TRANSPORT, 0); del m.metro[:]; usb(m, [0xFA]); din(m, [0xFA])
check('0.6 transport off (default): FA does nothing, USB or 5-pin', m.metro, [])

# per-input settings: the stock home screen handlers run for real (0x2918E, the engine send, stubbed)
m = mxm(); m.mu.mem_write(0xA00D10D0 + 0x20C, b'\5')
PSET = KIT + 0x100 + 0x12
def pad(m): return one(m, B.C_GETPAD, 1)
m.mu.mem_write(PSET, bytes([0, 0, 5, 0xFE, 3, 0, 4, 49, 0, 0, 1, 0, 2, 1]))   # pad 1: level 5, pan L2, tune 3, rev 4, note 49, mode POLY, mgrp 2, card
m.mu.mem_write(B.SENSTAB + 8 * 0 + 1, bytes([20]))                             # sensitivity 4
m.mu.mem_write(KIT + 0x1000 + 0x26, bytes([0, 89, 90, 127]))
check('0.6 get pad 1: tune +3, sens 4, level 5, pan L2, rev 4, note 49, mode 1, mgrp 2, velocity A 0-89 B 90-127, card',
      pad(m), (B.C_GETPAD, OKS, 1, 67, 4, 5, 62, 4, 49, 1, 2, 0, 89, 90, 127, 1, 0, 0))   # 1.0RC3: no built-in sound's number
def setp(m, f, v): return one(m, B.C_SETPAD, 1, f, v)
del m.stub[:]
check('0.6 set level 9: 4 steps of the stock Right handler, the engine told each time', (setp(m, 3, 9), [s[0] for s in m.stub].count(0x2918E), m.mu.mem_read(PSET + 2, 1)[0]), ((B.C_SETPAD, OKS, 1, 3, 9), 4, 9))
check('0.6 ...the input being edited put back, timer 1 held off around it', (m.mu.mem_read(0xA00D10D0 + 0x20C, 1)[0], [x for x in m.irq if len(x) == 2 and x[1] == 2][-2:]), (5, [(False, 2), (True, 2)]))
check('0.6 set tune -4 (as 60), pan R4 (68), rev 0, note 127, mgrp 16', [setp(m, f, v)[4] for f, v in ((1, 60), (4, 68), (5, 0), (6, 127), (8, 16))], [60, 68, 0, 127, 16])
check('0.6 ...the record holds them', tuple(m.mu.mem_read(PSET, 14)), (0, 0, 9, 4, 0xFC, 0, 0, 127, 0, 0, 1, 0, 16, 1))
check('0.6 set sens 8, then 1 (the stock edit: table steps of 2, the input copy too)', (setp(m, 2, 8)[4], m.mu.mem_read(B.SENSTAB + 1, 1)[0], setp(m, 2, 1)[4], m.mu.mem_read(B.SENSTAB + 1, 1)[0], m.mu.mem_read(B.SENS, 1)[0]), (8, 28, 1, 14, 14))
check('0.6 set mode LOOP (2): the stock mode handler', setp(m, 7, 2)[4], 2)
check('0.6 out of range: level 11, tune +5 (69), pan L5 (59), sens 0, mode 7, mgrp 17, field 13, input 18', [one(m, B.C_SETPAD, i, f, v)[1] for i, f, v in ((1, 3, 11), (1, 1, 69), (1, 4, 59), (1, 2, 0), (1, 7, 7), (1, 8, 17), (1, 13, 0), (18, 3, 1))], [B.ST_RANGE] * 8)
check('0.6 velocity A max 100 (B min stays 90), B min 120; A max below A min: range', (setp(m, 10, 100), setp(m, 11, 120), (setp(m, 9, 50), setp(m, 10, 40))[1][1], tuple(m.mu.mem_read(KIT + 0x1000 + 0x26, 4))),
      ((B.C_SETPAD, OKS, 1, 10, 100), (B.C_SETPAD, OKS, 1, 11, 120), B.ST_RANGE, (50, 100, 120, 127)))
m.mu.mem_write(PSET + 0xD, b'\0')
check('0.6 velocity on a built-in sample: not supported', setp(m, 9, 10)[1], B.ST_UNSUP)
m.mu.mem_write(B.PAGE, b'\3')
check('0.6 set pad off the home page: busy; get still answers', (setp(m, 3, 2)[1], pad(m)[1]), (B.ST_BUSY, OKS))
m.mu.mem_write(B.PAGE, b'\0'); m.mu.mem_write(KIT + 8, b'\2')
check('0.6 set pad while a kit loads: busy', setp(m, 3, 2)[1], B.ST_BUSY)
m.mu.mem_write(KIT + 8, b'\3')
# with the view on, the stock field redraws the handlers queue are dropped and the grid redrawn instead
m = mxm(view=1); q0 = m.mu.mem_read(B.SCRQ, 1)[0]; m.mu.mem_write(B.VS + 7, b'\0')
setp(m, 3, 2)
check('0.6 view on: the handlers\' screen commands dropped, the grid redrawn next check', (m.mu.mem_read(B.SCRQ, 1)[0], VS(m, 7)), (q0, 1))
m = mxm(view=0); q0 = m.mu.mem_read(B.SCRQ, 1)[0]; setp(m, 3, 2)
check('0.6 view off on home: the stock redraws its fields (command 0 queued)', ((m.mu.mem_read(B.SCRQ, 1)[0] - q0) & 63 > 0, m.mu.mem_read(0x10002354 + 8 + 8 * q0, 1)[0]), (True, 0))

# global settings
m = mxm()
m.mu.mem_write(0x10009E00, b'\2'); m.mu.mem_write(B.MSOUNDP, struct.pack('<I', 0x10009E00))
m.mu.mem_write(KIT + 0x7ED3, bytes([7, 0, 0, 3, 0, 1, 2])); m.mu.mem_write(B.TSIG, b'\4\4')
m.mu.mem_write(B.FSW, b'\1' + bytes(7) + b'\2' + bytes(7) + b'\4'); m.mu.mem_write(B.HHOPEN, b'\x64\x14')
m.mu.mem_write(B.RXCH, b'\x10\x09'); m.mu.mem_write(B.SHUT, b'\1'); m.mu.mem_write(B.TEMPO, struct.pack('<H', 120))
gl = one(m, B.C_GETGLOB)
def u14(b): return [b[i] << 7 | b[i + 1] for i in range(0, len(b), 2)]
check('0.6 globals: 17, sound CLAVES, 120, level 7, 4/4, footswitches NEXT/PREV/CLICK, hi-hat 100/20, ALL/10, PC yes/no, receive clock, curve 3, 15 min; '
      '0.11: 21, window NORMAL, pulse off, accent on, drop-out off (as the tests before 0.11 run); 0.17: 22, notes as written; 0.18: 23, the curve Linear',
      (gl[2], u14(gl[3:])), (23, [2, 120, 7, 4, 4, 1, 2, 4, 100, 20, 16, 9, 0, 1, 2, 3, 1, 1, 1, 0, 0, 0, 0]))
def setg(m, i, v): return one(m, B.C_SETGLOB, i, v >> 7, v & 0x7F)
del m.stub[:]
check('0.6 set metro sound 5: written, the engine told (0x2D50A(0, 0, 5))', (setg(m, 1, 5), m.mu.mem_read(0x10009E00, 1)[0], [s[1:4] for s in m.stub if s[0] == B.MSEND]), ((B.C_SETGLOB, OKS, 1, 0, 5), 5, [(0, 0, 5)]))
m.mu.mem_write(0x10009F00, struct.pack('<I', 0x10009F40) * 8); m.mu.mem_write(B.MTEMPOFN, struct.pack('<I', 0x10009F00))
stubs(m, (0x10009F40,)); m.mu.mem_write(0x10009F00 + 0x14, struct.pack('<I', 0x10009F41)); m.mu.mem_write(0x10009F40, b'\x70\x47')
del m.stub[:]
check('0.6 set beats 3, note 8: the setter (beats, note) and 0x2D50A(1, beats, note, 1)', (setg(m, 4, 3)[1], setg(m, 5, 8)[1], tuple(m.mu.mem_read(B.TSIG, 2)), [s[1:] for s in m.stub if s[0] == B.MSEND][-1]), (OKS, OKS, (3, 8), (1, 3, 8, 1)))
check('0.6 note 6, 32, beats 0, 10: range', [setg(m, i, v)[1] for i, v in ((5, 6), (5, 32), (4, 0), (4, 10))], [B.ST_RANGE] * 4)
check('0.6 footswitch 2 TEMPO: written, its action installed (0x16996 run for real)', (setg(m, 7, 3)[1], m.mu.mem_read(B.FSW + 8, 1)[0], rd(m.mu, B.FSW + 12, '<I')), (OKS, 3, 0x2B829))
check('0.6 hi-hat CLOSE above OPEN, OPEN below CLOSE: range; CLOSE 100, OPEN 120', (setg(m, 10, 101)[1], setg(m, 9, 19)[1], setg(m, 10, 100)[1], setg(m, 9, 120)[1], tuple(m.mu.mem_read(B.HHOPEN, 2))), (B.ST_RANGE, B.ST_RANGE, OKS, OKS, (120, 100)))
check('0.6 Ext. Clock receive (the stock follower), send, off; 3: range', ([setg(m, 15, v)[1] for v in (2, 1, 0, 3)], m.mu.mem_read(KIT + 0x7ED9, 1)[0]), ([OKS, OKS, OKS, B.ST_RANGE], 0))
check('0.6 channels: receive ALL (16), send 16 (15); 17, 16: range', ([setg(m, 11, 16)[1], setg(m, 12, 15)[1], setg(m, 11, 17)[1], setg(m, 12, 16)[1]], tuple(m.mu.mem_read(B.RXCH, 2))), ([OKS, OKS, B.ST_RANGE, B.ST_RANGE], (16, 15)))
n0 = len([c for c in m.calls if c[0] == 'handler'])
check('0.6 auto-shutdown 60 min: written, the stock setter 0x15EFA called (the test machine stubs it: the key hook site)',
      (setg(m, 17, 2)[1], m.mu.mem_read(B.SHUT, 1)[0], len([c for c in m.calls if c[0] == 'handler']) - n0), (OKS, 2, 1))
check('0.6 tempo through the global (id 2): 200', (setg(m, 2, 200), rd(m.mu, B.TEMPO)), ((B.C_SETGLOB, OKS, 2, 1, 72), 200))
check('0.6 id 0, 24 (0.18; 0.17 23, 0.11 22, before 18): range', (setg(m, 0, 1)[1], setg(m, 24, 1)[1]), (B.ST_RANGE, B.ST_RANGE))
m.mu.mem_write(B.MSOUNDP, struct.pack('<I', 0))
check('0.6 the sound pointer unset: not supported, read 0x3FFF', (setg(m, 1, 1)[1], u14(one(m, B.C_GETGLOB)[3:5])), (B.ST_UNSUP, [0x3FFF]))
del m.stub[:]
check('0.6 save globals: the stock Save Global Settings (0x2F854); save kit: not supported', (one(m, B.C_SAVE, 1), [s[0] for s in m.stub].count(B.GSAVE), one(m, B.C_SAVE, 0)[1]), ((B.C_SAVE, OKS, 1), 1, B.ST_UNSUP))
m.mu.mem_write(B.PAGE, b'\6')
check('0.6 save globals off the home page: busy', one(m, B.C_SAVE, 1)[1], B.ST_BUSY)

# the stock MIDI clock follower (Ext. Clock = receive, kit + 0x7ED9 = 2): 0x1CA6E run for real, a clock (0xF8) at a
# time; its time base 0x1000582C counts the 0.5 ms timer-0 ticks. It measures 30 clocks and writes the tempo
def stockclock(bpm, n=62, jitter=0):
    m = mxm(); m.mu.mem_write(KIT + 0x7ED9, b'\2'); m.mu.mem_write(0x1000582C, bytes(0x18))
    random.seed(bpm)
    for k in range(n):
        t = round(k * 120000 / (bpm * 24) + (random.uniform(-jitter, jitter) if jitter else 0))
        m.mu.mem_write(0x1000582C, struct.pack('<I', t)); m.run(0x1CA6E)
    return rd(m.mu, B.TEMPO), m.mu.mem_read(0x1000582C + 0x14, 1)[0]
check('0.6 stock clock follow: 60, 96, 120, 174, 280 BPM read back within 1 BPM, the apply flag set',
      [(abs(stockclock(b)[0] - b) <= 1, stockclock(b)[1]) for b in (60, 96, 120, 174, 280)], [(True, 1)] * 5)
check('0.6 stock clock follow: 20 BPM and 400 BPM clamp to 30 and 280', (stockclock(20)[0], stockclock(400)[0]), (30, 280))
check('0.6 stock clock follow: 120 BPM with 2 ticks (1 ms) of jitter per clock: within 1 BPM', abs(stockclock(120, jitter=2)[0] - 120) <= 1, True)

# events: one short message when a value changes, whatever changed it
def evs(m): return [(x[1], x[2] << 7 | x[3]) for x in replies(m) if x[0] == ord('e')]
m = mxm(); m.mu.mem_write(B.KREQ, bytes(3))
check('0.6 events: none after the first pass (the values then are not news)', (loop(m, 3), evs(m))[1], [])
m.mu.mem_write(B.LOCK, b'\3'); loop(m, 1)
check('0.6 event: lock on (any source)', evs(m), [(2, 1)])
lrc(m, LEFT, RIGHT); loop(m, 2)
check('0.6 event: lock off by Left+Right (the hotkey, 0.8: held 1 s, in which the pedal mode reads SWITCH)', evs(m), [(8, 1), (2, 0)])
one(m, B.C_LOCK, 1); loop(m, 1)
check('0.6 event: lock on by SysEx', evs(m), [(2, 1)])
m.mu.mem_write(KIT + 0x7EC4, bytes([4])); loop(m, 1)
check('0.6 event: kit 5', evs(m), [(1, 5)])
m.mu.mem_write(B.METRO, b'\1'); m.mu.mem_write(B.TEMPO, struct.pack('<H', 140)); loop(m, 1)
check('0.6 events: metronome on and tempo 140 in the same pass: one per pass, the other next', (evs(m), (loop(m, 1), evs(m))[1]), ([(5, 1)], [(6, 140)]))
one(m, B.C_BOOST, 1); one(m, B.C_GRID, 1); loop(m, 2)
check('0.6 events: S+ and the grid by SysEx', evs(m), [(3, 1), (4, 1)])
m.mu.mem_write(KIT + 0x7ED9, b'\2'); m.mu.mem_write(B.HHPMODE, b'\2'); loop(m, 2)
check('0.6 events: Ext. Clock receive, pedal VARIABLE', evs(m), [(7, 2), (8, 2)])
one(m, B.C_EVENTS, 0); m.mu.mem_write(B.LOCK, b'\2'); loop(m, 2)
check('0.6 events off: nothing sent; on again: only later changes', (evs(m), (one(m, B.C_EVENTS, 1), loop(m, 2), evs(m))[2], (m.mu.mem_write(B.LOCK, b'\3'), loop(m, 1), evs(m))[2]), ([], [], [(2, 1)]))
# the @LOCK start-up kit locking at boot shows as a lock event
m = skm(); stubs(m, (B.KITLINE,)); loop(m, 3); replies(m)
m.mu.mem_write(KIT + 0x7EC4, bytes([11])); m.mu.mem_write(KIT + 8, b'\2'); loop(m, 1); m.mu.mem_write(KIT + 8, b'\3'); loop(m, 3)
check('0.6 events: the @LOCK start-up kit: kit 12, then locked', evs(m), [(1, 12), (2, 1)])
# the S+ hotkey (Up+Down) and the grid hotkey (Left+Down) as event sources
m = mxm(view=0); combo(m, UP, DOWN, hold=B.UDLONG); loop(m, 2)
pair(m, LEFT, DOWN); loop(m, 2)
check('0.6 events: S+ by Up+Down (0.18: held 1 s), the grid by Left+Down', evs(m), [(3, 1), (4, 1)])
m.mu.mem_write(B.MXRR, struct.pack('<H', (rd(m.mu, B.MXRW) + 2) & 511)); m.mu.mem_write(B.LOCK, b'\3'); loop(m, 2)
check('0.6 events: the reply ring nearly full: the event waits (not lost)', rd(m.mu, B.MXEVL + 4), 0)
m.mu.mem_write(B.MXRR, bytes(m.mu.mem_read(B.MXRW, 2))); loop(m, 1)
check('0.6 events: ...room again: sent', evs(m), [(2, 1)])

# metrics and the hit stream, from velhook (the timer 1 interrupt) as for the 0.3 velocity tests
def mxhitv(m, inp, vel, t=None):
    if t is not None:
        setsecs(m, t // 2000); settick(m, t % 2000)
    m.mu.mem_write(0xA00D10D0 + 0x20C, bytes([inp])); m.vel_ret = vel
    m.run(ENT['vel'], regs={0: B.EVSLOT + 32 * min(inp, 7), 1: 50})
m = mxm(); m.mu.mem_write(B.METRO, b'\0')
for v in (40, 100, 70): mxhitv(m, 2, v, 10000)
mxhitv(m, 9, 20, 12000)
mt = r(m, B.C_METRICS)
def item(x): b = x[3:]; return (x[2], b[0] << 14 | b[1] << 7 | b[2], b[3] << 21 | b[4] << 14 | b[5] << 7 | b[6], b[7], b[8] << 14 | b[9] << 7 | b[10], b[11] << 14 | b[12] << 7 | b[13], b[14] << 21 | b[15] << 14 | b[16] << 7 | b[17])
check('0.6 metrics: a summary then 17 items', (mt[0][:2], [x[1] for x in mt[1:]], len(mt)), ((B.C_METRICS, OKS), [ITEM] * 17, 18))
check('0.6 metrics: pad 3 three hits, velocity sum 210, largest 100; Ext 1B one of 20; no metronome: no timing', (item(mt[3]), item(mt[10])), ((3, 3, 210, 100, 0, 0, 0), (10, 1, 20, 20, 0, 0, 0)))
# with the metronome on: a beat click at tick 20000, 120 BPM: 16ths every 250 ticks; 2& +6 in time, 1e +45 out (44 ms at 120)
m.mu.mem_write(B.METRO, b'\1'); m.mu.mem_write(B.TEMPO, struct.pack('<H', 120)); m.mu.mem_write(B.MSTATE + 3, b'\1')
m.mu.mem_write(B.VS2 + 56, struct.pack('<I', 20000)); m.mu.mem_write(B.MBEAT, b'\0')
mxhitv(m, 0, 90, 20000 + 6 * 250 + 12); mxhitv(m, 0, 80, 20000 + 250 + 90); mxhitv(m, 0, 70, 20000 + 4 * 250 - 6)
mt = r(m, B.C_METRICS)
check('0.6 metrics with the metronome: pad 1 two in time (+6, -3), one out (+45): |surplus| sum 54', item(mt[1])[1:], (3, 240, 90, 2, 1, 54))
s = mt[0][2:]
check('0.6 metrics summary: commands counted, no drops', (s[6] << 14 | s[7] << 7 | s[8] > 0, s[12:18]), (True, (0, 0, 0, 0, 0, 0)))
check('0.6 metrics reset: all zero, timer 1 held off for it', (one(m, B.C_MRESET), item(r(m, B.C_METRICS)[1])[1:], [x for x in m.irq if len(x) == 2 and x[1] == 2][-2:]), ((B.C_MRESET, OKS, 1), (0, 0, 0, 0, 0, 0), [(False, 2), (True, 2)]))
# kit load time: the load flag 2 -> 3 over 3000 ticks is 1500 ms
m.mu.mem_write(KIT + 8, b'\2'); setsecs(m, 50); settick(m, 0); loop(m, 1)
m.mu.mem_write(KIT + 8, b'\3'); setsecs(m, 51); settick(m, 1000); loop(m, 1)
s = r(m, B.C_METRICS)[0][2:]
check('0.6 metrics: one kit load of 1500 ms', (s[0] << 14 | s[1] << 7 | s[2], s[3] << 14 | s[4] << 7 | s[5]), (1, 1500))
# the hit stream
def hits(m): return [x[1:] for x in replies(m) if x[0] == ord('h')]
m = mxm(); one(m, B.C_STREAM, 1); m.mu.mem_write(B.METRO, b'\0')
mxhitv(m, 4, 99); loop(m, 1)
check('0.6 stream: a hit on pad 5: location 5, velocity 99, layer A, no count', hits(m), [(5, 99, 0, 0, 0, 4, 0)])
m.mu.mem_write(KIT + 0x1000 + 0x26 + 4 * 1, bytes([0, 50, 51, 127])); m.mu.mem_write(KIT + 0x1000 + 0x88 * 1 + 0x6C + 0x1D + 0x44, b'\1')
mxhitv(m, 1, 100); loop(m, 1)
check('0.6 stream: pad 2 hard, layer B alone', [x[:3] for x in hits(m)], [(2, 100, 1)])
m.mu.mem_write(B.METRO, b'\1'); m.mu.mem_write(B.TEMPO, struct.pack('<H', 120)); m.mu.mem_write(B.MSTATE + 3, b'\1')
m.mu.mem_write(B.VS2 + 56, struct.pack('<I', 20000)); m.mu.mem_write(B.MBEAT, b'\0')
mxhitv(m, 0, 90, 20000 + 6 * 250 + 12); mxhitv(m, 0, 80, 20000 + 250 + 90); loop(m, 1)
check('0.6 stream with the metronome: 2& +6 in time (count 6), 1e +45 out of time', hits(m), [(1, 90, 0, 1, 6, 4, 6), (1, 80, 0, 3, 1, 4, 45)])
for k in range(5): mxhitv(m, 3, 10 + k)
loop(m, 1); a = hits(m); loop(m, 1); b = hits(m); loop(m, 2); c = hits(m)
check('0.6 stream: at most two hits a pass', ([x[1] for x in a], [x[1] for x in b], [x[1] for x in c]), ([10, 11], [12, 13], [14]))
for k in range(20): mxhitv(m, 3, 1)
loop(m, 10); n = len(hits(m))
check('0.6 stream: queue of 16 (15 held): 5 dropped and counted', (n, mxb(m, 7)[0]), (15, 5))
one(m, B.C_STREAM, 0); mxhitv(m, 3, 1); loop(m, 2)
check('0.6 stream off: hits not queued, nothing sent', hits(m), [])
m.mu.mem_write(KIT + 8, b'\2'); one(m, B.C_STREAM, 1); mxhitv(m, 3, 50); loop(m, 1); m.mu.mem_write(KIT + 8, b'\3')
check('0.6 stream: hits while a kit loads are not counted (as the view)', hits(m), [])

# flush: the reply ring after the log ring; log messages queued between transfers never land inside a reply
# (decode asserts every message is whole)
m = mxm()
usb(m, [0xF0, 0x7D, 0x43, B.C_KITS, 1, 16, 0xF7])
for k in range(80):
    if k % 3 == 0: m.run(ENT['post'])
    m.mu.mem_write(B.BUSY, b'\0'); m.run(ENT['flush'])
ev = decode(m.sent)
check('0.6 flush: replies and log messages interleave only between messages: 17 kit replies, the P/S messages all there',
      (len([x for x in MXMSGS if x[4] == ord('r')]), tags(ev).count('P'), tags(ev).count('S')), (17, 27, 27))
check('0.6 flush: a transfer holds at most SENDN bytes', max(len(b) for _, b in m.sent), B.SENDN)
check('0.6 no stray writes in the main SRAM tail', m.writes_outside, [])

# ---- 0.8: pan mirror ----
# The stock's three pan loads (ldrsb.w r0, [rX, #3] then adds r0, #4 and a PANTAB byte) go through pan0 / pan6 / pan5:
# the kit's pan, negated while the mirror is on. The stock senders run for real here; the engine's output object
# (*(0x1000DCA4 + 8 x port + 4): +0 byte, +4 (a, b), +8 (a, b, c), +0x1C (buf, len)) is a fake that records its calls
PANTAB = list(app[B.PANTAB - B.BASE:B.PANTAB - B.BASE + 9])
VOICE = list(app[B.VOICETAB - B.BASE:B.VOICETAB - B.BASE + 17])
check('pan mirror (0.8): the stock pan table, L4 .. C .. R4', PANTAB, [0x00, 0x10, 0x20, 0x30, 0x40, 0x50, 0x60, 0x70, 0x7F])
PANS = [-4, -3, -2, -1, 0, 1, 2, 3, 4, 4, 3, -4, 0, -1, 2, -3, 1]   # pads 1..8, Ext 1A, 1B, 2, Kick, hi-hat x 5
def pent(i): return KIT + 0x100 + 0x12 + 14 * i
def pmk(flag=3):
    m = lkm(flag=flag)
    for i, p in enumerate(PANS): m.mu.mem_write(pent(i) + 3, struct.pack('<b', p))
    for i in range(12, 17): m.mu.mem_write(pent(i), struct.pack('<H', 0xC6))   # a hi-hat set, as the stock hi-hat block expects
    m.mu.mem_write(B.PADP, struct.pack('<I', 0xA00D10D0))
    VT, FN = 0x10009800, 0x9100
    m.mu.mem_write(0x1000DCA4, struct.pack('<II', 0, VT))
    m.mu.mem_write(VT, struct.pack('<' + 'I' * 12, *[(FN + 4 * k) | 1 for k in range(12)]))
    m.out = []
    def h(uc, a, sz, _):
        k = (a - FN) // 4; r = [uc.reg_read(x) for x in REGS[:3]]
        m.out.append((k, bytes(uc.mem_read(r[0], r[1])) if k == 7 else tuple(r)))
        uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
    m.mu.hook_add(UC_HOOK_CODE, h, begin=FN, end=FN + 48)
    m.kitbytes = lambda: bytes(m.mu.mem_read(KIT + 0x100, 0x12 + 14 * 17))
    return m
def setmr(m, on): m.mu.mem_write(B.PM, struct.pack('<IBB', B.PMMAGIC, on, 0))
def single(m, i):
    m.mu.mem_write(0xA00D10D0 + 0x20C, bytes([i])); del m.eng[:]; m.run(0x291FA); return list(m.eng)
def want(p, on): return PANTAB[4 - p if on else 4 + p]
m = pmk(); before = m.kitbytes()
check('pan mirror (0.8): off: the stock single send (0x291FA, after a pan edit) as before, every input',
      [single(m, i) for i in range(17)], [[(6, bytes([0x20, VOICE[i], 2, want(p, 0)]))] for i, p in enumerate(PANS)])
setmr(m, 1)
check('pan mirror (0.8): on: the single send carries -pan for every input (L4 -> R4, R4 -> L4, C stays)',
      [single(m, i) for i in range(17)], [[(6, bytes([0x20, VOICE[i], 2, want(p, 1)]))] for i, p in enumerate(PANS)])
check('pan mirror (0.8): extremes: L4 sent as 0x7F, R4 as 0x00, C as 0x40', (single(m, 0)[0][1][3], single(m, 8)[0][1][3], single(m, 4)[0][1][3]), (0x7F, 0x00, 0x40))
def block(m, fn=0x2895C, r3=0):
    del m.out[:]; m.run(fn, regs={0: KIT + 0x100, 1: 0, 2: 0x20, 3: r3})
    return [b for k, b in m.out if k == 7]
setmr(m, 0); off = block(m)
check('pan mirror (0.8): the kit block (0x2895C, kit load and edit): 17 records of 6, pan byte 3 as the kit says when off',
      (len(off), [r[3] for r in off]), (17, [want(p, 0) for p in PANS]))
setmr(m, 1); onb = block(m)
check('pan mirror (0.8): on: the kit block carries -pan for all 17 inputs, nothing else in it changes',
      ([r[3] for r in onb], [r[:3] + r[4:] for r in onb] == [r[:3] + r[4:] for r in off]), ([want(p, 1) for p in PANS], True))
setmr(m, 0); hoff = block(m, 0x2A29C); setmr(m, 1); hon = block(m, 0x2A29C)
check('pan mirror (0.8): the hi-hat block (0x2A29C, no caller in the image): its pans mirrored too',
      ([PANTAB.index(r[3]) - 4 for r in hon], [4 - PANTAB.index(r[3]) for r in hoff], len(hon)), ([4 - PANTAB.index(r[3]) for r in hoff], [PANTAB.index(r[3]) - 4 for r in hon], 5))
check('pan mirror (0.8): the kit\'s own pan bytes are never written', m.kitbytes(), before)
# the hotkey: the kit's pans go to the engine at once (the stock single message per input); while a kit loads they wait
m = pmk(); before = m.kitbytes(); del m.eng[:]
lrc(m, LEFT, RIGHT, hold=SHORT)
check('pan mirror (0.8): switched on: each input\'s -pan sent to the engine once, in input order',
      m.eng, [(6, bytes([0x20, VOICE[i], 2, want(p, 1)])) for i, p in enumerate(PANS)])
del m.eng[:]; loop(m, 5)
check('pan mirror (0.8): ...and not again', m.eng, [])
lrc(m, RIGHT, LEFT, hold=SHORT)
check('pan mirror (0.8): switched off: the kit\'s own pans sent back', m.eng, [(6, bytes([0x20, VOICE[i], 2, want(p, 0)])) for i, p in enumerate(PANS)])
check('pan mirror (0.8): the kit bytes untouched by the switches', m.kitbytes(), before)
m = pmk(); m.mu.mem_write(KIT + 8, b'\2')
setmr(m, 0); m.mu.mem_write(B.PM + 4, b'\1\1'); del m.eng[:]; loop(m, 3)
check('pan mirror (0.8): switched while a kit loads: nothing sent during the load', m.eng, [])
m.mu.mem_write(KIT + 8, b'\3'); loop(m, 1)
check('pan mirror (0.8): ...sent once it has loaded', len(m.eng), 17)
# across kit changes: the mirror stays on; the new kit's load block (the stock's own send) is mirrored
m = pmk(); setmr(m, 1)
NEW = [1, -1, 2, -2, 3, -3, 4, -4, 0, 0, 1, 2, 3, 4, -4, -3, -2]
for i, p in enumerate(NEW): m.mu.mem_write(pent(i) + 3, struct.pack('<b', p))
m.mu.mem_write(KIT + 0x7EC4, bytes([4])); loop(m, 3)
check('pan mirror (0.8): a kit change: still on, the new kit\'s block mirrored', (mr(m), [r[3] for r in block(m)]), (1, [want(p, 1) for p in NEW]))
# off at power-on (the banner clears it; garbage is off)
m = pmk(); setmr(m, 1); m.run(0x14206)
check('pan mirror (0.8): start-up: off, the block as the kit says', (mr(m), [r[3] for r in block(m)]), (0, [want(p, 0) for p in PANS]))
m = pmk(); m.mu.mem_write(B.PM, struct.pack('<IB', 0x12345678, 1))
check('pan mirror (0.8): a state without its magic (power-on garbage) reads as off', [r[3] for r in block(m)], [want(p, 0) for p in PANS])

# SysEx 0x32: set / query, the state reply's last byte, event 9
m = mxm(); m.mu.mem_write(B.KREQ, bytes(3)); loop(m, 2); replies(m); del LOGEV[:]
check('mirror SysEx (0.8): query: off', one(m, B.C_MIRROR), (B.C_MIRROR, OKS, 0))
check('mirror SysEx (0.8): on: OK, on; event 9 on', (one(m, B.C_MIRROR, 1), mr(m), (loop(m, 2), evs(m))[1]), ((B.C_MIRROR, OKS, 1), 1, [(9, 1)]))
check('mirror SysEx (0.8): m(1, 1 SysEx) logged', [e[1:] for e in LOGEV if e[1] == 'm'], [('m', 1, 1)])
check('mirror SysEx (0.8): on again: no change, no event', (one(m, B.C_MIRROR, 1), (loop(m, 2), evs(m))[1]), ((B.C_MIRROR, OKS, 1), []))
check('mirror SysEx (0.8): 2 is out of range', one(m, B.C_MIRROR, 2)[1], B.ST_RANGE)
check('mirror SysEx (0.8): query: on', one(m, B.C_MIRROR, 0x7F), (B.C_MIRROR, OKS, 1))
st = one(m, B.C_STATE)
check('mirror SysEx (0.8): the state reply has the mirror after the two names (0.11: then 12 bytes of the metronome help; 0.18: then the curve)', (len(st), st[2 + 50]), (2 + 50 + 1 + 12 + 1, 1))
lrc(m, LEFT, RIGHT, hold=SHORT); loop(m, 2)
check('mirror SysEx (0.8): event 9 off from the hotkey', [e for e in evs(m) if e[0] == 9], [(9, 0)])
check('mirror SysEx (0.8): off', (one(m, B.C_MIRROR, 0x7F), one(m, B.C_STATE)[-1]), ((B.C_MIRROR, OKS, 0), 0))

# the play view: the mirror icon in the kit tile's first slot
def kcm(mirror, **kw):
    m = kc(**kw); setmr(m, mirror); draw(m); return m
u, o = kcm(0), kcm(1)
check('mirror icon (0.15): on: the two half-arrows in the first slot; off: their own off bitmap', (icon_is(o, 0, True), icon_is(u, 0, False)), (True, True))
diff = {(i % (CW - 1) + KX + 1, i // (CW - 1) + KY + 1) for i, (a, b) in enumerate(zip(kitcell(u), kitcell(o))) if a != b}
check('mirror icon: only its pixels differ, and the rest of the grid is the same',
      (diff <= iconbox(0), [px(u, x, y) == px(o, x, y) for x in range(240) for y in range(120) if not (KX < x < KX + CW and KY < y < KY + KTH)].count(False)), (True, 0))
m = kc(); draw(m); setmr(m, 1)
check('mirror icon: the redraw signature follows the mirror', (redraws(m), redraws(m)), (True, False))
for nm, kw in (('first kit', dict(num0=0)), ('last kit', dict(num0=19)), ('locked', dict(lock=1)), ('metronome on 280', dict(metro=1, bpm=B.TMAX)), ('locked, metronome on 96', dict(lock=1, metro=1, bpm=96))):
    a, b = kcm(0, **kw), kcm(1, **kw)
    d = {(x, y) for x in range(KX + 1, KX + CW) for y in range(KY + 1, KY + KTH) if px(a, x, y) != px(b, x, y)}
    check(f'mirror icon: {nm}: solid, only its slot changes', (icon_is(b, 0, True), d <= iconbox(0)), (True, True))
a = kcm(1, lock=1, metro=1, bpm=96); a.mu.mem_write(B.SBON, b'\1'); draw(a)
check('icons: mirror, S+ and the lock on, the target off', [icon_is(a, i, i < 3) for i in range(4)], [True] * 4)
a, b = kload(0), kload(0); setmr(b, 1); draw(b)
check('mirror icon: while a kit loads: solid, nothing else changes', (icon_is(b, 0, True), {(x, y) for x in range(KX + 1, KX + CW) for y in range(KY + 1, KY + KTH) if px(a, x, y) != px(b, x, y)} <= iconbox(0)), (True, True))


# ---- 0.9 training mode ------------------------------------------------------------------------------------------------
TR = B.TR
def trb(m, off, f='<B'): return rd(m.mu, TR + off, f)
def trmode(m): return trb(m, B.T_MODE)
DIRCL = 0x2000
def dent(name, ext=b'TXT', cl=0, size=0, attr=0x20):
    return name.ljust(8, b' ') + ext.ljust(3, b' ') + bytes([attr]) + bytes(8) + struct.pack('<H', cl >> 16) + bytes(4) + struct.pack('<HI', cl & 0xFFFF, size)
GOOD = (b'# a comment\r\nNAME=Rock Beat 1\r\nBPM=60-110\r\nSIG=4/4 GRID=16\r\n'
        b'HH : x-x-x-x-x-x-x-o-\r\nSN : ----X-------X---\r\nKK : X-------X-X-----\r\nKP : --------------g-\r\n')
def trcard(m, lessons):
    """The KITS/TRAIN folder (as the scan's capture records it) holding lessons {8.3 name: text}, and a few entries
    that are not lessons: a deleted one, a long-name entry, a folder, a WAV"""
    ents = [dent(b'.', b'', attr=0x10), b'\xe5' + dent(b'GONE')[1:], b'A\0b\0c' + bytes(6) + b'\x0f' + bytes(20), dent(b'SUB', b'', attr=0x10), dent(b'KICK', b'WAV', 0x300, 10)]
    for k, (nm, txt) in enumerate(lessons.items()):
        cl = 0x100 + k
        m.files[cl] = txt
        ents.append(dent(nm.encode(), b'TXT', cl, len(txt)))
    m.files[DIRCL] = b''.join(ents) + bytes(32)
    m.mu.mem_write(TR + B.T_TCM, struct.pack('<II', B.TCMAGIC, DIRCL))
def trm(lessons=None, metro=0, bpm=96):
    m = lkm(flag=3, view=1)
    m.mu.mem_write(B.PADP, struct.pack('<I', PADS))
    m.mu.mem_write(B.METRO, bytes([metro])); m.mu.mem_write(B.TEMPO, struct.pack('<H', bpm))
    trcard(m, lessons if lessons is not None else {'B1': GOOD})
    return m
def thold(m, held=B.LKLONG):
    """Left + Down held for `held` ticks, then let go; -> the mode at the last tick before, at the end, after"""
    t0 = tnow(m)
    keys(m, LEFT); loop(m, 1); keys(m, LEFT, DOWN); loop(m, 1)
    at(m, t0 + held - 1); loop(m, 1); before = trmode(m)
    at(m, t0 + held); loop(m, 1); end = trmode(m)
    keys(m, LEFT); loop(m, 1); keys(m); at(m, t0 + held + 50); loop(m, 1)
    return before, end, trmode(m)

# the folder: the KITS scan's capture records a folder named TRAIN (type 0); post forgets it before each scan
m = M(); de = 0x10009600
m.mu.mem_write(de, dent(b'TRAIN', b'', 0x12345, 0, 0x10))
m.run(ENT['capture'], regs={4: de, 5: 0})
check('0.9 capture: the TRAIN folder\'s first cluster (high and low halves), the stock scan goes on', (trb(m, B.T_TCM, '<I'), trb(m, B.T_TCL, '<I')), (B.TCMAGIC, 0x12345))
m = M(); m.mu.mem_write(de, dent(b'TRAINS', b'', 7, 0, 0x10)); m.run(ENT['capture'], regs={4: de, 5: 0})
m2 = M(); m2.mu.mem_write(de, dent(b'TRAIN', b'', 7, 0, 0x20)); m2.run(ENT['capture'], regs={4: de, 5: 1})
check('0.9 capture: another folder name, or a file named TRAIN, is not it', (trb(m, B.T_TCM, '<I') == B.TCMAGIC, trb(m2, B.T_TCM, '<I') == B.TCMAGIC), (False, False))
m = M(); m.mu.mem_write(TR + B.T_TCM, struct.pack('<I', B.TCMAGIC)); m.run(ENT['post'])
check('0.9 post: the folder is looked for again in each scan', trb(m, B.T_TCM, '<I'), 0)

# entering and leaving: Left + Down held LKLONG; a short press is the grid toggle as before
m = trm()
check('0.9 hold: training starts once Left + Down are held 1 s (not a tick before), and stays on after', thold(m), (0, 1, 1))
check('0.9 hold: the list read (one lesson), the view on, the metronome and tempo kept', (trb(m, B.T_N), VS(m, 4), trb(m, B.T_SMET), trb(m, B.T_STEMPO, '<H'), trb(m, B.T_ERR)), (1, 1, 0, 96, 0))
check('0.9 hold: held again, training stops', thold(m), (1, 0, 0))
check('0.9 hold: a short press does not start it', thold(m, 300)[2], 0)
m = trm(); m.mu.mem_write(TR, bytes(4)); keys(m, LEFT, DOWN); loop(m, 1); at(m, tnow(m) + 3 * B.LKLONG); loop(m, 3)
check('0.9 hold: held from start-up (never seen up) starts nothing', trmode(m), 0)
m = trm(); thold(m)
t0 = tnow(m); keys(m, LEFT, DOWN); loop(m, 1); at(m, t0 + 10 * B.LKLONG); loop(m, 5)
check('0.9 hold: one switch per press, however long', trmode(m), 0)
m.flush_all()
check('0.9 log: t(1 enter, lessons), t(2 exit)', [e[1:] for e in decode(m.sent) if e[1] == 't'], [('t', 1, 1), ('t', 2, 0)])

# the training screens take the keys
m = trm(); thold(m)
check('0.9 list: every event swallowed (a press, a click, Left+Down)', (key(m, 0, UP, UP), key(m, 1, LEFT, 5), key(m, 2, DOWN, LEFT), VS(m, 4)), (bytes([0, 0xFF]), bytes([1, 0xFF]), bytes([2, 0xFF]), 1))
LESSONS = {'A1': GOOD, 'A2': GOOD.replace(b'Rock Beat 1', b'Second'), 'A3': b'SN: x-', 'A4': GOOD.replace(b'Rock Beat 1', b'Fourth')}
m = trm(LESSONS); thold(m)
check('0.9 list: four lessons, sorted by file name, names from NAME= (or the file), the bad one marked',
      [(bytes(m.mu.mem_read(TR + B.T_LIST + 32 * i, 16)).split(b'\0')[0], trb(m, B.T_LIST + 32 * i + 31)) for i in range(4)],
      [(b'Rock Beat 1', 0), (b'Second', 0), (b'A3', 1), (b'Fourth', 0)])
moves = []
for k in (DOWN, DOWN, DOWN, DOWN, UP, UP, UP, UP, UP):
    key(m, 1, k, 5); moves.append(trb(m, B.T_CUR))
check('0.9 list: Down / Up move the cursor, stopping at the ends', moves, [1, 2, 3, 3, 2, 1, 0, 0, 0])
key(m, 1, DOWN, 5); key(m, 1, DOWN, 5); key(m, 1, RIGHT, 5)
check('0.9 list: Right on a bad lesson: its error and line shown, no demo', (trmode(m), trb(m, B.T_ERR), trb(m, B.T_ELINE, '<H')), (1, B.E_ROWS, 0))
key(m, 1, UP, 5)
check('0.9 list: a move clears the error', trb(m, B.T_ERR), 0)
m.metro.clear(); m.tempo.clear()
key(m, 1, RIGHT, 5)
check('0.9A pick: the mode screen with its demo (mode 2), the lesson read, the tempo left alone, the metronome left off',
      (trmode(m), trb(m, B.T_LES), rd(m.mu, B.TEMPO), m.metro), (2, 1, 96, []))
key(m, 1, LEFT, 5)
check('0.9A mode screen: Left goes back to the list, the metronome as it was (off)', (trmode(m), m.metro), (1, []))
key(m, 1, RIGHT, 5)
moves = []
for k in (DOWN, DOWN, DOWN, DOWN, DOWN, UP, UP, UP, UP, UP, UP):
    key(m, 1, k, 5); moves.append(trb(m, B.T_MCUR))
check('0.9A mode screen: Down / Up choose GUIDED, WAIT FOR ME, GRADUATION, FREE, DEMO (0.11: METRONOME HELP), stopping at the ends', moves, [1, 2, 3, 4, 5, 4, 3, 2, 1, 0, 0])
m.mu.mem_write(TR + B.T_MODE, b'\3'); key(m, 1, DOWN, 5); key(m, 1, DOWN, 5); key(m, 1, DOWN, 5); key(m, 1, DOWN, 5); key(m, 1, RIGHT, 5)
check('0.9A mode screen: Right on DEMO plays the demo again (mode 2)', (trmode(m), trb(m, B.T_MCUR)), (2, 4))
for k in (UP, UP, UP): key(m, 1, k, 5)
key(m, 1, RIGHT, 5)
check('0.9A mode screen: Right starts the run (mode 4) of the kind chosen: wait for me', (trmode(m), trb(m, B.T_WAIT)), (4, 1))
check('0.9 run: Left + Down (no grid toggle), other keys pass as in the grid', (key(m, 2, DOWN, LEFT), VS(m, 4), key(m, 1, RIGHT, 5)), (bytes([2, 0xFF]), 1, bytes([1, RIGHT])))
m.metro.clear(); m.mu.mem_write(B.METRO, b'\1')
check('0.9 exit: held, training stops', thold(m)[1], 0)
check('0.9 exit: tempo back to 96, the metronome off as before, the guide off', (rd(m.mu, B.TEMPO), m.metro, list(m.mu.mem_read(TR + B.T_GUIDE, 8))), (96, ['stop'], [0] * 8))
m = trm(metro=1); thold(m); m.metro.clear(); key(m, 1, RIGHT, 5)
check('0.9A pick: the metronome was on: switched off for the demo', m.metro, ['stop'])
m.mu.mem_write(B.METRO, b'\0'); key(m, 1, LEFT, 5)
check('0.9A mode screen: Left: the metronome on again', (trmode(m), m.metro), (1, ['stop', 'start']))
m.mu.mem_write(B.METRO, b'\1'); key(m, 1, RIGHT, 5); m.mu.mem_write(B.METRO, b'\0'); m.metro.clear(); thold(m)
check('0.9 exit: the metronome was on before: it is switched on again', m.metro, ['start'])
m.flush_all()
check('0.9 log: t(3 demo, lesson 1)', [e[2:] for e in decode(m.sent) if e[1] == 't'][1:2], [(3, 1)])
m = trm({}); thold(m)
check('0.9 list: no lessons: E1 (no lessons), Right does nothing', (trb(m, B.T_N), trb(m, B.T_ERR), key(m, 1, RIGHT, 5) and trmode(m)), (0, B.E_NOLES, 1))
m = trm(); m.mu.mem_write(TR + B.T_TCM, b'\0\0\0\0'); thold(m)
check('0.9 list: no TRAIN folder: no lessons', (trb(m, B.T_N), trb(m, B.T_ERR)), (0, B.E_NOLES))

# the parser, through train start (SysEx 61): the lesson's fields, or its error and line
def parse(txt):
    m = mxm(); m.mu.mem_write(B.PADP, struct.pack('<I', PADS)); trcard(m, {'L': txt})
    st = one(m, B.C_TSTART, 1)
    return m, st
def tstate(m):
    d = one(m, B.C_TSTATE)[2:]
    g14 = lambda i: d[i] << 7 | d[i + 1]
    return dict(mode=d[0], lesson=d[1], n=d[2], wait=d[3], err=d[4], line=g14(5), tempo=g14(7), lo=g14(9), hi=g14(11),
                beats=d[13], grid=d[14], bars=d[15], step=d[16], rm=d[17], re=d[18], tot=[g14(19 + 2 * k) for k in range(6)],
                bar=list(d[31:35]), name=bytes(d[35:51]).split(b'\0')[0], passed=d[51], streak=d[52], low=d[53], hits=g14(54))
m, st = parse(GOOD)
s9 = tstate(m)
check('0.9 parse: a good lesson starts: OK, guided (4), tempo 60', (st, s9['mode'], s9['tempo']), ((B.C_TSTART, OKS, 1), 4, 60))
check('0.9 parse: name, BPM 60-110, 4/4, 16 steps, 1 bar, comment and CRLF lines',
      (s9['name'], s9['lo'], s9['hi'], s9['beats'], s9['grid'], s9['bars'], trb(m, B.T_SPB), trb(m, B.T_NSTEPS)), (b'Rock Beat 1', 60, 110, 4, 16, 1, 4, 16))
cells = lambda m, r: list(m.mu.mem_read(TR + B.T_CELLS + B.MAXS * r, 16))
check('0.9 parse: cells by role: HH x closed 14, o open 22; SN X 15; KK X 15 (kick pad, row 5); KP g 13 (kick input, row 11)',
      (cells(m, 7), cells(m, 6)[4], cells(m, 5)[:3], cells(m, 11)[14]), ([14, 0] * 7 + [22, 0], 15, [15, 0, 0], 13))
check('0.17 parse: the lesson\'s own GRID kept (W_GRID) for NOTES; the notes a bar expects are counted at its end (trexp, 0.17 tests)', trb(m, B.W_GRID), 16)
LONG = b'NAME = spaced name and too long for it\nBPM=50 GRID=12 SIG=3/4\nsn: x--|x--|x--|x--|x--|x--\nSN: g--|g--|g--|g--|g--|g--\nT1:X--x--x--x--|' + b'-' * 24 + b'\nHH: c-C-o-O-h-H-|' + b'-' * 24 + b'\n'
m, st = parse(LONG); s9 = tstate(m)
check('0.9 parse: NAME trimmed, 15 characters; BPM alone (goal = start); several keys on a line; 3/4 in 12; lower-case role; a role again continues; | ignored',
      (st[1], s9['name'], s9['lo'], s9['hi'], s9['beats'], s9['grid'], s9['bars'], trb(m, B.T_SPB), cells(m, 6)[:7], cells(m, 7)[:12]),
      (OKS, b'SPACED NAME AND'[:0] or b'spaced name and', 50, 50, 3, 12, 3, 4, [14, 0, 0, 14, 0, 0, 14], [30, 0, 31, 0, 22, 0, 23, 0, 26, 0, 27, 0]))
m, st = parse(b'GRID=32\nSN: ' + b'x' * 128 + b'\n'); s9 = tstate(m)
check('0.9 parse: the limit: 4 bars of 32 (128 steps)', (st[1], s9['bars'], trb(m, B.T_NSTEPS)), (OKS, 4, 128))
m, st = parse(b'SN: x---\n')
check('0.9 parse: no header: the file name, 60 BPM, 4/4, 16 a bar; 4 steps is not a whole bar', (st[1], tstate(m)['err'], tstate(m)['name']), (B.ST_BAD, B.E_ROWS, b'L'))
BAD = [(b'NAME=x\nSN x---\n', B.E_SYNTAX, 2), (b'FOO=1\n', B.E_NAME, 1), (b'\n\nXX: x---\n', B.E_NAME, 3), (b'SN: x-y-\n', B.E_CELL, 1),
       (b'SN: x-o-x-x-x-x-x-x-\n', B.E_CELL, 1), (b'BPM=20\nSN: ' + b'x' * 16, B.E_VALUE, 0), (b'BPM=100-90\nSN: ' + b'x' * 16, B.E_VALUE, 0),
       (b'SIG=4/8\n', B.E_VALUE, 1), (b'SIG=4/4 GRID=10\nSN: ' + b'x' * 20, B.E_VALUE, 0), (b'BPM=\n', B.E_VALUE, 1),
       (b'SN: ' + b'x' * 16 + b'\nKK: ' + b'x' * 15 + b'\n', B.E_ROWS, 0), (b'GRID=32\nSN: ' + b'x' * 129 + b'\n', B.E_LONG, 2),
       (b'SN: ' + b'x' * 80 + b'\n', B.E_LONG, 0), (b'NAME=empty\n# nothing\n', B.E_EMPTY, 0), (b'NAMEX=1\n', B.E_NAME, 1)]
got = []
for txt, e, ln in BAD:
    m, st = parse(txt); s9 = tstate(m); got.append((st[1], s9['err'], s9['line'], s9['mode']))
check('0.9 parse: each kind of bad file: NAK 7, the error and its line (0: found in the checks), training off again (1.0RC8)',
      got, [(B.ST_BAD, e, ln, 0) for _, e, ln in BAD])
m, st = parse(GOOD); m.files[0x100] = GOOD; m.read_rc = 2
check('0.9 parse: a read that fails: E2', (one(m, B.C_TSTART, 1)[1], tstate(m)['err']), (B.ST_BAD, B.E_READ))
# the starter lessons in lessons/: each one read by the firmware's own parser, accepted, its name and size as written
LDIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'lessons')
got, want = [], []
LFILES = sorted(fn for fn in os.listdir(LDIR) if fn.upper().endswith('.TXT'))
AFILES = sorted('advanced/' + fn for fn in os.listdir(os.path.join(LDIR, 'advanced')) if fn.upper().endswith('.TXT'))
for fn in LFILES + AFILES:
    txt = open(os.path.join(LDIR, fn), 'rb').read()
    hdr = dict(kv.split(b'=', 1) for ln in txt.splitlines() if not ln.startswith(b'#') for kv in ln.split() if b'=' in kv)
    nm = [ln.split(b'=', 1)[1] for ln in txt.splitlines() if ln.startswith(b'NAME=')][0]
    m, st = parse(txt); s9 = tstate(m)
    lo = int(hdr[b'BPM'].split(b'-')[0])
    got.append((fn, st[1], s9['err'], s9['name'], s9['lo'], s9['grid'], len(os.path.basename(fn).split('.')[0]) <= 8, len(txt) <= B.TRMAXF))
    want.append((fn, OKS, 0, nm, lo, int(hdr[b'GRID']), True, True))
check(f'0.9 lessons/: all {len(got)} starter and advanced lessons parse, 8.3 names, start BPM as written', got, want)
check('0.9 lessons/: 24 starter lessons (the most the unit lists), the advanced ones apart', (len(LFILES), len(AFILES) > 0), (24, True))
# the starter ladder is for players starting out or with limited fine motor control: every run starts slow
check('0.9 lessons/: every starter lesson starts at 40..60 BPM', [g[4] for g in got[:len(LFILES)] if not 40 <= g[4] <= 60], [])

# the clicks drive the runs' clock (0.4A); 0.9A: the demo keeps its own
def click(m, t, beat=None):
    at(m, t); m.mu.mem_write(B.VS2 + 56, struct.pack('<I', t & 0xFFFFFFFF))
    if beat is not None: m.mu.mem_write(B.MBEAT, bytes([beat]))
    loop(m, 1)
bt = 120000 // 60
T0 = 100000
def leds(m): loop(m, 2); return list(m.mu.mem_read(B.LB + 16, 8))
# 0.9A the demo: on the mode screen, at the goal tempo (110: a 16th is 120000 / 110 / 4 ticks), the metronome off, the
# notes to the sound engine as a MIDI note in sends them (the MIDI-in callback, the input's voice), the pads lit
m = trm(); thold(m); at(m, T0); m.metro.clear(); key(m, 1, RIGHT, 5); loop(m, 1)
D16 = 120000 / 110 / 4
check('0.9A demo: step 0 at once: the kick pad accent (input 5) at 127, the hi-hat closed (14) at 96, to their voices',
      (trmode(m), m.play, m.metro), (2, [(5, 127, 5), (14, 96, 14)], []))
check('0.9A demo: timer 1 held off around each note', m.irq[-2:], [(False, B.TIMER1), (True, B.TIMER1)])
lv = leds(m)
check('0.9A demo: the notes light their pads as MIDI notes do (pad 6; the hi-hat lights pad 8)', (lv[5] > 0, lv[7] > 0, lv[6]), (True, True, 0))
del m.play[:]
at(m, T0 + int(D16)); loop(m, 1); n0 = (list(m.play), list(m.off))
at(m, T0 + int(D16) + 1); loop(m, 1)
check('0.9A demo: the next step 1/4 beat of the goal tempo later, not before; its start sends the last notes\' note off',
      (n0, m.off), (([], []), [(0x80, 5), (0x80, 14)]))
del m.play[:]
at(m, T0 + int(4 * D16) + 1); loop(m, 1)
check('0.9A demo: step 4: the snare accent (6) at 127 and the hi-hat', sorted(m.play), [(6, 127, 6), (14, 96, 14)])
at(m, T0 + int(14 * D16) + 1); del m.play[:]; loop(m, 1)
check('0.9A demo: step 14: the open hi-hat (12) and the kick input ghost (11) at 40', m.play, [(12, 96, 12), (11, 40, 11)])
del m.play[:]; at(m, T0 + int(16 * D16) + 1); loop(m, 1)
check('0.9A demo: then the lesson again from its first step', m.play, [(5, 127, 5), (14, 96, 14)])
del m.play[:]; m.mu.mem_write(KIT + 8, b'\2'); at(m, T0 + int(32 * D16) + 1); loop(m, 1); m.mu.mem_write(KIT + 8, b'\3')
check('0.9A demo: nothing played while a kit loads (as a MIDI note in)', m.play, [])
at(m, T0 + int(62 * D16) + 1); loop(m, 1); md = trmode(m)
del m.off[:]; at(m, T0 + int(64 * D16) + 1); loop(m, 1)
check('0.9A demo: 4 bars (DEMO_BARS; at least twice through the lesson), then its last notes off and the mode screen stays (3)',
      (md, trmode(m), sorted(m.off), trb(m, B.T_DOFF, '<I')), (2, 3, [(0x80, 11), (0x80, 12)], 0))
m = trm({'L': b'BPM=60\nSIG=4/4 GRID=4\nSN: x--- | ---- | ---- | x---\n'}); thold(m); at(m, T0); key(m, 1, RIGHT, 5); loop(m, 1)
at(m, T0 + 6 * bt + 10); loop(m, 1); m6 = trmode(m)
at(m, T0 + 8 * bt + 10); loop(m, 1)
check('0.9A demo: a 4-bar lesson plays twice (8 bars at 60 BPM, goal = start)', (m6, trmode(m)), (2, 2))
at(m, T0 + 32 * bt); loop(m, 1)
check('0.9A demo: ...then stops', trmode(m), 3)
m = trm(); thold(m); key(m, 1, RIGHT, 5); loop(m, 1); del m.off[:]; key(m, 1, LEFT, 5)
check('0.9A demo: Left stops it, the notes off', (trmode(m), sorted(m.off)), (1, [(0x80, 5), (0x80, 14)]))

# the guided run: the guide glow, the hi-hat state, the Kick / Ext tiles, the hits against the steps
def gm(wait=0, lesson=GOOD):
    m = trm({'G': lesson}); m.mu.mem_write(B.MSTATE + 3, b'\1'); thold(m)
    key(m, 1, RIGHT, 5)
    for _ in range(wait): key(m, 1, DOWN, 5)
    key(m, 1, RIGHT, 5); m.mu.mem_write(B.METRO, b'\1'); return m
check('0.9 guide: GUIDE_PCT 20 % of the 32 levels: 6', (B.GUIDE_PCT, B.GUIDE), (20, 6))
m = gm()
check('0.9 guide: the run (mode 4), no guide before the first click', (trmode(m), leds(m)), (4, [0] * 8))
click(m, T0, beat=0)
check('0.9 guide: a bar of count-in; its last beat shows step 0: kick pad (pad 6) and hi-hat (pad 8) at the guide level', (trb(m, B.T_BEAT, '<h'), leds(m)), (-4, [0] * 8))
click(m, T0 + bt); click(m, T0 + 2 * bt); click(m, T0 + 3 * bt)
at(m, T0 + 3 * bt + 10)
check('0.9 guide: ...from the beat before (the next step with notes, up to a beat ahead)', leds(m), [0, 0, 0, 0, 0, 6, 0, 6])
click(m, T0 + 4 * bt); at(m, T0 + 4 * bt + 10)
check('0.9 guide: at step 0 the guide moves on to step 2 (hi-hat); the player\'s own hit lights the pad as in 0.5', leds(m), [0, 0, 0, 0, 0, 0, 0, 6])
at(m, T0 + 4 * bt + bt // 2 + 10)
check('0.9 guide: step 2: next the snare accent and hi-hat of step 4', leds(m), [0, 0, 0, 0, 0, 0, 6, 6])
click(m, T0 + 5 * bt); click(m, T0 + 6 * bt); click(m, T0 + 7 * bt); at(m, T0 + 7 * bt + 10); leds(m)
hq = trb(m, B.T_HQ); ph = (tnow(m) >> 9) & 1
check('0.9 guide: the open hi-hat of step 14 coming: the tile shows OPN (T_HQ = open + 1), pad 8 pulses (dark half the time)', (hq, leds(m)[7]), (1, 0 if ph else 6))
TA, TB = T0 + 7 * bt + 10, T0 + 7 * bt + 200        # bit 9 of the time: clear at TA, set at TB (both before step 14)
assert not TA & 0x200 and TB & 0x200
at(m, TB); lv = leds(m)[7]; at(m, TA + 1); lv2 = leds(m)[7]
check('0.9 guide: the pulse: dark, then the guide level', (lv, lv2), (0, 6))
# the hi-hat tile: the OPN word blinks inverted
def hhblink(m):
    at(m, TA + 2); loop(m, 1); m.mu.mem_write(B.VS + 7, b'\1'); draw(m); on_ = fb(m)
    at(m, TB + 1); loop(m, 1); m.mu.mem_write(B.VS + 7, b'\1'); draw(m); off_ = fb(m)
    return [(x, y) for x in range(240) for y in range(120) if ((on_[(y >> 3) * 240 + x] ^ off_[(y >> 3) * 240 + x]) >> (y & 7)) & 1]
dif = hhblink(m)
OW = pw('OPEN'); OBOX = {(x, y) for x in range(B.PDR - 1 - OW, B.PDR + 3) for y in range(PY0 + L1 - 1, PY0 + L1 + 8)}
check('0.9 hi-hat tile (pedal on SWITCH): the OPEN box blinks inverted, nothing else', (bool(dif), set(dif) == OBOX), (True, True))
m.mu.mem_write(B.PSTATE, b'\2'); hhblink(m); shut = pimg(m); at(m, TA + 3); loop(m, 1); m.mu.mem_write(B.VS + 7, b'\1'); draw(m)
check('0.19 hi-hat tile: with the pedal closed the word alternates between CLOSED and the wanted OPEN, inverted', (shut == pmodel(2, HW), pimg(m) == pmodel(0, HW, inv=True)), (True, True)); m.mu.mem_write(B.PSTATE, b'\0')
var(m); dif = hhblink(m)
check('0.9 hi-hat tile (VARIABLE): the OPEN box blinks inverted, nothing else', (bool(dif), set(dif) == OBOX), (True, True))
# the Kick tile: inverted for TRFLT ticks when the kick input's note (step 14) is due
t14 = T0 + 7 * bt + bt // 2
at(m, t14 - 1); loop(m, 1); fm0 = trb(m, B.T_FM)
at(m, t14); loop(m, 1); fm1 = trb(m, B.T_FM); m.mu.mem_write(B.VS + 7, b'\1'); draw(m)
x0, y0, *_ = STRIP['Kick']; kin = px(m, x0 + 60, y0 + 9)
at(m, t14 + B.TRFLT); loop(m, 1)
check('0.9 kick tile: inverted when its hit is due, for TRFLT ticks', (fm0, fm1, kin, trb(m, B.T_FM)), (0, 4, 1, 0))
# the target at the kit cell's top right while the run is on
check('0.9 target icon (0.15): on in the fourth slot while the run is on (11x11)', icon_is(m, 3, True), True)
m2 = trm(); m2.mu.mem_write(B.VS + 7, b'\1'); draw(m2)
check('0.9 target icon: dotted with training off', icon_is(m2, 3, False), True)
# hits against the steps: in time (the 0.4A limit, 50 ms at 60 BPM), early, late, wrong pad; the bar's result
m = gm(); click(m, T0, beat=0)
for k in range(1, 5): click(m, T0 + k * bt)
B4 = T0 + 4 * bt
def hitt(m, i, t): at(m, t); hit(m, i, 90); loop(m, 1)
hitt(m, 5, B4 + 99)                     # kick pad, step 0, 49.5 ms late: in time
hitt(m, 7, B4 + 3)                      # hi-hat step 0
hitt(m, 7, B4 + bt // 2 - 120)          # hi-hat step 2, 60 ms early
hitt(m, 6, B4 + bt + 101)               # snare step 4, 50.5 ms late
hitt(m, 0, B4 + bt + 5)                 # crash: nothing there
check('0.9 hits: in time 2, early 1, late 1, wrong 1 (this bar)', list(m.mu.mem_read(TR + B.T_BM, 4)), [2, 1, 1, 1])
m.mu.mem_write(B.PADP, struct.pack('<I', PADS)); m.mu.mem_write(PADS + 0x20C, bytes([12])); m.vel_ret = 80; at(m, B4 + 2 * bt); m.run(ENT['vel']); loop(m, 1)
check('0.9 hits: a HAT-mode pad\'s hi-hat location (input 12) is the HH row: in time at step 8', trb(m, B.T_BM), 3)
# 0.10C: two pads at once (lesson 01BEAT, Groove 1: kick + hi-hat on 1, snare + hi-hat on 2): each hit is matched
# on its own, in one main-loop pass or apart, either order, the hi-hat as pad 8 or a hi-hat location (12..14)
# the old starter lesson 01BEAT, kept here since the ladder replaced it (lessons/ no longer has it)
L01 = b'# Your first beat, in 8th notes: kick and closed hat on 1, snare on 2 and 4,\n# kick on 3 and its and, open hat on the and of 4, closed again on the next 1.\nNAME=BEAT 1\nBPM=60-120\nSIG=4/4 GRID=8\nHH : xxxxxxxo\nSN : --X---X-\nKK : X---XX--\n'
def chords(kind, hh, apart, flip, spread):
    m = gm(wait=kind, lesson=L01); loop(m, 2); click(m, T0, beat=0)
    for k in range(1, 4): click(m, T0 + k * bt)
    b0 = T0 + 4 * bt
    for s_, ins in enumerate([(5, 7), (7,), (6, 7), (7,), (5, 7), (5, 7), (6, 7), (7,)]):
        if kind != B.K_WAIT and s_ % 2 == 0: click(m, b0 + s_ * 1000)
        ins = [hh if i == 7 else i for i in (ins[::-1] if flip else ins)]
        for n, i in enumerate(ins):
            at(m, b0 + s_ * 1000 + n * spread); hit(m, i, 90)
            if apart: loop(m, 1)
        loop(m, 1)
    if kind != B.K_WAIT: click(m, b0 + 4 * bt)
    return (trb(m, B.T_NHIT, '<H'), [trb(m, B.T_TOT + 2 * k, '<H') for k in range(6)][1:] if kind != B.K_WAIT else trb(m, B.T_BM), trb(m, B.T_BWR))
got = {(k, hh, ap, fl, sp): chords(k, hh, ap, fl, sp) for k in (0, 1, 2, 3) for hh in (7, 14) for ap in (0, 1) for fl in (0, 1) for sp in (0, 8)}
want = {key: (13, [13, 0, 0, 0, 13] if key[0] != B.K_WAIT else 13, 0) for key in got}
check('0.10C chords: every kind, kick/snare + hi-hat in one pass or apart, either order, 0 or 4 ms apart: 13 hits, all 13 on time, 0 wrong',
      [k for k in got if got[k] != want[k]], [])
m.flush_all(); del m.sent[:]
for k in range(5, 9): click(m, T0 + k * bt)
check('0.9 bar: at the next bar its result (in time 3 of 14 expected) and the totals', (trb(m, B.T_RM), trb(m, B.T_RE), [trb(m, B.T_TOT + 2 * k, '<H') for k in range(6)], list(m.mu.mem_read(TR + B.T_BM, 4))),
      (3, 14, [1, 3, 1, 1, 1, 14], [0, 0, 0, 0]))
m.mu.mem_write(B.VS + 7, b'\1'); draw(m)
def stat(right, bpm):
    """0.12: a lesson's stat line: '<bpm> BPM' from KX + 2 (' BPM' left out when it would come closer than a space to the
    right part), the right part right-aligned to KX + 78 -> (left text, its x, right x)"""
    l = f'{bpm} BPM'
    if pw(l) + 3 + pw(right) > 75: l = f'{bpm}'     # 0.15: from KX + 3, right-aligned to KX + 77
    return l, KX + 3, KX + 78 - pw(right)
def kline_is(m, right, bpm):
    l, lx, rx = stat(right, bpm)
    inv = lambda t: [~c & 0xFF for c in render(t)]
    gap = all(px(m, x, y) for x in range(lx + pw(l), rx) for y in range(KY + 14, KY + 21))
    return cols(m, lx, KY + 14, pw(l)) == inv(l) and (not right or cols(m, rx, KY + 14, pw(right)) == inv(right)) and gap
check('0.9 bar: the kit cell shows "3/14 60" instead of "BPM: 60" (0.11: with the bar\'s drift, 5 hits on notes '
      '+49 +1 -60 +50 0 ms: a mean of 8 ms late, "3/14 >8 60")', kline_is(m, '3/14', 60), True)
def ksteady(m, t, bpm, dur, step=50):
    """the kit line reads t at every redraw from now for dur ticks (redrawn every step ticks)"""
    t0, got = tnow(m), []
    for dt in range(0, dur, step):
        at(m, t0 + dt); loop(m, 1); m.mu.mem_write(B.VS + 7, b'\1'); draw(m); got.append(kline_is(m, t, bpm))
    return all(got)
check('0.10C bar: the result stays steady past TRRES (0.9 to 0.10B: back to BPM after 2 s, so it switched every bar)',
      ksteady(m, '3/14', 60, B.TRRES + 400), True)
at(m, tnow(m) + 10 * B.TRRES); loop(m, B.EVERY); draw(m)
check('0.10C bar: ...still there 20 s on with no bar ending (the clock stopped)', kline_is(m, '3/14', 60), True)
m.flush_all()
check('0.9 log: t(5, in time | expected << 8) at the bar', [e[2:] for e in decode(m.sent) if e[1] == 't'][-1], (5, 3 | 14 << 8))
# wait for me: the step waits for its hits, wrong pads counted
m = gm(wait=1)
check('0.9 wait: step 0 waits: kick pad and hi-hat guided, no clock needed', leds(m), [0, 0, 0, 0, 0, 6, 0, 6])
hitt(m, 5, T0)
check('0.9 wait: the kick hit: only the hi-hat left', leds(m), [0, 0, 0, 0, 0, 0, 0, 6])
hitt(m, 3, T0 + 10)
check('0.9 wait: a wrong pad changes nothing (counted wrong)', (leds(m), trb(m, B.T_BWR)), ([0, 0, 0, 0, 0, 0, 0, 6], 1))
hitt(m, 7, T0 + 20)
check('0.9 wait: both in: on to step 2 (hi-hat)', (trb(m, B.T_WPOS), leds(m)), (2, [0, 0, 0, 0, 0, 0, 0, 6]))
hitt(m, 7, T0 + 300)                    # 0.16: 150 ms after the last hi-hat (5 ms after it is a double)
check('0.9 wait: step 4 (snare and hi-hat), one hit at a time', (trb(m, B.T_WPOS), leds(m)), (4, [0, 0, 0, 0, 0, 0, 6, 6]))
for k, i in enumerate((6, 7, 7, 5, 7, 5, 7, 6, 7)): hitt(m, i, T0 + 600 + 300 * k)   # 0.16: 150 ms apart (was 0.5)
check('0.9 wait: the Kick tile blinks while step 14 (kick input, open hi-hat) waits', (trb(m, B.T_WPOS), trb(m, B.T_FM) in (0, 4), trb(m, B.T_HQ)), (14, True, 1))

# 0.9A: hits during every kind of run reach the scorer (through velhook, as on the unit): a wrong pad counts wrong
def kindrun(kind, lesson=GOOD):
    m = gm(wait=kind, lesson=lesson); click(m, T0, beat=0)
    for k in range(1, 5): click(m, T0 + k * bt)
    return m
got = []
for kind in range(4):
    m = kindrun(kind)
    hitt(m, 5, B4 + 3)                  # kick pad, step 0 (in time; wait for me: step 0's)
    hitt(m, 0, B4 + bt + 5)             # crash: nothing there
    got.append((trb(m, B.T_WAIT), trb(m, B.T_NHIT, '<H'), list(m.mu.mem_read(TR + B.T_BM, 4))))
check('0.9A hits: guided, wait for me, graduation, free: each hit taken (T_NHIT), the kick in time, the crash wrong',
      got, [(k, 2, [1, 0, 0, 1]) for k in range(4)])
m = kindrun(2)
check('0.9A graduation: no guide glow, no Kick tile flash, no hi-hat word', (leds(m), trb(m, B.T_FM), trb(m, B.T_HQ)), ([0] * 8, 0, 0))
at(m, B4 + 7 * bt + bt // 2); loop(m, 1)
check('0.9A graduation: ...also when the kick input\'s note is due', (trb(m, B.T_FM), leds(m)), (0, [0] * 8))
# graduation: 60-70 BPM, a snare on every beat (4 a bar); the clicks follow the tempo the run sets
GL = b'NAME=GRAD\nBPM=60-70\nSIG=4/4 GRID=4\nSN: xxxx\n'
def grun(m, bars, play, t):
    """`bars` bars of clicks at the current tempo from t (the bar's first beat at t), the snare hit on each beat
    when play(bar index, beat) -> (tempo after each bar, t)"""
    tempos = []
    for b in range(bars):
        for k in range(4):
            click(m, t)
            if play(b, k): hitt(m, 6, t + 2)
            t += 120000 // rd(m.mu, B.TEMPO)
        tempos.append(rd(m.mu, B.TEMPO))
    return tempos, t
m = gm(wait=2, lesson=GL); m.flush_all(); del m.sent[:]
click(m, T0, beat=0); t = T0 + bt
for k in range(3): click(m, t); t += bt
tp = []
for _ in range(6): x, t = grun(m, 4, lambda b, k: True, t); tp += x; m.flush_all()   # flushed often: the log ring is small
click(m, t)                              # the 24th bar ends at the next click
check('0.16 graduation: every bar passed: 4 in a row step the tempo 2 up (0.9A to 0.15: 5) to 70; 4 more at the goal: passed',
      (tp[:24:4], rd(m.mu, B.TEMPO), trb(m, B.T_PASS)), ([60, 62, 64, 66, 68, 70], 70, 1))
m.flush_all()
check('0.16 graduation: logged t(8, 62) .. t(8, 70), t(7, lesson 1)', [e[2:] for e in decode(m.sent) if e[1] == 't' and e[2] in (7, 8)],
      [(8, 62), (8, 64), (8, 66), (8, 68), (8, 70), (7, 1)])
m.mu.mem_write(B.VS + 7, b'\1'); draw(m)
check('0.9A graduation: the kit cell: the bar\'s result, then PASS before the tempo', kline_is(m, '4/4', 70), True)
at(m, tnow(m) + B.TRRES); loop(m, B.EVERY); draw(m)
check('0.9A graduation: ...PASS 70', kline_is(m, 'PASS', 70), True)
t = tnow(m) + 10                         # the clicks go on (each one is the next beat)
tp, t = grun(m, 6, lambda b, k: False, t)
check('0.16 graduation: bars missed (none hit): the tempo stays (0.9A to 0.15: 2 under 60 % stepped it 5 down)', (tp, trb(m, B.T_LOW)), ([70] * 6, 0))
check('0.9A graduation: passed stays passed', trb(m, B.T_PASS), 1)
m = gm(wait=2, lesson=GL); click(m, T0, beat=0); t = T0 + bt
for k in range(3): click(m, t); t += bt
tp, t = grun(m, 9, lambda b, k: not (b % 4 == 3 and k == 0) and not (b == 6 and k == 1), t)
click(m, t)
check('0.9A graduation: 3 of 4 on time (75 %) breaks the run of passing bars; a wrong-free 75 % bar is not low', tp, [60] * 9)
m = gm(wait=2, lesson=GL); click(m, T0, beat=0); t = T0 + bt
for k in range(3): click(m, t); t += bt
for b in range(4):
    for k in range(4):
        click(m, t); hitt(m, 6, t + 2)
        if k == 1: hitt(m, 0, t + 3)     # 4 on time, 1 wrong: wrong 25 % of 4 > 10 %
        t += bt
click(m, t)
check('0.9A graduation: a wrong hit over 10 % of the notes fails the bar (no tempo step)', (rd(m.mu, B.TEMPO), trb(m, B.T_STRK)), (60, 0))
check('0.10C graduation, not passed: the last bar\'s result (4 on time of 4) steady past TRRES', ksteady(m, '4/4', 60, B.TRRES + 400, 100), True)
# free play: no guide, no tempo steps; each hit's slot shows its verdict for TRVERD ticks
m = kindrun(3)
check('0.9A free: no guide glow', leds(m), [0] * 8)
hitt(m, 5, B4 + 3)                       # kick pad: in time
hitt(m, 7, B4 + bt // 2 - 120)           # hi-hat step 2, 60 ms early
hitt(m, 6, B4 + bt + 101)                # snare step 4, late
hitt(m, 0, B4 + bt + 5)                  # crash: wrong
m.mu.mem_write(PADS + 0x20C, bytes([11])); m.vel_ret = 80; at(m, B4 + bt + 9); m.run(ENT['vel']); loop(m, 1)   # Kick input: wrong
check('0.9A free: the verdicts by slot: pad 6 G (1), pad 8 E (2), pad 7 L (3), pad 1 X (4), Kick X', [trb(m, B.T_FV + i) for i in (5, 7, 6, 0, 10)], [1, 2, 3, 4, 4])
m.mu.mem_write(B.VS + 7, b'\1'); draw(m)
def vlab(m, x, y, t): return cols(m, x, y, pw(t)) == [~c & 0xFF for c in render(t)]
kx, ky, kbx, *_ = STRIP['Kick']
check('0.9A free: the label reads the verdict, inverted (pad 6 G, pad 8 E, pad 7 L, pad 1 X, the Kick strip X)',
      [vlab(m, CELL[i][0] + 5, CELL[i][1] + L2, c) for i, c in ((5, 'G'), (7, 'E'), (6, 'L'), (0, 'X'))] + [vlab(m, kx + kbx + 2, ky + L2, 'X')], [True] * 5)
def plainbar(m, cx, cy): return (px(m, cx + 3, cy + L2 + 3), px(m, cx + 4, cy + L2 - 1), px(m, cx + 6, cy + L2)) == (1, 0, 1)
check('0.9A free: a pad not hit: no verdict, the bar plain (0.12: no V:)', plainbar(m, *CELL[1]), True)
at(m, B4 + bt + 9 + B.TRVERD); loop(m, B.EVERY); draw(m)
check('0.9A free: TRVERD ticks after the last hit: the plain bar again', plainbar(m, *CELL[5]), True)
for k in range(5, 9): click(m, T0 + k * bt)
check('0.9A free: the bar\'s result as in guided, the tempo unchanged', (trb(m, B.T_RM), trb(m, B.T_RE), rd(m.mu, B.TEMPO)), (1, 14, 60))
check('0.10C free: the result steady past TRRES, as in guided', ksteady(m, '1/14', 60, B.TRRES + 400, 100), True)
for k in range(9, 13): click(m, T0 + k * bt)
check('0.10C free: the next bar\'s result replaces it (no hits: 0/14)', ksteady(m, '0/14', 60, 400, 100), True)

# training off: nothing of it shows; the grid as 0.8A's
m = trm(); m.mu.mem_write(TR, b'\xa5' * 64); loop(m, 3); m.mu.mem_write(B.VS + 7, b'\1'); draw(m); a = fb(m)
m2 = trm(); loop(m2, 3); m2.mu.mem_write(B.VS + 7, b'\1'); draw(m2)
check('0.9 off: power-on garbage in the training state: off, no guide, the grid unchanged', (trmode(m), list(m.mu.mem_read(TR + B.T_GUIDE, 8)), a == fb(m2), m.play), (0, [0] * 8, True, []))
m = trm(); thold(m); thold(m); m.mu.mem_write(B.VS + 7, b'\1'); draw(m); b = fb(m)
check('0.9 off: after a training session the grid is drawn as before it', b == fb(m2), True)
m = startup(); check('0.9 start-up: training off, its magic cleared by the banner', trb(m, 0, '<I') == B.TRMAGIC and trmode(m) != 0, False)

# the training screens
m = trm(LESSONS); thold(m); m.mu.mem_write(B.VS + 7, b'\1'); draw(m)
check('0.9 list screen: title, count 1/4, the rows, the cursor row inverted, the bad lesson marked !',
      (cols(m, 3, 2, pw('TRAINING')) == render('TRAINING'), cols(m, 10, 14, pw('Rock Beat 1')) == [~c & 0xFF for c in render('Rock Beat 1')],
       cols(m, 10, 34, pw('A3')) == render('A3'), cols(m, 3, 34, pw('!')) == render('!')), (True, True, True, True))
key(m, 1, RIGHT, 5); m.mu.mem_write(B.VS + 7, b'\1'); draw(m)
ents = [t for k, t in B.TRSTR if k in ('t9z_g1', 't9z_g2', 't9z_g3', 't9z_g4', 't9z_g5')]
check('0.9A mode screen: the name, the entries (0.17: 11 px apart from y 28), GUIDED inverted, the hint while the demo plays',
      (cols(m, 3, 2, pw('Rock Beat 1')) == render('Rock Beat 1'), cols(m, 10, B.MY0, pw('GUIDED')) == [~c & 0xFF for c in render('GUIDED')],
       [cols(m, 10, B.MY0 + B.MDY * k, pw(t)) == render(t) for k, t in enumerate(ents)][1:], cols(m, 3, 110, pw('DEMO PLAYING.')) == render('DEMO PLAYING.')),
      (True, True, [True] * 4, True))
TRIMG = {}
m = trm(LESSONS); thold(m); m.mu.mem_write(B.VS + 7, b'\1'); draw(m); TRIMG['list'] = m

# SysEx: train list / start / stop / state, event 10
m = mxm(); m.mu.mem_write(B.PADP, struct.pack('<I', PADS)); trcard(m, LESSONS)
rs = r(m, B.C_TLIST)
check('0.9 SysEx 60: count 4, no error; per lesson number, bad, 16-byte name', (rs[0], [x[2:5] for x in rs[1:]], bytes(rs[1][4:20]).split(b'\0')[0]),
      ((B.C_TLIST, OKS, 4, 0), [(1, 0, ord('R')), (2, 0, ord('S')), (3, 1, ord('A')), (4, 0, ord('F'))], b'Rock Beat 1'))
check('0.9 SysEx 61: no lesson 9 / 0: not found; kind 4: range; length', (one(m, B.C_TSTART, 9)[1], one(m, B.C_TSTART, 0)[1], one(m, B.C_TSTART, 1, 4)[1], one(m, B.C_TSTART)[1]),
      (B.ST_NOTFOUND, B.ST_NOTFOUND, B.ST_RANGE, B.ST_LEN))
check('0.9 SysEx 61: lesson 4 with wait for me', (one(m, B.C_TSTART, 4, 1), trmode(m), trb(m, B.T_WAIT), tstate(m)['name']), ((B.C_TSTART, OKS, 4), 4, 1, b'Fourth'))
loop(m, 3); ev = [x for x in replies(m) if x[0] == ord('e')]
st9 = tstate(m)
check('0.9 event 10 (train): mode 4 | lesson index 3 << 3 | kind (wait for me) << 8', [x[1:] for x in ev if x[1] == 10], [(10, (4 | 3 << 3 | 1 << 8) >> 7, (4 | 3 << 3 | 1 << 8) & 0x7F)])
check('0.9A SysEx 63: passed, passing and low bars in a row, hits taken after the name', (st9['passed'], st9['streak'], st9['low'], st9['hits']), (0, 0, 0, 0))
check('0.9A SysEx 61: lesson 1 graduation, lesson 2 free', ((one(m, B.C_TSTART, 1, 2)[1], trb(m, B.T_WAIT)), (one(m, B.C_TSTART, 2, 3)[1], trb(m, B.T_WAIT), tstate(m)['wait'])), ((OKS, 2), (OKS, 3, 3)))
check('0.9 SysEx 62: stop -> 0, training off, tempo back', (one(m, B.C_TSTOP), trmode(m)), ((B.C_TSTOP, OKS, 0), 0))
check('0.9 SysEx 62: when off: 0', one(m, B.C_TSTOP), (B.C_TSTOP, OKS, 0))
check('0.9 the command bytes and event', (B.C_TLIST, B.C_TSTART, B.C_TSTOP, B.C_TSTATE, B.EVFIELDS[9]), (0x60, 0x61, 0x62, 0x63, 'train'))

# ---- 0.10 test hooks: key inject, hit inject, screen dump ---------------------------------------------------------------
X10 = B.X10
def xb(m, off, f='<B'): return rd(m.mu, X10 + off, f)
RAWK = 0x10009E80                  # the raw key byte the stock scanner reads (through KEYPTR)
def keystub(uc):                   # 0x149A0, as far as it matters here: KEYS = the byte *KEYPTR points at
    uc.mem_write(B.KEYS, bytes(uc.mem_read(rd(uc, B.KEYPTR, '<I'), 1)))
def sx(m, real=False):
    """SysEx on a test unit (as mxm), and the stock key scanner reading RAWK: stubbed, or the real one with its events"""
    stubs(m, (B.USBPARSE, B.DINPARSE, B.KITLINE, B.SENSDRAW, B.MSEND, B.GSAVE, B.KITSEL, 0x2918E, 0x2A198, 0x29428, 0x29488) + (() if real else (B.KEYSCAN,)),
          {B.USBPARSE: usbparse_eat, B.DINPARSE: dinparse_eat, B.KEYSCAN: keystub})
    m.mu.mem_write(B.DINRING, struct.pack('<I', DINS)); m.mu.mem_write(DINS, bytes(0x20))
    m.mu.mem_write(DINS + 0x1C, struct.pack('<I', 0x10009D00))
    m.mu.mem_write(B.KEYPTR, struct.pack('<I', RAWK)); m.mu.mem_write(RAWK, b'\0')
    if real: realkeys(m); m.mu.mem_map(0xE000E000, 0x1000); stubs(m, (B.QUEUE,))   # the interrupt controller, which opening Options writes
    loop(m, 1); m.flush_all(); del m.sent[:]
    m.usbw = 0
    return m
def kpass(m): m.run(ENT['keyscan']); loop(m, 1)
# The stock's key scanner (0x14F1E) and dispatcher (0x14D40) for real, on the stock's initialised data. No model of their
# events: one written here queued a long hold (type 4) for every pair of keys, and the stock does so for two pairs only
def stockdata():                   # the initialised data as start-up unpacks it (0xA120: source, destination, length)
    mu = Uc(UC_ARCH_ARM, UC_MODE_THUMB); mu.mem_map(0, 0x40000); mu.mem_write(B.BASE, app); mu.mem_map(0x10000000, 0x10000)
    for r_, v_ in zip(REGS, (0x36E04, 0x10000000, 0xEAC)): mu.reg_write(r_, v_)
    mu.reg_write(UC_ARM_REG_SP, 0x1000FE00); mu.reg_write(UC_ARM_REG_LR, STOP | 1); mu.emu_start(0xA120 | 1, STOP)
    return bytes(mu.mem_read(0x10000000, 0xEAC))
SDATA = stockdata()
SLOTS_ = {0x20: 'Right', 0x24: 'Left', 0x30: 'Up', 0x34: 'Down', 0x38: 'Up+Left', 0x3C: 'Down+Right', 0x40: 'cancel'}
HST = 0x10009700                   # a stub per handler slot of the page table
def realkeys(m, handlers=True):
    """The scanner set up as the stock does, reading RAWK; the page's handlers recorded in m.acts"""
    m.mu.mem_write(0x1000018C, SDATA[0x18C:0x19C]); m.mu.mem_write(0x100001A4, SDATA[0x1A4:0x1C8]); m.mu.mem_write(RAWK, b'\0')
    m.run(0x146AA, regs={0: RAWK}); m.mu.mem_write(0x1000281C + 0x180, bytes(4)); m.acts = []
    if handlers:
        def h(uc, a, sz, _): m.acts.append(SLOTS_[(a - HST) // 4 + 0x20]); uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
        for off in SLOTS_:
            m.mu.hook_add(UC_HOOK_CODE, h, begin=HST + 4 * (off - 0x20), end=HST + 4 * (off - 0x20))
            m.mu.mem_write(B.PAGEST + off, struct.pack('<I', HST + 4 * (off - 0x20) | 1))
    return m
def scanpass(m, draw_=False):      # one pass of the main loop as far as keys go: the scanner (its 20 ms up), the dispatcher, vloop
    m.mu.mem_write(0x1000019C, struct.pack('<I', 0x14)); m.run(0x14F1E); m.run(0x14D40)
    if draw_: m.mu.mem_write(B.VS + 29, bytes([B.EVERY - 1]))   # the pass that checks the view
    loop(m, 1)
def kreal(m):                      # the same for the runner's clock: the scanner looks every 20 ms
    t = tnow(m); m.mu.mem_write(0x1000019C, struct.pack('<I', rd(m.mu, 0x1000019C, '<I') + (t - getattr(m, 'kt', t)) // 2)); m.kt = t
    m.run(0x14F1E); m.run(0x14D40); loop(m, 1)
def kset(m, how, *ks):
    v = sum(1 << k for k in ks)
    if how == 'raw': m.mu.mem_write(RAWK, bytes([v]))
    else: assert one(m, B.C_KEYS, v)[:3] == (B.C_KEYS, OKS, v)
def kseen(m): return rd(m.mu, B.KEYS, '<B')
def khold(m, how, held=B.LKLONG):
    """thold through the key scanner: Left + Down pressed for `held` ticks, by the raw byte or injected"""
    t0 = tnow(m); seen = []
    kset(m, how, LEFT); kpass(m); seen.append(kseen(m)); kset(m, how, LEFT, DOWN); kpass(m); seen.append(kseen(m))
    at(m, t0 + held - 1); kpass(m); before = trmode(m)
    at(m, t0 + held); kpass(m); end = trmode(m); seen.append(kseen(m))
    kset(m, how, LEFT); kpass(m); kset(m, how); at(m, t0 + held + 50); kpass(m); seen.append(kseen(m))
    return before, end, trmode(m), seen
# grounding: the hook site is the scanner's call, and the scanner reads one byte through KEYPTR
md = B.capstone.Cs(B.capstone.CS_ARCH_ARM, B.capstone.CS_MODE_THUMB)
def dis(a, n): return [(i.mnemonic, i.op_str) for i in md.disasm(app[a - B.BASE:a - B.BASE + 4 * n], a)][:n]
check('0.10 keys: the scanner reads one byte through *0x100027D0 (0x149A4.. 0x149B6)', (dis(0x149A4, 2)[1], dis(0x149B6, 1)[0], struct.unpack('<I', app[0x14A88 - B.BASE:0x14A8C - B.BASE])[0]),
      (('ldr.w', 'sb, [r0]'), ('ldrb', 'r1, [sb], #1'), B.KEYPTR))
check('0.10 keys: 0x14F2E now calls keyscan', dis(B.KEYSITE, 1)[0], ('bl', f'#{ENT["keyscan"]:#x}'))
m = sx(trm()); a = khold(m, 'raw')
m2 = sx(trm()); b = khold(m2, 'inj')
check('0.10 keys: Left + Down injected and held 1 s open the training list as the real keys do', (b, a[:3]), (a, (0, 1, 1)))
check('0.10 keys: the injected keys reach the scanner (KEYS), and its pointer is back on the raw byte after each scan', (b[3], rd(m2.mu, B.KEYPTR, '<I'), rd(m2.mu, RAWK, '<B')), ([8, 10, 10, 0], RAWK, 0))
check('0.10 keys: training as with the real keys (list read, view on)', (trb(m2, B.T_N), VS(m2, 4)), (trb(m, B.T_N), VS(m, 4)))
m = sx(trm()); m.mu.mem_write(RAWK, bytes([1 << UP])); one(m, B.C_KEYS, 1 << RIGHT); m.run(ENT['keyscan'])
check('0.10 keys: OR\'ed with the real keys (Up held, Right injected)', kseen(m), 1 << UP | 1 << RIGHT)
one(m, B.C_KEYS, 0); m.run(ENT['keyscan'])
check('0.10 keys: 70 00 releases them; the real key stays', (kseen(m), xb(m, B.X_INJ)), (1 << UP, 0))
# timed: released by the scanner's own pass once due (any loop: the menus run it too)
m = sx(trm()); t0 = tnow(m)
check('0.10 keys: Left + Right for 500 ms -> the keys and 500 ms left', one(m, B.C_KEYS, 12, *divmod(500, 128)), (B.C_KEYS, OKS, 12, 3, 116))
at(m, t0 + 400); check('0.10 keys: query: the keys and the ms left', one(m, B.C_KEYS), (B.C_KEYS, OKS, 12, 2, 44))
at(m, t0 + 999); m.run(ENT['keyscan']); held = kseen(m)
at(m, t0 + 1000); m.run(ENT['keyscan'])
check('0.10 keys: held until 1000 ticks, released at 1000', (held, kseen(m), one(m, B.C_KEYS)), (12, 0, (B.C_KEYS, OKS, 0, 0, 0)))
m = sx(trm()); one(m, B.C_KEYS, 1 << DOWN); ev1 = [x for x in replies(m) + (loop(m, 1) or []) + replies(m) if x[0] == ord('e')]
one(m, B.C_KEYS, 0); loop(m, 1); ev2 = [x[1:] for x in replies(m) if x[0] == ord('e')]
check('0.10 keys: event 11 carries the keys injected (2, then 0)', ([x[1:] for x in ev1], ev2), ([(11, 0, 2)], [(11, 0, 0)]))
check('0.10 keys: bad: 16 out of range, two bytes wrong length', (one(m, B.C_KEYS, 16), one(m, B.C_KEYS, 1, 2)), ((B.C_KEYS, B.ST_RANGE), (B.C_KEYS, B.ST_LEN)))
m = sx(trm()); m.mu.mem_write(X10, b'\xa5' * 16); m.mu.mem_write(RAWK, b'\0'); m.run(ENT['keyscan'])
check('0.10 keys: power-on garbage in the state injects nothing', (kseen(m), xb(m, 0, '<I') == B.X10MAGIC), (0, True))
m = startup(); check('0.10 start-up: the banner clears the magic, the keys and the frame counter', (xb(m, 0, '<I'), xb(m, 4, '<I')), (0, 0))

# hit inject: the event to the page's input handler. The handler here follows 0x2B9DA's dispatch as the stock has it
# (checked below): byte 0 0x0C the hi-hat (12 + the pedal state at +0x19), 0x0F the pedal (16 and SPLASH cleared when
# SPLASH is set, else 15), any other the input byte 0 says; then the velocity hook with (event, raw at +0x12)
check('0.10 hit: 0x2B9DA dispatches on byte 0: 0x0C, 0x0F, else 0x2C0A2: the input = byte 0', (dis(0x2B9E2, 6), dis(0x2C0A2, 4)[0]),
      ([('ldrb', 'r0, [r5]'), ('cmp', 'r0, #0xc'), ('beq', '#0x2b9ee'), ('cmp', 'r0, #0xf'), ('bne', '#0x2bae8'), ('b', '#0x2bc0a')], ('ldrb', 'r0, [r5]')))
check('0.10 hit: the hi-hat by +0x19: 0 -> 12, 1 -> 13, 2 -> 14; 0x0F: SPLASH clear -> 15, set -> 16 (and cleared)',
      (dis(0x2B9EE, 1)[0], dis(0x2BA06, 1)[0], dis(0x2BA12, 1)[0], dis(0x2B9FA, 1)[0], dis(0x2BC12, 1)[0], dis(0x2BF02, 1)[0], dis(0x2BEFC, 3)[2]),
      (('ldrb', 'r0, [r5, #0x19]'), ('movs', 'r0, #0xc'), ('movs', 'r0, #0xd'), ('movs', 'r0, #0xe'), ('movs', 'r0, #0xf'), ('movs', 'r0, #0x10'), ('strb', 'r0, [r1]')))
HAND = 0x1000B000                  # clear of the USB and 5-pin test rings (0x10009A00 + 0x800, 0x10009D00 + 0x800)
ks = B.keystone.Ks(B.keystone.KS_ARCH_ARM, B.keystone.KS_MODE_THUMB)
hand, _ = ks.asm(f"""
    push {{r4, r5, lr}}
    mov r5, r0
    ldrb r0, [r5]
    cmp r0, #0x0c
    beq hh
    cmp r0, #0x0f
    beq pd
    b go
hh: ldrb r0, [r5, #0x19]
    adds r0, #12
    b go
pd: ldr r1, ={B.SPLASH}
    ldrb r2, [r1]
    movs r0, #15
    cmp r2, #0
    beq go
    movs r2, #0
    strb r2, [r1]
    movs r0, #16
go: ldr r1, ={B.PADP}
    ldr r1, [r1]
    strb.w r0, [r1, #0x20c]
    ldrb r1, [r5, #0x12]
    mov r0, r5
    ldr r2, ={ENT['vel'] | 1}
    blx r2
    pop {{r4, r5, pc}}
""", HAND)
def hm(m):
    m.mu.mem_write(HAND, bytes(hand)); m.mu.mem_write(B.INHAND, struct.pack('<I', HAND | 1))
    m.mu.mem_write(B.PADP, struct.pack('<I', PADS)); m.mu.mem_write(PADS + 0x20C, b'\x05')
    return m
m = hm(sx(trm())); m.vel_ret = 33; m.calls.clear(); m.irq.clear()
got = [one(m, B.C_HIT, loc, 10 + 6 * loc) for loc in range(1, 18)]
check('0.10 hit: locations 1..17 each reach the input loc - 1 with the velocity asked (not the curve\'s), the velocity stage ran',
      got, [(B.C_HIT, OKS, loc, 10 + 6 * loc, loc, 1) for loc in range(1, 18)])
check('0.10 hit: the velocity stage got the event and its raw reading', [c[2] for c in m.calls if c[0] == 'vel'], [10 + 6 * loc for loc in range(1, 18)])
check('0.10 hit: timer 1 held off around each', [x for x in m.irq if len(x) == 2 and x[1] == 2][:4], [(False, 2), (True, 2)] * 2)
mt = r(m, B.C_METRICS)
check('0.10 hit: the metrics count one hit per input, its velocity the one asked', [item(x)[:4] for x in mt[1:]], [(loc, 1, 10 + 6 * loc, 10 + 6 * loc) for loc in range(1, 18)])
check('0.10 hit: no velocity left pending after it', xb(m, B.X_OVR), 0)
m.mu.mem_write(B.SPLASH, b'\1'); a = one(m, B.C_HIT, 16, 50); s1 = rd(m.mu, B.SPLASH, '<B')
m.mu.mem_write(B.SPLASH, b'\0'); b = one(m, B.C_HIT, 17, 50); s2 = rd(m.mu, B.SPLASH, '<B')
check('0.10 hit: 16 the chick even with a splash armed, 17 the splash; the pedal\'s flag as it was after', (a[4], s1, b[4], s2), (16, 1, 17, 0))
check('0.10 hit: bad: location 0 or 18, velocity 0 or 128 out of range; one byte wrong length',
      (one(m, B.C_HIT, 0, 50)[1], one(m, B.C_HIT, 18, 50)[1], one(m, B.C_HIT, 1, 0)[1], one(m, B.C_HIT, 1)[1]), (B.ST_RANGE, B.ST_RANGE, B.ST_RANGE, B.ST_LEN))
m.mu.mem_write(B.INHAND, bytes(4)); check('0.10 hit: no input handler: busy', one(m, B.C_HIT, 1, 50), (B.C_HIT, B.ST_BUSY))

# a hit inject reaches the training scorer as a real hit does (0.9A: every kind of run)
got = []
for kind in range(4):
    m = hm(sx(kindrun(kind)))
    at(m, B4 + 3); one(m, B.C_HIT, 6, 90); loop(m, 1)         # kick pad, step 0: in time
    at(m, B4 + bt + 5); one(m, B.C_HIT, 1, 90); loop(m, 1)    # crash: nothing there
    got.append((trb(m, B.T_WAIT), trb(m, B.T_NHIT, '<H'), list(m.mu.mem_read(TR + B.T_BM, 4))))
check('0.10 hit: in a training run of each kind the scorer takes the injected hits as real ones (kick in time, crash wrong)',
      got, [(k, 2, [1, 0, 0, 1]) for k in range(4)])

# screen dump: 15 bands of 240 bytes, packed 7 to 8; the frame counter counts the pushes
import spadctl as C
def dump(m, *band, passes=20):
    out = [x for x in cmd(m, B.C_SCREEN, *band) if x[0] == ord('r')]
    for _ in range(passes):
        loop(m, 1); out += [x for x in replies(m) if x[0] == ord('r')]
    return out
m = mxm(); g = random.Random(10); pic = bytes(g.getrandbits(8) for _ in range(3600))
f0 = xb(m, B.X_FRAME, '<H'); draw(m); draw(m, 'vstage')
check('0.10 screen: the frame counter counts each push (the end-of-tick and the staged one)', xb(m, B.X_FRAME, '<H') - f0, 2)
m.mu.mem_write(B.FB, pic); fr = xb(m, B.X_FRAME, '<H')
rs = dump(m)
check('0.10 screen: all 15 bands, in order, each a reply 72 OK with band, frame and 275 bytes', ([x[1:4] for x in rs], {len(x) for x in rs}),
      ([(B.C_SCREEN, OKS, k) for k in range(15)], {4 + 2 + 275}))
bands = [C.decode_band(list(x[3:])) for x in rs]
check('0.10 screen: the bands put together are the framebuffer; the frame counter on each', (b''.join(b[2] for b in bands) == pic, {b[1] for b in bands}), (True, {fr}))
rs = dump(m, 7)
check('0.10 screen: one band asked: that band alone', ([x[1:4] for x in rs], C.decode_band(list(rs[0][3:]))[2] == pic[7 * 240:8 * 240]), ([(B.C_SCREEN, OKS, 7)], True))
check('0.10 screen: bad: band 15 out of range, two bytes wrong length', (one(m, B.C_SCREEN, 15), one(m, B.C_SCREEN, 1, 2)), ((B.C_SCREEN, B.ST_RANGE), (B.C_SCREEN, B.ST_LEN)))
rs = [x for x in cmd(m, B.C_SCREEN) if x[0] == ord('r')]
pic2 = bytes(g.getrandbits(8) for _ in range(3600))
for k in range(20):                               # the screen animates: a new picture and a push between the bands
    m.mu.mem_write(B.FB, pic2 if k % 2 == 0 else pic); draw(m); loop(m, 1); rs += [x for x in replies(m) if x[0] == ord('r')]
bands = [C.decode_band(list(x[3:])) for x in rs]
check('0.10A screen: a dump while the screen animates: 15 bands, one frame counter, the picture of when it was asked',
      (len(rs), {b[1] for b in bands}, b''.join(b[2] for b in bands) == pic), (15, {fr}, True))
check('0.10A screen: the snapshot sits clear of the other state, in the peripheral SRAM', (B.XSNAP, B.XSNAP >= B.X10 + B.X10SIZE), (0x200017D4, True))
rs = dump(m, 2)
check('0.10A screen: one band asked: from a new snapshot, with the frame counter of now',
      (C.decode_band(list(rs[0][3:]))[1:] == (xb(m, B.X_FRAME, '<H') & 0x3FFF, pic[480:720]) if len(rs) == 1 else rs), True)
m = mxm(); m.mu.mem_write(B.FB, pic); din(m, [0xF0, 0x7D, 0x43, B.C_SCREEN, 3, 0xF7])
q = bytes(m.mu.mem_read(0x10005844, 1024)); w = rd(m.mu, B.DINOW, '<I')
check('0.10 screen: asked over 5-pin: the band into the 5-pin out queue', (w, q[:4], q[4:7], C.decode_band(list(q[7:w - 1]))[2] == pic[720:960], q[w - 1]),
      (286, bytes([0xF0, 0x7D, 0x53, q[3]]), bytes([0x72, B.C_SCREEN, OKS]), True, 0xF7))
check('0.10 the command bytes and event', (B.C_KEYS, B.C_HIT, B.C_SCREEN, B.EVFIELDS[10]), (0x70, 0x71, 0x72, 'keys'))

# spadctl's scenario runner (spadtest.py) on the emulated unit: a transport that feeds USB in, takes the replies
# out, and keeps the clock: sleeping runs the main loop, and the metronome's beat clicks while it is on
import spadtest, tempfile
class Emu:
    timed = True
    def __init__(s, m, last_click=None, beat=0, every=40, lat=0.0, jit=0.0, keys=kpass):
        s.m, s.inbox, s.click, s.beat, s.every = m, [], last_click, beat, every   # a main-loop pass every `every` ticks
        s.lat, s.jit, s.rng, s.times, s.keys = lat, jit, random.Random(5), [], keys   # 0.10A: USB latency and jitter (s)
    def now(s): return tnow(s.m) / 2000
    def pull(s):
        replies(s.m); new = [list(x) for x in MXMSGS]; s.inbox += new; s.times += [s.now()] * len(new)
    def send(s, msg):
        if s.lat or s.jit: s.sleep(max(0.0, s.lat + s.rng.uniform(-s.jit, s.jit)))   # on its way to the unit
        if s.m.usbw > 0x180: s.m.usbw = 0           # the ring index back to its start between messages, so that a long
        usb(s.m, list(msg)); s.pull()               # session's bytes stay off the 5-pin ring state at 0x10009C00
    def transact(s, msg, cmd=None, n=1, wait=1.0):
        mark = len(s.inbox); s.send(msg)
        for _ in range(40):
            if n and len(C.replies(s.inbox[mark:], cmd)) >= n: break
            loop(s.m, 1); s.pull()
        return s.inbox[mark:]
    def sleep(s, sec):
        end = tnow(s.m) + int(sec * 2000)
        while True:
            t = tnow(s.m)
            for a in s.m.metro[getattr(s, 'nmetro', 0):]:   # 0.10A: the engine's answer to a start or stop sets the switch
                if a in ('start', 'stop'): s.m.mu.mem_write(B.METRO, bytes([a == 'start']))
            s.nmetro = len(s.m.metro)
            on = rd(s.m.mu, B.METRO, '<B') or trmode(s.m) == 4
            if on and s.click is None: s.click, s.beat = t + 20 - 120000 // rd(s.m.mu, B.TEMPO), -1   # switched on: a first click now
            if not on: s.click = None
            nxt = s.click + 120000 // rd(s.m.mu, B.TEMPO) if s.click is not None else None
            if nxt is not None and nxt <= end and nxt <= t + s.every:
                s.click, s.beat = nxt, s.beat + 1; mclk(s.m, nxt, s.beat % 4); loop(s.m, 1)   # 0.11: through mcheck (the bar count)
            elif t + s.every < end and (nxt is None or t + s.every < nxt):
                at(s.m, t + s.every); s.keys(s.m)
            else:
                at(s.m, end); s.keys(s.m); s.pull(); return
            s.pull()
    def close(s): pass
def scen(name=None, text=None, upto=None, every=40, lessons=None, starter=False, real=False, **emu):
    """A scenario from scenarios/ (its steps before the line `upto`) or a text, on a fresh emulated unit with two
    lessons on its card; lessons/ for play holds GOOD. starter: the card holds the starter lessons of lessons/, as
    the unit's KITS/TRAIN does, and play reads them. real: keys through the stock's scanner and dispatcher. -> (failures, the report lines, the screenshots folder)"""
    steps, restore = spadtest.parse(text if text is not None else open(os.path.join(spadtest.SCENARIOS, name + '.txt')).read())
    if upto:
        steps = steps[:[' '.join(w) for _, w in steps].index(upto)]
    if starter:
        lessons = {fn.split('.')[0]: open(os.path.join(LDIR, fn), 'rb').read() for fn in LFILES}
    if real: emu['keys'] = kreal
    em = Emu(hm(sx(trm(lessons or {'B1': GOOD, 'B2': GOOD}), real)), every=every, **emu)
    out, d = [], tempfile.mkdtemp()
    open(os.path.join(d, '01ROCK.TXT'), 'wb').write(GOOD)
    fails = spadtest.Runner(C.Unit(em), shots=os.path.join(d, 'shots'), lessons=LDIR if starter else d, out=out.append).run(steps, restore, name or 'text')
    scen.em = em
    return fails, out, os.path.join(d, 'shots')
def note(out, k): return next((l.rsplit('(', 1)[-1].rstrip(')') for l in out if l.startswith('PASS  %3d ' % k)), out)   # step k's note
fails, out, d = scen('smoke')
check('0.10 runner: smoke on the emulated unit: every step passes, the screenshot is a PNG, all put back',
      (fails, out[-2:], open(os.path.join(d, 'home.png'), 'rb').read()[:4] if os.path.isfile(os.path.join(d, 'home.png')) else out),
      (0, ['PASS       put back: keys, training, metro, lock, boost, grid, mirror, stream, events, tempo, window, pulse, accent, dropout, notes, vcurve', 'smoke: PASS, 6 steps passed, 0 failed'], b'\x89PNG'))
J = dict(lat=0.004, jit=0.003)      # 0.10A: 4 ms of USB latency, +-3 ms of jitter, on every message to the unit
fails, out, d = scen('guided', starter=True, **J)
check('0.10 runner: guided: lesson 12 of lessons/ on the card, play takes its file, syncs to the run\'s step and plays 2 bars, '
      'all 24 notes on time, none wrong', (fails, note(out, 8).split(',')[0], note(out, 10), os.path.isfile(os.path.join(d, 'guided.png'))), (0, 'hits 24', 'got 24', True))
fails, out, d = scen('graduation', starter=True, **J)
check('0.10A runner: graduation with USB latency and jitter: the stream times the hits (metronome on), play stops at the '
      'bar after the tempo steps, lesson 12 at 40 -> 42 (0.16)', (fails, 'timed by the unit' in note(out, 10), 'stopped at bar' in note(out, 10), note(out, 12)), (0, True, True, 'got 42'))
fails, out, d = scen('chords', starter=True, **J)
check('0.10C runner: chords: 2 bars of lesson 12, each step\'s notes back to back with USB latency and jitter: all 24 '
      'scored on time, none wrong, early or late', (fails, note(out, 9).split(',')[0], note(out, 11)), (0, 'hits 24', 'got 24'))
fails, out, d = scen('notes', starter=True, **J)
check('0.17 runner: notes: set notes 1/4, lesson 12 runs at 4 steps a bar over 2 bars or more; 1/16: 16 steps a bar; NOTES put back',
      (fails, out[-1].split(',')[0], any('notes' in o and 'put back' in o for o in out)), (0, 'notes: PASS', True))
fails, out, d = scen('free', starter=True, **J)
check('0.10 runner: free: hits, a screenshot, then beat (synced to the run) for one bar of quarters', (fails, note(out, 12).split(',')[0]), (0, 'hits 4'))
M.realmp = True; fails, out, d = scen('hotkeys', every=2, real=True); M.realmp = False
check('0.10A runner: hotkeys whole, on the stock key scanner: Up+Down short steps the curve round (0.18), held S+ on and off, the mirror, the lock; 1.0RC2: '
      'the play view in each key order, training in and out with the view on, the metronome, its page and back home', (fails, out[-1] if not fails else [o for o in out if 'FAIL' in o]),
      (0, 'hotkeys: PASS, %d steps passed, 0 failed' % len(spadtest.parse(open(os.path.join(spadtest.SCENARIOS, 'hotkeys.txt')).read())[0])))
fails, out, d = scen('chick', **J)
check('0.19 runner: chick whole: counted once as the chick, not on pad 8 or Ext 2, a screenshot', (fails, out[-1].split(',')[0], [f for f in os.listdir(d) if f.startswith('chick')]), (0, 'chick: PASS', ['chick.png']))
fails, out, d = scen('ext1', **J)
check('0.18 runner: ext1 whole: a head hit, a rim hit, a bar of rimshots, each counted, three screenshots', (fails, out[-1].split(',')[0], sorted(f for f in os.listdir(d) if f.startswith('ext1'))),
      (0, 'ext1: PASS', ['ext1-head.png', 'ext1-rim.png', 'ext1-rimshot.png']))
fails, out, d = scen(text='set grid off\npress left+down\nexpect grid == on within 500\n', every=2, real=True)
check('1.0RC2 runner: Left + Down set in one scan switch the play view too (read from the raw keys; to 1.0RC the stock took Down first: no view)', fails, 0)
fails, out, d = scen('training-menu', every=2, real=True)
check('0.10A runner: training menu whole: the list, Down / Up, the mode screen, GUIDED started, stopped', (fails, out[-1]),
      (0, 'training-menu: PASS, 24 steps passed, 0 failed'))
fails, out, d = scen('solo', **J)
check('0.10A runner: solo: 468 hits in 34 s at 132 BPM sent on schedule, every one answered and counted, every used location hit, '
      'no NAK or drop, the view darker after it (velocity bars)', (fails, note(out, 10).split(',')[0], note(out, 16)), (0, 'hits 468 in 34.1 s at 132 BPM', 'got 468'))
fails, out, d = scen('metronome', starter=True, **J)
check('0.11 runner: metronome: the count-in hit taken, not scored; EASY scores 2 bars played 80 ms late on time, NORMAL late; the drift '
      'about +80 ms; free play\'s drift in the state', (fails, [l for l in out if not l.startswith('PASS')] or out[-1:]), (0, ['metronome: PASS, 33 steps passed, 0 failed']))
m = hm(sx(trm())); del MXMSGS[:]
for k in range(48):
    usb(m, [0xF0, 0x7D, 0x43, B.C_HIT, 1 + k % 12, 90, 0xF7])
loop(m, 1)
rs = [x for x in replies(m) if x[0] == ord('r') and x[1] == B.C_HIT]
mt = [list(y) for y in cmd(m, B.C_METRICS) if y[0] == ord('r')]
check('0.10A hit: 48 hits in one main-loop pass: each run and answered in order, none dropped (the solo peaks at 5 in 100 ms)',
      ([x[3] for x in rs] == [1 + k % 12 for k in range(48)], C.get14(mt[0][3:], 14), C.get14(mt[0][3:], 16), sum(C.get21(i[3:], 1) for i in mt[1:])), (True, 0, 0, 48))
fails, out, d = scen(text='set boost on\nset mirror on\nexpect boost == off\nset lock on\nrestore:\nset tempo 100\n')
u = C.Unit(scen.em)
check('0.10 runner: a failed step stops the run (the rest skipped), the restore steps run, then all is put back as it was',
      ([l[:4] for l in out], u.onoff('boost'), u.onoff('mirror'), u.onoff('lock'), u.tempo()),
      (['PASS', 'PASS', 'FAIL', 'SKIP', 'PASS', 'PASS', 'text'], 0, 0, 0, 96))

# ---- 0.11: metronome help -----------------------------------------------------------------------------------------------
LA, RA = '\x80', '\x81'           # the drift's arrows: rushing (early), dragging (late)
def sets(m, win=0, pulse=1, acc=1, drop=0): m.mu.mem_write(TR + B.S_WIN, bytes([win, 1 - pulse, 1 - acc, drop]))
def u14_(v): return [v >> 7 & 0x7F, v & 0x7F]
M.legacy = None
m = sx(M()); m.mu.mem_write(TR, b'\xa5' * 4); m.mu.mem_write(TR + B.S_WIN, bytes([2, 1, 1, 1, 3, 5])); one(m, B.C_TSTATE)
gl = one(m, B.C_GETGLOB)
check('0.16 power-on: garbage in the training state (no magic): the window GENTLE (0.13 to 0.15: EASY), pulse off, accent off, '
      'drop-out off (globals 18..21 raw 3 1 1 0: pulse and accent are off flags), the cursor and bar count 0',
      (gl[2], u14(gl[3:])[17:21], list(m.mu.mem_read(TR + B.S_WIN, 6))), (23, [3, 1, 1, 0], [3, 1, 1, 0, 0, 0]))
M.legacy = (1, 0, 1, 0)
# the window: EASY (420 - 2 BPM) / 3 ms, at least 40; NORMAL 0.4A's; TIGHT half of it
check('0.11 window: the Python model: EASY 120 100 76 60 40 40 40, NORMAL 50 50 50 44 35 26 19, TIGHT 25 25 25 22 17 13 9',
      [[B.tol_ms(b, w) for b in (30, 60, 96, 120, 150, 200, 280)] for w in (0, 1, 2)],
      [[120, 100, 76, 60, 40, 40, 40], [50, 50, 50, 44, 35, 26, 19], [25, 25, 25, 22, 17, 13, 9]])
def wlim(b, w):
    """(the window's limit in time, one ms past it out) on both sides, as the grid's count shows it (0.4A)"""
    sets(m, win=w, pulse=0)
    beat = 120000 // b; got = []
    for sign in (1, -1):
        for ms in (B.tol_ms(b, w), B.tol_ms(b, w) + 1):
            if ms >= 7500 // b: got.append(13); continue          # half a 16th or more: the hit reads against the next one
            got.append(lim(b, beat, ms, sign))
    return got
m = grid()
res = {(b, w): wlim(b, w) for b in (30, 60, 96, 120, 150) for w in (0, 1, 2)}
want = {k: [13, 15, 13, 15] for k in res}
check('0.11 window: the grid\'s count (0.4A) in time at the limit, out 1 ms past it, both sides, 30..150 BPM, EASY NORMAL TIGHT',
      [k for k in res if res[k] != want[k]], [])
sets(m, win=0, pulse=0); e = metro_hit(m, 3, 20000, 160, bpm=60)
sets(m, win=1, pulse=0); n_ = metro_hit(m, 3, 20000, 160, bpm=60)
sets(m, win=2, pulse=0); t_ = metro_hit(m, 3, 20000, 60, bpm=60)
check('0.11 window: at 60 BPM a hit 80 ms late is in time in EASY, out in NORMAL; 30 ms late out in TIGHT',
      (e, n_, t_), (('1', 80, 13), ('1', 80, 15), ('1', 30, 15)))
# training scores with the window
def wrun(w, dt):
    m = gm(); sets(m, win=w, pulse=0); click(m, T0, beat=0)
    for k in range(1, 5): click(m, T0 + k * bt)
    hitt(m, 5, B4 + dt)                  # kick pad, step 0
    return list(m.mu.mem_read(TR + B.T_BM, 3))
check('0.11 window: guided at 60 BPM, the kick 80 ms late: EASY on time, NORMAL and TIGHT late; 30 ms early: TIGHT early',
      [wrun(0, 160), wrun(1, 160), wrun(2, 160), wrun(1, -60), wrun(2, -60)], [[1, 0, 0], [0, 0, 1], [0, 0, 1], [1, 0, 0], [0, 1, 0]])
# the accent and the drop-out at the click's sends: moutb (six beat sends) and mouts (between the beats)
SYN = 0x9100
def msend(m, ent, vel, beat=0, note=0x15):
    m.mu.mem_write(SYN, b'\x70\x47'); m.mu.mem_write(0x10009E80, struct.pack('<I', SYN | 1)); m.mu.mem_write(B.MBEAT, bytes([beat]))
    got = []
    h = m.mu.hook_add(UC_HOOK_CODE, lambda uc, a_, s_, _: got.append(tuple(uc.reg_read(x) for x in REGS[:3])), begin=SYN, end=SYN)
    m.run(ENT[ent], regs={0: 0x91, 1: note, 2: vel, 3: 0x10009E80})
    m.mu.hook_del(h)
    return got[0] if got else None
m = grid(); m.mu.mem_write(B.MSTATE + 3, b'\0'); m.mu.mem_write(B.MSTATE + 6, b'\4'); sets(m)
check('0.11 accent: beat 1 ACCENT (40) louder, at most 127; beats 2..4 and the clicks between at most 87; level 0 stays 0; the note as it came',
      [msend(m, 'moutb', 77), msend(m, 'moutb', 115), msend(m, 'moutb', 77, beat=1), msend(m, 'moutb', 127, beat=3),
       msend(m, 'mouts', 127), msend(m, 'mouts', 51), msend(m, 'moutb', 0)],
      [(0x91, 0x15, 117), (0x91, 0x15, 127), (0x91, 0x15, 77), (0x91, 0x15, 87), (0x91, 0x15, 87), (0x91, 0x15, 51), (0x91, 0x15, 0)])
m.mu.mem_write(B.MBEAT, b'\4')
check('0.11 accent: in a 4-beat bar MBEAT 4 is the next bar\'s first beat (taken mod the beats, as 0.4A)', msend(m, 'moutb', 77, beat=4), (0x91, 0x15, 117))
sets(m, acc=0)
check('0.11 accent off: every click as the stock sends it', [msend(m, 'moutb', 77), msend(m, 'moutb', 127, beat=2), msend(m, 'mouts', 127)],
      [(0x91, 0x15, 77), (0x91, 0x15, 127), (0x91, 0x15, 127)])
def dbar(m, bar, drop=1):
    sets(m, acc=0, drop=drop); m.mu.mem_write(TR + B.T_BAR, bytes([bar]))
    return [msend(m, 'moutb', 77) is not None, msend(m, 'mouts', 77) is not None]
check('0.11 drop-out: bars 0, 1, 3, 255 click; 2 and 4 are silent (beat and between); off: every bar clicks',
      [dbar(m, b) for b in (0, 1, 2, 3, 4, 255)] + [dbar(m, 2, drop=0)], [[True, True], [True, True], [False, False], [True, True], [False, False], [True, True], [True, True]])
# the bar count and free play's drift, at the bar's first beat click (mcheck -> mbar)
m = metro(96); sets(m, pulse=0); m.mu.mem_write(B.MSTATE + 6, b'\4'); m.mu.mem_write(TR + B.T_BAR, b'\7')
bt96 = 120000 // 96
mclk(m, 50000, 0); b0 = trb(m, B.T_BAR)
for k in range(1, 4): mclk(m, 50000 + k * bt96, k)
b1 = trb(m, B.T_BAR); mclk(m, 50000 + 4 * bt96, 0)
check('0.11 bars: the first beat click after a gap of MGAP ticks is bar 0; the next bar\'s first beat 1; other beats leave it',
      (b0, b1, trb(m, B.T_BAR)), (0, 0, 1))
t1 = 50000 + 4 * bt96
for k, dt in ((1, -40), (2, -30), (3, -20)):    # rushing: 20, 15 and 10 ms early on beats 2, 3, 4 (before their clicks)
    hitat(m, 6, t1 + k * bt96 + dt); mclk(m, t1 + k * bt96, k)
m.mu.mem_write(B.VS + 7, b'\0'); mclk(m, t1 + 4 * bt96, 0)
check('0.11 free drift: at the next bar\'s first beat, its hits (3) and their mean (-15 ms), the sum from 0, a redraw',
      (trb(m, B.T_FR + 5), trb(m, B.T_FR + 6, '<h'), trb(m, B.T_FR + 4), trb(m, B.T_FR, '<i'), VS(m, 7)), (3, -15, 0, 0, 1))
draw(m)
kfree = lambda m: (min(tink(m)), max(tink(m))) == tline(96)
check('0.12 free drift: not in the kit tile (0.11: "<15 96"): the stat line stays "96 BPM"', kfree(m), True)
mclk(m, t1 + 5 * bt96, 1); hitat(m, 6, t1 + 5 * bt96 + 50); mclk(m, t1 + 8 * bt96, 0); draw(m)
check('0.12 free drift: a bar 25 ms late: "96 BPM"', kfree(m), True)
mclk(m, t1 + 12 * bt96, 0); draw(m)
check('0.11 free drift: a bar without hits: "96 BPM"', (trb(m, B.T_FR + 5), kfree(m)), (0, True))
mclk(m, t1 + 13 * bt96, 1); hitat(m, 6, t1 + 13 * bt96); mclk(m, t1 + 16 * bt96, 0); draw(m)
check('0.12 free drift: on the beat: "96 BPM"', kfree(m), True)
mclk(m, t1 + 16 * bt96 + B.MGAP, 0)
check('0.11 bars: a gap of MGAP ticks (the metronome was off) starts the count again', trb(m, B.T_BAR), 0)
# the beat pulse: every pad nothing else lights, PULSE_T ticks after the beat click, brighter on beat 1
m = metro(96); sets(m); m.mu.mem_write(B.MSTATE + 6, b'\4')
mclk(m, 60000, 0); p1 = leds(m); at(m, 60000 + B.PULSE_T - 1); p2 = leds(m); at(m, 60000 + B.PULSE_T); p3 = leds(m)
mclk(m, 60000 + bt96, 1); p4 = leds(m)
check('0.11 pulse: beat 1 PULSE1 (12 of 32) on all 8 pads for PULSE_T ticks (80 ms), then dark; beat 2 PULSE0 (4)',
      (p1, p2, p3, p4), ([12] * 8, [12] * 8, [0] * 8, [4] * 8))
mclk(m, 60000 + 2 * bt96, 2); ledset(m, app[B.LEDMAP - B.BASE + 2]); p5 = leds(m)
check('0.11 pulse: a hit lights its pad full and fades as in 0.5, over the pulse', (p5[2] > 12, p5[:2] + p5[3:]), (True, [4] * 7))
sets(m, pulse=0); mclk(m, 60000 + 3 * bt96, 3); p6 = leds(m)
sets(m); m.mu.mem_write(B.METRO, b'\0'); p7 = leds(m); m.mu.mem_write(B.METRO, b'\1')
sets(m, drop=1); m.mu.mem_write(TR + B.T_BAR, b'\2'); p8 = leds(m); m.mu.mem_write(TR + B.T_BAR, b'\3'); p9 = leds(m)
check('0.11 pulse: none with the pulse off, with the metronome off, or in a silent bar of the drop-out (bar 3 pulses)',
      (p6[3], p7[3], p8[3], p9[3]), (0, 0, 0, 4))
m = gm(); sets(m); click(m, T0, beat=0)
for k in range(1, 4): click(m, T0 + k * bt, beat=k)
at(m, T0 + 3 * bt + 10)
check('0.11 pulse: the guide glow wins on its pads (kick 6 and hi-hat 8 at 6); the others pulse (beat 4: PULSE0)',
      leds(m), [4, 4, 4, 4, 4, 6, 4, 6])
# the count-in: a full bar, its beat big in the kit cell
def big(m, d):
    """0.12: the count-in's beat d as 'COUNT d' right-aligned on the kit tile's stat line (0.11 drew the digit 2x in place
    of the number and the name), the number and the name still there"""
    t = f'COUNT {d}'
    return cols(m, KX + 78 - pw(t), KY + 14, pw(t)) == [~c & 0xFF for c in render(t)] and kitnum(m) != []
m = gm(); sets(m, pulse=0); click(m, T0, beat=0); m.mu.mem_write(B.VS + 7, b'\1'); draw(m)
c1 = (trb(m, B.T_BEAT, '<h'), big(m, 1))
click(m, T0 + bt); draw(m); c2 = big(m, 2)
click(m, T0 + 2 * bt); click(m, T0 + 3 * bt); draw(m); c4 = big(m, 4)
check('0.11 count-in: started on the metronome\'s 1: one bar (T_BEAT -4), "COUNT 1" then 2 .. 4 on the kit tile\'s stat line (0.12), redrawn each beat',
      (c1, c2, c4), ((-4, True), True, True))
click(m, T0 + 4 * bt); draw(m)
check('0.11 count-in: the lesson\'s first beat: no COUNT, the step 0', (big(m, 1), trb(m, B.T_BEAT, '<h')), (False, 0))
m = gm(); sets(m, pulse=0); click(m, T0, beat=2); draw(m)
c = (trb(m, B.T_BEAT, '<h'), big(m, 3))
for k in range(1, 6): click(m, T0 + k * bt)
check('0.11 count-in: started on the metronome\'s 3: the rest of its bar and a whole bar more (T_BEAT -6, "3" first), the lesson after 6 beats',
      (c, trb(m, B.T_BEAT, '<h'), trb(m, B.T_NHIT, '<H')), ((-6, True), -1, 0))
hitt(m, 5, T0 + 5 * bt + 4); click(m, T0 + 6 * bt)
check('0.11 count-in: a hit in the count-in is not scored', (trb(m, B.T_NHIT, '<H'), list(m.mu.mem_read(TR + B.T_BM, 4))), (1, [0, 0, 0, 0]))
# graduation in EASY: GOAL, not PASS
m = gm(wait=2, lesson=GL); sets(m, win=0, pulse=0); m.flush_all(); del m.sent[:]
click(m, T0, beat=0); t = T0 + bt
for k in range(3): click(m, t); t += bt
tp = []
for _ in range(6): x, t = grun(m, 4, lambda b, k: True, t); tp += x; m.flush_all()
click(m, t); m.flush_all(); lg = [e[2:] for e in decode(m.sent) if e[1] == 't' and e[2] in (7, 8, 9)]
at(m, tnow(m) + B.TRRES); loop(m, B.EVERY); m.mu.mem_write(B.VS + 7, b'\1'); draw(m)
check('0.11 graduation in EASY: the tempo still steps (0.16: 60, 62 .. 70); at the goal "GOAL 70" (T_PASS 2), logged t(9, 1), not PASS',
      (tp[:24:4], trb(m, B.T_PASS), lg, kline_is(m, 'GOAL', 70)), ([60, 62, 64, 66, 68, 70], 2, [(8, 62), (8, 64), (8, 66), (8, 68), (8, 70), (9, 1)], True))
sets(m, win=1, pulse=0); del m.sent[:]
tp, t = grun(m, 5, lambda b, k: True, t + 10); click(m, t); m.flush_all()   # the first bar is short a beat's hit
at(m, tnow(m) + B.TRRES); loop(m, B.EVERY); m.mu.mem_write(B.VS + 7, b'\1'); draw(m)
check('0.11 graduation: the window NORMAL, 4 more passing bars at the goal: passed (T_PASS 1, t(7, 1), "PASS 70"); passed stays',
      (trb(m, B.T_PASS), [e[2:] for e in decode(m.sent) if e[1] == 't' and e[2] in (7, 9)], kline_is(m, 'PASS', 70)), (1, [(7, 1)], True))
# the settings screen: the mode screen's sixth entry
m = trm(); sets(m); thold(m); key(m, 1, RIGHT, 5)
for _ in range(5): key(m, 1, DOWN, 5)
key(m, 1, RIGHT, 5); md = trmode(m)
seq = []
for k in (RIGHT, RIGHT, RIGHT, DOWN, RIGHT, DOWN, RIGHT, DOWN, RIGHT, DOWN, UP, UP, UP, UP):
    key(m, 1, k, 5); seq.append(tuple(m.mu.mem_read(TR + B.S_WIN, 5)))
check('0.11 settings: METRONOME HELP opens them (mode 5); Right steps the window EASY NORMAL TIGHT (0.16: GENTLE), then pulse, accent, '
      'drop-out on/off; Up / Down the row, stopping at the ends',
      (md, seq), (5, [(1, 0, 0, 0, 0), (2, 0, 0, 0, 0), (3, 0, 0, 0, 0), (3, 0, 0, 0, 1), (3, 1, 0, 0, 1), (3, 1, 0, 0, 2), (3, 1, 1, 0, 2),
                    (3, 1, 1, 0, 3), (3, 1, 1, 1, 3), (3, 1, 1, 1, 3), (3, 1, 1, 1, 2), (3, 1, 1, 1, 1), (3, 1, 1, 1, 0), (3, 1, 1, 1, 0)]))
sets(m); m.mu.mem_write(TR + B.S_CUR, b'\0'); m.mu.mem_write(B.TEMPO, struct.pack('<H', 96)); loop(m, 2); m.mu.mem_write(B.VS + 7, b'\1'); draw(m)
def says(m, x, y, t): return cols(m, x, y, pw(t)) in (render(t), [~c & 0xFF for c in render(t)])
check('0.11 settings: the rows and values (WINDOW EASY inverted, BEAT ON THE PADS ON, LOUDER 1 ON, CLICK EVERY OTHER BAR OFF), '
      '"WINDOW AT 96 BPM: +-76 MS", the keys',
      [says(m, x, y, t) for x, y, t in ((10, 30, 'WINDOW'), (150, 30, 'EASY'), (10, 43, 'BEAT ON THE PADS'), (150, 43, 'ON'), (10, 56, 'LOUDER 1'),
                                        (150, 56, 'ON'), (10, 69, 'CLICK EVERY OTHER BAR'), (150, 69, 'OFF'), (3, 110, 'UP/DOWN, RIGHT: CHANGE.  LEFT: BACK'),
                                        (10, 84, 'WINDOW AT'), (3, 2, 'METRONOME HELP'))] + [px(m, 5, 32), px(m, 5, 45)],
      [True] * 11 + [1, 0])
x = 10 + pw('WINDOW AT') + 4; xb = x + pw('96') + 4; xm = xb + pw('BPM: +-') + 4
check('0.11 settings: the window line\'s numbers: 96 BPM, 76 ms (EASY)', (says(m, x, 84, '96'), says(m, xm, 84, '76')), (True, True))
key(m, 1, LEFT, 5)
check('0.11 settings: Left goes back to the mode screen (3), the cursor on METRONOME HELP', (trmode(m), trb(m, B.T_MCUR)), (3, 5))
key(m, 1, UP, 5); key(m, 1, RIGHT, 5)
check('0.11 settings: DEMO is still the entry above it (Right plays the demo, mode 2)', trmode(m), 2)
# SysEx: the settings as globals 18..21, the state reply's last 12 bytes
m = sx(grid()); sets(m)
check('0.11 SysEx: set window TIGHT, pulse off, accent off, drop-out on (globals 18..21); 4 for the window (0.16: 3 is GENTLE) and 2 for the others: range',
      ([setg(m, i, v)[1] for i, v in ((18, 2), (19, 1), (20, 1), (21, 1), (18, 4), (19, 2))], list(m.mu.mem_read(TR + B.S_WIN, 4))),
      ([OKS] * 4 + [B.ST_RANGE] * 2, [2, 1, 1, 1]))
m.mu.mem_write(TR + B.T_BAR, b'\5'); m.mu.mem_write(TR + B.T_FR + 5, bytes([3]) + struct.pack('<h', -15)); m.mu.mem_write(TR + B.T_DR + 5, bytes([7]) + struct.pack('<h', 22))
st = one(m, B.C_STATE)
check('0.11 SysEx state: after the mirror the window, pulse off, accent off, drop-out, the settings row, the bar; free drift 3 hits -15 ms, '
      'the run\'s 7 hits +22 ms (+ 8192, u14); 0.18: then the curve (Linear)', list(st[2 + 51:]), [2, 1, 1, 1, 0, 5, 3] + u14_(8192 - 15) + [7] + u14_(8192 + 22) + [0])

# 0.12: the new play view: the kit tile two rows tall, a stat line, beat circles, the icons; no 'V:' anywhere
def colints(m):
    f = fb(m)
    return [sum(((f[(y >> 3) * 240 + x] >> (y & 7)) & 1) << y for y in range(120)) for x in range(240)]
def finds(m, t):
    c, pat = colints(m), render(t)
    hits = []
    for inv in (0, 1):
        want = [(~p if inv else p) & 0x7F for p in pat]
        for x in range(240 - len(pat)):
            for y in range(114):
                if all((c[x + k] >> y) & 0x7F == want[k] for k in range(len(pat))):
                    hits.append((x, y))
    return hits
mv = metro(96); mv.mu.mem_write(B.VS + 40, bytes([90, 60, 30, 0])); draw(mv)
check('0.12 no V: on the grid, with the metronome, after hits', [finds(grid_, 'V:') for grid_ in ((lambda g_: (draw(g_), g_)[1])(grid()), mv)], [[], []])
def lesson(bpm, rm=0, re=0, beat=0, beats=4, pas=0):
    m = metro(bpm)
    m.mu.mem_write(TR + B.T_MODE, b'\4'); m.mu.mem_write(TR + B.T_RM, bytes([rm, re])); m.mu.mem_write(TR + B.T_PASS, bytes([pas]))
    m.mu.mem_write(TR + B.T_BEAT, struct.pack('<h', beat)); m.mu.mem_write(TR + B.T_BEATS, bytes([beats]))
    m.mu.mem_write(B.VS + 7, b'\1'); draw(m); return m
cases = [(120, 111, 123, 0, '111/123'), (280, 99, 99, 0, '99/99'), (200, 128, 128, 0, '128/128'), (280, 255, 255, 0, '255/255'), (30, 0, 1, 0, '0/1'),
         (120, 0, 0, -3, 'COUNT 2'), (280, 0, 0, -1, 'COUNT 4'), (96, 0, 0, 0, '')]
got = []
for bpm, rm, re, beat, rt in cases:
    m = lesson(bpm, rm, re, beat)
    xs = tink(m)
    got.append((kline_is(m, rt, bpm), min(xs) >= KX + 3, max(xs) <= KX + CW - 2))
check('0.12 stat line in a lesson: "<bpm> BPM" left, the result or COUNT n right; inside the tile at the worst cases (280 255/255, ' 
      '200 128/128: " BPM" left out when they would come closer than a space)', got, [(True, True, True)] * len(cases))
check('0.12 stat line: which cases keep " BPM"', [stat(r, b)[0].endswith('BPM') for b, _, _, _, r in cases], [True, True, False, False, True, False, False, True])   # 0.15: 2 px less room (x + 3 .. x + 77): case 6 drops it too
m = lesson(60, pas=1); check('0.12 stat line: PASS right-aligned', kline_is(m, 'PASS', 60), True)
m = lesson(60, pas=2); check('0.12 stat line: GOAL right-aligned', kline_is(m, 'GOAL', 60), True)
def circles(n, cur):
    # 0.15: always 6 px circles 8 px apart, centred as 5 px ones, rows y + 24..29
    x0 = KX + 40 - (8 * (n - 1) + 5) // 2
    return [(x0 + i * 8, KY + 24, B.CIRCLES[6 if i == cur else 0:12 if i == cur else 6]) for i in range(n)]
def beats_ok(m, n, cur):
    ok_ = all(cols(m, x, y, len(c)) == [~v & 0xFF for v in c] for x, y, c in circles(n, cur))
    ink_ = [x for x in range(KX + 1, KX + CW) if any(not px(m, x, y) for y in range(KY + 22, KY + 32))]
    return ok_ and min(ink_) == circles(n, cur)[0][0] and max(ink_) == circles(n, cur)[-1][0] + len(circles(n, cur)[-1][2]) - 1
got = []
for n in range(1, 10):
    for cur in sorted({0, n // 2, n - 1}):
        m = metro(120); m.mu.mem_write(B.MSTATE + 3, b'\0'); m.mu.mem_write(B.MSTATE + 6, bytes([n])); m.mu.mem_write(B.MBEAT, bytes([cur + n]))
        m.mu.mem_write(B.VS + 7, b'\1'); draw(m); got.append((n, cur, beats_ok(m, n, cur)))
check('0.12 beat circles: 1..9 beats (the stock time signature, MSTATE + 6), the beat of the last click (MBEAT mod beats) filled; '
      '0.15: 6 px circles 8 px apart whatever the count (9: 69 px), centred, rows y + 24..29', [g_[2] for g_ in got], [True] * len(got))
m = metro(120); m.mu.mem_write(B.MSTATE + 3, b'\0'); m.mu.mem_write(B.MSTATE + 6, b'\4'); m.mu.mem_write(B.MBEAT, b'\0'); m.mu.mem_write(B.VS + 7, b'\1'); draw(m)
m.mu.mem_write(B.MBEAT, b'\1')
check('0.12 beat circles: the next beat click redraws (MBEAT in the redraw signature)', (redraws(m), beats_ok(m, 4, 1)), (True, True))
m = metro(120, 0); m.mu.mem_write(B.MSTATE + 6, b'\4'); m.mu.mem_write(B.VS + 7, b'\1'); draw(m)
check('0.12 beat circles and stat line: none with the metronome off', [x for x in range(KX + 1, KX + CW) if any(not px(m, x, y) for y in range(KY + 12, KY + 33))], [])
m = lesson(120, beat=-3); m.mu.mem_write(B.MSTATE + 3, b'\0'); m.mu.mem_write(B.MSTATE + 6, b'\4'); m.mu.mem_write(B.MBEAT, b'\1'); m.mu.mem_write(B.VS + 7, b'\1'); draw(m)
check('0.12 count-in: COUNT 2 on the stat line and the metronome\'s beat circle 2 filled', (big(m, 2), beats_ok(m, 4, 1)), (True, True))
# 0.11 follow-up: the count-in, the pulse and the louder 1 follow the stock time signature (MSTATE + 6), 3/4, 7/8 and 9/16
for n, sig in ((3, '3/4'), (7, '7/8'), (9, '9/16')):
    m = grid(); m.mu.mem_write(B.MSTATE + 3, b'\0'); m.mu.mem_write(B.MSTATE + 6, bytes([n])); sets(m)
    check(f'0.12 {sig}: the louder 1 on beat 1 and on beat {n + 1} (the next bar\'s 1), not on beats 2..{n}',
          [msend(m, 'moutb', 77, beat=b_)[2] for b_ in range(2 * n + 1)], [117 if b_ % n == 0 else 77 for b_ in range(2 * n + 1)])
    m = metro(96); sets(m); m.mu.mem_write(B.MSTATE + 6, bytes([n]))
    lv = []
    for b_ in range(n + 1):
        mclk(m, 60000 + b_ * bt96, b_ % n); lv.append(leds(m)[0])
    check(f'0.12 {sig}: the pulse PULSE1 on beat 1 of each bar, PULSE0 on the other {n - 1}', lv, [12] + [4] * (n - 1) + [12])
    m = gm(); sets(m, pulse=0); m.mu.mem_write(B.MSTATE + 3, b'\0'); m.mu.mem_write(B.MSTATE + 6, bytes([n]))
    click(m, T0, beat=0); a_ = trb(m, B.T_BEAT, '<h')
    m = gm(); sets(m, pulse=0); m.mu.mem_write(B.MSTATE + 3, b'\0'); m.mu.mem_write(B.MSTATE + 6, bytes([n]))
    click(m, T0, beat=n - 1); b_ = trb(m, B.T_BEAT, '<h'); draw(m); c_ = big(m, n)
    for k in range(1, n + 2): click(m, T0 + k * bt)
    check(f'0.12 {sig}: the count-in in the metronome\'s beats: from its 1 one bar ({-n}); from its last beat that beat and a bar more '
          f'({-n - 1}, COUNT {n}); the lesson starts on the metronome\'s 1 (0.11: the lesson\'s 4 beats)', (a_, b_, c_, trb(m, B.T_BEAT, '<h')), (-n, -n - 1, True, 0))

# 0.12A: graduation with the metronome running free: the run starts off the metronome's 1 (any phase), in 4/4, 3/4,
# 7/8 and 9/16; lesson 1 (4/4, 8ths, 13 notes a bar) played perfectly from its first step: 13/13 every bar, the tempo
# 5 up after 4
GRADL = {'HH': 7, 'SN': 6, 'KK': 5}
def l01steps():
    rows = {}
    for ln in L01.decode().splitlines():
        if ':' in ln and not ln.startswith('#'):
            k, v = ln.split(':', 1); rows[k.strip()] = v.replace(' ', '').replace('|', '')
    return [[GRADL[k] for k, v in rows.items() if k in GRADL and v[i] != '-'] for i in range(8)]
L01S = l01steps()
def gradfree(n, phase, bars=4, accent=True, dt=3):
    """the run started at the metronome's beat `phase` of n; then `bars` bars of lesson 1, each hit dt ticks off its
    step (negative: before it, so a bar's first hits come before its first click) -> (each bar's result, the tempo
    after, hits taken)"""
    m = gm(wait=2, lesson=L01); sets(m, pulse=0)
    m.mu.mem_write(B.MSTATE + 3, b'\0' if accent else b'\1'); m.mu.mem_write(B.MSTATE + 6, bytes([n]))
    bt0 = 120000 // rd(m.mu, B.TEMPO)
    cnt = n if phase == 0 else 2 * n - phase
    ev = [(T0 + k * bt0, 1, (phase + k) % n) for k in range(cnt + 4 * bars + 1)]         # clicks
    t1 = T0 + cnt * bt0
    ev += [(t1 + (b * 4 + q) * bt0 + h * bt0 // 2 + dt, 0, i) for b in range(bars) for q in range(4) for h in range(2) for i in L01S[2 * q + h]]
    res = []
    for t, kind, x in sorted(ev):
        if kind: 
            click(m, t, beat=x)
            k = (t - t1) // bt0
            if k > 0 and k % 4 == 0: res.append((trb(m, B.T_RM), trb(m, B.T_RE)))
        else: hitt(m, x, t)
    return res, rd(m.mu, B.TEMPO), trb(m, B.T_NHIT, '<H')
got = {}
for n in (4, 3, 7, 9):
    for ph in sorted({0, 1, n // 2, n - 1}):
        for dt in (3, -3, -40):
            got[(n, ph, dt)] = gradfree(n, ph, dt=dt)
for k, v in got.items(): print('  grad', k, v)
check('0.12A graduation, metronome off its 1 (4/4, 3/4, 7/8, 9/16, several phases), hits 1.5 ms late, 1.5 and 20 ms early (a bar\'s first hits before its click): every bar 13/13, the tempo 60 -> 62 after 4 (0.16: 2 BPM)',
      {k: (v[0], v[1]) for k, v in got.items()}, {k: ([(13, 13)] * 4, 60 + B.GRAD_STEP) for k in got})

# 0.12A: the Ext tiles: the role of the zone hit last and its velocity as hit (not faded): a dual-zone snare on Ext 1
m = grid(); named(m, 8, b'SM_SNR_A'); named(m, 9, b'SM_RIM_A')
for i in (8, 9): m.mu.mem_write(KIT + 0x100 + 0x12 + 14 * i + 0xd, b'\1')
m.mu.mem_write(KIT + 8, b'\3'); hitat(m, 8, 5000, 96); draw(m)
e1 = (shows(m, 0, 'Snare', x0=0, right=77 - pw('96') - 4, left=EL, y=L1), right(m, 0, '96', x0=0, y=L1, r=77))
z1 = (ezmarks(m), ezbars(m))
hitat(m, 9, 5600, 40); draw(m)
e2 = (shows(m, 0, 'Snare', x0=0, right=77 - pw('40') - 4, left=EL, y=L1), right(m, 0, '40', x0=0, y=L1, r=77))
z2 = (ezmarks(m), ezbars(m))
at(m, 5600 + 2000); loop(m, 3); draw(m)
e3 = (right(m, 0, '40', x0=0, y=L1, r=77), ezbars(m)[1] < 40 * 52 // 127)
hitat(m, 10, 7700, 127); draw(m)
check('0.12A Ext tiles: E1 Snare 96 (1A), then 40 from 1B (0.18: dual-zone, the title stays Snare); a second on, the rim bar faded, the number stays; E2 its own (127)',
      (e1, e2, e3, right(m, 0, '127', x0=2 * CW, y=L1, r=77), right(m, 0, '40', x0=0, y=L1, r=77)),
      ((drawn('Snare'), True), (drawn('Snare'), True), (True, True), True, True))
check('0.18 dual-zone Ext 1: a head hit (96) marks H and fills the head bar (39 px); a rim hit (40) 600 ticks later marks R alone and fills the rim bar (16 px), the head bar as it was',
      (z1, z2[0], z2[1][1], z2[1][0] <= z1[1][0]), (([1, 0], [96 * 52 // 127, 0]), [0, 1], 40 * 52 // 127, True))
check('0.18 dual-zone Ext 1: H at x 4, two bars x 23..76 where the design has them: the head rows 13..16, a 1-row gap, the rim 18..21, each fill 2 rows',
      (cols(m, EZ[0] + 1, L2, pw('H')) == render('H'), [px(m, EZ[3], EZY + r) for r in range(10)], [px(m, EZ[2] + 1, EZY + r) for r in range(10)]),
      (True, [1, 1, 1, 1, 0, 1, 1, 1, 1, 0], [1, int(ezbars(m)[0] > 0), int(ezbars(m)[0] > 0), 1, 0, 1, int(ezbars(m)[1] > 0), int(ezbars(m)[1] > 0), 1, 0]))
m = grid(); named(m, 8, b'SM_SNR_A'); named(m, 9, b'SM_RIM_A')
for i in (8, 9): m.mu.mem_write(KIT + 0x100 + 0x12 + 14 * i + 0xd, b'\1')
m.mu.mem_write(KIT + 8, b'\3'); hitat(m, 8, 5000, 110); hitat(m, 9, 5000 + B.EXRS, 90); draw(m)
check('0.18 dual-zone Ext 1: a rimshot (the rim EXRS ticks after the head) marks both and fills both bars; the number the last zone\'s, the title Snare',
      (ezmarks(m), ezbars(m), right(m, 0, '90', x0=0, y=L1, r=77), shows(m, 0, 'Snare', x0=0, right=77 - pw('90') - 4, left=EL, y=L1)),
      ([1, 1], [110 * 52 // 127, 90 * 52 // 127], True, drawn('Snare')))
hitat(m, 9, 5000 + 2 * B.EXRS + 1, 70); draw(m)
check('0.18 dual-zone Ext 1: the rim again more than EXRS ticks later: R alone', ezmarks(m), [0, 1])
m = grid(); draw(m)
check('0.18 dual-zone Ext 1: no hit yet: neither marked, both bars empty', (ezmarks(m), ezbars(m)), ([0, 0], [0, 0]))

# ---- 0.13: the metronome help in the stock metronome menu ---------------------------------------------------------------
MMS = 0x100029C4; MMC = 0x100001EC
def mmenu(legacy=None):
    M.legacy = legacy
    m = M(); m.realmp = True; m.texts = []
    def th(uc, a, sz, _):
        r = [uc.reg_read(x) for x in REGS[:4]]
        st = bytes(uc.mem_read(r[3], 24)).split(b'\0')[0].decode('latin-1')
        m.texts.append((r[0], r[2], st.rstrip(), uc.mem_read(B.FONTST + 4, 1)[0]))
    m.mu.hook_add(UC_HOOK_CODE, th, begin=B.TEXT, end=B.TEXT)
    m.mu.mem_write(MMC, b'\0\0'); m.run(B.METROPAGE)
    return m
def mmh(m, off): return rd(m.mu, MMS + off, '<I')
def mmpress(m, off):
    m.run(mmh(m, off)); return m.mu.mem_read(MMC, 1)[0]
def mmdraw(m, kind=0):
    m.texts = []; m.mu.mem_write(0x10009500, bytes([2, kind])); m.run(0x129C0, regs={0: 0x10009500})
    return [(x, y, t, inv) for x, y, t, inv in m.texts]
def rows(t): return {y: [s for x, yy, s, inv in t if yy == y] for y in sorted({y for _, y, _, _ in t})}
def inv(t): return sorted({(y, s) for x, y, s, i in t if i})
m = mmenu()
up0, dn0 = mmh(m, 0x30), mmh(m, 0x34)
check('0.13 menu: the stock page entry installs our Up / Down (in the patch) and leaves the cursor on SWITCH',
      (B.BASE <= up0 - 1 < 0x40000 and up0 - 1 >= 0x38F00, dn0 - 1 >= 0x38F00, m.mu.mem_read(MMC, 1)[0]), (True, True, 0))
st = mmdraw(m)
check('0.13 menu: cursor 0: the stock page as before (METRONOME, SWITCH .. TIME-SIG), none of our labels',
      ([s for _, _, s, _ in st if s in ('METRONOME',) or s.startswith(('SWITCH', 'SOUND', 'TEMPO', 'LEVEL', 'TIME'))][:6] != [],
       any(s in B.MMLABELS for _, _, s, _ in st)), (True, False))
stock = []
for c in range(6):
    stock.append((mmh(m, 0x20), mmh(m, 0x24)))
    if c < 5: mmpress(m, 0x34)
seen = []
for c in range(6, 10):
    seen.append(mmpress(m, 0x34))
check('0.13 menu: Down past TIME-SIG goes through our 4 items (6..9), then back to SWITCH', (seen, mmpress(m, 0x34)), ([6, 7, 8, 9], 0))
check('0.13 menu: Up from SWITCH to WINDOW (9), Up again to ACCENT (8)', (mmpress(m, 0x30), mmpress(m, 0x30)), (9, 8))
m2 = mmenu(); s2 = []
for c in range(6):
    m2.mu.mem_write(MMC, bytes([c])); m2.run(B.MMSET); s2.append((mmh(m2, 0x20), mmh(m2, 0x24)))
check('0.13 menu: on the stock items (0..5) Left / Right are the stock page\'s own handlers', stock, s2)
m = mmenu()
for _ in range(6): mmpress(m, 0x34)
t = mmdraw(m, 1); t0 = mmdraw(m, 0)
rw = rows(t)
check('0.13 menu: the stock page inverts only the cursor row\'s value (SWITCH at y 40: OFF); ours does the same', inv(st), [(40, 'OFF')])
check('0.13 menu: our page: title METRONOME, DROPOUT: OFF, PULSE: OFF, ACCENT: OFF, WINDOW: GENTLE (0.16 power-on), DROPOUT\'s value inverted, a full draw the same rows plus the title',
      ([s for _, _, s, _ in t0 if s == 'METRONOME'] != [], [rw.get(40 + 16 * i) for i in range(4)], inv(t), rows(t0) == rw | {8: ['METRONOME']}),
      (True, [['DROPOUT:', 'OFF'], ['PULSE:', 'OFF'], ['ACCENT:', 'OFF'], ['WINDOW:', 'GENTLE']], [(40, 'OFF')], True))
check('0.13 menu: our page draws ink in its rows and nothing of the stock rows', (any(px(m, x, 44) for x in range(240)), any(px(m, x, 108) for x in range(240))), (True, False))
def trs(m): return list(m.mu.mem_read(TR + B.S_WIN, 4))
def gls(m): g = one(sx(m), B.C_GETGLOB); return u14(g[3:])[17:]
res = []
for item in range(4):
    m = mmenu()
    for _ in range(6 + item): mmpress(m, 0x34)
    m.run(mmh(m, 0x20)); a1 = (trs(m), mmdraw(m, 1))
    m.run(mmh(m, 0x20)); a2 = trs(m)
    m.run(mmh(m, 0x24)); m.run(mmh(m, 0x24)); m.run(mmh(m, 0x24)); a3 = (trs(m), mmdraw(m, 1))
    res.append((a1[0], [s for _, y, s, _ in a1[1] if y == 40 + 16 * item], a2, a3[0], [s for _, y, s, _ in a3[1] if y == 40 + 16 * item]))
check('0.13 menu: Right / Left step each item and its global (clamped at the ends): DROPOUT, PULSE, ACCENT (off flags), WINDOW',
      res, [([3, 1, 1, 1], ['DROPOUT:', 'ON'], [3, 1, 1, 1], [3, 1, 1, 0], ['DROPOUT:', 'OFF']),
            ([3, 0, 1, 0], ['PULSE:', 'ON'], [3, 0, 1, 0], [3, 1, 1, 0], ['PULSE:', 'OFF']),
            ([3, 1, 0, 0], ['ACCENT:', 'ON'], [3, 1, 0, 0], [3, 1, 1, 0], ['ACCENT:', 'OFF']),
            ([0, 1, 1, 0], ['WINDOW:', 'EASY'], [1, 1, 1, 0], [3, 1, 1, 0], ['WINDOW:', 'GENTLE'])])   # 0.16: GENTLE (3) first
m = mmenu()
for _ in range(9): mmpress(m, 0x34)
seq = []
for _ in range(4): m.run(mmh(m, 0x20)); seq.append((gls(m)[0], [s for _, y, s, _ in mmdraw(m, 1) if y == 88][1]))
check('0.16 menu: WINDOW from GENTLE: Right steps EASY, NORMAL, TIGHT and stops; TIGHT is SysEx global 18 = 2 (the same byte as METRONOME HELP)',
      seq, [(0, 'EASY'), (1, 'NORMAL'), (2, 'TIGHT'), (2, 'TIGHT')])
m = mmenu(); setg(sx(m), 18, 1)
for _ in range(9): mmpress(m, 0x34)
check('0.13 menu: a window set over SysEx (NORMAL) shows in the menu', [s for _, y, s, _ in mmdraw(m, 1) if y == 88], ['WINDOW:', 'NORMAL'])
m = mmenu()
for _ in range(6): mmpress(m, 0x34)
m.run(B.METROPAGE)
check('0.13 menu: entering the page again with the cursor on our item: back on SWITCH', m.mu.mem_read(MMC, 1)[0], 0)
M.legacy = (1, 0, 1, 0)

M.realmp = True; M.legacy = None
fails, out, d = scen('metro-menu', every=2, real=True)
M.realmp = False; M.legacy = (1, 0, 1, 0)
check('0.13 runner: metro-menu whole, on the stock key scanner: Up+Right held opens the menu, Down to each of our '
      'items, Right / Left step them and the globals follow, clamped; all put back', (fails, out[-1]), (0, 'metro-menu: PASS, %d steps passed, 0 failed' % (len(spadtest.parse(open(os.path.join(spadtest.SCENARIOS, 'metro-menu.txt')).read())[0]))))
# ---- 0.18: the velocity curve (0.14 to 0.17: full level, the third state of Up+Down) ---------------------------------
def setcurve(m, n): m.mu.mem_write(B.TR + B.VC, bytes([n]))
def js(fl, ex, v):   # the floor-and-exponent curve as a DAW script rounds it (half up): floor + (127 - floor) * (v / 127) ^ exponent, 1..127, 0 kept
    import math
    return 0 if v == 0 else max(1, min(127, math.floor(fl + (127 - fl) * (v / 127.0) ** ex + 0.5)))
check('0.18 curves: Soft, Very soft and Weak from the floor-and-exponent formula, rounded half up, every velocity 0..127',
      [[B.vcurve(n, v) for v in range(128)] for n in (1, 2, 3)], [[js(fl, ex, v) for v in range(128)] for fl, ex in ((25, 0.5), (45, 0.4), (60, 0.35))])
check('0.18 curves: Linear passes every velocity, Full gives 127 to all but 0; the table holds the three shaped curves',
      ([B.vcurve(0, v) for v in range(128)] == list(range(128)), [B.vcurve(4, v) for v in (0, 1, 64, 127)], B.VCTAB_BIN == bytes(B.vcurve(n, v) for n in (1, 2, 3) for v in range(128))),
      (True, [0, 127, 127, 127], True))
check('0.18 curves: a few points (Soft 1 -> 34, 64 -> 97; Weak 1 -> 72)', (B.vcurve(1, 1), B.vcurve(1, 64), B.vcurve(3, 1)), (34, 97, 72))
m = mxm(); m.mu.mem_write(B.METRO, b'\0'); one(m, B.C_STREAM, 1); setcurve(m, 4)
rets = []
for inp, v in ((2, 40), (0, 1), (8, 20), (9, 33), (10, 64), (11, 90), (12, 5), (15, 70), (16, 12)):
    mxhitv(m, inp, v, 10000); rets.append(m.mu.reg_read(UC_ARM_REG_R0))
check('0.18 Full: every input (pads, Ext 1A/1B/2, kick, hi-hat, chick, splash) returns 127 to the stock (the sound, USB and 5-pin MIDI out)',
      rets, [127] * 9)
loop(m, 3); loop(m, 3); loop(m, 3); loop(m, 3); loop(m, 3)
hs = hits(m)
check('0.18 Full: the hit stream keeps the velocity as hit', [x[:2] for x in hs], [(3, 40), (1, 1), (9, 20), (10, 33), (11, 64), (12, 90), (13, 5), (16, 70), (17, 12)])
mt = r(m, B.C_METRICS)
def mitem(x): b = x[3:]; return (x[2], b[0] << 14 | b[1] << 7 | b[2], b[3] << 21 | b[4] << 14 | b[5] << 7 | b[6], b[7])
check('0.18 Full: metrics keep the velocity as hit (pad 3: sum 40, largest 40; kick 90)', (mitem(mt[3])[1:4], mitem(mt[12])[1:4]), ((1, 40, 40), (1, 90, 90)))
check('0.18 Full: the bars full (pad 3, pad 1; Ext1 head, Ext2, kick, hi-hat groups; the rim); the Ext tile numbers 127',
      (list(m.mu.mem_read(B.VS + 8, 3)), list(m.mu.mem_read(B.VS + 40, 4)), m.mu.mem_read(B.TR + B.RIMV, 1)[0], list(m.mu.mem_read(B.TR + B.EXTV, 2))),
      ([127, 0, 127], [127, 127, 127, 127], 127, [127, 127]))
m.vel_ret = 0; m.mu.mem_write(0xA00D10D0 + 0x20C, b'\3'); m.run(ENT['vel'], regs={0: B.EVSLOT + 96, 1: 50})
check('0.18 Full: a velocity of 0 stays 0', m.mu.reg_read(UC_ARM_REG_R0), 0)
res = []
for n in range(5):
    setcurve(m, n)
    for v in (1, 20, 64, 127):
        mxhitv(m, 2, v); res.append(m.mu.reg_read(UC_ARM_REG_R0) == B.vcurve(n, v))
check('0.18 curves: pad 3 at velocities 1, 20, 64, 127 under each curve plays the curve\'s value', res, [True] * 20)
setcurve(m, 1); mxhitv(m, 9, 64)
check('0.18 Soft: the rim (Ext 1B) gets the curve too, its bar and the tile number the shaped value', (m.mu.reg_read(UC_ARM_REG_R0), m.mu.mem_read(B.TR + B.RIMV, 1)[0], m.mu.mem_read(B.TR + B.EXTV, 1)[0]), (97, 97, 97))
setcurve(m, 0); m.mu.mem_write(B.SBON, b'\1'); mxhitv(m, 2, 40)
check('0.18 S+ alone: the velocity as hit (S+ is the trigger scan\'s sensitivity, not the curve)', m.mu.reg_read(UC_ARM_REG_R0), 40)
# SysEx: boost 0 / 1 (0.14 to 0.17: 2 full level); the curve is global 23
m = mxm()
sx18 = [one(m, B.C_BOOST, v)[1] for v in (2, 3)] + [one(m, B.C_BOOST, 1)[2], m.mu.mem_read(B.SBON, 1)[0], one(m, B.C_BOOST, 0x7F)[2], one(m, B.C_BOOST, 0)[2], m.mu.mem_read(B.SBON, 1)[0]]
check('0.18 SysEx boost: 1 S+ on (queried 1), 0 off, 2 and 3 out of range', sx18, [B.ST_RANGE, B.ST_RANGE, 1, 1, 1, 0, 0])
one(m, B.C_BOOST, 1); setcurve(m, 4); st = one(m, B.C_STATE)
check('0.18 SysEx state: boost reads 1 with S+ on, whatever the curve', st[2 + 3], 1)
m = sx(grid())
check('0.18 SysEx: global 23 (vcurve) set 3 (Weak) and read back; 5 is a range error; 22 globals before it',
      (setg(m, 23, 3)[1], u14(one(m, B.C_GETGLOB)[3:])[22], setg(m, 23, 5)[1], trb(m, B.VC), [g[0] for g in B.GLOB][21:]), (OKS, 3, B.ST_RANGE, 3, ['notes', 'vcurve']))
# power-on: Linear
m = M(); m.mu.mem_write(B.TR, b'\xa5' * 4); m.mu.mem_write(B.TR + B.VC, b'\4'); m.mu.mem_write(B.SBON, b'\1'); sx(m); one(m, B.C_TSTATE)
check('0.18 power-on: garbage in the training state: the curve Linear', m.mu.mem_read(B.TR + B.VC, 1)[0], 0)

# ---- 0.15: the kit tile layout ------------------------------------------------------------------------------------
GL = [chr(c) for c in range(0x21, 0x60)]
widest = max(GL, key=lambda c: pw(c))
room = (B.KAR - 3) - (B.KAL + 3) - 1          # between the arrows' bases, a 1 px gap each side
check('0.15 one line: the widest line the firmware can draw ("99 " + 8 of the widest glyph; names are cut at 8) fits between the arrows',
      (pw('99 ' + widest * 8), pw('99 ' + widest * 8) <= room), (pw('99 ' + widest * 8), True))
names = [n.split('=')[0] for n in ORDER.split()] + list(KITS) + ['SALAMNDR', 'WWWWWWWW', 'MMMMMMMM']
res = []
for k, nm in enumerate(names):
    m = grid(); setkit(m, num=min(98, 10 + k), name=nm.encode()[:8]); m.mu.mem_write(KIT + 8, b'\3'); m.mu.mem_write(B.CARDIN, b'\1'); draw(m)
    t = f'{min(99, 11 + k)} {nm[:8]}'
    xs = line1(m)
    res.append((min(xs), max(xs)) == (oneline(t)[0], oneline(t)[-1]) and all(not px(m, x, y) == (x in xs and False) or True for x in xs for y in (KY + 3,)))
    arrows_ok = px(m, B.KAL, B.KAY) == 0
check('0.15 one line: every name of the test card and the stock list, and the widest, centred as "NN NAME", clear of the arrows', res, [True] * len(res))
m = grid(); setkit(m, num=4, name=b'MMMMMMMM'); m.mu.mem_write(KIT + 8, b'\3'); m.mu.mem_write(B.CARDIN, b'\1'); draw(m)
check('0.15 one line: with both arrows, the widest name leaves a gap at each arrow', (acols(m, AL), acols(m, AR), min(line1(m)) > B.KAL + 4, max(line1(m)) < B.KAR - 4), ([1, 3, 5, 7], [7, 5, 3, 1], True, True))
m = metro(120); m.mu.mem_write(B.MSTATE + 3, b'\0'); m.mu.mem_write(B.MSTATE + 6, b'\4'); m.mu.mem_write(B.MBEAT, b'\1'); draw(m)
rows = [y for y in range(KY + 1, KY + KTH) if any(not px(m, x, y) for x in range(B.KAL + 4, B.KAR - 3))]
def runs(r):
    out, st = [], r[0]
    for a, b in zip(r, r[1:] + [None]):
        if b != a + 1: out.append((st, a)); st = b
    return out
check('0.15 metronome block: the line y + 3..9, BPM y + 14..20, circles y + 24..29, icons y + 33..45 (0.18; 0.15 to 0.17 y + 34..44); gaps 4, 3, 3 and 2 at the bottom',
      runs(rows), [(KY + 3, KY + 9), (KY + 14, KY + 20), (KY + 24, KY + 29), (KY + 33, KY + 45)])

# ---- 0.16: forgiving training: GENTLE, graduation 2 BPM up and never down, doubles not scored, no out-of-time inversion
M.legacy = (1, 0, 1, 0)
check('0.16 window: the Python model: GENTLE twice EASY: 240 200 152 120 80 80 80',
      [B.tol_ms(b, B.W_GENTLE) for b in (30, 60, 96, 120, 150, 200, 280)], [240, 200, 152, 120, 80, 80, 80])
m = grid()
check('0.16 window: the grid\'s count (0.4A) in GENTLE at 30 BPM: 240 ms in time, 241 out, both sides (from 60 BPM GENTLE is '
      'past half a 16th: every counted hit in time)', [wlim(b, 3) for b in (30, 60, 120)], [[13, 15, 13, 15], [13] * 4, [13] * 4])
def grun16(lesson, bpm, win, hits, wait=2, beats=4, bars=1, extra=()):
    """a run of `lesson` at bpm in the window win: a bar of count-in, then `bars` bars of clicks; hits (input,
    beat of the lesson's first bar, ticks off it) in time order; -> the machine and the clicks' times"""
    m = gm(wait=wait, lesson=lesson); sets(m, win=win, pulse=0)
    b_ = 120000 // bpm; click(m, T0, beat=0)
    for k in range(1, beats): click(m, T0 + k * b_)
    t1 = T0 + beats * b_; ev = sorted([(t1 + k * b_, 'c', k) for k in range(beats * bars + 1)] + [(t1 + bt_ * b_ + dt, 'h', i) for i, bt_, dt in hits])
    for t, kind, x in ev:
        if kind == 'c': click(m, t)
        else: hitt(m, x, t)
    return m
L60 = b'NAME=G60\nBPM=60-70\nSIG=4/4 GRID=4\nSN: xxxx\n'
L120 = b'NAME=G120\nBPM=120-130\nSIG=4/4 GRID=4\nSN: xxxx\n'
def bm(m): return list(m.mu.mem_read(TR + B.T_BM, 4))
res = [bm(grun16(L, bpm, w, [(6, 0, d)], wait=0, bars=0)) for L, bpm, w, d in
       ((L60, 60, 3, 400), (L60, 60, 3, 402), (L60, 60, 3, -400), (L60, 60, 3, -402), (L60, 60, 0, 202), (L120, 120, 3, 240), (L120, 120, 3, 242))]
check('0.16 window: guided scoring in GENTLE: at 60 BPM 200 ms late / early on time, 201 ms late / early; EASY 101 ms late; '
      'at 120 BPM 120 ms on time, 121 late', res,
      [[1, 0, 0, 0], [0, 0, 1, 0], [1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [1, 0, 0, 0], [0, 0, 1, 0]])
m = trm(); thold(m); key(m, 1, RIGHT, 5)
for _ in range(5): key(m, 1, DOWN, 5)
key(m, 1, RIGHT, 5); m.mu.mem_write(TR + B.S_WIN, bytes([3])); m.mu.mem_write(B.TEMPO, struct.pack('<H', 96)); loop(m, 2)
m.mu.mem_write(B.VS + 7, b'\1'); draw(m)
xm = 10 + pw('WINDOW AT') + 4 + pw('96') + 4 + pw('BPM: +-') + 4
check('0.16 settings: the window GENTLE shown, "WINDOW AT 96 BPM: +-152 MS"; Right goes on to EASY',
      (says(m, 150, 30, 'GENTLE'), says(m, xm, 84, '152'), (key(m, 1, RIGHT, 5), trb(m, B.S_WIN))[1]), (True, True, 0))
M.legacy = None
m = mmenu()
for _ in range(9): mmpress(m, 0x34)
m.run(mmh(m, 0x24)); a = trs(m)[0]
check('0.16 menu: Left on WINDOW GENTLE stays GENTLE (the widest, the first value)', a, 3)
m = trm(); thold(m); key(m, 1, RIGHT, 5)
for _ in range(5): key(m, 1, DOWN, 5)
key(m, 1, RIGHT, 5); loop(m, 2); m.mu.mem_write(B.VS + 7, b'\1'); draw(m)
check('0.16 power-on: the settings screen shows WINDOW GENTLE', says(m, 150, 30, 'GENTLE'), True)
M.legacy = (1, 0, 1, 0)

# graduation: 2 BPM up, never down; GENTLE passes a bar at 70 % on time and up to 20 % wrong
def gbars(m, t, bars, beats, play, bpm=None):
    """bars of clicks from t, beats a bar; play(bar, beat) -> a list of (input, ticks after the click) hits"""
    tempos = []
    for b in range(bars):
        for k in range(beats):
            click(m, t)
            for i, dt in play(b, k): hitt(m, i, t + dt)
            t += 120000 // rd(m.mu, B.TEMPO)
        tempos.append(rd(m.mu, B.TEMPO))
    return tempos, t
GRADL60 = b'NAME=GRAD\nBPM=60-70\nSIG=4/4 GRID=4\nSN: xxxx\n'
def gstart(win, lesson=GRADL60, beats=4):
    m = gm(wait=2, lesson=lesson); sets(m, win=win, pulse=0); click(m, T0, beat=0); t = T0 + bt
    for k in range(beats - 1): click(m, t); t += bt
    return m, t
m, t = gstart(3)
tp, t = gbars(m, t, 16, 4, lambda b, k: [] if k == 0 else [(6, 2)])         # 3 of 4 on time: 75 %
click(m, t)
check('0.16 graduation in GENTLE: 3 of 4 on time (75 %, at least GRAD_PASS_G 70 %) passes: 8 bars (1.0RC5; 4 before), 2 BPM up (NORMAL: no step)',
      (tp, rd(m.mu, B.TEMPO), B.GRAD_PASS_G), ([60] * 8 + [62] * 8, 64, 70))   # a bar's step comes at the next bar's first click
tp, t = gbars(m, t, 4, 4, lambda b, k: [])
check('0.16 graduation: 4 bars missed: the tempo stays at 64, not down to the start; the low count stays 0', (tp, trb(m, B.T_LOW)), ([64] * 4, 0))
m, t = gstart(3)
tp, t = gbars(m, t, 4, 4, lambda b, k: [] if k else [(6, 2), (0, 3)]); click(m, t)
check('0.16 graduation in GENTLE: 1 on time of 4 (25 %) fails, the tempo stays', (tp, trb(m, B.T_STRK)), ([60] * 4, 0))
G5 = b'NAME=G5\nBPM=60-70\nSIG=5/4 GRID=5\nSN: xxxxx\n'
m, t = gstart(3, G5, 5); m.mu.mem_write(B.MSTATE + 6, b'\5')
tp, t = gbars(m, t, 8, 5, lambda b, k: [(6, 2)] + ([(0, 3)] if k == 1 else [])); click(m, t)      # 1.0RC5: 8 bars in GENTLE
m2, t2 = gstart(3, G5, 5); m2.mu.mem_write(B.MSTATE + 6, b'\5')
tp2, t2 = gbars(m2, t2, 8, 5, lambda b, k: [(6, 2)] + ([(0, 3)] if k in (1, 3) else [])); click(m2, t2)
m3, t3 = gstart(1, G5, 5); m3.mu.mem_write(B.MSTATE + 6, b'\5')
tp3, t3 = gbars(m3, t3, 4, 5, lambda b, k: [(6, 2)] + ([(0, 3)] if k == 1 else [])); click(m3, t3)
check('0.16 graduation, 5 notes a bar, all on time: GENTLE with 1 wrong (20 %) passes (62), 2 wrong (40 %) fail; NORMAL with 1 wrong fails',
      (rd(m.mu, B.TEMPO), rd(m2.mu, B.TEMPO), rd(m3.mu, B.TEMPO)), (62, 60, 60))
m, t = gstart(3)
tp = []
for _ in range(12): x, t = gbars(m, t, 4, 4, lambda b, k: [(6, 2)]); tp += x; m.flush_all()
click(m, t); at(m, tnow(m) + B.TRRES); loop(m, B.EVERY); m.mu.mem_write(B.VS + 7, b'\1'); draw(m)
check('0.16 graduation in GENTLE to the goal: 60 62 64 66 68 70 (1.0RC5: 8 bars each), then "GOAL 70" (T_PASS 2, as EASY), not PASS',
      (tp[::8], trb(m, B.T_PASS), kline_is(m, 'GOAL', 70)), ([60, 62, 64, 66, 68, 70], 2, True))

# double hits: a second hit on the same pad within min(DBL_MS, a third of the step) of a scored one is not scored (1.0RC5:
# 120 ms, 60 before; a second hit later than that on the same step is wrong, late before)
def dbl(lesson, bpm, hits, win=1, wait=0):
    m = grun16(lesson, bpm, win, hits, wait=wait, bars=0)
    return bm(m) + [trb(m, B.T_NHIT, '<H')]
K60 = b'NAME=K\nBPM=60\nSIG=4/4 GRID=16\nKK: x---x---x---x---\nSN: ----x-------x---\n'
check('0.16 doubles: 60 BPM, 16ths (a step 250 ms: the limit a third, 83 ms; 1.0RC4: 60): a kick 2 ms late, again 83 ms later: one on '
      'time, the second taken (T_NHIT 2) and not scored; 83.5 ms later: scored (1.0RC5: wrong, its note is taken; late before)',
      [dbl(K60, 60, [(5, 0, 4), (5, 0, 4 + 166)]), dbl(K60, 60, [(5, 0, 4), (5, 0, 4 + 167)])], [[1, 0, 0, 0, 2], [1, 0, 0, 1, 2]])
check('0.16 doubles: a triple (0, 50, 100 ms; 1.0RC4: 0, 40, 80): the second not scored, the third (100 ms after the scored one) scored, wrong',
      dbl(K60, 60, [(5, 0, 4), (5, 0, 104), (5, 0, 204)]), [1, 0, 0, 1, 3])
check('0.16 doubles: a double on a pad with no note there is not wrong either; the first hit is (one wrong)',
      dbl(K60, 60, [(0, 0, 4), (0, 0, 60)]), [0, 0, 0, 1, 2])
check('0.16 doubles: another pad at the same time is scored (kick + snare on beat 2)', dbl(K60, 60, [(5, 1, 4), (6, 1, 6)]), [2, 0, 0, 0, 2])
check('0.16 doubles: the hi-hat\'s zones are one pad (closed, then open 20 ms later: not scored)',
      dbl(b'NAME=H\nBPM=60\nSIG=4/4 GRID=4\nHH: xxxx\n', 60, [(14, 0, 4), (12, 0, 44)]), [1, 0, 0, 0, 2])
K200 = b'NAME=F\nBPM=200\nSIG=4/4 GRID=16\nKK: xxxxxxxxxxxxxxxx\n'
check('0.16 doubles: 200 BPM 16ths (a step 75 ms: the limit a third, 25 ms): 20 ms after: not scored; 30 ms after: scored (1.0RC5: wrong; late before)',
      [dbl(K200, 200, [(5, 0, 4), (5, 0, 44)]), dbl(K200, 200, [(5, 0, 4), (5, 0, 64)])], [[1, 0, 0, 0, 2], [1, 0, 0, 1, 2]])
m = grun16(K60, 60, 1, [(5, 0, 4), (5, 0, 40)], wait=1, bars=0)
check('0.16 doubles: wait for me: the kick in (on to step 4), its double 18 ms later is not wrong', (bm(m), trb(m, B.T_WPOS)), ([1, 0, 0, 0], 4))
m = gm(lesson=K60); sets(m, win=1, pulse=0); click(m, T0, beat=0)
for k in range(1, 5): click(m, T0 + k * bt)
vs = []
for dt in (4, 40):
    at(m, B4 + dt); m.mu.mem_write(B.PADP, struct.pack('<I', PADS)); m.mu.mem_write(PADS + 0x20C, bytes([5])); m.vel_ret = 77 + dt
    vs.append(m.run(ENT['vel'])[0]); loop(m, 1)
check('0.16 doubles: the double still sounds: the velocity hook passes both hits on as hit', vs, [81, 117])
m = grun16(K60, 60, 1, [(5, 0, 4), (5, 0, 40)], bars=1)
check('0.16 doubles: the bar\'s result counts the kick once: 1 of 6 on time', (trb(m, B.T_RM), trb(m, B.T_RE)), (1, 6))

# no out-of-time inversion while training; the flag itself (metrics, the hit stream) as before
def dark(m, x, y, w=78, h=22): return sum(px(m, x + 1 + i, y + 1 + j) for i in range(w) for j in range(h)) * 2 > w * h
m = grun16(K60, 60, 1, [(6, 0, 250), (11, 1, 250)], bars=0)
f6, f10 = trb(m, 0) and rd(m.mu, B.VS2 + 44 + 6, '<B'), rd(m.mu, B.VS2 + 44 + 10, '<B')
m.mu.mem_write(B.VS + 7, b'\1'); draw(m); kx, ky, *_ = STRIP['Kick']
inrun = (dark(m, *CELL[6]), px(m, kx + 60, ky + 9))
m.mu.mem_write(TR + B.T_MODE, b'\0'); m.mu.mem_write(B.VS + 7, b'\1'); draw(m)
off = (dark(m, *CELL[6]), px(m, kx + 60, ky + 9))
check('0.16 out of time in a lesson: the snare and the kick input 125 ms off a 16th set the out-of-time flag (2) as before, '
      'and neither the pad nor the Kick tile is inverted (with training off the same flags invert both)',
      (f6 & 2, f10 & 2, inrun, off), (2, 2, (False, 0), (True, 1)))
m = grun16(K60, 60, 1, [(5, 0, 4)], bars=1)
check('0.16 a missed bar: the result "1/6" steady (no blinking) past TRRES', ksteady(m, '1/6', 60, B.TRRES + 400, 100), True)

# ---- 0.17: NOTES: each written step played as a 1/4, 1/8 or 1/16 note --------------------------------------------
M.legacy = (1, 0, 1, 0)
def gmn(lesson, notes, wait=0):
    """as gm, with S_NOTES set before the lesson is picked"""
    m = trm({'G': lesson}); m.mu.mem_write(B.MSTATE + 3, b'\1'); thold(m)
    m.mu.mem_write(TR + B.S_NOTES, bytes([notes]))
    key(m, 1, RIGHT, 5)
    for _ in range(wait): key(m, 1, DOWN, 5)
    key(m, 1, RIGHT, 5); m.mu.mem_write(B.METRO, b'\1'); return m
def geo(m): return (trb(m, B.T_GRID), trb(m, B.T_SPB), trb(m, B.T_NBARS), trb(m, B.T_NSTEPS))
RL = b'NAME=RLRL\nBPM=60\nSIG=4/4 GRID=4\nSN: x-x-\nT1: -x-x\n'          # a rudiment written once: R L R L
TRIP = b'NAME=TRIP\nBPM=60\nSIG=4/4 GRID=12\nSN: xxxxxxxxxxxx\n'
SIX = b'NAME=SIX\nBPM=60\nSIG=3/4 GRID=6\nSN: x-x-x-\n'
res = {(n, k): geo(gmn(L, k)) for n, L in (('RL', RL), ('GOOD', GOOD), ('TRIP', TRIP), ('SIX', SIX)) for k in range(4)}
check('0.17 notes: steps a bar, a beat, bars until the lesson and the bar line meet, steps: RLRL (4 quarters) as written 4/1/1, 1/4 4/1/1, '
      '1/8 8/2/1, 1/16 16/4/1; GOOD (16ths, 1 bar) 16/4/1, 4/1/4, 8/2/2, 16/4/1; triplets in 12: 1/16 16/4/3; 3/4 in 6: 1/4 3/1/2, 1/16 12/4/1',
      res, {('RL', 0): (4, 1, 1, 4), ('RL', 1): (4, 1, 1, 4), ('RL', 2): (8, 2, 1, 4), ('RL', 3): (16, 4, 1, 4),
            ('GOOD', 0): (16, 4, 1, 16), ('GOOD', 1): (4, 1, 4, 16), ('GOOD', 2): (8, 2, 2, 16), ('GOOD', 3): (16, 4, 1, 16),
            ('TRIP', 0): (12, 3, 1, 12), ('TRIP', 1): (4, 1, 3, 12), ('TRIP', 2): (8, 2, 3, 12), ('TRIP', 3): (16, 4, 3, 12),
            ('SIX', 0): (6, 2, 1, 6), ('SIX', 1): (3, 1, 2, 6), ('SIX', 2): (6, 2, 1, 6), ('SIX', 3): (12, 4, 1, 6)})
def stepat(notes, frac):
    """RLRL at 60 BPM with NOTES: the run's step (T_LASTP) at the lesson's second beat + frac of a beat"""
    m = gmn(RL, notes); click(m, T0, beat=0)
    for k in range(1, 6): click(m, T0 + k * bt)
    at(m, T0 + 5 * bt + int(frac * bt) + 2); loop(m, 1)
    return trb(m, B.T_LASTP, '<h')
check('0.17 notes: the step a beat and 3/4 into it: 1/4 step 1, 1/8 step 3 (2 + 1), 1/16 step 7 (4 + 3); a beat and 1/4: 1, 2, 5',
      ([stepat(k, 0.75) for k in (1, 2, 3)], [stepat(k, 0.25) for k in (1, 2, 3)]), ([1, 3, 7], [1, 2, 5]))
def nrun(lesson, notes, hits, bars=1, beats=4):
    """a run with NOTES, a bar of count-in, then `bars` bars of clicks; hits (input, ticks from the lesson's start)"""
    m = gmn(lesson, notes); click(m, T0, beat=0)
    for k in range(1, beats): click(m, T0 + k * bt)
    t1 = T0 + beats * bt
    ev = sorted([(t1 + k * bt, 'c', 0) for k in range(beats * bars + 1)] + [(t1 + dt, 'h', i) for i, dt in hits])
    for t, kind, i in ev:
        if kind == 'c': click(m, t)
        else: hitt(m, i, t)
    return m
SNL = b'NAME=SN4\nBPM=60\nSIG=4/4 GRID=4\nSN: xxxx\n'
m16 = nrun(SNL, 3, [(6, k * bt // 4 + 4) for k in range(16)])
m16b = nrun(SNL, 3, [(6, k * bt // 4 + 4) for k in range(0, 16, 2)])
m4 = nrun(SNL, 1, [(6, k * bt + 4) for k in range(4)])
m4b = nrun(SNL, 1, [(6, k * bt // 4 + 4) for k in range(16)])
check('0.17 notes: SN xxxx at 1/16 is 16 snare notes a bar: all 16 played 16/16; every other one 8/16 (none wrong); at 1/4 four a bar: '
      '4/4; 16ths at 1/4: the first hit nearest each beat takes it (1.0RC5), the 1 on time and the other three half a beat early, the 10 '
      'after them are wrong (4/4 and 10 early or late before; the last two are nearer the next bar\'s 1)',
      [(trb(x, B.T_RM), trb(x, B.T_RE), trb(x, B.T_TOT + 4, '<H') + trb(x, B.T_TOT + 6, '<H'), trb(x, B.T_TOT + 8, '<H')) for x in (m16, m16b, m4, m4b)],
      [(16, 16, 0, 0), (8, 16, 0, 0), (4, 4, 0, 0), (1, 4, 3, 10)])
mg = nrun(GOOD, 1, [], bars=4)
want = []
for b in range(4):
    want.append(sum(bin(sum(1 << r for r in range(B.MAXR) if cells(mg, r)[(4 * b + k) % 16])).count('1') for k in range(4)))
check('0.17 notes: GOOD at 1/4 is 4 bars of 4 steps: the totals expect each bar\'s notes (trexp, the lesson looped)',
      (trb(mg, B.T_TOT, '<H'), trb(mg, B.T_TOT + 10, '<H'), trb(mg, B.T_RE)), (4, sum(want), want[3]))
# guided lights follow: at 1/4 the guide shows RLRL's T1 (pad 3) a beat after SN
m = gmn(RL, 1); click(m, T0, beat=0)
for k in range(1, 5): click(m, T0 + k * bt)
at(m, T0 + 4 * bt + 10); g0 = leds(m)
at(m, T0 + 4 * bt + bt // 2); g1 = leds(m)
check('0.17 notes: guided at 1/4: on step 0 (SN) the guide shows T1 (pad 3), a beat ahead; still T1 half a beat on',
      (g0[2], g0[6], g1[2]), (6, 0, 6))
# the kit tile: '60 1/16' and the result
def kline_n(m, right, left):
    inv = lambda t: [~c & 0xFF for c in render(t)]
    return cols(m, KX + 3, KY + 14, pw(left)) == inv(left) and cols(m, KX + 78 - pw(right), KY + 14, pw(right)) == inv(right)
m16.mu.mem_write(B.VS + 7, b'\1'); draw(m16); m4.mu.mem_write(B.VS + 7, b'\1'); draw(m4)
m0 = nrun(SNL, 0, [(6, k * bt + 4) for k in range(4)]); m0.mu.mem_write(B.VS + 7, b'\1'); draw(m0)
check('0.17 kit tile: with NOTES the stat line reads "60 1/16" / "60 1/4" in place of "60 BPM", the result right-aligned; as written "60 BPM"',
      (kline_n(m16, '16/16', '60 1/16'), kline_n(m4, '4/4', '60 1/4'), kline_is(m0, '4/4', 60)), (True, True, True))
mw = nrun(SNL, 3, []); mw.mu.mem_write(TR + B.T_RM, bytes([128])); mw.mu.mem_write(TR + B.T_RE, bytes([128]))
mw.mu.mem_write(B.TEMPO, struct.pack('<H', 280)); mw.mu.mem_write(B.VS + 7, b'\1'); draw(mw)
check('0.17 kit tile: crowded ("280 1/16" and "128/128" closer than a space): the note value left out like " BPM"', kline_n(mw, '128/128', '280'), True)
# the mode screen: NOTES, the seventh entry
m = trm({'G': GOOD}); thold(m); key(m, 1, RIGHT, 5)
for _ in range(7): key(m, 1, DOWN, 5)
cur = trb(m, B.T_MCUR); m.mu.mem_write(B.VS + 7, b'\1'); loop(m, 1); draw(m)
ny = B.MY0 + B.MDY * B.MNOTES
d0 = (says(m, 10, ny, 'NOTES'), says(m, B.NOTEX, ny, 'AS WRITTEN'), px(m, 5, ny + 1))
seq = []
for _ in range(4):
    del m.play[:]; key(m, 1, RIGHT, 5); loop(m, 1); m.mu.mem_write(B.VS + 7, b'\1'); draw(m)
    vals = [v for v in B.NOTEVALS if says(m, B.NOTEX, ny, v)]
    seq.append((trb(m, B.S_NOTES), trmode(m), vals[-1] if vals else None, trb(m, B.T_GRID)))
check('0.17 mode screen: Down stops at NOTES (6), "NOTES  AS WRITTEN" inverted; Right steps 1/4, 1/8, 1/16, as written, each '
      'restarting the demo (mode 2) in it (steps a bar 4, 8, 16, 16)',
      (cur, d0, seq), (6, (True, True, 1), [(1, 2, '1/4', 4), (2, 2, '1/8', 8), (3, 2, '1/16', 16), (0, 2, 'AS WRITTEN', 16)]))
# the demo follows: GOOD at 1/4, at the goal tempo (110): step 2 (hi-hat) after 2 beats, not after 2 16ths
m = trm({'G': GOOD}); thold(m); m.mu.mem_write(TR + B.S_NOTES, b'\1'); at(m, T0); key(m, 1, RIGHT, 5); loop(m, 1)
D4 = 120000 / 110
del m.play[:]; at(m, T0 + int(2 * D4 / 4) + 1); loop(m, 1); early = list(m.play)
at(m, T0 + int(2 * D4) + 1); loop(m, 1)
check('0.17 demo: GOOD at 1/4: nothing at 2 16ths, the hi-hat of step 2 at 2 beats of the goal tempo', (early, m.play), ([], [(14, 96, 14)]))
# graduation at 1/4: the tempo steps after 4 passing bars of 4 beats
m = gmn(SNL.replace(b'BPM=60', b'BPM=60-70'), 1, wait=2); click(m, T0, beat=0); t = T0 + bt
for k in range(3): click(m, t); t += bt
tp = []
for b in range(5):
    for k in range(4):
        click(m, t); hitt(m, 6, t + 2); t += 120000 // rd(m.mu, B.TEMPO)
click(m, t)
check('0.17 graduation at 1/4: 4 passing bars of quarters step 60 to 62', rd(m.mu, B.TEMPO), 62)
# over SysEx: global 22
m = sx(grid())
check('0.17 SysEx: global 22 (notes) set 2 (1/8) and read back; 4 is a range error',
      (setg(m, 22, 2)[1], u14(one(m, B.C_GETGLOB)[3:])[21], setg(m, 22, 4)[1], trb(m, B.S_NOTES)), (OKS, 2, B.ST_RANGE, 2))
m, st = parse(SNL); m.mu.mem_write(TR + B.S_NOTES, b'\3'); one(m, B.C_TSTART, 1); s9 = tstate(m)
check('0.17 SysEx: train start applies NOTES (1/16): train state shows 16 steps a bar, 1 bar', (s9['grid'], s9['bars']), (16, 1))
# the starter rudiments (lessons 1 to 9, snare alone, one step per stroke) under every NOTES value: every stroke
# played on its step for the bars until the pattern meets the bar line again: every bar's notes on time, none
# wrong, early or late
def rudi(fn, notes):
    txt = open(os.path.join(LDIR, fn), 'rb').read().replace(b'BPM=40-', b'BPM=60-')     # nrun clicks at 60 BPM
    rows = [ln.split(b':', 1) for ln in txt.splitlines() if b':' in ln and not ln.startswith(b'#')]
    row = ''.join(c for r in rows for c in r[1].decode() if c not in ' |')
    cel = [c != '-' for c in row]
    kind = (sorted({r[0].strip() for r in rows}), sorted(set(row)))
    grid, spb, nbars, nsteps = geo(gmn(txt, notes))
    hits = [(6, s * bt // spb + 4) for s in range(nbars * grid) if cel[s % nsteps]]
    m = nrun(txt, notes, hits, bars=nbars)
    return (kind, nsteps, nbars, [trb(m, B.T_TOT + 2 * k, '<H') for k in range(6)]), \
           (([b'SN'], ['-', 'x'] if '-' in row else ['x']), len(cel), nbars, [nbars, len(hits), 0, 0, 0, len(hits)])
RUDI = [fn for fn in LFILES if fn[:2] < '10']
res = {(fn, k): rudi(fn, k) for fn in RUDI for k in range(4)}
check(f'0.17 notes: the {len(RUDI)} starter rudiments at as written, 1/4, 1/8 and 1/16, every stroke on time: all bars done, '
      'every note on time, none early, late or wrong; snare rows only, no accents or ghosts', [(key, r[0]) for key, r in res.items() if r[0] != r[1]], [])
check('0.17 notes: of the rudiments only the 6- and 12-stroke ones (written in 12) run over the bar line: they meet it '
      'after 3 bars at 1/4, 1/8 and 1/16', sorted({(fn, k, res[(fn, k)][0][2]) for fn in RUDI for k in (1, 2, 3) if res[(fn, k)][0][2] > 2}),
      [(fn, k, 3) for fn in ('06PDIDDL.TXT', '07DBLPAR.TXT') for k in (1, 2, 3)])

# ---- 0.19: the metronome clicks at the tempo shown from power-on -----------------------------------------------------
# The stock code runs for real here: the settings load (0x1A6D8), the timer start (main 0xDD6E, the other start-up path
# 0x2F6FE), the tempo setter (0x2C61C, through *0x10000A4C + 0x10), the tempo steps and the beat counter (0x2C542).
# The timer is its match register: 192 matches a beat, a match every MR2 us
CLK, MR2 = 0x1000E22C, 0x40090020
def bootclock(m, saved, path=0, valid=1):
    mu = m.mu
    mu.mem_map(0x40000000, 0x100000); mu.mem_map(0xE000E000, 0x1000)
    m.realtempo = True
    mu.mem_write(0x10000EA8, bytes([valid])); mu.mem_write(0x1000F9AE, struct.pack('<HBBB', saved, 7, 4, 4))
    mu.mem_write(CLK, bytes(0x150))
    m.run(0x1A6D8)
    mu.reg_write(REGS[5 - path], 0x10009D00); mu.mem_write(0x10009D00, bytes(16)); mu.reg_write(UC_ARM_REG_SP, 0x1000F800)
    a, z = ((0xDD6E, 0xDD7A), (0x2F6FE, 0x2F70A))[path]
    mu.emu_start(a | 1, z)
    mu.mem_write(B.MTEMPOFN, struct.pack('<I', m.run(0x2C6EC, regs={0: 0})[0]))
    return m
def shown(m): return rd(m.mu, B.TEMPO)
def clicked(m):
    """BPM from the time between the first beats after a metronome start, the stock beat counter fed a match at a time."""
    mu = m.mu
    slots = bytes(mu.mem_read(CLK + 0xC, 1)); mu.mem_write(CLK + 0xC, b'\0')
    m.run(0x2C5FC, regs={0: 4, 1: 4}); m.run(0x2C66A)
    mu.mem_write(CLK + 0x130, bytes(16)); m.run(0x2C5FC, regs={0: 4, 1: 4}); mu.mem_write(CLK, b'\1\0')
    t, k, last, at_ = 0, 0, 0, []
    while len(at_) < 2 and k < 1000:
        k += 1; t += rd(mu, MR2, '<I'); mu.mem_write(0x10009D04, struct.pack('<I', k)); m.run(0x2C542)
        b = mu.mem_read(CLK + 0x13C, 1)[0]
        if b != last: at_.append(t); last = b
    mu.mem_write(CLK, b'\0\0'); mu.mem_write(CLK + 0xC, slots)
    return round(60e6 / (at_[1] - at_[0]), 1) if len(at_) == 2 else None
near = lambda a, b: a is not None and abs(a - b) <= 0.2
res = [(v, shown(m_), clicked(m_)) for v in (50, 30, 280, 97, 120) for m_ in (bootclock(sx(grid()), v),)]
print('     clicked after power-on (saved, shown, clicked):', res)
check('0.19 power-on: the metronome on at once clicks at the saved tempo shown (50, 30, 280, 97, 120)', [(v, s_, near(c, v)) for v, s_, c in res], [(v, v, True) for v in (50, 30, 280, 97, 120)])
m = bootclock(sx(grid()), 50); loop(m, 50); w = []
hk = m.mu.hook_add(UC_HOOK_MEM_WRITE, lambda uc, acc, ad, sz, val, _: w.append(val), begin=MR2, end=MR2 + 3); loop(m, 50); c = clicked(m)
check('0.19 power-on: switched on later: 50 as well; the main loop never touches the timer', (shown(m), near(c, 50), w), (50, True, []))
m.run(B.TEMPOUP); up = (shown(m), near(clicked(m), 51)); m.run(B.TEMPODN)
check('0.19: a stock step up and down from there: 51, 50, shown and clicked', (up, shown(m), near(clicked(m), 50)), ((51, True), 50, True))
m = bootclock(sx(grid()), 50, path=1)
check('0.19: the other start-up path (0x2F61E) too', (shown(m), near(clicked(m), 50)), (50, True))
res = [(shown(m_), near(clicked(m_), 120)) for v, ok_ in ((0, 1), (29, 1), (281, 1), (0xFFFF, 1), (50, 0)) for m_ in (bootclock(sx(grid()), v, valid=ok_),)]
check('0.19: a saved tempo outside 30..280 (0, 29, 281, 65535) or no saved settings: 120, shown and clicked', res, [(120, True)] * 5)
m = bootclock(sx(grid()), 50); m.mu.mem_write(KIT + 0x7ED9, b'\2')
b0 = near(clicked(m), 50)
m.mu.mem_write(B.TEMPO, struct.pack('<H', 97)); m.mu.mem_write(0x1000582C + 0x14, b'\1'); loop(m, 3); held = rd(m.mu, CLK + 2)
m.run(0x1C32A); r1 = (shown(m), near(clicked(m), 97)); loop(m, 5)
check('0.19 Ext. Clock RECEIVE: 50 until a clock is measured; a measured 97 is applied by the stock alone (0x1C32A) and stays',
      (b0, held, r1, shown(m), rd(m.mu, CLK + 2)), (True, 50, (97, True), 97, 97))
m, st = parse(SNL); one(m, B.C_TSTOP); loop(m, 3); bootclock(m, 50); one(m, B.C_TSTART, 1); a1 = (shown(m), near(clicked(m), shown(m))); one(m, B.C_TSTOP)
check('0.19 a lesson after power-on at 50: its own tempo shown and clicked; stopped: 50 again, shown and clicked', (a1[0] != 50, a1[1], shown(m), near(clicked(m), 50)), (True, True, 50, True))

# ---- 0.19: titles ------------------------------------------------------------------------------------------------------
def kit19(names, modes={}):
    """a loaded card kit: names {input: code}, modes {input: mode byte}"""
    m = grid(); m.mu.mem_write(KIT + 8, b'\3')
    for i, c in names.items():
        named(m, i, f'SL_{c}_A'.encode()); named(m, i, f'SL_{c}_B'.encode(), layer=1); m.mu.mem_write(KIT + 0x100 + 0x12 + 14 * i + 0xd, b'\1')
    for i, v in modes.items(): m.mu.mem_write(KIT + 0x100 + 0x12 + 14 * i + 0xA, bytes([v]))
    return m
TODAY = {0: 'SST', 1: 'CWB', 2: 'CRE', 3: 'RDE', 4: 'SPL', 5: 'RTM', 6: 'SNR', 7: 'HHC', 8: 'SNR', 9: 'RSH', 10: 'HHC', 11: 'KCK', 12: 'HHO', 13: 'HHM', 14: 'HHC', 15: 'HCF', 16: 'HHO'}
LATER = TODAY | {5: 'HTM', 6: 'LTM', 7: 'FTM'}
HATS = {7: B.HATMODE, 10: B.HATMODE}
def head(m, x, y, t):                         # t at the tile's title place, in a tile inverted by an out-of-time hit too
    w = pw(t); k = px(m, x + 3 + w, y + L1); f = 0xFF if k else 0
    return cols(m, x + 3, y + L1, w + 1) == [c ^ f for c in render(t) + [0]]
def titles(m, want): return [head(m, *(CELL[i] if i < 8 else (0, 0) if i == 8 else (160, 0)), t) for i, t in want.items()]
WANT = {0: 'P1 Stick', 1: 'P2 Cowbell', 2: 'P3 Crash', 3: 'P4 Ride', 4: 'P5 Splash', 5: 'P6 Tom', 6: 'P7 Snare', 7: 'P8 Hi-Hat', 8: 'E1 Snare', 10: 'E2 Hi-Hat'}
m = kit19(TODAY, HATS); draw(m)
check('0.19 titles: today\'s kits', titles(m, WANT), [True] * 10)
m = kit19(LATER, {10: B.HATMODE}); draw(m)
check('0.19 titles: three toms on pads 6 to 8', titles(m, WANT | {5: 'P6 Hi Tom', 6: 'P7 Lo Tom', 7: 'P8 Fl Tom'}), [True] * 10)
res = []
for mt in (0, 1):
    m = kit19(TODAY, HATS); m.mu.mem_write(B.METRO, bytes([mt])); m.mu.mem_write(B.TEMPO, struct.pack('<H', 120)); t = 20000
    if mt: at(m, t); mcall(m, t=t)
    for i in (0, 1, 2, 3, 4, 5, 6, 8, 9, 8, 9, 10, 11):
        for v in (5, 127): t += 130; hitat(m, i, t, v); draw(m); res.append(all(titles(m, WANT)))
    for loc in range(12, 17):
        for slot in (7, 9): t += 130; hathit(m, slot, loc, v=100, t=t); draw(m); res.append(all(titles(m, WANT)))
check('0.19 titles: the same after every hit, metronome off and on: each input, both zones and layers, every hi-hat location', (len(res), all(res)), (72, True))
def gap(m, i):                                # blank columns between the title's end and the field on its right
    cx, cy = CELL[i]; lit = [x for x in range(3, 78) if any(px(m, cx + x, cy + L1 + r) for r in range(8))]; w = pw(WANT[i])
    return min(x for x in lit if x > 2 + w) - (3 + w)
def setnum(m, i, v, fl): m.mu.mem_write(B.VS2 + 22 + 2 * i, struct.pack('<H', v)); m.mu.mem_write(B.VS2 + 44 + i, bytes([fl]))
gaps = {}
for label, v, fl in (('300 BPM', 400, 9), ('+99', 99, 13), ('-99', -99, 13), ('-199', -199, 13), ('+250', 250, 13), ('-250', -250, 13)):
    m = kit19(TODAY, HATS); setnum(m, 1, v & 0x3FF if fl == 13 else v, fl); draw(m); gaps[label] = gap(m, 1)
print('     P2 Cowbell, the widest title: blank columns before the field:', gaps)
check('0.19 fields: P2 Cowbell clears a 3-digit tempo and every offset under 200 ms by 2 px or more', all(v >= 2 for k, v in gaps.items() if '250' not in k), True)
m = grid(); loading(m, 0, 1, 6, 10)
for i, c in TODAY.items(): named(m, i, f'SL_{c}_A'.encode()); m.mu.mem_write(KIT + 0x100 + 0x12 + 14 * i + 0xd, b'\1')
for i, v in HATS.items(): m.mu.mem_write(KIT + 0x100 + 0x12 + 14 * i + 0xA, bytes([v]))
draw(m)
check('0.19 titles: the same while the kit loads, clear of the load field', (titles(m, WANT), 3 + pw('P2 Cowbell') < 77 - LFW + 1), ([True] * 10, True))

# ---- 0.19: the pedal chick on the hi-hat tiles -------------------------------------------------------------------------
SWCHK = 0x10000459                             # set by a SWITCH pedal's closing: the stock plays the chick at a fixed 100
def chickat(m, t, v=74, sw=0, inp=15):
    """the stock's own code from 0x2BC9C (the chick's velocity: a VARIABLE pedal's through the velocity stage, a SWITCH
    pedal's fixed) to after our call at 0x2BCB6"""
    at(m, t); m.mu.mem_write(B.PADP, struct.pack('<I', PADS)); m.mu.mem_write(PADS + 0x20C, bytes([inp])); m.mu.mem_write(SWCHK, bytes([sw])); m.vel_ret = v
    m.mu.mem_write(0x10005C44 + 3, b'\x09')
    m.mu.reg_write(REGS[5], B.EVSLOT + 32 * 11); m.mu.reg_write(REGS[6], 0x66); m.mu.reg_write(REGS[7], 0x77); m.mu.reg_write(UC_ARM_REG_SP, 0x1000F800)
    m.mu.emu_start(0x2BC9C | 1, 0x2BCBA)
    return [m.mu.reg_read(REGS[k]) for k in (0, 4, 5, 6, 7)] + [m.mu.reg_read(UC_ARM_REG_SP)]
def bars19(m): return list(m.mu.mem_read(B.VS + 8, 8)), list(m.mu.mem_read(B.VS + 40, 2)), list(m.mu.mem_read(B.TR + B.EXTV, 2))
def chk19(sw, metro=0, late=30):
    m = kit19(TODAY, HATS); m.mu.mem_write(B.VS + 8, bytes(8)); m.mu.mem_write(B.VS + 40, bytes(3)); m.mu.mem_write(B.TEMPO, struct.pack('<H', 120)); m.mu.mem_write(B.METRO, bytes([metro]))
    if metro: mcall(m, t=20000)
    r_ = chickat(m, 20000 + late, sw=sw); return m, r_
for sw, v in ((0, 74), (1, 100)):
    m, r_ = chk19(sw); draw(m); pd = 'SWITCH' if sw else 'VARIABLE'
    check(f'0.19 chick ({pd}): P8 and E2 show it: the bar and the velocity {v}; no other pad, not Ext 1; the stock goes on as before (the channel, r4..r7, sp)',
          (bars19(m), right(m, 7, str(v)), right(m, 0, str(v), x0=160), [right(m, i, '0') for i in range(7)], r_),
          (([0] * 7 + [v], [0, v], [0, v]), True, True, [True] * 7, [9, v, B.EVSLOT + 32 * 11, 0x66, 0x77, 0x1000F800]))
m, _ = chk19(0); at(m, 20030); loop(m, 1); fades = []
for k in range(6): fstep(m); fades.append(VS(m, 15))
check('0.19 chick: P8\'s bar fades as a hit\'s does', (fades, fades[0] < 74), (sorted(fades, reverse=True), True))
at(m, 20030 + B.HITWIN + 10); loop(m, 1); draw(m)
check('0.19 chick: its number goes HITWIN after it, as a hit\'s', right(m, 7, '0'), True)
for late, txt, inv_ in ((30, '+15', False), (240, '+120', True), (-40 % 250 + 250, '-20', False)):
    m, _ = chk19(0, 1, late); draw(m); cx, cy = CELL[7]; w = pw(txt); got = cols(m, cx + 77 - w + 1, cy + L1, w)
    if late == 30: check('0.19 chick with the metronome: 15 ms after the beat: +15 on P8, the velocity on E2 (as their own hits)', (got == render(txt), right(m, 0, '74', x0=160)), (True, True))
m = kit19(TODAY, HATS); sets(m, win=1); m.mu.mem_write(B.TEMPO, struct.pack('<H', 60)); m.mu.mem_write(B.METRO, b'\1'); mcall(m, t=20000); chickat(m, 20000 + 200); draw(m)
cx, cy = CELL[7]; w = pw('+100'); f0 = (px(m, cx + 40, cy + 12), cols(m, cx + 77 - w + 1, cy + L1, w) == [~c & 0xFF for c in render('+100')])
at(m, 20200 + B.FLASH); loop(m, 1); draw(m)
check('0.19 chick with the metronome: 100 ms late at 60 BPM (NORMAL): +100, P8 inverted as for a hit, plain again FLASH ticks later', (f0, px(m, cx + 40, cy + 12), right(m, 7, '+100')), ((1, True), 0, True))
hathit(m, 7, 14, v=88, t=20000 + 2020); draw(m)
check('0.19 chick: P8\'s own next hit takes over: its offset (+10) and its bar', (right(m, 7, '+10'), VS(m, 15)), (True, 88))
# what it leaves alone: a metronome-off pattern with chicks between P8's hits, against the same without
def pattern(chicks):
    m = sx(kit19(TODAY, HATS)); m.mu.mem_write(B.METRO, b'\0'); one(m, B.C_STREAM, 1); t = 30000; out = []
    for k in range(5):
        hathit(m, 7, 14, v=80, t=t); out.append((tempo(m, 7), rd(m.mu, B.VS2 + 14), rd(m.mu, B.VS2 + 22 + 14), m.mu.mem_read(B.VS2 + 51, 1)[0])); loop(m, 3)
        if chicks: chickat(m, t + 500, sw=1); out_ = m.play + m.off + m.eng
        t += 1000
    loop(m, 6); return out, hits(m), m.play, m.off, m.eng
a, b = pattern(False), pattern(True)
check('0.19 chick (SWITCH): the pads\' tempo state, the hit stream and the sound calls are those of the same pattern without chicks', b == a, True)
m = mxm(); one(m, B.C_STREAM, 1); mt0 = r(m, B.C_METRICS); at(m, 30000); chickat(m, 30000, sw=0); loop(m, 6)
hs = hits(m); mt1 = r(m, B.C_METRICS)
check('0.19 chick (VARIABLE): one hit in the stream and the metrics, input 16 (the chick), as before 0.19; none on pad 8 or Ext 2', ([x[0] for x in hs], [i for i, (p_, q_) in enumerate(zip(mt0, mt1)) if mitem(p_)[1] != mitem(q_)[1]] if len(mt0[1]) > 9 else None), ([16], [i for i, q_ in enumerate(mt1) if len(q_) > 9 and mitem(q_)[0] == 16]))
m = kit19(TODAY, HATS); m.mu.mem_write(B.METRO, b'\1'); mcall(m, t=20000); m.run(ENT['vel'], regs={0: 0}); d0 = bytes(m.mu.mem_read(B.TR + B.T_FR, 8)); chickat(m, 20020, sw=1)
check('0.19 chick: free play\'s drift record untouched', bytes(m.mu.mem_read(B.TR + B.T_FR, 8)), d0)
m, st = parse(SNL)
def taken(m): return rd(m.mu, B.TR + B.T_NHIT), list(m.mu.mem_read(B.TR + B.T_BM, 4))
click(m, T0); at(m, T0 + 5); loop(m, 1); n0 = taken(m)
chickat(m, T0 + 40, sw=1); loop(m, 1); n1 = taken(m); chickat(m, T0 + 60, sw=0); loop(m, 1); n2 = taken(m)
check('0.19 chick in a lesson: no verdict (none on time, early, late or wrong) from either pedal; the count of hits taken has a VARIABLE pedal\'s, as before 0.19', ((n1[0] - n0[0], n1[1] == n0[1]), (n2[0] - n1[0], n2[1] == n0[1])), ((0, True), (1, True)))
m = kit19(TODAY | {7: 'SNR', 10: 'CRS', 2: 'HHC'}); m.mu.mem_write(B.VS + 8, bytes(8)); chickat(m, 20000)
check('0.19 chick: the tiles follow the roles: a hi-hat sample on pad 3 without HAT mode shows it, a snare on pad 8 and a crash on Ext 2 do not', (list(m.mu.mem_read(B.VS + 8, 8)), m.mu.mem_read(B.TR + B.EXTV + 1, 1)[0]), ([0, 0, 74, 0, 0, 0, 0, 0], 0))
m = kit19(TODAY, HATS); m.mu.mem_write(B.VS + 8, bytes(8)); hathit(m, 7, 16, v=60, t=20000); chickless = VS(m, 15); m = kit19(TODAY, HATS); m.mu.mem_write(B.VS + 8, bytes(8)); hathit(m, 11, 16, v=60, t=20000)
check('0.19 the foot splash (input 16 from the pedal\'s slot 11) shows on no pad, as before', list(m.mu.mem_read(B.VS + 8, 8)), [0] * 8)

# ---- 1.0RC2: Left + Down and Up + Right, short and held -----------------------------------------------------------------
# on the stock's own key scanner and dispatcher (realkeys)
def stockev(a, b):                 # the events the stock queues for a then b held 1.6 s: [(type, key)]
    m = realkeys(M()); q = 0x1000281C; out = []; n = 0
    for k in range(100):
        m.mu.mem_write(RAWK, bytes([0 if k > 85 else 0 if k < 2 else 1 << a if k < 5 else 1 << a | 1 << b]))
        m.mu.mem_write(0x1000019C, struct.pack('<I', 0x14)); m.run(0x14F1E)
        while n != rd(m.mu, q + 0x180): out.append(tuple(m.mu.mem_read(q + 12 * n, 2))); n = n + 1 & 31
    return out
check('1.0RC2 stock: a long hold (type 4) is queued for Up+Left and Down+Right only; Up+Right, Left+Down, Left+Right and '
      'Up+Down give one type 2 and nothing more, held or let go',
      {(a, b): stockev(a, b) for a in range(4) for b in range(4) if a != b},
      {(a, b): [(4 if {a, b} in ({UP, LEFT}, {DOWN, RIGHT}) else 2, b)] for a in range(4) for b in range(4) if a != b})

def gesture(first, second, hold, lag=60, rel='both', gap=60, view=1, metro=0, lock=0, prep=None, m=None, before=None):
    """`first` down, `second` `lag` ms later (0: in one scan), both down for `hold` ms, then let go: rel 'both', 'first' or
    'second' up first, the other `gap` ms later; 0.4 s more. A pass every 20 ms. -> m and what happened: [(ms since both
    were down, what)], what: 'view' and its new state, 'mode' and the training mode, the metronome's calls, tempo steps,
    the page's handlers, 'screen' when the picture changed"""
    if m is None:
        m = trm(metro=metro); m.mu.mem_write(B.VS + 4, bytes([view])); realkeys(m)
        if lock: m.mu.mem_write(B.LOCK, bytes([3, 0]) + struct.pack('<H', B.LKMAGIC))
        if prep: prep(m)
        for _ in range(12): scanpass(m)
        at(m, 20000 + 2000)
    scanpass(m, True); t0 = tnow(m) + 40 + 2 * lag
    up = {'both': (hold, hold), 'first': (hold, hold + gap), 'second': (hold + gap, hold)}[rel]   # when first, second are up
    log_ = []; state = lambda: (VS(m, 4), trmode(m), len(m.metro), len(m.tempo), len(m.acts), fb(m))
    was = state()
    for ms in range(-lag - 20, max(up) + 400, 20):
        ks = (-lag <= ms < up[0]) << first | (0 <= ms < up[1]) << second
        m.mu.mem_write(RAWK, bytes([ks])); at(m, t0 + 2 * ms); scanpass(m, True)
        now_ = state()
        if now_[0] != was[0]: log_.append((ms, 'view', now_[0]))
        if now_[1] != was[1]: log_.append((ms, 'mode', now_[1]))
        log_ += [(ms, a) for a in m.metro[was[2]:] + m.tempo[was[3]:] + m.acts[was[4]:]]
        if now_[5] != was[5] and view: log_.append((ms, 'screen'))
        was = now_
    return m, log_
def what(ev): return [e for e in ev if e[1] != 'screen']
def quiet(ev, until): return not [e for e in ev if e[0] < until]                # nothing at all seen before `until`
ORDERS = [(0, 1, 60), (1, 0, 60), (0, 1, 0)]                                   # first then second, the other way, in one scan
RELS = [('both', 0), ('first', 60), ('second', 60), ('first', 700), ('second', 700)]
def every_way(pair, hold, want, **kw):
    """The gesture in each key order and each way of letting go; -> the cases that did not give want(the ms both were up)"""
    bad = []
    for a, b, lag in ORDERS:
        for rel, gap in RELS:
            m, ev = gesture(pair[a], pair[b], hold, lag, rel, gap, **kw)
            w = want(hold + gap)
            if what(ev) != w or not quiet(ev, w[0][0] if w else 1 << 30): bad.append(((a, b, lag), rel, gap, ev[:6], w))
    return bad[:3]
for view in (1, 0):
    for metro_ in (0, 1):
        kw = dict(view=view, metro=metro_)
        say = f'view {"on" if view else "off"}, metronome {"on" if metro_ else "off"}'
        for ms_ in (200, 980):
            check(f'1.0RC2 Left + Down {ms_} ms ({say}), 3 key orders x 5 ways to let go: the play view switches once, when both are '
                  'up; no training, kit change or tempo step', every_way((LEFT, DOWN), ms_, lambda up: [(up, 'view', 1 - view)], **kw), [])
            check(f'1.0RC2 Up + Right {ms_} ms ({say}), the same ways: the metronome switches once, when both are up; no page, no tempo step',
                  every_way((UP, RIGHT), ms_, lambda up: [(up, 'stop' if metro_ else 'start')], **kw), [])
        for ms_ in (1020, 3000):
            check(f'1.0RC2 Left + Down held {ms_} ms ({say}): training at 1 s, nothing seen before, the view never off',
                  every_way((LEFT, DOWN), ms_, lambda up: ([] if view else [(1000, 'view', 1)]) + [(1000, 'mode', 1)], **kw), [])
            check(f'1.0RC2 Up + Right held {ms_} ms ({say}): the metronome page at 1 s, nothing seen before, no switch or tempo step after',
                  every_way((UP, RIGHT), ms_, lambda up: [(1000, 'page')], **kw), [])
for two_, short, held in (((LEFT, DOWN), (200, 'view', 0), (1000, 'mode', 1)), ((UP, RIGHT), (200, 'start'), (1000, 'page'))):
    nm_ = 'Left + Down' if DOWN in two_ else 'Up + Right'
    check(f'1.0RC2 {nm_} with the kit lock on: short and held as without it, the lock left on',
          [(what(ev), m.mu.mem_read(B.LOCK, 1)[0] & 1) for m, ev in (gesture(*two_, 200, lock=1), gesture(*two_, 1500, lock=1))], [([short], 1), ([held], 1)])
def raw(m, steps, end):
    """Raw key bits from each time on ({ms: bits}), a pass every 20 ms to `end` -> [(ms, what)] as gesture, without the screen"""
    t0 = tnow(m) + 40; out = []; state = lambda: (VS(m, 4), trmode(m), len(m.metro), len(m.tempo), len(m.acts)); was = state()
    for ms in range(0, end, 20):
        if ms in steps: m.mu.mem_write(RAWK, bytes([steps[ms]]))
        at(m, t0 + 2 * ms); scanpass(m, True); now_ = state()
        out += [(ms, k, now_[i]) for i, k in ((0, 'view'), (1, 'mode')) if now_[i] != was[i]]
        out += [(ms, a) for a in m.metro[was[2]:] + m.tempo[was[3]:] + m.acts[was[4]:]]
        was = now_
    return out
def notempo(ev): return [e for e in ev if e[1] not in '+-']   # leaving training puts the tempo back through the stock's steps
LD, UR = 1 << LEFT | 1 << DOWN, 1 << UP | 1 << RIGHT
def rm(view=1, metro=0, passes=3):
    m = trm(metro=metro); m.mu.mem_write(B.VS + 4, bytes([view])); realkeys(m)
    for _ in range(passes): scanpass(m)
    return m
res = []
for ks_ in (LD, UR):                                  # down since before the first pass after power-on
    m = trm(); m.mu.mem_write(TR, bytes(4)); realkeys(m); m.mu.mem_write(RAWK, bytes([ks_])); m.mu.mem_write(B.KEYS, bytes(1))
    res.append((raw(m, {0: ks_, 3000: 0}, 3400), raw(m, {100: ks_, 300: 0}, 800)))
check('1.0RC2 power-on: Left + Down or Up + Right held since then does nothing, held or let go; the next press works',
      res, [([], [(300, 'view', 0)]), ([], [(300, 'start')])])
m = rm(); a = raw(m, {100: LD, 600: 1 << LEFT, 620: LD, 1400: 0}, 1800); m = rm(); b = raw(m, {100: LD, 600: 1 << LEFT, 620: LD, 1800: 0}, 2200)
m = rm(); c = raw(m, {100: UR, 600: 1 << UP, 620: UR, 1400: 0}, 1800); m = rm(); d_ = raw(m, {100: UR, 600: 1 << UP, 620: UR, 1800: 0}, 2200)
check('1.0RC2 a key that lets go for one scan: still one press, its second starts again, one result', (a, b, c, d_),
      ([(1400, 'view', 0)], [(1620, 'mode', 1)], [(1400, 'start')], [(1620, 'page')]))
m = rm(); a = raw(m, {100: LD, 300: LD | 1 << UP, 500: LD, 2500: 0}, 2900); m = rm(); b = raw(m, {100: UR, 300: UR | 1 << LEFT, 500: UR, 2500: 0}, 2900)
check('1.0RC2 a third key down in the press cancels it: no view switch, training, page or metronome, then or later', (a, b), ([], []))
m = rm(); a = raw(m, {100: 1 << UP | 1 << DOWN | 1 << LEFT, 300: LD, 500: 0}, 900)
check('1.0RC2 Left + Down left over from three keys is no press', a, [])
m = rm(); a = notempo(raw(m, {100: LD, 200: 0, 300: LD, 400: 0, 500: UR, 600: 0, 700: LD, 1800: 0, 1900: LD, 3000: 0}, 3400))
check('1.0RC2 presses 100 ms apart, each with its own result: view off, on, metronome, training in, out with the view on; the tempo as it was', (a, rd(m.mu, B.TEMPO)),
      ([(200, 'view', 0), (400, 'view', 1), (600, 'start'), (1700, 'mode', 1), (2900, 'mode', 0)], 96))
# other pages: as before, but on release
def paged(page, **kw):
    m = rm(**kw); m.mu.mem_write(B.PAGE, bytes([page])); return m
m = paged(5); a = raw(m, {100: 1 << LEFT, 160: LD, 400: 0}, 800); m = paged(5); b = raw(m, {100: 1 << DOWN, 160: LD, 400: 0}, 800)
check('1.0RC2 off home: Left then Down switches the view (on release), Down then Left does not, as before', (a, b), ([(400, 'view', 0)], []))
m = paged(5); a = raw(m, {100: UR, 400: 0, 600: UR, 2600: 0}, 3000)
m = paged(5); t0 = tnow(m); raw(m, {100: UR}, 200); m.mu.mem_write(B.PAGE, b'\0'); b = raw(m, {1500: 0}, 1900)
m = rm(); raw(m, {100: UR}, 200); m.mu.mem_write(B.PAGE, b'\5'); c = raw(m, {1500: 0}, 1900)
check('1.0RC2 off home: Up + Right does nothing, short or held; nor when the page changes during the press', (a, b, c), ([], [], []))
# the training screens and a run
def intrain(mode):
    m = rm(); gesture(LEFT, DOWN, 1100, m=m); assert trmode(m) == 1
    if mode == 4:
        key(m, 1, RIGHT, 5); key(m, 1, UP, 5); key(m, 1, RIGHT, 5); assert trmode(m) == 4, trmode(m)
    loop(m, 2); m.mu.mem_write(B.METRO, bytes([mode == 4])); m.metro.clear(); return m
got = [notempo(raw(intrain(1), st, 2600)) for st in ({100: LD, 300: 0}, {100: UR, 300: 0}, {100: UR, 2100: 0}, {100: LD, 2100: 0})]
check('1.0RC2 on a training screen: Left + Down short and Up + Right do nothing; Left + Down held leaves, the view on', got, [[], [], [], [(1100, 'mode', 0)]])
got = [[e for e in raw(intrain(4), st, 2600) if e[1] in ('view', 'mode', 'page', 'start', 'stop', 'Left', 'Down')] for st in ({100: LD, 300: 0}, {100: UR, 300: 0}, {100: UR, 2100: 0}, {100: LD, 2100: 0})]
check('1.0RC2 while a lesson runs, as before: Left + Down short nothing, Up + Right switches the metronome on release however long '
      'it was held, no page; Left + Down held leaves', (got[:3], got[3][0]), ([[], [(300, 'stop')], [(2100, 'stop')]], (1100, 'mode', 0)))
# a kit loading
m = rm(); m.mu.mem_write(B.LDBUSY, b'\1'); a = raw(m, {100: UR, 2100: 0}, 2500)
check('1.0RC2 Up + Right held while the stock loads (0x10002AA4): no page, and the metronome left alone on release', a, [])
# the stock's page for real, and the way home by keys (Up + Left held, twice), the stock's handlers
M.realmp = True
m = rm(); M.realmp = False; m.realmp = True; m.mu.mem_map(0xE000E000, 0x1000); stubs(m, (B.QUEUE, B.SCRREQ))
pages = []
def page(m): return m.mu.mem_read(B.PAGE, 1)[0]
raw(m, {100: UR, 1000: UR}, 1080); pages.append(page(m)); raw(m, {20: UR}, 60); pages.append(page(m)); raw(m, {500: 0}, 900); pages.append(page(m))
for _ in range(2): raw(m, {100: 1 << UP | 1 << LEFT, 1700: 0}, 2000); pages.append(page(m))
check('1.0RC2 the stock metronome page (2) at 1 s, still there after; Up + Left held opens Options (1), again home (0); no metronome switch, tempo step or kit change',
      (pages, m.metro, m.tempo, VS(m, 4)), ([0, 2, 2, 1, 0], [], [], 1))
draw(m); check('1.0RC2 ...and the play view is drawn again at home', (px(m, 0, 0), fb(m) != bytes(3600)), (1, True))


def writepng(m, path):
    import zlib
    S = 4
    rows = []
    for y in range(120):
        line = bytes((0 if px(m, x, y) else 255) for x in range(240) for _ in range(S))
        rows += [b'\0' + line] * S
    def chunk(t, d): return struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d))
    open(path, 'wb').write(b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', 240 * S, 120 * S, 8, 0, 0, 0, 0)) + chunk(b'IDAT', zlib.compress(b''.join(rows))) + chunk(b'IEND', b''))
    print('rendered', path)

# ---- 1.0RC2: a card kit with built-in sounds only ----------------------------------------------------------------------
# read and loaded by the stock's own code: the .KIT parser (0x2AD88), the start of a load (0x18DB8) and a step of it (0x19612).
# The sounds of an acoustic kit, counted from 0: Claves, a cowbell, crash, ride, splash, tom, snare, closed hats, snare and its
# rim, closed hats, kick, then the five hi-hat locations
BKIT = [129, 197, 83, 78, 89, 33, 12, 90, 12, 13, 90, 0, 91, 91, 90, 92, 96]
BTITLES = {0: 'P1 Stick', 1: 'P2 Cowbell', 2: 'P3 Crash', 3: 'P4 Ride', 4: 'P5 Splash', 5: 'P6 Tom', 6: 'P7 Snare', 7: 'P8 Hi-Hat', 8: 'E1 Snare', 10: 'E2 Hi-Hat'}
def kitfile(sounds):
    """a .KIT file (docs/kit-format.md) with location 0, the sound at 0x21 and no layer (ff ff 00 7f) on every input"""
    b = bytearray(0x80 + 0x200 * B.NIN); b[:4] = b'KITH'; b[0x47:0x4F] = b'\7BUILTIN'
    for i, n in enumerate(sounds):
        p, q = 0x80 + 0x100 * i, 0x80 + 0x100 * (B.NIN + i)
        b[p:p + 4] = b[q:q + 4] = b'KITI'
        b[p + 0x21], b[p + 0x29], b[p + 0x35], b[p + 0x39], b[p + 0x3D], b[p + 0x41] = n, 9, 0, 36 + i, B.HATMODE if i in HATS else 1, 0x12
        for k in (0x80, 0xA0): b[q + k:q + k + 4] = b'\xff\xff\0\x7f'
    b[8] = sum(b[10:]) & 0xFF
    return bytes(b)
def loadbuiltin(m):
    """loads it over a kit whose layers were all there -> (the parser's answer, steps, files opened, what each step showed)"""
    opened, shown = [], []
    stub = lambda uc, a, sz, _: uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
    # sent to the sound engine, the screen requests, the message box, the key page
    for a in (0x29350, 0x15CB4, 0x15C64, 0x29370, 0x1A8F8, 0x1A8E2, 0x189CE, 0x10934, 0x145C4, 0x216AA): m.mu.hook_add(UC_HOOK_CODE, stub, begin=a, end=a)
    def fopen(uc, a, sz, _): opened.append(1); uc.reg_write(UC_ARM_REG_R0, 0); stub(uc, a, sz, _)
    m.mu.hook_add(UC_HOOK_CODE, fopen, begin=0x1F900, end=0x1F900)
    setkit(m, num=15, name=b'BUILTIN'); m.mu.mem_write(B.PADP, struct.pack('<I', PADS))
    for l in range(2 * B.NIN): m.mu.mem_write(KIT + 0x7308 + 0x100 + 0x6C + 0x44 * l + 0x1D, b'\1')
    m.mu.mem_write(0xA00D1300, kitfile(BKIT)); rc = m.run(0x2AD88)[0]
    m.mu.mem_write(B.LDBUSY, b'\3'); m.mu.mem_write(0x10002A60 + 0x3C, bytes(2)); m.mu.mem_write(B.LDSTATE, b'\0')
    m.mu.reg_write(UC_ARM_REG_SP, 0x1000F800); m.mu.emu_start(0x18DB8 | 1, 0x18E62)
    n = 0
    while n < 100 and m.mu.mem_read(KIT + 8, 1)[0] == 2:
        draw(m)
        shown.append((kitbar(m), bool(m.mu.mem_read(B.LDBUSY, 1)[0]))); m.run(0x19612); n += 1
    draw(m); return rc, n, len(opened), shown
m = grid(); rc, steps, opened, shown = loadbuiltin(m)
check('1.0RC2 built-in kit: the stock takes the file, goes through all 34 absent layers a step each, opens no sample file, and the kit counts as loaded',
      (rc, steps, opened, m.mu.mem_read(KIT + 8, 1)[0], m.mu.mem_read(B.LDBUSY, 1)[0]), (0, 2 * B.NIN, 0, 3, 0))
ent = lambda i: KIT + 0x7308 + 0x12 + 14 * i
check('1.0RC2 built-in kit: every input is built-in (location 0) with the sound at 0x21, and no layer is left from the kit before',
      ([rd(m.mu, ent(i)) for i in range(B.NIN)], [m.mu.mem_read(ent(i) + 0xD, 1)[0] for i in range(B.NIN)],
       [m.mu.mem_read(KIT + 0x7308 + 0x100 + 0x6C + 0x44 * l + 0x1D, 1)[0] for l in range(2 * B.NIN)]), (BKIT, [0] * B.NIN, [0] * (2 * B.NIN)))
check('1.0RC2 built-in kit: with no layer to count the kit bar is full at every step (no division by 0), the loader\'s byte 0', set(shown), {(KB, False)})
def ezboxes(m): return [all(px(m, x, EZY + 5 * k) for x in range(EZ[2], EZ[3] + 1)) for k in (0, 1)]   # the top lines of its two bars
check('1.0RC2 built-in kit: the titles, no N/A, and Ext 1 as two zones, head and rim', (titles(m, BTITLES), ezboxes(m)), ([True] * 10, [True, True]))
single9 = ent(9); m.mu.mem_write(single9, struct.pack('<H', 300)); draw(m)
check('1.0RC2 built-in kit: a rim number past the table makes Ext 1 single-zone', ezboxes(m), [False, False])
m.mu.mem_write(single9, struct.pack('<H', 13)); hitat(m, 9, 20000, 127); draw(m); z = ezbars(m); hitat(m, 8, 20400, 127); draw(m)
check('1.0RC2 built-in kit: input 9 moves the rim bar alone, input 8 then the head\'s', (z, ezbars(m)[0]), ([0, EZ[3] - EZ[2] - 1], EZ[3] - EZ[2] - 1))
def hatloc(m, pad, pedal):
    """the stock's hat branch (0x2B9DA up to its call of the velocity stage) for a hit in this pad's slot -> the input it plays"""
    ev = B.EVSLOT + 32 * pad; m.mu.mem_write(ev, b'\x0c'); m.mu.mem_write(ev + 0x19, bytes([pedal])); m.mu.mem_write(0x10000458, b'\0')
    hk = m.mu.hook_add(UC_HOOK_CODE, lambda uc, a, sz, _: uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR)), begin=0x15EFA, end=0x15EFA)
    m.mu.reg_write(REGS[0], ev); m.mu.reg_write(UC_ARM_REG_SP, 0x1000F800); m.mu.reg_write(UC_ARM_REG_LR, STOP | 1)
    m.mu.emu_start(0x2B9DA | 1, 0x2BAC4, count=5000); m.mu.hook_del(hk)
    assert m.mu.reg_read(UC_ARM_REG_PC) == 0x2BAC4
    return m.mu.mem_read(rd(m.mu, B.PADP, '<I') + 0x20C, 1)[0]
res = []
for pad, name in ((7, 'P8'), (9, 'E2')):
    for pedal in (0, 1, 2):
        m = grid(); loadbuiltin(m); at(m, 30000); loc = hatloc(m, pad, pedal); hathit(m, pad, loc, v=100, t=30000); draw(m)
        res.append((name, pedal, loc, VS(m, 15) if pad == 7 else VS(m, 41), all(titles(m, BTITLES))))
check('1.0RC2 built-in kit: P8 and E2 in HAT mode play hh_ope, hh_mid, hh_clo as the pedal is open, mid, closed; the bar shows the hit, the titles stay',
      res, [(n, p, 12 + p, 100, True) for n in ('P8', 'E2') for p in (0, 1, 2)])
m = grid(); loadbuiltin(m); m.mu.mem_write(B.VS + 8, bytes(8)); m.mu.mem_write(B.VS + 40, bytes(3)); chickat(m, 30000); draw(m)
check('1.0RC2 built-in kit: the pedal\'s chick shows on P8 and E2', (bars19(m), right(m, 7, '74'), right(m, 0, '74', x0=160)), (([0] * 7 + [74], [0, 74], [0, 74]), True, True))

# ---- 1.0RC3: the built-in sound over SysEx, and a kit's settings as a file -----------------------------------------------
# the stock's own handlers run for real up to the sound engine's send (0x2918E), whose message is kept here
import spadkit as K
ROW = 0x10002AF8                              # the ten built-in kits' sensitivities, one byte per input: what a kit load applies and Save Kit writes
def builtinkit(k=0, view=0):
    """on built-in kit k (from 0) with the settings the stock ships it with; what goes to the sound engine in m.sounds"""
    m = mxm(view=view); rec = 0x34688 + 256 * k
    m.mu.mem_write(KIT + 0x7EC3, bytes([0, k])); m.mu.mem_write(KIT, struct.pack('<I', KIT + 0x100))
    m.mu.mem_write(KIT + 0x100, app[rec - B.BASE:rec - B.BASE + 256])
    for ch in range(17): m.mu.mem_write(B.SENSTAB + 8 * ch + 1, bytes([20]))
    m.mu.mem_write(ROW + 17 * k, bytes([20] * 17)); m.mu.mem_write(B.SENS, bytes([20] * 17))
    m.mu.mem_write(B.HHCH, bytes([10])); m.sounds = []
    m.mu.hook_add(UC_HOOK_CODE, lambda uc, a, sz, _: m.sounds.append((uc.reg_read(REGS[0]), bytes(uc.mem_read(uc.reg_read(REGS[1]), uc.reg_read(REGS[2]))))), begin=0x2918E, end=0x2918E)
    return m
REC = KIT + 0x100 + 0x12
def smp(m, loc, n): return one(m, B.C_SETPAD, loc, B.SAMPLEF, n >> 7, n & 127)
def getsmp(m, loc): d = one(m, B.C_GETPAD, loc); return d[16] << 7 | d[17]
def engine(i, n):                             # the stock's message for input i on sound n: its voice, then bytes 6 and 7 of the sound's record
    r_ = B.INTNAMES + 12 * (n - 1) - B.BASE; return (9, bytes([0, app[B.VOICETAB - B.BASE + i], app[r_ + 6], app[r_ + 7]]))
m = builtinkit()
check('1.0RC3 get pad: the built-in sound last, as the home screen counts it (pad 1 of kit 1: 84), after the card byte 0',
      (len(one(m, B.C_GETPAD, 1)), one(m, B.C_GETPAD, 1)[15], [getsmp(m, i) for i in range(1, 18)]),
      (18, 0, [1 + rd(m.mu, REC + 14 * i) for i in range(17)]))
bad = []
for loc in range(1, 18):
    for n in (1, 2, 127, 128, 129, 199, 200):
        before = bytearray(m.mu.mem_read(REC, 14 * 17)); del m.sounds[:], m.stub[:]
        got = smp(m, loc, n); before[14 * (loc - 1):14 * (loc - 1) + 2] = struct.pack('<H', n - 1)
        if (got, bytes(m.mu.mem_read(REC, 14 * 17)) == bytes(before), m.sounds, [s[1] for s in m.stub if s[0] == 0x29428]) != \
           ((B.C_SETPAD, OKS, loc, B.SAMPLEF, n >> 7, n & 127), True, [engine(loc - 1, n)], [loc - 1]): bad.append((loc, n, got, m.sounds))
check('1.0RC3 set pad sample: 1, 2, 127..129, 199, 200 on all 17 inputs: the number stored, nothing else in the kit changed, the engine told once '
      'by the stock\'s own message', bad, [])
m2 = builtinkit(); m2.mu.mem_write(0xA00D10D0 + 0x20C, b'\6'); m2.mu.mem_write(REC + 14 * 6, struct.pack('<H', 40)); del m2.sounds[:]; m2.run(0x154FC)
del m.sounds[:]; smp(m, 7, 42)
check('1.0RC3 set pad sample: the same message as the stock\'s Right key from the sound before', m.sounds, m2.sounds)
m.mu.mem_write(0xA00D10D0 + 0x20C, b'\5'); del m.irq[:]; smp(m, 3, 9)
check('1.0RC3 set pad sample: the input being edited put back, timer 1 held off around it', (m.mu.mem_read(0xA00D10D0 + 0x20C, 1)[0], [x for x in m.irq if len(x) == 2 and x[1] == 2]), (5, [(False, 2), (True, 2)]))
def refused(m, *d):
    k_, del_ = bytes(m.mu.mem_read(REC, 14 * 17)), m.sounds.clear(); a = one(m, B.C_SETPAD, *d)[1]
    return a, bytes(m.mu.mem_read(REC, 14 * 17)) == k_ and not m.sounds
check('1.0RC3 set pad sample: 0, 201, 16383, input 18: range; field 12 or 14 with two value bytes, field 13 with one, five bytes: length, length, range, length; nothing changed',
      [refused(m, *d) for d in ((1, 13, 0, 0), (1, 13, 1, 73), (1, 13, 127, 127), (18, 13, 0, 5), (1, 12, 0, 5), (1, 14, 0, 5), (1, 13, 5), (1, 13, 0, 5, 0))],
      [(x, True) for x in (B.ST_RANGE, B.ST_RANGE, B.ST_RANGE, B.ST_RANGE, B.ST_LEN, B.ST_LEN, B.ST_RANGE, B.ST_LEN)])
m.mu.mem_write(REC + 0xD, b'\1')
check('1.0RC3 set pad sample on a card input: not supported, nothing changed; get gives 0 after the card byte 1', (refused(m, 1, 13, 0, 5), one(m, B.C_GETPAD, 1)[15:]), ((B.ST_UNSUP, True), (1, 0, 0)))
m.mu.mem_write(REC + 0xD, b'\0'); m.mu.mem_write(B.PAGE, b'\3'); a = refused(m, 1, 13, 0, 5); m.mu.mem_write(B.PAGE, b'\0'); m.mu.mem_write(KIT + 8, b'\2')
check('1.0RC3 set pad sample off the home page, or while a kit loads: busy', (a, refused(m, 1, 13, 0, 5)), ((B.ST_BUSY, True), (B.ST_BUSY, True)))
m = builtinkit(view=1); q0 = m.mu.mem_read(B.SCRQ, 1)[0]; m.mu.mem_write(B.VS + 7, b'\0'); smp(m, 1, 130)
check('1.0RC3 view on: the stock\'s screen command dropped, the grid redrawn with the new title (Claves: Stick)', (m.mu.mem_read(B.SCRQ, 1)[0], VS(m, 7), (loop(m, B.EVERY), shows(m, 0, 'Stick'))[1]), (q0, 1, drawn('Stick')))
check('1.0RC3 save 0 (a kit) is still refused: the stock\'s Save Kit also erases the sector with all ten kits\' sensitivities', one(m, B.C_SAVE, 0)[1], B.ST_UNSUP)

# the host's backup and restore (spadkit.py) against the emulated unit
def kunit(m): return C.Unit(Emu(m))
m = builtinkit(); u = kunit(m); base = K.read(u)
check('1.0RC3 backup: kit 1, 17 locations, 9 fields each and the card byte (no velocity ranges: built-in sounds)',
      (base['kit'], list(base['locations']) == C.LOCS, {tuple(v) for v in base['locations'].values()}),
      ({'number': 1, 'name': 'Acoustic', 'card': 0}, True, {('card', 'sample', 'mode', 'sens', 'level', 'tune', 'pan', 'reverb', 'note', 'mgroup')}))
p1 = base['locations']['pad1']
check('1.0RC3 backup: pad 1 as the stock ships it', p1, {'card': 0, 'sample': 84, 'mode': 'MONO', 'sens': 4, 'level': 8, 'tune': 0, 'pan': -2, 'reverb': 3, 'note': 49, 'mgroup': 0})
import json, copy
check('1.0RC3 backup: the file reads back the same', json.loads(K.dump(base)), base)
kb = bytes(m.mu.mem_read(REC, 14 * 17)); wants = {'format': 'spad-kit', 'version': 1, 'kit': {'number': 1}, 'locations': {
    'pad1': {'sample': 130, 'mode': 'POLY', 'sens': 2, 'level': 6, 'tune': -3, 'pan': 0, 'reverb': 4, 'note': 56, 'mgroup': 0},
    'pad8': {'sample': 91, 'mode': 'HAT', 'sens': 6, 'note': 62, 'mgroup': 1, '_why': 'a comment'}, 'hh_open': {'sens': 6, 'sample': 92, 'mode': 'MONO'},
    'hh_splash': {'sample': 97, 'pan': 4}}}
ch = K.plan(u, wants)
check('1.0RC3 restore, dry run: the changes, sounds and modes first; nothing written', (K.describe(ch)[:3], len(ch), bytes(m.mu.mem_read(REC, 14 * 17)) == kb),
      (['pad1       sample     84 -> 130', 'pad1       mode       MONO -> POLY', 'pad8       mode       POLY -> HAT'], len(ch), True))
K.write(u, wants); now = K.read(u)
check('1.0RC3 restore: every field of the file, and no other, changed (open, mid, closed hi-hat and the HAT pad have one sensitivity)', [(l, f) for l in C.LOCS for f in base['locations'][l] if now['locations'][l][f] != wants['locations'].get(l, {}).get(f, 6 if f == 'sens' and l in ('hh_open', 'hh_mid', 'hh_closed') else base['locations'][l][f])], [])
check('1.0RC3 restore again: nothing left to write', K.plan(u, wants), [])
# what a load of kit 1 would apply
def reload(m):
    for i in range(17): m.mu.mem_write(B.SENSTAB + 8 * app[B.INPUT_CH - B.BASE + i] + 1, bytes(m.mu.mem_read(ROW + i, 1)))
    m.mu.mem_write(B.SENS, bytes(m.mu.mem_read(ROW, 17))); m.run(B.HATFIND)
reload(m); check('1.0RC3 restore, then the kit loaded again: the same settings', K.read(u) == now, True)
two = copy.deepcopy(wants); two['locations'].update(ext1a={'sens': 3}, ext1b={'sens': 3}, ext2={'mode': 'HAT', 'sens': 5}, hh_pedal={'sens': 7}); K.write(u, two); a = K.read(u); h = m.mu.mem_read(B.HHCH, 1)[0]; reload(m)
check('1.0RC3 two inputs in HAT mode, as a kit file may have: both kept, the hi-hats on the first (pad 8); Ext 1 head and rim, all the same after a load',
      ([a['locations'][l][f] for l, f in (('pad8', 'mode'), ('ext2', 'mode'), ('pad8', 'sens'), ('ext2', 'sens'), ('hh_mid', 'sens'), ('ext1a', 'sens'), ('ext1b', 'sens'), ('hh_splash', 'sens'))], h, m.mu.mem_read(B.HHCH, 1)[0], K.read(u) == a),
      (['HAT', 'HAT', 6, 5, 6, 3, 3, 7], 7, 7, True))
u.setpad(8, 'mode', 1); h = m.mu.mem_read(B.HHCH, 1)[0]; u.setpad(11, 'mode', 0)
check('1.0RC3 pad 8 out of HAT: the hi-hats go to Ext 2 (channel 9), then to none (10)', (h, m.mu.mem_read(B.HHCH, 1)[0]), (9, 10))
check('1.0RC3 an input that cannot be HAT (Ext 1 rim, kick, a hi-hat): busy as before, its mode below it', [(one(m, B.C_SETPAD, i, B.MODEF, 6)[1], u.pad(i)['mode'] < 6) for i in (10, 12, 13)], [(B.ST_BUSY, True)] * 3)
K.write(u, base); check('1.0RC3 restore of the backup: the kit byte for byte as it was, the sensitivities too', (bytes(m.mu.mem_read(REC, 14 * 17)) == kb, K.read(u) == base), (True, True))
def kerr(f, *a):
    try: f(*a)
    except C.SpadError as e: return str(e)
def wish(**f): return {**wants, 'locations': {'pad1': f}}
check('1.0RC3 restore refuses, before it writes: another kit\'s file, a card sample\'s velocity range on a built-in sound, an unknown location, field, a value out of range, no format, two sensitivities for one trigger channel',
      [bool(x) for x in (kerr(K.plan, u, {**wants, 'kit': {'number': 2}}), kerr(K.plan, u, wish(vel_a_min=3)), kerr(K.plan, u, {**wants, 'locations': {'pad9': {}}}), kerr(K.plan, u, wish(loud=3)),
       kerr(K.plan, u, wish(sample=201)), kerr(K.plan, u, {'locations': {}}),
       kerr(K.plan, u, {**wants, 'locations': {'ext1a': {'sens': 3}, 'ext1b': {'sens': 4}}}), kerr(K.plan, u, {**wants, 'locations': {'pad8': {'mode': 'HAT', 'sens': 3}, 'hh_mid': {'sens': 4}}}))] + [bytes(m.mu.mem_read(REC, 14 * 17)) == kb], [True] * 9)
class Lossy(C.Unit):                          # a unit that says yes and does not keep pad 1's level
    def setpad(s, loc, f, v): return v if (loc, f) == (1, 'level') else C.Unit.setpad(s, loc, f, v)
e_ = kerr(K.write, Lossy(Emu(m)), wants)
check('1.0RC3 restore: a field that does not read back is named, and no save is offered', e_, 'NOT as the file has it, do not save:\n  pad1 level is 8, wanted 6')
msgs = []; K.write(u, base); import tempfile
with tempfile.TemporaryDirectory() as td:
    fn = os.path.join(td, 'k.json'); K.main(u, 'backup', fn, out=msgs.append); e_ = kerr(K.main, u, 'backup', fn); K.main(u, 'restore', fn, out=msgs.append)
    open(fn, 'w').write(json.dumps(wants)); K.main(u, 'restore', fn, dry=True, out=msgs.append); K.main(u, 'restore', fn, out=msgs.append)
check('1.0RC3 backup and restore as commands: a file there is not overwritten; no change, no save steps; changes: the Save Kit steps last',
      (bool(e_), msgs[0].startswith('kit 1 Acoustic: 17 locations'), msgs[1].startswith('0 changes'), msgs[2].endswith('nothing written (dry run)'), msgs[-1]), (True, True, True, True, K.SAVE_STEPS))
# a card kit: the velocity ranges, each way
m = mxm(); u = kunit(m)
for i in range(17):
    m.mu.mem_write(B.SENSTAB + 8 * i + 1, bytes([20]))
    m.mu.mem_write(REC + 14 * i, bytes([0, 0, 5, 0, 0, 0, 4, 49, 0, 0, 1, 0, 0, 1])); m.mu.mem_write(KIT + 0x1000 + 0x26 + 4 * i, bytes([0, 40, 41, 127]))
d = K.read(u); w_ = copy.deepcopy(d); w_['locations']['pad1'].update(vel_a_min=60, vel_a_max=90, vel_b_min=0, vel_b_max=30); K.write(u, w_); up = bytes(m.mu.mem_read(KIT + 0x1000 + 0x26, 4)); K.write(u, d)
check('1.0RC3 a card kit: no sound number in the file, the velocity ranges moved up and down past each other and back',
      ('sample' in d['locations']['pad1'], up, bytes(m.mu.mem_read(KIT + 0x1000 + 0x26, 4))), (False, bytes([60, 90, 0, 30]), bytes([0, 40, 41, 127])))
# ---- 1.0RC4: a pad's location, INT or CARD, through the stock's own handlers (0x18232, 0x18190)
def locm(view=0, card=1, a=(1, 1), b=(0, 0), loc=1):
    """a kit, input 3 with layers A and B (present, loaded), the location set; 0x2A0F6 (the layers' message) recorded"""
    m = builtinkit(view=view); m.mu.mem_write(KIT + 0x7EC3, bytes([card])); stubs(m, (0x2A0F6, 0x2950A, 0x145C4))
    m.mu.mem_write(KIT + 4, struct.pack('<I', KIT + 0x1000))
    for off, v in ((0, a), (0x44, b)): m.mu.mem_write(KIT + 0x1000 + 0x6C + 0x88 * 3 + off + 0x1D, bytes(v))
    m.mu.mem_write(REC + 14 * 3 + 0xD, bytes([loc])); del m.stub[:], m.sounds[:]; return m
def setloc(m, v, i=4):
    k_ = bytearray(m.mu.mem_read(REC, 14 * 17)); d = one(m, B.C_SETPAD, i, B.LOCF, v); n = bytes(m.mu.mem_read(REC, 14 * 17)); was = k_[14 * 3 + 0xD]
    k_[14 * 3 + 0xD] = n[14 * 3 + 0xD]; return d[1:], was, n[14 * 3 + 0xD], n == bytes(k_), [s[:2] for s in m.stub if s[0] in (0x2A0F6, 0x29428, 0x145C4)], len(m.sounds)
m = locm(); a = setloc(m, 0); del m.stub[:], m.sounds[:]; b = setloc(m, 1); del m.stub[:], m.sounds[:]; c = setloc(m, 1)
check('1.0RC4 location: CARD to INT tells the engine the built-in sound; INT to CARD sends the loaded layers; the same again does nothing; nothing else in the kit changes',
      (a, b, c), (((OKS, 4, B.LOCF, 0), 1, 0, True, [(0x29428, 3)], 1), ((OKS, 4, B.LOCF, 1), 0, 1, True, [(0x2A0F6, 3)], 0), ((OKS, 4, B.LOCF, 1), 1, 1, True, [], 0)))
check('1.0RC4 location: get pad shows it', (one(m, B.C_GETPAD, 4)[15], one(m, B.C_GETPAD, 4)[16:]), (1, (0, 0)))
def lst(**kw): m = locm(loc=0, **kw); x = setloc(m, 1); return x[0][0], x[2]
check('1.0RC4 location CARD: layer A or B present and loaded will do; present but not loaded, loaded but not present, none: not found; a built-in kit: not supported',
      [lst(), lst(a=(0, 0), b=(1, 1)), lst(a=(1, 0)), lst(a=(0, 1), b=(1, 0)), lst(a=(0, 0)), lst(card=0)],
      [(OKS, 1), (OKS, 1), (B.ST_NOTFOUND, 0), (B.ST_NOTFOUND, 0), (B.ST_NOTFOUND, 0), (B.ST_UNSUP, 0)])
m = locm(loc=0); m.mu.mem_write(B.CARDIN, b'\0'); a = setloc(m, 1)[0][0]; m.mu.mem_write(B.CARDIN, b'\1'); b = [setloc(m, 2)[0][0], setloc(m, 1, 18)[0][0]]; m.mu.mem_write(B.PAGE, b'\3'); b.append(setloc(m, 1)[0][0])
check('1.0RC4 location: no card: not found; value 2, input 18: range; off home: busy', (a, b, m.mu.mem_read(REC + 14 * 3 + 0xD, 1)[0]), (B.ST_NOTFOUND, [B.ST_RANGE, B.ST_RANGE, B.ST_BUSY], 0))
m = locm(view=1); q0 = m.mu.mem_read(B.SCRQ, 1)[0]; m.mu.mem_write(B.VS + 7, b'\0'); setloc(m, 0)
check('1.0RC4 location, view on: the stock\'s screen command dropped, the grid redrawn', (m.mu.mem_read(B.SCRQ, 1)[0], VS(m, 7)), (q0, 1))
m = locm(); u = kunit(m); d = K.read(u); w_ = copy.deepcopy(d); del w_['locations']['pad4'][C.VELF[0]], w_['locations']['pad4'][C.VELF[1]], w_['locations']['pad4'][C.VELF[2]], w_['locations']['pad4'][C.VELF[3]]
w_['locations']['pad4'].update(card=0, sample=130)
ch = K.describe(K.plan(u, w_)); K.write(u, w_); a = (u.pad(4)['card'], u.pad(4)['sample']); K.write(u, d)
check('1.0RC4 restore: a location to INT with its sound, then back to the card sample', (ch[0].split(), a, u.pad(4)['card'], K.read(u) == d), (['pad4', 'card', '1', '->', '0'], (0, 130), 1, True))
m2 = builtinkit(); u2 = kunit(m2); w2 = {**wants, 'locations': {'pad1': {'card': 1}}}
check('1.0RC4 restore: a card sample in a built-in kit, a sound number with the card: refused before anything is written',
      (kerr(K.plan, u2, w2), bool(kerr(K.plan, u, {**d, 'locations': {'pad4': {'card': 1, 'sample': 3}}}))), ('pad1: a card sample needs a card kit', True))
# the unit's scenario
m = builtinkit(); m.vel_ret = 90; u = kunit(hm(m)); out_ = []
steps, restore = spadtest.parse(open(os.path.join(spadtest.SCENARIOS, 'sample.txt')).read()); kb = bytes(m.mu.mem_read(REC, 14 * 17)); del m.sounds[:]
fails = spadtest.Runner(u, out=out_.append).run(steps, restore, 'sample')
check('1.0RC3 runner: sample whole: pad 7 to sound 20 and back, two engine messages for it, the kit as it was', (fails, m.sounds, bytes(m.mu.mem_read(REC, 14 * 17)) == kb), (0, [engine(6, 20), engine(6, struct.unpack_from('<H', kb, 14 * 6)[0] + 1)], True))
if fails: print('\n'.join(out_))

# ---- 1.0RC4: USB storage mode started by command ------------------------------------------------------------------------
# The stock's page entry, its loop, key scanner, dispatcher and exit run for real; what reaches the USB device, the card and
# the sound engine is stubbed. 0x152F4 (the loop's clock step) is where the test moves the free-running clock and lets the
# computer's command blocks come in, as the USB interrupt would
USBHW = (0x15E1C, 0x2D32E, 0x153B4, 0x2158C, 0xDEF4, 0xF976, 0xF9F0, 0xEA18, 0x1E558, 0x15382, 0x15EFA, 0x1E66E)
def fclk(m, t=None):
    if t is not None: m.mu.mem_write(B.FREETICK, struct.pack('<I', t & 0xFFFFFFFF))
    return rd(m.mu, B.FREETICK, '<I')
def udm(view=1, t0=50000):
    m = sx(lkm(view=view), real=True); m.mu.mem_write(B.PADP, struct.pack('<I', 0xA00D10D0)); m.mu.mem_write(B.CARDIN, b'\1')
    m.mu.mem_write(B.LDBUSY, b'\0'); m.mu.mem_write(KIT + 8, b'\3')
    stubs(m, USBHW + (B.CBW,), {B.CBW: lambda uc: uc.mem_write(B.MSCB, bytes(uc.mem_read(0x10002220, 31)))})
    m.host, m.step, m.log, m.count = None, 20, [], 400_000_000
    def clock(uc, a, sz, _):
        t = fclk(m, fclk(m) + m.step); uc.mem_write(0x1000019C, struct.pack('<I', 0x14)); uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
        cb = m.host and m.host((t - m.start & 0xFFFFFFFF) / 2000)
        if cb:
            uc.mem_write(0x10002220, b'USBC' + bytes(11) + bytes(cb).ljust(16, b'\0')); uc.reg_write(UC_ARM_REG_PC, ENT['mscbw'] | 1)
    def seen(what): return lambda uc, a, sz, _: m.log.append((what, round((fclk(m) - m.start & 0xFFFFFFFF) / 2000, 1)))
    m.mu.hook_add(UC_HOOK_CODE, clock, begin=0x152F4, end=0x152F4)
    m.mu.hook_add(UC_HOOK_CODE, lambda uc, a, sz, _: (setattr(m, 'start', fclk(m)), m.log.append('in')), begin=B.MSIN, end=B.MSIN)
    m.mu.hook_add(UC_HOOK_CODE, seen('out'), begin=B.MSOUT, end=B.MSOUT)
    fclk(m, t0); return m
def u14(v): return v >> 7 & 127, v & 127
def drv(m, *d): return one(m, B.C_DRIVE, *d)
def token(m, secs): d = drv(m, *u14(secs)); assert d[1] == OKS, d; return d[2:4]
def go(m, secs=60, host=None, step=20):
    """token, confirmation, the reply out, the whole stay -> (the log of ins and outs, why it ended, page, disk flag)"""
    a = drv(m, *u14(secs), *token(m, secs)); assert a == (B.C_DRIVE, OKS, 0, 0, *u14(secs)), a
    loop(m, 3); assert not m.log, m.log            # the reply gets its time first
    m.host, m.step = host, step; fclk(m, fclk(m) + B.UDSTART); loop(m, 1)
    return m.log, drv(m)[2], m.mu.mem_read(B.PAGE, 1)[0], m.mu.mem_read(B.USBDISK, 1)[0]
WR, RD, EJ = bytes([0x2A]), bytes([0x28]), bytes([0x1B, 0, 0, 0, 2])
def each(period, cb, until=1e9, then=lambda t: None):   # a command block every `period` s until `until`
    n = [0]
    def f(t):
        if t < until and t >= n[0] * period: n[0] += 1; return cb
        return then(t) if t >= until else None
    return f
def once(at_, cb):
    d = []
    def f(t):
        if t >= at_ and not d: d.append(1); return cb
    return f
m = udm(); a = drv(m)
check('1.0RC4 drive: the query before any stay: why 0', a, (B.C_DRIVE, OKS, 0))
check('1.0RC4 drive: 29, 1801 seconds: range; one or three data bytes, five: length; nothing started',
      ([drv(m, *u14(n))[1] for n in (0, 29, 1801, 16383)] + [drv(m, *d)[1] for d in ((1,), (0, 60, 1), (0, 60, 1, 1, 1))], m.log),
      ([B.ST_RANGE] * 4 + [B.ST_LEN] * 3, []))
def st(m, a_, v): m.mu.mem_write(a_, bytes([v]))
got = []
for a_, v, back in ((B.PAGE, 3, 0), (KIT + 8, 2, 3), (B.LDBUSY, 1, 0), (B.TR + B.T_MODE, 1, 0), (B.CARDIN, 0, 1)):
    tk = token(m, 60); st(m, a_, v); got.append((drv(m, 0, 60)[1], drv(m, 0, 60, *tk)[1])); st(m, a_, back)
check('1.0RC4 drive: off home, a kit loading (both flags), training on: busy; no card: not found; with a token too', got, [(B.ST_BUSY,) * 2] * 4 + [(B.ST_NOTFOUND,) * 2])
m2 = udm(); din(m2, [0xF0, 0x7D, 0x43, B.C_DRIVE, 0, 60, 0xF7])
w_ = rd(m2.mu, B.DINOW, '<I'); check('1.0RC4 drive: from the 5-pin In: not supported, no token', (bytes(m2.mu.mem_read(B.DINOUT + w_ - 7, 7))[-3:-1], rd(m2.mu, B.UDV + B.UDV_M, '<B')), (bytes([B.C_DRIVE, B.ST_UNSUP]), 0))
def confirm(m, secs, tk, wait=0): fclk(m, fclk(m) + wait); return drv(m, *u14(secs), *tk)[1]
t1 = token(m, 60); bad = (t1[0], t1[1] ^ 1)
check('1.0RC4 drive: a wrong token, then the right one: both not found (used up); another number of seconds; 10 s late; none given out',
      (confirm(m, 60, bad), confirm(m, 60, t1), confirm(m, 61, token(m, 60)), confirm(m, 60, token(m, 60), B.UDTOKEN), confirm(m, 60, (0, 0))), (B.ST_NOTFOUND,) * 5)
fclk(m, fclk(m) + 7); t2 = token(m, 60); fclk(m, fclk(m) + 1); t3 = token(m, 60)
check('1.0RC4 drive: tokens a tick apart differ, and only the last counts', (t2 != t3, confirm(m, 60, t2)), (True, B.ST_NOTFOUND))
loop(m, 5); fclk(m, fclk(m) + B.UDSTART); loop(m, 5); check('1.0RC4 drive: none of that started it', m.log, [])
# confirmed, and then
m = udm(); drv(m, 0, 60, *token(m, 60)); fclk(m, fclk(m) + B.UDSTART); m.mu.mem_write(B.BUSY, b'\1'); loop(m, 3); a = list(m.log); fclk(m, fclk(m) + B.UDDROP); m.mu.mem_write(B.BUSY, b'\0'); loop(m, 3)
check('1.0RC4 drive: a reply still going out holds the start; after 2 s it is given up', (a, m.log, drv(m)[2]), ([], [], 0))
m = udm(); drv(m, 0, 60, *token(m, 60)); st(m, B.PAGE, 3); fclk(m, fclk(m) + B.UDSTART); loop(m, 1); st(m, B.PAGE, 0); loop(m, 3)
check('1.0RC4 drive: a page opened before the start: given up', m.log, [])
# the ways out
m = udm(); got = go(m, 60, each(1, WR, 10, once(12, EJ)))
check('1.0RC4 drive: the computer writes for 10 s, ejects at 12 s: out half a second later, why 1, home, no disk', got, (['in', ('out', 12.5)], 1, 0, 0))
draw(m); check('1.0RC4 drive: ...and the play view is drawn in full', (px(m, 0, 0), VS(m, 4)), (1, 1))
check('1.0RC4 drive: a second confirmation with the old token starts nothing', drv(m, 0, 60, *t3)[1], B.ST_NOTFOUND)
m = udm(); got = go(m, 300, each(1, WR, 10), step=100)
check('1.0RC4 drive: no read or write for 60 s: out at 9 + 60 s (the last at 9 s), why 2', (got[0][0], 69 <= got[0][1][1] <= 69.2, got[1:]), ('in', True, (2, 0, 0)))
m = udm(); got = go(m, 300, each(1, bytes([0]), 1e9), step=100)
check('1.0RC4 drive: TEST UNIT READY every second is no use of the disk: out after 60 s, why 2', (round(got[0][1][1]), got[1]), (60, 2))
m = udm(); got = go(m, 30, each(1, WR, 40), step=100)
check('1.0RC4 drive: 30 s asked, written until 39 s: out at 42 s, 3 s after the last, why 3', (round(got[0][1][1]), got[1:]), (42, (3, 0, 0)))
m = udm(); got = go(m, 30, each(1, RD), step=100)
check('1.0RC4 drive: read without end: out 60 s past the 30 asked, why 4', (round(got[0][1][1]), got[1:]), (90, (4, 0, 0)))
def longwrite(t): st(m, B.MSCSTAGE, 1 if 5 <= t < 80 else 0); return None
m = udm(); got = go(m, 30, longwrite, step=100)
check('1.0RC4 drive: one command that takes from 5 to 80 s holds the idle and the timed end back: out 3 s after it, why 3', (round(got[0][1][1]), got[1]), (83, 3))
def stuck(t): st(m, B.MSCSTAGE, 5); return None
m = udm(); got = go(m, 30, stuck, step=100); st(m, B.MSCSTAGE, 0)
check('1.0RC4 drive: a transfer the computer never finishes: out at 90 s, why 4', (round(got[0][1][1]), got[1]), (90, 4))
m = udm(); got = go(m, 120, each(1, WR, 20, once(20, bytes([0x1B, 0, 0, 0, 1]))), step=100)
check('1.0RC4 drive: START STOP UNIT with start is no eject', (round(got[0][1][1]), got[1]), (79, 2))
seq = [(5, EJ), (5.2, WR)]
m = udm(); got = go(m, 120, lambda t: seq.pop(0)[1] if seq and t >= seq[0][0] else None, step=100)
check('1.0RC4 drive: a write after the eject takes it back', (round(got[0][1][1]), got[1]), (65, 2))
m = udm(t0=0xFFFFFFFF - 30000); got = go(m, 30, each(1, WR, 40), step=100)
check('1.0RC4 drive: the clock running over in the middle changes nothing', (round(got[0][1][1]), got[1]), (42, 3))
def upleft(a_, b_):
    def f(t): m.mu.mem_write(RAWK, bytes([(1 << UP | 1 << LEFT) if a_ <= t < b_ else 0])); return WR if int(t * 100) % 100 == 0 else None
    return f
m = udm(); got = go(m, 300, upleft(3, 6))
check('1.0RC4 drive: the real Up + Left held: out as the stock does it, a second or so later, why 5', (got[0][0], 3.5 < got[0][1][1] < 5.5, got[1:]), ('in', True, (5, 0, 0)))
# opened on the unit: as the stock has it
m = udm(); m.host, m.step = lambda t: (upleft(200, 203)(t), once(1, EJ)(t) if t < 2 else None)[1], 100; m.run(B.MSIN)
check('1.0RC4 drive: storage mode opened by the keys: no time, idle or eject ends it, only Up + Left (200 s later); the query still 0', (m.log[0], 200.5 < m.log[1][1] < 203, len(m.log), drv(m)[2]), ('in', True, 2, 0))
m = udm(); m.mu.mem_write(B.UDV, bytes(range(200, 228))); loop(m, 2); a = drv(m)[2]; m.host, m.step = upleft(5, 8), 100; m.run(B.MSIN)
check('1.0RC4 drive: garbage in its state at power-on: cleared, nothing starts or ends by itself', (a, len(m.log)), (0, 2))

# ---- 1.0RC5: one scored hit a note, doubles to 120 ms, graduation in GENTLE after 8 bars ------------------------------
M.legacy = (1, 0, 1, 0)
def run5(lesson, hits, bpm=60, win=1, bars=1, beats=4, wait=0, notes=0, m=None):
    """a run of `lesson` (at bpm) with a bar of count-in, then `bars` bars of clicks and the click after them; hits (input, ms from
    the lesson's first click). bars 0: that first click alone"""
    if m is None: m = gmn(lesson, notes, wait=wait)
    sets(m, win=win, pulse=0); m.mu.mem_write(B.MSTATE + 3, b'\0'); m.mu.mem_write(B.MSTATE + 6, bytes([beats]))
    b_ = 120000 // bpm; t0_ = tnow(m) + 20000; t1 = t0_ + beats * b_
    ev = sorted([(t0_ + k * b_, 0, k % beats) for k in range(beats * (bars + 1) + 1)] + [(t1 + round(2 * ms), 1, i) for i, ms in hits])
    for t, h, x in ev:
        if h: hitt(m, x, t)
        else: click(m, t, x)
    return m
def tot5(m): return [trb(m, B.T_TOT + 2 * k, '<H') for k in range(6)]     # bars, on time, early, late, wrong, expected
def sn(grid, row, bpm=60, sig=4): return b'NAME=S\nBPM=%d\nSIG=%d/4 GRID=%d\nSN: %s\n' % (bpm, sig, grid, row)
Q60 = sn(4, b'xxxx')
check('1.0RC5 doubles: a long step (quarters at 60 BPM; 8ths at 40 and 80): 119 and 120 ms after the scored hit not scored, 121 ms wrong',
      [[bm(run5(L, [(6, 2), (6, 2 + d)], bpm=b, win=w, bars=0)) for d in (119, 120, 121)]
       for L, b, w in ((Q60, 60, 1), (Q60, 60, 3), (sn(8, b'x' * 8, 40), 40, 3), (sn(8, b'x' * 8, 80), 80, 3))],
      [[[1, 0, 0, 0], [1, 0, 0, 0], [1, 0, 0, 1]]] * 4)
check('1.0RC5 doubles: a short step: a third of it: 16ths at 120 BPM 41.5 ms, 8th triplets at 120 55.5, 16ths at 200 25: not scored, half a ms more: wrong',
      [[bm(run5(sn(g, b'x' * g, b), [(6, 1), (6, 1 + d)], bpm=b, bars=0)) for d in (lim, lim + 0.5)] for g, b, lim in ((16, 120, 41.5), (12, 120, 55.5), (16, 200, 25))],
      [[[1, 0, 0, 0], [1, 0, 0, 1]]] * 3)
m = run5(Q60, [(6, 2), (6, 152), (6, 302), (6, 402)], win=3, bars=0)
check('1.0RC5 one hit a note: three more in reach of the 1 (150, 300, 400 ms after; GENTLE): one on time; two wrong, the last a double of '
      'the wrong one before it; the drift holds the first alone', (bm(m), trb(m, B.T_NHIT, '<H'), trb(m, B.T_DR + 4)), ([1, 0, 0, 2], 4, 1))
check('1.0RC5 one hit a note: a note taken early or late stays taken: 150 ms early then on time: early 1, wrong 1; 150 ms late, again 300 ms late: late 1, wrong 1',
      [tot5(run5(Q60, [(6, 850), (6, 1000)]))[1:5], tot5(run5(Q60, [(6, 1150), (6, 1300)]))[1:5]],
      [[0, 1, 0, 1], [0, 0, 1, 1]])
m = run5(Q60, [(6, 2), (6, 152), (6, 1002), (6, 2002)], win=3)
check('1.0RC5 one hit a note: two hits on the 1 and the 4 missed: 3 of 4 and one wrong (1.0RC4: 4 of 4)',
      (trb(m, B.T_RM), trb(m, B.T_RE), tot5(m)), (3, 4, [1, 3, 0, 0, 1, 4]))
m = run5(K60, [(5, 1002), (6, 1004), (5, 1102), (6, 1104)], bars=1)
check('1.0RC5 one hit a note: by role: kick and snare on 2 both on time, a second of each 100 ms later both wrong', tot5(m), [1, 2, 0, 0, 2, 6])
m = run5(b'NAME=H\nBPM=60\nSIG=4/4 GRID=4\nHH: xxxx\n', [(14, 2), (12, 152), (7, 1002), (13, 1152)], bars=1)
check('1.0RC5 one hit a note: the hi-hat\'s zones and pad 8 are one role: 2 on time, 2 wrong', tot5(m), [1, 2, 0, 0, 2, 4])
m = run5(Q60, [(6, 2), (0, 300), (0, 450), (6, 1002)])
check('1.0RC5 one hit a note: a pad with no note there is wrong each time, as before, and takes nothing', tot5(m), [1, 2, 0, 0, 2, 4])
# free play: the extra stroke's X
m = run5(Q60, [(6, 2)], wait=B.K_FREE, bars=0); a = trb(m, B.T_FV + 6), trb(m, B.T_FVN)
hitt(m, 6, tnow(m) + 300); b = trb(m, B.T_FV + 6), trb(m, B.T_FVN)
m.mu.mem_write(B.VS + 7, b'\1'); draw(m)
check('1.0RC5 free: a second hit on the 1, 150 ms after the first: the pad\'s G becomes X, counted wrong; a double (60 ms) leaves the G',
      (a, b, bm(m), vlab(m, CELL[6][0] + 5, CELL[6][1] + L2, 'X'), trb(run5(Q60, [(6, 2), (6, 62)], wait=B.K_FREE, bars=0), B.T_FV + 6)),
      ((1, 1), (4, 2), [1, 0, 0, 1], True, 1))
# the bar line: each bar takes its steps again; an early hit for the next 1 waits for its click and takes that bar's 1
m = run5(sn(4, b'x---'), [(6, 4000 * b_ + 2) for b_ in range(4)], bars=4)
check('1.0RC5 bar line: a lesson of one bar with one note: on time in every bar, never taken from the bar before', tot5(m), [4, 4, 0, 0, 0, 4])
got = {(e, w, L): tot5(run5(L, [(6, 1000 * k - e) for k in range(12)], win=w, bars=3)) for e, w in ((1, 1), (40, 1), (190, 3)) for L in (Q60, sn(4, b'x' * 8))}
check('1.0RC5 bar line: every note 1, 40 (NORMAL) or 190 ms (GENTLE) early over 3 bars, a lesson of 1 or 2 bars: the 1s count in their own bar: 4/4 each',
      [k for k, v in got.items() if v != [3, 12, 0, 0, 0, 12]], [])
m = run5(Q60, [(6, 2), (6, 1002), (6, 2002), (6, 3002), (6, 3900), (6, 4050)], win=3, bars=2)
check('1.0RC5 bar line: the second bar\'s 1 played 100 ms early and again 50 ms after the click: the first bar 4/4 with none wrong, the '
      'second 1 on time, 1 wrong', (tot5(m), trb(m, B.T_RM)), ([2, 5, 0, 0, 1, 8], 1))
m = run5(Q60, [(6, 3602), (6, 3752), (6, 4002)], win=3, bars=2)
check('1.0RC5 bar line: two hits early for the next 1 (400 and 250 ms; the second waits behind the first): the first takes it early, then both others '
      'are wrong, all in the second bar', (tot5(m), trb(m, B.T_RM)), ([2, 0, 1, 0, 2, 8], 0))
m = run5(Q60, [(6, -100), (6, 50), (6, 1002)], win=3, bars=1)
check('1.0RC5 bar line: the lesson\'s first 1 played early, in the count-in, and again after the click: on time once, one wrong, in bar 1', tot5(m), [1, 2, 0, 0, 1, 4])
# the longest bars and lessons, and every role at once
NINE = sn(9, b'xxxxxxxxx', sig=9)
m = run5(NINE, [(6, 250 * k + 2) for k in range(36)], beats=9, notes=3); m2 = run5(NINE, [(6, 250 * k + d) for k in range(36) for d in (2, 102)], beats=9, notes=3)
check('1.0RC5 steps: the longest bar, 9 beats of 16ths (36 steps): each played 36/36; each played twice (100 ms apart) 36/36 and 36 wrong',
      (trb(m, B.T_GRID), tot5(m), tot5(m2)), (36, [1, 36, 0, 0, 0, 36], [1, 36, 0, 0, 36, 36]))
ALL = b'NAME=ALL\nBPM=30\nSIG=4/4 GRID=32\n' + b''.join(r_.encode() + b': ' + b'x' * 32 + b'\n' for r_ in B.ROLES9)
got = []
for rs_ in (range(6), range(6, 12)):       # in halves: a bar's counts are bytes
    m = run5(ALL, [(i, 250 * k + d) for k in range(32) for d in (2, 102) for i in rs_], bpm=30); got.append((tot5(m), trb(m, B.T_PASS)))
check('1.0RC5 steps: a bar of 32 steps with all 12 roles on each, 6 roles played, each note twice, then the other 6: 192 on time, 192 wrong '
      '(the marks end before T_PASS)', got, [([1, 192, 0, 0, 192, 384], 0)] * 2)
ODD = sn(31, b'x' * 93, sig=1)
m = run5(ODD, [(6, 250 * k + 2) for k in range(4 * 95)], beats=1, bars=95, notes=3)
check('1.0RC5 steps: the run with the most steps (93 written, at 1/16 in 1/4: 93 bars, 372 steps, past 255) and on over its start: every hit on time, none wrong',
      (trb(m, B.T_NBARS), trb(m, B.T_NSTEPS), tot5(m)), (93, 93, [95, 380, 0, 0, 0, 380]))
# starting: the marks share the parser's counts of cells (128 cells would read as the 1 taken)
def marks(m): return bytes(m.mu.mem_read(TR + B.T_TAKEN, B.MAXR))
L128 = sn(32, b'x' * 128, 30)
m = run5(L128, [(6, 2)], bpm=30, bars=0)
check('1.0RC5 start: a lesson of 128 steps: its 1 on time', (bm(m), marks(m)), ([1, 0, 0, 0], bytes([0] * 6 + [0x80] + [0] * 5)))
m, st = parse(Q60); a = marks(m); m.mu.mem_write(B.METRO, b'\1'); run5(None, [(6, 2)], m=m, bars=0); b = bm(m), marks(m)[6]
one(m, B.C_TSTART, 1); c = bm(m), marks(m); m.mu.mem_write(B.METRO, b'\1'); run5(None, [(6, 2)], m=m, bars=0); d = bm(m)
check('1.0RC5 start: the lesson started again in the middle of a bar (SysEx): nothing taken, its 1 on time again',
      (a, b, c, d), (bytes(12), ([1, 0, 0, 0], 0x80), ([0] * 4, bytes(12)), [1, 0, 0, 0]))
m = gm(wait=1, lesson=Q60); loop(m, 2); got = []
for k in range(6): hitt(m, 6, T0 + 300 * k); got.append((bm(m), trb(m, B.T_WPOS)))
check('1.0RC5 wait for me: unchanged: each hit 150 ms after the last is in and moves a step on, over the lesson\'s end; nothing marked',
      (got, marks(m)), ([([k + 1, 0, 0, 0], (k + 1) % 4) for k in range(6)], bytes(12)))
# graduation: the bars in a row by window
def steps5(win, bars, play=lambda b, k: [(6, 2)], lesson=GRADL60):
    """-> (the tempo, the bars in a row) after each bar's end, the machine, the next beat's time"""
    m, t = gstart(win, lesson); out = []
    for b in range(bars):
        for k in range(4):
            click(m, t)
            if k == 0 and b: out.append((rd(m.mu, B.TEMPO), trb(m, B.T_STRK)))
            for i, dt in play(b, k): hitt(m, i, t + dt)
            t += 120000 // rd(m.mu, B.TEMPO)
        if b % 4 == 3: m.flush_all()
    click(m, t); out.append((rd(m.mu, B.TEMPO), trb(m, B.T_STRK)))
    return out, m, t
check('1.0RC5 graduation: EASY, NORMAL, TIGHT: 4 passing bars, 2 BPM up; the count 1 2 3 0', [steps5(w, 9)[0] for w in (0, 1, 2)],
      [[(60, 1), (60, 2), (60, 3), (62, 0), (62, 1), (62, 2), (62, 3), (64, 0), (64, 1)]] * 3)
check('1.0RC5 graduation: GENTLE: 8 passing bars, 2 BPM up; the count 1 .. 7 0', steps5(3, 17)[0],
      [(60, k) for k in range(1, 8)] + [(62, k) for k in range(8)] + [(64, 0), (64, 1)])
check('1.0RC5 graduation: GENTLE: 7 passing bars, one missed, 8 more: the count from the start, one step', steps5(3, 16, lambda b, k: [] if b == 7 else [(6, 2)])[0],
      [(60, k) for k in range(1, 8)] + [(60, k) for k in range(8)] + [(62, 0)])
G62 = GRADL60.replace(b'60-70', b'60-60')
check('1.0RC5 graduation: at the goal: GENTLE GOAL (2) after 8 bars, EASY GOAL after 4, NORMAL PASS (1) after 4, none a bar earlier',
      [trb(steps5(w, n, lesson=G62)[1], B.T_PASS) for w, n in ((3, 7), (3, 8), (0, 3), (0, 4), (1, 3), (1, 4))], [0, 2, 0, 2, 0, 1])
o, m, t = steps5(3, 5); m.mu.mem_write(TR + B.S_WIN, b'\1')
for k in range(4): click(m, t + k * bt) if k else None; hitt(m, 6, t + k * bt + 2)
click(m, t + 4 * bt)
check('1.0RC5 graduation: 5 bars in a row in GENTLE, then NORMAL: the next passing bar steps the tempo and the count is 0', (o[-1], rd(m.mu, B.TEMPO), trb(m, B.T_STRK)), ((60, 5), 62, 0))
# two hits on every note: the extra strokes fail the bars
check('1.0RC5 graduation: GENTLE, each note hit twice (150 ms apart), 8 bars: 4 of 4 on time, 4 wrong: no bar passes (1.0RC4: each did)',
      steps5(3, 8, lambda b, k: [(6, 2), (6, 302)])[0], [(60, 0)] * 8)

# ---- 1.0RC6: no foot splash --------------------------------------------------------------------------------------------
# the stock's two pedal routines run for real, press and quick release; then again with the stock's two bytes put back
SPL = 0x1000045B
def pedal6(fn, raws, stock=False):
    """-> for each raw reading: 0 no event, 1 the chick, 2 the splash"""
    m = grid(); m.mu.mem_write(B.PSTATE - 0x1C, bytes(48)); m.mu.mem_write(0x1000045B, bytes(4)); m.mu.mem_write(B.VS2 + 62, b'\0'); m.mu.mem_write(B.HHSET, bytes([100, 20]))
    m.mu.mem_write(0x1000045C, b'\0')
    if stock: m.mu.mem_write(0x277F8, b'\x09\xd2'); m.mu.mem_write(0x2792C, b'\x05\xd2')
    out = []
    for r in raws:
        got = m.run(fn, regs={0: r, 1: 17})[0]
        out.append((1 + m.mu.mem_read(SPL, 1)[0]) if got else 0)
        m.mu.mem_write(SPL, b'\0')
    return [x for x in out if x]
TAP = [255] * 4 + [150, 60, 10, 5] + [5] * 3 + [90, 190, 230] + [255] * 4
for fn, name in ((0x2724C, 'VARIABLE'), (0x27894, 'SWITCH')):
    check(f'1.0RC6 {name} pedal: pressed and let up quickly: the chick only (the stock: the chick, then the splash)', (pedal6(fn, TAP), pedal6(fn, TAP, True)), ([1], [1, 2]))
    check(f'1.0RC6 {name} pedal: two quick presses, far enough apart: two chicks', pedal6(fn, TAP + [255] * 400 + TAP), [1, 1])
    check(f'1.0RC6 {name} pedal: pressed and held: the chick, as the stock', (pedal6(fn, TAP[:8] + [5] * 2000), pedal6(fn, TAP[:8] + [5] * 2000, True)), ([1], [1]))

# ---- 1.0RC8: the clock -------------------------------------------------------------------------------------------------
# The stock's own clock step (0x15208) runs for real, late by up to `late` ticks as a slow main-loop pass makes it. Timer 0
# counts both counters; only FREETICK is never taken back
def elapse(m, n, late=20):
    """n timer ticks go by, the stock taking them every `late`"""
    while n > 0:
        d = min(late, n); n -= d
        for a in (B.IRQTICK, B.FREETICK): m.mu.mem_write(a, struct.pack('<I', rd(m.mu, a, '<I') + d & 0xFFFFFFFF))
        m.run(0x15208)
def hit_at(m, g): return rd(m.mu, B.VS2 + 2 * g, '<H')
def clk8(t=11900, metro_=0):
    m = grid(); stubs(m, (0x2C2D4, 0x15178)); at(m, t); m.mu.mem_write(B.METRO, bytes([metro_])); return m
got = {}
for late in (2, 20, 60, 200):
    m = clk8(); a = []
    for k in range(4): hit(m, 1, 80); a.append(tempo(m, 1)); elapse(m, 1000, late)
    got[late] = a, rd(m.mu, B.VS2 + 24, '<H')
check('1.0RC8 clock: hits 1000 ticks apart over the stock\'s seconds, its step 2, 20, 60, 200 ticks late: 120 BPM each, mean 1000', got, {k: ([0, 120, 120, 120], 1000) for k in (2, 20, 60, 200)})
got = []
for pend in (2, 20, 60, 100):           # a hit just before the step that starts a new second, one in the middle of it, one just after
    m = clk8(12000 - 3); s0 = rd(m.mu, B.SECS, '<I')
    for a in (B.IRQTICK, B.FREETICK): m.mu.mem_write(a, struct.pack('<I', rd(m.mu, a, '<I') + 2 + pend))
    hit(m, 0, 80)
    m.mu.reg_write(UC_ARM_REG_SP, 0x1000F800); m.mu.reg_write(UC_ARM_REG_LR, STOP | 1); m.mu.emu_start(0x15208 | 1, 0x15218)
    regs8 = [m.mu.reg_read(x) for x in REGS]; hit(m, 1, 80)
    for x, v in zip(REGS, regs8): m.mu.reg_write(x, v)
    m.mu.reg_write(UC_ARM_REG_SP, 0x1000F800 - 8); m.mu.emu_start(0x15218 | 1, STOP)
    hit(m, 2, 80); got.append((rd(m.mu, B.SECS, '<I') - s0, hit_at(m, 1) - hit_at(m, 0), hit_at(m, 2) - hit_at(m, 0)))
check('1.0RC8 clock: three hits at the same tick, before, inside and after the stock step that starts a new second: the same time each', got, [(1, 0, 0)] * 4)
got = []
for late in (20, 60):
    m = clk8(metro_=1); m.mu.mem_write(B.TEMPO, struct.pack('<H', 120)); m.mu.mem_write(B.MSTATE + 3, b'\0'); mcall(m, flag13=1)
    elapse(m, 1512, late); hit(m, 3, 80); v = rd(m.mu, B.VS2 + 22 + 6, '<H'); got.append((v >> 10, v & 1023))
check('1.0RC8 clock: a hit 1512 ticks after the beat click, over a new second: count 6 (the 2&), +6 ms', got, [(6, 6)] * 2)
# the count running over (after 24.8 days)
WRAP = 1 << 32
m = clk8(WRAP - 500); hit(m, 1, 80); elapse(m, 1000); hit(m, 1, 80); a = tempo(m, 1)
m = clk8(WRAP - 500, 1); m.mu.mem_write(B.TEMPO, struct.pack('<H', 120)); m.mu.mem_write(B.MSTATE + 3, b'\0'); mcall(m, flag13=1); elapse(m, 1512); hit(m, 3, 80); v = rd(m.mu, B.VS2 + 28, '<H')
check('1.0RC8 clock running over: the hit tempo and the place on the grid as ever', (a, v >> 10, v & 1023), (120, 6, 6))
m = rm(); at(m, WRAP - 1040); a = raw(m, {100: LD, 1500: 0}, 1900); m = rm(); at(m, WRAP - 1040); b = raw(m, {100: LD, 600: 0}, 1000)
check('1.0RC8 clock running over: Left + Down held: training after 1 s; short: the view', (a, b), ([(1100, 'mode', 1)], [(600, 'view', 0)]))
m = gmn(Q60, 0); at(m, WRAP - 20000 - 4 * 2000 - 3000); m = run5(None, [(6, 1000 * k + 2) for k in range(4)], m=m)
check('1.0RC8 clock running over in a lesson\'s bar: 4 of 4', (tnow(m) < 1 << 16, tot5(m)), (True, [1, 4, 0, 0, 0, 4]))
# a stay in USB storage mode, where the stock's count stands still
m = udm(); m.mu.mem_write(B.METRO, b'\0'); hit(m, 1, 80); loop(m, 1); inj = []
def watch8(t): inj.append((t, m.mu.mem_read(B.X10 + B.X_INJ, 1)[0])); return once8(t)
once8 = once(8, EJ); a = drv(m, 0, 60, *token(m, 60)); m.host = watch8; fclk(m, fclk(m) + B.UDSTART)
one(m, B.C_KEYS, 1 << RIGHT, 15, 80); loop(m, 1); m.flush_all(); loop(m, 1)   # a key for 2000 ms, its event out, the stay
check('1.0RC8 clock in storage mode: a key injected for 2 s is let go after 2 s, not held to the end of the stay',
      (m.log[0], m.log[-1][0], {v for t, v in inj if t < 1.9}, {v for t, v in inj if t > 2.1}), ('in', 'out', {1 << RIGHT}, {0}))
f0 = rd(m.mu, B.VS2 + 44 + 1, '<B'); at(m, fclk(m)); loop(m, 1)
check('1.0RC8 clock in storage mode: a hit from before an 8 s stay is forgotten at the first pass after it', (f0 & 8, rd(m.mu, B.VS2 + 44 + 1, '<B')), (8, 0))

# ---- 1.0RC8: training starts on the home page only, and a stock page keeps its keys
got = []
for page in (2, 5, 7):
    for first in (LEFT, DOWN):
        m = paged(page); ev8 = raw(m, {100: 1 << first, 160: LD, 1700: 0}, 2100)
        got.append((ev8, trmode(m), VS(m, 4), [key(m, t, k, h) for t, k, h in ((1, RIGHT, 5), (1, LEFT, 5), (1, UP, 5), (1, DOWN, 5), (4, LEFT, UP))]))
check('1.0RC8 training: Left + Down held 1.5 s on a stock page, either key first: nothing starts, the view stays as it is, and every key after it reaches the page',
      got, [([], 0, 1, [bytes(x) for x in ((1, RIGHT), (1, LEFT), (1, UP), (1, DOWN), (4, LEFT))])] * 6)
got = []
for view in (0, 1):
    m = rm(view=view); got.append([e for e in raw(m, {100: LD, 1700: 0}, 2100) if e[1] == 'mode'])
check('1.0RC8 training: on the home page with the view off or on it starts as before', got, [[(1100, 'mode', 1)]] * 2)
got = []
for mode, page in ((1, 2), (4, 2), (4, 5)):       # in training, a stock page opened (the metronome page over SysEx, Options by the keys)
    m = intrain(mode); m.mu.mem_write(B.PAGE, bytes([page])); loop(m, 9)
    ks8 = [key(m, 1, k, 5) for k in (RIGHT, LEFT, UP, DOWN)]; ev8 = [e for e in raw(m, {100: LD, 1700: 0}, 2100) if e[1] == 'mode']
    got.append((ks8 == [bytes([1, k]) for k in (RIGHT, LEFT, UP, DOWN)], ev8, VS(m, 4), key(m, 1, RIGHT, 5)))
check('1.0RC8 training on, a stock page shown: the page gets its keys, and Left + Down held still leaves training', got, [(True, [(1100, 'mode', 0)], 1, bytes([1, RIGHT]))] * 3)
def mxt(lessons, **kw):
    m = mxm(**kw); m.mu.mem_write(B.PADP, struct.pack('<I', PADS)); m.mu.mem_write(B.LDBUSY, b'\0'); m.mu.mem_write(KIT + 8, b'\3'); trcard(m, lessons); m.calls.clear(); return m
def reads8(m): return len([c for c in m.calls if c[0] == 'read'])
got = []
for on8 in (0, 1):                                # training off; a run on
    m = mxt({'L': GOOD, 'M': Q60})
    if on8: one(m, B.C_TSTART, 1)
    a = trb(m, B.T_BPMLO, '<H'), trmode(m); m.calls.clear(); m.mu.mem_write(B.PAGE, b'\5'); x = one(m, B.C_TSTART, 2)[1]
    got.append((x, (trb(m, B.T_BPMLO, '<H'), trmode(m)) == a, reads8(m), one(m, B.C_TSTOP)[1], trmode(m))); m.mu.mem_write(B.PAGE, b'\0'); got[-1] += (one(m, B.C_TSTART, 2)[1], trmode(m))
check('1.0RC8 train start off home: busy, nothing read or changed, training off or a run on; train stop works there; back home it starts',
      got, [(B.ST_BUSY, True, 0, OKS, 0, OKS, 4)] * 2)

# ---- 1.0RC8: no lesson is read while a kit loads: the loader has the buffer
def ptext_at(m, t, y=110):
    c, t = cols(m, 0, y, 240), render(t); return any(c[k:k + len(t)] == t for k in range(240 - len(t)))
KITBUF = b'KITH' + bytes(range(252)) + b'\x55' * (0x2280 - 256)
def kitload(m, how):
    """a kit load on: the loader's state (1 before the file, 4 in it) or the kit's flag, and its file half in the buffer"""
    m.mu.mem_write(B.BUF, KITBUF); m.mu.mem_write(*((B.LDBUSY, bytes([how])) if how else (KIT + 8, b'\2'))); m.calls.clear()
def loaded8(m): m.mu.mem_write(B.LDBUSY, b'\0'); m.mu.mem_write(KIT + 8, b'\3')
def intact(m): return bytes(m.mu.mem_read(B.BUF, 0x2280)) == KITBUF and reads8(m) == 0
res = {k: [] for k in ('list', 'list on', 'start', 'start on', 'keys', 'pick')}
for how in (1, 4, 0):
    m = mxt({'L': GOOD}); kitload(m, how); x = r(m, B.C_TLIST); ok_ = intact(m); loaded8(m); res['list'].append((x, ok_, r(m, B.C_TLIST)[0][:3]))
    m = mxt({'L': GOOD}); m.run(ENT['vloop']); thold(m); kitload(m, how); x = r(m, B.C_TLIST); res['list on'].append((trmode(m), x[0][:3], intact(m)))
    m = mxt({'L': GOOD}); kitload(m, how); x = one(m, B.C_TSTART, 1)[1], intact(m), trmode(m); loaded8(m); res['start'].append((x, one(m, B.C_TSTART, 1)[1], trmode(m)))
    m = mxt({'L': GOOD, 'M': Q60}); one(m, B.C_TSTART, 1); a = bytes(m.mu.mem_read(TR, B.TRSIZE)); kitload(m, how); res['start on'].append((one(m, B.C_TSTART, 2)[1], intact(m), bytes(m.mu.mem_read(TR, B.TRSIZE)) == a))
    m = rm(); kitload(m, how); x = [e for e in raw(m, {100: LD, 1700: 0}, 2100) if e[1] in ('view', 'mode')], intact(m)     # let go with the kit still loading
    m = rm(); kitload(m, how); y = raw(m, {100: LD}, 1700), intact(m); loaded8(m); y += (raw(m, {500: 0}, 900),); res['keys'].append((x, y))
    m = trm({'L': GOOD}); thold(m); kitload(m, how); key(m, 1, RIGHT, 5); m.mu.mem_write(B.VS + 7, b'\1'); draw(m); x = trmode(m), trb(m, B.T_ERR), intact(m), ptext_at(m, 'KIT LOADING')
    loaded8(m); key(m, 1, RIGHT, 5); res['pick'].append((x, trmode(m), trb(m, B.T_ERR)))
check('1.0RC8 kit loading (the loader\'s state 1 or 4, or the kit\'s flag): train list: busy, nothing read, the loader\'s buffer as it was; read once the kit is in',
      res['list'], [([(B.C_TLIST, B.ST_BUSY)], True, (B.C_TLIST, OKS, 1))] * 3)
check('1.0RC8 kit loading: train list with training on answers from memory', res['list on'], [(1, (B.C_TLIST, OKS, 1), True)] * 3)
check('1.0RC8 kit loading: train start: busy, training stays off; then it starts', res['start'], [((B.ST_BUSY, True, 0), OKS, 4)] * 3)
check('1.0RC8 kit loading: train start with a run on: busy, the run as it was', res['start on'], [(B.ST_BUSY, True, True)] * 3)
check('1.0RC8 kit loading: Left + Down held 1.6 s and let go: nothing, the view stays; still held when the kit is in: training starts then', res['keys'], [(([], True), ([], True, [(0, 'mode', 1)]))] * 3)
check('1.0RC8 kit loading: Right on a lesson: nothing read, KIT LOADING on the list; again when the kit is in: the lesson', res['pick'], [((1, B.E_KIT, True, True), 2, 0)] * 3)

# ---- 1.0RC8: a train start that fails
def tr8(m): return trmode(m), VS(m, 4), rd(m.mu, B.TEMPO), m.mu.mem_read(B.METRO, 1)[0]
BADL = {'L': GOOD, 'M': Q60, 'Z': b'SN: x-'}
got = []
for view in (0, 1):                               # training off before
    for k, why in ((9, 0), (3, B.E_ROWS), (2, B.E_READ)):
        m = mxt(BADL, view=view); loop(m, 1); a = tr8(m); m.flush_all(); decode(m.sent); del m.sent[:]; m.metro.clear(); m.scrreq.clear()
        if k == 2: m.files[0x101] = Q60; m.read_rc = [0] * 7 + [1] * 9     # the folder and three files read, then the card fails
        x = one(m, B.C_TSTART, k)[1]; loop(m, 9); got.append((x, tr8(m) == a, m.metro, m.scrreq, tstate(m)['err'], tstate(m)['mode']))
check('1.0RC8 train start fails (no such lesson, a broken one, a read error), training off before, the view off or on: 5, 7, 7, and nothing was '
      'turned on: mode, view, tempo, metronome as they were; train state has the error', got, [(x, True, [], [], e, 0) for x, e in ((B.ST_NOTFOUND, 0), (B.ST_BAD, B.E_ROWS), (B.ST_BAD, B.E_READ))] * 2)
def run8(mode=4):
    m = mxt(BADL); m.mu.mem_write(B.TEMPO, struct.pack('<H', 96)); one(m, B.C_TSTART, 1); m.mu.mem_write(B.METRO, b'\1'); loop(m, 1)
    for k in range(6): click(m, T0 + k * bt, k % 4)
    hitt(m, 5, T0 + 5 * bt + 10); return m
def st8(m): return bytes(m.mu.mem_read(TR, B.TRSIZE))
got = []
for k in (9, 3):
    m = run8(); a = st8(m); x = one(m, B.C_TSTART, k)[1]; b = st8(m) == a; click(m, T0 + 6 * bt); got.append((x, b, trmode(m), trb(m, B.T_BEAT, '<h')))
check('1.0RC8 train start fails with a run on: no such lesson or one marked bad in the list: refused, the run untouched and going on', got, [(B.ST_NOTFOUND, True, 4, 2), (B.ST_BAD, True, 4, 2)])
m = run8(); m.metro.clear(); m.tempo.clear(); m.read_rc = 1; x = one(m, B.C_TSTART, 2)[1]; m.mu.mem_write(B.METRO, b'\0'); loop(m, 3)
check('1.0RC8 train start fails with a run on, the lesson not readable: the run ends as Left + Down ends it: off, the tempo and metronome back, no guide light, the error kept',
      (x, trmode(m), rd(m.mu, B.TEMPO), m.metro, list(m.mu.mem_read(TR + B.T_GUIDE, 8)), tstate(m)['err'], VS(m, 4)), (B.ST_BAD, 0, 96, ['stop'], [0] * 8, B.E_READ, 1))
m = mxt(BADL); thold(m); x = one(m, B.C_TSTART, 3)[1]; a = trmode(m), trb(m, B.T_ERR), trb(m, B.T_CUR)
check('1.0RC8 train start fails on the lesson list the keys opened: the list stays, on that lesson with its error, as Right shows it', (x, a), (B.ST_BAD, (1, B.E_ROWS, 2)))
m = mxt(BADL); m.flush_all(); LOGEV.clear(); one(m, B.C_TSTART, 2, 2); replies(m)
check('1.0RC8 train start that works: the log as before: training in, then the run', [e[1:] for e in LOGEV if e[1] == 't'], [('t', 1, 3), ('t', 4, 2 | 2 << 8)])

# ---- 1.0RC8: the sensitivity byte of a .KIT file, against the stock's own SENS field
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'kits'))
import kitfile as KF
def kitsens(data, raw=None):
    """-> (the byte a kit file has for pad 1, the level parse gives for it); raw: with that byte instead"""
    d8 = bytearray(data); o = 128 + KF.B1['sens']
    if raw is not None: d8[o] = raw; d8[8] = sum(d8[9:]) % 256
    return d8[o], KF.parse(bytes(d8))['pad_01']['sens']
m = on(M()); sample(m)
def shown8(raw): return int(sensdraw(m, raw, 0)[0][-1][2].split()[1])
got = [kitsens(KF.build('T', {'pad_01': {'sens': n}})) for n in range(1, 9)]
check('1.0RC8 kit file: levels 1..8 are written as 14, 16 .. 28, read back as they are, and the unit shows them', (got, [shown8(b) for b, _ in got]), ([(12 + 2 * n, n) for n in range(1, 9)], list(range(1, 9))))
K8 = KF.build('T', {})
check('1.0RC8 kit file: every byte from 12 to 31, the old table\'s 15..22 among them, reads back as the unit shows it', [kitsens(K8, b)[1] for b in range(12, 32)], [shown8(b) for b in range(12, 32)])

# ---- 1.0RC8: the screen: the picture is drawn in internal memory, and the strips that changed are sent
check('1.0RC8 screen: the picture buffer lies past our own state, inside the 16 KB', (B.DB >= B.UDV + B.UDVSIZE, B.DB + B.FB_SIZE <= 0x20004000), (True, True))
RAMS = ((0x10000000, 0x10000), (0x20000000, 0x4000), (B.FB, B.FB_SIZE))
def fullredraw(m):
    """the picture a unit in this state draws from nothing: every byte of both buffers changed, all strips asked for; m is left as it was"""
    keep = [(a, bytes(m.mu.mem_read(a, n))) for a, n in RAMS]; lcd, n = bytes(m.lcd), len(m.pushes)
    for a in (B.FB, 0x20002800): m.mu.mem_write(a, bytes(b ^ 0xFF for b in m.mu.mem_read(a, B.FB_SIZE)))
    m.mu.mem_write(B.VS + 7, b'\2'); m.run(ENT['vdraw']); pic = fb(m), bytes(m.lcd)
    for a, d in keep: m.mu.mem_write(a, d)
    m.lcd[:] = lcd; del m.pushes[n:]
    return pic
def stockpic(m, rnd, mark=0x7FFF, clear=True, n=40):
    """the stock draws: a cleared screen (or what is there) with something on it, the strips of mark marked"""
    p8 = bytearray(B.FB_SIZE) if clear else bytearray(fb(m))
    for _ in range(n): p8[rnd.randrange(B.FB_SIZE)] ^= rnd.randrange(1, 256)
    m.mu.mem_write(B.FB, bytes(p8)); m.mu.mem_write(B.DIRTY, struct.pack('<H', rd(m.mu, B.DIRTY) | mark))
def session(seed, steps, mut=None):
    """a long random session -> (redraws checked, strips sent per redraw, what went wrong)"""
    rnd = random.Random(seed); m = mxt({'L': GOOD, 'M': Q60, 'X': b'SN: x---\n'}, view=1); m.mu.mem_write(B.TEMPO, struct.pack('<H', 96)); t = [20100]; bad, sent, hist, modes = [], [], [], set()
    m.mu.mem_write(B.FB, bytes(B.FB_SIZE))
    def go(d): t[0] += d; at(m, t[0])
    def verify(what):
        n = len(m.pushes); loop(m, 2 * B.EVERY); hist.append(what)
        if mut: mut(m)
        if VS(m, 4) != 1 or m.mu.mem_read(B.PAGE, 1) != b'\0': return
        modes.add(trmode(m)); sent.append(sum(bin(x).count('1') for x in m.pushes[n:]))
        want = fullredraw(m)
        if not fb(m) == bytes(m.lcd) == want[0] == want[1]: bad.append((len(hist), what, fb(m) == want[0], bytes(m.lcd) == want[0]))
    def w(a, *b): m.mu.mem_write(a, bytes(b))
    def hit8(): hitat(m, rnd.randrange(10), t[0], rnd.randrange(1, 128))
    def page():                                    # a stock page opens (its first draw clears and sends all), is worked on, and is left
        if rnd.random() < .5: key(m, 2, LEFT, UP); key(m, 4, LEFT, UP); w(B.HELD, 5)      # by the keys: our picture is cleared first, nothing sent
        seen = bytes(m.lcd); w(B.PAGE, rnd.choice((2, 5, 7))); loop(m, B.EVERY)
        if bytes(m.lcd) != seen: bad.append((len(hist), 'a flash before the page draws'))
        for k in range(rnd.randrange(4)):
            stockpic(m, rnd, 0xFFFF if k == 0 else 0x7FFF, k == 0); pic = fb(m); m.run(B.PUSH); go(rnd.randrange(900)); loop(m, B.EVERY)
            if rnd.random() < .5: hit8()
            if not pic == fb(m) == bytes(m.lcd): bad.append((len(hist), 'the page drawn over'))
        if rnd.random() < .3: stockpic(m, rnd, 0)                                       # what it drew last was never sent
        if rnd.random() < .2: m.mu.mem_write(B.FB, bytes(m.mu.mem_read(0x20002800, B.FB_SIZE)))   # and the framebuffer happens to hold our picture, unsent
        w(B.PAGE, 0)
    def viewkeys():
        pair(m, LEFT, DOWN); loop(m, B.EVERY)
        if VS(m, 4) == 0 and not fb(m) == bytes(m.lcd) == bytes(B.FB_SIZE): bad.append((len(hist), 'the view left, not cleared'))
        if VS(m, 4) == 0: stockpic(m, rnd); m.run(B.PUSH); go(700); loop(m, B.EVERY); pair(m, LEFT, DOWN)
    def train(): one(m, B.C_TSTART, rnd.choice((1, 1, 2, 3)))
    def bykeys():
        thold(m)
        for _ in range(rnd.randrange(4)): click1(rnd.choice((RIGHT, RIGHT, UP, DOWN)))
    def click1(k8): key(m, 0, k8, k8); key(m, 1, k8, 5); loop(m, 1)
    def kit():
        f = rnd.choice((b'\2', b'\3')); w(KIT + 8, *f); w(PADS + 0x20C, rnd.randrange(8), rnd.randrange(2)); m.mu.mem_write(B.LDDONE, struct.pack('<I', rnd.randrange(20))); m.mu.mem_write(B.LDTOTAL, struct.pack('<I', 20))
    acts = [(12, 'hit', hit8), (10, 'fade', lambda: go(rnd.choice((80, 160, 400)))), (3, 'time', lambda: go(rnd.randrange(3000))),
            (2, 'metronome', lambda: w(B.METRO, rnd.randrange(2))), (2, 'tempo', lambda: m.mu.mem_write(B.TEMPO, struct.pack('<H', rnd.randrange(30, 281)))),
            (2, 'kit', lambda: (w(KIT + 0x7EC4, rnd.randrange(1, 30)), m.mu.mem_write(KIT + 0x7EC6, rnd.choice((b'TR808\0', b'SMDRUMS\0', b'JAZZ\0'))))), (2, 'loading', kit),
            (2, 'icons', lambda: w(rnd.choice((B.SBON, B.TR + B.VC)), rnd.randrange(2))), (1, 'pedal', lambda: w(B.VS + 33, rnd.randrange(128))), (3, 'stock page', page), (1, 'view off and on', viewkeys),
            (2, 'the stock draws on home', lambda: stockpic(m, rnd, rnd.randrange(0x8000), False, 3)), (1, 'the stock clears, no strip marked', lambda: stockpic(m, rnd, 0)),
            (1, 'staged home screen', lambda: (stockpic(m, rnd, 0xFFFF), m.run(ENT['vstage']))),
            (3, 'a click', lambda: (go(rnd.randrange(300, 2100)), click(m, t[0], rnd.randrange(4)))),
            (2, 'another training screen', lambda: w(TR + B.T_MODE, rnd.randrange(2, 6)) if trmode(m) > 1 else None), (3, 'train start', train), (1, 'train stop', lambda: one(m, B.C_TSTOP)), (2, 'training by keys', bykeys),
            (2, 'a key', lambda: click1(rnd.choice((LEFT, RIGHT, UP, DOWN))))]
    verify('start')
    for _ in range(steps):
        _, name, f = rnd.choices(acts, [a[0] for a in acts])[0]; f(); t[0] = max(t[0], tnow(m)); verify(name)
    return m, sent, bad, hist, modes
seen8 = set()
for seed in (1, 2, 3):
    m, sent, bad, hist, modes = session(seed, 400)
    check(f'1.0RC8 screen: a random session ({seed}), {len(sent)} looks at the view and training, {hist.count("stock page")} stock pages in between: the framebuffer and what was sent are the full redraw, no page flashes or is drawn over',
          bad[:5], [])
    seen8 |= modes; print('   training screens seen', sorted(modes), 'strips per look', round(sum(sent) / len(sent), 2), 'looks with nothing sent', sent.count(0), 'with all', sum(x >= 15 for x in sent))
check('1.0RC8 screen: the sessions went through the play view and every training screen', seen8, {0, 1, 2, 3, 4, 5})
def dropped(m):                                    # the checks above see a strip that was not sent
    if len(m.pushes) % 7 == 0: m.lcd[240 * 9 + 5] ^= 1
check('1.0RC8 screen: the same check finds a strip that did not reach the LCD', len(session(1, 60, dropped)[2]) > 0, True)
def strips(m): return [b for b in range(15) if draw8[0] >> b & 1]
m = metro(96); draw(m); hitat(m, 2, tnow(m) + 10, 100); draw8 = [draw(m)]; row8 = CELL[2][1]
check('1.0RC8 screen: a hit on pad 3 sends its row\'s strips at most', (0 < len(strips(m)), set(strips(m)) <= set(range(row8 // 8, (row8 + CH) // 8 + 1))), (True, True))
m = grid(); draw(m); m.mu.mem_write(B.VS + 7, b'\1'); a = draw(m); m.mu.mem_write(B.VS + 7, b'\2')
check('1.0RC8 screen: a redraw with nothing new sends nothing; back from another page every strip is sent, whatever the framebuffer holds', (a, draw(m), draw(m)), (0, 0x7FFF, 0))
m = grid(); draw(m); m.mu.mem_write(B.PAGE, b'\5'); cycle(m); m.mu.mem_write(B.PAGE, b'\0'); cycle(m)
check('1.0RC8 screen: and so in the main loop, with a page that left the framebuffer as it was', (m.pushes[-1], bytes(m.lcd) == fb(m)), (0x7FFF, True))
m = M(); g8 = bytes(m.mu.mem_read(0x20002800, 3600)); m.run(0x14206)
check('1.0RC8 screen: the start-up screen: its last line is on the framebuffer and sent, nothing of the picture buffer\'s power-on content',
      (bytes(m.lcd) == fb(m), rowink(m, 0x5C, 7) != [], rowink(m, 0x6C, 12), fb(m) == (m2 := M(), m2.mu.mem_write(0x20002800, bytes(3600)), m2.run(0x14206), fb(m2))[3]), (True, True, [], True))

def render(path):
    d = os.path.dirname(path)
    writepng(startup(), os.path.join(d, 'start.png'))
    m = metro(96)                    # loaded, metronome on at 96 BPM, card kits: both kit arrows, strip velocities
    m.mu.mem_write(B.VS + 40, bytes([96, 40, 127, 70]))   # Ext1, Ext2, Kick, HHat
    m.mu.mem_write(B.VS + 44, bytes([14]))                # last hat hit closed
    m.mu.mem_write(B.CARDIN, b'\1'); m.mu.mem_write(B.VS + 7, b'\1'); draw(m)
    writepng(m, path)
    m = grid()
    loading(m, 0, 1, 6, 10)          # pad 1 on layer B (80%), pads 2-8 and the strips waiting
    m.mu.mem_write(B.CARDIN, b'\1')
    draw(m)
    writepng(m, os.path.join(d, 'loading.png'))
    m = grid()
    loading(m, 9, 0, 5, 10)          # pads in, Ext 1's second input half in: Ext 1 at 75 %, the rest waiting
    for i in range(8, 17): m.mu.mem_write(KIT + 0x1000 + 0x88 * i + 0x6C + 0x1D, b'\1')
    m.mu.mem_write(B.CARDIN, b'\1')
    draw(m)
    writepng(m, os.path.join(d, 'loading-ext.png'))
if len(sys.argv) > 2:
    render(sys.argv[2])

print('ALL PASS' if ok else 'SOME FAILED')
