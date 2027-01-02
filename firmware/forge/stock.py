"""Addresses and constants of the stock firmware, v1.1.00 (the ARM app; docs/firmware.md has how they were found).

Routines are named without the Thumb bit. STOCK_CALLS lists every routine the patch may `bl` to: the build refuses a call to
any other address.
"""
BASE = 0xA000             # where the app is linked, above the bootloader
CODE = 0x38F00            # zero padding in the app from here to 0x40000: the patch's code goes there

# ---- the main loop, timers, screens and the LCD ---------------------------------------------------------------------
IRQOFF, IRQON = 0x2DE6A, 0x2DE54
TIMER1 = 2                # the NVIC number of timer 1, whose interrupt runs the trigger scan and the hits
IRQTICK = 0x100000D4      # timer ticks (0.5 ms) not yet taken by 0x15208
FREETICK = 0x100000D8     # the same ticks counted up and never taken, in the USB storage loop too: our clock, now(). Only the start-up
                          # code sets it to 0, before the main loop
TICK = 0x1000602C         # 0x15208: timer ticks, set to 0 past 2000 (one SECS step, about 1 s), so the ticks past it are lost
SECS = 0x10006030         # counts up each time that counter wraps
SCRMGR = 0x1435A          # screen manager, called once per main-loop pass at 0xDDDE. It only pushes when it has work
SCRREQ = 0x14576          # screen command (0, 0, 0): staged full redraw of the home screen
SCRQ = 0x10002354 + 0x208 # the screen command queue's write index (QUEUE adds; SCRMGR draws command n with page n's routine
                          # whatever page is shown)
QUEUE = 0x10934           # queue a screen command (page, a, b)
PUSH = 0x10A7E            # sends the dirty bands of the framebuffer to the LCD
FB = 0xA0000000           # the framebuffer: 240x120, 15 bands of 240 bytes, bit 0 = top row of the band
FB_SIZE = 15 * 240
DIRTY = 0x10000188        # dirty band mask, bit n = band n
CLRBANDS = 0x108DC        # (first band, end band) cleared
TEXT = 0x10D0A            # draw a string (x, right edge, y, string); alignment at FONTST + 5
FONTST = 0x1000233C       # text state: +0 font, +1 advance (8 px in every font), +4 inverted, +5 alignment 0 left / 1 centre / 2 right
FONTSET = 0x10B82         # the font of FONTST + 0 into the text state
PAGEST = 0x100029C4       # the page state: its handler table (+0x20 Right click, +0x24 Left click, +0x30 Up, +0x34 Down) and the
                          # metronome page's values
PAGE = PAGEST + 1         # current page, 0 = home
MPAGE = 2                 # the metronome page's number (METROPAGE sets it; screen command 2 draws it)

# ---- keys -----------------------------------------------------------------------------------------------------------
KEYSCAN = 0x149A0         # the key scanner: reads the raw key byte through *KEYPTR (one byte, bit k = key k down) into KEYS
KEYSITE = 0x14F2E         # its one call, in 0x14F1E (main loop 0xDDC2, USB storage 0x16186, factory test 0x2F78C)
KEYPTR = 0x100027D0
KEYS = 0x100027D4         # the scanner's raw state, bit k = key k down
HELD = 0x100001A4         # key held first, NOKEY = none (key scanner 0x14856 / 0x14912)
K_UP, K_DOWN, K_RIGHT, K_LEFT, NOKEY = 0, 1, 2, 3, 5
LEFTDOWN, UPRIGHT = 1 << K_LEFT | 1 << K_DOWN, 1 << K_UP | 1 << K_RIGHT   # two combinations as KEYS has them
SHUTSET = 0x15EFA         # applies the auto-shutdown time from SHUT
KEYNEXT = SHUTSET         # the key dispatcher 0x14D40 calls it right after it dequeues an event (r4 = event): our hook
HOMELR = 0x157C0          # installs the home page's Right / Left click handlers for the cursor field
FIELD = 0x100001E8        # the home page's cursor field: 0 the kit (Left/Right switch kits), 4 the sample, others none

# ---- the card and the kit list --------------------------------------------------------------------------------------
READ = 0x1E8B0            # card file read (cluster, offset, buffer, length, total): refuses a length larger than the total
BUSY_RC = 10              # its result while the card layer is busy (0x248F2 lets a read through only with the drive state byte
                          # 0x100070FD at 2; 0x22738 refuses with the file system state byte 0x100070E9 at 2, 3, 6, 8)
