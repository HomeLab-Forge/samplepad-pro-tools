"""Render the HomeLab Forge screens for the README with the emulator.

Usage: python3 render_docs.py OUT_DIR/LDSP_UPD.DAT [IMG_DIR]

Takes the image forge_patch.py wrote, runs the emulator test suite on it first
(test_forge_patch.py, imported: it must pass), then reuses the suite's harness
to set each screen state, runs the patch's own drawing code and writes the
framebuffer as 1-bit PNGs, upscaled 3x with nearest neighbour. Tile crops come
from the same renders. With Pillow installed it also steps emulated time through the main-loop hook
and writes animated GIFs (anim-*.gif). IMG_DIR defaults to docs/img next to this folder.
Rerun it after a new build to bring the pictures up to date.
"""
import contextlib, io, os, struct, sys, zlib

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
if len(sys.argv) < 2:
    sys.exit(__doc__)
OUT = sys.argv[2] if len(sys.argv) > 2 else os.path.join(HERE, '..', 'docs', 'img')
sys.argv = [os.path.join(HERE, 'test_forge_patch.py'), sys.argv[1]]
log = io.StringIO()
with contextlib.redirect_stdout(log):
    import test_forge_patch as T
if not T.ok:
    print(log.getvalue()); sys.exit('the emulator tests fail: no renders')
B = T.B
UP, DOWN, RIGHT, LEFT = T.UP, T.DOWN, T.RIGHT, T.LEFT
KIT, CELL, GY, CH, CW, KX = T.KIT, T.CELL, T.GY, T.CH, T.CW, T.KX
S = 3
os.makedirs(OUT, exist_ok=True)
written = []

# ---- output -------------------------------------------------------------------------------------------------
def png(m, name, box=(0, 0, 239, 119)):
    """The framebuffer (or the inclusive box x0, y0, x1, y1 of it) as a 1-bit PNG, ink black, scaled S times."""
    x0, y0, x1, y1 = box
    w, h = (x1 - x0 + 1) * S, (y1 - y0 + 1) * S
    raw = b''
    for y in range(y0, y1 + 1):
        bits = [0 if T.px(m, x, y) else 1 for x in range(x0, x1 + 1) for _ in range(S)]
        bits += [0] * (-len(bits) % 8)
        line = b'\0' + bytes(sum(b << (7 - k) for k, b in enumerate(bits[i:i + 8])) for i in range(0, len(bits), 8))
        raw += line * S
    def chunk(t, d): return struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d))
    path = os.path.join(OUT, name + '.png')
    with open(path, 'wb') as f:
        f.write(b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 1, 0, 0, 0, 0))
                + chunk(b'IDAT', zlib.compress(raw, 9)) + chunk(b'IEND', b''))
    written.append(path)

# tiles: inclusive boxes with their outline
def cellbox(i): x, y = CELL[i]; return (x, y, x + CW, y + CH)
KITBOX = (KX, B.KY, KX + CW, B.KY + B.KH)            # 0.12: two rows tall
TILE = {'ext1': (0, 0, CW, CH), 'ext2': (2 * CW, 0, 239, CH), 'hihat': (0, 4 * CH, 120, 119), 'kick': (120, 4 * CH, 239, 119)}

# ---- a demo kit ---------------------------------------------------------------------------------------------
# card samples named <KIT>_<CODE>_<A|B>: the grid reads the role for CODE (ROLES in forge/roles.py)
CODES = ['SST', 'CWB', 'CRE', 'RDE', 'SPL', 'RTM', 'SNR', 'HHC',     # pads 1..8
         'SNR', 'RSH', 'HHC', 'KCK', 'HHO', 'HHM', 'HHC', 'HCF', 'HHO']  # Ext1 (8 the head, 9 the rim), Ext2, Kick, hi-hat 12..16
HATS = (7, 10)                                                # pad 8 and Ext 2 in HAT mode: the pedal picks what they play
def demo(vels=(0,) * 8, groups=(0, 0, 0, 0), metro=0, bpm=96, num=15, name=b'SMDRUMS'):
    """A loaded card kit, the view on, no hit yet; the pedal on VARIABLE, at rest."""
    m = T.grid(vels=list(vels))
    T.setkit(m, num=num, name=name)
    for i, c in enumerate(CODES):
        T.named(m, i, b'SM_' + c.encode() + b'_A')
        m.mu.mem_write(KIT + 0x100 + 0x12 + 14 * i + 0xd, b'\1')
    for i in HATS: m.mu.mem_write(KIT + 0x100 + 0x12 + 14 * i + 0xA, bytes([B.HATMODE]))
    m.mu.mem_write(KIT + 8, b'\3')                            # loaded
    m.mu.mem_write(B.CARDIN, b'\1')                           # card kits on the card: both kit arrows
    m.mu.mem_write(B.VS + 8, bytes(vels)); m.mu.mem_write(B.VS + 40, bytes(groups))
    m.mu.mem_write(B.METRO, bytes([metro])); m.mu.mem_write(B.TEMPO, struct.pack('<H', bpm))
    pedal(m, 'OPN')
    return m
REST = 215                                                    # a steady rest reading, as the unit's pedal gives
def pedal(m, zone, variable=True):
    raw, st = {'OPN': (REST, 0), 'MID': (110, 1), 'CLS': (8, 2)}[zone]
    if variable:
        T.var(m)
        m.mu.mem_write(B.VS2 + 62, bytes([REST])); m.mu.mem_write(B.HHTHR, bytes(T.hthr(REST)))
    else:
        m.mu.mem_write(B.HHMODE, b'\0')
    m.mu.mem_write(B.VS + 33, bytes([raw])); m.mu.mem_write(B.PSTATE, bytes([st]))
