"""Read and write SamplePad Pro .KIT files.

Layout (see docs/kit-format.md): a 128-byte "KITH" header with a checksum at
byte 8, then 17 trigger locations x a 256-byte block 1, then the same 17 x a
256-byte block 2. The layout and the BLOCK1/BLOCK2 templates come from Ryan
Bateman's samplepad-editor (https://github.com/LesserChance/samplepad-editor,
src/util/kitFile.js), licensed CC BY 4.0. The format version and the
sensitivity encoding below were read off kits a SamplePad Pro on firmware
1.1.00 saved itself and off the firmware, and differ from the editor's.
"""

ORDER = ["pad_01", "pad_02", "pad_03", "pad_04", "pad_05", "pad_06", "pad_07",
         "pad_08", "ext_1a", "ext_1b", "ext_2", "kick", "hh_ope", "hh_mid",
         "hh_clo", "hh_chk", "hh_spl"]

# Factory MIDI notes per location.
NOTE = {"pad_01": 49, "pad_02": 51, "pad_03": 48, "pad_04": 45, "pad_05": 46,
        "pad_06": 36, "pad_07": 38, "pad_08": 42, "ext_1a": 38, "ext_1b": 40,
        "ext_2": 43, "kick": 36, "hh_ope": 46, "hh_mid": 23, "hh_clo": 42,
        "hh_chk": 44, "hh_spl": 21}

# Offsets inside a location's blocks. Block 1 holds the sound settings, block
# 2 the two sample layers.
B1 = dict(location=0x07, fallback=0x0f, fallback_end=0x23, version=0x23,
          level=0x29, tune=0x2d, pan=0x31, reverb=0x35, note=0x39, mode=0x3d,
          sens=0x41, mute_group=0x49)
B2 = dict(has_a=0x80, vmin_a=0x82, vmax_a=0x83, len_a=0x87, disp_a=0x88, name_a=0x90,
          has_b=0xa0, vmin_b=0xa2, vmax_b=0xa3, len_b=0xa7, disp_b=0xa8, name_b=0xb0)

VERSION = 0x11                                  # what firmware 1.1.00 writes
SENS = {n: 12 + 2 * n for n in range(1, 9)}     # sensitivity 1..8 -> 14..28, as the unit's own screen sets them
MODES = {"mono": 0, "poly": 1}

HEADER = bytes([0x4b, 0x49, 0x54, 0x48, 0x00, 0x80, 0x00, 0x00, 0x00, 0x00, 0x00, 0x11]) + bytes(116)
TITLE_LEN, TITLE_OFF = 0x47, 0x48

# samplepad-editor src/util/kitFile.js, getPadBlock1 and getPadBlock2 (CC BY 4.0).
BLOCK1 = bytes.fromhex("4b4954490100000100000000000000073232416342643100000000000000000000000018000900000005000a01000408020004080300000a0800007f090100050c0c00080d0000090e0000100000007f090000000000000010000000000000001100000000000000120000000000000013000000000000001400000000000000150000000000000016000000000000001700000000000000180000000000000019000000000000001a000000000000001b000000000000000e0000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000")
BLOCK2 = bytes.fromhex("4b4954490100000000000000000000000000000000000000000000000000000000000018000900000005000a01000408020004080300000a0800007f090100050c0c00080d0000090e00001000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000ffaa007f00000000000000000000000000000000000000000000000000000000ffaa007f0000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000")
assert len(BLOCK1) == 256 and len(BLOCK2) == 256


def _check_name(n, what):
    if not (1 <= len(n) <= 8 and n.isascii() and all(c.isalnum() or c in "_-" for c in n)):
        raise ValueError(f"{what} {n!r}: 1-8 characters, letters, digits, _ or -")


