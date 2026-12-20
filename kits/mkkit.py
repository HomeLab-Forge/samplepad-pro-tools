#!/usr/bin/env python3
"""Build a SamplePad Pro card kit from a JSON description and WAV files.

Usage:
    python3 mkkit.py KIT.json CARD_DIR [--fallback SAVED.KIT]

Writes CARD_DIR/<sample>.WAV for every layer that names a "wav", then
CARD_DIR/KITS/<file>.KIT, and reads the kit back to check it. CARD_DIR can be
the SD card itself or a folder you copy to it.

--fallback takes a kit the unit saved itself (copy one of its factory kits to
the card and take its .KIT). Its built-in fallback sounds are copied into
every location, and the locations your JSON leaves out are copied whole. Without
it, unused locations are left empty.

Audio: each sample is mixed to mono (unless "mono": false), resampled to
44.1 kHz (needs scipy when the source rate differs), cut where it has fallen
"floor_db" below its peak (or at "max_seconds"), and written as 16-bit WAV.
The tail is faded out with a raised cosine from the point where the sound has
fallen "fade_from_db" below its peak, over at least "min_fade_ms". The hard take
(layer b) peaks at "peak_db"; the soft take (layer a) is set "soft_db" below the
hard one, compared over the first 100 ms of each hit, and never above "peak_db".

See example-kit.json for the format.
"""
import argparse, json, os, sys, wave
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kitfile

AUDIO = {"mono": True, "rate": 44100, "floor_db": -60.0, "fade_from_db": -40.0,
         "min_fade_ms": 150.0, "soft_db": -6.0}
PAD_AUDIO = ("peak_db", "max_seconds")
KIT_LIMIT_MB = 48


def read_wav(path):
    with wave.open(path) as w:
        ch, sw, rate, n = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()
        raw = w.readframes(n)
    if sw == 2:
        x = np.frombuffer(raw, "<i2").astype(np.float64) / 32768.0
    elif sw == 3:
        b = np.frombuffer(raw, np.uint8).reshape(-1, 3).astype(np.int32)
        v = b[:, 0] | (b[:, 1] << 8) | (b[:, 2] << 16)
        x = np.where(v >= 1 << 23, v - (1 << 24), v).astype(np.float64) / float(1 << 23)
    elif sw == 4:
        x = np.frombuffer(raw, "<i4").astype(np.float64) / float(1 << 31)
    else:
        raise ValueError(f"{path}: {sw * 8}-bit WAV is not supported")
    return x.reshape(-1, ch), rate


