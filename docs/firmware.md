# Firmware notes and the 0.2A patch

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
| `0x38E52`..`0x40000` | Zero padding, free for new code (0.2A uses `0x38F00`..`0x39474`) |
| `0x10000000`..`0x1000FE20` | Main SRAM: data, then the stack, which starts at `0x1000FE20` and grows down |
| `0x1000FE20`..`0x10010000` | Unused by the firmware; 0.2A keeps its log and state here |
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

## What 0.2A changes

Five hook sites, each checked against the official bytes before patching:

| Site | Original | Now |
|---|---|---|
| `0x22CF6` | type test in the scan | `capture`: remembers where `KITS/ORDER.TXT` is |
| `0x1F038`, `0x21662` | `bl 0x1EE58` | `post`: scan, then sort list 2 by ORDER.TXT |
| `0x22C54` | `bl 0x227D6` | `inshook`: insert, and log when list 2 starts a rebuild |
| `0xDDCE` | `bl 0x2DA96` | `flush`: stock tick, then send queued log packets |

The start-up text reads `LDSP V1.1.00 FORGE0.2A`.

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

0.2A still only sorts card kits among themselves, and the main loop may
rebuild the list after the sort. The log is there to show when that happens.

### Debug log

Events go out as SysEx on the unit's USB MIDI port:

```
F0 7D 53 seq tag a2 a1 a0 b2 b1 b0 F7        a, b: 16-bit values, 7 bits per byte
F0 7D 53 seq 4E idx c0 c1 c2 c3 c4 c5 c6 c7 F7   a kit name ('N')
```

`7D` is the non-commercial manufacturer ID. `seq` counts 1..127 and wraps.

| Tag | Meaning | a | b |
|---|---|---|---|
| `B` | first pass of the main loop | version (`0x0201`) | events dropped so far |
| `C` | ORDER.TXT seen in a scan | first cluster | size |
| `P` | sort step starting | status | card kits |
| `S` | sort step done | status | card kits |
| `R` | the card kit list started a rebuild | 1 | head entry |
| `D` | list dump follows | card kits | head entry |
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
