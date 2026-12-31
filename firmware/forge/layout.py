"""Where things are drawn: the 240 x 120 screen of the play view and the training screens, in pixels.

The play view is five rows of 24 px. Row 1: Ext 1 | the kit | Ext 2, each 80 wide; the kit tile spans rows 1 and 2; then the
3 x 3 grid of 80 x 24 cells from y GY (pad 1, the kit's lower half, pad 2; pads 3..8); the bottom row Hi-Hat | Kick, 120 wide
each. Neighbouring tiles share a 1 px line.
"""
GX, GY, CW, CH = 0, 24, 80, 24
KX, KY, KH = GX + CW, 0, 2 * CH   # kit tile left line, top line, height: its inside is x 81..159, y 1..47
BY = GY + 3 * CH                  # the bottom row
L1, L2 = 4, 14                    # a tile's two lines (text, bar) from its top line
PBAR = 70                         # a pad's or Ext's bar: fill width at velocity 127
TITLEW = 53                       # a pad's or Ext's title ('P2 Cowbell') is cut to this many px, whatever the field right of it

# the kit tile
KBAR = 68                         # kit-wide load bar width when full
KAL, KAR, KAY = KX + 1, KX + CW - 2, KY + 6   # the kit arrows' tips
N13 = 13                          # the icons are 13 x 13: five, 15 px apart, 2 px between them, 3 px from the tile's lines
ICON13_X = [KX + 4 + 15 * i for i in range(5)]
ICON13_Y = KY + 33
assert ICON13_X[0] - (KX + 1) == (KX + CW - 1) - (ICON13_X[-1] + N13 - 1) == 3 and ICON13_Y + N13 <= KY + KH - 2

# the bottom row: the hi-hat pedal's tile and the kick's
PDX, PDW = 4, 112                 # the bar: its first fill column from the tile's x0, its width when full (outline x0 + 3 .. x0 + 116, 6
                                  # rows, the fill all 4 inside: the marks then end clear of the tile's bottom line)
PDR = 115                         # the right end of the state word or number on line 1

# a dual-zone Ext 1's line 2: the 'H' and 'R' marker columns (each a box x - 1 .. x + 6), the bar's left and right lines; the
# head's bar rows EZY .. EZY + 3, the rim's EZY + 5 .. EZY + 8
EZ = (3, 13, 23, 76)
EZY = 13

# the fixed lines, x y w h each
GRIDLINES = [(0, 0, 240, 1), (0, CH, CW + 1, 1), (2 * CW, CH, CW, 1), (0, 2 * CH, 240, 1), (0, 3 * CH, 240, 1),
             (0, 4 * CH, 240, 1), (0, 119, 240, 1), (0, 0, 1, 120), (239, 0, 1, 120), (CW, 0, 1, 4 * CH),
             (2 * CW, 0, 1, 4 * CH), (120, 4 * CH, 1, 120 - 4 * CH)]

def border_segments():
    """The grid lines between two cells that can be inverted: a line with both its cells inverted is inverted too, so the
    two stay apart. Cells: 'k' the kit tile (inverted whenever a kit is there), else the group whose flag 2 says flashed
    (0..7 pads, 8 Ext1, 9 Ext2, 10 Kick; the hi-hat pedal's tile never flashes) -> (cell a, cell b, x, y, w, h) each"""
    rows = [[8, 'k', 9], [0, 'k', 1], [2, 3, 4], [5, 6, 7]]
    col = [(1, 79), (81, 79), (161, 78)]
    seg = []
    for r in range(4):                                  # vertical lines x = 80, 160
        for c, x in ((0, 80), (1, 160)):
            seg.append((rows[r][c], rows[r][c + 1], x, r * CH + 1, 1, CH - 1))
    for r in range(3):                                  # horizontal lines between rows (none inside the kit tile)
        for c in range(3):
            if rows[r][c] != rows[r + 1][c]:
                seg.append((rows[r][c], rows[r + 1][c], col[c][0], (r + 1) * CH, col[c][1], 1))
    return seg + [(6, 10, 121, 4 * CH, 39, 1), (7, 10, 161, 4 * CH, 78, 1)]

# the training screens
TRROWS = 9                        # lesson rows on the list screen
MNOTES = 6                        # the mode screen's last entry (lessondata has them all): the entries MDY px apart from y MY0,
MY0, MDY, NOTEX = 28, 11, 80      # the value of NOTES at x NOTEX
assert MY0 + MDY * MNOTES + 9 < 107