def prepare(path, audio, max_seconds):
    x, rate = read_wav(path)
    if audio["mono"]:
        x = x.mean(axis=1, keepdims=True)
    if rate != audio["rate"]:
        try:
            from scipy.signal import resample_poly
        except ImportError:
            sys.exit(f"{path} is {rate} Hz; install scipy to resample it to {audio['rate']} Hz")
        from math import gcd
        g = gcd(audio["rate"], rate)
        x = resample_poly(x, audio["rate"] // g, rate // g, axis=0)
        rate = audio["rate"]
    m = np.abs(x).max(axis=1)
    if m.max() > 0:
        # envelope: the loudest point from here to the end, so it only falls
        envelope = np.maximum.accumulate(m[::-1])[::-1]
        end = int(np.nonzero(envelope > m.max() * 10 ** (audio["floor_db"] / 20))[0][-1]) + 1
        if max_seconds:
            end = min(end, int(max_seconds * rate))
        start = int(np.nonzero(envelope > m.max() * 10 ** (audio["fade_from_db"] / 20))[0][-1])
        start = min(start, end - int(audio["min_fade_ms"] / 1000 * rate))
        start = max(start, 0)
        x = x[:end].copy()
        n = end - start
        if n > 0:
            x[start:] *= (0.5 + 0.5 * np.cos(np.linspace(0, np.pi, n)))[:, None]
    return x, rate


def hit_rms(x, rate):
    """RMS over the first 100 ms from the onset (where it first reaches 10% of peak)."""
    m = np.abs(x).max(axis=1)
    if m.max() == 0:
        return 0.0
    on = int(np.argmax(m > m.max() * 0.1))
    seg = x[on:on + int(0.1 * rate)]
    return float(np.sqrt((seg ** 2).mean()))


def write_wav(path, x, rate, gain):
    y = np.clip(np.round(x * gain * 32767), -32768, 32767).astype("<i2")
    with wave.open(path, "wb") as w:
        w.setnchannels(y.shape[1]); w.setsampwidth(2); w.setframerate(rate)
        w.writeframes(y.tobytes())


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("kit_json")
    ap.add_argument("card_dir")
    ap.add_argument("--fallback", help="a .KIT the unit saved itself")
    args = ap.parse_args()

    spec = json.load(open(args.kit_json))
    here = os.path.dirname(os.path.abspath(args.kit_json))
    audio = dict(AUDIO, **spec.get("audio", {}))
    defaults = spec.get("defaults", {})
    kitname = spec["file"]
    kitfile._check_name(kitname, "kit file")
    os.makedirs(os.path.join(args.card_dir, "KITS"), exist_ok=True)

    pads, written = {}, {}
    for loc, p in spec["pads"].items():
        p = dict(defaults, **p)
        layers = {l: p[l] for l in ("a", "b") if p.get(l)}
        takes = {}
        for l, layer in layers.items():
            name = layer["name"]
            kitfile._check_name(name, "sample")
            if "wav" in layer:
                src = os.path.join(here, layer["wav"])
                if name in written and written[name] != src:
                    sys.exit(f"sample name {name} is used for two different files")
                takes[l] = (name, src, *prepare(src, audio, p.get("max_seconds")))
        if takes:
            target = 10 ** (p.get("peak_db", -1.0) / 20)
            gains = {l: target / max(np.abs(t[2]).max(), 1e-9) for l, t in takes.items()}
            if "a" in takes and "b" in takes:
                (_, _, xa, ra), (_, _, xb, rb) = takes["a"], takes["b"]
                ha, hb = hit_rms(xa, ra), hit_rms(xb, rb)
                if ha > 0:
                    soft = gains["b"] * hb / ha * 10 ** (audio["soft_db"] / 20)
                    gains["a"] = min(soft, gains["a"])
            for l, (name, src, x, rate) in takes.items():
                gain = gains[l]
                if name not in written:
                    write_wav(os.path.join(args.card_dir, name + ".WAV"), x, rate, gain)
                    written[name] = src
                    print(f"{name + '.WAV':13} {len(x) / rate:5.2f} s  gain {20 * np.log10(gain):+5.1f} dB")
        pad = {k: v for k, v in p.items() if k not in ("a", "b") + PAD_AUDIO}
        pad.update({l: layer["name"] for l, layer in layers.items()})
        pads[loc] = pad

    names = {n for p in pads.values() for n in (p.get("a"), p.get("b")) if n}
    mb = 0
    for n in names:
        f = os.path.join(args.card_dir, n + ".WAV")
        if os.path.exists(f):
            mb += -(-os.path.getsize(f) // (1024 * 1024))
        else:
            print(f"note: {n}.WAV is not in {args.card_dir}; the kit expects it on the card")
    if mb > KIT_LIMIT_MB:
        sys.exit(f"{kitname}: {mb} MB of samples, over the {KIT_LIMIT_MB} MB a kit can load")

    fallback = open(args.fallback, "rb").read() if args.fallback else None
    data = kitfile.build(spec.get("title", kitname), pads, fallback)
    path = os.path.join(args.card_dir, "KITS", kitname + ".KIT")
    open(path, "wb").write(data)
    got = kitfile.parse(open(path, "rb").read())
    for loc, p in pads.items():
        g = got[loc]
        assert (g["a"], g["b"]) == (p.get("a"), p.get("b")), (loc, g)
        for k in ("pan", "sens", "level", "reverb", "mode", "mute_group", "note"):
            if k in p:
                assert g[k] == p[k], (loc, k, g[k], p[k])
    print(f"KITS/{kitname}.KIT  {len(data)} bytes, {len(names)} samples, {mb} MB, checked")


if __name__ == "__main__":
    main()
