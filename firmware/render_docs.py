"""Render the HomeLab Forge screens for docs/screens.md with the emulator.

Usage: python3 render_docs.py OUT_DIR/LDSP_UPD.DAT [IMG_DIR]

Takes the image forge_patch.py wrote, runs the emulator test suite on it first
(test_forge_patch.py, imported: it must pass), then reuses the suite's harness
to set each screen state, runs the patch's own drawing code and writes the
framebuffer as 1-bit PNGs, upscaled 3x with nearest neighbour. Tile crops come
from the same renders. IMG_DIR defaults to docs/img next to this folder.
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
KITBOX = (KX, GY, KX + CW, GY + CH)
TILE = {'ext1': (0, 0, 120, GY), 'ext2': (120, 0, 239, GY), 'hihat': (0, GY + 3 * CH, 120, 119), 'kick': (120, GY + 3 * CH, 239, 119)}

# ---- a demo kit ---------------------------------------------------------------------------------------------
# card samples named <KIT>_<CODE>_<A|B>: the grid reads the role for CODE (ROLES in forge_patch.py)
CODES = ['CRS', 'RID', 'SNR', 'RTM', 'FTM', 'CLP', 'CWB', 'SPL',     # pads 1..8
         'CR2', 'CHN', 'TM3', 'KCK', 'HHO', 'HHO', 'HHC', 'HHC', 'HHO']  # Ext1 (8, 9), Ext2, Kick, hi-hat 12..16
def demo(vels=(0,) * 8, groups=(0, 0, 0, 0), metro=0, bpm=96, num=15, name=b'SMDRUMS'):
    """A loaded card kit, the view on, no hit yet; the pedal on VARIABLE, at rest."""
    m = T.grid(vels=list(vels))
    T.setkit(m, num=num, name=name)
    for i, c in enumerate(CODES):
        T.named(m, i, b'SM_' + c.encode() + b'_A')
        m.mu.mem_write(KIT + 0x100 + 0x12 + 14 * i + 0xd, b'\1')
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

# metronome on at 96 BPM (an 8th = 625 ticks): offsets in ms from the nearest 8th, out of time (past 30 ms) inverted
m = demo(metro=1)
for i, dt, v in ((0, 3 * 625 + 20, 110), (2, 2 * 625 - 16, 90), (3, 4 * 625 + 80, 100), (6, 625 + 4, 70), (11, 625 - 8, 120)):
    T.metro_hit(m, i, 30000, dt, bpm=96)
    if i < 8: m.mu.mem_write(B.VS + 8 + i, bytes([v]))
show(m, 'metronome', ('tile-kit-metronome', KITBOX), ('tile-pad-late', cellbox(0)), ('tile-pad-flash', cellbox(3)))

# S+ on
m = demo(metro=1); m.mu.mem_write(B.SBON, b'\1')
show(m, 'boost', ('tile-kit-boost', KITBOX))

# N/A: card locations with no sample on either layer (pad 3, Ext1, Ext2)
m = demo()
for i in (2, 8, 9, 10): T.nolayers(m, i)
show(m, 'na', ('tile-pad-na', cellbox(2)), ('tile-ext1-na', TILE['ext1']), ('tile-ext2-na', TILE['ext2']))

# the hi-hat pedal tile: VARIABLE (OPN MID CLS, a proportional bar, ticks at the switch points) and SWITCH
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

# Up+Down: the sensitivity boost, from the scanner's key bits
m = demo(metro=1, bpm=96); T.draw(m); png(m, 'key-ud-before', KITBOX)
T.keys(m, UP, DOWN); T.loop(m, 1); T.keys(m); assert T.sbon(m) == 1
T.draw(m); png(m, 'key-ud-after', KITBOX)
# ...and the stock home screen's SENS field (the stock routine, run for real), view off
for on in (0, 1):
    m = T.on(T.M()); T.sample(m)
    m.mu.mem_write(B.FB, bytes(3600)); T.sensdraw(m, 16, on)
    png(m, f'key-ud-sens-{"on" if on else "off"}', (0, 86, 95, 101))

print(f'{len(written)} images from {B.PATCHNAME} in {os.path.relpath(OUT)}')
print(f'Up held 1 s: 100 -> {t1} BPM')