def show(m, name, *crops):
    T.draw(m); png(m, name)
    for cname, box in crops: png(m, cname, box)

# ---- screens ------------------------------------------------------------------------------------------------
png(T.startup(), 'start')

m = demo(); show(m, 'grid-idle', ('tile-kit', KITBOX), ('tile-pad', cellbox(0)))

# a kit loading: pads 1..3 in, pad 4 on layer A at 60 % of its file, the rest waiting
m = demo(); T.loading(m, 3, 0, 6, 10)
show(m, 'loading', ('tile-kit-loading', KITBOX), ('tile-pad-loading', cellbox(3)), ('tile-pad-waiting', cellbox(4)))
m = demo(); T.loading(m, 9, 0, 5, 10)
for i in range(8, 17): m.mu.mem_write(KIT + 0x1000 + 0x88 * i + 0x6C + 0x1D, b'\1')
show(m, 'loading-ext', ('tile-ext1-loading', TILE['ext1']))
for done in (0, 2, 4, 6, 8, 10):                              # the dots, one per 20 % of the file
    m = demo(); T.loading(m, 3, 0, done, 10); T.draw(m); png(m, f'tile-pad-loading-{done * 10}', cellbox(3))

# after hits: steady hits give a tempo, a single hit 0; the bars fall back over about a second
m = demo()
for i, gap, v in ((0, 1000, 118), (2, 1250, 96), (3, 500, 70), (5, 0, 40), (6, 625, 102), (8, 1000, 90), (11, 500, 120), (12, 0, 75)):
    if gap: T.hitat(m, i, 20000 - gap, v)
    T.hitat(m, i, 20000, v)
show(m, 'hits', ('tile-pad-hit', cellbox(0)), ('tile-ext1-hit', TILE['ext1']), ('tile-kick-hit', TILE['kick']))

# 0.18: a dual-zone Ext 1 (a snare's head and rim): the title stays the head's role, the zone hit last marked, two bars
for tag, hits in (('head', ((8, 20000, 96),)), ('rim', ((8, 18000, 96), (9, 20000, 64))), ('rimshot', ((8, 20000, 110), (9, 20000 + B.EXRS, 90)))):
    m = demo()
    for i, t, v in hits: T.hitat(m, i, t, v)
    T.draw(m); png(m, f'tile-ext1-{tag}', TILE['ext1'])

# metronome on at 96 BPM (a beat = 1250 ticks, a 16th 312.5): the count each hit landed on and its surplus in ms,
# out of time (past min(TOL_MAX_MS, TOL_PCT % of a 16th): 50 ms at 96 BPM) inverted. The click is on beat 1: 2& +6, 3 -8, 4 +63
# (flashed), 1e +2, 3e -4; 0.19: the pads show the surplus alone, Kick the count too
m = demo(metro=1)
for i, dt, v in ((0, 1250 + 625 + 12, 110), (2, 2 * 1250 - 16, 90), (3, 3 * 1250 + 125, 100), (6, 312 + 4, 70), (11, 2 * 1250 + 312 - 8, 120)):
    T.metro_hit(m, i, 30000, dt, bpm=96)
    if i < 8: m.mu.mem_write(B.VS + 8 + i, bytes([v]))
show(m, 'metronome', ('tile-kit-metronome', KITBOX), ('tile-pad-late', cellbox(0)), ('tile-pad-flash', cellbox(3)))

# S+ on
m = demo(metro=1); m.mu.mem_write(B.SBON, b'\1')
show(m, 'boost', ('tile-kit-boost', KITBOX))

# 0.19: the pedal chick: on the hi-hat triggers (pad 8, Ext 2) the bar and its velocity, with the metronome pad 8's offset
for metro, name in ((0, 'chick'), (1, 'chick-metronome')):
    m = demo(metro=metro); pedal(m, 'CLS')
    if metro: T.mcall(m, t=30000)
    T.at(m, 30000 + 36); m.mu.mem_write(B.PADP, struct.pack('<I', T.PADS))
    m.run(T.ENT['chick'], regs={4: 74}); T.draw(m); png(m, name)
    if not metro: png(m, 'tile-pad-chick', cellbox(7))
# 0.19: three toms on pads 6 to 8 (the codes HTM, LTM, FTM)
m = demo()
for i, c in ((5, 'HTM'), (6, 'LTM'), (7, 'FTM')): T.named(m, i, b'SM_' + c.encode() + b'_A')
m.mu.mem_write(KIT + 0x100 + 0x12 + 14 * 7 + 0xA, b'\1'); show(m, 'grid-toms')

# N/A: card locations with no sample on either layer (pad 3, Ext1, Ext2)
m = demo(); m.mu.mem_write(KIT + 0x100 + 0x12 + 14 * 10 + 0xA, b'\1')
for i in (2, 8, 9, 10): T.nolayers(m, i)
show(m, 'na', ('tile-pad-na', cellbox(2)), ('tile-ext1-na', TILE['ext1']), ('tile-ext2-na', TILE['ext2']))

# the hi-hat pedal tile (0.19: OPEN HALF CLOSED, a bar across the tile): VARIABLE with a mark at each switch point, and SWITCH
for zone in ('OPN', 'MID', 'CLS'):
    m = demo(); pedal(m, zone); T.draw(m); png(m, f'tile-hihat-{zone.lower()}', TILE['hihat'])
    if zone == 'MID': png(m, 'pedal-variable')
for zone in ('OPN', 'CLS'):
    m = demo(); pedal(m, zone, variable=False); T.draw(m); png(m, f'tile-hihat-switch-{zone.lower()}', TILE['hihat'])

