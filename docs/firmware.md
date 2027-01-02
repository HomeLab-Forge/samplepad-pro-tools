# Firmware notes and the patch (1.0RC8)

These notes cover the official v1.1.00 update
(`alesis_samplepadpro_firmware1.1.00.zip` from Alesis). Addresses are in the
ARM app's own address space. Nothing here is official, and the patch is
experimental.

The sections from 0.2E to 1.0RC8 below say what each build added and why, in
the order they were made. A later section can replace what an earlier one says.
The source describes the present code.

## The source

`firmware/forge_patch.py` is the command; it also gives tools and tests every
name of the modules (`import forge_patch as B`). The patch itself is in
`firmware/forge/`:

| Modules | What they hold |
|---|---|
| `version` | the build number and name, set here only |
| `stock` | addresses and constants of the stock firmware |
| `state`, `protocol` | the patch's RAM blocks and their fields; SysEx commands, status codes, events, log tags |
| `tuning`, `layout` | windows, fades, curves, hold times; where things are drawn |
| `font`, `icons`, `roles`, `lessondata` | font, bitmaps, sample name to drum role, lesson words and menu texts |
| `startup`, `mainloop`, `keys` | start-up screen, ORDER.TXT, start-up kit; the main loop's pass; the play view's keys |
| `hits`, `sensitivity`, `pedal` | velocity curve, hit tempo, place on the metronome's grid; S+; the hi-hat pedal |
| `metronome`, `metronome_menu` | clicks, accent, drop-out, drift; the settings on the stock page |
| `kitlock`, `panmirror`, `backlight` | Left + Right held and short; the pad LEDs |
| `playview`, `titles`, `loading`, `draw` | the tiles, what they say, load progress, the drawing routines |
| `lessons`, `training_control`, `training_run`, `training_screens` | lesson files; entering and starting; clock, scoring, graduation; the screens |
| `sysex_input`, `sysex_commands`, `sysex_controls`, `sysex_messages`, `sysex_events` | receiving, the handlers, what they reach, replies, hit stream and events |
| `usblog`, `testhooks`, `usbdrive` | the debug log; injected keys and the screen dump; USB storage mode by command |
| `asm`, `hooks`, `image` | assembler helpers, literal pools and checks; the changed sites of the stock; the build |

The first five rows are data and import no code module. A code module holds
fragments of Thumb-2 source that refer to each other by label; `image.py` lists
the fragments in address order and assembles them as one text. The order
matters: short branches and literal pools must reach.

## The update files

`LDSP_UPD.DAT` and `LDSP2UPD.DAT` carry the same ARM app. They differ only in
the 16 MB data part, which is probably the built-in sounds for two hardware
variants.

| Offset | Content |
|---|---|
| `0x000` | Header record 0 (128 bytes): `ALESIS`, `SAMPLE PAD PRO`, version |
| `0x080` | Record 1: the ARM app. At `+0x70`: offset, length, 32-bit byte sum |
| `0x100` | Record 2: the data part, same fields |
| `0x180` | ARM app (`0x36000` bytes) |
| ... | Data part, then two `.ini` files |

Each record stores at `+0x7c` the 32-bit sum of its first `0x7c` bytes. Each
part's sum is the plain 32-bit sum of its bytes. There is no encryption and no
signature: `firmware/sppack.py` rebuilds both official files byte for byte.

The updater (hold Up + Left while switching on) is in a 40 KB bootloader below
the app, which an update never rewrites. Flashing the official files the same
way restores the stock firmware.

## Memory

| Range | Use |
|---|---|
| `0x0000A000`.. | The app (linked here, above the bootloader) |
| `0x38E52`..`0x40000` | Zero padding, free for new code (0.9 uses `0x38F00`..`0x3E69C`, see **Code space** under 0.9) |
| `0x10000000`..`0x1000FE20` | Main SRAM: data, then the stack, which starts at `0x1000FE20` and grows down |
| `0x1000FE20`..`0x10010000` | Unused by the firmware: log state and send buffer (`0x1000FE20`; 0.4: the start-up kit in its last word, `0x1000FE3C`; 0.3Z: sends 32 bytes, `SARR`, the boost flags, the pedal mode and calibration and the tempo repeat in the last 32, `0x1000FE60`), play view state (`0x1000FE80`, 48 bytes), hit state (`0x1000FEB0`, 64 bytes, 0.3O), log ring (`0x1000FEF0`, 67 packets; 68 before 0.4), kit lock (`0x1000FFFC`, 4 bytes, 0.4). The stack starts below `0x1000FE20` (the vector table's initial SP) |
| `0x20000000`..`0x20000048` | Peripheral SRAM, unused by the firmware (no code, literal, pointer table or scatter-load region reaches it): 0.5's pad backlight state |
| `0x20000100`..`0x20000C64` | Peripheral SRAM: 0.6's MIDI control state (SysEx buffers, reply ring, hit queue, metrics) |
| `0x20000C64`..`0x20000C74` | Peripheral SRAM: 0.8's pan mirror state (on, pans to send, the Left+Right press time, the engine message) |
| `0x20000C74`..`0x20001674` | Peripheral SRAM: 0.9's training state (mode, lesson clock, counters, guide levels, hit ring, the lesson list and the parsed lesson) |
| `0x20001674`..`0x200017D4` | Peripheral SRAM: 0.10's test hook state (injected keys, the hit event, the screen dump and its band message) |
| `0x200017D4`..`0x200025E4` | Peripheral SRAM: 0.10A's copy of the framebuffer a screen dump sends from |
| `0x20002800`..`0x20003610` | Peripheral SRAM: the picture buffer (1.0RC8): the view and the training screens are drawn here, and what differs is copied to the framebuffer |
| `0xA0000000`..`0xA0000E10` | SDRAM: the 240x120 framebuffer, 15 bands of 240 bytes, one byte = 8 vertical pixels (bit 0 = top) |
| `0xA00D1300`..`0xA00D3580` | SDRAM: the buffer every 8832-byte kit file is read into |

Don't keep anything in the kit buffer: the next kit load overwrites it. Builds
0.1A to 0.1C kept their ORDER.TXT record there, and that is why they never
sorted.

## Routines used by the patch

| Address | What it does |
|---|---|
| `0x1E8B0` | Read from a card file: `(first cluster, offset, dest, len, [sp] = size)`, returns 0 on success |
| `0x1EE58` | Open and scan `C:/KITS` |
| `0x22AAA`, `0x229CC`, `0x227D6` | Directory scan: per entry; allocate and append; insertion sort by name (`0x227D6(list, dirinfo)`, called only from `0x22C54`) |
| `0x22CF6` | In the scan: `cmp r5,#3; bge` skips everything that is not a folder, WAV or KIT |
| `0x2DA96` | USB-MIDI output tick, called once per main-loop pass at `0xDDCE` |
| `0xF2F4` | Write to a USB endpoint: `(ep, buf, len)`; copies the bytes into the controller at once |
| `0x2DE6A`, `0x2DE54` | Disable, enable an NVIC interrupt (24 = USB) |
| `0x10000B38` | USB-MIDI IN busy flag, cleared when the host takes the packet |

The kit list lives in `dirinfo = *(0x10005DEC + 0x218)`. List 2 is the card
kits: its count is at `+0x108`, head at `+0x10E`, tail at `+0x114`, and the
entries are 44 bytes each from `+0x158` (`+0x0D` display name, `+0x28` prev,
`+0x2A` next). Built-in kits are 1..10, card kits follow from 11.

The normal main loop (`0xDDBA`..`0xDE12`) calls the card check (`0x26ED6`) on
every pass. USB storage mode runs its own loop (`0x16172`, in the page's entry
`0x1608E`), so code called from the main loop never runs during a card
transfer. (`0x2F768` is the loop of the factory test mode, which the unit
enters when port 3 reads `0x06` in bits 16..23 at power-on, `0x2F712`. Until
1.0RC2 these notes took it for the USB storage loop.)

## What 0.2E changes

Five hook sites, each checked against the official bytes before patching:

| Site | Original | Now |
|---|---|---|
| `0x22CF6` | type test in the scan | `capture`: remembers where `KITS/ORDER.TXT` is |
| `0x1F038`, `0x21662` | `bl 0x1EE58` | `post`: scan, log P and S, ask for a dump |
| `0x22C54` | `bl 0x227D6` | `inshook`: insert, and log when list 2 starts a rebuild |
| `0xDDCE` | `bl 0x2DA96` | `flush`: stock tick; after a rebuild, sort list 2 by ORDER.TXT and dump it; send queued log packets |

The start-up text reads `LDSP V1.1.00 FORGE0.2E`.

0.2A sorted inside `post`. Its log on the unit showed why that never worked:
`post` runs while the card kit list is still empty (the mount clears it and
the scan fills it later, from the main loop), and its ORDER.TXT read failed
every time. 0.2B sorts from `flush` instead, on the first main-loop pass after
a rebuild, when the list is complete, and logs the read's result (`E`).

0.2B's log showed the read refused with result 10 on every try. That is the
file-command gate (`0x248F2`, `0x22738`): it refuses a request while the card
layer is busy, before queuing anything. The read itself is synchronous (the
kit loader calls it in a loop and uses the data at once). 0.2C keeps
ORDER.TXT pending while the result is 10 and tries again on each main-loop
pass, up to 60000 passes; the dump waits for the sort.

On the unit, 0.2C was refused for all 60000 passes and gave up. 0.2D is a
diagnostic build: when the read is first refused it logs the card drive
state (`0x100070FD`, must be 2) and the file system state (`0x100070E9`,
refused at 2, 3, 6, 8) as `G`. It also wraps the firmware's own four kit
file reads (`0x18AE0`, `0x1EBA8`, `0x1ED6E`, `0x21CE6`) and logs each one's
result and the same two states as `K`, to show which state lets a read
through.

0.2D's log: the ORDER.TXT read was refused with drive state 2 and file system
state 0, exactly the state in which all 18 kit file reads of a kit change
succeeded. Result 10 was not "busy". The read was given the file size (97) as
its total and asked for a 512-byte chunk; the kit loader always passes a
total at least as large as its chunks (`0x2300` for an `0x2280`-byte file).
0.2E passes a total of 512 and cuts the text at the file size.

### ORDER.TXT

`KITS/ORDER.TXT`, one kit per line:

```
SALAMNDR=1
SMDRUMS=2
TR808=3
```

The name is the kit's file name without `.KIT`, in any case. Priorities run
from 1 to 254. Card kits sort by priority, then by name, and kits not listed
come last. A missing, empty or unreadable file leaves the stock order. Only
the first 511 bytes are read.

Card kits are still only sorted among themselves.

**0.5 drops the sort.** With `@LOCK=NAME` picking the start-up kit, an order of
the card kits made no sense any more. `NAME=PRIORITY` lines are ignored, and
the card kits keep the stock order: the scan inserts each one with `0x227D6`,
an insertion sort by `strcmp` (`0x3007C`) on the entry's name (`+0x0D`, the
kit file name without `.KIT`, upper case as FAT stores it). So card kits run
by file name in byte order: digits before letters, `_` after `Z`. Kit
numbers on the unit change accordingly (card kits from 11 in that order).
`ORDER.TXT` is still captured and read the same way, once a boot, for its
`@LOCK` line (see 0.4); after that the record is dropped unread.

The read goes through the firmware's own file read (`0x1E8B0`) with the
file's first cluster as the handle, the same value the firmware's open
command (`0x24942`, command `0x1A`) returns for a kit file.

### Debug log

Events go out as SysEx on the unit's USB MIDI port:

```
F0 7D 53 seq tag a2 a1 a0 b2 b1 b0 F7        a, b: 16-bit values, 7 bits per byte
F0 7D 53 seq 4E idx c0 c1 c2 c3 c4 c5 c6 c7 F7   a kit name ('N')
```

`7D` is the non-commercial manufacturer ID. `seq` counts 1..127 and wraps.

| Tag | Meaning | a | b |
|---|---|---|---|
| `B` | first pass of the main loop | version (`0x0320`) | events dropped so far |
| `C` | ORDER.TXT seen in a scan | first cluster | size |
| `P` | sort step starting | status | card kits |
| `S` | sort step done | status | card kits |
| `R` | the card kit list started a rebuild | 1 | head entry |
| `D` | list dump follows | card kits | head entry |
| `E` | ORDER.TXT read accepted or given up | read result (0 = ok, 10 = card busy) | passes spent waiting for the card |
| `G` | ORDER.TXT read first refused | drive state | file system state |
| `K` | a kit file read by the firmware | read result | drive state << 8 \| file system state |
| `N` | one card kit, in list order | index | name |
| `I` | a key event at the dispatcher | type \| key << 8 | bytes 2, 3 |
| `J` | the same event, continued | bytes 4, 5 | bytes 6, 7 |
| `V` | the play view toggled by a key | 1 on, 0 off | type \| key << 8 |
| `W` | once per `0x10006030` tick while the view is on (0.3D) | grids drawn since the last `W` | view checks since the last `W` |
| `X` | follows `W` | dirty mask as the last check found it | first framebuffer byte \| latch << 8 |
| `L` | the kit's load flag (`*kit + 8`: 2 loading, 3 done) changed (0.3E) | old \| new << 8 | kit number |
| `M` | the sample loader moved on while the flag is 2 (0.3E) | input \| layer << 8 | chunks in the file now loading (`0x10000354`) |
| `Q` | once a `0x10006030` step while the metronome is on (0.3P) | clicks seen since the last `Q` | ticks between the last two clicks (0 since 0.3Q) |
| `H` | the stock pedal state changed (0.3Q; 0.3N: our zone) | raw reading (`0x1000094D`) \| state << 8 (0 open, 1 mid, 2 closed) | smallest (0) \| largest raw seen << 8 |
| `Z` | a pad in HAT mode played a hi-hat location, on a change (0.3R) | pad number | input (12..16) |
| `A` | the sensitivity boost switched (0.3V) | 1 on, 0 off | 0 |
| `k` | the kit lock switched (0.4) | 1 locked, 0 unlocked | kit number (1-based) |
| `@` | an `@LOCK=` line in ORDER.TXT, parsed after the first sort (0.4) | 1 found, 2 not in the kit list | kit number (1-based), 0 |
| `#` | the start-up kit's outcome (0.4) | 1 selected and locked, 0 gave up (10 s), 2 another kit before its load ended | kit number (1-based) |
| `F` | the hi-hat pedal mode, 2 s after a fresh state and on each change (0.3W) | 1 VARIABLE, 0 SWITCH | the pedal's state byte - `0x10000600` |
| `Y` | once a boot, when the default view comes on (0.3Q); 0.3U: also each time the largest raw gives new thresholds | Position Settings OPEN \| CLOSE << 8 (`0x10000455`, 0..127); 0.3U: `0xFF00` \| the largest raw; 0.3X: the steady rest reading; 0.3Y: rest \| low << 8 | raw thresholds open \| closed << 8 (`0x1000045D`) |

Status: `0x30` captured, `0x31` record found, `0x32` read failed, `0x33`
read, `0x34` list checked, `0x39` sorted (before 0.5), `0` nothing captured.

0.9 sends `B`, `C`, `P`, `S`, `R`, `E`, `k`, `@`, `#`, `m` and `t` and the 0.6
replies, events and hits. The code-space cleanup in 0.9 dropped the 0.2 to
0.3 diagnostics: `D` and `N` (the kit list dump), `G`, `K`, `I`, `J`, `V`,
`W`, `X`, `L`, `M`, `Q`, `H`, `Z`, `A`, `F`, `Y`, and `T` and `U` (tempo and
Up+Right, which only `spadlog.py` listed). The table keeps them for logs from
older builds; 0.6's events report the same switches (kit, lock, S+, view,
metronome, tempo, pedal mode).

Up to 0.9 before the cleanup, a dump followed the first pass, every rebuild and every sort. Events queue in an
67-packet ring (84 before 0.3O, 68 before 0.4), so they are kept from before USB is up. When the ring is full,
new events are dropped and counted. The first batch is lost if the host has
not set up the USB connection yet.

Capture and decode on Linux:

```
amidi -l
amidi -p hw:3,0,0 -d | python3 -u firmware/spadlog.py | tee log.txt
```

## What 0.3 adds: the play view

A 3x3 grid of 80x40-pixel cells: pad 1, the kit, pad 2 on top, pads 3 to 5
and 6 to 8 below. A pad cell shows the name of layer A's sample top left (at
most 9 characters, trailing spaces cut, upper case), the sensitivity top right
as a 20-pixel battery of 4 segments (two levels each: an odd level shows its
last segment half filled, from the bottom), the last hit velocity as
`vvv/127` and as a bar. 0.3 showed the pad number instead of the name and an
8-segment battery. The kit
cell shows the kit number (double size) and its name. Everything is drawn by
the patch's own code with its own 5x7 font; the firmware's text routines are
not called.

### Keys

The key scanner (`0x14856` press, `0x14912` release, `0x14B3C` timing)
queues 12-byte events (`0x14806`) that the main loop's dispatcher (`0x14D40`)
takes one by one. Byte 0 is the type, byte 1 the key (0 Up, 1 Down, 2 Right,
3 Left):

| Type | Queued when |
|---|---|
| 0 | a key has been held 5 ticks |
| 1 | a short press is released (click), or auto-repeat |
| 2 | a second key goes down while the first is held |
| 3 | a key has been held `0x3C` ticks |
| 4 | Up + Left or Down + Right has been held `0x3C` ticks (1.2 s); no other pair (1.0RC2) |

`0x100001A4` holds the key that went down first, 5 when none. After a
two-key combination, `0x100001A5` makes the releases queue no click. The
dispatcher acts only on types 1, 2 and 4 (each page's handlers are in the
table at `0x100029C4 + 0x20..0x40`); no page handles Down pressed while Left
is held. 0.2H's `I` log printed `b0,b1` as one little-endian value, so
`0x0300` there is type 0, key 3 (Left).

The `bl 0x15EFA` at `0x14D54` (it only resets the idle timer) is hooked, as
in 0.2H, by `evlog`, which logs the event and then runs `vkey`:

- Down with type 0 or 2 while `0x100001A4` is Left: the view toggles.
- View on, any other event of type 0, 1 or 2: the view goes off.
- View on, type 3 or 4: swallowed, the view stays.

A swallowed event gets key byte `0xFF`. The dispatcher's switch on byte 1
has no case for it and goes straight to the next event (`0x14E56` → `0x14F0C`),
so no page handler runs. The rest of the gesture is swallowed too: while the
keys are held (`0x100001A4` not 5), and the click a release may still queue.
A toggle logs `V`.

### Drawing

The screen manager (`0x1435A`, once per main-loop pass) ends with
`bl 0x10A7E`, which sends the bands marked in `0x10000188` and clears the
mask. The home screen redraws itself in 15 steps, one per 11 ticks of the
counter at `0x10002354 + 0x474`, pushing after each step (`bl 0x10A7E` at
`0x143D4`); every pad hit asks for this (`0x14576(0, 0, 0)`). Both pushes
are hooked (`vdraw`, `vstage`). With the view on, the hook computes a
signature of the velocities, sensitivities, kit and the whole framebuffer,
and only when it differs from the last drawn one clears the framebuffer,
draws the grid, marks all 15 bands dirty and lets the push send them. A stock
drawing step therefore never reaches the LCD on its own, and an idle screen
costs one 3600-byte checksum per pass, no LCD traffic. Since 1.0RC8 the picture
is drawn in internal memory, the framebuffer is compared with it instead of
being summed, and only the strips that changed are sent.

Pushes elsewhere (`0x10B6A`, `0x1413A`..`0x142BE`, `0x2E27E`..`0x2EA84`,
pop-ups and messages) are not hooked: their text shows until the next pass
redraws the grid.

When the view goes off, the next tick clears the framebuffer, marks all bands
dirty and calls `0x14576(0, 0, 0)`, the request every pad hit makes, so the
home screen redraws itself step by step. On any other page the screen stays
blank until that page draws again.

### Why 0.3 and 0.3B showed no grid, and what 0.3D changes

On the unit, 0.3B logged the toggles (`V`) but the screen never showed the
grid, not even at power-on. The screen manager (`0x1435A`) only reaches its
tail `bl 0x10A7E` at `0x14516` when it has work: a screen command queued,
or a page to draw (`0x143E8`..`0x14412`; otherwise it branches from `0x144E0`
straight to the return at `0x1451A`). The staged home redraw (`0x143D4`) only
runs after a screen command `(0, 0, 0)`. On an idle screen neither hook ran,
so the view was never drawn: a toggle by key queues no screen command, and
the power-on default waited for a staged redraw that never came.

0.3D replaces the main loop's `bl 0x1435A` at `0xDDDE` with `vloop`: it
calls the screen manager, then, on every 8th pass, runs the view (draw if
anything changed, then the stock push `0x10A7E`, the same routine the manager
uses). The view is drawn after whatever the manager drew in that pass. The
two hooks inside the manager stay. With the view off, `vloop` only calls the
manager, except to finish leaving the view.

The power-on default now turns on after `0x10006030` has counted three times
(the 2000-tick counter at `0x10006028 + 4` wrapping; 0x15208 adds the timer
ticks each pass). `W` and `X` are logged at the same rate while the view is
on, to show on the unit whether the grid is drawn, whether the push runs, and
what the stock code marks dirty. Not yet run on the unit.

### Keys and loading (0.3E)

What the keys do, from the handler tables (`0x100029C4 + 0x20..0x40`, see
**Keys**):

- Home: `0x157F6` installs Left and Right clicks (`+0x24`, `+0x20`) by mode
  (`0x157C0`), and the no-op `0x153E2` (`bx lr`) for the Up and Down clicks
  and all three combinations (`+0x30`..`+0x40`).
- While a kit's samples load: `0x15E44` installs the no-op for every key and
  `0x1F960` for `+0x40`, Right with Left held (type 2). That routine cancels
  the load (`0x10000371 = 6`, `SAMPLE LOAD CANCELLED`).
- No page handles Down with Left held (type 2): the dispatcher's Down case
  acts only on type 1, and on type 4 with Right held. Left's own press is
  type 0, which no page handles, and after a combination the firmware queues
  no click on release (`0x100001A5`). So Left then Down cannot change the kit
  or cancel a load; it stays the toggle.

0.3B's log (`spadlog/raw-0.3.txt`) shows the toggles and, while the view was
off, Left and Right clicks reaching the page. Each kit change rescans
`KITS` and loads the new kit's samples, and switching back to a kit loads
it again: that is the stock behaviour. Nothing in the log or the code shows
the view stopping a load. `0x14576(0, 0, 0)`, which the view sends when it
closes, is what every pad hit sends (`0x2C274`, `0x2C288`), so it cannot
start a load either.

0.3E makes the view more passive: while it is on, only types 0 and 1
(press, click) close it and are swallowed; types 2, 3 and 4 (combinations,
long holds) pass to the page untouched, so Right with Left held still cancels
a load. It also logs `L` and `M` so the next log shows each load's progress.

### 0.3F

- Battery: 4 blocks, full only: sensitivity 0 none, 1-2 one, 3-4 two, 5-6
  three, 7-8 four.
- The kit cell is inverted (drawn, then XORed).
- Left and Right (any type) pass to the page with the view on, so they
  switch kits on the home screen and the grid redraws with the new kit. Up
  and Down presses and clicks close it. Left then Down still toggles: Left's
  press passes, Down with Left held is ours.
