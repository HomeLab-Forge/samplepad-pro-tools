"""Check that two builds look and answer the same: the screens and the 0.6 SysEx traffic.

Usage: python3 test_same.py [--train-off] OLD/LDSP_UPD.DAT NEW/LDSP_UPD.DAT

For a change that must not change behaviour (a refactor, code moved or shrunk).
It runs the emulator suite (test_forge_patch.py) on NEW first, which must pass,
then, with each build in turn loaded into the same harness:

- every picture and animation render_docs.py makes (the play view in all the
  states the README shows, the start-up screen, loading, hits, the metronome,
  S+, the lock and mirror marks, the pedal, the training screens and runs),
  compared byte for byte;
- a SysEx session over USB and the 5-pin input: every command of the 0.6
  protocol with good and bad arguments, events, the hit stream and metrics
  after hits, the training commands; every reply, event and hit message
  compared, and the 0.5 to 0.9 state in the peripheral SRAM after it.

With --train-off (0.9A) only what training off shows is compared, for a
change to training alone: the pictures but the training ones and the start-up
banner (reported apart), the session without its training commands and the
version reply, and the
peripheral SRAM up to the training state, the random play view states.

The log channel (tags other than r, e, h) is left out: a cleanup may drop
debug messages. The entry points are read from each build's hook sites, so the
two builds need not have their code at the same addresses.
"""
import contextlib, io, os, runpy, struct, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
TRAIN = '--train-off' not in sys.argv
args = [a for a in sys.argv[1:] if a != '--train-off']
if len(args) != 2:
    sys.exit(__doc__)
OLD, NEW = args
sys.argv = [os.path.join(HERE, 'test_forge_patch.py'), NEW]
log = io.StringIO()
with contextlib.redirect_stdout(log):
    import test_forge_patch as T
if not T.ok:
    print(log.getvalue()); sys.exit('the emulator tests fail on NEW')
import capstone, sppack
B = T.B

def entries(app):
    """Each entry's address in this build: the target of the bl / b.w at one of its hook sites."""
    md = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_THUMB)
    got = {}
    for site, ent in [(s, e) for s, _, e in B.HOOKS] + [(s, e) for s, _, e in B.JUMPS] + list(B.PANSITES):
        i = next(md.disasm(app[site - B.BASE:site - B.BASE + 4], site))
        assert i.mnemonic in ('bl', 'b.w'), (hex(site), i.mnemonic)
        t = int(i.op_str.lstrip('#'), 0)
        assert got.setdefault(ent, t) == t, ent
    return got

def load(path):
    app = sppack.split(open(path, 'rb').read())[1]
    T.app = app
    ent = entries(app)
    T.ENT.clear(); T.ENT.update(ent)
    return app

