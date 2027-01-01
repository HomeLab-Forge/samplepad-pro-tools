"""Tests for spaddrive.py: a fake unit, a fake computer and a folder as the card. No MIDI port, disk or program is used.

    python3 firmware/test_spaddrive.py
"""
import json, os, shutil, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import spadctl as C, spaddrive as D

fails = 0
def check(name, got, want):
    global fails
    ok = got == want
    fails += not ok
    print(('PASS ' if ok else 'FAIL ') + name)
    if not ok:
        print('   got ', got); print('   want', want)


class World(D.Host):
    """The unit, its card and the computer, on one clock. rate: KB/s the card takes, counted at each fsync, a
    short piece as a whole one."""
    def __init__(s, td, rate=200, **how):
        s.t, s.rate, s.how, s.card, s.log, s.on, s.end, s.mounted, s.token = 0.0, rate, how, os.path.join(td, 'card'), [], False, 0, False, None
        s.kit, s.why, s.secs = 'SMDRUMS', 0, None
        os.makedirs(os.path.join(s.card, 'KITS'), exist_ok=True)
        s.fsync = os.fsync
    # the computer
    def now(s): return s.t
    def sync(s): s.log.append('sync')
    def sleep(s, d):
        s.t += d
        if s.on and s.t > s.end: s.leave(3)
    def leave(s, why):
        s.on, s.why, s.kit = False, why, 'Acoustic'
        if s.mounted: s.log.append('GONE WHILE MOUNTED')
        s.mounted = False
    def run(s, *c, timeout=60):
        if c[0] == 'lsblk':
            part = {'path': '/dev/sdx1', 'type': 'part', 'vendor': None, 'model': None, 'fstype': 'vfat', 'mountpoint': s.card if s.mounted else None}
            other = {'path': '/dev/sda', 'type': 'disk', 'vendor': 'ATA', 'model': 'Alesis', 'fstype': None, 'mountpoint': None, 'children': [dict(part, path='/dev/sda1')]}
            d = {'path': '/dev/sdx', 'type': 'disk', 'vendor': 'Alesis  ', 'model': 'SamplePad Pro', 'fstype': None, 'mountpoint': None, 'children': [part]}
            return 0, json.dumps({'blockdevices': [other] + [d] * (s.on and not s.how.get('nodisk'))}), ''
        s.log.append(' '.join(x for x in c if not x.startswith('--')) if c[0] != 'gdbus' else 'gdbus')
        if c[0] == 'udisksctl' and c[1] == 'mount':
            s.mounted = True; s.t += 2
            if s.how.get('rot') and s.log.count('udisksctl mount -b /dev/sdx1') == 2: s.how['rot'](s.card)
            return 0, 'Mounted /dev/sdx1 at %s\n' % s.card, ''
        if c[0] == 'udisksctl' and c[1] == 'unmount':
            if s.how.get('busy'): return 1, '', 'target is busy'
            s.mounted = False; return 0, '', ''
        if c[0] == 'eject':
            if s.how.get('noeject'): return 127, '', 'eject is not installed'
            s.leave(1); return 1, '', 'eject: unable to eject'
        return 1, '', 'not allowed'
    def unit(s):
        if s.on and s.t > s.start + 60: s.leave(2)          # nothing read or written any more
        return None if s.on else C.Unit(s)
    # the unit: a transport
    def transact(s, msg, cmd=None, n=1, wait=1.0):
        d = list(msg[4:-1]); s.t += 0.2; st, out = 0, []
        if s.on: return []
        if cmd == 'state': out = [1, 1, 0, 0, 0, 0, 0, 96, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 0, 0, 0, 0, 0, 0, 0] + list(s.kit.encode().ljust(12, b'\0')) + [0] * 12
        elif cmd == 'kitname': s.kit = bytes(d).decode(); s.log.append('kit ' + s.kit); out = [15]
        elif cmd == 'drive' and not d: out = [s.why]
        elif cmd == 'drive' and len(d) == 2: s.token = 777; s.secs = d[0] << 7 | d[1]; out = [*C.u14(777), *d]
        elif cmd == 'drive' and (s.how.get('refuse') or d != [*C.u14(s.secs), *C.u14(s.token)]): st = 5
        elif cmd == 'drive': s.on, s.start, s.end, out = True, s.t, s.t + s.secs, [0, 0, *d[:2]]; s.log.append('on %d' % s.secs)
        return [[0xF0, 0x7D, 0x53, 1, ord('r'), C.CMD[cmd], st, *out, 0xF7]]


