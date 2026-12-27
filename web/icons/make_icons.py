"""Draw the page's icons (a drum pad seen from above) as PNG with the standard library only.

    python3 web/icons/make_icons.py      writes icon-180.png, icon-192.png and icon-512.png beside it
"""
import os, struct, zlib

BG, RIM, HEAD, DOT = (14, 23, 38), (111, 177, 255), (29, 46, 74), (63, 208, 168)


def icon(n):
    rows = []
    c = (n - 1) / 2
    for y in range(n):
        row = bytearray([0])
        for x in range(n):
            d = ((x - c) ** 2 + (y - c) ** 2) ** 0.5 / (n / 2)
            col = BG
            if d < 0.78:
                col = RIM
            if d < 0.68:
                col = HEAD
            if d < 0.2:
                col = DOT
            row += bytes(col)
        rows.append(bytes(row))
    def chunk(t, data): return struct.pack('>I', len(data)) + t + data + struct.pack('>I', zlib.crc32(t + data))
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', n, n, 8, 2, 0, 0, 0)) +
            chunk(b'IDAT', zlib.compress(b''.join(rows), 9)) + chunk(b'IEND', b''))


if __name__ == '__main__':
    here = os.path.dirname(os.path.abspath(__file__))
    for n in (180, 192, 512):
        with open(os.path.join(here, 'icon-%d.png' % n), 'wb') as f:
            f.write(icon(n))