- Auto-return: after 10 ticks of `0x10006030` without a key event (about
  10 s: the 0.3E log had 690 ticks in a session of about 12 minutes), with the
  view closed and the home page showing (`0x100029C5` is 0, the test the
  screen manager uses before drawing the home screen's steps at `0x143B4`),
  the view comes back.
- Loading (from 0.3C): while the kit's flag is 2, a pad the loader has not
  finished shows only `LOAD nn%` and its progress bar, or `WAIT` and an empty
  bar; once the loader has passed it, its normal cell is drawn.
- The build re-encodes calls to firmware routines by their order in the
  source (keystone's error grew past the old 16-byte window as the code grew),
  checks every `adr` lands on its data, and keeps the ORDER.TXT name next to
  `capture` so its `adr` stays in range. The new matching rebuilds 0.3E byte
  for byte.

### 0.3G

- No auto-return: the view the user chose stays, on or off. With the view
  on, only Left then Down closes it; Left and Right pass (kit switch), long
  holds and combinations pass.
- Level offset. With the view on, Up and Down presses (type 0) are swallowed,
  and their clicks and auto-repeats (type 1) move a kit-wide offset by 1,
  between -10 and +10, held at `0x1000FE80 + 33` (RAM only; kept across kit
  switches, zero after power-on). The kit cell shows it under the name
  (`+2`, `-3`; nothing at 0).
- Where the level lives: byte `+2` of each input's 14-byte settings entry at
  `*kit + 0x12`, 0..10 (the level edit handlers `0x177F0` and `0x17856` step
  it down while above 0 and up while below 10). Writing the byte does not
  change the sound: after an edit the firmware calls `0x2928A`, which sends
  `[0x20, voice, 0, gain]` through `0x2918E(6, buf, 4)` (F4, the bytes, F7 to
  the sound engine), voice from the table at `0x34663` (17 inputs), gain from
  `0x34642` (`0, 12, 25, ... 115, 127` for levels 0..10).
- The patch does the same for all 17 inputs with its own buffer, the level
  being the kit's level plus the offset, clamped to 0..10 (so going past the
  ends keeps the offset, as asked, but cannot be louder than 10). It never
  writes the kit's level bytes, so a stock Save stores the kit's own levels,
  not the offset ones. Sent on each offset change, and again 64 main-loop
  passes after a kit finishes loading (`*kit + 8` going 2 to 3) when the
  offset is not 0; nothing is sent while a kit loads.
- Not verified on the unit: that the sound engine applies such a message to
  the next hit, and when the stock sends a kit's levels during a load
  (the bulk sender near `0x2A29C` has no direct caller in the image). A stock
  level edit, or any later stock resend, sets that input back to the kit's
  level until the offset next changes.
- Loading cell: `LOADING...` in the middle of the pad cell and under it the
  bar, a solid fill to the pad's progress; pads the loader has not reached
  show the same with an empty bar.
- A kit switch (kit number or card/built-in flag changes) sets the eight
  velocities to 0, so the bars start empty for the new kit.
- Log tag `O`: the new offset (as a byte) on each change.

### 0.3H

- Kit order without a recorder. On 0.3G the kits came up in the stock
  alphabetical order (kit 11 BIGRUSTY). The flush hook sorted only once the
  log ring was empty and the USB-MIDI IN busy flag (`0x10000B38`) was clear.
  The firmware clears that flag only when the host takes a packet (`0xFB4C`)
  or on a USB reset (`0x307F0`), so with nothing reading the port the first
  log packet left it set for good and the sort never ran. 0.2E..0.3E sorted
  on the unit because a recorder was reading the log every time. Since 0.3H
  the sort runs first on every flush pass, and only the log send waits for
  the flag. The test `no host` (busy flag held at 1) fails on the 0.3G image
  with the alphabetical order and passes on 0.3H.
- Offset display: 0.3G drew any negative offset as `+10`. A `movs` that set
  the flags sat between the `cmp` and the `itt lt` that should negate it, so
  the value was never negated and an unsigned compare took the `10` branch.
  The levels sent were right (that path compares signed).
- Kit cell: the number with arrows beside it where Left and Right can switch.
  Left shows while the kit number is above 1: the Left handler `0x15672`
  steps down from any kit above 1, from card kit 11 into built-in kit 10.
  Right shows below kit 10, and from kit 10 on while a card kit follows: the
  Right handler `0x1580E` moves into the card's kits only when `0x10005D88`
  is set, and only up to number 99. The card kit count is at
  `*(0x10005DEC + 0x218) + 0x108`, and card kits are numbered 11 onwards in
  list order. Under the name: `VOL: 0`, `VOL: +2`, `VOL: -3`, with an up
  arrow unless at +10 and a down arrow unless at -10.

### 0.3I

- Offset on every kit load. The stock sends the levels in two places. The
  level edit `0x2928A` sends one input. `0x2895C` sends all 17 inputs'
  parameters (`[voice, gain[level], pan, ...]` in one F4 block). It is
  reached through `0x28AC8` from `0x28B8A` and `0x29350` (the kit load and
  kit edit paths). Both read the level as `ldrb r0, [entry, #2]` and then
  load the gain table into r1 (`0x292BC` and `0x28A80`). 0.3I replaces those
  two instructions with a `bl` to `lvl0` or `lvl6`. Each returns the level
  plus the view's offset, clamped to 0..10, and the gain table, so whatever
  the stock sends carries the offset. The kit bytes stay untouched. 0.3G and
  0.3H resent the levels 64 main-loop passes after the load flag went 2 to
  3. A stock send after that put the kit's own levels back, which is the
  likeliest reason the offset was lost on a new kit. That resend is kept as
  a backstop. Unverified: exactly when `0x2895C` runs during a load.
- Toggle after a load (Left then Down on the stock screen). After a toggle
  the latch (view state +5) swallows events while a key is still held, so
  that Left's long hold after the combination doesn't reach the page. Only
  the draw hook cleared it, and the draw hook stops running once the view
  is off. When the view was turned off and the exit was drawn before Left
  was released, the latch stayed set. The next Left press and the Down after
  it were then swallowed, so the grid could not be brought back. The draw
  runs every 8 main-loop passes. While a kit loads a pass is slow, so the
  user usually released Left first and the toggle worked. When idle, passes
  are fast and the latch stuck. That fits the report "works while loading,
  not after". The main loop now clears the latch as soon as no key is held,
  and the "swallow one click after release" step is gone: the firmware
  queues no click after a combination (`0x100001A5`). The regression test
  fails on the 0.3H image.
- Kit cell while a kit loads: the arrows and VOL give way to one bar under
  the name. Its width is (inputs done x 68 + the current input's progress,
  0..68) / (17 x 68) of 60 px, from the loader's cursor
  (`*(0x100009A8) + 0x20C`, 0..17) and the per-pad progress the pad cells
  use.
- Master volume (studied). The volume knob does not go through the
  firmware. The image has no string for volume or master. The only text
  about level is the pad edit's `LEVEL:`. The ADC code (`0xE3DC`) samples
  multiplexed channels for the trigger inputs. No message to the sound
  engine carries a global gain: the gain table is used only for per-input
  levels and for the click's level and CC7 (`0x2C788`, `0x2D796`). So the
  knob is most likely an analogue volume control after the sound engine.
  VOL stays a per-input offset.
- Start-up screen: `Base:  LDSP V1.1.00 2025-02-27` and
  `Patch: HomeLab Forge V0.3I`, with the values in one column, then
  `Src:   HomeLab-Forge/samplepad-pro-tools`. The route is 33 characters,
  too long for the stock font. So it is drawn in the patch's 5x7 font, which
  gained lowercase for it (0x60..0x7F; g, j, p, q and y descend into row 7;
  the grid still folds to capitals). It starts one stock space after `Src:`
  (x 42), ends at x 238, and sits 4 px down the 16 px line. Starting at the
  value column (x 54) it would run 12 px past the screen. The build's `adr`
  check now skips the font bytes, some of which decode as `adr`. The base
  string is the stock one, left as it is, so the updater screen still shows
  it unchanged. The start-up routine `0x14206` clears the screen, selects
  font 2 (8 px per character, 16 px high), draws `Firmware` centred at y
  0x12, then the version through `0x10D0A` at `0x142B2`. That call is hooked
  (`banner`). The hook sets left alignment (`0x1000233C + 5`), draws the
  labels at x 2 and the values at x 54 on y 0x30 and 0x44, then puts the
  alignment back. `0x10D0A` moves to a new line once the next character
  would pass x 239, so 29 characters is the most that fits on one line. That
  is why the labels and values are drawn separately: the base value ends at
  x 238. The patch name is built from VER. The stock font has lowercase.
- The stock home screen was not changed: the grid covers it by default, and
  its layout was not studied for free space.

### 0.3J

- Loading order. The 0.3I log (`spadlog/raw-0.3I.txt`, M tags) shows the
  loader going input by input, layer A then layer B of each:
  `+0x20C` / `+0x20D` read 0/0, 0/1, 1/0, 1/1 ... 16/0, 16/1. So
  `+0x20C` is the input and `+0x20D` the layer, as the pad cells assumed.
  Pads 1-8 are inputs 0-7 and finish first. Inputs 8-16 are the trigger
  inputs and follow: some have 57-76 chunks against 4-12 for most pads. The
  kit bar counts all 17, so it stood near 80% while every pad cell was
  already complete. The pad cells were right. Since 0.3J the pad the loader
  is on reads `LOADING A...` or `LOADING B...` (layer from `+0x20D`). Its
  bar covers both layers, half each when B is present. Pads not reached read
  `LOADING...` with an empty bar.
- Volume offset dropped (the user's call: it only corrected pads). The two
  level-read patches (`0x28A80`, `0x292BC`), the resend after a load and the
  VOL line are gone, so the stock levels are sent as they are.
- Metronome. The switch is the byte `0x1000E378` (1 = on: the metronome
  page's SWITCH: field, `0x1212C`). The tempo is the halfword `0x10002A20`
  (`0x100029C4 + 0x5C`), 30..280 BPM; 120 is the default (`0x1A718`). The
  stock tempo edits `0x165AC` (-1) and `0x165E0` (+1) clamp, apply the tempo
  through `[*0x10000A4C + 0x10](tempo)` and queue a field redraw
  (`0x10934(2, 0, 0)`). With the view on and the metronome on, Up and Down
  clicks and repeats call those two handlers and are swallowed. Presses, and
  both keys while the metronome is off, are swallowed with nothing done. The
  kit cell then shows `BPM: 96` in proportional 5x7 (the space after
  each glyph dropped, 1 px between glyphs, 3 px per space), with a 2-row up
  arrow below 280 and down arrow above 30. The tempo is not part of the kit.
  It is kept in the global settings record (`0x2F854` copies it to offset 2
  of the block at `0x1000F9AC`, written to the SPI flash chip at `0xB000`) when
  the stock writes those settings. A kit Save does not store it.
- Up+Right was taken for the stock metronome key; it is not (see 0.3M):
  the stock has no such shortcut, and 0.3J..0.3L let it pass to pages that
  ignore it. Other combinations pass through with the view on (types 2 and
  4). Up's own press (type 0) is swallowed. No Up click follows a combination,
  so the tempo does not move. Before any combination or long hold reaches
  the stock, the grid is cleared, so a page it opens starts on a clean
  screen. The grid is redrawn on the next check if home stays.
- Other pages. While `0x100029C5` is not 0 the view draws nothing (neither
  the main-loop check nor the tick-push hook) and every key passes. When it
  is back to 0 the grid is redrawn in full. The view stays on throughout.
- Kit cell while loading: the number moves up to y 1. `Loading` and what
  (Main Pads for inputs 0-7, Ext 1 for 8-9, Ext 2 for 10, Kick for 11 BASS,
  Hi-Hat for 12-16: the stock input names at `0x33196`) take the name's
  place in proportional 5x7. The bar below counts only layers whose record
  has the present byte (`+0x1D`) set: (layers done x chunks total + chunks
  done) x 60 / (layers present x chunks total). Empty trigger inputs no
  longer hold it back.
- Log tag `T`: the tempo after each Up/Down step.

#### Card kits before the built-in ones (study, not implemented)

The kit number byte (`*0x100001E0 + 0x7EC4`, 0-based) is read or written in
about 30 routines, and most of them branch on "below 10 = built-in":

- Left/Right (`0x15672`, `0x1580E`): built-in steps, then `0x216CE` (first
  card kit), `0x217D8` (next) and `0x21990` (previous), after `0x21E28`
  walks the list to entry number - 10.
- Select by number (`0x15968`, called from the Program Change path in
  `0x1A7B6`, which also tests `< 9` and `< 10`).
- Built-in kit data: `0x34688 + number x 256`. Per-kit edit arrays with a
  17-byte stride indexed by the number (`0x17A64`, `0x17D92`, `0x18A0C`,
  `0x28640`). The save path `0x2B2C2` puts built-in kits in 4 KB flash
  sectors by number (`number << 12`).
- (Corrected in 0.4.) The stock does not save the current kit.
  `0x10002BB3`..`0x10002BB5` is the Save / Copy menu's working state (the
  `NN to NN` numbers `0x131C8` draws; `0x1EC68` takes the kit number from it
  for a save-as). The global settings record (`0x2F854`, 20 bytes and a sum
  at `0x1000F9AC`, SPI flash `0xB000`, read back by `0x2F930` at boot)
  holds the metronome, tempo, trigger and hi-hat settings and a few kit
  fields (`+0x7ED3`, `+0x7ED6`..`+0x7ED9`), but no kit number; the unit starts
  on kit 1.
- The home screen and the kit page draw number + 1 (`0x10EBE`, `0x13666`).

A real renumbering would touch all of these, including the flash layout and
the saved settings: too big and too risky. A contained alternative changes
only the order Left and Right walk and the number shown, and leaves the
internal numbers alone:

1. Hook the two handlers. Right from the last card kit goes to built-in 1;
   Left from built-in 1 goes to the last card kit; Left from the first card
   kit and Right from built-in 10 do nothing.
2. Show the number shifted: card kits as 1..N, built-in kits as N+1..N+10,
   at the two stock number draws and in the grid.
3. Start-up: the saved kit stays as it is. Optionally the patch's start-up
   kit could be the first card kit.

Estimate: about 200-300 bytes and four hook sites. The one unknown is going
to "the last card kit" from a built-in kit. The stock has only first, next
and previous, so it means either the first card kit plus N-1 nexts, which
loads N kits, or finding the by-index loader used at start-up (`0x1EA82`).
Program Change, save and copy menus would still use the internal numbers
(PC 1-10 = built-in), so the numbers the unit shows and the PC numbers
would differ. Risk: medium. Kit loading outside its usual entry points is
where it could go wrong.

### 0.3K

Layout, 240 x 120 (the user's design, settled over several renders):

- A strip on top, y 1..18: `Ext1` | `Ext2`; one at the bottom, y 101..118:
  `HHat` | `Kick`. Each block is 119 px wide with two lines: the label (the
  hi-hat's followed by `OPN`, `MID` or `CLS`) and the sample name
  right-aligned to x0 + 115; then `V:` and a bar of the group's last velocity.
- Between them the 3 x 3 grid, 80 x 27 per cell (lines at y 19, 46, 73,
  100). Pad cell: `P1` and the sample name right-aligned to x + 77, then `V:`
  and the velocity bar (61 px fill). Sensitivity, pan and the velocity
  number are not shown (pan was tried and dropped). Names are cut to what
  fits after the label: 10 characters in a pad cell, 15 in a strip.
- Kit cell, three lines at y + 3, 11, 19. Loaded: the number with the Left /
  Right arrows, the name, `BPM: 96` while the metronome is on. Loading:
  `12 SMDRUMS`, `Loading...` and the kit bar. Since the pads and strips each
  show their own state, the kit cell no longer says what is loading.
- A strip block still to load reads `<label> LOADING A...` (the loader is on
  one of its inputs, `B` for layer B) or `<label> LOADING...` (not reached),
  over one bar from x0 + 3 to x0 + 116 (110 px fill). Name, hi-hat
  position and `V:` come back once the group is loaded.

Details:

- Groups: inputs 8, 9 are Ext 1 (`EXT 1A`, `EXT 1B`), 10 Ext 2, 11 Kick
  (`BASS`), 12..16 the hi-hat (open, mid, closed, chick, splash). The
  velocity hook stores each group's last velocity at `VS + 40..43`, and the
  last hi-hat input at `VS + 44`.
- Hi-hat position: the hat handler (`0x2B9EE`) picks input 12, 13 or 14 from
  the hit event's byte `+0x19` (0 open, 1 mid, 2 closed); chick (15) and
  splash (16) are the pedal's own events. No stored pedal position was
  looked for: the view shows the position of the last hat event, so
  `OPN` for 12, 16 and before any, `MID` for 13, `CLS` for 14 and 15.
  The hi-hat block's name is that input's sample (input 12 before any hit).
- Pan, for reference (shown in an earlier 0.3K build, then dropped): signed
  byte `+3` of the input's 14-byte entry at `*kit + 0x12`, -4..4; the stock
  edit screen (`0x11A82`) writes it from the table at `0x332E1` (` L4` ..
  `CTR` .. ` R4`).
- Layer: the stock trigger `0x2B518(input, velocity)` plays a card sample's
  layer when its record (`*(kit + 4) + 0x6C + 0x88 x input + 0x44 x layer`)
  is present (`+0x1D` = 1), not failed (`+0x1E` = 0) and the velocity is
  within its range at `*(kit + 4) + 0x26 + 4 x input` (A min, A max, B min,
  B max). Both layers can play. On each hit the velocity hook applies the
  same test and sets bit `input` of `VS + 45..47` when B plays alone; the
  name then comes from layer B (`+0x44`). With both, neither, or a built-in
  sample it shows layer A. The bit stays until the next hit on that input;
  it is in the redraw signature, and so are the pans.
- Strip progress: over the group's present layers. Each input counts with
  its number of present layers (`+0x1D` of its A and B records, 0..2), at
  100 % once loaded and its own percent while loading (`lstate`). An input
  with no layers counts for nothing.
- The view state stays at 48 bytes (`0x1000FE80`); the layer bits use its
  last three bytes, which is why they are bits and not a byte per input.

### 0.3L

Line 1 of each block names what plays instead of the sample, right-aligned
(pads to x + 77, strips to x0 + 115) and cut from the end to fit after the
label, in the proportional 5x7 font:

- Pads and Ext1 / Ext2: the drum role and the layer the last hit played
  alone, e.g. `P1  Crash A`, `P7  Snare B`. A card sample's name is taken as
  `<KIT>_<CODE>_<A|B>` and the code looked up in a table in the patch
  (`ROLES` in `forge/roles.py`: CRS Crash, CR2 Crash 2, RID/RDB Ride, SNR Snare, KCK Kick,
  RTM Rack Tom, FTM Floor Tom, TM1..TM3 Tom 1..3, HHO/HHC Hi-Hat, SPL Splash,
  CHN China, CWB Cowbell, STK Stick, CLP Clap). A code not in the table
  (`EXT1`, or one longer than 4 characters) is shown as it is; a name with no
  `_` is shown whole. A built-in sample shows the stock name (`Splash`) and
  no letter.
- Hi-Hat: `Hi-Hat` on the left (the label, was `HHat OPN`), `Open` / `Mid` /
  `Closed` and the layer on the right, from the last hat event as before
  (Open for 12, 16 and before any; Mid for 13; Closed for 14 and 15).
- Kick: `Kick` and the layer letter alone (the role would repeat the label);
  nothing for a built-in sample.

The names of all 17 inputs are now in the redraw signature (0.3K had only the
pads'), so a strip redraws when its sample changes.

### 0.3M

The 0.3L log (`spadlog/raw-0.3L.txt`) and the user guide settle it: the
stock has no Up+Right shortcut. Up+Right arrives as type 2, the second key
while the other is held (`0x0202`: Right with Up held; `0x0002`: Up with
Right held), sometimes after the first key's own press (`0x0200`), and no
page handles it. The guide's way is Up+Left held 2 s (Options) ->
Metronome -> Switch. No click or repeat of Up comes with the combination.

0.3M makes Up+Right our own shortcut, on the home page with the view on or
off:

- Short: the type 2 event is swallowed and the switch armed (`VS + 32`).
  When both keys are up (`0x100001A4` = 5), the main-loop hook switches the
  metronome the way its page's SWITCH field does: `0x166A0` when it is off
  (queues the start, `0x2D50A(3, *(0x100029C4 + 0x69), *(+0x6A), 0)`),
  `0x15E1C` when it is on (queues the stop, `0x2D50A(8, 0, 0, 0)`, and sets
  `0x1000E380`). These are the handlers the metronome page registers for
  its SWITCH field (`0x166BC`, cursor `0x100001EC` = 0). The engine's answer
  (`0x2D656`) then sets `0x1000E378` and queues a screen update; the BPM
  line follows through the redraw signature. Log tag `U`: 1 start, 0 stop.
  Switching on release keeps a held combination from switching too.
- Held (type 4; it never came, see 1.0RC2): the stock metronome page, entered through its own entry
  `0x1678A` (what Options -> Metronome calls: `0x16C0C` registers it for
  the third Options item), with the grid cleared first and the pending
  switch dropped. Like the Options entry (`0x16CCE`) it is refused while
  `0x10002AA4` is set. Its Back goes to the Options menu, as when entered
  from there. Log `U(2)`.
- On another page, Up+Right passes as before.

### 0.3N

The user's design: the hi-hat strip becomes the pedal tile, the layer
letters go, and velocity bars fade.

- Pedal tile (bottom left), two lines: `Hi-Hat` then `CLS MID OPN`
  right-aligned to x0 + 116, the current zone inverted (XOR box, 9 rows);
  `Pedal` then a bar from under `CLS` to x0 + 116, full when the pedal is
  closed.
- Where the pedal is read: the hi-hat event's position byte `+0x19` (hit
  events at `0x10000460 + 32 x n`) is copied at `0x283A4` from the channel
  records at `0x10000600 + 48 x channel`, byte `+0x1C`, with record 17
  (`+0x330`) standing for the pedal. The pedal routines `0x2781C`,
  `0x27894` and `0x27942` (variants of one state machine, one per pedal
  type) take the raw 8-bit reading and the channel: below `0x1E` they close
  (`+0x1C` = 2, the chick, a hold timer at `+0x2C`), above `0xA0` they
  reopen (`+0x1C` = 0), and every call stores the raw reading at `+0x1D`.
  The view reads `0x10000600 + 48 x 17 + 0x1D` = `0x1000094D`. Low = closed
  follows from the chick firing on the way down. Zones: raw below `0x1E`
  CLS, above `0xA0` OPN, else MID, the stock thresholds. The Position
  Settings in Options -> Hi-Hat were not traced; whether the stock applies
  them to this reading is open.
- Not checked on the unit: that record 17 is the pedal input on this
  hardware, the polarity, and that `+0x1D` is not written elsewhere. The
  `H` log (raw, zone) on every zone change shows it: press the pedal slowly
  and the zones should go OPN, MID, CLS.
- Sampling and fading run in the main-loop hook, every pass, gated by the
  timer: `0x1000602C` counts ticks and goes back to 0 past 2000 (one step
  of `0x10006030`, about 1 s, so a tick is about 0.5 ms). Once 80 ticks
  (about 40 ms) have gone by since the last step (`VS + 34`), every stored
  velocity (pads `VS + 8..15`, groups `VS + 40..43`) falls by one per 16
  ticks, 127 to 0 in about 1 s, and the pedal is sampled into `VS + 33`
  as 255 - raw, taken when it moved by 4 or more or changed zone. Both are
  in the redraw signature, so fading and the pedal redraw the grid at most
  25 times a second, and only while something changes. A redraw is still
  the full grid with all bands dirty, as before.
- No layer letter anywhere: a pad or Ext block shows the role of the layer
  the last hit played (the layer tracking stays, for the role); the kick
  block shows nothing after its label, as its role would repeat it.

### 0.3O

- Pad cells and the Ext and Kick blocks show the drum role left-aligned at
  x + 3 in place of `P<n>` and the label (Ext1: the role of whichever of
  inputs 8 and 9 was hit last, `VS2 + 55`). With no role (empty name, or a
  built-in number past the table) the cell shows `P<n>`, the block its
  label. While loading, the blocks keep `<label> LOADING...`.
- Right of line 1: the hit tempo, from the group's last two hits (groups:
  pads 1..8, Ext1, Ext2, Kick; the hi-hat has none). The hit hook reads the
  time as `0x10006030 x 2000 + 0x1000602C` ticks (the tick is about 0.5 ms;
  the 0.3E log put one `0x10006030` step at about 1.04 s, so the figure may
  read about 4 % high) and keeps it modulo 65536. A second hit within
  `HITWIN` (6000 ticks, about 3 s) gives 120000 / ticks BPM, shown when
  30..300, blank otherwise (a flam reads as blank). The fade step forgets a
  hit 6000 ticks old, which also clears the number; the redraw signature
  carries the shown values.
- RAM: `VS2` at `0x1000FEB0`, 64 bytes (11 hit times, 11 values, 11 flags,
  the Ext1 input). The initial SP is `0x1000FE20`, so nothing below that is
  free; the log ring gave up 16 packets (84 -> 68, from `0x1000FEF0`). The
  magics changed (`LOG3`, `VIW3`) so a warm reset from an older build
  starts both clean.
- The emulator faulted on an `itt lo` block holding a `strb` (unicorn); that
  branch is written with a plain branch instead.

### 0.3P

Where the metronome clicks: `0x2C61C` sets TIMER2 (`0x40090000`) from the
tempo, and the sequencer calls the slot callback stored at `*(0x10000A4C) +
0x1C`. For the metronome that callback is `0x2C758` (stored there by
`0x2C9AE`, `0x2CA36` and six more sites, all `subw r0, pc` to it). It sends
the click as a note-on, `0x91` with a note from the click tables at
`0x363FE`/`0x363F5`/`0x363B6`, through the synth's input pointer
`0x10000A3C`. It sends when its slot's first-click flag (`+0x13`) is set and
`0x1000E70C + 4` is clear, or when the position `+0xC x +0xE + +8` is a
multiple of the ticks per click (`0x10000A44 + 4`). Both of its branches
(`0x1000E70C + 5` zero or not) decide the same way.

- 0.3P replaces the callback's first instruction (`push.w {r4-r8, lr}`) with
  `b.w mclick`. `mclick` decides as above, notes the click time
  (`VS2 + 56`), counts it (`+60`) and keeps the gap since the last one
  (`+62`). Then it pushes the same frame and goes on at `0x2C75C`. The time
  is `0x10006030 x 2000 + 0x1000602C + 0x100000D4` (the timer ticks
  `0x15208` has not taken yet), so it is good to a tick (about 0.5 ms). It is
  read in the timer interrupt, so a click landing while `0x15208` moves
  ticks can read a few ticks short.
- Not checked on the unit: that `0x2C758` runs once per sequencer tick as
  read, and that the first-click case matches what is heard. The `Q` log
  shows it: at 120 BPM expect `Q(2, ~1000)` each step.
- A hit with the metronome on and a click in the last 8000 ticks: the offset
  from the nearest 8th note. An 8th is `60000 / BPM` ticks (one between each
  count in 4/4). The offset is `(hit - click) mod 8th`, folded to
  -8th/2..+8th/2, in ms (ticks / 2). It is out of time past
  `min(30 ms, 6000 / BPM ms)`, which is 20 % of an 8th. Shown signed
  (`+12`, `-34`, `0`). An out-of-time hit inverts its cell (pads, Ext,
  Kick) for 300 ticks (about 150 ms; ended by the fade step, so 150..190
  ms). The bar inverts with the cell, so it stays readable.
- A grid line between two inverted cells (the kit cell, a flashed pad or
  strip) is drawn white, so the cells stay apart. The crossing pixels stay
  black.
- Metronome off, the hit tempo is a running mean of the intervals between
  the group's hits (`VS2 + 22`, exact ticks). An interval within 20 % of the
  mean joins it: `(mean x n + new) / (n + 1)`, with `n` at most 3 so the
  oldest weighs out after four (flags bits 6-7). Any other interval, or a hit
  after 3 s, restarts it. Shown as `120000 / mean`, 30..300 BPM, `0`
  otherwise. Every group always shows a number, `0` when there is none.
- Strips: Ext1/Ext2 line 1 is the role and the tempo, line 2 is `Ext1` /
  `Ext2`, `V:` and the bar. Kick line 1 is `Kick` and the tempo, line 2 is
  `Pedal`, `V:` and the bar. Every strip bar starts under the pedal tile's
  `CLS`.
- RAM stays at the 64 bytes of 0.3O: the value slot holds the mean interval
  or the offset, and the flags carry the count. No interval list is kept,
  so the log ring stays at 68 packets.

### 0.3Q

On the unit, a variable hi-hat pedal read raw 0 and 12 pressed and 36
released. 0.3N's fixed zones (below `0x1E` CLS, above `0xA0` OPN) showed MID
released and never OPN.

How the stock decides, from the variable-pedal routine `0x2724C`:

- Options -> Hi-Hat -> Position Settings holds two values on a 0..127 scale.
  `0x10000455` is where OPEN starts (default 100); HALF OPEN runs from
  `0x10000456` to it; CLOSE runs from 0 up to `0x10000456` (default 20). The
  page draws them at `0x13AD8`/`0x13B6A`. They are saved with the settings
  (`0x1000F9AC + 0xA/0xB`, `0x2C46A`/`0x2F8A2`), and the defaults are set at
  `0x2F9D2` and `0x2C476`.
- `0x2724C` turns each value into a raw threshold in four steps:

  | Setting | Raw threshold |
  |---|---|
  | 1..31 | 100 |
  | 32..63 | 135 |
  | 64..95 (open value: 65..95) | 210 |
  | otherwise | 232 |

  The open threshold goes to `0x1000045D` and the closed one to `0x1000045E`.
  The defaults give open above 232 and closed below 100.
- The state at the pedal record's `+0x1C` (`0x1000094C`) moves like this.
  From open: raw below the closed threshold goes to 2 (closed), raw below the
  open threshold goes to 1 (mid). From mid: raw above the open threshold
  goes to 0; raw below the closed threshold goes to 2. From closed: raw above
  the open threshold goes to 0; raw above the closed threshold goes to 1.
  Higher raw means more open. `0x283A4` copies this state into a hat hit
  (`+0x19`), so it is what the sound uses.
- The switch-pedal routines (`0x2781C` and its variants) only set 0 or 2.

0.3Q shows the state itself: 2 CLS, 1 MID, 0 OPN. The tile therefore
matches the sound whatever the pedal type or settings. The bar is the raw
reading over the largest raw seen since boot, at least 36, so it fills from
the CLS end as the pedal opens.

A pedal reading 0..36 never gets above the lowest raw threshold the
settings allow (100). With the stock settings it therefore plays and shows
closed, unless the stock scales this pedal differently from what `+0x1D`
holds. `Y` (once a boot) and `H` (every state change) show which.

RAM: the Q gap (`VS2 + 62`) gave way to the largest raw reading;
`VS2 + 61` keeps the state last logged.

### 0.3R

On the unit, 0.3Q showed the stock state correctly. Y read OPEN 100 and
CLOSE 20 (raw thresholds 232 / 100), and the pedal read about 140 at rest
and 0 pressed, so the stock stuck at closed after the first press (140 is
never above 232). Settings of OPEN 32..63 and CLOSE 1..31 give thresholds
135 / 100.

- The pedal tile uses its whole width. Line 1 is `Hi-Hat`, then `OPN MID
  CLS`. Line 2 is `Pedal`, then a bar from just after it to x0 + 116.
- The fill is how far the pedal is pressed: (scale - raw) / scale, where
  the scale is the largest raw seen since boot, at least 36. At rest the bar
  is empty; fully pressed it is full.
- Ticks mark the stock's raw thresholds (`0x1000045D` open, `0x1000045E`
  closed) on the same scale. Each is an inverted column inside the bar plus
  a dot under it. A threshold above the scale (already passed at rest) has
  no tick. The thresholds are in the redraw signature.
- Each label is centred on its zone of the bar: OPN left of the open tick,
  MID between the ticks, CLS right of the closed tick. The labels are then
  pushed 5 px apart and kept between `Hi-Hat` and the tile's edge. A narrow
  zone moves its neighbours. The stock state picks which label is inverted.
- A pad in HAT mode: the stock sends its hit through the hat branch
  (`0x2B9EE`), which sets `*(0x100009A8) + 0x20C` to 12/13/14 from the pedal
  position, so the velocity hook sees a hi-hat location, not the pad.
  `hatpad` takes the pad from the event pointer the hook gets. Hit events
  sit at `0x10000460 + 32 x slot` (`0x283A4`), and a pad's slot is its
  number - 1. When the pointer is on that grid with a slot under 8 and the
  input is 12..16, the pad's cell gets the velocity and the tempo.
  `VS2 + 63` = pad + 1 | (input - 12) << 4 makes the cell show that
  location's role, and `Z` logs a change.
- Not checked on the unit: that a HAT-mode pad's event arrives in its own
  slot. If it does not, nothing changes and no `Z` appears.
- Roles: HTM High Tom, HCF Hi-Hat (the pedal chick sample).

### 0.3S

The cells no longer jump when a kit finishes loading: loading and loaded
draw the same lines at the same places.

- Kit cell: line 1 the number at the same x (the Left / Right arrows only
  once loaded), line 2 the name, line 3 `BPM: 96` with the metronome on, or
  while the kit loads the kit-wide bar (`kitprog`). `Loading...` is gone.
- Pads: line 1 the role (from the kit's sample names, there before the
  samples load; `P<n>` when none), and in the tempo field `A...` or `B...`
  on the pad the loader is on (layer at `*(0x100009A8) + 0x20D`) or `...` on
  one still waiting (`ldfld`, right-aligned to where the tempo ends). Line 2
  `V:` and the bar, filled to the pad's load progress (`lstate`).
- Ext1, Ext2, Kick: the same, per group: the role (Ext: the label when the
  input has no role, also once loaded), the field, then the label, `V:` and
  the bar showing the group's progress (`sidelvl`, now with the loaded bar's
  width).
- Hi-hat tile: `Hi-Hat` and the field; `Pedal` and the progress where the
  pedal bar is. No OPN MID CLS and no ticks until the group is in.

### 0.3T

VER is 0x03F8: the version letter comes from bits 4..7, which ran out at S,
so bit 3 adds one (`V0.3T`).

- The loading field has a fixed width, that of `B.....` (`LFW`), and ends
  where the tempo ends. On the cell the loader is on it holds the layer
  letter at its left edge and a dot per 20 % of that layer's file
  (`0x10000350` of `0x10000354` chunks while `0x10000370` is 4): `A` below
  20 %, `A.` .. `A.....` at 100 %. The letter never moves.
- A cell still waiting shows one 2x2 dot in the same field, stepping over
  its left edge, middle and right edge every `WSTEP` (500 ticks, about
  250 ms), the phase offset by the cell's first input so neighbours differ.
- Cells already loaded keep their tempo field.
- Redraws: the dot count (`ldots`) is in the redraw signature, and the
  waiting step (`now / WSTEP`) only while the kit's load flag is 2, so a
  loaded kit is not redrawn for time alone.

### 0.3U

On the unit, 0.3T with OPEN 40 / CLOSE 20 (thresholds 135 / 100) still
stayed at CLS with the pedal at rest. The coarse steps of the Position
Settings (100, 135, 210, 232) cannot fit a pedal that reads 0..142.

What the stock does, from `0x2724C` (raw, channel), which handles the
variable hi-hat pedal:
- It works out both raw thresholds from the settings on every call
  (`0x272D8`..`0x2740C`). The steps: 1..31 -> 100, 32..63 -> 135,
  64..95 -> 210, anything else -> 232. A setting of 0 falls through to 232.
  Only then does it compare.
- From open (0): raw < closed -> closed (2), else raw < open -> mid (1).
- From mid (1): raw > open -> open, then raw < closed -> closed.
- From closed (2): raw > open -> open, else raw > closed -> mid. So
  CLOSED -> MID is in the stock; MID is reached on the way up whenever the
  raw passes the closed threshold.
- The raw it compares is the one it stores at `+0x1D` (what the tile shows).
  With 135 / 100 and a rest reading between 100 and 135, the stock should
  sit at MID, not CLS. If the unit still shows CLS at rest, either the
  routine is not the one running for this pedal (the switch routines such as
  `0x2781C` only set 0 or 2), or CLOSE is set to 0 (threshold 232). The `H`
  and `Y` logs show which.

Because the stock rewrites its thresholds on every call, writing them from
the main loop would not reach its comparisons. 0.3U replaces the first
instruction after the writes (`ldrb.w ip, [r1]` at `0x27410`) with a `b.w`
to `hhcal`, as `mclick` does:
- only for the hi-hat pedal's channel (`r1` = `0x1000094C`, channel 17);
- it keeps the largest raw in `VS2 + 62` (the main loop does too);
- once that is 60 (`HHCMIN`) or more, it writes open = max x 80 / 100 and
  closed = max x 35 / 100 over the stock's values, so the sound and the
  tile use them. Below 60 (no pedal, a switch pedal) the stock values stay;
- it runs the replaced instruction and returns to `0x27414`, with no `bl`
  so that `lr` is untouched.

`Y` is logged again each time the largest raw gives new thresholds:
`0xFF00 | max`, then open | closed << 8 (`VS + 38` holds the max last
logged). The once-a-boot `Y` with the settings stays.

Built-in sample names (`0x35088`) now read as roles: the first of HH
Hi-Hat, Bd Kick, Sn Snare, Tm / Tom Tom, Cr Crash, Rd Ride, Spl Splash and
Chn China found anywhere in the name; any other name is shown as it is
(`Maracas`).

### 0.3V

A sensitivity boost: every input triggers as if its sensitivity were 3
levels higher, at most 8.

Where the stock keeps sensitivity, read off the disassembly:
- The live value is a byte in the trigger parameter table in SDRAM,
  `0xA0008CF0 + 8 x channel + 1` (17 channels; input i is channel
  `*(0x345ED + i)`). It is `12 + 2 x level`: 14..28 for levels 1..8 (the
  edits step by 2 between `0x10` and `0x1C`; the screen shows
  `(raw - 12) / 2`).
- The trigger scan reads it for its threshold (`0x2701E`, `0x271C2`: a table
  at `0x34111` indexed by `(raw - 12) / 2`) and its velocity scaling
  (`peak x raw >> 4`, 14 more reads in `0x27E64`..`0x28468`).
- Kit loads (`0x18A72`, `0x18C2C`) write the table from the per-kit copy at
  `0x10002AF8 + 17 x kit` (and `0x10002BA2`). The trigger-settings edits
  change the table and copy it back. The save path (`0x2B384`) copies the
  table into the per-kit copy, which is then written out.

So the boost never touches the table. The scan reads a copy instead:
- `SARR` (17 bytes, the tail of the USB send buffer, which now sends at most
  44 bytes a transfer) holds per channel the table's value, or, while the
  boost is on and the value is a level, that value + 6, at most 28.
  `sbsync` refreshes it on every main-loop pass and at start-up, so a kit
  switch or an edit reaches it within a pass, boosted.
- The three literal pools of the scan's reads (`0x27388`, `0x28064`,
  `0x28478`) are patched to `SARR - 1`, and the 16 `add.w Rd, Rn, Rm, lsl #3`
  after them to `lsl #0`, so each `ldrb [Rd, #1]` reads `SARR[channel]`. The
  pool at `0x2889C` (shared with writes, the pad-monitor path at `0x28500`)
  and the save path's (`0x2B4A4`) are left alone.
