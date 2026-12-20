"""Unpack and repack a SamplePad Pro update file (LDSP_UPD.DAT, LDSP2UPD.DAT).

Header: three 128-byte records; each ends at +0x7c with the 32-bit LE byte sum of
its first 0x7c bytes. Record 1 describes the ARM app, record 2 the 16 MB data:
at +0x70 of each record: offset, length, byte sum of the part (32-bit LE),
then the record sum at +0x7c. Parts follow the header; the two .ini files follow.
"""
import struct, sys

def u32(b, o): return struct.unpack_from('<I', b, o)[0]

def split(dat):
    hdr = bytearray(dat[:0x180])
    app_off, app_len = u32(hdr, 0xf0), u32(hdr, 0xf4)
    dat_off, dat_len = u32(hdr, 0x170), u32(hdr, 0x174)
    tail = dat[dat_off + dat_len:]
    return hdr, dat[app_off:app_off + app_len], dat[dat_off:dat_off + dat_len], tail

def pack(hdr, app, data, tail):
    hdr = bytearray(hdr)
    assert len(app) == u32(hdr, 0xf4) and len(data) == u32(hdr, 0x174), "part sizes must not change"
    struct.pack_into('<I', hdr, 0xf8, sum(app) & 0xffffffff)
    struct.pack_into('<I', hdr, 0x178, sum(data) & 0xffffffff)
    for r in (0, 0x80, 0x100):
        struct.pack_into('<I', hdr, r + 0x7c, sum(hdr[r:r + 0x7c]) & 0xffffffff)
    return bytes(hdr) + app + data + tail

if __name__ == '__main__':
    for path in sys.argv[1:]:
        orig = open(path, 'rb').read()
        again = pack(*split(orig))
        print(path, 'identical' if again == orig else 'DIFFERENT')
