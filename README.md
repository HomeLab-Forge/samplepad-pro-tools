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

The 0.3Z patch:

- sorts card kits by `KITS/ORDER.TXT` (`NAME=PRIORITY` lines), then by name;
- adds a play view: a 3x3 grid with the kit number and name, and per pad its
  drum role its last hit played (`Floor Tom`, from the sample name's code), its
  hit tempo (`118`, a running mean of the intervals between its hits, `0` when
  there is none or 3 s after the last hit; with the metronome on, the hit's
  offset from the nearest 8th note in ms instead, `+12` / `-34`, and the cell
  flashes inverted when a hit is out of time) and a bar of its last
  velocity, falling back to 0 over about a second,
  between a strip for Ext1 and Ext2 on top and, at the bottom, the hi-hat pedal
  tile (`OPN MID CLS`, each over its zone of the bar, with the stock pedal
  state inverted, the one the hi-hat sound uses, and a bar of how far the
  pedal is pressed, with ticks where the stock switches zones) and the kick (`Kick` and its tempo, then `Pedal` and the bar); Ext1 and Ext2 show the role and tempo, then the label and the bar. It is on after power-on and stays as the user leaves it: Left
  held then Down toggles it; Left and Right switch kits with it on; with the
  metronome on, the kit cell shows `BPM: n` and Up and Down change the
  tempo; Up+Right switches the metronome on or off on the home page, held
  opens the metronome page;
  arrows beside the kit number show where Left and Right can switch; while a
  kit loads nothing moves: the kit cell keeps its number and name and shows one
  bar for the whole kit on the BPM line, and every pad and strip keeps its role
  and label, shows in place of the tempo the layer loading now with a dot per
  20 % of its file (`A`, `A.` .. `A.....`, the letter in a fixed place) or, while
  waiting, a dot stepping across the same field, and its load progress in the
  velocity bar;
- makes the hi-hat pedal adjustable (VARIABLE): Options > Hi-Hat > Position
  Settings OPEN MIN and CLOSE MAX become points on the pedal's own travel
  (lowest steady reading = 0, steady rest = 127; defaults 100 / 20), applied
  at once, the sound included; the pedal bar moves as soon as the foot presses,
  with ticks at the two points; a reading of 250 or more (no pedal, or the rear
  switch on SWITCH, which reads 255) is never taken as the pedal, the rest point
  follows the pedal down after 5 s, and a change of the rear switch's mode
  calibrates afresh;
- follows the hi-hat pedal on whichever channel the stock runs it (the rear
  switch on VARIABLE: `OPN MID CLS` and a proportional bar; on SWITCH: `OPN` /
  `CLS` and a two-state bar);
- Up+Down (either order) switches a sensitivity boost on or off: every input
  triggers as if its sensitivity were 3 levels higher (at most 8), `S+` shows in
  the kit cell while it is on, kit switches keep it, saves store the kit's own
  values, and it is off after power-on; the home screen's `SENS:` shows the
  boosted level with a `+` (`SENS: 05+`) while it is on, edits and saves still
  change the kit's own value;
- with the grid on, Left and Right always switch kits, wherever the home
  screen's cursor was; with the metronome on, holding Up or Down keeps stepping
  the tempo (after 400 ms, then every 90 ms, faster after about 2 s);
- shows `N/A` in the grid for a card location with no sample on either layer;
- names built-in samples by role (`22AcBd1` Kick, `14AcHHOp` Hi-Hat, ...);
- sends a debug log as SysEx over USB MIDI (`firmware/spadlog.py` decodes it);
- shows `Base: LDSP V1.1.00 2025-02-27`, `Patch: HomeLab Forge V0.3Z` and `Src: HomeLab-Forge/samplepad-pro-tools` at start-up.

To install, copy `out/LDSP_UPD.DAT` and `out/LDSP2UPD.DAT` to the SD card's
root, hold Up + Left while switching the unit on, and press an arrow key when
asked. To undo it, flash the official files the same way.

Status: the build, the packaging and the emulator tests pass, and earlier
test builds booted on a real unit. 0.2A's log, from a real unit, showed why
earlier builds never sorted; 0.2E sorts card kits by ORDER.TXT on a
real unit (confirmed 2026-12-20). The play view works on the unit since 0.3E;
0.3Z is built and passes the emulator tests but has not run on the unit yet. Flash at your own risk.

Run the emulator tests with `pip install unicorn`, then
`python3 firmware/test_forge_patch.py out/LDSP_UPD.DAT`. Every screen, rendered
by the emulator, and every key combination with the tiles it changes are in
[docs/screens.md](docs/screens.md); `python3 firmware/render_docs.py
out/LDSP_UPD.DAT` renders them again. How the firmware and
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
