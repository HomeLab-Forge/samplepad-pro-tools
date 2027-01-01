"""The patched firmware: the source put together, assembled, placed in the stock image and hooked up."""
import hashlib, os, sys, zipfile
import sppack
from . import (
    backlight, draw, hits, keys, kitlock, lessons, loading, mainloop, metronome, metronome_menu, panmirror, pedal,
    playview, sensitivity, startup, sysex_commands, sysex_controls, sysex_events, sysex_input, sysex_messages,
    testhooks, titles, training_control, training_run, training_screens, usbdrive, usblog)
from . import asm, hooks
from .stock import BASE, CODE

OFFICIAL = {  # v1.1.00, alesis_samplepadpro_firmware1.1.00.zip
    'LDSP_UPD.DAT': '86b2f2c7543c3391169fc05c3002c5cef09ebff61abe8a2b395e01814830e162',
    'LDSP2UPD.DAT': '1f7f9c165b4ee1350242783f69811952114e62fc2e585bd74d2e6c8d385e4a54',
}

# The code in address order. The order matters: a cbz reaches 126 bytes, an adr 1020 and an adr.w 4095, some routines run on into
# the next one, and a routine that others reach with a narrow branch must stay near them. The build fails when one is out of reach
FRAGMENTS = (
    sysex_messages.MESSAGES, sysex_controls.CONTROLS, sysex_events.EVENTS, testhooks.TEST_HOOKS, usbdrive.DRIVE, sysex_input.INPUT,
    sysex_commands.TABLES, sysex_commands.COMMANDS, training_control.CONTROL, training_run.RUN,
    training_screens.SCREENS, lessons.LESSONS, training_screens.WORDS, metronome_menu.MENU, startup.CARD_SCAN,
    usblog.USB_LOG, startup.ORDER_TXT, keys.KEY_EVENT, startup.START_KIT, sensitivity.SCAN_TABLE,
    mainloop.VIEW_STATE, hits.VELOCITY, hits.CHICK, metronome.TIMER_START, hits.HIT_TEMPO, playview.HIT_VALUES,
    backlight.BACKLIGHT, metronome.CLICK_ENTRY, pedal.CALIBRATION, keys.TEMPO_REPEAT, pedal.MODE_CHECK,
    sensitivity.HOME_FIELD, metronome.CLICK, hits.LAYER, kitlock.LOCK_STATE, hits.CURVE, kitlock.LOCK_KEYS,
    panmirror.PAN_MIRROR, kitlock.KIT_CHANGES, keys.COMBINATIONS, keys.VIEW_KEYS, mainloop.MAIN_LOOP, playview.CHANGES,
    playview.EXT1_ZONES, draw.OUTLINES, playview.LINES, draw.SCREEN, playview.PEDAL_TILE, playview.GRID,
    playview.ICONS, loading.LOAD_FIELDS, titles.TITLES, loading.KIT_BAR, startup.BANNER, draw.TEXT_5X7,
    loading.INPUT_STATE, draw.FILL, metronome.BEATS, titles.TABLES,
)

def source():
    return '\n'.join(FRAGMENTS)

def assemble():
    """-> the code, each entry's address, every label's address"""
    code, labels, ins = asm.assemble(source())
    entry = {name: labels[label] for name, label in hooks.LABELS.items()}
    # each entry starts as its hook needs it: capture with the test it replaces, the pan loads with the load, the others with a push
    for name, a in entry.items():
        i = ins[a]
        assert (i.op_str == 'r5, #3' if name == 'capture' else i.mnemonic == 'ldrsb.w' if name.startswith('pan')
                else i.mnemonic.startswith('push')), name
    return code, entry, labels

def load_official(path):
    """The two update files from the official zip (or a folder holding them), checked."""
    files = {}
    if os.path.isdir(path):
        for name in OFFICIAL:
            files[name] = open(os.path.join(path, name), 'rb').read()
    else:
        z = zipfile.ZipFile(path)
        for n in z.namelist():
            base = os.path.basename(n)
            if base in OFFICIAL:
                files[base] = z.read(n)
    for name, want in OFFICIAL.items():
        if name not in files:
            sys.exit(f'{name} not found in {path}')
        got = hashlib.sha256(files[name]).hexdigest()
        if got != want:
            sys.exit(f'{name}: sha256 {got} is not the official v1.1.00 file')
    return files

def build(official):
    """-> the two patched update files by name, the new code"""
    code, entry, _ = assemble()
    out = {}
    for name in OFFICIAL:
        hdr, app, data, tail = sppack.split(official[name])
        app = bytearray(app)
        o = CODE - BASE
        assert not any(app[o:o + len(code)]) and o + len(code) < len(app), 'code area'
        app[o:o + len(code)] = code
        hooks.apply(app, entry)
        assert bytes(app).count(b'LDSP V1.1.00 2025-02-27\0') == 2   # the base version stays as it is
        b = sppack.pack(hdr, bytes(app), data, tail)
        assert sppack.pack(*sppack.split(b)) == b
        out[name] = b
    return out, code
