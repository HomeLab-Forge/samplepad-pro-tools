# SamplePad Pro kit files

Card kits live in `KITS/<NAME>.KIT` on the SD card, with their samples as
`<NAME>.WAV` in the card's root. File and sample names are at most 8
characters (FAT 8.3).

The layout comes from Ryan Bateman's
[samplepad-editor](https://github.com/LesserChance/samplepad-editor)
(`src/util/kitFile.js`, CC BY 4.0). The version byte and the sensitivity
encoding were read off kits a SamplePad Pro on firmware 1.1.00 saved itself,
and they differ from the editor's. `kits/kitfile.py` implements all of this.

## File

| Offset | Size | Content |
|---|---|---|
| 0 | 128 | Header: `KITH`, `00 80 00 00`, checksum at byte 8, `00 00 11` |
| 128 | 17 x 256 | Block 1 of each trigger location |
| 128 + 17 x 256 | 17 x 256 | Block 2 of each trigger location |

The total is 8832 bytes. The checksum is the low byte of the sum of every byte
from offset 9 to the end. The kit title shown on the unit is in the header: its
length at `0x47`, ASCII text from `0x48`.

Locations, in file order: `pad_01`..`pad_08`, `ext_1a`, `ext_1b`, `ext_2`,
`kick`, `hh_ope`, `hh_mid`, `hh_clo`, `hh_chk`, `hh_spl`.

## Block 1: sound settings

| Offset | Field | Values |
|---|---|---|
| `0x07` | Sample location | 1 = card, 0 = built-in |
| `0x0f`..`0x22` | Built-in fallback sound | name and index of the internal sample the unit uses when no card sample is set |
| `0x23` | Format version | `0x11` on firmware 1.1.00 |
| `0x29` | Level | 0..9 |
| `0x2d` | Tune | signed byte |
| `0x31` | Pan | signed byte, L negative |
| `0x35` | Reverb | 0..10 |
| `0x39` | MIDI note | factory: pad 1 49, pad 2 51, pad 3 48, pad 4 45, pad 5 46, pad 6 36, pad 7 38, pad 8 42 |
| `0x3d` | Mode | 0 = mono (a new hit cuts the previous one), 1 = poly |
| `0x41` | Sensitivity | 1..8 stored as `0x0f`..`0x16` |
| `0x49` | Mute group | 0 = none; pads in the same group cut each other (hi-hats) |

The editor's own encoding writes sensitivity in steps of three. A Pro on
1.1.00 reads those values wrongly: `0x0e` shows as 1 and the editor's 8 shows
as 0.

## Block 2: sample layers

Each pad has two layers, A and B, chosen by velocity.

| Offset | Field |
|---|---|
| `0x80` / `0xa0` | Layer A / B present: `aa`, or `ff ff` for none |
| `0x82`, `0x83` / `0xa2`, `0xa3` | Velocity range min, max |
| `0x87` / `0xa7` | Name length |
| `0x88` / `0xa8` | Display name, 8 characters, upper case, space padded |
| `0x90` / `0xb0` | File name without `.WAV`, zero padded |

A hit plays every layer whose range holds its velocity. With A at 0..89 and B
at 90..127, a soft hit plays A and a hard one plays B.

## Samples

16-bit PCM WAV. 44.1 kHz mono loads fastest, and the samples of one kit must
fit in 48 MB. `kits/mkkit.py` writes them that way.