OPENKITS = 0x1EE58        # opens the KITS folder and scans it
SKIP_TO = 0x22D1C         # in the scan's loop: past an entry that is no kit
INSERT = 0x227D6          # inserts a kit in the sorted list
DIRCTX = 0x10005DEC       # the card's directories; + KITLIST a pointer to the card kits' list, 0 without one
KITLIST = 0x218
LIST_N, LIST_HEAD, LIST_RECS = 0x108, 0x10E, 0x158   # in the list: how many (halfword), the first one's slot (halfword), the
                          # records, 44 bytes a slot
REC_NAME, REC_NEXT = 0x0D, 0x2A   # in a record: the file name (12), the next one's slot (halfword, 0xFFFF at the end)
CARDIN = 0x10005D88       # card kits available (the kit handlers test it before moving into them)
BUF = 0xA00D1300          # kit scratch: every kit file is read into it, so nothing may stay there

# ---- kits and their settings ----------------------------------------------------------------------------------------
KITP = 0x100001E0         # pointer to the current kit (0 before one is there): +0 a pointer to its settings, +4 to its samples
KIT_LOAD = 8              # in it: the load flag, 2 while it loads, 3 loaded
KIT_CARD, KIT_NUM = 0x7EC3, 0x7EC4   # 1 a card kit; its number (0-based, card kits from 10); then a card kit's name
LAYERS, LAYER_REC, LAYER_B = 0x6C, 0x88, 0x44   # in its samples: a record per input, LAYER_REC bytes, of layer A and (+ LAYER_B) B
LAYER_ON, LAYER_BAD = 0x1D, 0x1E     # in a layer: it has a sample; a byte 0x2B518 wants 0 for the layer to play, though the loader
                          # writes 1 there on a complete load and 0x29580 wants 1 (open question: docs/firmware.md, 1.0RC4)
KITNAMES = 0x34688        # the built-in kits' names: + 256 x n + 4 a pointer
KREQ = 0x100001FF         # the kit request state machine 0x1A7B6: state, mode (2 by number), number
KITREQ = 0x1A784          # the select-by-number request (r0 = kit number): refuses unless home, no load, no request pending
KITNEXT = 0x1580E         # next kit (the home page's Right click handler)
KITPREV = 0x15672         # previous kit (Left)
KITSEL = 0x15968          # select a kit by number (from the kit request state machine)
KITLINE = 0x10EBE         # the home screen's kit line: 'NN:' at x 0, the name, and for a card kit an inverted 'C' right-aligned at 0xEF
MAXKIT = 0x62             # Right stops at kit number 99 (0x158C0)
NIN = 17                  # inputs: 8 pads, Ext 1 A / B, Ext 2, Kick, the hi-hat's 5 (the loader runs 0..16)
LOOPMODE, CLKMODE, HATMODE = 2, 5, 6   # an input's mode byte (its settings record + 0x0A): 0 MONO, 1 POLY, 2 LOOP, 3 STOP, 4 TMP,
                          # 5 CLK (the pad switches the metronome, 0x2C0E2), 6 HAT (the pedal picks what it plays)
INTNAMES = 0x35088        # built-in samples: 12-byte records, +0 = name pointer (as 0x1129A shows them)
NINT = 209                # records in that table
LDDONE = 0x10000350       # chunks of the current sample file read (0x1A5D2 shows LDDONE * 100 / LDTOTAL)
LDTOTAL = 0x10000354      # chunks in that file (0x20E12..0x211E0)
LDSTATE = 0x10000370      # card sample stream state, 4 = reading chunks
LDBUSY = 0x10002AA4       # the kit loader's state (0x18A0C, once a main-loop pass): 0 idle, 1 waiting 2 s after a kit step, then the
                          # .KIT file and its samples; every end of a load, errors too, writes 0. While it is set the MIDI note
                          # path 0x1C5E4 plays nothing, nor do we, and the Options entry 0x16CCE refuses, and so do we

