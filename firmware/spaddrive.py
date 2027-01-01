"""The SD card through the unit: USB storage mode started over MIDI, files copied and checked, the disk ejected (spadctl.py drive).
Needs a SamplePad Pro on 1.0RC4 or later, Linux with udisks2 and lsblk, and the play view or home screen showing.

    drive put FILE|FOLDER... CARD_FOLDER [--go] [--replace] [--rate KB/S]    CARD_FOLDER / is the card's root
    drive get CARD_PATH... FOLDER [--go]
    drive on SECONDS [--go]           only the mode, 30 to 1800 s; you mount, unmount and eject
    drive why                         how the last stay ended

Sound and MIDI stop while the card is a disk, and the unit comes back on kit 1, so nothing starts without --go: without it
the plan is printed. The unit ends the mode by itself: half a second after the computer ejects the disk, after 60 s without a
read or write, or when the time given is up and it has been quiet for 3 s (60 s later in any case). Up + Left held on the unit
works as ever. A disk that goes while the computer still holds unwritten data leaves a damaged file system, as pulling the
card does, so this tool
    asks only for a copy that fits in the time, at a cautious speed, and stops MARGIN s before the time is up;
    writes each file under a temporary name, a piece at a time, each piece on the card before the next, then renames it;
    syncs, unmounts, mounts again and compares every file: the unit does not tell the computer when a write to the card fails;
    unmounts and ejects whatever happened. When the unmount fails it does not eject, and says so.
"""
import hashlib, json, math, os, re, subprocess, time
import spadctl as C

MIN, MAX = 30, 1800                   # seconds the unit accepts
RATE = 50                             # KB/s a write is counted at until measured; reading back counts at twice that
START, PER_FILE, MARGIN = 30, 0.5, 30 # seconds: for the disk to appear and be mounted twice, per file, kept at the end
PIECE = 128 * 1024
TMP = 'SPADTMP.$$$'
WHY = {0: 'it has not been on since power-on', 1: 'the computer ejected the disk', 2: 'no read or write for 60 s',
       3: 'the time was up', 4: 'the time was up by 60 s with the disk still busy', 5: 'Up + Left on the unit'}


class Host:
    """What the tool needs from the computer; the tests put a fake in its place."""
    def __init__(self, port=None): self.wanted = port
    def now(self): return time.monotonic()
    def sleep(self, s): time.sleep(s)
    def sync(self): os.sync()

    def run(self, *cmd, timeout=60):
        """-> (exit code, output, errors); a missing program or one that hangs is a failure, not an exception"""
        try:
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
            return p.returncode, p.stdout, p.stderr
        except FileNotFoundError:
            return 127, '', cmd[0] + ' is not installed'
        except subprocess.TimeoutExpired:
            return 124, '', '%s did not finish in %d s' % (cmd[0], timeout)

    def unit(self):
        """The unit's MIDI port again, None while it is away."""
        try:
            return C.Unit(C.Amidi(self.wanted or C.find_port()))
        except SystemExit:
            return None


def disk(host):
    """The unit's disk -> (disk, the device with its FAT file system, mount point or None), None without one."""
    rc, out, err = host.run('lsblk', '-J', '-o', 'PATH,TYPE,VENDOR,MODEL,FSTYPE,MOUNTPOINT')
    if rc:
        raise C.SpadError('lsblk: ' + (err.strip() or 'failed'))
    found = []
    for d in json.loads(out)['blockdevices']:
        if d['type'] == 'disk' and (d['vendor'] or '').strip() == 'Alesis' and (d['model'] or '').strip().replace('_', ' ').startswith('SamplePad'):
            found += [(d['path'], p['path'], p['mountpoint']) for p in [d, *d.get('children', [])] if p['fstype'] == 'vfat']
    if len(found) > 1:
        raise C.SpadError('more than one SamplePad disk: ' + ', '.join(f[1] for f in found))
    return found[0] if found else None


def mount(host, part):
    """-> the mount point (the desktop may have mounted it already)"""
    for _ in range(5):
        d = disk(host)
        if d and d[1] == part and d[2]:
            return d[2]
        rc, out, err = host.run('udisksctl', 'mount', '--no-user-interaction', '-b', part)
        m = re.search(r' at (.+?)\.?$', out.strip())
        if rc == 0 and m:
            return m.group(1)
        host.sleep(1)
    raise C.SpadError('cannot mount %s: %s' % (part, err.strip()))


def unmount(host, part):
    """-> None, or why it is still mounted"""
    err = ''
    for _ in range(5):
        host.sync()
        d = disk(host)
        if not d or not d[2]:
            return None
        rc, _, err = host.run('udisksctl', 'unmount', '--no-user-interaction', '-b', part, timeout=120)
        if rc == 0:
            return None
        host.sleep(1)
    return err.strip() or 'still mounted'


