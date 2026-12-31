"""Assembling: what the keystone assembler needs help with for this code, and the checks on what it made.

The source is one text of Thumb-2 assembly (image.source). Keystone gets some things wrong without a word: calls to absolute
addresses (off by a few bytes, more the further away), a cbz past its 126 bytes, a narrow branch it did not widen; and its
Thumb mode has no divide. So: the calls are encoded again by hand, the literal pools are placed here, and check_refs looks at
every branch, call, adr and literal load in the result.
"""
import bisect, re, struct
import capstone, keystone
from .stock import CODE, STOCK_CALLS

# ---- pieces of source ------------------------------------------------------------------------------------------------
def mov32(reg, v):
    """A constant into reg, the flags unchanged. Up to 0xFFFF a movw; else a pc-relative load from a literal pool
    (litpools): 2 bytes into r0..r7, the word shared by the loads before the same pool, 4 into the others."""
    if v < 0x10000:
        return f'movw {reg}, #{v}\n'
    return f'ldr {reg}, ={v:#x}\n'

def text32(reg, text):
    """Up to four characters into reg, the first in the low byte (NUL-padded), to be stored as a word."""
    return mov32(reg, int.from_bytes(text.encode().ljust(4, b'\0'), 'little'))

def _divide(op, rd, rn, rm):
    d, n, m = (int(r[1:]) for r in (rd, rn, rm))
    return f'.short {op | n:#06x}, {0xF0F0 | d << 8 | m:#06x}'

def udiv(rd, rn, rm): return _divide(0xFBB0, rd, rn, rm)
def sdiv(rd, rn, rm): return _divide(0xFB90, rd, rn, rm)

def byte_list(data):
    return ', '.join(str(b) for b in data)

def table(label, data):
    """Bytes under a label, marked as data (END_OF + label) for the disassembly check."""
    return f'{label}:\n    .byte {byte_list(data)}\n{END_OF}{label}:'

END_OF = 'end_of_'       # label + END_OF label enclose data in the code

# ---- literal pools ---------------------------------------------------------------------------------------------------
REGISTER = r'r\d+|ip|lr|sb|sl|fp'
LITLINE = re.compile(rf'^(\s+)ldr(\.w)?\s+({REGISTER}),\s*=(0x[0-9a-f]+)\s*$')
CBZLINE = re.compile(r'^\s+cbn?z\s+r[0-7],\s*([A-Za-z_]\w*)\s*$')
ITLINE = re.compile(r'^\s+(it[te]{0,3})\s')
TERMLINE = re.compile(r'^\s+(?:b(?:\.w|\.n)?\s+[A-Za-z_]\w*|bx\s+\w+|pop(?:\.w)?\s+\{[^}]*\bpc\})\s*$')
LABLINE = re.compile(r'^([A-Za-z_]\w*):')
POOLREACH = 980          # bytes from a group's first load to its pool, measured with a pool at every point (more than there will be)

def litpools(asm, flush=None):
    """mov32's `ldr rN, =value` -> `ldr rN, label` with the words in pools. A pool can go where no code runs into it: after an
    unconditional branch, bx or pop {..pc}, in front of the next label, but never between a cbz/cbnz and its label. flush: the
    indexes of those points that get a pool (None: every point with loads before it, and a label at each point and load,
    zz_cpN / zz_ldN, for poolplan). A narrow load reaches 1020 bytes ahead; keystone assembles one that does not wide (4
    bytes)."""
    lines = asm.split('\n')
    where = {}
    for k, ln in enumerate(lines):
        m = LABLINE.match(ln)
        if m:
            where[m.group(1)] = k
    blocked = set()
    for k, ln in enumerate(lines):
        m = CBZLINE.match(ln)
        if m:
            blocked.update(range(k + 1, where[m.group(1)] + 1))
    out, pend, npool, last, it_left, ncp, nld = [], {}, 0, '', 0, 0, 0
    for k, ln in enumerate(lines):
        m = LITLINE.match(ln)
        st = ln.strip()
        if m:
            v = int(m.group(4), 0)
            lab = pend.setdefault(v, f'zz_lp{npool}_{len(pend)}')
            if flush is None:
                out.append(f'zz_ld{nld}_{v:#x}:')
            nld += 1
            ln = f"{m.group(1)}ldr{m.group(2) or ''} {m.group(3)}, {lab}"
        elif LABLINE.match(ln) and TERMLINE.match(last) and not it_left and k not in blocked:
            if flush is None:
                out.append(f'zz_cp{ncp}:')
            if pend and (flush is None or ncp in flush):
                out.append('    .align 2')
                out += [f'{lab}:\n    .word {v:#x}' for v, lab in pend.items()]
                pend, npool = {}, npool + 1
            ncp += 1
        if st and not st.startswith('@') and not LABLINE.match(ln):
            if st.startswith('.'):
                last = ''
            else:
                if it_left:
                    it_left -= 1
                last = ln
                mi = ITLINE.match(ln)
                if mi:
                    it_left = len(mi.group(1)) - 1
        out.append(ln)
    assert not pend, 'constants after the last pool point'
    return '\n'.join(out)

