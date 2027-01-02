"""The words of training: what a lesson file may say (docs/lessons.md), the errors, the texts of the training screens."""
# A role's row index is the input it is played on (pads 1..8, Ext1 A/B, Ext2, Kick); the hi-hat plays 12 + the pedal state
ROLES9 = ['CR', 'RD', 'T1', 'T2', 'FT', 'KK', 'SN', 'HH', 'E1A', 'E1B', 'E2', 'KP']
KEYS9 = ['NAME', 'BPM', 'SIG', 'GRID']
TRWORDS_BIN = b''.join(w.encode().ljust(4, b'\0') for w in ROLES9 + KEYS9)
# cell characters and codes: bits 0-1 the dynamic (1 ghost, 2 normal, 3 accent), bits 2-3 the hi-hat pedal state + 1
# (1 open, 2 half, 3 closed), bit 4 the hi-hat tile shows that state. Only the first five on rows other than HH
CELLCH = '-.gxXcCoOhH'
CELLCODE = [0, 0, 13, 14, 15, 30, 31, 22, 23, 26, 27]

TRMAXF = 4096             # bytes of a lesson read (into BUF)
TRDIRB = 2048             # bytes of the folder read: 64 entries
E_NOLES, E_READ, E_SYNTAX, E_NAME, E_CELL, E_VALUE, E_ROWS, E_LONG, E_EMPTY, E_KIT = range(1, 11)
ERRNAMES = ['NO LESSONS', 'READ FAILED', 'SYNTAX', 'UNKNOWN NAME', 'BAD CELL', 'BAD VALUE', 'ROWS DIFFER', 'TOO LONG', 'NO ROWS', 'KIT LOADING']

NOTEVALS = ['AS WRITTEN', '1/4', '1/8', '1/16']      # S_NOTES 0..3; 1..3 are 1 << (n - 1) steps a beat
K_GUIDED, K_WAIT, K_GRAD, K_FREE, MDEMO = range(5)   # T_WAIT is the kind of run; the mode screen's first entries, DEMO after them
KINDS = ['guided', 'wait', 'grad', 'free']
MSET, MHELP = 5, 5        # the settings screen's T_MODE, and its entry on the mode screen (after DEMO; then NOTES)
VERDS = ['', 'G', 'E', 'L', 'X']                     # free play's verdict: none, in time, early, late, wrong
VLAB_BIN = b''.join(v.encode().ljust(4, b'\0') for v in VERDS)

# the strings the training code draws: (label, text)
TRSTR = [('t9z_title', 'TRAINING'), ('t9z_none', 'NO LESSONS IN KITS/TRAIN'),
         ('t9z_h1', 'UP/DOWN, RIGHT: CHOOSE.  HOLD LEFT+DOWN: EXIT'), ('t9z_h2', 'DEMO PLAYING.  LEFT: BACK  RIGHT: START'),
         ('t9z_h3', 'LEFT: BACK  RIGHT: START'), ('t9z_err', 'ERROR'), ('t9z_line', 'LINE'),
         ('t9z_bpm', 'BPM'), ('t9z_q', '/4'), ('t9z_bars', 'BARS OF'),
         # the mode screen's entries
         ('t9z_g1', 'GUIDED'), ('t9z_g2', 'GUIDED, WAIT FOR ME'), ('t9z_g3', 'GRADUATION: TEMPO UP TO THE GOAL'),
         ('t9z_g4', 'FREE: NO GUIDE, EACH HIT MARKED'), ('t9z_g5', 'DEMO, AT THE GOAL TEMPO'),
         ('t9z_g6', 'METRONOME HELP'),   # also the settings screen's title
         ('t9z_g7', 'NOTES'), ('t9z_nv', '\0'.join(NOTEVALS)),
         ('t9z_dash', '-'), ('t9z_errs', '\0'.join(ERRNAMES)),
         # the settings screen: the rows, their values (the windows by S_WIN, then on and off), the window's line, the keys
         ('t9z_s1', 'WINDOW'), ('t9z_s2', 'BEAT ON THE PADS'), ('t9z_s3', 'LOUDER 1'), ('t9z_s4', 'CLICK EVERY OTHER BAR'),
         ('t9z_vals', 'EASY\0NORMAL\0TIGHT\0GENTLE\0ON\0OFF'), ('t9z_wat', 'WINDOW AT'), ('t9z_wbpm', 'BPM: +-'), ('t9z_ms', 'MS'),
         ('t9z_h4', 'UP/DOWN, RIGHT: CHANGE.  LEFT: BACK')]
