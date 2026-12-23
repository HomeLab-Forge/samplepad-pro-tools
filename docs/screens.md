# Screens and keys (0.3Z)

What the HomeLab Forge firmware shows on the SamplePad Pro's 240x120 LCD, and
which keys do what. Every picture here is rendered by the emulator from the
0.3Z build: the patch's own drawing code runs on a set state, and the
framebuffer is written out, scaled 3x. Nothing is drawn by hand. The kit and
its sample names are demo data.

To render them again for a new build:

```
pip install unicorn capstone
python3 firmware/render_docs.py out/LDSP_UPD.DAT
```

`firmware/render_docs.py` runs the emulator tests first and stops if any
fail, then writes the PNGs to `docs/img/`. How each part works is in
[firmware.md](firmware.md).

## Screens

### Start-up

![Start-up banner](img/start.png)

While the unit starts, the stock `Firmware` screen shows three lines: the
official firmware version the patch is based on, the patch name and version,
and where the source lives. The grid comes on after this screen, by itself.

### The grid, idle

![The grid, idle](img/grid-idle.png)

The play view. The kit cell in the middle of the top row shows the kit number
and name, inverted. Around it, the eight pads: pad 1, kit, pad 2 on top, pads
3 to 5 and 6 to 8 below. Each pad cell shows on line 1 the drum role of its
sample (from the sample name's code: `SM_CRS_A` reads `Crash`) and its hit
tempo, and on line 2 a bar of its last velocity.

The top strips are Ext1 and Ext2: the role and the tempo, then the label and
the velocity bar. The bottom strips are the hi-hat pedal tile and the kick.
With no hits yet every tempo reads `0` and every bar is empty.

| Tile | |
|---|---|
| Kit cell | ![Kit cell](img/tile-kit.png) |
| Pad cell | ![Pad cell](img/tile-pad.png) |

### While a kit loads

![Grid while a kit loads](img/loading.png)

Nothing moves while a kit loads, and every cell keeps its layout. The kit cell
keeps its number and name, drops the arrows, and shows one bar for the whole
kit on its third line. Pads already loaded look as usual. The pad being
loaded shows, in place of its tempo, the layer loading now (`A` or `B`) with
one dot per 20 % of the file; its bar is its load progress. Pads still to load
show a single waiting dot that steps across the same field, at a different
place on each neighbour.

| Tile | |
|---|---|
| Kit cell, loading | ![Kit cell loading](img/tile-kit-loading.png) |
| Pad being loaded (layer A, 60 % of its file) | ![Pad being loaded](img/tile-pad-loading.png) |
| Pad waiting | ![Pad waiting](img/tile-pad-waiting.png) |

The progress dots on one pad, at 0, 20, 40, 60, 80 and 100 % of its file. The
letter stays in place:

![0 %](img/tile-pad-loading-0.png) ![20 %](img/tile-pad-loading-20.png) ![40 %](img/tile-pad-loading-40.png)
![60 %](img/tile-pad-loading-60.png) ![80 %](img/tile-pad-loading-80.png) ![100 %](img/tile-pad-loading-100.png)

The trigger inputs load after the pads. Here the pads are in and Ext1 is at
75 %; Ext2, the kick and the hi-hat wait.

![Grid while the trigger inputs load](img/loading-ext.png)

![Ext1 loading](img/tile-ext1-loading.png)

### After hits

![Grid after hits](img/hits.png)

Each hit sets the bar of its pad or strip to its velocity. The bars fall back
to empty over about a second. Two or more hits less than 3 s apart give a hit
tempo in BPM, a running mean of the intervals (`120` on Crash, `96` on Snare).
A single hit reads `0`, and so does a pad 3 s after its last hit. A value
outside 30..300 also reads `0`.

| Tile | |
|---|---|
| Pad after hits at 120 BPM | ![Pad after hits](img/tile-pad-hit.png) |
| Ext1 | ![Ext1 after hits](img/tile-ext1-hit.png) |
| Kick | ![Kick after hits](img/tile-kick-hit.png) |

### Metronome on

![Grid with the metronome on](img/metronome.png)

With the metronome on, the kit cell shows `BPM: 96` on its third line, with an
up arrow while the tempo is below 280 and a down arrow while it is above 30.
Each hit then shows its offset from the nearest 8th note in ms instead of the
hit tempo: `+10` is late, `-8` early. A hit more than 30 ms off (or more than
20 % of an 8th at fast tempos) is out of time: its cell flashes inverted for
about 150 ms, with the bar still readable. The offset stays after the flash.

| Tile | |
|---|---|
| Kit cell, 96 BPM | ![Kit cell, metronome on](img/tile-kit-metronome.png) |
| Pad 10 ms late, in time | ![Pad late](img/tile-pad-late.png) |
| Pad 40 ms late, flashed | ![Pad flashed](img/tile-pad-flash.png) |
| At 30 BPM: up arrow only | ![30 BPM](img/tile-kit-bpm-30.png) |
| At 280 BPM: down arrow only | ![280 BPM](img/tile-kit-bpm-280.png) |

### S+ on

![Grid with S+ on](img/boost.png)

While the sensitivity boost is on, `S+` shows at the bottom left of the kit
cell. It is not drawn while the kit bar is on that line.

![Kit cell with S+](img/tile-kit-boost.png)

### N/A

![Grid with N/A](img/na.png)

A card location with no sample on either layer reads `N/A` in place of its
role. Here pad 3, Ext1 and Ext2 have none. A built-in sample keeps its stock
name and role. The kick strip keeps its `Kick` label.

| Tile | |
|---|---|
| Pad | ![Pad N/A](img/tile-pad-na.png) |
| Ext1 | ![Ext1 N/A](img/tile-ext1-na.png) |
| Ext2 | ![Ext2 N/A](img/tile-ext2-na.png) |

### Hi-hat pedal tile

![Grid with the pedal half pressed](img/pedal-variable.png)

The bottom left tile follows the hi-hat pedal. With the rear switch on
VARIABLE, line 1 reads `OPN MID CLS`, each label over its zone of the bar, and
the zone the stock uses for the hi-hat sound is inverted. Line 2 is a bar of
how far the pedal is pressed, with ticks where the stock switches zones: the
Options > Hi-Hat > Position Settings, OPEN MIN and CLOSE MAX, as points on the
pedal's own travel.

| State | VARIABLE |
|---|---|
| Open, at rest | ![OPN](img/tile-hihat-opn.png) |
| Half pressed | ![MID](img/tile-hihat-mid.png) |
| Closed | ![CLS](img/tile-hihat-cls.png) |

With the rear switch on SWITCH the tile shows only `OPN` and `CLS`, the state
inverted, and a bar that is empty when open and full when closed, with no
ticks.

| State | SWITCH |
|---|---|
| Open | ![SWITCH open](img/tile-hihat-switch-opn.png) |
| Closed | ![SWITCH closed](img/tile-hihat-switch-cls.png) |

### Kit arrows

The arrows beside the kit number show where Left and Right can switch: Left
while the number is above 1, Right before kit 10, and past it while the card
has later kits.

| Kit | |
|---|---|
| Kit 1: Right only | ![Kit 1](img/tile-kit-first.png) |
| Kit 16, card kits after it: both | ![Kit 16](img/tile-kit.png) |
| Kit 10, no card kits: Left only | ![Kit 10, built-in last](img/tile-kit-builtin-last.png) |
| Kit 20, the last card kit: Left only | ![Kit 20](img/tile-kit-last.png) |

## Hotkeys

The four keys are Up, Down, Left and Right. "A+B" means hold A, then press B.
The grid's own keys act on the home page; on any other page (Options,
the metronome page, ...) the keys do what the stock firmware does, except
Up+Down and Left+Down.