# ---- sensitivity ----------------------------------------------------------------------------------------------------
SENS = 0x10002BA2         # the current kit's sensitivity per input, raw as in SENSTAB
SENSTAB = 0xA0008CF0      # trigger parameters, 8 bytes per channel; +1 the sensitivity, raw 12 + 2 x level (14..28)
INPUT_CH = 0x345ED        # input -> its channel in that table
SMAX = 28                 # level 8
# The trigger scan's reads of SENSTAB + 8 x channel + 1: literal pool word -> the `add.w Rd, Rn, Rm, lsl #3` that use it. The
# build points each word at SARR - 1 and makes each shift lsl #0, so the scan reads SARR[channel]. Left alone: 0x2889C
# (shared with writes and the pad monitor) and 0x2B4A4 (0x2B388, the save path copying the table into the kits)
SCANLIT = {0x27388: (0x2701A, 0x271BE), 0x28064: (0x27E64, 0x27E98, 0x27ED6, 0x27F1E, 0x27F86, 0x27FBA, 0x27FF4),
           0x28478: (0x28090, 0x280CA, 0x2810A, 0x282F4, 0x28376, 0x2841E, 0x28464)}
SENSDRAW = 0x11590        # the home screen's SENS field: 'SENS: 0n' at x 0, y 0x58, from the table ((raw - 12) / 2)
SENSTEXT = 0x11644        # its bl TEXT

# ---- hits and pads --------------------------------------------------------------------------------------------------
VEL = 0x2B9B4             # pad hit velocity (event, raw) -> 0..127
PADP = 0x100009A8         # pointer to the pad state
PAD_NOW = 0x20C           # in it: the input being handled (hits, edits, loads), then the layer
EVSLOT = 0x10000460       # hit events, 32 bytes per input slot (0x283A4); a pad's hit arrives in its own slot
INHAND = 0x1000044C       # *: the input handler of the page shown (0x2B9DA on the home page), (event) from timer 1
SPLASH = 0x1000045B       # 0x2BC0A: an event with byte 0 = 0x0F plays input 16 (and clears this) when it is set, else 15
PLAY = 0x2B518            # the per-layer play (input, velocity), with PADP + PAD_NOW = the input (as 0x2C404 calls it). It only checks the
                          # layers' files and lights LEDs: the sound of a MIDI note in is NOTEQ, below
SNDOFF = 0x29370          # all sound off (CC 120 to the sound engine, metronome stop): a STOP pad, a kit load
SNDOFF_LIT = 0x335D8      # the address its second instruction loads into r4

# ---- the hi-hat pedal -----------------------------------------------------------------------------------------------
PEDAL_RECS = 0x10000600   # the trigger channels' records, 48 bytes each
PEDAL = PEDAL_RECS + 48 * 17 + 0x1D   # the pedal channel's record (0x283A4 reads its state at +0x1C), +0x1D = last raw reading
PSTATE = PEDAL - 1        # +0x1C: the pedal state, 0 open, 1 mid, 2 closed (0x2724C; what 0x283A4 gives a hat hit)
HHCH = 0x10000454         # the hi-hat inputs' (12..14) trigger channel, 10 = their own
HATCH = 0x34674           # input -> its channel when it is the HAT pad, 10 = it cannot be
HATFIND = 0x1904C         # HHCH from the first input in HAT mode, whose channel takes the hi-hats' sensitivity (a kit load)
HHSET = 0x10000455        # Position Settings (0..127): +0 OPEN from (default 100), +1 CLOSE up to (default 20), never above OPEN
HHOPEN, HHCLOSE = HHSET, HHSET + 1
HHTHR = 0x1000045D        # the raw thresholds 0x2724C derives from them: +0 open above, +1 closed below
HHCAL = 0x27410           # in 0x2724C, the first instruction after it writes the raw thresholds, before it compares

