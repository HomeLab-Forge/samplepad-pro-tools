"""Where the stock firmware is changed: each site, what must be there, and the routine of ours that takes its place."""
from .stock import (
    BASE, CBW, CBWSITE, DINPARSE, DINSITE, HHCAL, INSERT, KEYNEXT, KEYSCAN, KEYSITE, KITNEXT, KITPREV, KITSEL, LEDSCAN, LEDSET, MCLICK,
    MIDICH, MMCUR0, MMCURS, MMENTRY, MMFULL0, MMFULLS, MOUTB, MOUTS, MTINIT, OPENKITS, PKTICK, PUSH, QUEUE, SCANLIT, SCRMGR,
    SENSTAB, SENSTEXT, SNDOFF, TEXT, USBLED, USBPARSE, USBSITE, VEL)
from .asm import bl, bw, target, thumb
from .state import SARR

SCANNER_TEST = bytes.fromhex('032d10da')     # cmp r5, #3; bge: the kit scan's test of a folder entry's type

HOOKS = [  # site, the routine its bl calls (None: SCANNER_TEST is there), our entry
    (0x22CF6, None, 'capture'),
    (0x1F038, OPENKITS, 'post'),
    (0x21662, OPENKITS, 'post'),
    (0x22C54, INSERT, 'inshook'),
    (0xDDCE, PKTICK, 'flush'),
    (0x14D54, KEYNEXT, 'evlog'),
    (0x2BAC4, VEL, 'vel'),           # pad hit velocity, external trigger branch
    (0x2BCB0, VEL, 'vel'),
    (0x2BFA0, VEL, 'vel'),
    (0x2C168, VEL, 'vel'),           # pads 1..8 (index = event byte 0)
    (0x14516, PUSH, 'vdraw'),        # screen manager: end-of-tick push
    (0xDDDE, SCRMGR, 'vloop'),       # main loop: the screen manager, then the view every EVERY passes
    (0x143D4, PUSH, 'vstage'),       # staged home-screen redraw push
    (0x142B2, TEXT, 'banner'),       # start-up screen: the version line
    (SENSTEXT, TEXT, 'senstext'),    # home screen SENS field: the boosted level while the boost is on
    (0x1A860, KITNEXT, 'kgnext'),    # the kit request state machine (0x1A7B6): next, previous, by number; blocked while locked
    (0x1A866, KITPREV, 'kgprev'),
    (0x1A870, KITSEL, 'kgsel'),
    (0x191EC, KITNEXT, 'kgnext'),    # a page's Right / Left handlers that change the kit after 0x1859E
    (0x191F8, KITPREV, 'kgprev'),
    (0x10F90, TEXT, 'lctext'),       # home kit line, card kit: 'C' -> 'LC' while locked
    (0x11006, TEXT, 'lbtext'),       # home kit line, built-in kit (the name): then an inverted 'L' at the right while locked
    (0xE592, LEDSCAN, 'ledisr'),     # timer 0 interrupt: our pad levels into LEDBUF, then the stock LED and key scan
    (0x2F798, USBLED, 'ledusb'),     # factory test loop: the LEDs go back to the stock (its animation) at once
    (USBSITE, USBPARSE, 'usbrx'),    # USB MIDI bytes to the SysEx command parser, then the stock parser
    (DINSITE, DINPARSE, 'dinrx'),    # 5-pin MIDI In: the stock parser, then the bytes it took to the SysEx parser
    (KEYSITE, KEYSCAN, 'keyscan'),   # the key scanner reads the raw key byte OR the injected keys
    (CBWSITE, CBW, 'mscbw'),         # a mass storage command has come in (USB interrupt)
    (MMENTRY, QUEUE, 'mmenter'),     # the metronome page's entry, its draw request: our Up / Down first
    (MMFULLS, MMFULL0, 'mmfull'),    # the page's full draw: ours while the cursor is on our items
    (MMCURS, MMCUR0, 'mmcur'),       # the page's cursor redraw
    (0xDD76, MTINIT, 'mtinit'),      # start-up: the metronome's timer, at the saved tempo
    (0x2F706, MTINIT, 'mtinit'),     # and in the other start-up path (0x2F61E)
    (0x2BCB6, MIDICH, 'chick'),      # the pedal chick, its velocity known, about to be played
]
JUMPS = [  # site, original bytes, our entry: the routine's first instructions become a b.w
    (MCLICK, bytes.fromhex('2de9f041'), 'mclick'),   # push.w {r4-r8, lr}
    (HHCAL, bytes.fromhex('91f800c0'), 'hhcal'),     # ldrb.w ip, [r1]
    (LEDSET, bytes.fromhex('70b50b46'), 'ledtap'),   # push {r4-r6, lr}; mov r3, r1
    (SNDOFF, bytes.fromhex('10b57b4c'), 'ledsoff'),  # push {r4, lr}; ldr r4, [pc, #0x1ec]
]
# 1.0RC6, no foot splash: the two pedal routines (VARIABLE 0x2724C, one of the SWITCH ones 0x27894) report a second hit,
# the splash, when the pedal comes up within a time limit after the chick. Their branch past it (bhs) is now always taken.
NOSPLASH = [(0x277F8, 0x2780E), (0x2792C, 0x2793A)]
CLICK_SEND = bytes.fromhex('1b689847')       # ldr r3, [r3]; blx r3: at each of MOUTB and MOUTS
CLICKS = [(site, 'moutb') for site in MOUTB] + [(site, 'mouts') for site in MOUTS]
PANSITES = [(0x2922C, 'pan0'), (0x28A8E, 'pan6'), (0x2A346, 'pan5')]   # the stock's pan loads: ldrsb.w r0, [r0 / r6 / r5, #3]