# ---- the SysEx session --------------------------------------------------------------------------------------
def session():
    """Every command, good and bad, on a fresh unit; -> the messages (r, e, h) in order and the peripheral SRAM."""
    out = []
    def take(m):
        out.extend(tuple(x) for x in T.replies(m))
    hello = [(B.C_HELLO,)] if TRAIN else []       # --train-off: the version reply (and the banner) are the build's own
    m = T.mxm()                                   # the 5-pin port first: replies into the stock out queue
    for d in hello + [(B.C_STATE,), (0x14, B.QUERY), (0x7E,), (0x03, 1, 16)]:
        T.cmd(m, *d, src='din')
    q = bytes(m.mu.mem_read(B.DINOUT, 1024))
    m = T.mxm()
    T.setkit(m, num=15, name=b'SMDRUMS')
    m.mu.mem_write(T.KIT + 8, b'\3')
    m.mu.mem_write(B.TEMPO, struct.pack('<H', 96))
    def c(*data):
        out.extend(tuple(x) for x in T.cmd(m, *data))
    Q = B.QUERY
    for d in hello + [(B.C_STATE,), (0x03, 1, 16), (0x03, 11, 4), (0x03, 0, 1), (0x03, 1, 0), (0x03, 99, 1),
              (0x14, Q), (0x14, 1), (0x14, 0), (0x14, 5), (0x20, Q), (0x20, 1), (0x20, 0), (0x20, 2),
              (0x21,), (0x21, 0, 120), (0x21, 1, 0x30), (0x21, 0, 10), (0x22, 1), (0x22, 0), (0x22, 3),
              (0x24, Q), (0x24, 1), (0x24, 0), (0x30, Q), (0x30, 1), (0x30, 0), (0x31, Q), (0x31, 1), (0x31, 0),
              (B.C_MIRROR, Q), (B.C_MIRROR, 1), (B.C_MIRROR, 1), (B.C_MIRROR, 0), (B.C_MIRROR, 9),
              (0x52, Q), (0x52, 1), (0x53, Q), (0x53, 0), (0x53, 1), (B.C_STATE,)]:
        c(*d)
    for loc in range(0, 19):
        c(B.C_GETPAD, loc)
    for f, v in [(1, 66), (1, 70), (2, 5), (2, 9), (3, 7), (4, 60), (4, 68), (5, 3), (6, 40), (7, 2), (8, 4),
                 (9, 10), (10, 100), (11, 20), (12, 110), (13, 1), (0, 1)]:
        c(B.C_SETPAD, 3, f, v)
        c(B.C_SETPAD, 12, f, v)
    c(B.C_SETPAD, 99, 1, 64)
    m.mu.mem_write(0x10009E00, b'\2'); m.mu.mem_write(B.MSOUNDP, struct.pack('<I', 0x10009E00))
    m.mu.mem_write(0x10009F00, struct.pack('<I', 0x10009F40) * 8); m.mu.mem_write(B.MTEMPOFN, struct.pack('<I', 0x10009F00))
    T.stubs(m, (0x10009F40,)); m.mu.mem_write(0x10009F00 + 0x14, struct.pack('<I', 0x10009F41)); m.mu.mem_write(0x10009F40, b'\x70\x47')
    c(B.C_GETGLOB)
    for i, v in [(1, 3), (2, 140), (3, 7), (4, 3), (5, 8), (5, 5), (6, 2), (7, 4), (8, 1), (9, 90), (10, 30),
                 (10, 120), (11, 16), (12, 3), (13, 1), (14, 0), (15, 2), (16, 5), (17, 1), (18, 0), (1, 9)]:
        c(B.C_SETGLOB, i, v >> 7, v & 0x7F)
    c(B.C_GETGLOB)
    c(0x44, 1); c(0x44, 0); c(0x44, 2)
    c(0x23)
    m.mu.mem_write(B.PAGE, b'\0')
    for name in (b'SMDRUMS', b'smdrums', b'NOPE', b'TR808', b''):
        c(0x11, *name)
    for d in [(0x10, 3), (0x10, 0), (0x10, 99), (0x12,), (0x13,), (B.C_STATE,)]:
        c(*d)
    m.mu.mem_write(T.KIT + 8, b'\3'); m.mu.mem_write(B.KREQ, bytes(3))
    # hits with the stream on, then the metronome on, then metrics
    c(0x52, 1)
    for k, (i, v) in enumerate([(0, 100), (2, 60), (5, 127), (11, 90), (13, 40), (8, 70)]):
        T.hitat(m, i, 20000 + 500 * k, v); T.loop(m, 2)
    take(m)
    m.mu.mem_write(B.METRO, b'\1')
    T.mcall(m, flag13=1, t=30000); T.loop(m, 1)
    for k, i in enumerate((0, 2, 5)):
        T.hitat(m, i, 30000 + 313 * k + 7 * k, 90); T.loop(m, 2)
    take(m)
    c(0x50); c(0x51); c(0x50)
    # odd framing
    for raw in ([0xF0, 0x7D, 0x43, 0xF7], [0xF0, 0x7D, 0x43, B.C_HELLO] + [1] * 70 + [0xF7], [0xF0, 0x7D, 0x43, 0x7E, 0xF7],
                [0xF0, 0x7D, 0xF8, 0x43, B.C_HELLO if TRAIN else B.C_STATE, 0xF7]):
        T.usb(m, raw); take(m)
    # training: the list with no card, start, state, stop
    if TRAIN:
        c(B.C_TLIST); c(B.C_TSTART, 1); c(B.C_TSTATE); c(B.C_TSTOP); c(B.C_TSTATE)
    c(B.C_STATE)
    sram = bytes(m.mu.mem_read(B.LB, (B.TR + B.TRSIZE if TRAIN else B.TR) - B.LB))
    return out, q, sram

def train_session():
    """The training commands with lessons on the card: list, start guided and wait, state while it runs, stop."""
    out = []
    les = dict(T.LESSONS)
    for f in sorted(os.listdir(os.path.join(HERE, '..', 'lessons')))[:6]:
        if f.upper().endswith('.TXT'):
            les[f[:-4].upper()[:8]] = open(os.path.join(HERE, '..', 'lessons', f), 'rb').read()
    m = T.mxm(); m.mu.mem_write(B.PADP, struct.pack('<I', T.PADS)); T.trcard(m, les)
    for d in [(B.C_TLIST,), (B.C_TSTART, 1), (B.C_TSTATE,), (B.C_TSTART, 2), (B.C_TSTATE,), (B.C_TSTART, 3),
              (B.C_TSTOP,), (B.C_TSTART, 1, 1), (B.C_TSTATE,), (B.C_STATE,), (B.C_TSTOP,)]:
        out.extend(tuple(x) for x in T.cmd(m, *d))
    return out, bytes(m.mu.mem_read(B.TR, B.TRSIZE))