def blocks(loc, pad):
    """Block 1 and block 2 for one location. pad: dict with optional keys
    a, b (sample names without .WAV), split (first velocity of layer b),
    pan (-4..4), sens (1..8), level (0..9), reverb (0..10), tune, note,
    mode ('mono'/'poly'), mute_group (0..)."""
    a, b = pad.get("a"), pad.get("b")
    b1, b2 = bytearray(BLOCK1), bytearray(BLOCK2)
    for blk in (b1, b2):
        blk[B1["version"]] = VERSION
        blk[B1["location"]] = 1 if a else 0          # 1: sample on the card
        blk[B1["level"]] = pad.get("level", 9)
        blk[B1["tune"]] = pad.get("tune", 0) & 0xff
        blk[B1["pan"]] = pad.get("pan", 0) & 0xff
        blk[B1["reverb"]] = pad.get("reverb", 0)
        blk[B1["note"]] = pad.get("note", NOTE[loc])
        blk[B1["mode"]] = MODES[pad.get("mode", "poly")]
        blk[B1["sens"]] = SENS[pad.get("sens", 4)]
        blk[B1["mute_group"]] = pad.get("mute_group", 0)
    b2[B2["vmin_a"]], b2[B2["vmax_a"]] = 0, 127
    b2[B2["vmin_b"]], b2[B2["vmax_b"]] = 0, 127
    for layer, name in (("a", a), ("b", b)):
        if name:
            _check_name(name, "sample")
            b2[B2["has_" + layer]] = 0xaa
            b2[B2["len_" + layer]] = len(name)
            d = B2["disp_" + layer]
            b2[d:d + 8] = name.upper().ljust(8).encode()
            o = B2["name_" + layer]
            b2[o:o + 8] = name.encode().ljust(8, b"\0")
        else:
            h = B2["has_" + layer]
            b2[h] = b2[h + 1] = 0xff
    if a and b:
        split = pad.get("split", 90)
        b2[B2["vmax_a"]] = split - 1
        b2[B2["vmin_b"]] = split
    return bytes(b1), bytes(b2)


def build(title, pads, fallback=None):
    """A whole kit. pads: {location: pad dict}. fallback: bytes of a kit the
    unit saved itself; its built-in fallback sounds are copied into every
    location, and locations not in pads are copied whole."""
    if not (1 <= len(title) <= 8 and title.isascii()):
        raise ValueError(f"title {title!r}: 1-8 ASCII characters")
    unknown = set(pads) - set(ORDER)
    if unknown:
        raise ValueError(f"unknown locations {sorted(unknown)}; use {ORDER}")
    if fallback is not None:
        parse(fallback)
    head = bytearray(HEADER)
    head[TITLE_LEN] = len(title)
    head[TITLE_OFF:TITLE_OFF + len(title)] = title.encode()
    one, two = [], []
    for i, loc in enumerate(ORDER):
        fb1 = fb2 = None
        if fallback is not None:
            fb1 = fallback[128 + 256 * i:128 + 256 * (i + 1)]
            fb2 = fallback[128 + 256 * (17 + i):128 + 256 * (18 + i)]
        if loc not in pads and fallback is not None:
            one.append(fb1); two.append(fb2)
            continue
        b1, b2 = blocks(loc, pads.get(loc, {}))
        if fb1 is not None:
            b1 = bytearray(b1)
            b1[B1["fallback"]:B1["fallback_end"]] = fb1[B1["fallback"]:B1["fallback_end"]]
            b1 = bytes(b1)
        one.append(b1); two.append(b2)
    data = bytearray(head + b"".join(one) + b"".join(two))
    data[8] = sum(data[9:]) % 256
    return bytes(data)


def parse(data):
    """{location: settings} from kit bytes; checks the header and checksum. sens is the level the unit shows for the byte, so a
    kit written with the old table here (1..8 as 15..22) reads back lower than it was asked for."""
    if len(data) != 128 + 256 * 34 or data[:4] != b"KITH":
        raise ValueError("not a SamplePad Pro kit file")
    if data[8] != sum(data[9:]) % 256:
        raise ValueError("kit checksum mismatch")
    out = {"_title": data[TITLE_OFF:TITLE_OFF + data[TITLE_LEN]].decode("ascii", "replace")}
    for i, loc in enumerate(ORDER):
        b1 = data[128 + 256 * i:128 + 256 * (i + 1)]
        b2 = data[128 + 256 * (17 + i):128 + 256 * (18 + i)]
        layer = lambda l: (b2[B2["name_" + l]:B2["name_" + l] + b2[B2["len_" + l]]].decode("ascii", "replace")
                           if b2[B2["has_" + l]] == 0xaa else None)
        out[loc] = dict(
            a=layer("a"), b=layer("b"),
            vel_a=(b2[B2["vmin_a"]], b2[B2["vmax_a"]]), vel_b=(b2[B2["vmin_b"]], b2[B2["vmax_b"]]),
            on_card=b1[B1["location"]] == 1, level=b1[B1["level"]],
            pan=b1[B1["pan"]] - 256 if b1[B1["pan"]] >= 0x80 else b1[B1["pan"]],
            reverb=b1[B1["reverb"]], note=b1[B1["note"]],
            mode={v: k for k, v in MODES.items()}.get(b1[B1["mode"]], b1[B1["mode"]]),
            sens=(b1[B1["sens"]] - 12) // 2,
            mute_group=b1[B1["mute_group"]],
            fallback=bytes(b1[B1["fallback"]:B1["fallback_end"]]).split(b"\0")[0].decode("ascii", "replace"))
    return out


if __name__ == "__main__":
    import json, sys
    for path in sys.argv[1:]:
        print(path)
        print(json.dumps(parse(open(path, "rb").read()), indent=1))
