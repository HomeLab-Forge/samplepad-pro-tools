"""The SysEx protocol: command bytes, status codes, event fields and the settings they reach. spadctl.py is the host side.

Commands come in as F0 7D 43 cmd data.. F7 (7D the non-commercial ID, 43 'C' for a command: never 53, so the unit's own log
and replies, which start F0 7D 53, are never taken as commands if a host loops them back), from USB and from the 5-pin MIDI
In. Replies, events and hits go out log-framed: F0 7D 53 seq tag .. F7 with the tags 'r', 'e', 'h'.
"""
import struct
from .lessondata import NOTEVALS
from .state import S_DROP, S_NOACC, S_NOPULSE, S_NOTES, S_WIN, TR, VC, XBAND
from .stock import (FSW, HHCLOSE, HHOPEN, MSOUNDP, RXCH, SHUT, TEMPO, TSIG, TXCH)
from .tuning import VCURVES, WINS

PROTO = 1                 # protocol version in the hello reply
QUERY = 0x7F              # an on / off command's argument that only asks
EVMIN = 4                 # reply ring packets that must stay free for an event
HQMIN = 32                # and for a hit message (replies keep the rest)
XRING = (XBAND + 2) * 171 // 512 + EVMIN    # packets a screen band needs, with room kept for an event

ST_OK, ST_UNKNOWN, ST_LEN, ST_RANGE, ST_BUSY, ST_NOTFOUND, ST_UNSUP = 0, 1, 2, 3, 4, 5, 6
ST_BAD = 7                # the lesson file was rejected (train state has the error and its line)
ST_ITEM = 0x7F            # one item of a list; the reply that ends it has ST_OK

C_HELLO, C_STATE, C_KITS = 0x01, 0x02, 0x03
C_KIT, C_KITNAME, C_KITNEXT, C_KITPREV, C_LOCK = 0x10, 0x11, 0x12, 0x13, 0x14
C_METRO, C_TEMPO, C_TSTEP, C_MPAGE, C_TRANSPORT = 0x20, 0x21, 0x22, 0x23, 0x24
C_BOOST, C_GRID, C_MIRROR = 0x30, 0x31, 0x32
C_GETPAD, C_SETPAD, C_GETGLOB, C_SETGLOB, C_SAVE, C_DRIVE = 0x40, 0x41, 0x42, 0x43, 0x44, 0x45
C_METRICS, C_MRESET, C_STREAM, C_EVENTS = 0x50, 0x51, 0x52, 0x53
C_TLIST, C_TSTART, C_TSTOP, C_TSTATE = 0x60, 0x61, 0x62, 0x63
C_KEYS, C_HIT, C_SCREEN = 0x70, 0x71, 0x72
# command -> its handler in sysex_commands, in the order mxexec's table has them
HANDLERS = [
    (C_HELLO, 'x_hello'), (C_STATE, 'x_state'), (C_KITS, 'x_kits'), (C_KIT, 'x_kit'), (C_KITNAME, 'x_kitname'),
    (C_KITNEXT, 'x_kitstep'), (C_KITPREV, 'x_kitstep'), (C_LOCK, 'x_lock'), (C_METRO, 'x_metro'), (C_TEMPO, 'x_tempo'),
    (C_TSTEP, 'x_tstep'), (C_MPAGE, 'x_mpage'), (C_TRANSPORT, 'x_transport'), (C_BOOST, 'x_boost'), (C_GRID, 'x_grid'),
    (C_MIRROR, 'x_mirror'), (C_GETPAD, 'x_getpad'), (C_SETPAD, 'x_setpad'), (C_GETGLOB, 'x_getglob'),
    (C_SETGLOB, 'x_setglob'), (C_SAVE, 'x_save'), (C_DRIVE, 'x_drive'),
    (C_METRICS, 'x_metrics'), (C_MRESET, 'x_mreset'), (C_STREAM, 'x_stream'),
    (C_EVENTS, 'x_events'), (C_TLIST, 'x_tlist'), (C_TSTART, 'x_tstart'), (C_TSTOP, 'x_tstop'), (C_TSTATE, 'x_tstate'),
    (C_KEYS, 'x_keys'), (C_HIT, 'x_hit'), (C_SCREEN, 'x_screen')]

# event fields 1.., in the order of evval's cases ev_1..
EVFIELDS = ['kit', 'lock', 'boost', 'grid', 'metro', 'tempo', 'ext_clock', 'pedal_mode', 'mirror', 'train', 'keys']

# An input's settings, fields 1..8, through the stock home screen's own edit handlers: (name, Left handler, Right handler, offset in
# the input's 14-byte record at **KITP + 0x12 + 14 x input, signed, min, max); sensitivity (offset 0xFF) lives in the trigger table
PADF = [('tune', 0x180BA, 0x18126, 4, 1, -4, 4), ('sens', 0x17A64, 0x17D92, 0xFF, 0, 1, 8),
        ('level', 0x177EE, 0x17856, 2, 0, 0, 10), ('pan', 0x1798E, 0x179FA, 3, 1, -4, 4),
        ('reverb', 0x178BE, 0x17926, 6, 0, 0, 10), ('note', 0x17726, 0x1778A, 7, 0, 0, 127),
        ('mode', 0x17406, 0x17512, 0x0A, 0, 0, 6), ('mgroup', 0x16D16, 0x16F02, 0x0C, 0, 0, 16)]