def poolplan(asm):
    """Which pool points get a pool: the fewest words (each pool holds its loads' values once) that keep each load within
    POOLREACH of its pool, by dynamic programming over the points. best[i]: the fewest bytes for the loads before point i
    with a pool at i; a pool costs its words and about one byte of alignment."""
    _, addr = labels(litpools(asm))
    cps = sorted((a, int(l[5:])) for l, a in addr.items() if l.startswith('zz_cp'))
    lds = sorted((a, int(l.split('_')[2], 0)) for l, a in addr.items() if l.startswith('zz_ld'))
    la = [a for a, _ in lds]
    upto = [bisect.bisect_left(la, pa) for pa, _ in cps]     # the loads before point i: lds[:upto[i]]
    best, back = [None] * len(cps), [None] * len(cps)
    for i, (pa, _) in enumerate(cps):
        vals = set()
        for j in range(i - 1, -2, -1):                       # the pool before is at point j (-1: none)
            lo = upto[j] if j >= 0 else 0
            vals.update(v for _, v in lds[lo:upto[j + 1] if j + 1 < i else upto[i]])
            if lo < upto[i] and pa - lds[lo][0] + 4 * len(vals) + 8 > POOLREACH:
                break
            base = 0 if j < 0 else best[j]
            if base is None:
                continue
            c = base + (4 * len(vals) + 1 if vals else 0)
            if best[i] is None or c < best[i]:
                best[i], back[i] = c, j
    i = min((i for i in range(len(cps)) if upto[i] == len(lds) and best[i] is not None), key=lambda i: best[i])
    flush = set()
    while i >= 0:
        j = back[i]
        if upto[i] > (upto[j] if j >= 0 else 0):
            flush.add(cps[i][1])
        i = j
    return flush

# ---- assembling and checking -----------------------------------------------------------------------------------------
def thumb():
    return capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_THUMB)

def target(i):
    """Where a disassembled bl / b.w goes."""
    return int(i.op_str.lstrip('#'), 0)

def labels(asm):
    """The code, and every label of the source with its address (from a table of .word entries appended after the code)."""
    labs = re.findall(r'^([A-Za-z_][A-Za-z0-9_]*):', asm, re.M)
    ks = keystone.Ks(keystone.KS_ARCH_ARM, keystone.KS_MODE_THUMB)
    enc, _ = ks.asm(asm + '\n    .align 2\nzz_labtab:\n' + ''.join(f'    .word {l}\n' for l in labs), CODE)
    b = bytes(enc)[-4 * len(labs):] if labs else b''
    return bytes(enc)[:-4 * len(labs) or None], {l: int.from_bytes(b[4 * i:4 * i + 4], 'little') for i, l in enumerate(labs)}

REGNAMES = {f'r{i}' for i in range(16)} | {'sp', 'lr', 'pc', 'ip', 'sb', 'sl', 'fp'}
REFLINE = re.compile(r'^\s+(b(?:eq|ne|lo|hs|hi|ls|lt|gt|ge|le|mi|pl|cs|cc|vs|vc)?(?:\.w|\.n)?|bl|cbn?z|adr(?:\.w)?|ldr(?:\.w)?)'
                     rf'\s+(?:({REGISTER}),\s*)?([A-Za-z_][A-Za-z0-9_]*)(\s*[-+]\s*\d+)?\s*$')
ABSLINE = re.compile(r'^\s+(bl)\s+()#(0x[0-9a-f]+)\s*$')
KEYSTONE_ERROR = 4096     # how far keystone's target of an absolute call may be off before it is not the call we mean

