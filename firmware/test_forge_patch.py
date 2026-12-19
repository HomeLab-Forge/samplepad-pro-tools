"""Emulate firmware 0.1A's new code (capture + sortkits) with unicorn."""
import os, struct, sys
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE
from unicorn.arm_const import *
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sppack

# argv[1]: the LDSP_UPD.DAT forge_patch.py wrote
app = sppack.split(open(sys.argv[1], 'rb').read())[1]
BASE, CAPTURE, SORT = 0xA000, 0x38F00, 0x38FA6
BUF, CAP = 0xA00D1300, 0xA00D3500
DIRCTX, D = 0x10005DEC, 0x10008000
READ, STOP = 0x1E8B0, 0x9000
KITS = ['BIGRUSTY', 'DRSKIT', 'MULDJORD', 'NAKED', 'SALAMNDR', 'SMDRUMS', 'TR808', 'UNRULY', 'USER_001', 'VIRTUOSO']
SLOTS = [37, 3, 12, 0, 20, 7, 41, 5, 9, 15]   # scattered entry indices, alphabetical chain

def E(i): return D + 0x158 + 44 * i

def machine(order_text=None, read_rc=0, magic=True, size=None):
    mu = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
    mu.mem_map(0, 0x40000); mu.mem_write(BASE, app)
    mu.mem_map(0x10000000, 0x10000)
    mu.mem_map(0xA0000000, 0x200000)
    mu.mem_write(DIRCTX + 0x218, struct.pack('<I', D))
    for k, (name, idx) in enumerate(zip(KITS, SLOTS)):
        e = E(idx)
        mu.mem_write(e + 0xd, name.encode().ljust(12, b'\0'))
        mu.mem_write(e + 0x1a, b'\x02')
        prev = SLOTS[k - 1] if k else 0xffff
        nxt = SLOTS[k + 1] if k + 1 < len(SLOTS) else 0xffff
        mu.mem_write(e + 0x28, struct.pack('<HH', prev, nxt))
    mu.mem_write(D + 0x108, struct.pack('<H', len(KITS)))
    mu.mem_write(D + 0x10e, struct.pack('<H', SLOTS[0]))
    mu.mem_write(D + 0x114, struct.pack('<H', SLOTS[-1]))
    text = (order_text or '').encode()
    if magic:
        mu.mem_write(CAP, struct.pack('<III', 0x5244524F, 0x1234, len(text) if size is None else size))
    calls = []
    def hook(uc, addr, sz, _):
        if addr == READ:
            r0, r1, r2, r3 = (uc.reg_read(r) for r in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3))
            sp = uc.reg_read(UC_ARM_REG_SP)
            calls.append((r0, r1, r2, r3, struct.unpack('<I', uc.mem_read(sp, 4))[0]))
            uc.mem_write(r2, text[:r3].ljust(r3, b'\xee'))   # junk after the file, as a real sector read
            uc.reg_write(UC_ARM_REG_R0, read_rc)
            uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
    mu.hook_add(UC_HOOK_CODE, hook, begin=READ, end=READ)
    mu.reg_write(UC_ARM_REG_SP, 0x1000F000)
    return mu, calls

def run(mu, fn):
    mu.reg_write(UC_ARM_REG_LR, STOP | 1)
    mu.emu_start(fn | 1, STOP, count=5_000_000)

def chain(mu):
    rd = lambda a, f='<H': struct.unpack(f, mu.mem_read(a, struct.calcsize(f)))[0]
    head, tail = rd(D + 0x10e), rd(D + 0x114)
    names, i, prev, seen = [], head, 0xffff, 0
    while i != 0xffff:
        assert rd(E(i) + 0x28) == prev, 'prev link broken'
        names.append(bytes(mu.mem_read(E(i) + 0xd, 12)).split(b'\0')[0].decode())
        prev, i, seen = i, rd(E(i) + 0x2a), seen + 1
        assert seen <= 20, 'loop'
    assert prev == tail, 'tail wrong'
    return names

ORDER = 'SALAMNDR=1\nSMDRUMS=2\nBIGRUSTY=3\nDRSKIT=3\nMULDJORD=3\nNAKED=3\nTR808=3\nUNRULY=3\nVIRTUOSO=3\n'
WANT = ['SALAMNDR', 'SMDRUMS', 'BIGRUSTY', 'DRSKIT', 'MULDJORD', 'NAKED', 'TR808', 'UNRULY', 'VIRTUOSO', 'USER_001']
ok = True
def check(label, got, want):
    global ok
    good = got == want
    ok &= good
    print(('PASS ' if good else 'FAIL ') + label + ('' if good else f'\n   got  {got}\n   want {want}'))

