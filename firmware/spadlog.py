"""Decode SamplePad FORGE debug SysEx from an `amidi -d` hex stream on stdin.

    amidi -l                      # find the SamplePad Pro port, e.g. hw:3,0,0
    amidi -p hw:3,0,0 -d | python3 -u spadlog.py | tee log.txt

Messages: F0 7D 53 seq tag a2 a1 a0 b2 b1 b0 F7, names F0 7D 53 seq 'N' idx c0..c7 F7.
0.6 replies, events and hits (tags r, e, h) are decoded as spadctl.py does.
Tags marked [before 0.9], and the names (N), come only from builds before 0.9
(its code-space cleanup dropped them).
Anything else (pad notes, clock) is printed as raw bytes.
"""
import os, sys, time, re
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import spadctl                          # 0.6 replies (r), events (e) and hits (h)

TAGS = {
    'A': 'sensitivity boost on=%d (%d) 0.3V [before 0.9]',
    'k': 'kit lock    locked=%d kit=%d 0.4 (0.8: Left+Right held 1 s)',
    'm': 'pan mirror  on=%d source=%d (0 Left+Right short press, 1 SysEx) 0.8',
    't': 'training    event=%d value=%#06x (1 lessons shown count, 2 off, 3 demo lesson, 4 start lesson|kind<<8 '
         '(0 guided, 1 wait, 2 grad, 3 free), 5 bar on time|expected<<8, 6 rejected error|line<<8; 0.9A: 7 graduation '
         'passed lesson, 8 graduation tempo BPM; 0.11: 9 graduation at the goal in EASY lesson) 0.9',
    '@': 'start kit   found=%d (1 found, 2 not in the list) kit=%d 0.4',
    '#': 'start kit   result=%d (1 selected and locked, 0 gave up, 2 kit changed while loading) kit=%d 0.4',
    'F': 'hh pedal mode variable=%d (0 switch) state byte offset=%#x 0.3W [before 0.9]',
    'B': 'boot        ver=%#06x drops=%d',
    'C': 'ORDER.TXT   cluster=%#x size=%d',
    'P': 'post start  status=%s kits=%d',
    'S': 'post done   status=%s kits=%d',
    'R': 'rebuild     count=%d head=%d',
    'D': 'list dump   count=%d head=%d [before 0.9]',
    'E': 'ORDER.TXT   read rc=%d busy-passes=%d',
    'G': 'card busy   drive-state=%d fs-state=%d [before 0.9]',
    'K': 'kit read    rc=%d states=%#06x (drive<<8|fs) [before 0.9]',
    'I': 'key event   type|key<<8=%#06x b2,b3=%#06x [before 0.9]',
    'J': 'key event+  b4,b5=%#06x b6,b7=%#06x [before 0.9]',
    'V': 'play view   on=%d event type|key<<8=%#06x [before 0.9]',
    'W': 'view diag   draws=%d checks=%d [before 0.9]',
    'X': 'view diag+  dirty=%#06x fb0|latch<<8=%#06x [before 0.9]',
    'L': 'kit load    old|new<<8=%#06x kit=%d (2 loading, 3 done) [before 0.9]',
    'M': 'loader      input|layer<<8=%#06x chunks=%d [before 0.9]',
    'O': 'level ofs   offset byte=%d (255 = -1, 246 = -10) pad=%d (0.3G..0.3I)',
    'T': 'tempo       bpm=%d %d [before 0.9]',
    'U': 'up+right    %d %d (1 start, 0 stop: short press; 2 metronome page: held) 0.3M [before 0.9]',
    'Q': 'metronome   clicks=%d %d (clicks since the last Q; once a 0x10006030 step while it is on) 0.3P [before 0.9]',
    'H': 'hh pedal    raw|state<<8=%#06x min|max<<8=%#06x (state: 0 open, 1 mid, 2 closed; on a change) 0.3Q [before 0.9]',
    'Z': 'hat pad     pad=%d plays input=%d (a pad in HAT mode; on a change) 0.3R [before 0.9]',
    'Y': 'hh settings OPEN|CLOSE<<8=%#06x (0.3U: 0xffNN = auto; NN the largest raw, 0.3X the steady rest; 0.3Y: rest|low<<8) raw thresholds open|closed<<8=%#06x 0.3Q [before 0.9]',
}
STATUS = {0x30: 'captured', 0x31: 'record-found', 0x32: 'read-failed', 0x33: 'read-ok',
          0x34: 'list-ok', 0x39: 'sorted (before 0.5)', 0: 'none'}

def fmt(m):
    if m[:3] != [0xF0, 0x7D, 0x53]:
        return 'raw ' + ' '.join('%02X' % x for x in m)
    seq, tag = m[3], chr(m[4])
    if tag == 'N' and len(m) == 15:
        return '#%3d   kit %2d     %s' % (seq, m[5], bytes(m[6:14]).rstrip(b'\0').decode('ascii', 'replace'))
    if tag in 'reh':
        return '#%3d   0.6 %s' % (seq, spadctl.parse(m))
    if len(m) != 12:
        return 'bad  ' + ' '.join('%02X' % x for x in m)
    a = (m[5] << 14) | (m[6] << 7) | m[7]
    b = (m[8] << 14) | (m[9] << 7) | m[10]
    if tag in 'PS':
        a = STATUS.get(a, '%#x' % a)
    return '#%3d   %s' % (seq, TAGS.get(tag, tag + ' %s %s') % (a, b))

def main():
    t0, cur = time.time(), None
    for line in sys.stdin:
        for tok in re.findall(r'\b[0-9A-Fa-f]{2}\b', line):
            x = int(tok, 16)
            if x == 0xF0:
                cur = [x]
            elif cur is not None:
                cur.append(x)
                if x == 0xF7:
                    print('%8.3f  %s' % (time.time() - t0, fmt(cur)), flush=True)
                    cur = None

if __name__ == '__main__':
    main()
