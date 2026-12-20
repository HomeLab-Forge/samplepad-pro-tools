# Firmware notes and the 0.2E patch

These notes cover the official v1.1.00 update
(`alesis_samplepadpro_firmware1.1.00.zip` from Alesis). Addresses are in the
ARM app's own address space. Nothing here is official, and the patch is
experimental.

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
| `0x38E52`..`0x40000` | Zero padding, free for new code (0.2E uses `0x38F00`..`0x3950C`) |
| `0x10000000`..`0x1000FE20` | Main SRAM: data, then the stack, which starts at `0x1000FE20` and grows down |
| `0x1000FE20`..`0x10010000` | Unused by the firmware; 0.2E keeps its log and state here |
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
every pass. USB storage mode runs its own loop (`0x2F768`), so code called
from the main loop never runs during a card transfer.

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
| `B` | first pass of the main loop | version (`0x0205`) | events dropped so far |
| `C` | ORDER.TXT seen in a scan | first cluster | size |
| `P` | sort step starting | status | card kits |
| `S` | sort step done | status | card kits |
| `R` | the card kit list started a rebuild | 1 | head entry |
| `D` | list dump follows | card kits | head entry |
| `E` | ORDER.TXT read accepted or given up | read result (0 = ok, 10 = card busy) | passes spent waiting for the card |
| `G` | ORDER.TXT read first refused | drive state | file system state |
| `K` | a kit file read by the firmware | read result | drive state << 8 \| file system state |
| `N` | one card kit, in list order | index | name |

Status: `0x30` captured, `0x31` record found, `0x32` read failed, `0x33`
read, `0x34` list checked, `0x39` sorted, `0` nothing captured.

A dump follows the first pass, every rebuild and every sort. Events queue in a
96-packet ring, so they are kept from before USB is up. When the ring is full,
new events are dropped and counted. The first batch is lost if the host has
not set up the USB connection yet.

Capture and decode on Linux:

```
amidi -l
amidi -p hw:3,0,0 -d | python3 -u firmware/spadlog.py | tee log.txt
```

### Tests

`firmware/test_forge_patch.py` runs the new code in the unicorn emulator, with
stubs for the firmware's own card read, scan, insert, USB tick and USB write.
It covers the log encoding, the busy flag, ring overflow, the dump, the
rebuild hook, the ORDER.TXT capture, and the sort with good and bad files.