def eject(host, dev):
    """The unit answers an eject with an error and takes it all the same, so the exit code says nothing."""
    host.run('eject', dev, timeout=20)
    host.sleep(1)
    if disk(host):                    # eject missing, or not allowed on the device: through udisks
        host.run('gdbus', 'call', '--system', '--dest', 'org.freedesktop.UDisks2', '--object-path', '/org/freedesktop/UDisks2/block_devices/' +
                 os.path.basename(dev), '--method', 'org.freedesktop.DBus.Properties.Get', 'org.freedesktop.UDisks2.Block', 'Drive', timeout=20)


def session(u, host, secs, work, out):
    """Storage mode for `secs`, work(root, end, remount) on the mounted card, and back. end: host.now() when the unit's time is up."""
    before = u.state()
    end = host.now() + secs           # taken before the unit starts to count
    u.drive(secs, u.drive(secs))
    out('the unit is a USB disk for at most %d s, without sound and MIDI' % secs)
    dev, err, stuck = None, None, None
    try:
        for _ in range(30):
            host.sleep(1)
            dev = disk(host)
            if dev:
                break
        else:
            raise C.SpadError('the disk did not appear: the unit comes back by itself after 60 s')

        def remount():
            why = unmount(host, dev[1])
            if why:
                raise C.SpadError('cannot unmount: ' + why)
            return mount(host, dev[1])
        work(mount(host, dev[1]), end, remount)
    except (C.SpadError, OSError) as e:
        err = str(e)
    finally:
        if dev:
            stuck = unmount(host, dev[1])
            if not stuck:
                eject(host, dev[0])
    if stuck:
        raise C.SpadError('%sTHE CARD IS STILL MOUNTED (%s). Unmount %s yourself before the time is up, in %d s, or its file system may be damaged'
                          % (err + '\n' if err else '', stuck, dev[1], max(0, end - host.now())))
    back = welcome(host, before, out)
    if err:
        raise C.SpadError(err + ('' if back else '\nthe unit has not come back yet'))


def welcome(host, before, out):
    """Waits for the unit's MIDI port and selects the kit it was on -> True when it is back"""
    limit, u = host.now() + 100, None     # with no eject seen it takes 60 s
    while host.now() < limit:
        host.sleep(1)
        u = host.unit()
        if not u:
            continue
        try:
            why = u.drive()
            break
        except C.SpadError:
            u = None
    if not u:
        out('the unit has not come back: hold Up + Left on it for over 1 s')
        return False
    out('the unit is back: ' + WHY.get(why, str(why)))
    for _ in range(20):               # the card is read and kit 1 loaded first
        try:
            if u.state()['kit_name'] != before['kit_name']:
                u.ask('kitname', before['kit_name'].encode('ascii'))
            return True
        except (C.SpadError, ValueError) as e:
            err = e
            host.sleep(1)
    out('kit %s could not be selected again: %s' % (before['kit_name'], err))
    return True


def tree(paths):
    """Files and folders -> [(path, its name below the target)], in order; nothing hidden, no links"""
    got = []
    for p in paths:
        p = p.rstrip('/') or p
        if os.path.isdir(p):
            for d, dirs, files in os.walk(p):
                dirs[:] = sorted(x for x in dirs if not x.startswith('.'))
                got += [(os.path.join(d, f), os.path.relpath(os.path.join(d, f), os.path.dirname(p) or '.'))
                        for f in sorted(files) if not f.startswith('.') and not os.path.islink(os.path.join(d, f))]
        elif os.path.isfile(p):
            got.append((p, os.path.basename(p)))
        else:
            raise C.SpadError('%s: no such file' % p)
    return got


def inside(root, path):
    """A path on the card, never outside it"""
    parts = [x for x in path.split('/') if x]
    if '..' in parts:
        raise C.SpadError('%s: not a path on the card' % path)
    return os.path.join(root, *parts)


def seconds(sizes, rate, read=False):
    """The time to ask for; raises SpadError when it is more than the unit gives"""
    kb = sum(sizes) / 1024
    need = START + PER_FILE * len(sizes) + (kb / (2 * rate) if read else kb / rate + kb / (2 * rate)) + MARGIN
    if need > MAX:
        raise C.SpadError('%.1f MB needs about %d s at %d KB/s, the unit gives at most %d: copy it in parts%s'
                          % (kb / 1024, need, rate, MAX, '' if read else ', or give the speed measured before with --rate'))
    return max(MIN, math.ceil(need))


