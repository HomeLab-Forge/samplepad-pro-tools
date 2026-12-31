"""The kit tile's bitmaps: five 13x13 icons and the metronome's beat circles."""
import struct
from .layout import N13
from .tuning import VCURVES

# byte columns (bit 0 the top row), 6 px each: outlined, filled
CIRCLES = [0x0C, 0x12, 0x21, 0x21, 0x12, 0x0C, 0x0C, 0x1E, 0x3F, 0x3F, 0x1E, 0x0C]

# the pan mirror, S+, the lock, the training target; 'c0'.. below, the velocity curves. An icon that is off shows every other
# pixel along straight runs, pixels with no straight neighbour kept (I13OFF overrides it for the mirror). The curve has no off:
# each of its bitmaps is the curve's shape, filled
I13 = {
 'mirror': [".............", ".............", "..........#..", "...........#.", "#############", ".............", ".............",
            ".............", "#############", ".#...........", "..#..........", ".............", "............."],
 'splus':  ["..........#..", ".........###.", "........#.#.#", "..........#..", "......##..#..", "......##..#..", "...##.##..#..",
            "...##.##..#..", "##.##.##..#..", "##.##.##.....", "##.##.##.....", "##.##.##.....", "##.##.##....."],
 'lock':   ["....#####....", "...##...##...", "...#.....#...", "...#.....#...", "...#.....#...", "#############", "######.######",
            "#####...#####", "######.######", "######.######", "######.######", "#############", "#############"],
 'target': ["....#####....", "..##.....##..", ".#....#....#.", ".#....#....#.", "#.....#.....#", "#....###....#", "#.#########.#",
            "#....###....#", "#.....#.....#", ".#....#....#.", ".#....#....#.", "..##.....##..", "....#####...."]}
I13OFF = {'mirror': [".............", ".............", "..........#..", "...........#.", "#.#.#.#.#.#.#", ".............", ".............",
                     ".............", "#.#.#.#.#.#.#", ".#...........", "..#..........", ".............", "............."]}
# (floor, exponent) of the curve icons, drawn exaggerated so the five read apart at this size (not the curves themselves)
VCICON = [(0, 2.6), (8, 0.75), (34, 0.6), (58, 0.35), (127, None)]

def curve_icon(floor, exponent, samples=8):
    """A pixel is lit when at least half of its samples x samples points lie under the curve."""
    def height(t):
        return 1.0 if exponent is None else floor / 127 + (1 - floor / 127) * t ** exponent
    def lit(x, y):
        under = sum(1 - (y + (j + 0.5) / samples) / N13 <= height((x + (i + 0.5) / samples) / N13)
                    for i in range(samples) for j in range(samples))
        return 2 * under >= samples * samples
    return [''.join('#' if lit(x, y) else '.' for x in range(N13)) for y in range(N13)]

I13.update((f'c{n}', curve_icon(*fe)) for n, fe in enumerate(VCICON))
assert len(VCICON) == len(VCURVES) and all(len(r) == N13 for v in I13.values() for r in v)

def i13off(name):
    if name in I13OFF:
        return I13OFF[name]
    rows = I13[name]
    lit = lambda r, c: 0 <= r < N13 and 0 <= c < N13 and rows[r][c] == '#'
    alone = lambda r, c: not any(lit(r + a, c + b) for a, b in ((0, 1), (0, -1), (1, 0), (-1, 0)))
    return [''.join('#' if lit(r, c) and (alone(r, c) or (r + c) % 2 == 0) else '.' for c in range(N13)) for r in range(N13)]

# the bitmaps in the firmware, in this order: each slot's off then on, then the curves (index I13C + the curve)
I13USED = ([(name, on) for name in ('mirror', 'splus', 'lock', 'target') for on in (0, 1)]
           + [(f'c{n}', 1) for n in range(len(VCURVES))])
I13C = I13USED.index(('c0', 1))

def i13cols(rows):
    """A halfword a column, bit 0 the top row."""
    return b''.join(struct.pack('<H', sum(1 << r for r in range(N13) if rows[r][c] == '#')) for c in range(N13))

ICONS_BIN = b''.join(i13cols(I13[n] if on else i13off(n)) for n, on in I13USED)