# kit arrows: where Left and Right can go
for tag, num, card in (('first', 0, 1), ('last', 19, 1), ('builtin-last', 9, 0)):
    m = demo(num=num); m.mu.mem_write(B.CARDIN, bytes([card])); T.draw(m); png(m, f'tile-kit-{tag}', KITBOX)

# ---- hotkeys: driven through the patch's key hook, then drawn ----------------------------------------------
# Left+Down: the grid on (from the stock home screen) and off again
m = demo(); m.mu.mem_write(B.VS + 4, b'\0')
T.key(m, 0, LEFT, LEFT); T.key(m, 2, DOWN, LEFT); m.mu.mem_write(B.HELD, b'\5')
assert T.VS(m, 4) == 1                                        # the grid is on: the screens above
T.loop(m, 1)                                                  # keys up: the gesture latch clears
T.key(m, 0, LEFT, LEFT); T.key(m, 2, DOWN, LEFT); m.mu.mem_write(B.HELD, b'\5')
assert T.VS(m, 4) == 0 and T.VS(m, 6) == 1                    # off: cleared, the stock home screen asked for

# Left / Right: the kit before and after (the stock switches the kit; the grid follows)
m = demo(num=15); T.draw(m); png(m, 'key-lr-before', KITBOX)
ev = T.key(m, 1, RIGHT, 5); assert ev == bytes([1, RIGHT])        # the click passes to the stock kit handler
T.setkit(m, num=16, name=b'TR808'); m.mu.mem_write(KIT + 8, b'\3'); T.draw(m); png(m, 'key-lr-after', KITBOX)

# Up+Right short: the metronome on (the stock start routine is called once both keys are up)
m = demo(metro=0, bpm=120); T.draw(m); png(m, 'key-ur-before', KITBOX)
T.key(m, 2, RIGHT, UP); m.mu.mem_write(B.HELD, b'\5'); T.loop(m, 1)
assert m.metro == ['start'], m.metro
m.mu.mem_write(B.METRO, b'\1'); T.draw(m); png(m, 'key-ur-after', KITBOX)   # what the engine's answer sets

# Up / Down with the metronome on: one click, one step
m = demo(metro=1, bpm=96); T.draw(m); png(m, 'key-up-before', KITBOX)
T.key(m, 1, UP, 5); assert T.rd(m.mu, B.TEMPO) == 97
T.draw(m); png(m, 'key-up-after', KITBOX)
# held: repeats after 400 ms, every 90 ms, every 40 ms after 18 steps
m = T.rptm(); m.mu.mem_write(B.CARDIN, b'\1'); T.draw(m); png(m, 'key-uphold-before', KITBOX)
T.hold(m, [UP], 2000); t1 = T.rd(m.mu, B.TEMPO); assert m.tempo == ['+'] * (t1 - 100)
T.draw(m); png(m, 'key-uphold-after', KITBOX)
for bpm in (B.TMIN, B.TMAX):
    m = demo(metro=1, bpm=bpm); T.draw(m); png(m, f'tile-kit-bpm-{bpm}', KITBOX)

# Up+Down (0.18): a short press steps the velocity curve, the curve's picture in the last icon slot; held 1 s, S+
m = demo(metro=1, bpm=96); T.at(m, 20000); T.keys(m); T.loop(m, 1); T.draw(m); png(m, 'key-ud-before', KITBOX)
for n in range(1, len(B.VCURVES)):
    T.keys(m, UP, DOWN); T.loop(m, 1); T.keys(m); T.loop(m, B.SBHOLD + 1)   # no assert: test_same renders older builds too
    T.draw(m); png(m, 'key-ud-after' if n == 1 else f'key-ud-{B.VCURVES[n][0].lower()}', KITBOX)
T.keys(m, UP, DOWN); T.loop(m, 1); T.keys(m); T.loop(m, B.SBHOLD + 1)       # Full -> Linear
t0 = T.tnow(m); T.keys(m, UP, DOWN); T.loop(m, 1); T.at(m, t0 + B.UDLONG); T.loop(m, 1); T.keys(m); T.loop(m, B.SBHOLD + 1)
T.draw(m); png(m, 'key-udhold-after', KITBOX)
# ...and the stock home screen's SENS field (the stock routine, run for real), view off
for on in (0, 1):
    m = T.on(T.M()); T.sample(m)
    m.mu.mem_write(B.FB, bytes(3600)); T.sensdraw(m, 16, on)
    png(m, f'key-ud-sens-{"on" if on else "off"}', (0, 86, 95, 101))

# Left+Right held 1 s: the kit lock, from the scanner's key bits: the arrows point in, a padlock; Left / Right do nothing
m = demo(num=15); T.at(m, 20000); T.keys(m); T.loop(m, 1); T.draw(m); png(m, 'key-lrlock-before', KITBOX)
T.keys(m, LEFT, RIGHT); T.loop(m, 1); T.at(m, 20000 + B.LKLONG); T.loop(m, 1); T.keys(m); T.loop(m, 1); assert T.lk(m) == 1 and T.mr(m) == 0
assert T.key(m, 1, RIGHT, 5) == bytes([1, 0xFF])               # locked: the click is swallowed
T.draw(m); png(m, 'key-lrlock-after', KITBOX)
# 0.8: Left+Right short: the pan mirror (released before 1 s), its mark at the kit cell's top left
m = demo(num=15); T.at(m, 20000); T.keys(m); T.loop(m, 1); T.draw(m); png(m, 'key-lrmirror-before', KITBOX)
T.keys(m, LEFT, RIGHT); T.loop(m, 1); T.at(m, 20300); T.keys(m); T.loop(m, 1); assert T.mr(m) == 1 and T.lk(m) == 0
T.draw(m); png(m, 'key-lrmirror-after', KITBOX)
# all three corner marks: mirror, S+, lock
m = demo(metro=1); T.setmr(m, 1); m.mu.mem_write(B.SBON, b'\1'); m.mu.mem_write(B.LOCK, bytes([3, 0, B.LKMAGIC & 0xFF, B.LKMAGIC >> 8])); T.draw(m); png(m, 'tile-kit-marks', KITBOX)
# ...and the stock home screen's kit line (the stock routine, run for real), view off: 'L' beside the card 'C'
for lock in (0, 1):
    m = T.on(T.M()); T.sample(m); T.kline(m, lock=lock)
    png(m, f'key-lrlock-home-{"after" if lock else "before"}', (0, 0, 239, 15))