# ---- the metronome --------------------------------------------------------------------------------------------------
METRO = 0x1000E378        # metronome switch, 1 = on (the metronome page's SWITCH: field, 0x1212C)
TEMPO = PAGEST + 0x5C     # its tempo, halfword, TMIN..TMAX BPM
TMIN, TMAX = 30, 280
TEMPODN = 0x165AC         # tempo -1: clamps at 30, applies it ([*0x10000A4C + 0x10](tempo)), queues a field redraw
TEMPOUP = 0x165E0         # tempo +1, up to 280
TSIG = PAGEST + 0x69      # the time signature: beats 1..9, then the note 2, 4, 8, 16
MTEMPOFN = 0x10000A4C     # *(this) + 0x14: the time signature's setter (beats, note)
METROSTART = 0x166A0      # the metronome page's SWITCH field, one way: off -> queue the start (MSEND(3, ...))
METROSTOP = 0x15E1C       # the other way: on -> queue the stop (MSEND(8, ...)); the engine's answer sets METRO
METROPAGE = 0x1678A       # Options -> Metronome: the entry of the metronome page
MSEND = 0x2D50A           # metronome command (cmd, a, b, c): 0 sound b, 1 time signature (a/b), 3 start, 8 stop
MTINIT = 0x2C58A          # the metronome's timer started (timer, BPM, counter, callback)
MCLICK = 0x2C758          # the sequencer callback: sends the click note (0x91) to the synth
MOUTB = [0x2C796, 0x2C7D4, 0x2C830, 0x2C868, 0x2C8A8, 0x2C8FE]   # its sends on a beat: ldr r3, [r3]; blx r3
MOUTS = [0x2C808, 0x2C8D4]                                       # and its sends of a click between the beats
MSTATE = 0x1000E70C       # metronome state (+3: no accent, +4: skip the first click, +6: beats in the bar)
MSEQ = 0x10000A44         # metronome counters (+0 clicks since the beat, +1 beats since the bar's first, +2 clicks between two
                          # beats, +4: sequencer ticks per click)
MSOUNDP = 0x1000E37C      # pointer to the metronome sound byte (0 VOICE .. 5 BEEP)
# Its page (Options -> Metronome) has six items on one screen, the cursor at MMCUR (0..5, the one before at +1), Up / Down
# (PAGEST + 0x30 / + 0x34) moving it with a wrap. Its screen command 2 draws the page whole (kind 0, MMFULL0: the title, then
# a row per item, 12 px font at y 40, 56, 72, 88, 104, the value at x 160 inverted under the cursor) or redraws two rows (kind
# 1, MMCUR0: the cursor's and the one before)
MMCUR = 0x100001EC
MMSET = 0x166BC           # install the cursor item's Left / Right (PAGEST + 0x24 / + 0x20)
MMENTRY = 0x167B8         # the entry's bl QUEUE (2, 0, 0), after its handlers are in
MMFULLS, MMFULL0 = 0x129EA, 0x1289E   # the bl of the whole page, and the routine
MMCURS, MMCUR0 = 0x129F6, 0x128EA     # the bl of the cursor rows, and the routine
MMFIELDS = [0x120FA, 0x1217C, 0x121D8, 0x12280, 0x1237C, 0x123C2, 0x1241C]   # its rows (TIME-SIG in three parts)
MMTITLE = 0x3341D         # 'METRONOME'

# ---- the pad LEDs ---------------------------------------------------------------------------------------------------
LEDBUF = 0x100001D4       # the pad backlight levels, one byte per pad (0x150BC / 0x15130 write them)
LEDSCAN = 0x14FEA         # the LED and key scan, from the timer 0 interrupt (0xE592): pad p lights on P2.p for the first
                          # LEDBUF[p] of every 8 ticks (0..8: 9 levels, 4 ms PWM period), keys read once per period
LEDSTEP = 0x100029A8      # its tick in the period, 0..7 on entry (0: a period starts)
LEDSET = 0x150BC          # (LED, level, others): every LED to `others`, then that one to `level`; a hit calls (pad, 8, 1)
LEDMAP = 0x363AE          # pad -> its LED, as 0x1C5DC lights the pad a MIDI note played
USBLED = 0x2F06E          # the factory test loop's LED animation step (called at 0x2F798 on every pass of 0x2F768)

# ---- MIDI and USB ---------------------------------------------------------------------------------------------------
PKTICK = 0x2DA96          # the main loop's USB step, before which the log is flushed
EPWRITE = 0xF2F4          # USB endpoint write (endpoint, bytes, length)
BUSY = 0x10000B38         # the endpoint's last transfer is still under way
USBPARSE = 0x1CD2A        # the USB MIDI byte parser (struct, ring, write index, read index) -> read index
USBSITE = 0x2D98A         # its one call (in 0x2D970, from the main loop: 0xDDD2 -> 0x2D992)
DINPARSE = 0x1C3BC        # the 5-pin MIDI In parser (0x10005C44): runs until the UART ring's read index meets the write index
DINSITE = 0x1C800         # its one call (in 0x1C7E4, from the main loop at 0xDDCA)
DINRING = 0x100002C4      # pointer to the UART0 ring record: +0x14 write index (the UART interrupt 0xF0FA), +0x18 read
                          # index, +0x1C the 2048-byte buffer
