"""Test build FORGE-T2: the official v1.1.00 firmware with only the start-up text changed.

Usage: python3 forge_patch.py OFFICIAL_DIR OUT_DIR
OFFICIAL_DIR holds the official LDSP_UPD.DAT and LDSP2UPD.DAT. The text
"LDSP V1.1.00 2025-02-27" becomes "LDSP V1.1.00 FORGE-T2  " (same length) in
both places it is stored, and the checksums are recomputed. Nothing else
changes: if the unit boots and shows the new text, it runs modified firmware.
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sppack

OLD = b'LDSP V1.1.00 2025-02-27'
NEW = b'LDSP V1.1.00 FORGE-T2  '

if __name__ == '__main__':
    src, out = sys.argv[1], sys.argv[2]
    assert len(OLD) == len(NEW)
    os.makedirs(out, exist_ok=True)
    for n in ('LDSP_UPD.DAT', 'LDSP2UPD.DAT'):
        hdr, app, data, tail = sppack.split(open(os.path.join(src, n), 'rb').read())
        assert app.count(OLD) == 2
        b = sppack.pack(hdr, app.replace(OLD, NEW), data, tail)
        assert sppack.pack(*sppack.split(b)) == b
        open(os.path.join(out, n), 'wb').write(b)
        print(n, 'written')