# ---- 0.9 training: the starter lessons (lessons/) on an emulated card, the firmware's own parser and screens ----
LESSONS = {}
LDIR = os.path.join(HERE, '..', 'lessons')
for fn in sorted(os.listdir(LDIR)):
    if fn.upper().endswith('.TXT'):
        LESSONS[fn.split('.')[0]] = open(os.path.join(LDIR, fn), 'rb').read()
# the run pictures time their clicks at 60 BPM, so the lessons they use start there (the starter lessons start at 40)
def at60(txt): return txt.replace(b'BPM=40-', b'BPM=60-')
# for the guided pictures: the open hi-hat lesson with a kick pedal row added, so the Kick tile has notes to flash
OHH = at60(LESSONS['19OPENHH']) + b'KP : ------x- | ------x-\n'
ROCK = at60(LESSONS['12ROCK'])
KICK3 = at60(LESSONS['13KICK3A'])     # kick on 1, 3 and its and: the metronome-help pictures' groove
# the kit laid out as the lesson roles expect: 1 crash, 2 ride, 3-5 toms, 6 kick, 7 snare, 8 hi-hat
TRCODES = ['CRS', 'RID', 'TM1', 'TM2', 'FTM', 'KCK', 'SNR', 'HHC', 'CR2', 'CHN', 'TM3', 'KCK', 'HHO', 'HHO', 'HHC', 'HHC', 'HHO']
def trdemo(lessons, metro=0, bpm=96):
    """demo(), the lock state settled, the KITS/TRAIN folder on the card holding `lessons`"""
    m = demo(metro=metro, bpm=bpm); m.mu.mem_write(B.PAGE, b'\0')
    for i, c in enumerate(TRCODES): T.named(m, i, b'SM_' + c.encode() + b'_A')
    m.mu.mem_write(KIT + 0x100 + 0x12 + 14 * 10 + 0xA, b'\1')         # Ext 2 its own sample
    m.mu.mem_write(B.LS, struct.pack('<IHHBBBB', B.LMAGIC, 0, 0, 0, 0, 1, 0))
    T.at(m, 20000); T.keys(m); T.loop(m, 1)
    m.mu.mem_write(B.PADP, struct.pack('<I', T.PADS)); T.trcard(m, lessons)
    m.mu.mem_write(B.MSTATE + 3, b'\1')
    return m
def press(m, *ks):
    for k in ks: T.key(m, 1, k, 5)
m = trdemo(LESSONS); T.thold(m); press(m, DOWN, DOWN, DOWN); T.draw(m); png(m, 'train-list')
press(m, RIGHT, DOWN, DOWN); T.loop(m, 1); T.draw(m); png(m, 'train-mode')     # 0.9A: the demo plays meanwhile
m = trdemo({'19OPENHH': OHH}); T.thold(m); press(m, RIGHT, RIGHT); m.mu.mem_write(B.METRO, b'\1')
T.click(m, 100000, beat=0)
for n in (1, 2, 3): T.click(m, 100000 + 2000 * n, beat=n)   # 0.12: the beat too, for the kit tile's circles
T.at(m, 100000 + 6010); T.loop(m, 2); T.draw(m); png(m, 'train-grid'); png(m, 'tile-kit-train', KITBOX)
# 0.9A free play: hits on time, early, late and on a pad with no note there, each pad's label shows the verdict
m = trdemo({'12ROCK': ROCK}); T.thold(m); press(m, RIGHT, DOWN, DOWN, DOWN, RIGHT); m.mu.mem_write(B.METRO, b'\1')
for n in range(5): T.click(m, 100000 + 2000 * n, beat=n % 4)
b1 = 100000 + 8000
for i, dt in ((5, 6), (7, -4), (6, 2000 + 140), (7, 1000 - 130), (2, 2000 + 10), (11, 3000 + 20)):
    T.at(m, b1 + dt); T.hit(m, i, 96); T.loop(m, 1)
