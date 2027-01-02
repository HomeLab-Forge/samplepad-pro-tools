"""The patch's version: the one place it is set.

VER is the build number the boot log ('B') and the SysEx hello reply carry; it only ever grows, so two builds compare by
it. It goes out as 14 bits (at most 0x3FFF). VERNAMES gives each build its name: a feature bumps the number (0.4, 0.5), a
fix adds a letter (0.4A), RC marks a release candidate. docs/history.md says what each build changed.
"""
VER = 0x0607
VERNAMES = {
    0x03F8: '0.3T', 0x03FC: '0.3U', 0x03FE: '0.3V', 0x03FF: '0.3W', 0x0400: '0.3X', 0x0401: '0.3Y', 0x0402: '0.3Z',
    0x0403: '0.4', 0x0404: '0.4A', 0x0405: '0.5', 0x0406: '0.6', 0x0408: '0.8', 0x0409: '0.8A',
    0x0490: '0.9', 0x0491: '0.9A', 0x04A0: '0.10', 0x04A1: '0.10A', 0x04A2: '0.10B', 0x04A3: '0.10C',
    0x04B0: '0.11', 0x04C0: '0.12', 0x04C1: '0.12A', 0x04D0: '0.13', 0x04E0: '0.14', 0x04F0: '0.15', 0x04F1: '0.15A',
    0x0500: '0.16', 0x0510: '0.17', 0x0520: '0.18', 0x0530: '0.19', 0x0531: '0.19A',
    0x0600: '1.0RC', 0x0601: '1.0RC2', 0x0602: '1.0RC3', 0x0603: '1.0RC4',
    0x0604: '1.0RC5', 0x0605: '1.0RC6', 0x0607: '1.0RC8',   # no build was called 1.0RC7
}
VERSION = VERNAMES[VER]
HELLO_NAME = VERSION[:6]                      # the hello reply sends at most this much of it
PATCHNAME = f'HomeLab Forge V{VERSION}'       # start-up screen, second line: 'Patch: HomeLab Forge V...'
SRC = 'HomeLab-Forge/samplepad-pro-tools'     # start-up screen, third line, in the 5x7 font
assert VER == max(VERNAMES) <= 0x3FFF