# 1. the user's file
mu, calls = machine(ORDER); run(mu, SORT)
check('user ORDER.TXT', chain(mu), WANT)
check('read call args (cluster, offset, len, size)', [(c[0], c[1], c[3], c[4]) for c in calls], [(0x1234, 0, 512, len(ORDER))])
check('capture record cleared after use', struct.unpack('<I', mu.mem_read(CAP, 4))[0], 0)
# 2. no ORDER.TXT seen
mu, calls = machine(ORDER, magic=False); run(mu, SORT)
check('no file: order unchanged, no read', (chain(mu), calls), (KITS, []))
# 3. read error
mu, _ = machine(ORDER, read_rc=1); run(mu, SORT)
check('read error: order unchanged', chain(mu), KITS)
# 4. empty file
mu, calls = machine('', size=0); run(mu, SORT)
check('empty file: order unchanged, no read', (chain(mu), calls), (KITS, []))
# 5. messy file: CRLF, lower case, spaces, bad values, unknown names, no final newline
messy = 'garbage line\r\n  tr808 = 1\r\nnaked=0\r\nUNRULY=255\r\nDRSKIT=1000\r\nSM=1\r\nSMDRUMSX=1\r\nvirtuoso=2\r\nbigrusty=abc\r\nSALAMNDR=2'
mu, _ = machine(messy); run(mu, SORT)
check('messy file', chain(mu), ['TR808', 'SALAMNDR', 'VIRTUOSO', 'BIGRUSTY', 'DRSKIT', 'MULDJORD', 'NAKED', 'SMDRUMS', 'UNRULY', 'USER_001'])
# 6. a file bigger than 512 bytes: only the first 511 bytes count
big = 'SMDRUMS=1\n' + '#' * 600 + '\nSALAMNDR=1\n'
mu, _ = machine(big); run(mu, SORT)
check('long file: only first 511 bytes read', chain(mu)[:2], ['SMDRUMS', 'BIGRUSTY'])
# 7. broken chain (count says 11): bail out untouched
mu, _ = machine(ORDER); mu.mem_write(D + 0x108, struct.pack('<H', 11)); run(mu, SORT)
check('count mismatch: order unchanged', chain(mu), KITS)

# capture hook
def cap_run(name, r5):
    mu, _ = machine(magic=False)
    de = 0x10009000
    ent = name.ljust(11).encode()[:11] + b'\x20' + bytes(20)
    ent = bytearray(ent); struct.pack_into('<H', ent, 0x14, 0x0001); struct.pack_into('<H', ent, 0x1a, 0x2345); struct.pack_into('<I', ent, 0x1c, 99)
    mu.mem_write(de, bytes(ent))
    mu.reg_write(UC_ARM_REG_R4, de); mu.reg_write(UC_ARM_REG_R5, r5)
    mu.reg_write(UC_ARM_REG_LR, 0x22CFB)
    ends = []
    mu.hook_add(UC_HOOK_CODE, lambda uc, a, s, _: (ends.append(a), uc.emu_stop()), begin=0x22CFA, end=0x22CFA)
    mu.hook_add(UC_HOOK_CODE, lambda uc, a, s, _: (ends.append(a), uc.emu_stop()), begin=0x22D1C, end=0x22D1C)
    mu.emu_start(CAPTURE | 1, 0x3FFFF, count=10000)
    return ends[0] if ends else None, struct.unpack('<III', mu.mem_read(CAP, 12)), mu.reg_read(UC_ARM_REG_R4), mu.reg_read(UC_ARM_REG_R5)
check('capture: known type continues at 0x22cfa', cap_run('SMDRUMS KIT', 2)[0], 0x22CFA)
r = cap_run('ORDER   TXT', 3)
check('capture: ORDER.TXT recorded, skip to 0x22d1c, r4/r5 kept', (r[0], r[1], r[2], r[3]), (0x22D1C, (0x5244524F, 0x12345, 99), 0x10009000, 3))
r = cap_run('README  TXT', 3)
check('capture: other skipped file ignored', (r[0], r[1][0]), (0x22D1C, 0))
print('ALL PASS' if ok else 'SOME FAILED')

# post wrapper: clears CAP, calls the KITS scan (stub records ORDER.TXT), sorts, keeps r0
def post_run(stale_magic, scan_finds):
    mu, calls = machine(ORDER, magic=stale_magic)
    seen = {}
    def scan(uc, addr, sz, _):
        seen['cap_at_call'] = struct.unpack('<I', uc.mem_read(CAP, 4))[0]
        if scan_finds:
            uc.mem_write(CAP, struct.pack('<III', 0x5244524F, 0x1234, len(ORDER)))
        uc.reg_write(UC_ARM_REG_R0, 0x77)
        uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
    mu.hook_add(UC_HOOK_CODE, scan, begin=0x1EE58, end=0x1EE58)
    mu.reg_write(UC_ARM_REG_R4, 0xABCD)
    run(mu, 0x38F44)
    return seen['cap_at_call'], chain(mu), mu.reg_read(UC_ARM_REG_R0), mu.reg_read(UC_ARM_REG_R4)
check('post: KITS rescan finds ORDER.TXT -> sorted, r0 and r4 kept', post_run(False, True), (0, WANT, 0x77, 0xABCD))
check('post: no record anywhere -> unchanged', post_run(False, False), (0, KITS, 0x77, 0xABCD))
check('post: record from the mount scan is kept and used', post_run(True, False), (0x5244524F, WANT, 0x77, 0xABCD))
print('ALL PASS' if ok else 'SOME FAILED')

# diagnostic marker (0.1C): no ORDER.TXT -> head name starts with '0'; read error -> '2'; success -> sorted, no mark
mu, _ = machine(ORDER, magic=False)
mu.hook_add(UC_HOOK_CODE, lambda uc, a, s, _: (uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))), begin=0x1EE58, end=0x1EE58)
run(mu, 0x38F44); check('marker: no ORDER.TXT -> 0IGRUSTY', chain(mu)[0], '0IGRUSTY')
mu, _ = machine(ORDER, read_rc=1)
mu.hook_add(UC_HOOK_CODE, lambda uc, a, s, _: (uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))), begin=0x1EE58, end=0x1EE58)
run(mu, 0x38F44); check('marker: read error -> 2IGRUSTY', chain(mu)[0], '2IGRUSTY')
mu, _ = machine(ORDER)
mu.hook_add(UC_HOOK_CODE, lambda uc, a, s, _: (uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))), begin=0x1EE58, end=0x1EE58)
run(mu, 0x38F44); run(mu, 0x38F44); check('marker: success, second post keeps it clean', chain(mu), WANT)
print('ALL PASS' if ok else 'SOME FAILED')