T.draw(m); png(m, 'train-free')
# 0.9A graduation: the lesson passed at its goal tempo: PASS in the kit cell
m = trdemo({'12ROCK': LESSONS['12ROCK']}); T.thold(m); press(m, RIGHT, DOWN, DOWN, RIGHT)
m.mu.mem_write(B.METRO, b'\1'); m.mu.mem_write(B.TEMPO, struct.pack('<H', 90)); m.mu.mem_write(B.TR + B.T_PASS, b'\1')
T.loop(m, 2); T.draw(m); png(m, 'train-grad', ); png(m, 'tile-kit-pass', KITBOX)
# 0.11 metronome help: the settings screen (the mode screen's METRONOME HELP), the drift in the kit cell after a
# lesson's bar and in free play, and GOAL for a graduation that got there in EASY
m = trdemo({'13KICK3A': KICK3}); T.sets(m, win=0, pulse=1); m.mu.mem_write(B.TEMPO, struct.pack('<H', 60))
T.thold(m); press(m, RIGHT, DOWN, DOWN, DOWN, DOWN, DOWN, RIGHT); T.loop(m, 2); T.draw(m); png(m, 'train-settings')
m = trdemo({'13KICK3A': KICK3}); T.sets(m, win=0, pulse=1); T.thold(m); press(m, RIGHT, RIGHT)
m.mu.mem_write(B.METRO, b'\1'); m.mu.mem_write(B.TEMPO, struct.pack('<H', 60))
m.mu.mem_write(B.TR + B.T_BEAT, struct.pack('<h', 5)); m.mu.mem_write(B.TR + B.T_RM, bytes([13, 13]))
T.loop(m, 2)      # 0.12: no drift in the kit tile; tile-kit-drift*.png and tile-kit-free-drift.png stay as 0.11 drew them
m.mu.mem_write(B.TR + B.T_WAIT, bytes([B.K_GRAD])); m.mu.mem_write(B.TR + B.T_PASS, b'\2'); m.mu.mem_write(B.TEMPO, struct.pack('<H', 120))
T.at(m, T.tnow(m) + B.TRRES + 10); T.loop(m, 2); T.draw(m); png(m, 'tile-kit-goal', KITBOX)
# 0.12: the kit tile's beat circles, one per beat of the stock time signature, and the count-in
for n, sig in ((3, '3-4'), (4, '4-4'), (7, '7-8'), (9, '9-16')):
    m = demo(metro=1, bpm=120); m.mu.mem_write(B.MSTATE + 3, b'\0'); m.mu.mem_write(B.MSTATE + 6, bytes([n])); m.mu.mem_write(B.MBEAT, b'\1')
    T.draw(m); png(m, f'tile-kit-sig-{sig}', KITBOX)
    if n == 4: png(m, 'grid-metronome')
m = trdemo({'13KICK3A': KICK3}); T.sets(m, win=0, pulse=1); T.thold(m); press(m, RIGHT, RIGHT)
m.mu.mem_write(B.METRO, b'\1'); m.mu.mem_write(B.TEMPO, struct.pack('<H', 120)); m.mu.mem_write(B.MSTATE + 3, b'\0'); m.mu.mem_write(B.MSTATE + 6, b'\4')
T.click(m, 100000, beat=1); T.loop(m, 2); T.draw(m); png(m, 'tile-kit-count', KITBOX)
# 0.13: the stock metronome menu (Up+Right held): its own page, then past TIME-SIG our page of the metronome help
leg = T.M.legacy
NOTE, LEVEL = 4, 80
def mmshot(name, downs, rights=0):
    m = T.mmenu()
    m.mu.mem_write(B.TEMPO, struct.pack('<H', 120)); m.mu.mem_write(T.MMS + 0x69, bytes([4, NOTE]))   # 120 BPM, 4/4
    m.mu.mem_write(0x100001E0, struct.pack('<I', 0xA0100000)); m.mu.mem_write(0xA0100000 + 0x7ED3, bytes([LEVEL]))
    for _ in range(downs): T.mmpress(m, 0x34)
    for _ in range(rights): m.run(T.mmh(m, 0x20))
    m.mu.mem_write(T.MMS + 2, b'\1'); T.mmdraw(m, 0); png(m, name)
mmshot('menu-metro-stock', 2)
mmshot('menu-metro-help', 6)
mmshot('menu-metro-window', 9, 1)
T.M.legacy = leg

# ---- animations: emulated time stepped through the main-loop hook, a frame drawn every so often ---------------
# GIFs need Pillow; without it the stills above are still written.
try:
    from PIL import Image
except ImportError:
    Image = None
    print('Pillow not installed: no animations')

def frame(m):
    """The framebuffer as a 1-bit palette image, ink black, scaled S times."""
    f = bytes(m.mu.mem_read(B.FB, 3600))
    data = bytes((f[(y >> 3) * 240 + x] >> (y & 7)) & 1 for y in range(120) for x in range(240))
    im = Image.frombytes('P', (240, 120), data)
    im.putpalette([255, 255, 255, 0, 0, 0])
    return im.resize((240 * S, 120 * S), Image.NEAREST)

def gif(name, frames):
    """frames: (image, ms) pairs; identical neighbours are merged by Pillow, each frame cropped to what changed."""
    path = os.path.join(OUT, name + '.gif')
    frames[0][0].save(path, save_all=True, append_images=[f for f, _ in frames[1:]], duration=[d for _, d in frames],
                      loop=0, optimize=False)
    written.append(path)
    return path