- The stock screens, edits and save read the table, so they show and store
  the kit's own values.

Toggle: Up+Down, either order. The dispatcher (`0x14D58`..`0x14F0E`) calls no
page handler for Up with Down held or Down with Up held (type 2 or 4), so it
is free on every page. `vkey` swallows it and arms `SBARM`; the main loop
switches `SBON` once both keys are up and logs `A(on, 0)`. The firmware
queues no click after a combination, so the tempo does not step. Down+Right
(the stock Save) and Up+Right (metronome) are unchanged. `SBON` is cleared
at every start-up (the banner hook) and with a fresh view state.

Display: `S+` at the bottom left of the kit cell (x + 3 on the BPM line),
drawn before the cell is inverted, so it shows white; not while the kit bar
is on that line.

### 0.3W

On the unit, 0.3V with the rear switch on VARIABLE played the pedal, but the
tile's bar stayed empty. The log showed only two `H` entries (record 17's
state never changed again), and the once-a-boot `Y` read the stock
thresholds 232 / 100: `hhcal` never wrote them. `0x2724C` was running, but on
another channel record than 17, so record 17's raw stayed at rest (247) and
the bar near empty. The emulator reproduces it with 0.3V when `0x2724C` runs
on record 16. The earlier sticking at CLS (0.3Q..0.3T) fits the rear switch
on SWITCH then: the switch routines (`0x2781C` and variants) close below
`0x1E` and reopen only above `0xA0`, which a pedal reading 0..142 never
reaches.

How the record is found: `0x2724C` runs only for a pedal on VARIABLE, so
`hhcal` (now for any record) stores which record it ran on (`HHOFF`, the
state byte's offset from `0x10000600`) and sets `HHMODE`'s count to
`HHLIVE` (25). The main loop counts it down once per fade step (about 40 ms),
so it reads VARIABLE while `0x2724C` keeps running and SWITCH about 1 s after
it stops. `hhptr` gives the pedal's state byte: the record `0x2724C` ran on
in VARIABLE, record 17 in SWITCH. The raw sample (`VS + 33`), the largest raw,
`H`, the redraw signature and the tile read it. The function pointers that
pick `0x2724C` or the switch routines per record are not referenced as
literals anywhere in the image, so the mode is detected from the calls
rather than from the stock's own flag.

- VARIABLE: the tile as in 0.3R: OPN MID CLS over their zones, ticks, the
  proportional bar, the auto thresholds.
- SWITCH: `Hi-Hat`, `OPN` at the left and `CLS` at the right, the stock
  state's inverted; `Pedal` and a two-state bar, empty when open and full
  when closed; no ticks. `hhcal` does not run in this mode, so the stock
  thresholds stay.
- `F(1 VARIABLE / 0 SWITCH, offset)` is logged 2 s after a fresh state, then
  on each change.

RAM: the USB log sends 40 bytes a transfer; `HHMODE` and `HHOFF` follow
`SBON` in the send buffer's tail (`0x1000FE7B`..`0x1000FE7D`). Both are
cleared at start-up.

### 0.3X

VER `0x0400`. The version nibble ran out at `0x03FF` (0.3W), so past 0.3S the
start-up name comes from `VERNAMES` in `forge/version.py` (`0x0400` -> `V0.3X`);
a version missing there falls back to the old formula.

Pedal calibration from the pedal at rest, not from its largest raw. On the unit
a single 255 spike in 0.3W set the scale, so the bar showed slightly pressed at
rest.

- `hhrest` runs on every pedal sample in `vloop`. A sample within ±4 of the
  previous one counts as steady (`HHCAND`, `HHCCNT`). Once 5 in a row are
  steady (about 200 ms at the sampling rate), the value may move the rest
  reference `REST` (`VS2 + 62`): up at once when it is higher; down by 1 every
  25 steady samples when it sits between `REST - REST/8` and `REST - 6` (a
  slow drift, never a half press). A steady value below `REST/2` lowers
  `HHLOW`, the lowest stable reading (start 255 = none, then 0 is assumed).
  A spike never repeats, so it never counts.
- Bar (`pfill`): `R = max(REST, 36)`, dead zone `R - R/25` (4 %). Empty while
  raw is at or above it, full at or below `HHLOW` (0 when none), linear
  between.
- Thresholds (`hhcal`, the hook at `0x27410`): open = 85 % of `REST`, closed =
  35 % (rest 220 gives 187 / 77), once `REST` is 60 or more; otherwise the
  stock values stay. `Y(0xFF00 | REST, open | closed << 8)` on a change.
- Up+Down reads the key scanner's raw key bits (`0x100027D4`, bit k = key k
  down; written by `0x149A0`, the edge test at `0x14AB4`) instead of `HELD`.
  On home Up/Down are not "held" keys there, so the stock queued no
  combination event and 0.3V never switched. `vloop` switches the boost on the
  edge where both bits are set, logs `A`, and holds `SBARM` at 200 passes; it
  counts down only once both keys are up. `vkey` swallows every Up/Down event
  while both bits are set or `SBARM` is non-zero (the release clicks
  included), before the Left+Down and Up+Right checks, so a stale `HELD`
  (Left or Right, as in the unit's log) can no longer turn Up+Down into the
  view or the metronome toggle.

RAM: the USB log sends 36 bytes a transfer; `HHCAND`, `HHCCNT` and `HHLOW`
follow `HHOFF` (`0x1000FE7A`..`0x1000FE7C`). All cleared at start-up
(`HHLOW` to 255).

### 0.3Y

VER `0x0401` (`V0.3Y` through `VERNAMES`).

The hi-hat pedal is adjustable on the unit, in VARIABLE mode. The two
editable Position Settings fields (Options > Hi-Hat > Position Settings) no
longer go through the stock's four coarse steps. They are points on the
pedal's own travel:

- The travel runs from the lowest steady reading (`HHLOW`; 0 until one below
  half the rest was seen) = 0 to the rest reference (0.3X, the top steady
  reading) = 127. Position p = (raw - low) x 127 / (rest - low).
- OPEN MIN (`0x10000455`, default 100) is the open point: open above
  low + OPEN x (rest - low) / 127. CLOSE MAX (`0x10000456`, default 20) is
  the closed point: closed below low + CLOSE x (rest - low) / 127. With rest
  220 and the defaults that is 173 / 34; OPEN MIN 120 gives 207.
- `hhcal` writes these raw thresholds into `0x1000045D` / `0x1000045E` on
  every `0x2724C` call, so the sound follows, and an edit on the Position
  Settings screen applies at once (thresholds, ticks and labels on the next
  redraw).
- Higher OPEN MIN: the pedal leaves OPN sooner (less travel before MID).
  Lower CLOSE MAX: it has to be pressed further before CLS.
- The bar is (rest - raw) / (rest - low) of its width, with only a 2-step
  jitter zone below rest (`PJIT`), so it moves as soon as the foot presses.
  The ticks sit at the two points.
- The rest reference drifts down (1 per second) only after 30 s of steady
  readings with none in its top 3 % (`HHTOP`, `HHDRIFT`), so a pedal that
  often settles a few steps lower does not pull it down. `HHCCNT` wraps
  from 250 to 226, so a second is exactly 25 samples.
- `Y(rest | low << 8, open | closed << 8)` each time one of them changes
  (from rest 60 up); the once-a-boot `Y` of 0.3Q stays.
- SWITCH mode stays stock.

RAM: `HHTOP` at `0x1000FE7D`, cleared at start-up.

### 0.3Z

VER `0x0402` (`V0.3Z` through `VERNAMES`).

**Pedal with no pedal.** On the unit, 0.3Y's rest reference locked onto 255:
the hi-hat input reads a steady 255 when the pedal is unplugged or the rear
switch is on SWITCH (real rest is about 205..221, fully pressed about 0). A
steady 255 above the reference became it at once, and the real rest, more than
an eighth below, then counted as a press and never pulled it down.

- `hhrest`: a reading of `HHNOPED` (250) or more breaks the steady run and is
  never a calibration point (rest or lowest reading).
- `pfill`: such a reading is no travel (empty bar).
- `HHDRIFT` 30 -> 5: the rest drifts down 1 a second after 5 s of steady
  readings without one in its top 3 % (still only for readings within an
  eighth of it, so a held half press does not pull it).
- `hhmchk`, called on every pedal sample in `vloop` before the sample: the mode
  now (`HHMODE` counting: VARIABLE, else SWITCH) against the one last seen
  (`HHPMODE`, `0x1000FE7A`: 0 none, 1 SWITCH, 2 VARIABLE). On a change, not the
  first one after start-up, the calibration starts again: rest reference
  (`VS2 + 62`) 0, `HHLOW` 255, the steady run and `HHTOP` 0, and the `Y` check
  byte (`VS + 38`) 0 so the new values are logged. Everything else of 0.3Y (the
  Position Settings on the travel, ticks, OPN/MID/CLS) is unchanged.

**SENS while S+ is on.** The home screen (page 0, `0x100029C5`) is the
pad/trigger settings screen. Its SENS field is drawn by `0x11590`: `SENS:`,
a space, `0` and `'0' + (table - 12) / 2`, from the trigger parameter table
(`SENSTAB + 8 x channel + 1`; channel `*(0x345ED + input)`, or
`*(0x10000454)` for the hi-hat inputs 12..14), then `bl 0x10D0A` at `0x11644`
(x 0, right edge `0xEF`, y `0x58`, font 1: 8 x 12). LEV follows at x `0x4C` on
the same line, so the cell at x 64..71 is free.

- `0x11644` now calls `senstext` (a `HOOKS` entry). With `SBON` set and the
  digit a level (1..8): digit + 3, at most 8, and a `+` after it
  (`SENS: 05+`), the same value `SARR` gives the scan. Otherwise it first draws
  a space at x + 64 with the inversion flag (`FONTST + 4`) cleared and then
  restored, so a `+` left from before goes without an inverted box on the
  selected field.
- Only the text on the caller's stack changes. The edits (`0x17A64` and its
  siblings at `0x17B74`, `0x17DB4`, `0x17E9C`) read and write the table, the
  save path (`0x2B384`) copies the table: neither sees the drawn text, so they
  stay on the kit's own value. The emulator runs `0x17A64` with the boost on:
  18 -> 16 in the table, `SARR` 22.
- On the Up+Down switch, with the view off on page 0, `vloop` calls `0x11590`
  so the field shows the change at once (with the view on it is not drawn over
  the grid; the stock redraws the whole home screen when the view closes).

**N/A.** The kit loader sets a layer record's `+0x1D` from the file's layer
marker (`0x2AE96`: block 2 `0x80` / `0xA0` == `0xAA`; the save path
`0x2A64E` writes `0xAA` or `0xFF` back from it). `prole` now, for a card input
(`+0x0D` of its settings entry non-zero), checks both layers' `+0x1D`
(`*(kit + 4) + 0x6C + 0x88 x input + 0x1D` and `+ 0x44`): neither present
reads `N/A`. A built-in input (`+0x0D` 0) keeps its stock name and role.
This covers pads, Ext1/Ext2, Kick and the hi-hat locations.