| Keys | Where | Effect |
|---|---|---|
| Left+Down | any page, grid on or off | Grid on or off. With the grid off the stock home screen comes back. The choice stays until the next Left+Down; the grid is on after power-on. |
| Left / Right (click) | grid on | The previous / next kit, wherever the home screen's cursor was. Not while a kit loads. |
| Up+Right, short (either order) | home page, grid on or off | Metronome on or off, once both keys are up. |
| Up+Right, held | home page | The stock metronome page (as Options > Metronome). |
| Up / Down (click) | grid on, metronome on | Tempo +1 / -1 BPM, 30..280. With the metronome off they do nothing. |
| Up / Down (held) | grid on, metronome on | The tempo keeps stepping: after 400 ms, then every 90 ms, every 40 ms after 18 steps. |
| Up+Down (either order) | any page, grid on or off | Sensitivity boost on or off: every input triggers as if its sensitivity were 3 levels higher, at most 8. Off after power-on. |

Stock combinations are left alone. With the grid on, it is cleared before the
stock acts, so the page it opens starts on a clean screen:

| Keys | Effect (stock) |
|---|---|
| Up+Left, held | The Options menu. Held while switching the unit on: the firmware update. |
| Down+Right, held | Save. Saves store the kit's own sensitivities, never the boosted ones. |

### Left+Down: grid on or off

![The grid](img/grid-idle.png)

From the stock home screen, Left+Down brings up the grid; Left+Down again
returns to the stock screen. Left's own press still passes to the page. The
stock home screen is drawn by the stock firmware and is not
rendered here.

### Left / Right: switch kits

| Before | After Right |
|---|---|
| ![Kit 16](img/key-lr-before.png) | ![Kit 17](img/key-lr-after.png) |

The click goes to the stock kit handler, and the grid redraws with the new
kit. The velocities go back to 0. Since 0.3Z the patch first moves the home
screen's cursor to the kit field, so Left and Right switch kits even when the
cursor was on another field. While a kit loads they do nothing, as in the
stock firmware.

### Up+Right: metronome

| Before | After a short Up+Right |
|---|---|
| ![Metronome off](img/key-ur-before.png) | ![Metronome on](img/key-ur-after.png) |

A short Up+Right switches the metronome on or off once both keys are up, the
way the metronome page's SWITCH field does. The BPM line comes and goes with
it. Held, Up+Right opens the stock metronome page instead and switches
nothing.

### Up / Down: tempo

| Before | After one Up click |
|---|---|
| ![96 BPM](img/key-up-before.png) | ![97 BPM](img/key-up-after.png) |

| Before | After Up held for 1 s |
|---|---|
| ![100 BPM](img/key-uphold-before.png) | ![107 BPM](img/key-uphold-after.png) |

With the metronome on, each Up or Down click steps the tempo by 1 through the
stock tempo routines. Held, the tempo starts repeating after 400 ms, every
90 ms, and every 40 ms after 18 steps: a 1 s hold from 100 gives 107. Only a
lone Up or Down repeats, so Up+Down and Up+Right never step the tempo. The
tempo is the stock global setting, not part of the kit.

### Up+Down: sensitivity boost

| Before | After Up+Down |
|---|---|
| ![S+ off](img/key-ud-before.png) | ![S+ on](img/key-ud-after.png) |

Up+Down switches the boost as soon as both keys are down; the next switch
needs both keys up first. `S+` shows in the kit cell while it is on. Kit
switches keep it.

With the grid off, the stock home screen's `SENS:` field shows the boosted
level with a `+` while it is on. Edits and saves still change the kit's own
value:

| Boost off | Boost on |
|---|---|
| ![SENS: 02](img/key-ud-sens-off.png) | ![SENS: 05+](img/key-ud-sens-on.png) |