def run(m, t0, dur, events=(), every=80, sub=20, out=None):
    """Step time from t0 for dur ticks in sub-tick passes of the main-loop hook; events (tick, fn) fire at their
    tick; a frame is drawn every `every` ticks (2000 ticks a second)."""
    out = [] if out is None else out
    ev = sorted(events, key=lambda e: e[0]); k = 0
    m.mu.mem_write(B.HHSET, bytes([100, 20]))                # the pedal's Position Settings at their defaults
    for t in range(t0, t0 + dur, sub):
        while k < len(ev) and ev[k][0] <= t:
            ev[k][1](ev[k][0]); k += 1
        T.at(m, t); T.loop(m, 1)
        if (t - t0) % every == 0:
            m.run(0x2724C, regs={0: REST, 1: 16})            # the stock pedal routine, as the scanner runs it: at rest
            T.draw(m); out.append((frame(m), every // 2))
    return out

def hits(m, *hs):
    """(tick, input, velocity): through the patch's velocity hook, as the scanner's hit gives it."""
    return [(t, lambda tt, i=i, v=v: T.hitat(m, i, tt, v)) for t, i, v in hs]

if Image:
    anims = []
    # 1. kit loading: the loader's cursor, layer and file progress set by hand (the stock loader is not emulated);
    #    the patch draws the waiting dots, the per-pad A / B progress and the kit bar from them
    m = demo(); m.mu.mem_write(B.IRQTICK, bytes(4)); t = 10000; fr = []
    def lstep(cur, layer, done, state=4, ms=60):
        global t
        T.loading(m, cur, layer, done, 10, state=state); T.at(m, t); T.draw(m); fr.append((frame(m), ms)); t += ms * 2
    for _ in range(8): lstep(0, 0, 0, state=2, ms=100)           # opening the first file: every pad waits, dots moving
    for cur in range(17):
        for layer in ((0, 1) if cur < 8 else (0,)):
            for done in ((0, 3, 6, 9) if cur < 8 else (0, 5)): lstep(cur, layer, done)
    m.mu.mem_write(KIT + 8, b'\3'); T.at(m, t); T.draw(m); fr.append((frame(m), 2500))
    anims.append(('anim-loading', fr))

    # 2. hits: steady 120 BPM on Kick and Snare, a few others; the bars fall back over about a second
    m = demo(); m.mu.mem_write(B.IRQTICK, bytes(4)); t0 = 10000; T.at(m, t0); T.loop(m, 1)
    hs = [(t0 + 200 + 1000 * n, 11, 120) for n in range(4)] + [(t0 + 700 + 1000 * n, 2, 100 - 6 * n) for n in range(4)]
    hs += [(t0 + 200, 0, 118), (t0 + 2200, 0, 110), (t0 + 1450, 6, 70), (t0 + 3200, 5, 90), (t0 + 3450, 8, 85)]
    anims.append(('anim-hits', run(m, t0, 4200 + 2400, hits(m, *hs), every=120)))

    # 3. metronome on at 96 BPM: the stock metronome is not emulated, so its click time (VS2 + 56) and beat (MBEAT)
    #    are set by hand on each beat; hits show their count and surplus, out of time (past the limit) invert the cell
    #    for ~150 ms.
    #    Then Up held through the key scanner: the patch's repeat steps the tempo (the stock +1 routine stubbed).
    m = demo(metro=1, bpm=96); m.mu.mem_write(B.PAGE, b'\0'); m.mu.mem_write(B.IRQTICK, bytes(4))
    t0 = 20000; T.at(m, t0); T.loop(m, 1)
    clk = [(t0 + 1250 * n, lambda tt, n=n: (m.mu.mem_write(B.VS2 + 56, struct.pack('<I', tt)), m.mu.mem_write(B.MBEAT, bytes([n % 4]))))
           for n in range(8)]
    e8 = 625
    hs = [(t0 + 1 * e8 + 10, 11, 120), (t0 + 2 * e8 + 150, 2, 100), (t0 + 3 * e8 - 8, 11, 118), (t0 + 4 * e8 - 140, 0, 110),
          (t0 + 5 * e8 + 20, 3, 90), (t0 + 6 * e8 + 170, 6, 80)]
    keys = [(t0 + 4400, lambda tt: T.keys(m, UP)), (t0 + 7400, lambda tt: T.keys(m))]
    anims.append(('anim-metronome', run(m, t0, 8600, hits(m, *hs) + clk + keys)))

    # 4. hi-hat pedal on VARIABLE: the stock pedal routine 0x2724C run for real on each raw reading, the main loop
    #    samples it every fade step; a first press calibrates the travel, the second is recorded
    m = demo(); m.mu.mem_write(B.HHSET, bytes([100, 20])); m.mu.mem_write(B.IRQTICK, bytes(4)); T.at(m, 10000); T.loop(m, 1)
    jit = [214, 216, 215, 217, 215, 216]
    sweep = jit + [200, 180, 160, 140, 120, 100, 85, 70, 55, 40, 28, 16, 8, 3, 0] + [0] * 8 + \
            [5, 14, 26, 40, 56, 72, 90, 110, 130, 150, 170, 190, 205, 214] + jit * 2
    fr = []
    for k, raw in enumerate(sweep * 2):
        m.run(0x2724C, regs={0: raw, 1: 16}); T.fstep(m)
        if k >= len(sweep): T.draw(m); fr.append((frame(m), 40))
    anims.append(('anim-pedal', fr))

    # 5. kit switch: Left / Right through the patch's key hook (it passes the click on); the stock kit handler is
    #    stubbed, so the new kit is set by hand. The arrows go at the first and the last card kit.
    m = demo(num=2, name=b'ROCK'); m.mu.mem_write(B.IRQTICK, bytes(4)); fr = []
    NAMES = {0: b'ACOUSTIC', 1: b'JAZZ', 2: b'ROCK', 17: b'TR808', 18: b'TR909', 19: b'HIPHOP'}
    def kit(num, k=None):
        if k is not None: assert T.key(m, 1, k, 5) == bytes([1, k])
        T.setkit(m, num=num, name=NAMES[num])
        for i, c in enumerate(CODES):
            T.named(m, i, b'SM_' + c.encode() + b'_A'); m.mu.mem_write(KIT + 0x100 + 0x12 + 14 * i + 0xd, b'\1')
        m.mu.mem_write(KIT + 8, b'\3'); T.draw(m); fr.append((frame(m), 700))
    kit(2)
    for num, k in ((1, LEFT), (0, LEFT), (1, RIGHT), (17, None), (18, RIGHT), (19, RIGHT), (18, LEFT)): kit(num, k)
    fr[2] = (fr[2][0], 1400); fr[6] = (fr[6][0], 1400)
    anims.append(('anim-kits', fr))

    # 6. pad backlight (0.5): the pads as the unit has them (1 and 2 either side of the screen, 3-5, 6-8 below),
    #    each outline as bright as the emulated PWM lights it: the timer interrupt's hook and the stock-scan model
    #    from the tests, 32 ticks (4 periods) a frame. Hits go through the stock LED routine (0x150BC), as every
    #    stock hit path calls it. Pad 8 is in LOOP mode: on at its first hit, off at the second
    from PIL import ImageDraw
    m = T.lbm([1] * 7 + [2], t=10000); T.lbloop(m); fr = []
    BOX = {0: (0, 0), 1: (2, 0), 2: (0, 1), 3: (1, 1), 4: (2, 1), 5: (0, 2), 6: (1, 2), 7: (2, 2)}
    def lframe(lit):
        im = Image.new('RGB', (3 * 130 + 10, 3 * 90 + 10), (24, 24, 28)); d = ImageDraw.Draw(im)
        d.rectangle((140, 12, 270, 92), fill=(10, 10, 12), outline=(60, 60, 66))
        d.text((178, 46), 'screen', fill=(90, 90, 96))
        for p, (c, r) in BOX.items():
            x, y = 10 + c * 130, 10 + r * 90
            k = (lit[p] / 32) ** (1 / 2.2)                   # perceived brightness of the duty cycle
            col = tuple(int(a + (b - a) * k) for a, b in zip((34, 38, 48), (60, 140, 255)))
            d.rounded_rectangle((x + 4, y + 4, x + 120, y + 80), radius=10, fill=(44, 44, 50), outline=col, width=6)
            d.text((x + 14, y + 12), str(p + 1) + (' LOOP' if p == 7 else ''), fill=(200, 200, 205))
        return im
    ev = {240: [2], 880: [5], 960: [6], 1120: [7], 1920: [2], 2640: [0, 4], 4400: [7], 5200: [1]}   # ticks, on the 80-tick frames
    for t in range(10000, 10000 + 8400, 80):
        for p in ev.get(t - 10000, []):
            T.at(m, t)
            for _ in range(3 if p == 7 else 1): T.ledset(m, p)    # a hit lights its pad up to 3 times
        T.lbloop(m, t); fr.append((lframe(T.duty(m)), 40))
    anims.append(('anim-backlight', fr))

    # 7. 0.9 training: Left + Down held 1 s through the key scanner opens the lesson list (the starter lessons);
    #    Down moves, Right: the mode screen while the demo plays (0.9A: at the goal tempo, its notes light the pads;
    #    the sound engine is stubbed), Left back, Right again; Down, Down: graduation, Up, Up: guided; Right starts:
    #    the grid with the target mark. The metronome's clicks are set by hand (the stock metronome is not emulated)
    def trframe(m):
        """The screen and, under it, the eight pads lit at the level the patch asks the LED interrupt for"""
        sc = frame(m).convert('RGB'); W, H = sc.size
        im = Image.new('RGB', (W, H + 110), (24, 24, 28)); im.paste(sc, (0, 0)); d = ImageDraw.Draw(im)
        lv = list(m.mu.mem_read(B.LB + 16, 8))
        for p in range(8):
            x = 8 + p * (W - 8) // 8
            k = (min(lv[p], 32) / 32) ** (1 / 2.2)
            col = tuple(int(a + (b - a) * k) for a, b in zip((34, 38, 48), (60, 140, 255)))
            d.rounded_rectangle((x, H + 14, x + (W - 8) // 8 - 8, H + 96), radius=10, fill=(44, 44, 50), outline=col, width=8)
            d.text((x + 12, H + 24), str(p + 1) + ' ' + B.ROLES9[p], fill=(200, 200, 205))
        return im
    def trrun(m, t0, dur, events=(), every=80, sub=20, out=None):
        out = [] if out is None else out
        m.mu.mem_write(B.HHSET, bytes([100, 20]))
        ev = sorted(events, key=lambda e: e[0]); k = 0
        for t in range(t0, t0 + dur, sub):
            while k < len(ev) and ev[k][0] <= t:
                ev[k][1](ev[k][0]); k += 1
            T.at(m, t); T.loop(m, 1)
            if (t - t0) % every == 0:
                m.run(0x2724C, regs={0: REST, 1: 16})        # the stock pedal routine at rest, as in run()
                T.draw(m); out.append((trframe(m), every // 2))
        return out
    m = trdemo(LESSONS); m.mu.mem_write(B.IRQTICK, bytes(4)); t0 = 30000
    hold = lambda *ks: (lambda tt: T.keys(m, *ks))
    tap = lambda *ks: (lambda tt: press(m, *ks))
    ev = [(t0 + 400, hold(LEFT)), (t0 + 440, hold(LEFT, DOWN)), (t0 + 440 + B.LKLONG + 200, hold(LEFT)), (t0 + 440 + B.LKLONG + 240, hold())]
    tl = t0 + 440 + B.LKLONG + 1000
    ev += [(tl, tap(DOWN)), (tl + 500, tap(DOWN)), (tl + 1000, tap(DOWN)), (tl + 1600, tap(RIGHT)), (tl + 6400, tap(LEFT)),
           (tl + 7200, tap(RIGHT)), (tl + 8400, tap(DOWN)), (tl + 9000, tap(DOWN)), (tl + 9800, tap(UP)), (tl + 10400, tap(UP)),
           (tl + 11200, tap(RIGHT))]
    anims.append(('anim-train-menu', trrun(m, t0, tl + 12800 - t0, ev, every=100)))

    # 8. a guided bar of the open hi-hat lesson (a kick pedal row added) at 60 BPM: the next notes glow at the guide
    #    level (GUIDE_PCT) a step ahead, a hit lights its pad full and fades (the stock LED routine, as a hit calls it);
    #    the hi-hat tile flashes the state each hi-hat note needs, pad 8 pulses for the open one, the Kick tile
    #    flashes for the pedal; the kit cell shows the bar's result
    m = trdemo({'19OPENHH': OHH}); m.mu.mem_write(B.IRQTICK, bytes(4)); T.thold(m); press(m, RIGHT, RIGHT)
    m.mu.mem_write(B.METRO, b'\1')
    bt = 120000 // 60; s16 = bt // 4; t0 = 100000
    clk = [(t0 + bt * n, lambda tt, n=n: (m.mu.mem_write(B.VS2 + 56, struct.pack('<I', tt)), m.mu.mem_write(B.MBEAT, bytes([n % 4]))))
           for n in range(14)]
    b1 = t0 + 4 * bt                                   # a bar of count-in, then the lesson's first bar
    def hp(m, i, led=None):
        def f(tt):
            T.hitat(m, i, tt, 96)
            if led is not None: T.ledset(m, led)
        return f
    pat = {7: [0, 2, 4, 6, 8, 10, 12, 14], 6: [4, 12], 5: [0, 8, 10], 11: [12]}
    hs = []
    for i, steps in pat.items():
        for n, st in enumerate(steps):
            dt = (17, -23, 9, 31, -12, 4, -37, 21)[n % 8]
            hs.append((b1 + st * s16 + dt, hp(m, i, i if i < 8 else None)))
    anims.append(('anim-train-guided', trrun(m, t0 + 3 * bt, 7 * bt, clk + hs, every=100)))

    # 8b. 0.9A free play, the same bar: no guide; each hit's label shows its verdict (G in time, E early, L late,
    #     X wrong: a tom 1 hit where the lesson has none), the kit cell the bar's result
    m = trdemo({'19OPENHH': OHH}); m.mu.mem_write(B.IRQTICK, bytes(4)); T.thold(m); press(m, RIGHT, DOWN, DOWN, DOWN, RIGHT)
    m.mu.mem_write(B.METRO, b'\1')
    clk = [(t0 + bt * n, lambda tt, n=n: (m.mu.mem_write(B.VS2 + 56, struct.pack('<I', tt)), m.mu.mem_write(B.MBEAT, bytes([n % 4]))))
           for n in range(14)]
    hs = []
    for i, steps in pat.items():
        for n, st in enumerate(steps):
            dt = (17, -123, 9, 131, -12, 4, -37, 21)[n % 8]
            hs.append((b1 + st * s16 + dt, hp(m, i, i if i < 8 else None)))
    hs.append((b1 + 6 * s16 + 30, hp(m, 2, 2)))
    anims.append(('anim-train-free', trrun(m, t0 + 3 * bt, 7 * bt, clk + hs, every=100)))

    # 9. wait for me: no clock, each step waits for its pads; a wrong pad (tom 1) is counted and nothing moves
    m = trdemo({'12ROCK': ROCK}); m.mu.mem_write(B.IRQTICK, bytes(4)); T.thold(m)
    press(m, RIGHT, DOWN, RIGHT); m.mu.mem_write(B.METRO, b'\1'); t0 = 120000
    seq = [5, 7, 7, 2, 6, 7, 7, 5, 7, 7, 6, 7]          # step 0 kick + hat, 2 hat, a wrong tom 1, 4 snare + hat ...
    hs = [(t0 + 600 + 700 * n, hp(m, i, i)) for n, i in enumerate(seq)]
    anims.append(('anim-train-wait', trrun(m, t0, 700 * len(seq) + 1400, hs, every=100)))

    # 10. 0.11 metronome help: lesson 13 guided at 60 BPM, the window EASY, the pulse on: the count-in's beats big in the
    #     kit cell, every pad pulsing on the beat (brighter on 1) where nothing else lights it, one bar played a little
    #     late, then the bar's result and its drift (dragging, in ms) in the kit cell
    m = trdemo({'13KICK3A': KICK3}); m.mu.mem_write(B.IRQTICK, bytes(4)); T.sets(m, win=0, pulse=1)
    T.thold(m); press(m, RIGHT, RIGHT); m.mu.mem_write(B.METRO, b'\1')
    bt = 120000 // 60; t0 = 100000; b1 = t0 + 4 * bt
    clk = [(t0 + bt * n, lambda tt, n=n: (m.mu.mem_write(B.VS2 + 56, struct.pack('<I', tt)), m.mu.mem_write(B.MBEAT, bytes([n % 4]))))
           for n in range(11)]
    hs, late = [], (50, 36, 64, 44, 58, 40, 70, 48, 54, 62, 38, 46, 60)
    for k, (i, st) in enumerate(sorted([(7, n) for n in range(8)] + [(6, 2), (6, 6), (5, 0), (5, 4), (5, 5)], key=lambda x: x[1])):
        hs.append((b1 + st * bt // 2 + late[k], hp(m, i, i)))
    anims.append(('anim-metronome-help', trrun(m, t0 - 200, 10 * bt + 200, clk + hs, every=80)))

    for name, fr in anims:
        p = gif(name, fr)
        print(f'{name}: {len(fr)} frames, {os.path.getsize(p) // 1024} KB')

print(f'{len(written)} images from {B.PATCHNAME} in {os.path.relpath(OUT)}')
print(f'Up held 1 s: 100 -> {t1} BPM')