**Left/Right on the grid.** The home page installs its Right / Left click
handlers (`0x100029C4 + 0x20` / `+ 0x24`) by its cursor field (`0x157C0`,
field byte `0x100001E8`): field 0 the kit (`0x1580F` next, `0x15673`
previous), field 4 the sample, any other field the no-op `0x153E3`. With the
cursor elsewhere, Left/Right on the grid did nothing. The dispatcher
(`0x14D40`) reads the handler after `KEYNEXT` (our `evlog`/`vkey`), so `vkey`,
for a Left/Right click with the view on page 0 and the cursor not on the kit
field, stores the field in `0x100001E9` (the previous field the stock redraw
uses), sets it to 0 and calls `0x157C0`, then lets the click pass. Not while a
kit loads (`*kit + 8` = 2: the stock's no-ops stay). The stock screens with the
view off are unchanged; after the view closes the cursor is on the kit field.

**Tempo repeat.** On home Up/Down are not "held" keys, so the stock queues no
repeats for them. `tempo_rpt` (every `vloop` pass) reads the raw key bits
(`KEYS`): with the view on, page 0, the metronome on and no boost hold
(`SBARM`), a lone Up or Down (no other key down, so never Up+Down or Up+Right)
steps the tempo through the stock `0x165E0` / `0x165AC` (clamped 30..280)
`RPTDLY` (800 ticks, 400 ms) after the press, then every `RPTIV` (90 ms), every
`RPTIVF` (40 ms) after 18 steps. Time is `now()` (0.5 ms ticks). Once a repeat
has stepped, `vkey` swallows Up/Down clicks without a step while the key is
held and the release click after it (up to `RPTEXP`, 200 ms after the release).

RAM: the USB log sends 32 bytes a transfer (was 36); `SARR` moved to
`0x1000FE60`. `HHPMODE` `0x1000FE7A`, `RPTS` `0x1000FE7B`, `RPTN`
`0x1000FE7C` (halfword), `RPTC` `0x1000FE7E`; all cleared at start-up and with a
fresh view state.

### 0.4

VER `0x0403` (`V0.4` through `VERNAMES`). New numbering from here: a feature
bumps the number (0.4, 0.5, ...), a fix adds a letter (0.4A, 0.4B, ...). VER
stays a build counter for the boot log.

**Kit lock.** Left+Right, either order, toggles it; while it is on no kit
change happens. RAM only: off at every start-up.

State at `LOCK` = `0x1000FFFC` (the log ring gave up its last packet, 68 -> 67):
`+0` flags (bit 0 locked, bit 1 ready, bit 2 press taken by the stock), `+1`
`LKARM`, `+2` the halfword `LKMAGIC` (`'LK'`). `lkget` treats any other magic
(power-on garbage) as unlocked and not ready. The banner hook and a fresh view
state clear all four bytes.

Toggle (`lkpoll`, every `vloop` pass), read from the scanner's raw key bits
(`KEYS`, bits 2 and 3) as 0.3X does for Up+Down:

- Both bits set, `ready`, `LKARM` 0 and no kit loading: bit 0 flips, `k(locked,
  kit)` is logged and `LKARM` is held at `LKHOLD` (200 passes). It counts down
  only once both keys are up, so one press is one switch.
- `ready` is set only on a pass where the two keys are not both down. A
  Left+Right hold from power-on (the stock factory reset; where the stock
  checks it was not traced) therefore never switches the lock, and its events
  pass to the stock.
- `vkey` swallows every Left/Right event while both bits are set or `LKARM` is
  non-zero, before any other Left/Right handling (the 0.3Z grid kit switch).
- Loading: while the kit's flag (`*kit + 8`) is 2, a Left+Right press sets
  flags bit 2 and is left to the stock: the load page's `+0x40` handler
  (`0x1F960`, Right with Left held) still cancels the load. Bit 2 clears when
  the keys are released, so a load that ends during the hold does not switch
  the lock either.
- With the view off on the home page (page 0), the toggle calls the stock kit
  line `0x10EBE` so the `L` appears or goes at once. With the view on, the lock
  is part of the redraw signature.

Blocking, while bit 0 is set:

- `vkey`: a Left/Right click or repeat (type 1) is swallowed when the view is
  on and the page is home (Left/Right are the grid's kit keys), or when the
  page's handler for it (`0x100029C4 + 0x20` Right / `+ 0x24` Left, which the
  dispatcher reads after our hook) is the stock kit step `0x1580F` / `0x15673`.
  That covers the home kit field (`0x157C0`) and the other pages that install
  them (`0x183D2`, `0x190E0`). The sample field's Left/Right, menus, Save
  (Down+Right), the metronome keys, tempo and S+ are untouched.
- Gates on the stock's own calls of the kit routines: the kit request state
  machine `0x1A7B6` (main loop, state byte `0x100001FF`; requests come from
  `0x1693C` previous, `0x16968` next and `0x1A784` by number, the Program
  Change path) calls `0x1580E` at `0x1A860`, `0x15672` at `0x1A866` and
  `0x15968` at `0x1A870`; a page handler at `0x191E6` / `0x191F2` calls
  `0x1580E` at `0x191EC` and `0x15672` at `0x191F8`. Each of these `bl` now goes
  to `kgnext` / `kgprev` / `kgsel`, which return at once while locked and call
  the stock routine otherwise. The state machine still finishes its request
  (state 4).
- Not blocked: the card-removal fallback `0x1E398` (a card kit whose card is
  pulled goes to kit 1 by direct writes); the lock stays on.

Drawing:

- Kit cell (view on), locked: both arrows are drawn whatever the kit, pointing
  in at the number, `>16<`: tip at `KX + 27` pointing right and at `KX + 52`
  pointing left, the same four columns each as the outward arrows (tips at
  `KX + 24` and `KX + 55`), so nothing moves. Also while a kit loads.
- A 7x7 padlock (`padlock`: 3-wide shackle on two 2-high legs, 7x4 body, 1x2
  keyhole) at `KX + 71..77`, `GY + 19..25`, the bottom right opposite `S+`,
  drawn before the cell is inverted (white on black); not while the kit bar is
  on that line. Unlocked, the grid is byte for byte as in 0.3Z.
- Stock home screen: `0x10EBE` draws `KIT NN:` and the name in font 2, then
  for a card kit `C` inverted and right-aligned at x `0xEF` (`bl 0x10D0A` at
  `0x10F90`). That call now goes to `lctext`, which passes `LC` instead of `C`
  while locked: the `C` box stays where it was and the `L` box sits just left
  of it. For a built-in kit (no `C`) the name call at `0x11006` goes to
  `lbtext`, which then, while locked, draws `L` inverted and right-aligned at
  `0xE7`, the same columns as the card kit's `L`, and puts the text state's
  inversion and alignment (`FONTST + 4`, `+ 5`) back. `0x10808` clears the line
  from x `0x38` before each redraw, so the `L` goes with the next one.

**Start-up kit.** A line `@LOCK=NAME` in `KITS/ORDER.TXT` (any case, spaces
around `=`, NAME the kit file name with or without `.KIT`) starts the unit on
that card kit, locked. Nothing is written anywhere: the stock has no saved
start-up kit (see the corrected note under 0.3J).

- State `SK` = `0x1000FE3C`, the log state's last word, unused before: `+0`
  state (0 not parsed, 1 request pending, 2 taken, 3 selected and loading, 4
  locked, 5 nothing to do / given up), `+1` the kit number, `+2` the `SECS`
  low byte when it started. `flush` clears it on its first pass, before any
  sort.
- `skparse`, at the end of a successful sort (`sortkits`, `BUF` still holds
  the file), once a boot (state 0 only; every kit change rescans `KITS` and
  sorts again): finds the line, then walks the sorted card list and compares
  names (up to 12 characters, case-insensitive, to the dot). Found at place i:
  kit number 10 + i, state 1, `@(1, number + 1)`. Not in the list: state 5,
  `@(2, 0)`. No line: state 5, nothing logged (the ring keeps room for the
  dump). `prio` never takes the line as a kit entry (no kit name starts with
  `@`).
- `skpoll`, every `vloop` pass. State 1: calls the stock select-by-number
  request `0x1A784(number)`, which refuses unless the page is home, the loader
  is idle (`0x10002AA4`, `0x10000370`), no kit loads and no request is pending
  (`0x100001FF` = 0). Taken when `0x100001FF` reads `1, 2, number`: state 2.
  So the start-up kit's own load is never fought. The state machine
  `0x1A7B6` then rescans and calls `0x15968` through the `kgsel` gate, which
  lets it through: the lock is still off. States 1 and 2 give up after
  `SKWAIT` (10) `SECS` steps, about 10 s: `#(0, number + 1)`.
- Once the kit number is the one asked for: state 3. When its load ends
  (`*kit + 8` = 3) the lock goes on, state 4, `#(1, number + 1)`, and with the
  view off on home the stock kit line is redrawn (its `L`). Another kit before
  the load ended (the load cancelled): state 5, `#(2, ...)`, no lock.
- After that Left+Right unlocks and locks as usual; the start-up kit is not
  asked for again until the next power-on. If the user locks by hand before
  the request is taken, the gate blocks it and it gives up after 10 s.

Tests: the toggle in both orders and as a long hold, once per press, the
release click swallowed, the log; a hold from power-on (start-up `0x14206` run
with both keys down) never locks and passes; Right with Left held during a load
passes and does not lock; locked Left/Right on the grid and on the stock kit
field swallowed, the sample field and other keys not; the state machine
`0x1A7B6` run for real with the three kit routines stubbed; the gates; the kit
cell (arrow columns, the number line unchanged, the padlock, only those pixels
differ, BPM line clear of it, with `S+`, while loading); the stock `0x10EBE`
run for real (texts and the `L` box columns); the start-up kit: the parse
(with and without the line, odd case and spaces, `.KIT`, an unknown name, a
prefix, no `@`, the sort unchanged, once a boot, cleared on the first pass),
the request through the real `0x1A784` (taken; refused while another request
is pending, off home, while a kit loads; given up after 10 s across the
counter's wrap), the lock only after the load ends, the abort, and the state
machine selecting it through the gate. A one-off run also drew the grid
in six states and the stock kit line with 0.3Z and 0.4 (unlocked): identical.

### 0.4A

VER `0x0404` (`V0.4A`). A fix of the 0.3P metronome offset: it was the offset
from the nearest 8th, so a hit near a 16th read about +160 one time and -160
the next. Now each hit snaps to the nearest straight 16th and shows the count
it landed on and the surplus.

**Where the bar is.** The firmware keeps it. The callback `0x2C758` works its
counters at `MSEQ` = `0x10000A44`: `+0` the clicks since the last beat, `+1`
the beats since the bar's first, `+2` the clicks between two beats (0 when the
click is a quarter; `0x2CCD8` and `0x2D416` set it from the click value and the
time signature), `+4` the sequencer ticks per click. With the first-click flag
(`slot + 0x13`) it plays note `0x363FE[MSTATE + 3]` and zeroes `+0` and `+1`;
on a later click, `+0 < +2` plays a click between the beats (table `0x363B6`,
`+0` counts up), anything else plays the beat note `0x363F5[+1 + 1]` (`0x16`,
`0x17` ...), zeroes `+0` and counts `+1` up. The beat notes run to `0x1D`, nine
of them, and `0x2D416` takes a bar of 1..9 beats into `MSTATE + 6` (0 or more
than 9 sets `MSTATE + 3`: no accent, every click the same note); `0x2CCD8`
rebuilds `+0` and `+1` from the slot's position. So `+1` is the beat in the
bar, and the first-click flag marks beat 1. Read off the disassembly; that the
flag comes at every bar (and not only at the start) is not checked on the
unit, which is why the beat is also taken modulo the bar's beats where it is
read: a flag only at the start still counts 1..4 from the first click.

**Click capture** (`mcheck`, in front of `0x2C758` as since 0.3P). Every click
still counts in `VS2 + 60` (the `Q` log). Only a beat click sets the grid: its
time into `VS2 + 56` and its beat into `MBEAT` = `SARR + 31` (`0x1000FE7F`,
the last free byte of the send buffer area):

- first-click flag (with `MSTATE + 4` clear): beat 0;
- accent on (`MSTATE + 3` clear): `MSEQ + 0 < MSEQ + 2` is a click between the
  beats (counted, no grid point); else beat `MSEQ + 1 + 1`, read before the
  callback counts it;
- no accent: every click is a beat, `(MBEAT + 1) & 3`, so the beats count 1..4
  from the first click after the metronome was switched on.

**Snap** (`hitbpm`, metronome on, a beat click in the last 8000 ticks, tempo
30 or more): `x = (hit - click) x BPM` ticks; a 16th is 30000 of `x`
(`30000 / BPM` ticks, `15000 / BPM` ms), so `k = (x + 15000) / 30000` is the
nearest 16th and `x - 30000 k` (-15000..14999) the rest, `rest / (2 BPM)` ms
rounded half away from 0. The surplus is never past half a 16th: 250 ms at 30
BPM, 62 at 120, 26 at 280. The count is `(MBEAT mod n) x 4 + k`, its beat taken
mod `n` again (a hit past beat 4 is in the next bar), where `n` is
`MSTATE + 6` when it accents and is 1..9, else 4. A hit just before a click
reads against the click before: `k` = 4 is the next beat.

The value slot (`VS2 + 22`, flag 4) holds the count in bits 10-15 (beat x 4 +
16th) and the surplus in bits 0-9, signed. Out of time is `|surplus|` past
the limit `min(TOL_MAX_MS, TOL_PCT % of a 16th)` with `TOL_MAX_MS` = 50 and
`TOL_PCT` = 35 (was `min(30 ms, 20 % of an 8th)`): the cell flashes as before.
From the same 16th the snap uses, `15000 / BPM` ms, the limit is `(TOL_PCT x
150 + BPM / 2) / BPM` ms (rounded), capped at 50: 30 to 106 BPM 50 ms, 120 BPM
44, 150 35, 200 26, 280 19. A fixed limit would never flash at fast tempos,
where half a 16th is below it; 35 % of a 16th leaves the outer 15 % on each
side of a 16th's half way as out of time at any tempo.

**Drawing** (`pbpm`): the beat `1`..`9`, then `e`, `&` or `a` for the 2nd,
3rd and 4th 16th, a space (3 px), then the surplus signed, without a sign when
0: `2& +6`, `1 -3`, `3e +41`, `4a 0`. Right-aligned to the cell's tempo field
as before (pads `x + 77`, strips `x0 + 115`); the role is cut to fit before it.
The widest, `4a -250`, is 7 characters and fits the 8-byte buffer with its NUL.

Metronome off, the hit tempo is unchanged.

Tests: the click capture (beat 0 on the first-click flag, beats from `MSEQ +
1`, a click between beats counted but no grid point, no accent counting 1..4,
no click); the 16 grid points of a bar (`1` .. `4a`), small surpluses (`2 +6`,
`2& -3`, `3e +41`), both sides of a 16th midpoint (`1e +62`, `1& -62`), the
limit at 30, 96, 120, 150, 200 and 280 BPM (50 50 44 35 26 19 ms), on both sides,
in time at the limit and out 1 ms past it, the wrap past beat 4 into the next bar, a
3-beat bar, no accent, a garbage `MBEAT`; 30, 96, 120 and 280 BPM against the
same arithmetic in Python (non-integer 16ths at 96 and 280); the drawn fields
(`2 +55` inverted, `2 -20`, `2& +6`, `3 0`, `4a -44`, the role cut before
them); metronome off unchanged; the flash, borders and fade as in 0.3P.

### 0.5

VER `0x0405` (`V0.5`). The pad backlights (the blue line around each pad)
follow the hits.

**How the stock drives them** (read off the disassembly). Eight GPIO lines,
`P2.0`..`P2.7`, one per pad, with `P3.27` as the common enable (`0x14F54`
sets the pins up; `P3.27`..`P3.30` could select four rows, only row 0 is
used). No LED driver, no timer PWM: the timer 0 interrupt (`0xE568`, every
tick, 0.5 ms) calls `0x14FEA`, a software PWM that also reads the keys. Pad
`p` is lit on the ticks of an 8-tick period (4 ms, 250 Hz) whose place in it
(`0x100029A8`, 0..7) is below its level, the byte `0x100001D4 + p` (0..8):
nine levels. The period's last tick reads the keys from `P3.16`..`P3.23`.

The stock sets the levels with `0x150BC(led, level, others)` (every LED to
`others`, then that one to `level`) and `0x15130(level)` (all). At start-up
`0xDC3E` sets all to 1 (dim). Every hit path (pads `0x2C2AC`, the hi-hat branch
for a HAT-mode pad, the per-layer play `0x2B518`, MIDI notes in `0x1C5E4` and
`0x1CF30`) calls `0x150BC(pad, 8, 1)`: the pad hit last stays full, the others
dim, until the next hit. A hit on a trigger input calls `0x15130(1)`. Hits are
handled in the timer 1 interrupt (`0x287F2` calls the input handler, `0x2B9DA`
on the home page); `0x150BC` can run up to three times for one hit. The
factory test loop (`0x2F768`) runs its own animation (`0x2F06E`, a chase, then
all off). The menus have no backlight setting; the only other user is the factory
`LED TEST`. Nothing else shares those pins.

**Pad modes** (kit settings `+ 0x12 + 14 x pad + 0x0A`, the strings `MONO`
`POLY` `LOOP` `STOP` `TMP` `CLK` `HAT` in that order):

| Value | Mode | What the stock does on a hit | Light |
|---|---|---|---|
| 0 | MONO | plays the sample, a new hit cuts the last | fade |
| 1 | POLY | plays the sample, hits overlap | fade |
| 2 | LOOP | plays it looping; the sound engine (a separate chip, fed SysEx and notes) starts and stops it, the ARM keeps no state | on while the loop plays, off when not |
| 3 | STOP | no sound: all sound off (`0x29370`: CC 120, metronome stop) | fade (it stops every loop) |
| 4 | TMP | plays the sample and taps the tempo (`0x2B828`, 4 taps) | fade |
| 5 | CLK | no sound: the metronome on or off (`0x2C0E2`) | on while the metronome runs |
| 6 | HAT | plays the hi-hat location the pedal picks | fade |

No mode holds a sample while the pad is held. Since the ARM cannot see the
engine's loops, the patch keeps a bit per pad: a hit on a LOOP pad toggles it,
all sound off (a STOP pad, a kit load: `0x18CCE`, `0x1A236` and others) clears
every bit, and a pad no longer in LOOP mode loses it. Not modelled: a loop the
engine cuts through a mute group.

**What 0.5 does.**

- `ledtap`, at the first instruction of `0x150BC`: a call `(pad, 8, 1)` is a
  hit on that pad (`ledhit`), then the stock routine runs as before. A LOOP
  pad toggles its loop bit (calls for the pad that toggled last within
  `LDEB` = 40 ticks are the same hit); any other pad gets its hit time and a
  fade bit. The fade length is taken at the hit: the pad's hit tempo (the
  grid's running mean, `bpmof`) down to a multiple of `FADE_STEP_BPM` = 40,
  one beat of that, `120000 / step` ticks, at most `FADE_TICKS` (`FADE_MS` =
  1500); no tempo, under 80 BPM or the metronome on (the grid shows counts):
  1.5 s. 80-119 BPM 750 ms, 120-159 500, 160-199 375, 200-239 300, 240-279 250,
  280 and up 214. A tempo that changes later does not touch a running fade.
- `ledtick`, every main-loop pass from `vloop`: the wanted level per pad,
  0..32: 32 while its loop plays; a CLK pad 32 while the metronome is on;
  else, fading, `ceil(32 r^2 / L^2)` with `L` its length and `r = L - ticks
  since the hit` (full at the hit, dark at `L`); else 0.
- `ledisr`, in place of `bl 0x14FEA` in the timer 0 interrupt: at a period's
  start each pad's PWM level becomes `(wanted + remainder) / 4`, the remainder
  kept, so 32 levels show as the stock's 9, alternating over 4 periods (16 ms);
  on every tick the 8 levels go into `0x100001D4` before the stock scan reads
  them. What the stock writes there in between (a hit's 8 and 1s, the start-up
  1s) never reaches the pins: no flicker during a load or a hit.
- Ownership: the main loop gives the interrupt 1 s (`LBOWN` ticks) on each
  pass. `ledusb`, in place of `bl 0x2F06E` in the factory test loop, ends it at
  once, so the stock animation shows; a hit there is the stock's alone. USB
  storage mode has no animation: it stalls the main loop. A main
  loop that stalls holds the levels still, past 1 s the stock's show.
- `ledsoff`, at the first instruction of `0x29370`: clears the loop bits.
- The velocity bars fade over the same length per pad (`padfade`: a step of
  `VSTEP` = 24 ticks takes `24 x 127 / L` off), so a bar and its light go dark
  together; Ext, Kick and the hi-hat fall one per 24 ticks, 127 to 0 in 1.52 s
  (was one per 16, about 1 s). The ticks left over carry to the next step.
- Applies on every page, grid on or off. The stock's "last hit pad stays lit"
  is gone, also on the pad edit pages.

**Kit order.** The card kit sort by `NAME=PRIORITY` lines is gone (see
**ORDER.TXT**): card kits keep the stock order, by file name, and `ORDER.TXT`
is read once a boot for the `@LOCK` line only (`orderread`, in place of
`sortkits`; `prio` removed). The `@LOCK` kit's number is 10 + its place in the
stock list. Tests: the order untouched by `NAME=PRIORITY` lines, the `@LOCK`
numbers in the stock list (SMDRUMS 16, USER_001 19), no second read once the
start-up kit is settled.

**RAM.** Main SRAM is full (data to `0x1000FA20`, the stack to `0x1000FE20`,
the patch to the end), and the log ring cannot shrink without losing the boot
dump. The state (72 bytes at `0x20000000`, the peripheral SRAM) starts with
the magic `LED5`; power-on garbage reads as no state, and the interrupt leaves
the LEDs alone until the main loop has run. Every LPC177x/8x and 407x/8x part
with 64 KB of main SRAM has at least 16 KB there, with no power bit; that it
is there on this unit is read off the part's family, not checked on it. The
bit bytes change with `ldrexb`/`strexb`, as both interrupts and the main loop
touch them.

Tests: power-on garbage (the interrupt leaves the stock levels), idle dark
(the stock's 1s replaced), a hit (the stock routine unchanged, pad full, the
rest dark), the fade every 40 ticks against the formula, lit just before
1.5 s and dark at it, the PWM ticks over 4 periods equal to the wanted level
(18 as 4, 5, 4, 5), a retrigger, two pads on their own, calls that are not
hits, a LOOP pad (3 calls one toggle, held 10 s, off at the next hit, two
loops, all sound off, a mode change), a stalled main loop, ownership ending
and coming back, the USB loop; the lengths at the step edges (0, 39, 40, 79,
80, 119, 120 ... 300 BPM), lit 1 tick before and dark at the length for 0..280
BPM, the metronome on, a tempo change mid-fade, the bar and light ending
together at 0, 120 and 240 BPM, and each mode (MONO, POLY, STOP, TMP, HAT fade,
CLK follows the metronome). The stock scan is a Python model in the tests.

Not checked on the unit: everything above. In particular that the peripheral
SRAM is there (if not, the unit would hang at start-up: flash the official
files to recover), that `P2.n` is pad `n + 1` (the stock lights the pad it
plays, so the mapping is the stock's), how 1/32 steps look, and that the
engine toggles a LOOP pad on each hit as the bit does.

### 0.6

VER `0x0406` (`V0.6`). Control over MIDI: SysEx commands on USB MIDI or the
5-pin MIDI In select and lock kits, run the metronome, set the tempo and the
stock Ext. Clock, switch S+ and the play view, read and edit the home screen
pad settings and the Options page globals, and read state and metrics. A
hit stream and state-change events report what happens on the unit.
`firmware/spadctl.py` is the host side.

**How the stock receives MIDI** (read off the disassembly).

- USB: the OUT endpoint interrupt (`0xFB3C`) only queues the 4-byte USB-MIDI
  packets (`0x1000E730`). The main loop (`0xDDD2` → `0x2D992`) unpacks them
  by their code index into a 2048-byte byte ring (`0x1000EF74`: +0 write,
  +4 read, +8 the bytes; CIN 4 and 7 three bytes, 6 two, 5 and 15 one; an
  `F8` also calls the clock routines `0x1CA6E` and `0x1C32A`), then `0x2D970`
  calls the parser `0x1CD2A(record 0x10005C4E, ring, write, read)` at
  `0x2D98A`, which returns the new read index.
- 5-pin: UART0 (`0x4000C000`, IRQ 5, handler `0xF0FA`) fills a 2048-byte ring
  (the record `*0x100002C4`: +0x14 write, +0x18 read, +0x1C the buffer) and
  calls `0x1CA6E` for an `F8` in the interrupt. The main loop (`0x1C7E4`, from
  `0xDDCA`) calls the parser `0x1C3BC` at `0x1C800`, which reads until read
  meets write. The same routine drains the 5-pin out queue (`0x10005844`,
  1024 bytes, write `0x10005CB8`, read `0x10005CBC`) to the UART.
- What the parser does: Note On/Off play the input the note is mapped to
  (`0x2C404`, and light its pad, `0x150BC`); CC `0x78`/`0x7B` (all sound/notes
  off) go to the engine; Program Change, when Receive Program Changes is YES
  (`kit + 0x7ED7` = 0), stores the program (`kit + 0x7EDB`) and a flag
  (`+0x7EDA`), and `0x153E4` hands it to the kit queue (`0x10005D0C`), which
  `0x1A88E` turns into a kit request (`0x1A784`) after `0x7D0` ticks (1 s),
  for programs under `0x63`. SysEx is collected up to `0x30` bytes and then
  dropped: the stock does nothing with it. Clock (`F8`) is used only with
  Ext. Clock RECEIVE (below); `FA`/`FB`/`FC` are ignored.
- **A Program Change is blocked by the kit lock.** Its request goes through
  the same state machine (`0x1A7B6`) whose kit select the 0.4 gate (`kgsel`)
  holds while the lock is on. Test: a Program Change while locked loads nothing.

**The stock Ext. Clock** (`kit + 0x7ED9`: 0 OFF, 1 SEND, 2 RECEIVE, the
Options MIDI page). In RECEIVE, `0x1CA6E` times 30 clock intervals on the
timer 0 tick count (`0x1000582C`, 0.5 ms), works out the BPM in floating
point, rounds it, clamps it to 30..280, writes the tempo and sets a flag
(`0x1000582C + 0x14`) that `0x1C32A` applies through the metronome's own
setter (`[*0x10000A4C + 0x10]`). One reading per 30 clocks (1.25 beats) is
already an average over 30 intervals, so jitter mostly cancels; there is no
start/stop. In SEND it sends `F8` every 8 ticks. 0.6 does not add a clock
follower of its own: `clock on` sets this setting to RECEIVE (global 15). What
0.6 adds is the transport flag (off by default): with it on, `FA` (start) and
`FB` (continue) start the metronome and `FC` stops it, through the stock
start/stop the Up+Right hotkey uses, from USB or 5-pin. Tests: the stock
follower run for real at 60, 96, 120, 174 and 280 BPM (read back within
1 BPM), clamped at 20 and 400 BPM, and within 1 BPM with 1 ms of jitter per
clock; transport start, continue, stop, and nothing while it is off.

**Where 0.6 hooks.** Both parser calls (`0x2D98A`, `0x1C800`) go through a
tap (`usbrx`, `dinrx`) that runs the stock parser first, unchanged, and then
reads the same new bytes for our messages (USB: the bytes between the read
index it was given and the one the parser returns; 5-pin: from where the read
index was to where it ends up). Both run in the main loop, so commands run
there too, never in an interrupt. Each port has its own assembly buffer: a
message is ours only when it starts `F0 7D 43`; realtime bytes (`F8`..`FF`)
inside it are skipped, any other status byte drops it unanswered, more than
64 data bytes gets a length NAK at its `F7`. The stock parser still sees our
SysEx and drops it as before.

**Framing.** Manufacturer ID `0x7D` (non-commercial), all data 7-bit.

| Direction | Bytes |
|---|---|
| host → unit | `F0 7D 43 cmd data... F7` |
| unit → host, reply | `F0 7D 53 seq 72 cmd status data... F7` (`72` = `r`) |
| unit → host, event | `F0 7D 53 seq 65 field v1 v0 F7` (`65` = `e`) |
| unit → host, hit | `F0 7D 53 seq 68 loc vel layer flags count s1 s0 F7` (`68` = `h`) |

`seq` counts replies, events and hits (0..127), apart from the log's own
count. Numbers wider than 7 bits are sent high group first: u14 as 2 bytes,
u21 as 3, u28 as 4. Names are 12 bytes, padded with zeros. The debug log
(`F0 7D 53 seq tag` + 6 bytes) shares the port; its tags are never `r`, `e`
or `h`. A reply goes back where the command came from: USB replies through
the log's send path (`flush`, after the log ring is empty, a whole message at
a time), 5-pin replies into the stock 5-pin out queue (dropped whole when it
has no room).

**Status codes**

| Code | Meaning |
|---|---|
| 0 | OK |
| 1 | Unknown command |
| 2 | Wrong length |
| 3 | Out of range |
| 4 | Busy: not on the home page (the stock refuses the same there), a kit request pending or a kit loading |
| 5 | Not found |
| 6 | Not supported |
| `7F` | One item of a multi-part reply (kits, metrics) |

A NAK is a reply with that status and no data. Every command gets exactly
one reply, or a summary (status 0) and its items (status `7F`).

**Commands.** `?` is `7F` or no byte: a query.

| Cmd | Name | Data | Reply data |
|---|---|---|---|
| `01` | hello | | protocol (1), VER u14, version text (`0.6`) |
| `02` | state | | see below |
| `03` | kits | start (1..), count (1..16) | total, start, count; then per kit (`7F`): number, card, name |
| `10` | kit | number 1..total | number |
| `11` | kit by name | 1..12 letters | number (case ignored, whole name) |
| `12`, `13` | next, previous kit | | number (range at the ends) |
| `14` | lock | 0, 1, ? | lock |
| `20` | metronome | 0, 1, ? | on |
| `21` | tempo | u14 30..280, or none | tempo u14 |
| `22` | tempo step | 1 up, 0 down | tempo u14 |
| `23` | metronome page | | 1 |
| `24` | transport (`FA`/`FB`/`FC`) | 0, 1, ? | on |
| `30` | S+ (sensitivity boost) | 0, 1, ? | on |
| `31` | play view (grid) | 0, 1, ? | on |
| `32` | pan mirror (0.8) | 0, 1, ? | on |
| `40` | get pad | location 1..17 | location, the fields 1..12 below, card sample, field 13 u14 (1.0RC3; 0 for a card sample) |
| `41` | set pad | location, field 1..12, value; or location, 13, number u14 (1.0RC3) | location, field, value as sent |
| `42` | get globals | | count (17), 17 values u14 |
| `43` | set global | id 1..17, value u14 | id, value u14 |
| `44` | save | 1 globals (0 kit: not supported; why: 1.0RC3) | 1 |
| `45` | USB storage mode (1.0RC4) | seconds u14; then seconds, token u14; or none | token, seconds; or how the last stay ended |
| `50` | metrics | | summary; then per location (`7F`) |
| `51` | metrics reset | | none |
| `52` | hit stream | 0, 1, ? | on |
| `53` | events | 0, 1, ? | on |

Kit select over SysEx works while the kit is locked: the host asked for that
kit by name or number, so the lock lets that one request through (the kit
number + 1 in `MX + 5`, which `kgsel` checks and clears) and stays on. The
request is the stock one (`0x1A784`), as the hotkeys use. Kit 1..10 are the
built-in kits, then the card kits in the stock (file name) order.

The state reply: kit, card kit, lock, S+, view, metronome, tempo u14, beats in
the bar, Ext. Clock (0 OFF, 1 SEND, 2 RECEIVE), pedal mode (0 none yet, 1
SWITCH, 2 VARIABLE), pedal state (0 open, 1 mid, 2 closed), pedal raw u14,
loading, the input loading, its percentage, card present, card kits, page,
the `@LOCK` state (0 not read yet, 1 request pending, 2 taken, 3 selected,
4 locked, 5 none, not found or gave up), the `@LOCK` kit (1-based), uptime in seconds u21, flags (bit 0 stream, bit 1
events, bit 2 transport), the kit's name, the `@LOCK` kit's name, and from 0.8 the pan
mirror.

**Pad settings.** Locations 1..17 are the stock inputs: pads 1..8, Ext1 A/B,
Ext2, Kick, hi-hat open, mid, closed, pedal, splash. The fields are what the
stock home screen edits, written by stepping the stock Left/Right handlers
(the field table at `0x19454`) with the input set to the one asked
(`*(0x100009A8) + 0x20C`, put back after, timer 1 held off around it), so the
sound engine is told, the stock limits hold and Save Kit stores it. With the
play view on, the screen commands the handlers queue are taken back and the
grid redraws; with it off on the home page the stock redraws its own fields.

| Field | Name | Values | Stock handlers (dec / inc) |
|---|---|---|---|
| 1 | tune | -4..4, sent + 64 | `0x180BA` / `0x18126` |
| 2 | sens | 1..8 | `0x17A64` / `0x17D92` |
| 3 | level | 0..10 | `0x177EE` / `0x17856` |
| 4 | pan | L4..R4 as -4..4, sent + 64 | `0x1798E` / `0x179FA` |
| 5 | reverb | 0..10 | `0x178BE` / `0x17926` |
| 6 | note | 0..127 | `0x17726` / `0x1778A` |
| 7 | mode | 0 MONO, 1 POLY, 2 LOOP, 3 STOP, 4 TMP, 5 CLK, 6 HAT | `0x17406` / `0x17512` |
| 8 | mute group | 0..16 | `0x16D16` / `0x16F02` |
| 9..12 | velocity A min, A max, B min, B max | 0..127, A min ≤ A max, B min ≤ B max | written to `*(kit + 4) + 0x26 + 4 x input`; card samples only |
| 13 | sample (1.0RC3) | 1..200, a u14: the number of a built-in sound as the home screen shows it | `0x1541C` / `0x154FC`; built-in inputs only |

Changing a card sample is not offered: the stock picks one by browsing the
card and loading it, which is not a field step. Set pad and save
are busy off the home page and while a kit loads.

**Globals** (the Options pages), id, name, values:

| Id | Name | Values | Where |
|---|---|---|---|
| 1 | metro_sound | 0 VOICE, 1 METRONOME, 2 CLAVES, 3 STICKS, 4 COWBELL, 5 BEEP | `*(*0x1000E37C)`, the engine told (`0x2D50A(0, 0, v, 0)`) |
| 2 | tempo | 30..280 | the stock tempo steps |
| 3 | metro_level | 0..10 | `kit + 0x7ED3` |
| 4, 5 | tsig_beats, tsig_note | 1..9; 2, 4, 8, 16 | `0x100029C4 + 0x69`, `+ 0x6A`; the setter `[*0x10000A4C + 0x14]` and `0x2D50A(1, beats, note, 1)` |
| 6, 7, 8 | footswitch1, footswitch2, simultaneous | 0 STOP ALL, 1 NEXT KIT, 2 PREV KIT, 3 TEMPO, 4 CLICK | `0x1000DB18` + 0, 8, 16; `0x16996(slot)` installs the action |
| 9, 10 | hh_open, hh_close | 0..127, CLOSE ≤ OPEN | `0x10000455`, `0x10000456` (Position Settings) |
| 11, 12 | rx_channel, tx_channel | 0..15 (channel 1..16), rx 16 = ALL | `0x10005C46`, `0x10005C47` |
| 13, 14 | rx_program, tx_program | 0 YES, 1 NO | `kit + 0x7ED7`, `+ 0x7ED8` |
| 15 | ext_clock | 0 OFF, 1 SEND, 2 RECEIVE | `kit + 0x7ED9` |
| 16 | pad_curve | 0..7 (curve 1..8) | `kit + 0x7ED6` |
| 17 | auto_shutdown | 0 OFF, 1 15 MIN, 2 60 MIN | `0x10002BF8`; `0x15EFA` re-arms the timer |

Save globals calls the stock Save Global Settings (`0x2F854`, which writes the
record to the external SPI flash chip at `0xB000`; see **Code space** under 0.9), only from the home page. Saving a kit
writes the card through the stock Save/Copy menu's state machine, which 0.6
does not drive: use the stock Save menu (Down + Right) for that.

**Metrics.** Per location: hits, the sum and the largest velocity, and with
the metronome on (the 0.4A count) hits in time, out of time and the sum of
|surplus| in ms; hits while a kit loads are not counted. The summary: kit
loads, the last load's time in ms, commands, NAKs, log messages dropped, hits
dropped from the stream queue, our own replies dropped (u21, u21, u21, u21,
u14, u14, u14). Item: location, hits u21, velocity sum u28, largest, in time
u21, out of time u21, |surplus| sum u28. Reset with `51`.

**Hit stream** (off by default): one message per hit: location 1..17,
velocity, layer (0 A, 1 B alone), flags (bit 0 counted against the metronome,
bit 1 out of time), the count (beat x 4 + 16th, as the play view's `2&`),
surplus ms + 512 u14. The timer 1 interrupt queues the hit (16 entries, the
rest dropped and counted); the main loop sends at most two a pass and only
while the reply ring has 32 packets free.

**Events** (on by default): `e field value` when a value changes, whatever
changed it (a hotkey, a menu, a Program Change, the `@LOCK` start-up, SysEx):
1 kit, 2 lock, 3 S+, 4 play view, 5 metronome, 6 tempo, 7 Ext. Clock, 8 pedal
mode, 9 pan mirror (0.8). The first pass after power-on takes the values as they are without
sending. One event a pass, the others the next passes, and only while the
reply ring has 4 packets free: an event waits rather than gets lost. They are
small and rare, so they are on by default; `53 00` turns them off.

**RAM.** The state is `0xB64` bytes at `0x20000100`, after 0.5's backlight
state, starting with the magic `MX06` (power-on garbage reads as no state;
the first main loop pass clears the first `0x300` bytes):

| Offset | Use |
|---|---|
| `+0x04` | flags, the kit select bypass, the source port, hit drops, reply ring indexes, hit queue indexes, the load flag |
| `+0x10` | load start and the last load's ticks, counters |
| `+0x20` | the last value sent per event field |
| `+0x40` | two SysEx assembly buffers (USB, 5-pin), 72 bytes each |
| `+0xD0` | hit queue, 16 x 8 bytes |
| `+0x160` | metrics, 17 x 16 bytes |
| `+0x300` | reply ring, 512 packets of 4 bytes |
| `+0xB00` | the reply being built (92 bytes) and its length |

The new code ends at `0x3DC3C` (0.5 ended at `0x3C514`: 0.6 adds 5928 bytes), well below `0x40000`.

Tests: the parser (a command split over three reads, other makers' and
universal SysEx ignored, notes and clock untouched, realtime bytes inside a
command, a status byte inside one, an empty command, 70 data bytes, 3000
random bytes), 5-pin replies (to the 5-pin out queue, dropped whole when it
is full), every command's reply and effect and its NAKs: kit select through
the stock request run for real, while locked, while busy, by name; the lock
and the stock kit line; metronome, tempo through the stock steps; S+ and the
grid; pad settings through the real stock handlers (level, tune, pan, reverb,
note, mute group, sensitivity's table steps, mode, the velocity ranges, every
range NAK); globals (each kind, footswitch action and auto-shutdown setter
run for real, the hi-hat order, channels); save; the stock clock follower;
events from each source (SysEx, the hotkeys, the `@LOCK` start-up, a full
ring); metrics with and without the metronome; the stream (counts, layers, the
limit per pass, the queue's drops); flush keeping log messages and replies
whole. `firmware/test_spadctl.py` checks the host tool's messages and parsing
against the firmware tables.

Not checked on the unit: everything above. In particular that the 5-pin
path takes SysEx as the disassembly says, that the stock Save Global Settings
is safe to call from the main loop between key events (it is what the Save
menu calls, from the same loop), and how the stock Ext. Clock follows a real
DAW clock.

### 0.8

VER `0x0408` (`V0.8`; `0x0407` went to a probe build, 0.7, that was dropped).
**Pan mirror**: every location plays with its pan flipped left for right. A
short Left + Right press switches it; the kit lock moved to a long press.

**Where the stock turns the kit pan into the sound engine's pan** (read off the
disassembly). The pan is byte `+3` of an input's 14-byte record at `*kit +
0x12`, signed -4..4 (L4..R4; the edit handlers `0x1798E` / `0x179FA` step it
and stop at -4 / 4). Nothing reads it at hit time: the sound engine (the
separate chip) keeps a pan per voice, and the ARM sends it in three places,
each `ldrsb.w r0, [rX, #3]`, `adds r0, #4`, then a byte of the table at
`0x3462B` (`00 10 20 30 40 50 60 70 7F`, centre `0x40`):

| Load | Routine | Sends |
|---|---|---|
| `0x2922C` | `0x291FA`, after a pan edit (and 0.6's `set pad ... pan`) | `F4 [0x20, voice, 2, pan] F7` for the edited input, voice from `0x34663` |
| `0x28A8E` | `0x2895C`, the kit's parameter block (from `0x28AC8` / `0x2A380`: the kit load and edit paths) | one block, 6 bytes per input: voice, gain, tune, pan, reverb, gain |
| `0x2A346` | `0x2A29C`, a hi-hat block | the same for inputs 12..16; no caller in the image |

**How the mirror hooks in.** Each of the three loads becomes a `bl` to `pan0`,
`pan6` or `pan5` (by the base register), which loads the same byte and negates
it while the mirror is on (`pmneg`); the `adds` and the table lookup after it
run as before. So L4 goes out as R4 (`0x00` becomes `0x7F`), centre stays
`0x40`, for all 17 locations and both layers (the layers share their input's
pan). The kit bytes are never written: the stock screens, menus and Save show
and store the kit's own pans, and 0.6's `get pad` reads them too. A kit change
keeps the mirror, and the new kit's block goes through the hook. On a switch,
`pmsend` (every main-loop pass) sends each input's pan the way `0x291FA` does,
from the kit's bytes, once a kit is there and not loading; a switch during a
load waits for its end (the load's own block is mirrored anyway). The build
checks that each site is that `ldrsb.w` followed by `adds r0, r0, #4`. Off at
power-on (the banner clears the state, and without its magic, as at power-on,
it reads as off); not saved.

**Left + Right** (`lkpoll`, every main-loop pass, from the raw key bits as in
0.4). A press that starts after the two keys were seen not both down since
start-up, with no kit loading, is ours (flags bit 3, its `now()` in `PM + 8`);
its Left / Right events are swallowed as in 0.4.

- Held `LKLONG` = 2000 ticks (1 s): the kit lock switches once, while the keys
  are still held (bit 4); `k` is logged and the stock kit line redrawn as
  before.
- Let go before that (the first key up): the mirror switches, `m(on, 0)` is
  logged.
- Kept from 0.4: a hold from power-on (the stock factory reset) switches
  nothing and passes; a press during a load is the stock's (Right with Left
  held cancels it) and switches nothing, also when the load ends during the
  hold. A key let go and pressed again while the other stays down is the same
  press (`LKARM` holds until both are up).

**SysEx.** `32` sets (0, 1) or queries the mirror, as the hotkey switches it
(logged `m(on, 1)`); the state reply ends with it, after the two names; event 9
reports each change. `spadctl.py mirror on|off|toggle|query`.

**Play view.** The kit cell's corners hold 7 px high marks, white on the
inverted cell, each only while its setting is on:

![Kit cell with all three marks](img/tile-kit-marks.png)

| Corner | Mark | Setting |
|---|---|---|
| top left, `KX + 3..9`, `GY + 3..9` | two arrows, right over left (`mirmark`) | pan mirror |
| bottom left, `KX + 3..11`, `GY + 19..25` | three bars 2, 3 and 4 px high and an up arrow (`sbmark`), in place of the text `S+`; 0.8A: a filled arrow, every part 1 px apart, 9 px wide in all (was 11) | S+ |
| bottom right, `KX + 71..77`, `GY + 19..25` | the 0.4 padlock | kit lock |

The top left is free in every state: the number and its arrows sit at `KX +
21..58`, the name starts at `GY + 11`. The mirror is part of the redraw
signature. With the mirror and S+ off the grid is pixel for pixel 0.6's: a
one-off run drew it with 0.6 and 0.8 idle, with the metronome at 96 and 280
BPM, loading, locked, and on the first and last kit, and all seven were
identical.

RAM: `PM` = `0x20000C64`, 16 bytes after 0.6's state: `+0` the magic `PIM8`,
`+4` on, `+5` pans still to send, `+8` the press time, `+12` the engine
message. The new code ends at `0x3DEF0`.

Tests: the stock senders run for real, with the engine's output object faked:
`0x291FA` for each of the 17 inputs, off and on (L4 out as `0x7F`, R4 as `0x00`,
centre `0x40`); the kit block `0x2895C` (17 records, only the pan byte
changes); the hi-hat block `0x2A29C`; the kit bytes untouched. The switch
sends each input's pan once, in input order, and the kit's own on the next
switch; nothing during a load, then once after it; a kit change (still on,
the new block mirrored); off at start-up and with garbage. The hotkey: a long
press locks once the hold reaches 1 s (not a tick before), while held, in both
orders, without an event, with the stock's type 4, held 10 s; a short press
(and one let go a tick short of 1 s) switches the mirror on release and not
the lock, locked or not; a key let go and pressed again; the 0.4 guards
(power-on hold, a load, a load ending during the hold). SysEx `32` (query, on,
no change, out of range, after the hotkey), the state's last byte, event 9,
the log. The marks: each corner's pixels, nothing else changed, the redraw,
first and last kit, locked, the metronome, loading, all three at once.

Not checked on the unit: everything above. In particular that the engine
applies a single pan message to the next hit as it does a kit load's block
(the stock sends the same message after a pan edit, so it should), and
whether a voice already sounding changes pan.

### 0.8A

VER `0x0409` (`V0.8A`). A fix of the 0.8 S+ mark, which read too wide: the outlined up arrow (5 px head on a
hollow shaft) is now a filled one, a 1 px shaft 7 high with a 3 px head on its second row; bars and arrow are
evenly spaced, 1 px apart. The mark is 9 px wide instead of 11 (`KX + 3..11`). Nothing else changes.

Tests: the mark's columns, its width, the column after it clear, and the corners with the mirror and the lock.

### 0.9

VER `0x0490` (`V0.9`). **Training mode**: lessons from the card, a demo
played by the unit itself, and a guided run that lights the next pads. The
lesson format is in [lessons.md](lessons.md); the starter lessons are in
`lessons/`.

![Lesson list](img/train-list.png) ![Mode](img/train-mode.png)

**Keys** (`trkey`, from `vkey`; `trpoll` every main-loop pass for the hold).

- Left + Down held `LKLONG` (1 s, the same as the 0.8 lock) enters training:
  the metronome's switch and the tempo are kept, the lesson list read, the
  list screen shown (`trenter`). Held again, at any point in training, it
  stops: guide off, tempo and metronome as they were (`trexit`). A short Left +
  Down still toggles the play view; during training it does nothing.
- List (mode 1): Up / Down move (9 rows, scrolling; a bad file marked `!`),
  Right reads the lesson, sets its start tempo, switches the metronome on and
  plays its demo (mode 2, the name flashes). A bad file shows `ERROR`, its name
  and line on the bottom line instead.
- Demo: Left back to the list (the metronome as it was), Right: the mode screen (3), the lesson's BPM,
  signature and bars, `GUIDED` or `GUIDED, WAIT FOR ME` (Up / Down). Left back
  to the list, Right starts (mode 4).
- The tempo is the lesson's start BPM and the metronome on (switched through
  its page's SWITCH routines, `trmet`, as 0.3M does); the grid comes back with a target mark (7x7, a ring with a 3 px cross,
  `trmark`) in the kit cell's free top-right corner, `KX + 71..77`, `GY +
  3..9`. On the list, demo and mode screens every key event is ours.

![Guided grid with the target mark](img/train-grid.png)

**The lesson clock** (`trtick`, every main-loop pass while training). It
follows the metronome's beat clicks, as 0.4A does (the click time at `VS2 +
56`): the first click takes the metronome's beat (`MBEAT`) so the lesson's
bar starts on the metronome's bar, after a count-in; each click is the next
beat, and the lesson loops. The step is beat x steps per beat plus the part of
a beat since the click, `(now - click) x spb / (120000 / tempo)`. So the
lesson runs only while the metronome does, at its tempo: Up / Down change both.

**Demo playback** (`trnote`). Each step's notes go to the stock per-layer
play `0x2B518(input, velocity)` with `PADP + 0x20C` set to the input, as the
MIDI note-in path does (`0x1C5E4` -> `0x2C404`), with timer 1 (IRQ 2, the pad
scan) held off around the call. Nothing plays while a kit loads (`LDSTATE`
`0x10000370`, the kit flag 2, or `0x10002AA4`). Velocities: `g` 40, `x` 96,
`X` 127. The hi-hat plays input 12 + its pedal state (12 open, 13 half, 14
closed). The demo's own notes do not light the pads.

**Guided** (mode 4).

- The guide glow: the pads of the next step with notes, up to a beat ahead,
  get `T_GUIDE[p]` = `GUIDE` = 6 of the 32 backlight levels (`GUIDE_PCT` 20 %,
  a constant), silent. 0.5's `ledtick` takes the larger of its own level and
  the guide (`trglev` at `lk_set`), so a hit still lights its pad full and
  fades over the glow.
- Hi-hat: a cell marked with a state (`c`, `h`, `o`) makes the hi-hat tile
  blink that word (`trhh`; on SWITCH `OPN` stands for open and half-open,
  `CLS` for closed); open and half-open make pad 8's guide pulse.
- Kick and Ext inputs have no LED: their tile inverts for 120 ms (`TRFLT`) when
  a note is due (`trflash`, beside 0.4A's out-of-time flash).
- Hits (`trhit`, from `velhook` in the timer interrupt) go into an 8-entry
  ring; `trtick` matches each to the nearest step with the 0.4A tolerance,
  min(50 ms, 35 % of a 16th): the right input on time, early or late past the
  tolerance, or wrong (no note there). Inputs 12..14 are the `HH` role; the
  pedal (15, 16) is ignored. Counters per bar and totals (bars, on time,
  early, late, wrong, expected) are kept for 0.9A/B.
- At each bar's end the kit cell shows the bar's result for 2 s in place of
  `BPM: n`, `on time/expected tempo` (`14/14 60`), and `t(5, ...)` is logged.
- Wait for me: no clock; the step waits until every note of it has been hit
  (wrong pads count, nothing moves), then the next one is guided.

**Card.** The KITS scan's capture hook (`0x22CF6`) also notes a folder entry
named `TRAIN` and keeps its cluster (`T_TCM` = `TRCL`, `T_TCL`); `post`
clears it before each scan. `trscan` reads the folder as a file with the
stock read `0x1E8B0` (2048 bytes, 64 entries), takes each `.TXT` (not deleted,
a folder or a long-name entry), up to 24, sorted by 8.3 name, and reads each
one through `trload` for its name and whether it is good. `trload` reads at
most 4095 bytes into the kit scratch buffer and parses it into 12 rows of 128
cells (one row per role).

**SysEx** (0.6 protocol).

| Cmd | Data | Reply |
|---|---|---|
| `60` | | the lessons (read from the card when training is off; busy while a kit loads then, 1.0RC8): count, error; then per lesson (`7F` items) number, bad, name (16) |
| `61` | lesson 1.., [wait 0/1] | training on, the lesson read and started guided; `5` no such lesson, `7` rejected (`train state` has why); busy off the home page or while a kit loads (1.0RC8) |
| `62` | | training off -> 0 |
| `63` | | mode (0 off, 1 list, 2 demo, 3 mode screen, 4 guided), lesson, lessons, wait, error, its line u14, tempo u14, start u14, goal u14, beats, steps a bar, bars, step (127 none), last bar on time, expected, totals 6 x u14, this bar's counters 4, name (16) |

Event 10 reports each change: mode | lesson index << 3. `spadctl.py train
list|start N [wait]|stop|state`. Log tag `t(event, value)`: 1 lessons shown
(count), 2 off, 3 demo (lesson), 4 start (lesson | wait << 8), 5 bar (on time
| expected << 8), 6 rejected (error | line << 8).

RAM: `TR` = `0x20000C74`, 2560 bytes after 0.8's state, to `0x20001674`:
state and counters (`+0..183`, magic `TRN9`), the folder (`+184`), the list
(`+192`, 24 x 32), the cells (`+1024`, 12 x 128). The training code took the
new code to `0x3F270` (25456 bytes from `0x38F00`, 3472 bytes left below
`0x40000`); the cleanup in **Code space** below brings it to `0x3E69C` (22428
bytes), which leaves 6500.

Tests: the hold (a tick short and at 1 s, a short press, from power-on, one
switch per press, the exit), the list, demo and mode keys, the metronome and
tempo saved, set and restored (on and off before); the folder capture; the
parser on a good file, the limits (4 bars of 32, 15-character names, 3/4 in
12, a role continued) and 15 bad ones (each error and its line) and a failed
read; all 24 starter lessons in `lessons/` and the solo parts in `lessons/advanced/`, parsed by the firmware, every starter lesson starting at 40 to 60 BPM; demo notes,
velocities, the hi-hat by pedal state and step timing against the clicks and
count-in; the guide level and its lookahead, the hit lighting full over it,
the pad 8 pulse; the hi-hat tile blink on SWITCH and VARIABLE; the Kick tile
flash; the target mark's pixels; hit matching (on time, early, late, wrong,
the hi-hat locations); the bar result and log; wait for me; the screens;
SysEx `60`-`63` and event 10. With training off the grid is 0.8A's: all 66
earlier doc images render identical with both builds, except the start-up
banner.

Not checked on the unit: everything above. In particular: reading a folder as
a file through `0x1E8B0` (the stock reads only files), the peripheral SRAM
being there up to `0x20001674` (2 x 16 KB on the larger LPC177x/8x parts),
calling `0x2B518` from the main loop (the stock calls it from MIDI input in
the main loop too, so it should), whether the first click's `MBEAT` lines the
bar up with the metronome's, and the guide level (20 % may need 25).
Known limits: a hit counted twice if the scanner reports it twice; a late hit
in the last step counts in the next bar; a folder named `TRAIN` in another
scanned folder could be taken instead of `KITS/TRAIN`.

#### Code space

Still 0.9 (VER `0x0490`): a cleanup before its release, to make room for 0.9A
to 0.9C. What the unit does is unchanged; only debug log messages are gone.
The new code shrinks from 25456 to 22428 bytes (`0x38F00`..`0x3E69C`), 3028
bytes less; 6500 bytes are free below `0x40000` (3472 before).

| Change | Bytes |
|---|---|
| 32-bit constants into `r0`..`r7` load from literal pools (2 bytes a load, the word shared) instead of `movw`/`movt` (8); constants below `0x10000` are one `movw` | about 1530 |
| The 0.2 to 0.3 debug log messages (see **Debug log**), the kit list dump and `lognm`, the unused `kread` and its veneer, `states`, the view heartbeat counters and the H/Y/F/Q bookkeeping in `vloop` | about 900 |
| The 0.6 code's branches: forced wide (`b.w`) in 0.6 to 0.9 because keystone might not widen a narrow one out of reach; keystone now sizes them and the build checks each one (below) | 504 |
| The grid lines (12 fills) and the borders between inverted cells (19 tested fills, unrolled) become tables (`gridlines`, `borders`) walked by `fills` and `vborders`; the four bar outlines and the kit bar use one `frame` routine | 572 |
| `emit` and `remit` share the USB-MIDI packet builder `mkpk` | 32 |

Kept on purpose: the boot line `B`, the card scan's `C`, `P`, `S`, `R` and the
ORDER.TXT result `E` (rare, and the 0.9C card writes may want them), `k`, `m`,
`t`, `@` and `#`; the log ring and its framing, which the 0.6 replies share;
the click counter at `VS2 + 60` (the tests read it). The view state bytes the
dropped messages used (`VS + 20..27`, `+31`, `+38`, `HHMODE` bits 5 and 6) are
no longer written; nothing else read them.

**Checks in the build.** `check_refs` puts a label in front of every line that
names a label (branches, `cbz`/`cbnz`, internal `bl`, `adr`, literal loads)
and in front of every call to a firmware routine, assembles that source again
(it must give the same bytes), and decodes the instruction at each label: each
must reach the label it names. Keystone gets a `cbz` past its 126 bytes wrong
without a word, and absolute calls 2 to over 1000 bytes off; those calls are
now re-encoded at the addresses the labels give, not matched by order.
`litpools` places a pool only after an unconditional branch, `bx` or
`pop {..pc}`, in front of a label and never inside a `cbz` span; `poolplan`
picks as few pools as keep every load within reach (all 343 loads are the
2-byte form).

**Tests.** The emulator suite passes with the checks of the dropped messages
removed (the overflow and interleaving tests use `P` and `S` now).
`firmware/test_same.py OLD NEW` runs the suite on NEW, then loads each build
in turn into the same harness and compares: all 73 pictures and animations
`render_docs.py` makes, byte for byte; 160 random play view states (flashed
cells, bars, kit or none, loading, metronome, S+, lock, mirror, pedal), the
framebuffer; a SysEx session over USB and 5-pin with every command, good and
bad arguments, hits with the stream on, metrics, events, and the training
commands with lessons on the card (the replies, events and hits, the 5-pin
out queue, and the 0.5 to 0.9 state in the peripheral SRAM). Against the 0.9
build before the cleanup: all identical. Against 0.8 and 0.8A it reports the
differences.

**Flash above `0x40000` (studied, not used).** The update's app record is
named `ARM2_216k.bin` and is `0x36000` bytes: 216 KB, `0xA000`..`0x40000`, a
fixed budget. Whether the chip has flash past it is not known from the app:
it never asks (no IAP call at all, no part ID read, no sector table), and only
needs 64 KB of main SRAM, which every LPC177x/8x with 256 or 512 KB flash has.
Save Global (`0x2F854`) and the kit saves do not write internal flash: they
write an external SPI NOR chip on SSP0 (`0x40088000`; commands `06` `05` `03`
`20` `02` `AF` `52` `60`), so the app has no code that could rewrite its own
flash, and no updater besides the bootloader's. The bootloader (not in the
update file) programs from the header's offset, length and sum and an `.ini`
per part (the 16 MB record's sets up the parallel NOR on EMC CS1; the app's
`LDSP_ARM.ini` reads `[nothing]`). Whether it takes record 1's length as it is
or a fixed 216 KB, and what it does past the end of a 256 KB part, cannot be
seen. A longer image is therefore a risk without evidence either way: on a
256 KB part sector 22 does not exist and the app would jump into nothing
(recoverable while the updater still runs); a length or buffer overflow in
the bootloader could stop the updater itself. Before trying, read the
bootloader (over SWD). Until then more room is cheaper elsewhere: data in the
SPI or parallel NOR, or tables in the peripheral SRAM.

### 0.9A

VER `0x0491` (`V0.9A`). What 0.9 did on the unit (2026-12-26): the lesson
list showed the 24 lessons, guided training ran, but the demo played only the
metronome, and Right on a lesson started the demo where a choice of training
was expected. 0.9A makes the demo audible, adds the mode screen, and two kinds
of run: graduation and free play.

![Mode screen](img/train-mode.png) ![Free play](img/train-free.png) ![Graduation passed](img/train-grad.png)

**Why the demo was silent.** The stock MIDI note-in handler (`0x1C5E4`, from
the USB parser `0x1CD2A` and the 5-pin parser `0x1C3BC`) does three things for a
note on: `0x2C404(note, velocity)`, which for each input whose note matches
calls `0x2B518(input, velocity)`; then, for the same inputs (`0x1C35C` collects
their voices from the table `0x34663`), the note callback
`(*0x100002D0)(status & 0xF0, voice, velocity)`; then the pad's light,
`0x150BC(0x363AE[pad], 8, 1)`. `0x2B518` only checks the input's sample
files (the `LAYER A SOUND FILE ERROR` and `NO SD CARD` messages) and lights
LEDs on those errors. The sound is the callback: `0x100002D0` is set at
start-up by `0x1C250` from the table at `0x335D8` to `0x1AF2C`, which puts the
three bytes into the sound engine's queue (the ring at `0x1000020C`). 0.9
called `0x2B518` alone, so nothing reached the engine. The tests stubbed
`0x2B518` and could not tell.

**The demo** (`trdemo`, `trplay`, `trnote`, `trsnd`, `troff`).

- Each note goes the way a MIDI note in goes: `trsnd(0x90, input, velocity)`
  sends the input's voice through `*0x100002D0`, with timer 1 held off around
  the call, then `0x150BC(0x363AE[pad], 8, 1)` lights the pad (0.5's `ledtap`
  makes that a hit that fades); the hi-hat (inputs 12, 13, 14 by the cell's
  state) lights pad 8. `0x2B518` is no longer called.
- Note offs: the inputs played are kept in a mask (`T_DOFF`); the next step
  sends `0x80` to each first, and so do the demo's end, Left, a start and the
  exit (`troff`).
- The demo keeps its own clock at the lesson's **goal** tempo: the step is
  `(now - start) x steps per beat / (120000 / goal)`. The metronome is switched
  off for it (the tempo is left alone) and comes back as it was on Left; a run
  switches it on. It plays at least `DEMO_BARS` (4) bars and at least twice
  through the lesson (a 1-bar lesson 4 times, a 4-bar lesson twice), then stops.
- Nothing plays while a kit loads (as before).

**Keys.** Right on a lesson opens the **mode screen** (mode 2 while the demo
plays, 3 once it has ended) and starts the demo. The entries, 13 px apart from
y 30, the chosen one inverted: `GUIDED`, `GUIDED, WAIT FOR ME`,
`GRADUATION: TEMPO UP TO THE GOAL`, `FREE: NO GUIDE, EACH HIT MARKED`,
`DEMO, AT THE GOAL TEMPO`. Up / Down choose (`T_MCUR`, kept for the next
lesson), Right starts the run of that kind (`trstart(kind)`, mode 4) or, on
DEMO, plays the demo again; Left goes back to the list. The bottom line reads
`DEMO PLAYING.  LEFT: BACK  RIGHT: START` while it plays. The list's hint is
now `UP/DOWN, RIGHT: CHOOSE`.

**The kind of run** is `T_WAIT`: 0 guided, 1 wait for me (as 0.9), 2
graduation, 3 free. All four take hits the same way: `trhit` from `velhook`
while the mode is 4, matched in `trtick` (0.4A's tempo-scaled window); a pad
with no note at the nearest step counts wrong, and `T_NHIT` counts every hit
the scorer took (`train state` shows it, to see on the unit that hits arrive).

**Graduation** (`trgrad`, from `trbar` at each bar's end).

- No guide glow, no Kick / Ext tile flash, no hi-hat word; the click on; the
  target mark and the bar's result in the kit cell as in guided.
- A bar passes with at least `GRAD_PASS` (90 %) of its notes on time and wrong
  hits at most `GRAD_WRONG` (10 %) of its notes. `GRAD_UP` (4) passing bars in
  a row: the tempo `GRAD_STEP` (5) BPM up, not past the goal (`t(8, tempo)`).
  `GRAD_DN` (2) bars in a row under `GRAD_LOW` (60 %): 5 down, not below the
  start (`t(8, tempo)`). A bar in between resets both runs.
- At the goal (or above), 4 passing bars in a row pass the lesson: `T_PASS`,
  `t(7, lesson)`, event 10 (bit 10), and the kit cell reads `PASS 120` in place
  of `BPM: 120` (the bar's result still shows for 2 s after each bar). The run
  goes on; the tempo can still step down, the pass stays.

**Free play.** No guide, no tempo steps. Each hit's verdict goes to its slot
(pads 1-8 by role, Ext1 for `E1A`/`E1B`, Ext2, Kick): the slot's `V:` label is
replaced by `G` (in time), `E` (early), `L` (late) or `X` (wrong), inverted in
a 9 x 9 box (`trvtxt`), until `TRVERD` (2 s) after the last hit. The kit cell
shows each bar's result as in guided. With training off `trvtxt` draws `V:`
exactly as before.

**SysEx and log.**

| Cmd | Data | Reply |
|---|---|---|
| `61` | lesson 1.., [kind 0 guided, 1 wait, 2 graduation, 3 free] | as 0.9; kind 4 or more: range |
| `63` | | as 0.9, the `wait` byte now the kind; after the name: passed, passing bars in a row, low bars in a row, hits the scorer took u14 |

Event 10: mode | lesson index << 3 | kind << 8 | passed << 10. Log tag `t`:
4 start (lesson | kind << 8), and new 7 graduation passed (lesson), 8
graduation tempo (BPM). `spadctl.py train start N [guided|wait|grad|free]`;
`train state` shows `kind`, `passed`, the two runs of bars and `hits_scored`;
`spadlog.py` decodes `t` 7 and 8. Training modes in `spadctl`: `off`, `list`,
`demo` (the mode screen, demo playing), `mode`, `run`.

RAM: `T_PASS` at `TR + 182` (cleared with the state), and after the list at
`TR + 960`: the two runs of bars, `T_NHIT`, `T_DOFF`, the last verdict's time,
a verdict count and the 11 verdicts. Code: 23260 bytes from `0x38F00` to
`0x3E9DC`, 832 more than 0.9; 5668 bytes left below `0x40000`.

Tests: the mode screen's keys (the five entries, the ends, Right on DEMO, Left
with the metronome as it was), the demo (at once, the goal tempo's steps, the
voices through the MIDI-in callback, note offs at the next step and at the end
and on Left, the pads lit, nothing while loading, 4 bars for a 1-bar lesson and
twice for a 4-bar one), hits through `velhook` in all four kinds (the counters
and `T_NHIT`), graduation (60-70 BPM: up at bars 4 and 8, passed at 12, the log,
`PASS 70`; missed bars down 5 every 2, not below 60; a 75 % bar and a bar with
too many wrong hits break the run), free play (the verdicts per slot, the
inverted letters on pads and the Kick strip, gone after 2 s, the bar result),
the mode screen's picture and SysEx `61`/`63`. `test_same.py --train-off`
against the 0.9 build: every picture but the training ones and the banner, the
160 random grid states and the SysEx session without the training commands and
the version reply are identical.

Not checked on the unit: everything above; in particular that `*0x100002D0`
from the main loop with timer 1 held off sounds as a MIDI note in does (the
stock calls it from the main loop, in the MIDI parsers), and whether a note off
at the next step cuts a long sample short (the stock passes note offs it
receives the same way).

### 0.10

Three SysEx commands for testing the unit from a host: keys and hits as if
pressed and played, and the screen read back. With none of them used, 0.10
does what 0.9A does.

| Command | Data | Reply |
|---|---|---|
| `70` | [keys 0..15 [ms u14]] | keys injected (bit 0 Up, 1 Down, 2 Right, 3 Left), ms left before they are released (0: held until `70 00`). No data: the same, a query. `00` releases |
| `71` | location 1..17, velocity 1..127 | location, velocity, the input the handler took + 1, 1 if the velocity stage ran; no input handler: busy |
| `72` | [band 0..14] | one reply per band: band, frame counter u14, the band's 240 bytes packed (275 bytes); no data: all 15 bands |

Event 11 (`keys`) is the injected keys, sent when they change, so a host sees
a timed press end. A real key never sends it.

**Keys.** The key scanner `0x149A0` reads the raw key byte through the pointer
at `0x100027D0` (`ldr.w sb, [r0]`, then `ldrb r1, [sb], #1`, one byte) and
keeps it in `KEYS` (`0x100027D4`) for the press, hold and release timing. Its
one call, `bl 0x149A0` at `0x14F2E` in `0x14F1E`, runs from the main loop
(`0xDDC2`), the USB storage loop (`0x16186`) and the factory test loop
(`0x2F78C`).
0.10 replaces that call with `keyscan`. With keys injected it points
`0x100027D0` at a copy of the raw byte OR'ed with them, calls the scanner and
points it back. The real keys still work, and with nothing injected the stock
call runs alone. Only the two scanner functions load the pointer (its two
literal pool entries are at `0x14A88` and `0x14F50`), and the timer 0 key scan
writes the raw byte without it, so swapping it for the call is safe. A timed
injection is released by `keyscan` once it falls due, so it ends in a menu too,
where the SysEx parser does not run. The injected keys go through the stock's
own timing: a hold opens what the same hold opens (Left + Down for 1 s: the
training list; Left + Right: the lock).

**Hits.** The trigger scan in the timer 1 interrupt (`0x287F2`) builds a 32-byte
event per hit (`0x283A4` for the hi-hat: byte 0, `+0x12` the scaled raw reading,
`+0x19` the pedal state) and calls the input handler of the page shown,
`*0x1000044C` (`0x2B9DA` on the home page). That handler reads only bytes 0,
`+0x12` and `+0x19`, and dispatches on byte 0: `0x0C` the hi-hat, the input 12,
13 or 14 from `+0x19` (open, half, closed); `0x0F` the pedal, input 15 (chick),
or 16 (splash) when `0x1000045B` is set, which it then clears; any other value
is the input itself (`0x2C0A2`). It stores the input in `*(0x100009A8) + 0x20C`
and calls the velocity curve `0x2B9B4` from `velhook`. `71` builds such an event
in its own buffer (locations 1..12 byte 0 = location - 1; 13..15 `0x0C` with
the state; 16 and 17 `0x0F` with `0x1000045B` cleared or set for the call, then
put back as it was) and calls the handler from the main loop with timer 1 held
off, as a hit at that moment would run. `velhook` returns the requested
velocity in place of the curve's, so the stock plays it at that velocity and
the hit tempo (0.3O), the metronome count (0.4A), the backlight (0.5), the
metrics and hit stream (0.6) and the training scorer (0.9) all take it as a
real hit. All 17 locations can be injected. Two things differ from a real hit.
The handler is called whatever page is shown, so off the home page the page's
own handler gets it, as a real hit would. A pad in HAT mode plays its hi-hat
location, but `hatpad` does not credit the pad's cell because the event is not
in the pad's slot. The byte at `*(0x100009A8) + 0x210`, which `0x283A4` sets to
the channel, is left alone: the handler does not read it.

**Screen.** The framebuffer at `0xA0000000` is 240 x 120, 1 bit per pixel, in 15
bands of 240 bytes (byte `band x 240 + x`, bit `y & 7` the row). A reply is
`F0 7D 53 seq 'r' 72 00 band frame_hi frame_lo` and 275 bytes, `F7`: 286 bytes,
longer than the reply builder takes (92), so `xband` builds it apart and queues
it whole. The packing takes 7 bytes at a time: first a byte of their top bits
(bit i = byte i's bit 7), then their low 7 bits (the last group has 2 bytes).
The first band goes out at once if the reply ring has room (96 packets, and an
event's kept free); `mxpoll` sends the rest, one a pass. Over 5-pin, a band
waits until it fits whole in the 1024-byte out queue (about 0.1 s a band at
31250 baud). The frame counter is the number of LCD pushes (both push hooks,
`vd_push`), so if two bands carry different counters the screen changed
between them. A new `72` replaces a dump still going.

State: `0x20001674` (after 0.9's), magic `Z10A`. The banner clears the magic
and the keys, the pending velocity and the frame counter at start-up.

Code: 24088 bytes from `0x38F00` to `0x3ED18`, 828 more than 0.9A; 4840 bytes
left below `0x40000`.

Tests: Left + Down injected and held 1 s opens the training list as the same
raw key byte does (the scanner stubbed to copy the byte it is pointed at), and
the pointer is restored after each scan. Injected keys are OR'ed with real ones,
`70 00` releases them, a timed press is released at its tick and not before, a
query gives the ms left, event 11 is sent, and garbage state injects nothing.
For hits: the stock bytes of `0x2B9DA`'s dispatch, then each of locations 1..17
through a handler that follows it. Each gets input location - 1 at the velocity
asked, with timer 1 held off. The metrics count them, `0x1000045B` is put back,
there are range, length and busy errors, and a training run of each kind
scores them as `hitt` does. For the screen: the frame counter on both pushes,
15 bands that reassemble to the framebuffer, a single band, a push during the
dump showing in the counter, and a band over 5-pin. `test_same.py` against
0.9A, with 0.10 built at VER `0x0491` so the version cannot differ, is all
identical.

Host side: `spadctl.py keys`, `hit` and `screen`, and `spadctl.py test
SCENARIO`, which runs a scenario from `firmware/scenarios/` (keys, hits,
lesson bars played on time, expectations on `state` and `train state`,
screenshots) and puts back what it changed. [testing.md](testing.md) has
the steps and the scenarios. `test_forge_patch.py` runs four of them whole
on the emulated unit and two up to the stock key events.

Not checked on the unit: everything above. In particular, that the stock's key
timing takes the swapped byte as a real one, and that calling the input handler
from the main loop with timer 1 held off plays as a hit does. The stock calls it
from that interrupt, which can preempt the main loop at any point, so it should.

### 0.10A

Fixes from the first tests on the unit. With no screen dump asked, 0.10A
does what 0.10 does.

**Screen.** On the unit, training redraws the screen on every LCD push, so
the 15 bands of a `72` dump never came from one frame and `spadctl.py
screen` gave up. Now the dump copies the framebuffer (3600 bytes) to
`0x200017D4`, after 0.10's state in the peripheral SRAM, when it is asked
for, and keeps the frame counter of that moment at `X10 + 18`. Every band
is sent from the copy with that counter. A single band is copied the same
way. The copy is a word loop of 900 in the main loop, where the screen is
not being drawn.

Code: 24132 bytes from `0x38F00` to `0x3ED44`, 44 more than 0.10; 4796
bytes left below `0x40000`. The patch line on the start-up screen is 20
characters (`HomeLab Forge V0.10A`), the first that long; it still ends
before x 214.

Host side ([testing.md](testing.md)):

- The play view toggle is Down arriving while Left is held. Keys injected
  in one `70` are set in one scan, and the stock scans Down before Left,
  so Down came first and the toggle never fired. `press left>down` (and
  `spadctl.py keys left>down`) injects Left, waits 60 ms, then Left + Down.
  Pressed by hand as `keys left` and then, a call later, `keys left+down`,
  Left was held alone for a second or more before Down came, and the second
  toggle (off to on) did not fire. The emulator, with a model of the stock
  key events, toggles both ways with Left then Down, so the likely cause is
  what the stock does with a long Left hold on the home page with the view
  off, which the emulator does not run. Real presses work both ways; the
  patch's key handling is unchanged.
- `play` keeps time with the error to the nearest lesson step (not the
  bar), the median of the last 8 errors (not the mean), each hit's stream
  message paired with the oldest hit at its location whether counted or
  not, outliers dropped and the correction held within 40 % of a step and
  150 ms. It stops at the bar after a graduation tempo step.
- The emulator now models the metronome switch a run turns on, so the hit
  stream counts the hits there too; before, no hit was counted in the
  emulated runs and the correction never ran.
- `pattern FILE` plays a pattern file of hits on schedule without waiting
  for each reply; `scenarios/solo.txt` plays `patterns/solo.txt`.
- `python3 -I spadctl.py test` finds `spadtest.py`.

Tests: a dump while the screen changes between every band reassembles to
the picture of when it was asked, with one frame counter. `hotkeys` and
`training-menu` run whole on the emulator with a model of the stock's key
events (presses in bit order, the second key type 2, a click on release
unless a second key came, dispatched after the scan); Left + Down in one
scan fails there as on the unit. `guided`, `graduation`, `free` and `solo`
run with 4 ms of USB latency and +-3 ms of jitter on every message. 48
`71` commands in one main-loop pass are all run and answered in order.
`test_same.py` against 0.10, with 0.10A built at VER `0x04A0`, is all
identical.

Not checked on the unit: everything above.

### 0.10B

The same firmware as 0.10A in less code. Nothing a user, a SysEx host or the
log sees changes: the screens, keys, commands and replies, ORDER.TXT and
lesson files, timing and scoring, and the log events are as in 0.10A. Only
the version (`0x04A2`, `V0.10B` on the start-up screen and in the hello
reply) differs.

Code: 22960 bytes from `0x38F00` to `0x3E8B0`, 1172 fewer than 0.10A;
5968 bytes left below `0x40000`. Where the bytes came from:

| Change | Bytes |
|---|---|
| `cbz`/`cbnz` for 111 `cmp rN, #0` + `beq`/`bne` whose flags no path reads | 224 |
| The role tables (`ROLES`, `BROLES`) as words, the code in bytes 0-2 and the name's offset in byte 3, each name stored once (`rnames`) | 248 |
| The SysEx handlers: dispatch from a byte table through `tbh` (was 32 compares), the error exits and shared reply ends (`x_rbend`, `x_r14end`, `x_send`) in the middle of the handlers, with seven stations of `b` for the rest, `rackok` for the OK reply start | 320 |
| Narrow `adds`/`subs`/`muls`/`movs` for 50 wide forms where the flags are dead | 100 |
| Literal pools placed by dynamic programming over the pool points (236 words, was 254); 32-bit constants into high registers from the pools | 80 |
| `dig3` (never called) and glyph's double-width path (no caller passes size 2) | 116 |
| Smaller: `lklocked`, `evbyte`, the field tables next to their users (one assembly pass now), six leaf routines without push/pop, a branch to the next instruction, vkey's swallow branches | 84 |

The flag checks are static: for every `cbz`/`cbnz` and every narrowed
instruction, each path from it (branches followed to their labels) sets
the flags before anything reads them, and no routine returns flags. All
169 `cbz`/`cbnz` in the code pass it.

How identity was shown: each step was built at VER `0x04A1` and
`test_same.py` compared it with the 0.10A release build: the emulator
suite, 77 pictures, 160 random play view states, the SysEx session (202
replies, events, hits, the 5-pin queue, the peripheral SRAM) and the
training session, all byte for byte. The compacted build at `0x04A1`
(LDSP_UPD.DAT sha256 `64702480bcbef8ec...`) passes all of it. The build is
reproducible: the role names had come in set order, now sorted.

Tests added: every card role code and all 209 built-in sample names read
their role as the Python model does; `test_same.py` also compares the
training list with each error code (with and without a line) and with no
lessons (31 screens). Coverage of the patch's instructions over the
emulator tests and `test_same.py`, measured with unicorn block hooks: 98.0 %
in 0.10A, 98.7 % in 0.10B. What is not reached is error branches the tests
do not provoke (a busy card layer, some out-of-range SysEx arguments) and
strings the disassembly reads as code.

Not checked on the unit: everything above.

### 0.10C

VER `0x04A3` (`V0.10C`). Two reports from playing lesson 1 (`01BEAT`) on the
unit.

**The bar score switched on and off.** At the end of each bar the kit cell
showed the bar's result (`0/13 60`) for 2 s (`TRRES`), then `BPM: 60` again
until the next bar ended. At 60 BPM a 4/4 bar is 4 s, so the line changed
between the two every 2 s, which reads as blinking. Now the last bar's result
stays until the next bar's replaces it; before the first bar ends the line is
`BPM: n` as before. Guided, graduation and free all draw it through `bpmpre`,
so all three change. One exception is kept: once a graduation has passed, the
line shows `PASS n` 2 s after each bar's result, as in 0.9A.

**Two pads at once.** The report was that when two pads are due together
(kick and hi-hat on 1, snare and hi-hat on 2 and 4) one of them does not
count. No fault was found in the scorer. Each hit goes into the ring on its
own (`trhit`), and `trtick` matches each one on its own to the nearest step
and the cell of its own role: no note is used up by an earlier hit, and no
state is shared between pads. The new test plays 01BEAT in every kind of run,
with the two hits of a chord in one main-loop pass or in two, in either order,
0 or 4 ms apart, the hi-hat as pad 8 or as location 14: 13 of 13 on time and
none wrong in every case. On the unit, the `guided` scenario's injected chords
(`71`, through the stock handler `0x2B9DA` and `velhook`) also all counted.
The stock trigger scan (`0x287F2`) calls the input handler once for each
pending event slot, so two real hits in one timer 1 interrupt each reach
`velhook`, and `trhit` timestamps each one when it runs. The 0.4A count
(`hitbpm`), the velocity bars and the metrics take each hit the same way.

What is left, untested on the unit: a real hit the stock scan never delivers
(nothing of ours sees it, and it does not sound either), or a hit of the pair
outside the window (min(50 ms, 35 % of a 16th)), which the bar score does not
count because it counts only hits on time. The metrics (`spadctl metrics`)
count every hit `velhook` sees per pad, so comparing them with the hits played
tells the two apart. `scenarios/chords.txt` is the new unit check for the
injected path: lesson 1 guided, 2 bars with each chord's notes sent back to
back, every hit on time and none wrong, early or late.

Code: 22968 bytes (8 more), 5960 left below `0x40000`. `test_same.py`
against 0.10B: with 0.10C built at VER `0x04A2` everything is the same; at
`0x04A3` the start-up picture and the SysEx session differ (the version in the
banner and the hello reply). The bar-score change is not in those pictures
(none is drawn 2 s after a bar), so the emulator tests check it: the result
steady past 2 s in guided, graduation (not passed) and free, and the next
bar's result replacing it.

Not checked on the unit: everything above.

### 0.11

VER `0x04B0` (`V0.11`). Metronome help, for a beginner's report: "I lose the
1, drift off and can't get back, and can't fit in the 50 ms window".

![Count-in, beat on the pads, drift](img/anim-metronome-help.gif)

**The beat on the pads** (`mpulse`, from `trglev`). While the metronome runs,
a pad that nothing else lights (no hit fading, no loop, no CLK, no guide
glow) gets `PULSE1` = 12 of the 32 backlight levels for `PULSE_T` = 160 ticks
(80 ms) after the bar's first beat click, and `PULSE0` = 4 after the other
beat clicks. The click time is 0.4A's (`VS2 + 56`), the beat `MBEAT` taken
mod the bar's beats (`nbeats`, the 0.4A rule, now one routine for its four
readers). Hits and the guide win because the pulse only fills a level of 0.
Off with the setting, and in a silent bar of the drop-out.

**A louder 1** (`moutb`, `mouts`). How the stock clicks (0.3P, 0.4A): the
callback `0x2C758` sends `0x91, note, velocity` through `*0x10000A3C`. The
velocity is `0x34642[level]` (the Level 0..10 of the metronome page, kit
`+ 0x7ED3`): the same for every click. The note: with the Sound `VOICE`
(`MSTATE + 5` = 0) beat 1 is `0x15` and beats 2..9 are `0x16`..`0x1D` (the
voice counting), the clicks between the beats `0x1E`..`0x22`; with the other
sounds (`METRONOME`, `CLAVES`, `STICKS`, `COWBELL`, `BEEP`) the first click
is `0x363FE[2 x sound + MSTATE + 3]` and the rest `0x363FE[2 x sound + 1]`, a
pair per sound (`0x23`/`0x24` ...). So the stock already plays its own sample
on 1 (accent on: `MSTATE + 3` clear, which every signature 1..9 gives), but
at the same level. The time signature is the stock's (Options -> Metronome ->
Time, 1/2 .. 9/16) and is kept; 0.11 adds no signature of its own.
The callback's eight `ldr r3, [r3]; blx r3` sends (six beat sends: `0x2C796`,
`0x2C7D4`, `0x2C830`, `0x2C868`, `0x2C8A8`, `0x2C8FE`; two between the beats:
`0x2C808`, `0x2C8D4`) each become `bl moutb` / `bl mouts`, which change the
velocity and then load and call the synth's input with the same registers and
return address. With the accent on, the bar's first beat goes out `ACCENT` =
40 louder (at most 127) and every other click at most 87, so beat 1 stands out
at every level: level 6 sends 117 / 77, level 10 127 / 87 (the other clicks
are quieter than the stock's from level 8 up). Level 0 stays silent. Whether
the sound engine scales the click with the velocity is not checked on the unit;
the stock's own level setting goes only through it, so it should.

**The count-in** (`trtick`, `trcnt`). A run already waited for the
metronome's next bar (0.9). Now it is always a full bar: started on the
metronome's 1 (as a run that switches it on is), one bar; off the 1, the rest
of the bar and one bar more. Hits in it are taken (`hits_scored`) and not
scored. While it lasts, its beat (1 .. the lesson's beats) is drawn twice the
size (10 x 14 px, the 5x7 font's digit through `fill`) in the kit cell in
place of the number and the name; the BPM line stays. The beat is in the
training redraw signature, so the cell changes on each click.

**The drift** (`dradd`, `drclose`, `drtxt`). Two records of a sum of errors
in ms and a hit count, closed at a bar's end into the bar's hits and mean
(rounded half away from 0):

- a run (`T_DR`): each hit on a note adds its offset from the step
  (`trtick`, `r7 / 2 spb`, so the lesson's grid, not the 16th), closed in
  `trbar`. The kit cell reads `13/13 ▶18 60`: the score, then the drift.
- free play (`T_FR`): each hit the 0.4A count takes adds its surplus
  (`hitbpm`); `mcheck` closes it at the bar's first beat click (`mbar`) and
  asks for a redraw. With no lesson running, the kit cell reads `◀18 96` in
  place of `BPM: 96` while the last bar had hits.

`◀` (0x80) is early, rushing; `▶` (0x81) late, dragging; `=0` on the beat; at
most 99. The two arrows are new 5x7 glyphs after the font's 96 (`ptext` takes
them; `glyph`, which kit names go through, does not). The longest line,
`128/128 ◀99 280`, fills the 16-byte buffer with its NUL. The records are
updated with interrupts held off (`cpsid i`): the free one is written from the
timer 1 interrupt (hits) and the sequencer's (the bar's end).

| | |
|---|---|
| ![Late](img/tile-kit-drift.png) | ![Early](img/tile-kit-drift-early.png) |
| ![Free play](img/tile-kit-free-drift.png) | ![Goal](img/tile-kit-goal.png) |

**The window** (`tolms`, for both the 0.4A count and the training scorer).
NORMAL is 0.4A's min(50 ms, 35 % of a 16th); TIGHT half of it; EASY
(420 - 2 x BPM) / 3 ms, at least 40. EASY is the default:

| BPM | 30 | 60 | 96 | 120 | 150 | 200 | 280 |
|---|---|---|---|---|---|---|---|
| EASY | 120 | 100 | 76 | 60 | 40 | 40 | 40 |
| NORMAL | 50 | 50 | 50 | 44 | 35 | 26 | 19 |
| TIGHT | 25 | 25 | 25 | 22 | 17 | 13 | 9 |

The 0.4A count snaps to the nearest 16th, so where half a 16th is under the
window (EASY from about 190 BPM) every counted hit is in time. Graduation
steps the tempo with the window in use; at the goal its 4 passing bars pass
the lesson (`T_PASS` 1, `PASS`, `t(7, lesson)`) only with NORMAL or TIGHT. In
EASY they set `T_PASS` 2: `GOAL` in the kit cell, `t(9, lesson)`, event 10's
bit 11; 4 passing bars at the goal in NORMAL later still pass it.

**The drop-out.** With it on, the clicks of bars 2, 4, 6 ... after the
metronome starts (`T_BAR`, counted at the bar's first beat click in `mbar`;
0 after a gap of `MGAP` = 4 s between beat clicks, and from the next bar after a
run starts) are not sent, and the pads do not pulse in them. So the first two
bars click, then every other one. The clock, the scoring and the drift go on
as usual.

**Settings.** The mode screen has a sixth entry, `METRONOME HELP`; Right on it
opens the settings screen (training mode 5): Up / Down a row, Right its next
value, Left back to the mode screen. It also shows the window in ms at the
current tempo. Over SysEx they are globals 18..21 (`42` / `43`, as 0.6's):
`window` 0 EASY, 1 NORMAL, 2 TIGHT; `pulse` and `accent` 0 on, 1 off (they are
kept as off flags so a cleared state is the default); `dropout` 0 off, 1 on.
They live at `TR + 1000..1003` (after the training list, `T_DR` and `T_FR` at
`TR + 984` and `992`, the settings row and the bar count at `+1004`, `+1005`),
cleared with a fresh training state, so every power-on starts EASY, pulse on,
accent on, drop-out off (0.13: pulse and accent off, see there). Keeping them on the card (a line like `@LOCK` in
ORDER.TXT) was left out: it would need a second parse at start-up and a write
path for the settings screen, for four values that take a few key presses.

![Settings](img/train-settings.png)

The state reply (`02`) ends with 12 more bytes: window, pulse off, accent
off, drop-out, the settings row, the bar count, then free play's last bar
(hits, mean + 8192 as u14) and the run's. `spadctl.py set window
easy|normal|tight`, `set pulse|accent|dropout on|off`; `state` shows them and
the drifts, `train state` a `goal` field. `spadtest` sets them (`set window
easy`) and puts them back after a scenario; `play ... offset MS` keeps its
offset through the latency correction (before, the correction took it back
out). `scenarios/metronome.txt` checks the count-in, EASY against NORMAL with
2 bars played 80 ms late, and the drifts.

Code: 24180 bytes from `0x38F00` to `0x3ED74`, 1212 more than 0.10C; 4748
bytes left below `0x40000`.

Tests: the window's limits at 30 to 150 BPM in all three, in time at the limit
and out 1 ms past it, both sides; 80 ms late at 60 BPM in EASY and NORMAL, 30
ms in TIGHT; guided scoring in each window; the accent's velocities on beat 1,
other beats, between the beats, a level of 0, the next bar's beat, and off;
the drop-out on bars 0..4 and 255 and off; the bar count and its reset after a
gap; free play's drift (mean, reset, redraw, the kit line `◀15 96`, `▶25`,
`=0`, back to `BPM:` after a bar without hits); the pulse's levels and length,
a hit over it, the guide winning, none with it off, the metronome off or a
silent bar; the count-in on and off the metronome's 1, its digits and the
lesson after it, a hit in it unscored; graduation in EASY (`GOAL`, `t(9)`)
then NORMAL (`PASS`); the settings screen's keys and picture; SysEx globals
18..21 and the state reply; a fresh state's defaults. The tests before 0.11
run with the window NORMAL and the pulse off, as 0.10C behaves; their kit-line
checks now include the drift.

`test_same.py` against 0.10C, every difference:

- start-up picture and the hello reply: the version;
- `train-mode.png`, `anim-train-menu.gif`: the sixth entry;
- `train-grid.png`, `tile-kit-train.png`, `anim-train-guided.gif`,
  `anim-train-free.gif`: the count-in's big beat, then the drift after the
  bar's score (all start in the count-in);
- the six new pictures, which `render_docs.py` also makes from 0.10C (without
  any of it): `anim-metronome-help.gif`, `train-settings.png`,
  `tile-kit-drift.png`, `tile-kit-drift-early.png`, `tile-kit-free-drift.png`,
  `tile-kit-goal.png`;
- the SysEx session: the state replies 12 bytes longer, the globals reply 21
  entries, global 18 (a range error before) now set, so one NAK fewer in the
  metrics summary; with the longer replies, the 5-pin out queue and the 0.6
  state in the peripheral SRAM (its reply ring and buffers); and the training
  state's bytes 0.10C does not use (`TR + 992..1001`: free play's drift
  record from the session's hits, and the pulse setting);
- the training session: the state reply's 12 bytes; the training state's
  window, pulse and bar bytes (`TR + 1000`, `1001`, `1005`), which 0.10C did not
  use.

The 160 random play view states and the 31 training list screens are the
same. All other pictures are byte for byte the same.

Not checked on the unit: everything above. In particular whether a louder
velocity makes the click louder, whether the 80 ms pulse is visible at 12
and 4 of 32 (try 16 and 6), and the first-click flag coming at every bar
(0.4A); the bar count, the accent and the pulse take the beat mod the bar's
beats either way.

### 0.12

VER `0x04C0` (`V0.12`). A new play view layout, designed on the user's drafts.

![Play view](img/metronome.png)

**Rows.** Five rows of 24 px (`GY` = `CH` = 24, `CW` = 80). Row 1: Ext1, the
kit tile, Ext2, 80 wide each; the kit tile spans rows 1 and 2 (`KY` 0, `KH`
48, inside x 81..159, y 1..47). Row 2: pad 1 and pad 2 either side of it; rows
3 and 4 pads 3..8 as before; row 5 the hi-hat pedal and Kick, 120 wide each.
`GRIDLINES` has no line across the kit tile, and `border_seg` the new
neighbours (Ext1 and pad 1, the kit tile and pads 1, 2, 4).

**Tiles.** Every tile has its text at `L1` = 4 and its bar at `L2` = 14 from
its top line. No `V:` anywhere: a pad's bar runs from x + 3 to x + 76 (`PBAR`
70, was 61), the Ext tiles' the same; Kick keeps `Pedal` and its bar where the
hi-hat's is. Free play's verdict (0.9A, `trvtxt`) is drawn over the bar's left
end, its 9 x 9 box cleared first. The Ext tiles read like pads: `E1` / `E2`,
the role of the input hit last (`N/A` with no sample; 0.3S drew the label),
the tempo or offset right-aligned to x + 77.

**The kit tile**, top to bottom: the number and its arrows (`glyph`, as
before, y 3), the name (`text`, y 11), the stat line (y 20), the beat circles
(y 29) and the icons (y 39); inverted as before.

- Stat line: with the metronome on, `120 BPM` (was `BPM: 120`) centred with
  the up / down arrows. While a lesson runs, the tempo at the left and
  `bpmpre`'s right part right-aligned: `COUNT n` in the count-in (0.11 drew
  the beat 10 x 14 in place of the number and the name), the bar's
  `matched/expected`, `PASS` or `GOAL`. ` BPM` is left out when the two would
  come closer than a space: past 99 notes a bar at most tempos, or `COUNT n`
  at 280. While a kit loads, the kit-wide bar is here, as before.
- Beat circles: one per beat of the stock time signature (`nbeats`, 1..9),
  the beat of the last beat click (`MBEAT` mod the beats) filled; up to 5
  beats 7 px circles 12 px apart, 6..9 beats 5 px ones 8 px apart, centred.
  `MBEAT` is in the redraw signature. Only with the metronome on.
- Icons, always all four in fixed slots (each centred in a quarter of the
  tile): the pan mirror (0.8), S+ (0.8A), the lock (0.4), the training target
  (0.9). Solid when on, dotted (only the pixels whose x + y is even) when off.
  One table of byte columns and `bmp` replace `mirmark`, `sbmark`, `padlock`
  and `trmark`.

| | | | |
|---|---|---|---|
| ![3/4](img/tile-kit-sig-3-4.png) | ![7/8](img/tile-kit-sig-7-8.png) | ![9/16](img/tile-kit-sig-9-16.png) | ![Icons on](img/tile-kit-marks.png) |
| ![Count-in](img/tile-kit-count.png) | ![Pass](img/tile-kit-pass.png) | ![Loading](img/tile-kit-loading.png) | ![Off](img/tile-kit.png) |

**The drift** (0.11) is no longer on the screen: the run's and free play's
records, the state reply and `spadctl.py state` are unchanged. `drtxt` is gone.

**The time signature.** The pulse (`mpulse`), the louder 1 (`moutb`) and the
bar count already took the beat mod `nbeats`. The count-in did not: its start
mixed the metronome's beat with the lesson's beats (`MBEAT mod n - SIG`), so
with another signature the lesson did not start on the metronome's 1, and in
9/16 from beat 9 there was no count-in at all. It now counts the metronome's
beats: from its 1 one bar, off it the rest of the bar and one bar more; `trcnt`
numbers the beats 1 .. `nbeats`. With a lesson in the same signature as the
metronome nothing changes.

Code: 24084 bytes from `0x38F00` to `0x3ED14`, 96 fewer than 0.11; 4844 bytes
left below `0x40000`.

Tests: the grid lines (none across the kit tile), the bars from the tile's
edge, every strip tile's bar and labels, `E1` / `E2` with the role or `N/A`,
no `V:` on three screens; the stat line in a lesson at its worst cases (280
`255/255`, 200 `128/128`, 280 `COUNT 4`: ` BPM` left out, inside the tile),
`PASS`, `GOAL`; circles for 1..9 beats at their first, middle and last beat,
the redraw on a new beat, none with the metronome off; the four icons on and
off, each change only in its slot; the count-in, the pulse and the louder 1 in
3/4, 7/8 and 9/16.

`test_same.py` against 0.11, every difference:

- every picture of the play view (grid, tiles, hotkeys, training grids, all
  animations but the backlight) and the start-up picture (the version);
- the 160 random play view states;
- the SysEx session: the version reply (twice), the same bytes in the 5-pin out
  queue and the peripheral SRAM's reply copy.

The training list, the mode and settings screens, the home screen's kit line
and SENS field, the backlight animation and the training session are the same.

Not checked on the unit: everything above.

### 0.12A

VER `0x04C1` (`V0.12A`). A scorer fix found on the unit, and the Ext tiles' number.

**A bar's first notes played early counted in the bar before.** `trtick` reads
the hit ring once a pass, after the click handling. A hit a few ms before a
bar's first click (its nearest step the next bar's first) was read before the
click: matched to the right step, but counted in the bar that was ending
(capped there at the notes expected), and the next bar missed it. Lesson 1
played on time with its downbeats a little early read 11/13 a bar, under
graduation's 90 %, so on the unit (where about half the downbeats land early)
the tempo never stepped. Free play's bar results had the same error; the
emulator tests hit 2 ticks after each click, so they never saw it. Since 0.9.

Now such a hit stays in the ring (and out of `hits_scored`) until the click
comes, and is matched then, in its own bar. Only for the bar's first step,
only once the run is past its count-in, and only up to 2 beats after the last
click, so a stopped metronome cannot hold the ring.

The emulator test that shows it: lesson 1 in graduation with the metronome
started at several of its beats (4/4, 3/4, 7/8, 9/16), every hit 1.5 ms late,
1.5 ms early and 20 ms early, events in time order. 0.12 scored the last bar
11/13 with early hits and kept the tempo; 0.12A scores 13/13 every bar and
steps 60 to 65. The 0.12 count-in change was not the cause: in 4/4 it counts
as 0.11 did.

**Ext tiles: the velocity.** For a dual-zone pad on Ext 1, the tile reads the
role of the zone hit last and its velocity as hit: `E1 Snare 96`, then `E1 Rim
40` once 1B is hit. The velocity is kept unfaded at `TR + 1006` (Ext1) and
`1007` (Ext2), written by the velocity hook; the bar still fades. The roles
come from the kit as the pads' do (`prole`, per input and layer); `RIM` is a
new role code (`Rim`). Kick keeps the hit tempo or offset.

Host: `spadtest.py`'s `sync` waits up to 2 bars + 2 steps + 1 s for the step
to move, since the count-in can be the rest of a bar and a bar more.

Code: 24212 bytes to `0x3ED94`, 128 more than 0.12; 4716 bytes left.

`test_same.py` against 0.12: the pictures with Ext hits (`hits.png`,
`tile-ext1-hit.png`, `anim-hits.gif`) and the start-up picture; the random
play view states (their Ext numbers); in the SysEx session the version reply,
one byte longer (`0.12A`), so the 5-pin out queue and the reply buffers after
it are shifted. Everything else is the same.

### 0.13

VER `0x04D0` (`V0.13`). The metronome help's four settings in the stock
metronome menu, and new power-on values.

**In the menu.** The stock metronome page (Up + Right held, or Options →
Metronome) has six items: SWITCH, SOUND, TEMPO, LEVEL and the two halves of
TIME-SIG (cursor `0x100001EC` 0..5). Down past the last one now opens a second
page with the same title and four more rows, drawn in the stock font at the
stock positions (labels at x 0, values at x 160, y 40 + 16 per row, the value
inverted under the cursor):

| Item | Values | Same as |
|---|---|---|
| `DROPOUT:` | OFF, ON | METRONOME HELP's drop-out, global 21 |
| `PULSE:` | OFF, ON | the beat on the pads, global 19 |
| `ACCENT:` | OFF, ON | the louder 1, global 20 |
| `WINDOW:` | EASY, NORMAL, TIGHT | the timing window, global 18 |

Right steps a value up, Left down, stopping at the ends. Down after WINDOW goes
back to SWITCH, Up from SWITCH to WINDOW. The bytes are the ones the training
mode's METRONOME HELP screen and SysEx use (`TR + 1000..1003`), so the three
always agree. Nothing is written to the card or the flash.

How: the page's entry (`0x1678A`) ends with its draw request (`bl 0x10934` at
`0x167B8`); `mmenter` takes that call, puts our Up / Down (`+0x30`, `+0x34`)
in place of the stock's, and puts the cursor back on SWITCH when it was left
on one of ours. Up / Down move the cursor 0..9; on 0..5 they install the stock
item's Left / Right through `0x166BC` as before, on 6..9 ours. The screen
handler's full draw (`bl 0x1289E` at `0x129EA`) and cursor redraw (`bl 0x128EA`
at `0x129F6`) go through `mmfull` and `mmcur`, which call the stock routines on
0..5 and draw our rows on 6..9; crossing between the pages clears the rows'
bands and draws the other page whole.

**Power-on.** A fresh training state (every power-on) now starts with the
window EASY, pulse off, accent off and drop-out off: `trget` sets the pulse
and accent off flags after clearing. Graduation still shows `GOAL` in EASY.

| | |
|---|---|
| ![Stock page](img/menu-metro-stock.png) | ![Our page](img/menu-metro-help.png) |

Host: a scenario, `metro-menu`, opens the menu by keys and steps each item
(see testing.md). The emulator's key model now queues the stock's type 4 for
a combination held 1.2 s and calls the metronome page's handlers for clicks,
as `0x14D40` does, so the scenario runs whole there.

Code: 24876 bytes to `0x3F02C`, 664 more than 0.12A; 4052 bytes left.

`test_same.py` against 0.12A: the two pictures of our page (`menu-metro-help`,
`menu-metro-window`) and the start-up picture; in the SysEx session the
version reply, one byte shorter (`0.13`), so the 5-pin out queue and the
buffers after it are shifted. A build of the same code named `0.12A` differs
from 0.12A only in the two menu pictures. (The SysEx session and the pictures
set their settings explicitly, so the new power-on values do not show there.)

### 0.14

VER `0x04E0` (`V0.14`). Up + Down gets a third state: full level.

**The cycle.** Each Up + Down press (switched on the press, as since 0.3X)
steps off → sensitivity boost → full level → off. Full level is the boost
(`SBON`) with `TR + 1008` (`FV_ON`) set as well (`fvon` tests both, so a fresh
view state that clears `SBON` also ends full level). The boost stays applied
under full level, so soft hits still register; what they play at no longer
depends on it. `TR + 1008` is cleared with a fresh training state
(`TRCLR11` is now 1016), so full level is off at power-on, like the boost.

**What full level changes.** `velhook` returns 127 for every hit with a
velocity above 0, on every input (pads 1..8, Ext 1A/1B/2, kick, hi-hat open,
mid, closed, pedal chick and splash). The stock uses that one value for all
three sends that follow each velocity call (at `0x2C168`: `0x1C8F4` and
`0x2DA2C` with `0x90 | channel`, then the sound), so the sample, USB MIDI and
5-pin MIDI all get 127. The bars, the Ext tiles' numbers and the layer shown
follow the 127. The hit tempo and the metronome count, the metrics
(`vel_sum`, `vel_max`) and the hit stream keep the velocity as hit. Training
scoring takes no velocity (`trhit` records only the input and the time).

**The S+ slot.** The second icon is now a wave, 9x7 on the centre row: flat
and dotted (off), small (the boost), full height (full level), solid when on.
The other three icons and the slots are as in 0.12.

| Off | Boost | Full level |
|---|---|---|
| ![](img/key-ud-before.png) | ![](img/key-ud-after.png) | ![](img/key-ud-full.png) |

**Kit arrows.** The Left / Right arrows move from beside the number to the
kit tile's sides: tips at `x + 3` (left) and `x + 76` (right), 4 columns by 7
rows as before, centred on `y + 10`, between the number and the name. Each
still shows only toward a kit that exists. While the kit is locked there are
none (0.4 to 0.13 pointed them in, `>12<`); the padlock icon shows the lock.
The number and the name stay centred on their lines.

| Unlocked | Locked | First kit |
|---|---|---|
| ![](img/key-lr-after.png) | ![](img/key-lrlock-after.png) | ![](img/tile-kit-first.png) |

**SysEx.** `30` (boost) takes and reports 0 off, 1 the boost, 2 full level;
3 or more is out of range. The state reply's boost byte and event 3 report the
same 0..2. `spadctl.py boost on|off|full`; scenario steps `set boost full` and
`expect boost == full`. The runner already puts `boost` back as it was.

Code: 25052 bytes to `0x3F0DC`, 176 more than 0.13; 3876 bytes left.

`test_same.py` against 0.13: every picture with the kit tile (the S+ slot is a
wave now, the arrows moved) and `start.png`; the random play view states for the same
reason; in the SysEx session only the version (`0.14`, the same length as
`0.13`, so nothing is shifted).

### 0.15

VER `0x04F0` (`V0.15`). The kit tile (80x48 at x 80, y 0) gets the user's
layout; nothing outside it changes.

| Rows (y +) | What |
|---|---|
| 3..9 | the number and the name on one line, `15 SALAMNDR` (one 3 px space), centred, in the proportional 5x7 font; the arrows at the edges |
| 14..20 | with the metronome on: `120 BPM` centred, no up / down arrows; in a lesson `120 BPM` from x + 3 and the result, `COUNT n`, `PASS` or `GOAL` right-aligned to x + 77; while a kit loads, the kit bar |
| 24..29 | a circle per beat of the stock time signature, current beat filled |
| 34..44 | four 11x11 icons at x + 7, 25, 44, 62 |

- **One line.** The number (no leading zero) and up to 8 letters of the name
  are written into a buffer and centred with `pcentre`. The widest line the
  tile can get, `99 ` and eight of the widest glyph, is checked against the
  room between the arrows, so no name is ever cut or overlaps them.
- **Arrows.** The same 4-column triangles, tips at x + 1 and x + 78, centred on
  y + 6; only toward a kit that exists, none while locked (as 0.14).
- **BPM line.** The up / down arrows are gone. A lesson's left part moved from
  x + 2 to x + 3 and the right edge from x + 78 to x + 77, so ` BPM` is now
  left out one case sooner: `120 COUNT 2` in a count-in at 120 BPM (it was
  `120 BPM COUNT 2`).
- **Circles.** Always 6 px circles 8 px apart, centred as in the mock
  (`x + 40 - (8 (n - 1) + 5) / 2`), for 1 to 9 beats.
- **Icons.** `icon11` draws an 11x11 bitmap as two byte-column strips (rows
  0..7, 8..10). Each icon has an on and an off bitmap in the table (`I11`,
  `i11off`): off keeps every other pixel along straight runs and every pixel
  with no straight neighbour; the mirror has its own off picture. The
  sensitivity slot shows `w0` (off), `w1` (boost) or `w2` (full level). The
  7x7 and 9x7 icons and the `dotted` drawing they used are no longer drawn.

| Idle | Metronome | Lesson |
|---|---|---|
| ![](img/tile-kit.png) | ![](img/tile-kit-metronome.png) | ![](img/tile-kit-train.png) |

Code: 25116 bytes to `0x3F11C`, 64 more than 0.14; 3812 bytes left.

`test_same.py` against 0.14: every picture with the kit tile, `start.png` and
the random play view states; in the SysEx session only the version reply
(`0.15`).

### 0.15A

The same firmware as 0.15 in less code. Nothing a user, a SysEx host or the
log sees changes: the screens, keys, commands and replies, events, the hit
stream, the state, metrics and training replies are as in 0.15. Only the
version (`0x04F1`, `V0.15A` on the start-up screen and in the hello reply)
differs.

Code: 24436 bytes to `0x3EE74`, 680 fewer than 0.15; 4492 bytes left below
`0x40000` (was 3812). Where the bytes came from (each step measured on the
build before it, so pools and alignment make them approximate):

| Change | Bytes |
|---|---|
| `arrow` gone: the kit arrows are the font's `0x80` / `0x81` glyphs (the same 4-column triangles) drawn with `bmp`. Its up / down code had no caller since 0.15 dropped the BPM arrows | 176 (with the next two) |
| `bmp` without the dotted flag (`0x100`, no caller since the 7x7 and 9x7 icons went) | |
| `glyph` folded into `textl` (its one caller, the start-up Src line), each glyph's five columns through `bmp`; the capitals-only `text` entry (no caller) and `glyph`'s clamp of characters past `0x7F` (the line has none) gone | |
| The icon table holds the nine bitmaps the tile shows (`I11USED`), not twelve: w0 on, w1 off and w2 off were never drawn. The sensitivity slot's index is 2 + the level; no 0/1 normalising after `pmon` and `lklocked`, which give 0 or 1 | 88 |
| Ext1 and Ext2 tiles in one loop (they differ only in constants that follow from the tile's number) | 128 |
| The pedal tile's `Pedal` label and bar frame drawn once before its three forms (loading, SWITCH, VARIABLE), which drew it each; nothing else they draw touches those rows | 60 |
| `ldchunk`: the streaming file's chunks read / total, written out twice (`kitprog`, `lstate`) and once more in `ldots` | 56 |
| The pedal tile's two threshold ticks in a loop | 40 |
| `vg_hsel`: the VARIABLE pedal tile's word inverted for a state, shared by the stock state and `trhh` | 24 |
| The metronome menu's labels 9 bytes apart (16 in 0.13) | 28 |
| The kit name copied in one loop (0.15 measured its length first) | 12 |
| `cbz`/`cbnz` for about 35 more `cmp rN, #0` + `beq`/`bne` (the 0.10B flag check: no path reads the flags), 2 narrow forms | 76 |

Considered and left: working out the off bitmaps at run time (the offpix
rule) would now save only the lock's and the target's (44 bytes), about what
the code to derive them costs; a cleaned-up lowercase font is not possible,
as `ptext` draws a kit name's lowercase letters from it.

How identity was shown: the compacted source built at 0.15's VER `0x04F0`
passes `test_same.py` against the 0.15 build with no difference at all (90
pictures, 160 random play view states, the SysEx session's 215 messages, the
5-pin queue and the peripheral SRAM, the training session and list). At
`0x04F1`, `test_same.py` against 0.15 differs only in `start.png` (the
version line) and in the session's two hello replies (`0.15A`, a byte
longer), which shifts what follows them in the 5-pin out queue and the reply
ring in the peripheral SRAM. Coverage over `test_same.py` (unicorn block
hooks): every new or changed routine runs; what is not reached is as before
(error branches, strings the disassembly reads as code). The build is
reproducible: two builds give the same bytes.

Not checked on the unit: everything above.

### 0.16

VER `0x0500` (`V0.16`). Forgiving training, for players starting out or with
limited fine motor control. Everything outside a lesson run is as in 0.15A,
except the window's new default, which the 0.4A count outside training also
uses.

**The window GENTLE** (`tolms`). Twice EASY: 2 x max(40, (420 - 2 x BPM) / 3)
ms, so at least 80 ms. It is `S_WIN` = 3 (`W_GENTLE`), after TIGHT, so EASY,
NORMAL and TIGHT keep their SysEx values (global 18 now takes 0..3):

| BPM | 30 | 60 | 96 | 120 | 150 | 200 | 280 |
|---|---|---|---|---|---|---|---|
| GENTLE | 240 | 200 | 152 | 120 | 80 | 80 | 80 |
| EASY | 120 | 100 | 76 | 60 | 40 | 40 | 40 |

The scorer matches a hit to the nearest step first, so the window that takes
effect is never more than half a step (at 60 BPM: 125 ms for 16ths, 250 ms for
8ths). The 0.4A count snaps to the nearest 16th, so from about 60 BPM every hit
it counts is in time in GENTLE.

- **Power-on.** `trget`'s fresh state sets `S_WIN` to 3 with the pulse and accent
  off flags. Settings are still not stored: every power-on starts GENTLE.
- **The metronome menu.** `WINDOW:` shows GENTLE, EASY, NORMAL, TIGHT, wide to
  tight; Right steps toward TIGHT, Left toward GENTLE, stopping at the ends.
  Each item's table byte now holds an offset `k` and the value shown is
  `(byte + k) & max`: the off flags (`k` 1, max 1) show as before, the window
  (`k` 1, max 3) shows byte 3 first. 0.13 had an off-flag bit there and the
  window shown as stored.
- **METRONOME HELP.** Right cycles the window 0, 1, 2, 3, 0 (EASY, NORMAL,
  TIGHT, GENTLE, EASY), so from the power-on GENTLE it goes wide to tight as
  well. The value strings gain `GENTLE`.

| | |
|---|---|
| ![Our page](img/menu-metro-help.png) | ![WINDOW, Right once](img/menu-metro-window.png) |

**Graduation** (`trgrad`). 4 passing bars in a row step the tempo `GRAD_STEP` =
2 BPM up (was 5), capped at the goal. The tempo never goes down: 0.9A to 0.15A
stepped it 5 down after 2 bars under 60 %, not below the start; now a bar that
does not pass only starts the count of 4 again, at the same tempo, and `T_LOW`
(the state reply's `low_streak`) stays 0. A bar passes with at least 90 % of its
notes on time and at most 10 % wrong, or in GENTLE `GRAD_PASS_G` = 70 % and
`GRAD_WRONG_G` = 20 %. 70 % takes 3 of 4 quarter notes, 10 of 13 notes of lesson
1. At the goal, 4 passing bars set `PASS` with NORMAL or TIGHT and `GOAL` with
GENTLE or EASY (the 0.11 rule, `S_WIN - 1 < 2`).

**Double hits** (`trdbl`, `trrole`). A hand that shakes or bounces can land a
second hit on the same pad a few tens of ms after the first. 0.15A scored it as
another hit on the same step (on time, capped at the notes expected) or, past
half a step, as a wrong one. Now, in every kind of run, a hit is not scored when
an earlier hit on the same role was scored at most min(`DBL_MS` = 60 ms, a third
of the lesson's step) before it. It is still taken (`hits_scored` counts it), and
it is not wrong, not on time, early or late, not in the drift, and gets no free
play verdict. Only scoring looks at it: the sound, the pad light, the hit tempo,
the metrics and the hit stream are as before.

The limit: a bounce or a shake of the hand lands within a few tens of ms, while
a real second note on a pad is a whole step after the first (250 ms for 16ths
at 60 BPM). How far apart doubles really come on the unit is not measured yet. A third of a
step keeps fast notes scored where a step is short: 16ths at 200 BPM are 75 ms
apart, so there the limit is 25 ms. A flam on one pad (grace then main within
the limit) scores once. The hi-hat's three zones are one role (HH), as the
scorer takes them.

How: the hit ring's entries (`T_HITS`, 8 x 8 bytes) keep their spare byte 6
(`T_DBLF`); the scorer sets it to 1 for a double and 0 for a hit it went on to
score. `trdbl` looks at the other seven entries for one with `T_DBLF` 0, the same
role and a time 0..limit ticks before. Entries not yet read are later, so their
difference wraps past the limit; the writer (`trhit`) never touches byte 6. The
limit is measured from the last scored hit, so in a run of three hits 40 ms
apart the third (80 ms after the first) is scored. A hit the 0.12A rule leaves in
the ring for the next click is checked again when it is read, with the same
answer.

**No out-of-time inversion in a lesson** (`oot`). The 0.3P flash inverts a pad
cell or an Ext / Kick tile for 150 ms after a hit out of the window, whenever the
metronome runs. During a lesson (training mode 4) that read as a failure flash on
every hit off the beat, and it is the same inversion the guide uses for a Kick or
Ext note that is due. `oot` gives the flag to the screen as 0 while a lesson
runs; the three readers (`vgrid`'s pad cells, `trflash` for the strips,
`vbcell` for the borders between inverted cells) go through it. The flag itself
is set as before, so the metrics' out-of-time count and the hit stream are
unchanged. Free play's verdict letters (`E`, `L`, `X`) stay: they are that mode's
purpose. Missed notes never flashed anything; the bar's score has been steady
since 0.10C (no blinking `0/13`), and a test now checks a missed bar's `1/6`
across `TRRES`.

**Host.** `spadctl.py set window gentle`, `state` shows `GENTLE`; `spadtest`
takes `set window gentle`. `scenarios/graduation.txt` expects 2 BPM; `metro-menu`
steps Left past EASY to GENTLE; `smoke` expects `0.16`.

Code: 24532 bytes from `0x38F00` to `0x3EED4`, 96 more than 0.15A; 4396 bytes
left below `0x40000`.

Tests: the GENTLE model (30 to 280 BPM) and the 0.4A count at its limit; guided
scoring in GENTLE at 60 BPM (200 ms early and late on time, 201 out) and 120 BPM
(120 / 121), EASY 101 ms late; the settings screen's GENTLE and `+-152 MS` at 96
BPM, Right to EASY; the menu's power-on GENTLE, Right to EASY, NORMAL, TIGHT and
clamped, Left on GENTLE clamped; power-on globals 18..21 raw 3 1 1 0; graduation
60 to 70 in 2 BPM steps (NORMAL, EASY, GENTLE), `PASS` / `GOAL`, missed bars at
64 and at the goal keep the tempo, `T_LOW` 0; GENTLE passing 3 of 4 (75 %),
failing 1 of 4, 5 notes with 1 wrong passing and 2 wrong failing, NORMAL with 1
wrong failing; doubles at 59 / 61 ms, a triple, on a pad with no note, kick +
snare together, the hi-hat's zones, at 200 BPM 20 / 30 ms, in wait for me, the
velocity hook passing both hits on, the bar counting the kick once; out-of-time
flags set in a lesson with no inversion of the pad or the Kick tile, and both
inverted with training off; a missed bar's result steady. Older tests: the
graduation ones now expect 2 BPM steps and no step down, the wait-for-me hits
are 150 ms apart (5 ms apart was a double), the menu and settings tests start
from GENTLE where they start from power-on.

`test_same.py` against 0.15A: `start.png` (the version), `menu-metro-help.png`
and `menu-metro-window.png` (they start from the power-on state: `WINDOW:
GENTLE`, then EASY after one Right), `anim-train-free.gif` (free play's hits off
the beat no longer invert their cells); in the SysEx session the version reply,
one byte shorter (`0.16`), so the 5-pin out queue and the reply buffers after it
are shifted. A build of the same code numbered `0x04F1` (`0.15A`) differs from
0.15A only in those three pictures: the SysEx session, the training session and
list and the 160 random play view states are the same (their settings are set
explicitly, so the new power-on window does not show there).

Not checked on the unit: everything above.

### 0.17

VER `0x0510` (`V0.17`). NOTES: a lesson's pattern played as quarters, 8ths or
16ths, so a rudiment written once (one step per stroke) can be practised at
each note value. The lesson format is unchanged; [lessons.md](lessons.md#notes-one-pattern-as-quarters-8ths-or-16ths-017)
has an example.

**The setting.** `S_NOTES` (`TR + 1009`): 0 as written, 1 `1/4`, 2 `1/8`, 3 `1/16`.
It is cleared with a fresh training state, so every power-on starts as written.
The mode screen has a seventh entry, `NOTES`, with its value at x 80; Right on
it steps the value (wrapping) and starts the demo again. The entries are now 11
px apart from y 28 (13 from 30 before), so seven fit above the hint line. Over
SysEx it is global 22 (0..3), so the globals reply has 22 entries.

![Mode screen](img/train-mode.png)

**The steps** (`trnotes`, called by `trdemo` and `trgo`, so by every demo and
run start, including `train start` over SysEx). The loader keeps the lesson's
own GRID in `W_GRID` (`TR + 1010`). As written, `T_GRID` is that; otherwise
`T_GRID` = beats << (n - 1) (1, 2 or 4 steps a beat). `T_SPB` = `T_GRID` /
beats, and `T_NBARS` = `T_NSTEPS` / gcd(`T_NSTEPS`, `T_GRID`): the bars until the
pattern and the bar line start together again (as written: the lesson's bars).
Everything that times or scores a step already took `T_SPB`, `T_GRID`, `T_NBARS`
and `tridx` (the step mod `T_NSTEPS`), so the demo, the guide (a beat ahead),
the hi-hat and Kick / Ext cues, the scorer, the 0.12A early-downbeat rule, the
count-in and graduation follow without change. The beat circles show the
metronome's beats, which the bar keeps.

| Lesson | As written | `1/4` | `1/8` | `1/16` |
|---|---|---|---|---|
| 4 steps, GRID 4 in 4/4 (a rudiment) | 4 a bar, 1 bar | 4, 1 | 8, 1 (twice) | 16, 1 (4 times) |
| 16 steps, GRID 16 | 16, 1 | 4, 4 | 8, 2 | 16, 1 |
| 12 steps, GRID 12 (triplets) | 12, 1 | 4, 3 | 8, 3 | 16, 3 |
| 6 steps, GRID 6 in 3/4 | 6, 1 | 3, 2 | 6, 1 | 12, 1 |

**A bar's notes** (`trexp`). 0.9 to 0.16 counted each bar's expected notes at
load into `T_BEXP` (4 bytes, `MAXBARS`). A re-timed lesson can run to many more
bars (two bars of 16ths at `1/4` are 8), so `trbar` now counts them at the bar's
end: the roles with a note on each of its `T_GRID` steps, through `tridx`. As
written that is the same count; the load-time loop is gone and `T_BEXP` is
unused.

**The kit tile.** While a run is on and NOTES is set, the stat line reads
`60 1/8` in place of `60 BPM`, and leaves the value out where it leaves ` BPM`
out (the result would come closer than a space). The tile's text buffer grew
from 16 to 20 bytes so `280 1/16` and `128/128` both fit.

**Host.** `spadctl.py set notes as_written|1/4|1/8|1/16` and `get globals`; the
runner takes `set notes ...` and puts it back. `scenarios/notes.txt` starts
lesson 1 at `1/4` and `1/16` and checks the steps a bar in `train state`.

Code: 24744 bytes to `0x3EFA8`, 212 more than 0.16; 4184 bytes left below
`0x40000`.

Tests: steps a bar, a beat and bars for four lessons at each value; the step
a beat and 1/4 or 3/4 into it at each value; scoring at `1/16` (16 / 16, every
other 8 / 16) and `1/4` (4 / 4, 16ths off the beats early or late); each bar's
expected notes for a lesson looped over 4 bars; the guide at `1/4`; the kit
tile's `60 1/16`, `60 1/4`, `60 BPM` as written and the crowded case; the mode
screen's NOTES entry, its values and the demo restarting in them; the demo at
`1/4`; graduation at `1/4`; global 22 and `train start` applying it; the
`notes` scenario; the 9 starter rudiments (lessons 1 to 9) at each value, every
stroke played on its step until the pattern meets the bar line again (3 bars
for the 6- and 12-stroke ones at 1/4, 1/8 and 1/16): every bar's notes on time,
none wrong. Older tests: the globals reply has 22 entries, the mode
screen's entries are 11 px apart, the runner's put-back list includes `notes`.

`test_same.py` against 0.16: `start.png` (the version), `train-mode.png` and
`anim-train-menu.gif` (the seventh entry, the entries 11 px apart); in the
SysEx session the version reply (`0.17`, the same length) and the globals
replies, one entry longer, so the 5-pin out queue and the reply buffers after
them differ; in the training session the replies are the same and the training
state differs only in its bytes: `T_BEXP` is no longer written and `W_GRID` is.
The 160 random play view states and the 31 training list screens are the same.

Not checked on the unit: everything above.

### 0.18

VER `0x0520` (`V0.18`). Up + Down gets two jobs: a short press steps a
velocity curve, a long one switches S+. The kit tile's icons grow to 13x13
and get a fifth slot for the curve. A dual-zone pad on Ext 1 gets its own
tile.

**The keys.** Up + Down is still read from the scanner's raw key bits (0.3X),
and `SBARM` still swallows the release clicks. A press begins when both keys
are down and `SBARM` has run out (`TR + UD_F` bit 0, `now()` in `UD_T`).

- Held `UDLONG` ticks (1 s, as the kit lock): S+ switches, once a press, while
  still held. On the home screen with the view off, the SENS field is redrawn
  at once, as before.
- Let go sooner (either key up): the curve steps, Linear → Soft → Very soft →
  Weak → Full → Linear (`vcstep`).

0.3X to 0.17 switched on the press itself. Both are off at power-on: S+ as
before, the curve (`TR + VC`, 0.14's full-level byte) with a fresh training
state (`TRCLR11` is now 1020).

**The curves.** `velhook` gives the sound, both MIDI outs, the bars and the
layer the curve's value, as 0.14's full level did; the hit tempo, metrics,
the hit stream and training keep the velocity as hit. 0 stays 0. The shaped
curves are the usual floor-and-exponent pad curve: `floor + (127 - floor) x (v / 127) ^
exponent`, rounded, 1..127. They are precomputed into one 384-byte table
(`VCTAB_BIN`, 128 bytes a curve).

| Curve | Floor | Exponent | 1 → | 32 → | 64 → | 127 → |
|---|---|---|---|---|---|---|
| Linear | | | 1 | 32 | 64 | 127 |
| Soft | 25 | 0.5 | 34 | 76 | 97 | 127 |
| Very soft | 45 | 0.4 | 57 | 92 | 107 | 127 |
| Weak | 60 | 0.35 | 72 | 101 | 113 | 127 |
| Full | | | 127 | 127 | 127 | 127 |

S+ is no longer a level of the same switch: it is the trigger scan's
sensitivity, on or off, whatever the curve.

**The icons.** Five 13x13 slots at x + 4, 19, 34, 49 and 64 (2 px apart, 3 px
from the tile's lines), rows y + 33..45: the mirror, S+, the lock, the
training target, the curve (`icon13`, `I13USED`). The first four have an on
and an off (dotted) bitmap. S+ is rising bars with an arrow again. The curve
slot shows the curve's shape filled under it. These shapes are drawn
exaggerated so the five read apart; they are not the curves themselves. A
pixel is lit when at least half of its 8x8 sub-samples lie under the shape.

| Off | S+ on | Soft | Full |
|---|---|---|---|
| ![](img/key-ud-before.png) | ![](img/key-udhold-after.png) | ![](img/key-ud-after.png) | ![](img/key-ud-full.png) |

**A dual-zone Ext 1** (the user's design). This applies when Ext 1's rim
(input 9) plays a sample, the same test `prole` uses for `N/A` (`e1dual`), and
the kit is loaded. Otherwise the tile is 0.17's.

- Line 1 is the head's role (input 8) from x + 3, with no `E1`. It never
  changes with the zone. The last hit's velocity is right-aligned, as 0.12A.
- Line 2 has `H` and `R` at x + 4 and x + 14. Each is inverted in an 8x9 box
  (rows 13..21) when that zone was hit last (`TR + EXM`). A zone hit `EXRS`
  ticks (30 ms) or less after the other is a rimshot, and both are marked.
- Then come two bars, x + 23..76, each 4 rows outlined with a 2-row fill, 1
  row apart. The head's (rows 13..16) shows `VS + 40`, now the head alone. The
  rim's (rows 18..21) shows `TR + RIMV`, which fades as the strips do.
- Free play's verdict is drawn over the bars at x + 25.

While the kit loads, the tile is the loading one (`E1` and the zone's role, as
before). The rim's hits go to `RIMV`, not `VS + 40`, also for a single-zone
input, where they play nothing anyway.

| Head | Rim | Rimshot |
|---|---|---|
| ![](img/tile-ext1-head.png) | ![](img/tile-ext1-rim.png) | ![](img/tile-ext1-rimshot.png) |

**SysEx.**

- `30` (boost) takes and reports 0 or 1; 2, 0.14's full level, is out of range
  now. Event 3 and the state reply's boost byte are 0 or 1.
- The curve is global 23 (`vcurve`, 0..4), so the globals reply has 23
  entries.
- The state reply ends with the curve, one byte more.

On the host: `spadctl.py boost on|off`, `set vcurve linear|soft|vsoft|weak|full`
and `state` (its `vcurve`). The runner takes `set vcurve ...` and puts it back.
Two scenarios cover it: `hotkeys` steps the curve round and holds Up + Down for
S+, and `ext1` is new.

Code: 25660 bytes to `0x3F33C`, 916 more than 0.17; 3268 bytes left below
`0x40000`. `check_refs` now allows keystone's error on a firmware call up to
4096 bytes (it was 2048). Keystone is that far out on calls past `0x3E800`;
`fix_abs_calls` encodes every such call again by hand either way.

**Tests:**

- the three curve tables against the formula (rounded half up) at every velocity,
  and Linear and Full;
- every input at Full gives 127 to the stock, while the stream, metrics and
  training keep the velocity as hit;
- pad 3 at four velocities under each curve, the rim under Soft, and S+ alone
  not touching the velocity;
- Up + Down short in both orders, the curve wrapping, one tick short of 1 s,
  held 1 s and held 3 s (one switch), the stale-HELD logs, and no event at all;
- S+ held with the view off (the SENS field) and with the kit locked; the S+
  event;
- the five icon slots' places, every curve bitmap and its redraw;
- the dual-zone tile: the markers after a head hit, a rim hit, a rimshot and a
  rim alone after it, the bars' rows and widths, the title through it all, and
  the single-zone fallback;
- SysEx boost 0 / 1 / range, global 23 and the state reply's curve, and the
  power-on state;
- the `hotkeys` and `ext1` scenarios whole.

`test_same.py` against 0.17 shows these differences:

- every picture with the kit tile (the icons) and the Ext 1 pictures of a
  dual-zone kit;
- the random play view states;
- in the SysEx session, the version, the state replies (one byte longer) and
  the globals reply (one entry longer), so the 5-pin out queue and the reply
  buffers after them;
- in the training session, the replies after a state query.

The training state and the training list screens are the same.

Not checked on the unit: everything above.

### 0.19

VER `0x0530` (`V0.19`). The metronome clicks at the tempo shown from power-on,
tile titles get a prefix and never change with a hit, the bottom row is
redrawn, and the pedal's chick shows on the hi-hat triggers.

**The metronome's speed after power-on.** A stock fault: the official 1.1.00
has the same code. The settings load (`0x1A6D8`, from main's `0xDD5C`) puts the
saved tempo in `0x10002A20`, which the screens and SysEx read. Main then starts the
metronome's timer with a fixed 120 (`0xDD72`: `movs r1, #0x78`; `0xDD76`:
`bl 0x2C58A`), and so does the other start-up path (`0x2F702`, `0x2F706`, inside
`0x2F61E`). Nothing applies the saved tempo until a tempo step, a tap or a
received clock calls the setter (`0x2C61C`). So with 50 saved the screen read 50
and the click ran at 120 until the first Up or Down.

`mtinit` replaces both calls and passes the tempo shown. Outside 30..280 it
passes 120 and writes 120 to the tempo as well. It runs only at start-up,
before the metronome can be on, so Ext. Clock RECEIVE, graduation, a lesson's
tempo and a running bar are never touched.

**Titles** (`title`). Pads read `P1 ` to `P8 ` and the role, the Ext tiles
`E1 ` and `E2 `. The title depends on the kit alone:

- Ext 1 always has its head's role, also single-zone and while loading (0.18:
  no `E1` on a dual-zone tile).
- An input in HAT mode reads `Hi-Hat` whatever location the pedal picks (0.3R:
  the location's role).
- The role is layer A's while A is there (`sname`; before: the layer hit
  last).
- It is cut to `TITLEW` (53 px) whatever the field right of it (before: to
  what the field left).

New codes: SST Stick, CRE Crash, RDE Ride, HHM Hi-Hat, RSH Rim, LTM Lo Tom.
Shorter names, for the prefix: HTM Hi Tom, FTM Fl Tom, RTM Tom.

**The pads' offset.** With the metronome on a pad shows the signed offset alone
(`+6`, `-20`, `+0`), without the count. Kick keeps the count (`3e -4`). The stored
value, the hit stream, SysEx and training keep it too. The widest title, `P2
Cowbell`, leaves 6 px before a two-digit offset and 2 px before `-199`. Before
an offset of 200 ms or more it leaves none, so the two touch; that takes a tempo
under 38 BPM.

**The bottom row** (`pd_asm`). Both tiles have one title line and a bar across
the tile, x + 3..116, 6 rows, filled right up to its outline.

- `Hi-Hat Pedal` has the stock's state in a word at the right: `OPEN`, `HALF` or
  `CLOSED`, what a hi-hat hit plays now. While a lesson wants another state, that
  word blinks inverted in its place.
- On VARIABLE a mark stands at each raw threshold in use (`0x1000045D`,
  `0x1000045E`): 2 px wide, 2 px past the bar above and below, a clear column
  either side inside the bar. They are kept inside the bar and at least 8 px
  apart, which matters before calibration (a threshold can be off the scale)
  and for unusual Position Settings.
- The fill is kept on the state's side of the marks. The word, the fill and the
  marks therefore always agree, also when the reading and the state were
  sampled a moment apart.
- On SWITCH there are no thresholds, so no marks: `OPEN` with an empty bar,
  `CLOSED` with a full one.
- `Kick Pedal` has its hit tempo, or with the metronome on its count and offset.

| Open | Half | Closed | Switch |
|---|---|---|---|
| ![](img/tile-hihat-opn.png) | ![](img/tile-hihat-mid.png) | ![](img/tile-hihat-cls.png) | ![](img/tile-hihat-switch-cls.png) |

**The chick on the hi-hat triggers** (`chick`). When closing the pedal plays the
chick, every hi-hat trigger's tile shows it: pads and Ext inputs in HAT mode, or
with a sample whose role is Hi-Hat (`hatin`). The bar takes its velocity and
fades as usual. The number is the velocity, or on a pad with the metronome on
the offset, inverted when out of time. A pad's own next hit takes over.

- The hook is `0x2BCB6`, after the stock has the chick's velocity. A VARIABLE
  pedal's comes from the velocity stage. A SWITCH pedal's is a fixed 100 (the
  flag `0x10000459`) and never reaches `velhook`.
- It is display only (`CHK`, 8 bytes after the screen snapshot). The pads' own
  tempo state is untouched. A VARIABLE pedal's chick was already one hit in the
  metrics and the stream, as input 16, and still is; a SWITCH pedal's was and
  is in neither.
- Training does not score a chick, as before: no verdict. A VARIABLE pedal's
  adds to `train state`'s count of hits taken.
- The foot splash still shows on no pad.

| Chick | Metronome on |
|---|---|
| ![](img/chick.png) | ![](img/chick-metronome.png) |

**A HAT-mode Ext 2.** Its hits arrive in event slot 9 (the stock's tables
`0x345C7`, `0x345DA`) as a hi-hat location, and 0.3R's `hatpad` took only the
pads' slots, so its tile stayed at 0. It now shows them, and with the
metronome on they count in free play's drift, as a HAT-mode pad's do. A HAT-mode
Ext 1 is left alone: its two zones share slot 8.

Code: 25668 bytes to `0x3F344`, 8 more than 0.18; 3260 bytes left below
`0x40000`.

**Tests:**

- the tempo: the stock's own settings load, timer start, setter, tempo steps
  and beat counter run for real. At power-on with 50, 30, 280, 97 and 120
  saved; switched on later; the other start-up path; saved values out of range
  or none; Ext. Clock RECEIVE; a lesson started and stopped. Against 0.17 and
  0.18 the same tests measure 120 whatever was saved;
- every title of two kits, the same after hits on every input, zone, layer and
  hi-hat location, with the metronome off and on, and while loading;
- the pedal tile pixel by pixel against a model: every reading 0..224, and 6
  threshold pairs x 5 rests x 7 readings x 3 states;
- the chick through the stock's own code for both kinds of pedal: tiles, fade,
  offset, flash, and the stream, metrics, drift, training and sound calls it
  must not change;
- the `chick` scenario.

`test_same.py` against 0.18 shows every picture with a play view tile and the
random play view states differ. In the SysEx session only the version does. The
training session and the training list are the same.

Not checked on the unit: everything above.

### 0.19A

The same firmware as 0.19 in less code. The screens, keys, sound, commands and
replies, events, the hit stream, the log, metrics and stored state are as in
0.19. Only the version (`0x0531`, `V0.19A` on the start-up screen and in the
hello reply) differs.

Code: 23292 bytes to `0x3E9FC`, 2376 fewer than 0.19; 5636 bytes left below
`0x40000` (was 3260). By step, each measured on the build before it:

| Change | Bytes |
|---|---|
| The hooks call their routines directly. 0.19 went through a table of branches at the start of the code. The tests now read the entry points from the build's hook sites (`entries`) | 140 |
| Drawing: `fill`, `xfill`, `frame`, `ptext` and `col` keep most of their arguments, so callers no longer save and reload them; shared routines for a tile's bar (`tbar`), centred text (`pcentre`), an input's settings record (`inrec`) and a tile's title (`pdtile`); small buffers pushed instead of reserved | 1088 |
| SysEx: the command handlers use the low registers, which have 2-byte instructions; `metrics` and `tstate` build their replies from lists of fields (`rfmt`); the 0 / 1 / query commands share one check (`xtog`), as do the argument and page checks and the NAK exits; the event values come from a jump table; one upper-case routine for `@LOCK` and the kit name search | 972 |
| Lessons and the log: one file reader (`trrd`) for the folder and the lessons; the lesson parser addresses its fields from `TR + T_NAME`; `log` packs its two values in a loop | 180 |
| The version text, a letter longer | -4 |

No state field moved: tools and tests read them by address. The redraw
signature (`vsig`) keeps its exact value, because two states that collide in it
skip a redraw, and another hash would skip different ones. `trtick` (the
scorer) and the routines on the hit, metronome and LED interrupt paths are not
rewritten.

How identity was shown:

- The source at 0.19's VER `0x0530` passes `test_same.py` against the 0.19
  build with no difference: 100 pictures, 160 random play view states, the
  SysEx session's 215 messages, the 5-pin queue and the peripheral SRAM, the
  training session and list. Each step did before it was committed.
- At `0x0531` it differs only in `start.png` (the version line) and the
  session's two hello replies (`0.19A`, a byte longer), which shift what follows
  them in the 5-pin out queue and the reply ring.
- 300 random sessions on both builds: commands with good and bad arguments from
  either port, broken framing, hits, random lesson files and `@LOCK` lines. The
  replies, framebuffer, queues, state and stock calls compared after each step;
  no difference. Six of them stop early in the test harness, on both builds.
- Instructions counted in the emulator over the same 5445 calls into the new
  code: every hit, metronome click, LED interrupt and USB flush takes one fewer
  than 0.19, none takes more. A play view redraw takes 0.2 % fewer on average;
  some take up to 387 more, of about 72000. Single SysEx commands take up to 488
  more, most fewer. All of that runs in the main loop.
- The deepest stack seen: 164 bytes, 200 in 0.19.
- `test_forge_patch.py` and `test_spadctl.py` pass. Two builds give the same
  bytes.

Not checked on the unit: everything above.

### 1.0RC

VER `0x0600` (`V1.0RC`). The firmware is 0.19A; the source is new. The one file
of about 11,100 lines became the modules of `firmware/forge/` (**The source**,
above). Unused constants and duplicate names went, state fields and stock
addresses got names, and the comments say what the code does now instead of
when it changed.

The build number leaves `0x0532` to `0x05FF` free for a build between 0.19A and
this one; it still grows, so two builds compare by it. `1.0RC` is as long as
`0.19A`, so no code moved.

How identity was shown: every commit up to the version change builds the two
0.19A files byte for byte. The version change alters 14 bytes in each file: the
name in the hello reply and on the start-up screen, the number in the hello
reply and in the log's `B` message, and two checksums. `test_same.py` against
0.19A therefore reports `start.png`, and the hello reply's bytes in the SysEx
session, the 5-pin out queue and the reply ring; nothing else.

Code: 23292 bytes to `0x3E9FC`, 5636 left below `0x40000`, as 0.19A.

Not checked on the unit: everything above.

### 1.0RC2

VER `0x0601` (`V1.0RC2`). Two key combinations corrected after 0.19A was played
on the unit.

**Up + Right held did nothing but switch the metronome on release**, since
0.3M. The patch waited for the stock's long-hold event (type 4). The stock
never queues one for this pair. Its table of pairs with a hold (`0x100001B6`,
a row per key, 5 for none, unpacked from the image at start-up) is

| First key | Held with |
|---|---|
| Up | Left |
| Down | Right |
| Right | Down |
| Left | Up |

For those the scanner (`0x148BE`..`0x148DC`) starts its timer and queues type 4
after `0x3C` scans. For any other pair it queues type 2 at the press
(`0x148DE`), clears the key its timer runs on, and queues nothing more. The page, the held key
and the loading byte were never asked. The emulator test passed because it
queued the type 4 event itself.

**Left + Down held switched the play view first.** The view switched on the
press (type 2 with Left held), training a second later.

Both combinations are now timed from the scanner's raw key bits (`KEYS`), as
Up + Down and Left + Right are, by one routine (`chord`):

- A press begins when exactly the two keys are down, in any order or in one
  scan, after a pass with at most one key down. So a hold from power-on does nothing, nor what
  is left of three keys.
- Held `LKLONG` (1 s), it acts once: Left + Down enters or leaves training,
  Up + Right opens the metronome page.
- Let go before that, it acts when both keys are up: Left + Down switches the
  play view, Up + Right the metronome.
- A key that lets go and comes back keeps the press; its second starts again. A
  third key cancels it.
- From the press until both keys are up their events are swallowed (`chkey`),
  and the tempo does not repeat on the key let go last (`tempo_rpt`).

As before: after training the play view is on, whatever it was. On a training
screen a short Left + Down and Up + Right do nothing. While a lesson runs
Up + Right switches the metronome on release, however long it was held, and
opens no page. Off home, Up + Right is the page's, and Left then Down still
switches the view. New: Down then Left works as Left then Down on home.

The page stays shut while the stock loads a kit, as Options does (`0x10002AA4`),
and the metronome is then left alone on release. That byte is the kit loader's state (`0x18A0C`):
1 for 2 s after a kit step, then 4, 5, 2 and 3 through the `.KIT` file and its
samples. Every end of a load found in the code, the errors included, writes 0.

State: Up + Right's flags at `TR + 1017` and its time at `TR + 1020`; `VS + 32`
is free.

**Titles of built-in sounds.** Four more patterns of `BROLES`: `Cla` (Claves)
Stick, `CBe` (CBell 1, CBell 2) Cowbell, and `SnR` and `SnS`, tried before `Sn`,
Rim: 14AcSnR1, 14FkSnR1, 14FkSnR2, BrusSnR1, BrshSnR2, 14JzSnR, 14RkSnR,
1980SnR, 1984SnR and ElSnS. No other of the 209 names holds one of the four.
Ext 1's rim on the ten built-in kits therefore reads Rim, no longer Snare.

A card kit whose inputs are all built-in sounds (location 0, the number at
`0x21` of the sound block, layer bytes `ff ff 00 7f`) works as it is:

- The parser (`0x2AD88`) takes a layer only for the byte `0xAA` and clears the
  present byte of the others, so none is left from the kit before.
- The load (`0x19612`) goes through the 34 layers one per queued step, opens no
  file for an absent one (`0x15AFA`) and then marks the kit loaded (3). The
  loader's byte (`0x10002AA4`) is 0 before the first step.
- With no layer to count the kit bar is full for those few steps, and the load
  fields show no file. There is no division by zero.
- `N/A` needs a card input, so none appears. Ext 1 is drawn with two zones,
  since input 9 has a sound name.
- HAT mode goes by the mode byte and the pedal, not by where the sound lives:
  P8 and Ext 2 play inputs 12, 13, 14 for open, mid, closed, and the chick shows
  on both.

The stock's parser reads the sound's number from the byte at `0x21` alone: it
adds the byte at `0x20` shifted right by 8, which is always 0. The 209 sounds
fit in one byte.

Code: 23532 bytes to `0x3EAEC`, 240 more than 1.0RC (16 for the patterns);
5396 left below `0x40000`.

Tests: the stock's scanner and dispatcher run for real. Both pairs, three key
orders, five ways of letting go, 200, 980, 1020 and 3000 ms, the view and the
metronome on and off; the kit lock; a hold from power-on, a bounce, a third
key, other pages, the training screens and a run, a kit loading; the metronome
page opened by the stock's own code and left for home by Up + Left held twice.
The built-in kit: a `.KIT` file made in the test, through the stock's parser,
load steps and hat branch, over a kit whose layers were all there.

Against 1.0RC, the version apart: the same replies, events and hits, the same
160 random play view states, training session and lesson list. In the
peripheral SRAM only Up + Right's ready flag (`0x2000106D`) is new.

Not checked on the unit: everything above.

### 1.0RC3

VER `0x0602` (`V1.0RC3`). Towards full control over USB: what the unit offers
on its own screens, what of it SysEx reaches, and what it should not.

**What the unit offers.** "Yes" is available before 1.0RC3.

| On the unit | SysEx | Stock routine |
|---|---|---|
| Kit select, next, previous | yes, `10`..`13` | `0x1A784` |
| Input select, layer select | not needed: every command names its input | home cursor only |
| Location CARD / INT | field 14 (1.0RC4) | to INT `0x18232` (stores the byte, tells the engine); to CARD `0x18190` (needs a card, sends the loaded layers, `0x2A0F6`) |
| Sample, built-in | new, field 13 | `0x1541C` / `0x154FC` |
| Sample, card | not offered (1.0RC4) | the same handlers browse the card and load |
| Tune, sensitivity, pan, reverb, level, note, mode, mute group | yes, fields 1..8 | the table at `0x19454` |
| Velocity ranges | yes, fields 9..12 | `0x17263` / `0x17317`, `0x170B9` / `0x171B3` |
| Save Kit, built-in | not offered, see below | `0x2B2C2` |
| Save Kit, card | not offered, see below | `0x2B2C2`, `0x22650`, file request `0x24942` |
| Copy Kit | not offered: its file writes (operations 9, 10) are not traced | `0x225C2` |
| Save Global Settings | yes, `44 01` | `0x2F854` |
| Options: Footswitch | yes, globals 6..8 | page 3, `0x16BD8` |
| Options: Hi-hat Position | yes, globals 9, 10 | page 4, `0x168D6` |
| Options: Metronome | yes, globals 1..5 and `20`..`23` | page 2, `0x1678A` |
| Options: MIDI | yes, globals 11..15 | page 5, `0x163D6` |
| Options: Other (pad curve, auto-shutdown) | yes, globals 16, 17 | page 6, `0x16004` |
| Options: load samples and kits via USB (storage mode) | command `45` (1.0RC4) | page 7, `0x1608E`, left by `0x1603A` |
| Memory card: reread, kit order | happens on its own when a card goes in | `0x26ED6`, `0x1E66E` |
| Trigger calibration | the unit has none; sensitivity, S+ and the pad curve are all there is | |
| Restore To Default (Left + Right at power-on) | not advisable: erases every saved kit | `0xDB6E`, `0x28F74`, `0x2873C`, `0x2FA32` |
| Software update (Up + Left at power-on) | not advisable: the bootloader's, by hand only | bootloader |
| Factory test mode | not advisable: writes the SPI flash | `0x2F712` |

**Why a built-in kit is not saved over SysEx.** `0x2B2C2` is the stock's Save
Kit. For kit n from 1 to 10 it erases the 4 KB sector at `(n - 1) x 0x1000` of the SPI flash
chip (`0xEC96`) and writes the kit there, `0xA74` bytes and a sum byte (`0xEFCC`, a
byte at a time). Then it does the same to the sector at `0xA000`: the sensitivity table
of all ten built-in kits, 170 bytes from `0x10002AF8` and a sum byte, with this
kit's row taken from the trigger table. So a save touches more than its own
kit. What follows from the code:

- Nothing is read back. "has been saved" appears whether the chip took the data
  or not.
- Start-up checks both sums. A bad sum at `0xA000` gives all ten kits their
  default sensitivities (`0x28640`, `0x2869E`), so a power cut between that erase and
  the last byte costs the sensitivities of every built-in kit. A cut during
  the first half spoils one kit.
- The unit keeps all ten kits and their sensitivities in memory, and an edit
  changes that copy. Going to another kit and back keeps it; switching off loses
  it. Saving one kit therefore also saves every other built-in kit's
  sensitivities as they stand, edited or not.
- A save is two sector erases; ten kits saved in a row erase `0xA000` ten
  times and each kit's sector once. How many erases the chip stands is not in
  the code, nor which chip it is. Ten are far below what SPI flash is normally
  rated for; a command that could be called in a loop is another matter.
- The main loop waits through both erases.

`44 00` therefore still answers "not supported", and the kit is saved on the
unit, with its own question on the screen:

1. On the home screen or in the play view hold Down + Right for over 1 s: the
   SAVE menu. It does not open while a kit loads.
2. Up / Down to SAVE KIT, then Right. The cursor is where it was last time.
3. "Would you like to save the current kit?": Up / Down to Yes, then Right
   once. This cursor too keeps its place.
4. "Kit ... has been saved". Hold Up + Left for over 1 s twice: Options, then home.

A card kit goes through the same routine, which builds the `.KIT` file in
memory (`0x2A544`) and hands it to the file system (`0x22650`, operation 10).
What the file system writes to the card, and what a cut leaves, was not traced.

**USB storage mode** (`0x1608E`). It stops the metronome and the sample
streams, goes to built-in kit 1, masks interrupts 2 (the pad scan) and `0x16`,
drops the USB connection (`0xDEF4`), sets `0x1000010D` and comes back as a
drive (`0xF976`, `0xF9F0`). Then it stays in its own loop (`0x16172`): the USB
work, its screen, the card, the key scanner and the auto-shutdown, until
`0x1000010D` is 0. Meanwhile there is no USB MIDI, 5-pin MIDI In is not read, and no
pad plays. Only Up + Left held leaves it (`0x1603A`: MIDI again, the card read
again, home). No exit was found for a host that ejects the drive or goes away.
So a host that switched the unit into this mode could not switch it back.
1.0RC4 adds the command and other ways out.

**A pad's built-in sound: field 13.** `41 location 13 hi lo` sets the number
the home screen shows, 1 to 200. It writes the number one above into the
input's record and calls the stock's Left handler (`0x1541C`) once, through the
same path as the other fields: input put back after, timer 1 held off, the
screen command taken back while the play view is on. The handler stores the
number and tells the sound engine (`0x292D0`, then `0x29428` and its message 9:
the input's voice and the sound's two index bytes). So any number takes one
step; stepping there would send up to 199 messages. Left is used because Right
wraps at 200.

- A card input is refused with "not supported" before anything is written: its
  handlers would open the card. The card paths are not called.
- 0 and above 200: out of range. Off the home page or while a kit loads: busy.
- Of the 209 sound records the last nine are names of hi-hat sets, which the
  home screen does not offer either.
- On the five hi-hat inputs the stock turns numbers 199 and 200 (CBell 2, Mute)
  into hi-hat sets when it loads the kit (`0x289BC`, the table at `0x35A54`), but
  sends them as they are after an edit. So those two can sound different after
  a kit change. That is the stock's, by its own keys too.

`40` reports the number as two more bytes at the end. A host from before reads
the reply by position and does not look past the card byte; `spadctl.py`
decoded it that way from the start, and `spadweb.py` uses it.

**HAT mode without taking it from another pad.** The stock's own mode field
allows one HAT pad: setting a second puts the first back to MONO. A `.KIT` file
may hold two (pad 8 and Ext 2 in ours), and a load accepts them: `0x1904C` takes
the first input in HAT mode as the hi-hats' trigger channel (`0x10000454`) and
gives it their sensitivity; the other works by its mode byte. Until 1.0RC2 `set pad N
mode HAT` went through the stock's Right handler and undid the other pad, so
such a kit could not be written over SysEx. Now HAT is entered by the Left handler
from one above, which tells the engine and touches no other pad, and after every
change of mode `0x1904C` runs, as on a load. An input that cannot be HAT
(Ext 1's rim, Kick, the hi-hats) is refused with "busy", as before.

**Sensitivities that are shared.** The unit keeps one per input but plays one per
trigger channel. Ext 1's head and rim are one channel, and a load applies the rim's
last. Open, mid and closed hi-hat and the first HAT pad are one; pedal and splash
are one. Setting Ext 1's head alone therefore reads back right and is gone after
the next load. `restore` refuses a file with different values for one channel and
stores the value under the input the load takes.

**The sensitivity byte in `.KIT` files.** The stock reads and writes it raw
(`0x2B1A4`, `0x2AC20`) and shows (raw - 12) / 2, 14 to 28 for 1 to 8 (`0x11590`,
steps of 2 in `0x17A64` / `0x17D92`). `kits/kitfile.py` and
[kit-format.md](kit-format.md) say `0x0E` + level. By the code a kit built with
level 8 shows 5, and 4 and 5 both show 3. Nothing was changed there in this
build. Settled since: see 1.0RC4 below.

**A whole kit as a file.** `spadctl.py backup FILE` and `restore FILE`
(`firmware/spadkit.py`) read and write the 17 locations with every field: see
[testing.md](testing.md#a-kit-as-a-file). Restore writes only what differs,
reads every field back and names what is not as asked. It never saves.

Code: 23724 bytes to `0x3EBAC`, 192 more than 1.0RC2; 5204 left below
`0x40000`.

Tests: field 13 on all 17 inputs with the numbers 1, 2, 127, 128, 129, 199 and
200, the stock handlers running for real up to the sound engine's send, and the
message compared with the one the stock's Right key sends; the refusals with
nothing changed. Backup, dry run, restore, restore of the backup byte for byte,
a unit that does not keep a value, the kit
loaded again after a restore, two HAT inputs, and the scenario `sample`.

Against 1.0RC2, the version apart: the get pad reply is two bytes longer, and setting
HAT leaves another HAT pad alone.

Not checked on the unit: everything above.

**Mode names in the host tool.** The unit's modes are 0 MONO, 1 POLY: the stock
prints them so (strings at `0x332B4`), and 0.5 above has them right. `spadctl.py`
had the two the wrong way round since 0.6, in `get pad` and in
`set pad N mode poly`, which set MONO. Corrected; numbers were always passed
through unchanged.

### 1.0RC4

VER `0x0603` (`V1.0RC4`). The SD card through the unit: USB storage mode
started over SysEx, with ways out that need no key. And a pad's location, INT
or CARD.

**USB storage mode, command `45`.** From USB only; on the 5-pin In it answers
"not supported", as there is no disk to see there.

| Data | Reply | |
|---|---|---|
| `s s` (seconds as u14, 30 to 1800) | `token token s s` | a token for that many seconds; nothing starts |
| `s s t t` | `0 0 s s` | confirmed: starts once the reply has gone out (0.3 s; given up after 2 s) |
| none | one byte | how the last stay ended: 0 none since power-on, 1 ejected, 2 idle, 3 time up, 4 time up and still busy, 5 the keys |

A token holds for 10 s and one try; a wrong one uses it up ("not found"). Both
steps need the home screen or play view, no kit loading and training off (else
"busy") and a card with kits (else "not found"). `udpoll` then calls the stock
page's own entry (`0x1608E`), which returns when the mode has ended. What the
mode stops, and that the unit comes back on kit 1, is the stock's (1.0RC3).

Mode entered this way ends when the first of these is true (`udleave`, called
from the storage loop's own key scan every 10 ms; it calls the stock's exit
`0x1603A`):

1. The computer ejected the disk (START STOP UNIT with stop) at least 0.5 s
   ago and has not written since. The unit answers that command with an error,
   as the stock does; it is taken all the same.
2. No read or write for 60 s, and none under way. Polling (TEST UNIT READY) does
   not count. Linux writes held data back after 30 to 35 s, so an idle minute
   means there is none.
3. The time is up, no command is under way, and none has been for 3 s.
4. 60 s past the time, whatever goes on. So 31 minutes is the longest stay.

Up + Left held works as ever. Storage mode opened on the unit, from its
Options, has no time and ends by the keys only, as the stock has it.

The time runs on `0x100000D8`, half milliseconds counted by the timer 0
interrupt and never taken back. The main loop's clock (`0x1000602C`,
`0x10006030`) stands still in the storage loop, which has its own clock step
(`0x152F4`): an Up + Left injected with a time, the way out 1.0RC3 thought
of, would never have been let go. The exit calls the stock's routine
instead of pressing its keys. Were an interrupt late during a card write, the
clock would run slow and the unit would stay longer, not shorter.

**Can leaving damage the file system?** From the code:

- Mass storage runs wholly in the USB interrupt. A write is taken 512 bytes at
  a time, each given to the card and waited for (`0xC89D`, until `0xC634` says
  the card is ready) before more is taken, and the status goes out last. The
  exit runs in the main loop, which an interrupt of this kind never leaves half
  done. So no sector is cut, and every write the computer was told is done is
  on the card.
- The unit cannot know what the computer still holds back. Leaving with a
  file half copied, or a FAT not written yet, leaves what pulling the card
  leaves. That happened once with the stock's mode (see the history: copy cut off,
  FAT repaired). Ways 3 and 4 can do it to a computer that ignores the time.
- The result of a card write is thrown away (`0xFE56`): the computer is told it
  worked. Only reading back shows a write that failed. This is the stock's.

So the computer's side does the rest: `spadctl.py drive`
([testing.md](testing.md#the-card-over-usb)) asks for a time the copy fits in,
refuses one that does not, syncs every 128 KB, stops 30 s early, mounts again to
compare, unmounts and ejects.

**A pad's location: field 14.** `41 location 0E 0` is INT, `1` is CARD, through the
stock's Left and Right handlers (`0x18232`, `0x18190`). To INT stores the byte and
sends the built-in sound. To CARD stores it and tells the sound engine which
layers to play (`0x2A0F6`, `0x29580`); it reads nothing from the card, so it
can only bring back what the kit load left in memory. Hence: "not supported"
in a built-in kit, "not found" when neither layer of the input is present and
loaded (`+0x1D` and `+0x1E` of its record, the two `0x29580` asks for). The stock's
key allows both, and the engine is then given no layer. `40` reports the location since 0.6.
`restore` now applies a file's `card`.

**Left out: a card sample by name.** The stock has no routine that takes a
name. Its keys step to the next or previous file of the folder list it has open
(`0x1F31E`, `0x1F61C`, the entry at `0x10005DEC + 0x21C`) and load it in the
background (`0x10000370`). The code does not settle whether that list is still
the right folder when no one has browsed, nor what happens to sample memory
when one sample replaces another ("SOUND TOO LARGE"). The way round it is a `.KIT`
file: build it, copy it over with `drive put`, select the kit.

**Left out: Copy Kit.** It does not have Save Kit's problem: the target is always a
card kit or a new one (`USER_nnn`), written as a file (`0x24942`, operations
9 and 10), and no flash sector is erased. But what the file system writes, and
what it does when a write fails, is not traced. On the unit:

1. Hold Down + Right for over 1 s: the SAVE menu. Up / Down to COPY KIT, then Right.
2. The page has four rows: the kit to copy, the kit to copy to (card kits or
   NEW), Confirm, Exit. Up / Down moves, Left / Right changes a kit.
3. Right on Confirm copies: "Kit ... has been copied to ...".
4. Hold Up + Left for over 1 s until the home screen is back.

**Sensitivity in `.KIT` files, value by value.** The stock copies the byte as it
is, shows (raw - 12) / 2 rounded down (`0x11590`), and the trigger scan takes
peak x raw / 16, at most 255, into the velocity table (`0x28092`, `0x2837A`,
`0x28422`).

| Level in `kitfile.py` | Byte written | The unit should show | Gain (raw / 16) | The stock's own byte for that level | Its gain |
|---|---|---|---|---|---|
| 1 | 15 `0x0F` | 1 | 0.94 | 14 `0x0E` | 0.88 |
| 2 | 16 `0x10` | 2 | 1.00 | 16 `0x10` | 1.00 |
| 3 | 17 `0x11` | 2 | 1.06 | 18 `0x12` | 1.13 |
| 4 | 18 `0x12` | 3 | 1.13 | 20 `0x14` | 1.25 |
| 5 | 19 `0x13` | 3 | 1.19 | 22 `0x16` | 1.38 |
| 6 | 20 `0x14` | 4 | 1.25 | 24 `0x18` | 1.50 |
| 7 | 21 `0x15` | 4 | 1.31 | 26 `0x1A` | 1.63 |
| 8 | 22 `0x16` | 5 | 1.38 | 28 `0x1C` | 1.75 |

The measurement against this is the history's row of Dec 19, "Set one kit's
sensitivities on the unit, saved it, and compared the file with ours": 1 to 8
saved as `0x0F` to `0x16`. [kit-format.md](kit-format.md) has a third reading, `0x0E` shown as
1, which fits the code. They cannot all be right.

**Settled on the unit on 2027-01-02:** a card kit's kick with the byte 22 reads
SENS 5. The code was read right and the measurement of Dec 19 was not. Since
1.0RC8 `kitfile.py` writes 12 + 2 x level, 14 to 28; the left half of the table
is what it wrote before.

**A question about the layer mark.** `lyset` (`hits.py`) sets the mark "layer B
played alone" and skips a layer whose byte `+0x1E` is not 0, taking it for
"failed to load", as `0x2B518` tests it. But the loader writes 1 there when a
sample is complete (`0x197C0`, `0x1A270`) and 0 when it failed (`0x199C8`,
`0x19B60`), and `0x29580` asks for 1. If so, no loaded card sample ever gets the
mark, and the hit stream always says layer A. Not changed; a hit
above a kit's split with `stream on` settles it.

Code: 24408 bytes to `0x3EE58`, 684 more than 1.0RC3; 4520 left below
`0x40000`.

Tests: the stock's page entry, loop, key scanner, dispatcher and exit run for
real in the emulator; the USB device, the card and the sound engine are stubs,
and command blocks come in between two passes of the loop. Each way out, with
its time; a write after an eject; a single command longer than the idle time; a
transfer that never ends; the clock running over; Up + Left by the real keys;
storage mode opened on the unit; every refusal. `test_spaddrive.py` runs the
host tool against a made-up unit, computer and card.

Against 1.0RC3, the version apart, nothing the unit drew or answered before
has changed.

Only the unit can show: that the stock's entry works when called from the home
screen and not from its Options page; that the USB device comes back as a disk and
then as MIDI without the cable being pulled; that timer 0 runs at full rate
during card writes; that a computer's eject reaches the unit (and which command
it sends); the speed; and that the kit and card come back as after the keys.
The first try: `drive on 60 --go` with nothing to copy, hands off. The unit has to be back
60 s later.

### 1.0RC5

VER `0x0604` (`V1.0RC5`). Lesson scoring and graduation, for players starting
out or with limited fine motor control. Nothing else changes.

**Doubles to 120 ms.** `DBL_MS` was 60, and many bounces land later than that,
so they were scored as more hits on the same note. The rule is as in 0.16: a
hit within min(`DBL_MS`, a third of the step) of the last scored hit on its
role is taken and not scored. The third is the limit for any step under 360 ms:

| Step | 1.0RC4 | 1.0RC5 |
|---|---|---|
| 8ths at 40, 60, 80 BPM (750, 500, 375 ms) | 60 | 120 |
| 16ths at 60 BPM (250 ms) | 60 | 83 |
| 16ths at 120 BPM (125 ms) | 41 | 41 |
| 16ths at 200 BPM (75 ms) | 25 | 25 |

It holds in every kind of run, wait for me included, as before.

**One scored hit a note.** Until now every hit near a note counted for it, and
the bar's on-time count was only cut to the notes expected (`trbar`). So two
hits on the 1 and none on the 4 read `4/4`. Now the first scored hit (on time,
early or late) takes its role's step; a later one on the same role and step
goes to `t9t_wrong`: counted wrong, `X` in free play, not in the drift. A hit
early enough to be out of the window still takes the note, so the right
stroke after it is the extra one. Wait for me does not use this.

How: `T_TAKEN`, a byte a role, holds the step its last scored hit took (`0x80` |
the step's low 7 bits, 0 for none). One step is enough, not a bit for each:
a role's hits are read in time order, so the steps they are nearest to never
go back. (A tempo set lower by hand in the middle of a beat can move a hit back
a step until the next click; then a repeat may pass as on time.) Seven bits are
enough because the marks last one bar, and a bar has at most 36 steps (9
beats of 16ths, `NOTES`); a file's `GRID` stops at 32. The run itself can pass
255 steps.

- **The bar's click.** `trtick` calls `trbar` before it reads the hits, and
  `trbar` clears the marks with the bar's counts. A lesson of one bar, or a
  pattern that repeats, so takes its steps again. An early hit for the next 1
  waits in the ring for that click (0.12A) and takes the new bar's step. For
  the lesson's first bar no click clears: a 1 played early, in the count-in,
  takes that bar's 1.
- **Starting.** Every start goes through `trgo`, which clears them: another
  lesson, the same one again, from the keys or SysEx.
- **The memory.** No new RAM. `T_TAKEN` is `T_CNT` (`TR + 170`, 12 bytes), the
  parser's count of cells per role. Only `trload` uses that, and it runs before
  a run: from the lesson list, which a run has left, or from `train start`,
  which starts over through `trgo`. `train list` reads the card only with
  training off. The three word writes at an address not a multiple of 4 are
  the ones `trload` has made there since 0.9.

**Graduation in GENTLE: 8 bars.** A step there takes `GRAD_UP_G` = 8 passing bars
in a row, as does `GOAL` at the goal. EASY, NORMAL and TIGHT keep 4. Still 2 BPM
up, never down. The window is read at each bar's end: changed in the middle of a
run, the count goes on, and 4 or more in a row step at the next passing bar in the
new window. Nothing shows the count against a total: the screens show the
last bar's score, `train state` and the web page's `bar` event give the plain
count (`pass_streak`, now 0 to 7 in GENTLE).

**Host.** `scenarios/graduation.txt` plays up to 12 bars (8 before), so that it
also reaches a step in GENTLE.

Code: 24460 bytes to `0x3EE8C`, 52 more than 1.0RC4; 4468 left below `0x40000`.

Tests: doubles at 119, 120 and 121 ms on long steps, and at the third of a step
and half a ms past it on short ones; a second hit on the same step later than
that, after an on-time, an early and a late one; two hits on one note and one
missed; kick and snare, the hi-hat's zones; the `X`; notes up to 190 ms early over
the bar line, in lessons of 1 and 2 bars; a bar of 36 steps, a bar of 32 with all
12 roles, a run of 372 steps; starting again; wait for me; 4 and 8 bars, a
missed bar in between, `GOAL` and `PASS`, the window changed in a run. Older tests
that changed with the rules: three of graduation in GENTLE (8 bars), three
of the 0.16 doubles (a later hit on the same note is wrong, not late; 60 ms now
83), and 16ths played against quarters (0.17: `1/4` with 3 early and 10 wrong,
`4/4` before).

`test_same.py` against 1.0RC4: `start.png` (the version), the version reply in the
SysEx session and its copies in the 5-pin out queue and the reply buffers,
and one byte of the training state: the parser's count of snare cells, which
`trgo` now clears. A build of the same code numbered `0x0603` differs in that
byte only. Two builds give the same bytes.

Not checked on the unit: everything above.

### 1.0RC6

VER `0x0605` (`V1.0RC6`). A quick press of the hi-hat pedal plays the chick and
nothing after it.

The stock counts the calls since the chick (`+0xC` of the pedal's state). When
the pedal comes back up (raw above `0xAA`) before a limit, its routine reports a
second hit with `0x1000045B` set, and the input handler plays input 16, the
splash. That sound is an open hi-hat in the stock kits, so a short tap sounded
open. It went out over MIDI too, with the splash's note.

Both routines that do this, `0x2724C` (VARIABLE) and `0x27894` (SWITCH), skip it with
a `bhs` once the limit has passed (`0x277F8`, `0x2792C`). `NOSPLASH` in
`forge/hooks.py` makes each a `b`. The press itself, the pedal's position and the
sound of the hi-hat pads are as before. The splash input keeps its settings in
the kits, and SysEx `hit` still plays it.

Code: none added.

Tests: both routines run for real: a tap, two taps and a held press, and the tap
again with the stock's bytes, which gives the splash.

Not checked on the unit.

### 1.0RC8

VER `0x0607` (`V1.0RC8`). Five fixes, and a screen that sends only what changed.
No build was called 1.0RC7.

**The clock.** `now` was put together from the stock's seconds (`0x10006030`) and
ticks (`0x1000602C`). `0x15208` sets the ticks to 0 once they pass 2000 and drops
what was over, so the time lost some ms about once a second, and a hit or a
click just before and after it was timed wrong. `now` returns `0x100000D8` now, a
count of the same timer interrupt that nothing sets back after start-up. Every
user of it works with differences or phases, so its wrap, after 24.8 days, is
harmless.

This count also goes on during a stay in USB storage mode, where the old one
stood still. So after a stay a key injected over SysEx is let go in time, and the
metronome's grid and the times a result is shown see the time that has gone
by. The 16-bit times (the pads' fade, a hit's age, the tempo keys' repeat) can
still be off once after a stay of a multiple of 32.8 s, as after any pause
that long; the worst is a fade or a number that stays a moment.

**Training starts on the home page or the play view only.** Left + Down held on
a stock page (Options, the metronome, a pad's settings) started training unseen
behind that page, which then lost its keys. It does nothing there now, and
`train start` gives busy. Training can be left from any page, by the keys or
`train stop`, and a stock page opened in training gets its keys.

**No lesson is read while a kit loads.** Lessons and kit files are read into the
same buffer, so reading one spoiled the other. While a kit loads, `train start`,
and `train list` with training off, give busy; Left + Down opens the list once
the kit is in, if still held; Right on the list shows `KIT LOADING`.

**A `train start` that fails** does not leave training on. The lesson is read
first, and training goes on only when it is good. With a run on:

- no such lesson, or one the list already marks as bad: refused, and the run goes on;
- a lesson that turns out bad or cannot be read: the run ends, as Left + Down
  ends it. The new lesson is read over the old one, and there is no room to keep both.

On the lesson list opened by the keys the list stays, with the error. `train
state` has the reason in each case.

**Kit files.** `kits/kitfile.py` writes sensitivity 1..8 as the bytes 14..28 the unit
uses, and reads any byte as the unit shows it ([kit-format.md](kit-format.md)).
This is in the host's tool, not in the firmware.

**The screen.** The view and the training screens were drawn into the framebuffer
in external memory, and each redraw sent all 15 strips. They are drawn
at `0x20002800` (`DB`) now, in internal memory. `dbshow` compares that with the
framebuffer, copies the words that differ and marks their strips, and the
stock's push sends those.

That is right only while the LCD shows what the framebuffer holds, so all strips
are sent when that is not known:

- Between two redraws `DB` holds the picture last shown. `vdraw` compares the
  framebuffer with it at each look (`dbsame`, in place of the sum over the
  framebuffer that was part of the signature). Any difference means that something
  else drew there, a pop-up, a stage of the home screen, a clear: the picture is
  drawn again and all of it sent.
- Back from a stock page all of it is sent, whatever the framebuffer holds
  (`V_REDRAW` 2).

`fbclear`, before a stock page opens, still marks no strip: the page's first draw
clears and sends the whole screen itself, and marking them would show a white
screen for a moment. The start-up screen's last line uses the same font routines,
so the screen so far is copied to `DB` first (`dbload`) and back after. A screen
dump reads the framebuffer, as before. The kit's name is part of the signature
now; before, a new name under the same number was not drawn until something
else changed.

Nothing in the stock image, its start-up code or its tables reaches
`0x20002800`..`0x20003610`.

In the emulator, per redraw (not times on the unit):

| | 1.0RC6 | 1.0RC8 |
|---|---|---|
| Play view, hits and fades: strips sent | 15 | 1.5 |
| instructions | 114924 | 112883 |
| framebuffer accesses | 13033 | 1805 |
| Training run, a redraw a beat: strips sent | 15 | 0.5 |
| instructions | 113721 | 111566 |
| framebuffer accesses | 12762 | 1803 |

A look that finds nothing new: 5781 instructions (5729 before) and 900 framebuffer
accesses, as before.

Code: 24668 bytes to `0x3EF5C`, 208 more than 1.0RC6; 4260 left below `0x40000`.

Tests: hits just before and after a rollover through the real `0x15208`, a long
run's intervals, the 32-bit wrap, a stay in storage mode; Left + Down held on
stock pages, `train start` there, leaving from there; lessons asked for in each
phase of a kit load; each way a `train start` fails; the kit file levels against
the stock's own SENS field. For the screen the emulator now keeps what the LCD
shows, the strips sent and nothing else: three random sessions of 400 steps (hits,
fades, kits, loading, every training screen, stock pages, pop-ups, the view off
and on) compare framebuffer and LCD with a full redraw after each step. They
fail when the full send after a page or after foreign drawing is taken out. 1203
pictures of such sessions are the same as 1.0RC6 draws from the same state. Older checks
that expected 15 strips now ask that the picture was drawn again and that the
LCD shows the framebuffer.

`test_same.py` against 1.0RC6: `start.png` (the version), and in the SysEx session
the version reply, with its copies in the 5-pin out queue and the reply buffers,
and what follows its `train start` without a card: `train state` and `state` say
training is off (1.0RC6: on), and the training state has no saved metronome and
tempo, since training was never entered. The other 99 pictures and animations, 160
random play views, the training session and its 31 screens are the same.

Not checked on the unit: everything above. Still open from before: the hit stream
has shown layer A for every hit, which a pad with two card layers, hit hard
above its split with `stream on`, would confirm or refute.

### Velocity

`0x2B9B4(event, raw)` turns a raw hit into the 0..127 velocity. It is called
at `0x2BAC4`, `0x2BCB0`, `0x2BFA0` and `0x2C168` inside the pad event handler
`0x2B9DA`; each call is hooked (`velhook`), which returns the value unchanged
and stores it for the pad in `*(0x100009A8) + 0x20C` when that is 0..7, and
for the trigger inputs 8..16 by group (0.3K). Pads
1..8 take the `0x2C168` path (index = event byte 0); the others set 12..16.

### Sample names

Taken from where the firmware's own pad screen gets them (`0x1119A`, the line
that shows `090-Splash` or a card sample's name):

- `*kit` (kit = `*(0x100001E0)`) + `0x12` + 14 x input: the input's settings.
  Byte `+0x0D` is 0 for a built-in sample, whose number is the halfword at
  `+0`; the screen shows number + 1, a dash, and the name the record at
  `0x35088 + 12 x number` points to (209 records; 89 is `Splash`).
- Otherwise the name is the zero-terminated string at `*(kit + 4) + 0x6C +
  0x88 x input + 0x44 x layer + 4`, copied with `strcpy` (`0x2FE04`). The
  view uses layer A (layer 0).

Both paths are read off the disassembly; what a card kit's string holds
(display name or file name) is whatever the stock screen shows, not checked
on the unit. A built-in number past the table, or a null pointer, draws no
name. The names are part of the redraw signature, so a kit that finishes
loading after its number changed is redrawn.

### Kit and sensitivity

Kit: `*(0x100001E0)`; `+0x7EC4` is the kit number minus 1 (a byte), `+0x7EC3`
is set for a card kit, whose name is at `+0x7EC6`; a built-in kit's name is
at `*(*kit + 4)`. That is how the home screen gets them (`0x10EF8`..`0x11006`).
Sensitivity: bytes `0x10002BA2 + pad`, 12 + 2 x level, so 14..28 for 1..8.

### Power-on

The view state (`0x1000FE80`) starts with the magic `VIEW`. When it does not
match (power-on: SRAM holds garbage), the first hook to run writes the magic,
zeroes the rest and sets the view to pending (2). The first staged home-screen
push (`vstage`) turns pending into on, so the start-up banner stays readable.
A key that arrives while it is pending goes through to the page as usual
(since 0.3G it no longer cancels the default: only Left then Down switches).

### Tests

`firmware/test_forge_patch.py` runs the new code in the unicorn emulator, with
stubs for the firmware's own card read, scan, insert, USB tick, USB write,
velocity routine, LCD push and screen command. It covers the log encoding,
the busy flag, ring overflow, the rebuild hook, the ORDER.TXT
capture, the sort with good and bad files, and the play view: the power-on
default, toggling and swallowing, the latch over a gesture, velocity capture,
the drawn grid (lines, bars, right-aligned names), the strips, the pedal tile and its sampling, the fade, the layer a hit plays, redraw only on change, the
loading cells, the level offset (messages sent, clamping, re-sending after a
load, kit levels untouched), and the framebuffer left alone while the view is
off. The sound engine's send routine `0x2918E` is stubbed and records the
messages. With a second argument it
renders the view with sample data to a PNG. `firmware/render_docs.py` imports
the suite (it must pass) and renders the pictures in
the README to `docs/img/`. `firmware/test_same.py OLD NEW` checks that two
builds draw and answer the same (see **Code space** under 0.9).
