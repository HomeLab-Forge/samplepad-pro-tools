"""Patch the official SamplePad Pro v1.1.00 firmware.

EXPERIMENTAL. Unofficial, not affiliated with or endorsed by Alesis or inMusic.
Flashing modified firmware is at your own risk.

Usage:
    python3 forge_patch.py alesis_samplepadpro_firmware1.1.00.zip OUT_DIR

The zip is the official download from Alesis; its two update files are checked
against known SHA-256 sums before anything is patched. OUT_DIR receives patched
LDSP_UPD.DAT and LDSP2UPD.DAT. Copy both to the SD card root and update as with
the official firmware (hold Up + Left while switching on). Flashing the official
files the same way undoes it: the updater lives in a bootloader the update
never rewrites.

The source is the package forge/ (its __init__.py has a map of the modules);
docs/firmware.md says what the patch does and how, docs/history.md what each
build changed. This file is the build command, and gives the tests and tools one
name for the constants and functions of the package: `import forge_patch as B`.
"""
import hashlib, os, sys
import capstone, keystone
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from forge.stock import *
from forge.version import *
from forge.state import *
from forge.tuning import *
from forge.layout import *
from forge.font import *
from forge.icons import *
from forge.roles import *
from forge.lessondata import *
from forge.protocol import *
from forge.hits import VCTAB_BIN
from forge.metronome_menu import MMLABELS
from forge.playview import HWORDS
from forge.hooks import HOOKS, JUMPS, PANSITES, entries
from forge.image import OFFICIAL, assemble, build, load_official

if __name__ == '__main__':
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    out, code = build(load_official(sys.argv[1]))
    os.makedirs(sys.argv[2], exist_ok=True)
    for n, b in out.items():
        open(os.path.join(sys.argv[2], n), 'wb').write(b)
        print(n, hashlib.sha256(b).hexdigest())
    print(f'{len(code)} bytes of new code at {CODE:#x}..{CODE + len(code):#x}')