SITES = [(site, entry) for site, _, entry in HOOKS + JUMPS] + PANSITES + CLICKS
LABELS = {entry: 'velhook' if entry == 'vel' else entry for _, entry in SITES}   # an entry's label in the source

def _decode(app, a):
    return next(thumb().disasm(bytes(app[a - BASE:a - BASE + 4]), a))

def _put(app, site, want, code, mnemonic, to):
    s = site - BASE
    assert bytes(app[s:s + 4]) == want, (hex(site), app[s:s + 4].hex())
    app[s:s + 4] = code
    i = _decode(app, site)
    assert i.mnemonic == mnemonic and target(i) == to

def apply(app, entry):
    """Every site of the application image changed; entry: name -> address."""
    for site, orig, ent in HOOKS:
        _put(app, site, SCANNER_TEST if orig is None else bl(site, orig), bl(site, entry[ent]), 'bl', entry[ent])
    for site, orig, ent in JUMPS:
        _put(app, site, orig, bw(site, entry[ent]), 'b.w', entry[ent])
    for site, to in NOSPLASH:
        i, s = _decode(app, site), site - BASE
        assert i.mnemonic == 'bhs' and target(i) == to and i.size == 2, hex(site)
        app[s + 1] = 0xE0                    # bhs (0xD2xx) to b (0xE0xx): the same forward offset
        i = _decode(app, site)
        assert i.mnemonic == 'b' and target(i) == to
    for site, ent in CLICKS:
        _put(app, site, CLICK_SEND, bl(site, entry[ent]), 'bl', entry[ent])
    for site, ent in PANSITES:
        i, nx = _decode(app, site), _decode(app, site + 4)
        assert i.mnemonic == 'ldrsb.w' and i.op_str == f'r0, [{ent.replace("pan", "r")}, #3]', (hex(site), i.op_str)
        assert (nx.mnemonic, nx.op_str) == ('adds', 'r0, r0, #4'), hex(site)
        s = site - BASE
        app[s:s + 4] = bl(site, entry[ent])
    for lit, adds in SCANLIT.items():        # the trigger scan reads SARR[channel] in place of SENSTAB + 8 x channel + 1
        o = lit - BASE
        assert bytes(app[o:o + 4]) == SENSTAB.to_bytes(4, 'little'), hex(lit)
        app[o:o + 4] = (SARR - 1).to_bytes(4, 'little')
        for ad in adds:
            i, o = _decode(app, ad), ad - BASE
            assert i.mnemonic == 'add.w' and i.op_str.endswith('lsl #3'), (hex(ad), i.op_str)
            assert app[o + 2] & 0xC0 == 0xC0 and app[o + 3] & 0x70 == 0, hex(ad)
            app[o + 2] &= 0x3F               # the shift's low bits
            i = _decode(app, ad)
            assert i.mnemonic == 'add.w' and 'lsl' not in i.op_str, (hex(ad), i.op_str)

def entries(app):
    """Each entry's address in a build (its application image), read from the hook sites: the target of the bl / b.w there."""
    got = {}
    for site, ent in SITES:
        i = _decode(app, site)
        assert i.mnemonic in ('bl', 'b.w'), (hex(site), i.mnemonic)
        assert got.setdefault(ent, target(i)) == target(i), ent
    assert set(got) == set(LABELS)
    return got