def drive(w, *words, **kw):
    """-> the lines printed, the error"""
    out = []
    def fsync(fd):
        w.fsync(fd); w.t += D.PIECE / 1024 / w.rate
        if w.on and w.t > w.end: w.leave(3)
    real, os.fsync = os.fsync, fsync
    try:
        D.main(C.Unit(w), list(words), w, out=out.append, **kw); err = None
    except C.SpadError as e:
        err = str(e)
    finally:
        os.fsync = real
    return out, err


def files(top): return sorted(os.path.relpath(os.path.join(d, f), top) for d, _, fs in os.walk(top) for f in fs)


with tempfile.TemporaryDirectory() as td:
    src = os.path.join(td, 'src'); os.makedirs(os.path.join(src, 'SET'))
    for n, k in (('LDSP_UPD.DAT', 300000), ('SET/A.KIT', 8832), ('SET/B.WAV', 500000), ('SET/EMPTY', 0), ('.hidden', 5)):
        open(os.path.join(src, n), 'wb').write(os.urandom(k))
    fw, kits = os.path.join(src, 'LDSP_UPD.DAT'), os.path.join(src, 'SET')
    def fresh(name, **kw): return World(os.path.join(td, name), **kw)

    w = fresh('a'); out, err = drive(w, 'put', fw, kits, '/')
    check('put without --go: the plan, nothing sent, nothing started', (out[-1], err, w.log, files(w.card)), ('nothing done: add --go to start it', None, [], []))
    out, err = drive(w, 'put', fw, kits, '/', go=True)
    check('put: the files on the card, in their folder, no temporary file, hidden ones left out', (err, files(w.card)), (None, ['LDSP_UPD.DAT', 'SET/A.KIT', 'SET/B.WAV', 'SET/EMPTY']))
    check('put: every file the same', all(open(os.path.join(w.card, n), 'rb').read() == open(os.path.join(src, n), 'rb').read() for n in files(w.card)), True)
    mnt, umnt = 'udisksctl mount -b /dev/sdx1', 'udisksctl unmount -b /dev/sdx1'
    check('put: on, mounted, unmounted and mounted again to check, unmounted after a sync, ejected last, the kit selected again',
          w.log, ['on %d' % w.secs, mnt, 'sync', umnt, mnt, 'sync', umnt, 'eject /dev/sdx', 'kit SMDRUMS'])
    check('put: the time asked covers 0.8 MB at 50 KB/s, the check at twice that, four files, 60 s around it', w.secs, 86)
    check('put: says the speed, that the files were read back, and how the stay ended (the eject\'s own error ignored)',
          (out[-3:]), ['written at 154 KB/s', '4 files read back from the card: the same', 'the unit is back: the computer ejected the disk'])
    w.log.clear(); out, err = drive(w, 'put', fw, '/', go=True)
    check('put again: the same already, nothing written', (err, [x for x in out if 'same already' in x]), (None, ['the same already: LDSP_UPD.DAT']))
    open(os.path.join(w.card, 'LDSP_UPD.DAT'), 'wb').write(b'other'); w.log.clear(); out, err = drive(w, 'put', fw, kits, '/', go=True)
    check('put over a different file: refused, the card as it was, still unmounted and ejected',
          ('LDSP_UPD.DAT' in err, open(os.path.join(w.card, 'LDSP_UPD.DAT'), 'rb').read(), w.log[-3:]), (True, b'other', [umnt, 'eject /dev/sdx', 'kit SMDRUMS']))
    out, err = drive(w, 'put', fw, '/', go=True, replace=True)
    check('put --replace: overwritten', (err, os.path.getsize(os.path.join(w.card, 'LDSP_UPD.DAT'))), (None, 300000))

    big = os.path.join(src, 'BIG'); open(big, 'wb').truncate(60 * 1048576)
    w = fresh('b'); out, err = drive(w, 'put', big, 'KITS', go=True)
    check('put 60 MB at 50 KB/s: more than 1800 s, refused before anything is sent', ('1903 s' in err, w.log), (True, []))
    out, err = drive(w, 'put', big, 'KITS', rate=400); check('put 60 MB with --rate 400: fits', (err, out[0]), (None, '1 files, 60.0 MB to /KITS on the card: at most 291 s'))
    two = [os.path.join(src, n) for n in ('ONE', 'TWO')]
    for p in two: open(p, 'wb').truncate(3 * 1048576)
    w = fresh('c', rate=25); out, err = drive(w, 'put', *two, 'KITS', go=True)
    check('a card at half the speed counted on: the second file is not started, the first is whole, no temporary file, unmounted and ejected in time',
          ('not started' in err, files(w.card), w.log[-3:], 'GONE WHILE MOUNTED' in w.log), (True, ['KITS/ONE'], [umnt, 'eject /dev/sdx', 'kit SMDRUMS'], False))
    w = fresh('d', rate=10); out, err = drive(w, 'put', *two, 'KITS', go=True)
    check('a card five times slower: the first file given up 30 s before the time, its temporary file removed, ejected in time',
          ('given up' in err, files(w.card), 'GONE WHILE MOUNTED' in w.log, w.log[-2], w.end - w.t > 0), (True, [], False, 'eject /dev/sdx', True))
    def rot(card): open(os.path.join(card, 'LDSP_UPD.DAT'), 'r+b').write(b'xxxx')
    w = fresh('e', rot=rot); out, err = drive(w, 'put', fw, '/', go=True)
    check('a write the card lost: found when read back, named', (err, w.log[-2]), ('NOT the same on the card, copy again: LDSP_UPD.DAT', 'eject /dev/sdx'))
    w = fresh('f', busy=True); out, err = drive(w, 'put', fw, '/', go=True)
    check('the unmount fails: not ejected, and a loud message with the time left', ('THE CARD IS STILL MOUNTED' in err, 'eject /dev/sdx' in w.log), (True, False))
    w = fresh('g', noeject=True); out, err = drive(w, 'put', fw, '/', go=True)
    check('no eject program: through udisks; neither works: unmounted, and the unit comes back by itself', (err, 'gdbus' in w.log, w.mounted, 'GONE WHILE MOUNTED' in w.log, out[-1]),
          (None, True, False, False, 'the unit is back: no read or write for 60 s'))
    w = fresh('h', nodisk=True); out, err = drive(w, 'put', fw, '/', go=True)
    check('the disk does not appear: an error, nothing mounted, the unit back after 60 s', ('did not appear' in err, w.log, out[-1]), (True, ['on 70', 'kit SMDRUMS'], 'the unit is back: no read or write for 60 s'))
    w = fresh('i', refuse=True); out, err = drive(w, 'put', fw, '/', go=True)
    check('the unit refuses: said, nothing else done', ('not found' in err, w.log), (True, []))

    w = fresh('j'); shutil.copytree(kits, os.path.join(w.card, 'KITS', 'SET')); back = os.path.join(td, 'back'); os.makedirs(back)
    out, err = drive(w, 'get', 'KITS/SET', back, go=True)
    check('get: a folder from the card, then unmounted and ejected', (err, files(back), w.log[-3:]), (None, ['SET/A.KIT', 'SET/B.WAV', 'SET/EMPTY'], [umnt, 'eject /dev/sdx', 'kit SMDRUMS']))
    out, err = drive(w, 'get', 'KITS/SET', back, go=True); check('get: nothing on the computer is overwritten', 'there already, nothing copied' in err, True)
    w = fresh('k'); check('get and put stay on the card: .. refused before anything starts', (drive(w, 'get', '../x', back, go=True)[1], w.log), ('../x: not a path on the card', []))
    out, err = drive(w, 'put', fw, '../x', go=True); check('put to ..: refused before anything starts', ('not a path on the card' in err, w.log), (True, []))

    w = fresh('l'); a = drive(w, 'on', '300'); n = list(w.log); b = drive(w, 'on', '300', go=True)
    check('on SECONDS: only with --go', ('nothing done' in a[0][0], n, w.log, b[1]), (True, [], ['on 300'], None))
    w = fresh('m'); check('on 29, on 1801: refused; why', (drive(w, 'on', '29')[1], drive(w, 'on', '1801')[1], drive(w, 'why')[0]), ('30 to 1800 seconds',) * 2 + ([D.WHY[0]],))
    check('nothing understood: the verbs', drive(w, 'format')[1][:9], 'drive put')

print('ALL PASS' if not fails else '%d FAILED' % fails)
sys.exit(bool(fails))