def check_refs(asm, code):
    """Every branch, cbz/cbnz, internal bl, adr and pc-relative ldr that names a label must reach that label. A marker label
    goes in front of each such line (in front of its IT, inside an IT block); labels add no bytes, so the marked source must
    assemble to the same code, and the instruction at each marker is decoded and its target compared with the label's
    address. -> the labels' addresses, the calls of stock routines as (address, target)"""
    out, refs = [], []
    it_idx, it_left, it_k = None, 0, 0
    for ln in asm.split('\n'):
        st = ln.strip()
        isins = st and not st.startswith('@') and not st.startswith('.') and not LABLINE.match(ln)
        m = REFLINE.match(ln) or ABSLINE.match(ln)
        inblk = isins and it_left > 0
        if m and m.group(3) not in REGNAMES:
            name = f'zz_ref{len(refs)}'
            off = int(m.group(4).replace(' ', '')) if m.re is REFLINE and m.group(4) else 0   # adr.w r, label - n
            if inblk:
                out.insert(it_idx, name + ':')
                it_idx += 1
                refs.append((name, it_k + 1, m.group(3), st, off))
            else:
                out.append(name + ':')
                refs.append((name, 0, m.group(3), st, off))
        if inblk:
            it_left -= 1
            it_k += 1
        out.append(ln)
        mi = ITLINE.match(ln)
        if mi:
            it_idx, it_left, it_k = len(out) - 1, len(mi.group(1)) - 1, 0
    got, addr = labels('\n'.join(out))
    assert got[:len(code)] == code and len(got) - len(code) < 4, 'marker labels changed the code'   # then the table's .align
    md = thumb()
    bad, calls = [], []
    for name, k, lab, st, off in refs:
        a = addr[name]
        i = list(md.disasm(code[a - CODE:a - CODE + 24], a))[k]
        if lab.startswith('0x'):                      # a stock routine: fix_abs_calls encodes it again
            assert i.mnemonic == 'bl' and abs(target(i) - int(lab, 0)) <= KEYSTONE_ERROR, (hex(a), i.mnemonic, i.op_str, st)
            calls.append((i.address, int(lab, 0)))
            continue
        want = addr.get(lab)
        want = want if want is None else want + off
        ops = i.op_str
        if i.mnemonic.startswith('ldr'):
            q = ops.split('[pc, #')
            got_t = ((i.address + 4) & ~3) + int(q[1].rstrip(']'), 0) if len(q) == 2 else None
        elif i.mnemonic == 'adr' or (i.mnemonic in ('addw', 'subw') and ', pc, #' in ops):
            imm = int(ops.split('#')[-1], 0)
            got_t = ((i.address + 4) & ~3) + (-imm if i.mnemonic == 'subw' else imm)
        elif i.mnemonic == 'nop' and st.startswith('cb'):
            got_t = i.address + 2                     # a cbz to the next instruction assembles to a nop
        else:
            got_t = int(ops.split('#')[-1], 0) if '#' in ops else None
        if want is None or got_t != want:
            bad.append((hex(i.address), i.mnemonic, ops, st, want and hex(want)))
    assert not bad, bad[:8]
    return addr, calls

def bl(src, dst):
    """Thumb-2 BL, encoded by hand."""
    off = dst - (src + 4)
    assert -(1 << 24) <= off < (1 << 24) and off % 2 == 0
    s = (off >> 24) & 1
    i1, i2 = (off >> 23) & 1, (off >> 22) & 1
    imm10, imm11 = (off >> 12) & 0x3ff, (off >> 1) & 0x7ff
    j1, j2 = (~i1 ^ s) & 1, (~i2 ^ s) & 1
    return struct.pack('<HH', 0xF000 | (s << 10) | imm10, 0xD000 | (j1 << 13) | (j2 << 11) | imm11)

def bw(src, dst):
    """Thumb-2 B.W (T4), encoded like BL."""
    b = bl(src, dst)
    return b[:2] + struct.pack('<H', struct.unpack('<H', b[2:])[0] & ~0x4000)

def fix_abs_calls(asm, code, calls):
    """Every call of a stock routine encoded again, with the target the source names."""
    want = [int(t, 0) for t in re.findall(r'^\s*bl #(0x[0-9a-f]+)\s*$', asm, re.M)]
    assert set(want) <= STOCK_CALLS, [hex(t) for t in set(want) - STOCK_CALLS]
    assert sorted(t for _, t in calls) == sorted(want), 'every call found'
    code = bytearray(code)
    for a, w in calls:
        code[a - CODE:a - CODE + 4] = bl(a, w)
    return bytes(code)

def disasm(code, skip):
    """The code's instructions, skipping the (address, length) data ranges: tables and literal pools."""
    md = thumb()
    md.skipdata = True
    ins, a = [], CODE
    for o, n in sorted(skip) + [(CODE + len(code), 0)]:
        if o > a:
            ins += list(md.disasm(code[a - CODE:o - CODE], a))
        a = max(a, o + n + (o + n) % 2)               # code after an odd table starts on the next halfword
    return ins

ROUTINE_STARTS = {'push', 'push.w', 'mov', 'movw', 'add.w', 'addw', 'lsrs', 'ldrb', 'ldrb.w', 'ldr', 'adr', 'adr.w', 'movs',
                  'cmp', 'cpsid', 'subs', 'udiv'}

def assemble(source):
    """The source text (without pools) -> the code, its labels' addresses. Every call goes to a stock routine in STOCK_CALLS or
    to an instruction a routine of ours can start with."""
    asm = litpools(source, poolplan(source))
    ks = keystone.Ks(keystone.KS_ARCH_ARM, keystone.KS_MODE_THUMB)
    enc = bytes(ks.asm(asm, CODE)[0])
    addr, calls = check_refs(asm, enc)
    code = fix_abs_calls(asm, enc, calls)
    data = [(addr[l[len(END_OF):]], a - addr[l[len(END_OF):]]) for l, a in addr.items() if l.startswith(END_OF)]
    pools = [(a, 4) for l, a in addr.items() if l.startswith('zz_lp')]
    ins = {i.address: i for i in disasm(code, data + pools)}
    for i in ins.values():
        if i.mnemonic == 'bl' and target(i) not in STOCK_CALLS:
            t = target(i)
            assert t in ins and ins[t].mnemonic in ROUTINE_STARTS, ('bad call', hex(i.address), hex(t))
    return code, addr, ins