DINOUT = 0x10005844       # the 5-pin MIDI Out queue (1024 bytes) the main loop (0x1C7E4) drains into the UART
DINOW, DINOR = 0x10005CB8, 0x10005CBC   # its write and read index
RXCH, TXCH = 0x10005C46, 0x10005C47     # MIDI receive channel 0..15, 16 ALL; send channel 0..15
MIDICH = 0x1CA62          # -> the MIDI channel (0x10005C44 + 3)
MIDIFN = 0x100002D0       # (*this)(status & 0xF0, voice, velocity): NOTEQ, set at start-up from the table 0x335D8 (0x1C250). The
NOTEQ = 0x1AF2C           # MIDI note handler 0x1C5E4 calls it for each input whose note matches: the 3 bytes into the sound engine's
                          # queue (0x1000020C)

# ---- USB storage (Options, USB: the card as the computer's disk) ----------------------------------------------------
MSIN = 0x1608E            # the page's entry and its loop (to 0x1619A): the kit becomes kit 1, MIDI and the sound engine's interrupts stop,
                          # the USB device comes back as a disk; returns once USBDISK is 0
MSOUT = 0x1603A           # its exit (the page's Up + Left): MIDI again, the card read afresh, home
USBDISK = 0x1000010D      # 1 while the USB device is the disk
USBPAGE = 7               # the page's number
MSCSTAGE = 0x1000012C     # the bulk transport's stage, 0 waiting for a command
MSCB = 0x10002260         # the command block wrapper last taken: + 15 the SCSI command, + 19 START STOP UNIT's flags
CBW = 0x102EE             # takes it from the endpoint buffer; its one call, at CBWSITE, is in the USB interrupt
CBWSITE = 0x104BA

# ---- the sound engine -----------------------------------------------------------------------------------------------
ENGSEND = 0x2918E         # (6, buf, len): F4, the bytes, F7 to the sound engine
PANTAB = 0x3462B          # the engine's pan per kit pan -4..4: 00 10 20 30 40 50 60 70 7F
VOICETAB = 0x34663        # the engine's voice number per input (17)
# The stock turns a kit's pan (byte +3 of an input's 14-byte record, signed -4..4) into the engine's pan in three places, each
# `ldrsb.w r0, [rX, #3]`, then `adds r0, #4` and a byte of PANTAB: the single-input send after a pan edit (0x291FA: F4 [0x20,
# voice, 2, pan] F7), the kit's parameter block (0x2895C, from the kit load and edit paths 0x28AC8 / 0x2A380) and a hi-hat
# block with no caller in the image (0x2A29C). hooks.PANSITES has the three loads

# ---- the Options pages ----------------------------------------------------------------------------------------------
FSSET = 0x16996           # (slot): installs the footswitch action of slot 0..2 (FSW + 8 x slot)
FSW = 0x1000DB18          # footswitch 1, 2, simultaneous: a byte each 8 apart (0 STOP ALL, 1 NEXT KIT, 2 PREV KIT, 3 TEMPO, 4 CLICK)
SHUT = 0x10002BF8         # auto-shutdown: 0 OFF, 1 15 MIN, 2 60 MIN (the strings the Options page draws)
GSAVE = 0x2F854           # Save Global Settings: the 20-byte record at 0x1000F9AC to the external SPI flash (SSP0) at 0xB000

STOCK_CALLS = frozenset((
    READ, OPENKITS, INSERT, PKTICK, IRQOFF, IRQON, EPWRITE, VEL, PUSH, SCRREQ, SCRMGR, TEXT, TEMPOUP, TEMPODN, METROSTART,
    METROSTOP, METROPAGE, SENSDRAW, HOMELR, KITNEXT, KITPREV, KITSEL, KITLINE, KITREQ, LEDSCAN, USBLED, USBPARSE, DINPARSE,
    MSEND, SHUTSET, FSSET, GSAVE, ENGSEND, PLAY, LEDSET, KEYSCAN, MTINIT, MIDICH, QUEUE, MMSET, MMFULL0, MMCUR0, FONTSET,
    CLRBANDS, MSIN, MSOUT, CBW, *MMFIELDS))
