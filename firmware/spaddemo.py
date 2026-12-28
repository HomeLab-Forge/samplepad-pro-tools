"""spaddemo: demo grooves for spadweb. The box plays them on the unit and feeds the same hits to Jam, the feed and
Replay, as if they had been played on the pads (notes sent to the unit sound, but the unit does not report them).

A demo is [(seconds from start, loc, velocity)], loc as the unit reports a pad (6 kick, 7 snare, 15 closed hi-hat, ...)."""

LOC = {'CR': 1, 'RD': 2, 'T1': 3, 'T2': 4, 'FT': 5, 'KK': 6, 'SN': 7, 'HH': 15}   # hi-hat: closed, as the unit reports it
NOTE = {'CR': 67, 'RD': 63, 'T1': 64, 'T2': 65, 'FT': 66, 'KK': 54, 'SN': 58, 'HH': 62}   # core16 bank B
ROLE_OF = {v: k for k, v in LOC.items()}

NAMES = ('groove', 'mistakes', 'fill')


def rock(bars, bpm, mistakes=False):
    """Basic rock: 8th hats, kick on 1 and 3, snare on 2 and 4, a crash to end. With mistakes, one every other bar:
    bar 3 snare late on 4, bar 5 no kick on 3, bar 7 hat early on the & of 2, bar 9 an extra snare on the & of 3,
    bar 11 an extra kick on the a of 4."""
    s = 60.0 / bpm / 4
    ev = []
    for b in range(bars):
        t0 = b * 16 * s
        for i in range(0, 16, 2):
            early = 0.10 if mistakes and b == 6 and i == 6 else 0.0
            ev.append((t0 + i * s - early, 'HH', 70 if i % 4 else 85))
        for i in (0, 8):
            if not (mistakes and b == 4 and i == 8):
                ev.append((t0 + i * s, 'KK', 100))
        for i in (4, 12):
            late = 0.11 if mistakes and b == 2 and i == 12 else 0.0
            ev.append((t0 + i * s + late, 'SN', 105))
        if mistakes and b == 8:
            ev.append((t0 + 10 * s, 'SN', 70))
        if mistakes and b == 10:
            ev.append((t0 + 15 * s, 'KK', 90))
    end = bars * 16 * s
    ev += [(end, 'CR', 115), (end, 'KK', 105)]
    return ev


def fill(bars, bpm):
    """Rock beat with a 16th tom fill in every 4th bar."""
    s = 60.0 / bpm / 4
    ev = []
    for b in range(bars):
        t0 = b * 16 * s
        if b % 4 == 3:
            for i in range(16):
                ev.append((t0 + i * s, ('SN', 'SN', 'T1', 'T1', 'T2', 'T2', 'FT', 'FT')[i // 2], 80 + (i % 4) * 8))
            continue
        for i in range(0, 16, 2):
            ev.append((t0 + i * s, 'CR' if b % 4 == 0 and i == 0 else 'HH', 115 if b % 4 == 0 and i == 0 else 75))
        for i in (0, 8, 10):
            ev.append((t0 + i * s, 'KK', 100))
        for i in (4, 12):
            ev.append((t0 + i * s, 'SN', 105))
    end = bars * 16 * s
    ev += [(end, 'CR', 115), (end, 'KK', 105)]
    return ev


def demo(name, bpm=80, bars=12):
    if name not in NAMES:
        raise ValueError('demo: one of %s' % ', '.join(NAMES))
    if not 40 <= bpm <= 160:
        raise ValueError('bpm: 40..160')
    if not 4 <= bars <= 32:
        raise ValueError('bars: 4..32')
    ev = rock(bars, bpm, name == 'mistakes') if name != 'fill' else fill(bars, bpm)
    ev = sorted((max(0.0, t), LOC[r], v) for t, r, v in ev)
    return ev


def notes(ev, channel=9, note_of=None):
    """Demo hits -> [(seconds, MIDI bytes)]: note on, and 40 ms later note off, on `channel` (0-based)."""
    note_of = note_of or {}
    out = []
    for t, loc, v in ev:
        r = ROLE_OF[loc]
        n = note_of.get(r, NOTE[r])
        out.append((t, bytes([0x90 | channel, n, v])))
        out.append((t + 0.04, bytes([0x80 | channel, n, 0])))
    return sorted(out, key=lambda x: x[0])