MODEF = 7
SAMPLEF, NSAMPLE = 13, 200   # field 13: a built-in sound's number, 1.. as the home screen counts it; its handlers wrap past 200
SAMPLE = (0x1541C, 0x154FC)   # its Left / Right handlers, which tell the sound engine (0x292D0, 0x29428). A card input's open the card
LOCF = 14                 # field 14: where the input's sound comes from, 0 built-in, 1 the card (the record's + 0x0D)
LOCATION = (0x18232, 0x18190)   # its Left / Right handlers: INT sends the built-in sound, CARD the layers the kit load left in memory
VELF = ['vel_a_min', 'vel_a_max', 'vel_b_min', 'vel_b_max']   # fields 9..12: *(kit + 4) + 0x26 + 4 x input, card samples only
PADTAB_BIN = b'PADT' + b''.join(struct.pack('<IIBbbB', left | 1, right | 1, o, lo, hi, signed)
                                for _, left, right, o, signed, lo, hi in PADF + [('sample', *SAMPLE, 0, 0, 0, 0), ('location', *LOCATION, 0x0D, 0, 0, 1)])

# The global settings, 1.. (the Options pages, then ours): (name, kind, apply, min, max, address). kind 0 a byte at the address, 1 a
# byte at kit + the offset (*KITP + 0x7000 + ...), 2 the byte the pointer at the address points at, 3 the tempo halfword. apply:
# 0 none, 1 sound (MSEND 0), 2 time signature (setter + MSEND 1), 3 auto-shutdown (SHUTSET), 4 footswitch (FSSET slot),
# 5 OPEN (not below CLOSE), 6 CLOSE (not above OPEN), 7 the note (2, 4, 8, 16; + MSEND 1)
GLOB = [('metro_sound', 2, 1, 0, 5, MSOUNDP), ('tempo', 3, 0, 0, 0, TEMPO), ('metro_level', 1, 0, 0, 10, 0x7ED3),
        ('tsig_beats', 0, 2, 1, 9, TSIG), ('tsig_note', 0, 7, 2, 16, TSIG + 1),
        ('footswitch1', 0, 4, 0, 4, FSW), ('footswitch2', 0, 4, 0, 4, FSW + 8), ('simultaneous', 0, 4, 0, 4, FSW + 16),
        ('hh_open', 0, 5, 0, 127, HHOPEN), ('hh_close', 0, 6, 0, 127, HHCLOSE),
        ('rx_channel', 0, 0, 0, 16, RXCH), ('tx_channel', 0, 0, 0, 15, TXCH),
        ('rx_program', 1, 0, 0, 1, 0x7ED7), ('tx_program', 1, 0, 0, 1, 0x7ED8), ('ext_clock', 1, 0, 0, 2, 0x7ED9),
        ('pad_curve', 1, 0, 0, 7, 0x7ED6), ('auto_shutdown', 0, 3, 0, 2, SHUT),
        ('window', 0, 0, 0, len(WINS) - 1, TR + S_WIN), ('pulse', 0, 0, 0, 1, TR + S_NOPULSE),   # pulse and accent: 0 on, 1 off
        ('accent', 0, 0, 0, 1, TR + S_NOACC), ('dropout', 0, 0, 0, 1, TR + S_DROP),
        ('notes', 0, 0, 0, len(NOTEVALS) - 1, TR + S_NOTES), ('vcurve', 0, 0, 0, len(VCURVES) - 1, TR + VC)]
NGLOB = len(GLOB)
GLOBTAB_BIN = b'GLBT' + b''.join(struct.pack('<BBBBI', k, a, lo, hi, ad) for _, k, a, lo, hi, ad in GLOB)

# The debug log's messages: F0 7D 53 seq tag, two 21-bit values, F7 (usblog.log; spadlog.py prints them)
TAG_BOOT = ord('B')       # version.VER, messages dropped
TAG_SCAN, TAG_SCANNED = ord('P'), ord('S')   # before and after the stock's kit scan: how far ORDER.TXT got, kits in the list
TAG_REBUILD = ord('R')    # the kit list rebuilt: kits, its head
TAG_CARD = ord('C')       # ORDER.TXT seen in the folder: first cluster, size
TAG_ORDER = ord('E')      # ORDER.TXT read: the result, main-loop passes the card layer was busy
TAG_STARTKIT = ord('@')   # its @LOCK line: 1 found / 2 name not in the list, kit number + 1
TAG_STARTED = ord('#')    # the start-up kit: 1 selected and locked / 0 gave up / 2 the kit changed during its load, kit number + 1
TAG_LOCK = ord('k')       # locked, kit number
TAG_MIRROR = ord('m')     # on, source: 0 the hotkey, 1 SysEx
TAG_TRAIN = ord('t')      # event, value