# ---- random grid states --------------------------------------------------------------------------------------
def sweep(n=160):
    """The play view in random states: hits and their flags (flashed cells, so the borders between them), velocities
    and strip bars, kit or none, loading or loaded, metronome, S+, lock, mirror, the pedal. -> the framebuffers"""
    import random
    g = random.Random(9)
    out = []
    for k in range(n):
        m = T.grid(vels=[g.randrange(128) for _ in range(8)])
        if g.random() < 0.8:
            T.setkit(m, num=g.choice((1, 2, 10, 11, 15, 99)), name=g.choice((b'SMDRUMS', b'TR808', b'A')), card=g.randrange(2))
            m.mu.mem_write(T.KIT + 8, bytes([g.choice((2, 3, 3, 3))]))
        m.mu.mem_write(B.CARDIN, bytes([g.randrange(2)]))
        m.mu.mem_write(B.VS2 + 22, bytes(g.randrange(256) for _ in range(22)))
        m.mu.mem_write(B.VS2 + 44, bytes(g.choice((0, 1, 2, 3, 5, 7, 9, 0x4B)) for _ in range(11)))
        m.mu.mem_write(B.VS + 40, bytes(g.randrange(128) for _ in range(4)))
        m.mu.mem_write(B.METRO, bytes([g.randrange(2)])); m.mu.mem_write(B.TEMPO, struct.pack('<H', g.randrange(30, 281)))
        m.mu.mem_write(B.SBON, bytes([g.randrange(2)]))
        if g.random() < 0.3: m.mu.mem_write(B.LOCK, bytes([1, 0]) + struct.pack('<H', B.LKMAGIC))
        if g.random() < 0.3: m.mu.mem_write(B.PM, struct.pack('<IBB', B.PMMAGIC, 1, 0))
        m.mu.mem_write(B.PEDAL, bytes([g.randrange(256)])); m.mu.mem_write(B.PSTATE, bytes([g.randrange(3)]))
        m.mu.mem_write(B.VS + 7, b'\1')
        T.draw(m)
        out.append(T.fb(m))
    return out

def trlist():
    """0.10B: the training list's bottom line with each error code (1..9, a line or none) and the list with no
    lessons, which no picture shows. -> the framebuffers"""
    out = []
    lessons = {'A1': T.GOOD, 'A2': b'SN: x-', 'A3': T.GOOD.replace(b'Rock Beat 1', b'Third')}
    for err in range(10):
        for line in (0, 7, 300):
            m = T.trm(lessons); T.thold(m)
            T.key(m, 1, T.DOWN, 5)
            m.mu.mem_write(B.TR + B.T_ERR, bytes([err])); m.mu.mem_write(B.TR + B.T_ELINE, struct.pack('<H', line))
            T.draw(m); out.append(T.fb(m))
    m = T.trm({}); T.thold(m); T.draw(m); out.append(T.fb(m))
    return out

# ---- the pictures -------------------------------------------------------------------------------------------
def pictures(path, out):
    argv = sys.argv
    sys.argv = [os.path.join(HERE, 'render_docs.py'), path, out]
    with contextlib.redirect_stdout(io.StringIO()):
        runpy.run_path(os.path.join(HERE, 'render_docs.py'), run_name='__main__')
    sys.argv = argv
    return {n: open(os.path.join(out, n), 'rb').read() for n in sorted(os.listdir(out))}

ok = True
def check(label, got, want):
    global ok
    good = got == want
    ok &= good
    print(('PASS ' if good else 'FAIL ') + label)

res = {}
with tempfile.TemporaryDirectory() as tmp:
    for name, path in (('old', OLD), ('new', NEW)):
        load(path)
        res[name] = (pictures(path, os.path.join(tmp, name)), session(), train_session() if TRAIN else None, sweep(),
                     trlist() if TRAIN else None)
    load(NEW)
(po, so, to, wo, lo), (pn, sn, tn, wn, ln) = res['old'], res['new']
check(f'{len(pn)} pictures and animations, the same names', sorted(pn), sorted(po))
if not TRAIN:
    skip = [n for n in pn if 'train' in n or n.startswith('start.') or n == 'tile-kit-pass.png']
    print(f'(--train-off: {len(skip)} pictures not compared: {", ".join(sorted(skip))}; '
          f'the start-up banner {"differs" if po.get("start.png") != pn.get("start.png") else "the same"})')
    pn = {n: v for n, v in pn.items() if n not in skip}
diff = [n for n in pn if po.get(n) != pn[n]]
check(f'every picture byte for byte the same{": " + ", ".join(diff) if diff else ""}', diff, [])
def kinds(ms): return ', '.join(f'{sum(1 for x in ms if x[0] == ord(k))} {n}' for k, n in (('r', 'replies'), ('e', 'events'), ('h', 'hits')))
check(f'{len(wn)} random play view states ({len(set(wn))} different screens), the same framebuffer', [k for k in range(len(wn)) if wn[k] != wo[k]], [])
check(f'SysEx session: {kinds(sn[0])} ({sum(1 for x in sn[0] if x[0] == ord("r") and x[2] == 0)} OK), the same bytes', sn[0], so[0])
check('SysEx session: the 5-pin out queue the same', sn[1], so[1])
check('SysEx session: the peripheral SRAM state (0.5 to 0.9) the same', sn[2], so[2])
if TRAIN:
    check(f'training session: {len(tn[0])} messages the same', tn[0], to[0])
    check('training session: the training state the same', tn[1], to[1])
    check(f'training list: {len(ln)} screens (each error code, no lessons; {len(set(ln))} different), the same framebuffer',
          [k for k in range(len(ln)) if ln[k] != lo[k]], [])
print('ALL PASS' if ok else 'SOME FAILED')
sys.exit(0 if ok else 1)
