# samplepad-pro-tools

Tools for the Alesis SamplePad Pro: build card kits from your own samples,
and an experimental patch for the official firmware.

Unofficial. Not affiliated with or endorsed by Alesis or inMusic. "Alesis"
and "SamplePad" are their trademarks and are used here only to say which
device these tools are for.

## Kits

`kits/mkkit.py` builds a card kit from a JSON description and WAV files. It
prepares the samples (mono, 44.1 kHz, trimmed, levelled, 16-bit), writes the
`.KIT` file and reads it back to check it.

```
pip install numpy scipy
python3 kits/mkkit.py kits/example-kit.json /media/SDCARD
```

`kits/example-kit.json` shows every setting: two velocity layers per pad and
where they split, pan, sensitivity, mode, reverb, mute groups, level and
tail length. For the built-in fallback sounds and the external trigger inputs
to match a factory kit, copy a factory kit to the card on the unit and pass
its file with `--fallback`.

`kits/kitfile.py` reads and writes `.KIT` files.
`python3 kits/kitfile.py KITS/SOME.KIT` prints what a kit holds. The format
is in [docs/kit-format.md](docs/kit-format.md).

## Firmware patch (experimental)

`firmware/forge_patch.py` patches the official v1.1.00 update. It checks the
official files' SHA-256 sums first. No Alesis files are in this repository:
download the zip from Alesis yourself.

```
pip install keystone-engine capstone
python3 firmware/forge_patch.py alesis_samplepadpro_firmware1.1.00.zip out/
```

The 0.3D patch:

- sorts card kits by `KITS/ORDER.TXT` (`NAME=PRIORITY` lines), then by name;
- adds a play view: a 3x3 grid with the kit number and name, and per pad its
  sample's name, its last hit velocity (number and bar) and its sensitivity
  (battery). It is on
  once the home screen first draws after power-on; any key leaves it (that
  press does nothing else), and Left held, then Down, brings it back;
- sends a debug log as SysEx over USB MIDI (`firmware/spadlog.py` decodes it);
- shows `LDSP V1.1.00 FORGE0.3D` at start-up.

To install, copy `out/LDSP_UPD.DAT` and `out/LDSP2UPD.DAT` to the SD card's
root, hold Up + Left while switching the unit on, and press an arrow key when
asked. To undo it, flash the official files the same way.

Status: the build, the packaging and the emulator tests pass, and earlier
test builds booted on a real unit. 0.2A's log, from a real unit, showed why
earlier builds never sorted; 0.2E sorts card kits by ORDER.TXT on a
real unit (confirmed 2026-12-20). The play view does not show on the unit yet:
0.3B logs the toggles but never draws (see docs/history.md); 0.3D, which
draws from the main loop, is built and passes the emulator tests but has not
run on the unit yet. Flash at your own risk.

Run the emulator tests with `pip install unicorn`, then
`python3 firmware/test_forge_patch.py out/LDSP_UPD.DAT`. How the firmware and
the patch work is in [docs/firmware.md](docs/firmware.md). Every attempt so
far, and what the unit did with it, is in [docs/history.md](docs/history.md);
the git history holds the source of each build.

## Credits and licence

The `.KIT` layout and the block templates in `kits/kitfile.py` come from
[samplepad-editor](https://github.com/LesserChance/samplepad-editor) by Ryan
Bateman, licensed
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The format
version and sensitivity encoding were changed to match what a SamplePad Pro on
firmware 1.1.00 writes.

Everything else is under the MIT licence in [LICENSE](LICENSE).
