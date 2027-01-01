"""The drum role a pad's tile is titled with, read from the name of the sample it plays."""
# by the code in a card sample's name (<KIT>_<CODE>_<A|B>). The names are short enough for a title with its prefix ('P6 Hi Tom')
ROLES = [('CRS', 'Crash'), ('CR2', 'Crash 2'), ('RID', 'Ride'), ('RDB', 'Ride'), ('SNR', 'Snare'), ('KCK', 'Kick'),
         ('RTM', 'Tom'), ('FTM', 'Fl Tom'), ('TM1', 'Tom 1'), ('TM2', 'Tom 2'), ('TM3', 'Tom 3'),
         ('HHO', 'Hi-Hat'), ('HHC', 'Hi-Hat'), ('HCF', 'Hi-Hat'), ('HTM', 'Hi Tom'), ('LTM', 'Lo Tom'), ('SPL', 'Splash'),
         ('CHN', 'China'), ('CWB', 'Cowbell'), ('STK', 'Stick'), ('CLP', 'Clap'), ('RIM', 'Rim'),
         ('SST', 'Stick'), ('CRE', 'Crash'), ('RDE', 'Ride'), ('HHM', 'Hi-Hat'), ('RSH', 'Rim')]
# by the first of these patterns found anywhere in a built-in sample's name (stock.INTNAMES: '14AcHHOp', '22AcBd1'). The rim
# sounds ('14AcSnR1', 'ElSnS') come before the snares
BROLES = [('HH', 'Hi-Hat'), ('Bd', 'Kick'), ('SnR', 'Rim'), ('SnS', 'Rim'), ('Sn', 'Snare'), ('Tm', 'Tom'), ('Tom', 'Tom'), ('Cr', 'Crash'), ('Rd', 'Ride'),
          ('Spl', 'Splash'), ('Chn', 'China'), ('Cla', 'Stick'), ('CBe', 'Cowbell')]

def _names():
    """The role names once each, NUL-terminated; one that ends another is that one's end. The order is fixed, so that the
    build is reproducible. -> (bytes, where each starts)"""
    blob, at = b'', {}
    for r in sorted({r for _, r in ROLES + BROLES}, key=lambda r: (-len(r), r)):
        k = blob.find(r.encode() + b'\0')
        if k < 0:
            k = len(blob)
            blob += r.encode() + b'\0'
        at[r] = k
    return blob, at

RNAMES_BIN, RNAME_AT = _names()
assert all(0 < len(c) <= 3 for c, _ in ROLES + BROLES) and len(RNAMES_BIN) <= 256

def _table(roles):
    """A word per role: the code (or pattern) in bytes 0-2, in byte 3 where its name starts in RNAMES_BIN; a zero word ends it."""
    return b''.join(c.encode().ljust(3, b'\0') + bytes([RNAME_AT[r]]) for c, r in roles) + bytes(4)

ROLES_BIN, BROLES_BIN = _table(ROLES), _table(BROLES)
RNAMES_BIN += bytes(len(RNAMES_BIN) % 2)   # the code after it starts on a halfword