def digest(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def copy(host, src, dst, end, speed):
    """One file, each piece synced so that no more than one is ever unwritten; speed: [bytes, seconds] so far, kept up to date"""
    size, tmp = os.path.getsize(src), os.path.join(os.path.dirname(dst), TMP)
    if speed[1] and host.now() + size * speed[1] / speed[0] > end - MARGIN:
        raise C.SpadError('%s does not fit in the time left at the measured %d KB/s: not started' % (src, speed[0] / speed[1] / 1024))
    try:
        with open(src, 'rb') as f, open(tmp, 'wb') as g:
            for b in iter(lambda: f.read(PIECE), b''):
                if host.now() > end - MARGIN:
                    raise C.SpadError('%s: out of time, its copy given up' % src)
                t = host.now()
                g.write(b)
                g.flush()
                os.fsync(g.fileno())
                speed[0] += len(b)
                speed[1] += host.now() - t
        os.replace(tmp, dst)
    except BaseException:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise


def put(u, host, files, folder, go, replace, rate, out):
    inside('/', folder)
    sizes = [os.path.getsize(p) for p, _ in files]
    secs = seconds(sizes, rate)
    out('%d files, %.1f MB to %s on the card: at most %d s' % (len(files), sum(sizes) / 1048576, '/' + folder.strip('/'), secs))
    if not go:
        out('nothing done: add --go to start it')
        return

    def work(root, end, remount):
        todo, clash = [], []
        for src, rel in files:
            dst = inside(root, folder + '/' + rel)
            if os.path.exists(dst) and os.path.getsize(dst) == os.path.getsize(src) and digest(dst) == digest(src):
                out('the same already: ' + rel)
            else:
                clash += [rel] if os.path.exists(dst) else []
                todo.append((src, dst, rel))
        if clash and not replace:
            raise C.SpadError('on the card already, and different (nothing copied; --replace overwrites): ' + ', '.join(clash))
        st, need = os.statvfs(root), sum(os.path.getsize(s) for s, _, _ in todo)
        if need + 65536 * (len(todo) + 1) > st.f_bavail * st.f_frsize:
            raise C.SpadError('not enough room on the card: nothing copied')
        speed = [0, 0.0]
        for src, dst, rel in todo:
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            copy(host, src, dst, end, speed)
            out('copied %s' % rel)
        if speed[1]:
            out('written at %d KB/s' % (speed[0] / speed[1] / 1024))
        root = remount()              # so that the files are read from the card, not from memory
        bad = [rel for src, _, rel in todo if digest(inside(root, folder + '/' + rel)) != digest(src)]
        if bad:
            raise C.SpadError('NOT the same on the card, copy again: ' + ', '.join(bad))
        out('%d files read back from the card: the same' % len(todo))
    session(u, host, secs, work, out)


def get(u, host, paths, folder, go, rate, out):
    if not os.path.isdir(folder):
        raise C.SpadError('%s: no such folder' % folder)
    for p in paths:
        inside('/', p)
    out('%s from the card to %s: at most %d s' % (', '.join(paths), folder, MAX))
    if not go:
        out('nothing done: add --go to start it')
        return

    def work(root, end, remount):
        files = tree([inside(root, p) for p in paths])
        seconds([os.path.getsize(p) for p, _ in files], rate, read=True)
        clash = [rel for _, rel in files if os.path.exists(os.path.join(folder, rel))]
        if clash:
            raise C.SpadError('there already, nothing copied: ' + ', '.join(clash))
        for src, rel in files:
            if host.now() > end - MARGIN:
                raise C.SpadError('out of time before ' + rel)
            dst = os.path.join(folder, rel)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            with open(src, 'rb') as f, open(dst, 'xb') as g:
                for b in iter(lambda: f.read(PIECE), b''):
                    g.write(b)
            out('copied ' + rel)
    session(u, host, MAX, work, out)


def main(u, words, host, go=False, replace=False, rate=None, out=print):
    """spadctl.py drive ..."""
    verb = words[0] if words else ''
    if verb == 'why' and len(words) == 1:
        out(WHY.get(u.drive(), 'unknown'))
    elif verb == 'on' and len(words) == 2 and words[1].isdigit():
        secs = int(words[1])
        if not MIN <= secs <= MAX:
            raise C.SpadError('%d to %d seconds' % (MIN, MAX))
        if not go:
            out('nothing done: --go makes the card a USB disk for at most %d s, without sound and MIDI. Unmount and eject it before that' % secs)
            return
        u.drive(secs, u.drive(secs))
        out('the unit is a USB disk for at most %d s: unmount and eject it before that, or its file system may be damaged' % secs)
    elif verb == 'put' and len(words) >= 3:
        put(u, host, tree(words[1:-1]), words[-1], go, replace, rate or RATE, out)
    elif verb == 'get' and len(words) >= 3:
        get(u, host, words[1:-1], words[-1], go, rate or RATE, out)
    else:
        raise C.SpadError('drive put FILE... CARD_FOLDER | get CARD_PATH... FOLDER | on SECONDS | why')
