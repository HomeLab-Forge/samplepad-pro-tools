"""Build SamplePad Pro firmware 0.1A: card kits ordered by KITS/ORDER.TXT.

Stage A of the kit-order work. App linked at 0xA000. New code lives in the zero padding
after the RW init data (free from 0x38E52 to 0x40000).

ORDER.TXT: lines NAME=PRIORITY, NAME = kit file base name (case-insensitive),
PRIORITY 1..254. Kits not listed, or with a bad value, are unassigned (255).
Sort: priority, then the firmware's own alphabetical order (stable).
Any failure (no file, read error, list inconsistent, >256 kits) = no change.
"""
import os, struct, sys
import keystone, capstone
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sppack

BASE = 0xA000
CODE = 0x38F00            # our code
BUF = 0xA00D1300          # kit-file scratch buffer in SDRAM (8832-byte kit reads)
CAP = BUF + 0x2200        # capture record: magic, cluster, size
IDX = BUF + 0x400         # u16 list order, up to 256
PRI = BUF + 0x600         # u8 priority per position
MAGIC = 0x5244524F        # 'ORDR'
DIRCTX = 0x10005DEC       # *(DIRCTX+0x218) = dirinfo
READ = 0x1E8B0            # read(handle, offset, dest, len, [sp]=size) -> 0 ok
OPENKITS = 0x1EE58        # opens/scans C:/KITS
SKIP_TO = 0x22D1C         # scanner: next directory entry

def mov32(reg, v):
    return f'movw {reg}, #{v & 0xffff}\n movt {reg}, #{v >> 16}\n'

ASM = f"""
capture:
    cmp r5, #3
    blt cap_known
    push {{r0, r1, r2, r3}}
    adr r0, ordname
    movs r1, #0
cap_loop:
    ldrb r2, [r4, r1]
    ldrb r3, [r0, r1]
    cmp r2, r3
    bne cap_done
    adds r1, #1
    cmp r1, #11
    blt cap_loop
    {mov32('r0', CAP)}
    {mov32('r1', MAGIC)}
    str r1, [r0]
    ldrh r1, [r4, #0x1a]
    ldrh r2, [r4, #0x14]
    orr r1, r1, r2, lsl #16
    str r1, [r0, #4]
    ldr r1, [r4, #0x1c]
    str r1, [r0, #8]
cap_done:
    pop {{r0, r1, r2, r3}}
    {mov32('lr', SKIP_TO | 1)}
cap_known:
    bx lr

post:
    push {{r4, lr}}
    {mov32('r0', CAP)}
    ldrb r1, [r0, #12]
    cmp r1, #0x39
    beq post_go
    movs r1, #0x30
    strb r1, [r0, #12]
post_go:
    bl #{OPENKITS:#x}
    mov r4, r0
    bl sortkits
    bl mark
    mov r0, r4
    pop {{r4, pc}}

mark:
    push {{r4, lr}}
    {mov32('r0', CAP)}
    ldrb r2, [r0, #12]
    cmp r2, #0x39
    beq m_out
    {mov32('r0', DIRCTX)}
    ldr.w r4, [r0, #0x218]
    cmp r4, #0
    beq m_out
    ldrh.w r0, [r4, #0x108]
    cmp r0, #0
    beq m_out
    ldrh.w r0, [r4, #0x10e]
    movw r1, #0xffff
    cmp r0, r1
    beq m_out
    bl entry
    strb r2, [r0, #0xd]
m_out:
    pop {{r4, pc}}

sortkits:
    push {{r4, r5, r6, r7, r8, r9, r10, r11, lr}}
    sub sp, #12
    {mov32('r0', CAP)}
    ldr r1, [r0]
    {mov32('r2', MAGIC)}
    cmp r1, r2
    bne s_out
    movs r1, #0
    str r1, [r0]
    movs r1, #0x31
    strb r1, [r0, #12]
    ldr r6, [r0, #8]
    cmp r6, #0
    beq s_out
    movs r1, #0x32
    strb r1, [r0, #12]
    str r6, [sp]
    ldr r0, [r0, #4]
    movs r1, #0
    {mov32('r2', BUF)}
    mov.w r3, #512
    bl #{READ:#x}
    cmp r0, #0
    bne s_out
    {mov32('r1', CAP)}
    movs r2, #51
    strb r2, [r1, #12]
    movw r1, #511
    cmp r6, r1
    it hi
    movhi r6, r1
    {mov32('r0', BUF)}
    movs r1, #0
    strb r1, [r0, r6]
    {mov32('r0', DIRCTX)}
    ldr.w r4, [r0, #0x218]
    cmp r4, #0
    beq s_out
    ldrh.w r5, [r4, #0x108]
    cmp r5, #0
    beq s_out
    cmp r5, #256
    bhi s_out
    {mov32('r1', CAP)}
    movs r2, #52
    strb r2, [r1, #12]
    {mov32('r7', IDX)}
    {mov32('r8', PRI)}
    ldrh.w r0, [r4, #0x10e]
    movs r9, #0
s_walk:
    movw r1, #0xffff
    cmp r0, r1
    beq s_walked
    cmp r9, r5
    bhs s_out
    strh.w r0, [r7, r9, lsl #1]
    bl entry
    mov r10, r0
    add.w r0, r0, #0xd
    bl prio
    strb.w r0, [r8, r9]
    ldrh.w r0, [r10, #0x2a]
    add.w r9, r9, #1
    b s_walk
s_walked:
    cmp r9, r5
    bne s_out
    {mov32('r1', CAP)}
    movs r2, #57
    strb r2, [r1, #12]
    movw r10, #0xffff
    movs r6, #1
s_pass:
    movs r11, #0
s_scan:
    cmp r11, r5
    bhs s_next_p
    ldrb.w r0, [r8, r11]
    cmp r0, r6
    bne s_skip
    ldrh.w r0, [r7, r11, lsl #1]
    mov r9, r0
    bl entry
    strh.w r10, [r0, #0x28]
    movw r1, #0xffff
    cmp r10, r1
    bne s_link
    strh.w r9, [r4, #0x10e]
    b s_linked
s_link:
    mov r1, r0
    mov r0, r10
    mov r2, r1
    bl entry
    strh.w r9, [r0, #0x2a]
s_linked:
    mov r10, r9
s_skip:
    add.w r11, r11, #1
    b s_scan
s_next_p:
    adds r6, #1
    cmp r6, #256
    blo s_pass
    mov r0, r10
    bl entry
    movw r1, #0xffff
    strh.w r1, [r0, #0x2a]
    strh.w r10, [r4, #0x114]
s_out:
    add sp, #12
    pop {{r4, r5, r6, r7, r8, r9, r10, r11, pc}}

entry:
    add.w r1, r0, r0, lsl #1
    add.w r1, r1, r0, lsl #3
    add.w r0, r4, #0x158
    add.w r0, r0, r1, lsl #2
    bx lr

prio:
    push {{r4, r5, r6, r7, lr}}
    mov r7, r0
    {mov32('r4', BUF)}
p_line:
    ldrb r1, [r4]
    cmp r1, #0
    beq p_none
    cmp r1, #32
    bhi p_name
    adds r4, #1
    b p_line
p_name:
    movs r5, #0
p_cmp:
    ldrb r2, [r7, r5]
    cmp r5, #12
    bhs p_nameend
    cmp r2, #0
    beq p_nameend
    cmp r2, #0x2e
    beq p_nameend
    ldrb r1, [r4, r5]
    sub.w r3, r1, #0x61
    cmp r3, #25
    it ls
    subls r1, #0x20
    sub.w r3, r2, #0x61
    cmp r3, #25
    it ls
    subls r2, #0x20
    cmp r1, r2
    bne p_skipline
    adds r5, #1
    b p_cmp
p_nameend:
    add r4, r5
p_sp1:
    ldrb r1, [r4]
    cmp r1, #32
    bne p_eq
    adds r4, #1
    b p_sp1
p_eq:
    cmp r1, #0x3d
    bne p_skipline
    adds r4, #1
p_sp2:
    ldrb r1, [r4]
    cmp r1, #32
    bne p_num
    adds r4, #1
    b p_sp2
p_num:
    movs r6, #0
    movs r5, #0
p_dig:
    ldrb r1, [r4]
    sub.w r1, r1, #0x30
    cmp r1, #9
    bhi p_numend
    movs r2, #10
    mla r6, r6, r2, r1
    adds r4, #1
    adds r5, #1
    cmp r5, #4
    bhs p_none
    b p_dig
p_numend:
    cmp r5, #0
    beq p_none
    cmp r6, #1
    blo p_none
    cmp r6, #254
    bhi p_none
    mov r0, r6
    pop {{r4, r5, r6, r7, pc}}
p_skipline:
    ldrb r1, [r4]
    cmp r1, #0
    beq p_none
    adds r4, #1
    cmp r1, #10
    bne p_skipline
    b p_line
p_none:
    movs r0, #255
    pop {{r4, r5, r6, r7, pc}}

    .align 2
ordname:
    .ascii "ORDER   TXT"
    .byte 0
"""

def assemble():
    ks = keystone.Ks(keystone.KS_ARCH_ARM, keystone.KS_MODE_THUMB)
    enc, _ = ks.asm(ASM, CODE)
    code = fix_abs_calls(bytes(enc), CODE, (READ, OPENKITS))
    # symbol addresses: assemble prefixes to find label offsets
    md = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_THUMB)
    ins = list(md.disasm(code, CODE))
    syms = {'capture': CODE}
    syms['post'] = next(i.address for i in ins if i.mnemonic == 'push' and i.op_str == '{r4, lr}')
    syms['sortkits'] = next(i.address for i in ins if i.mnemonic.startswith('push') and 'fp' in i.op_str)
    assert ins[0].mnemonic == 'cmp' and ins[0].op_str == 'r5, #3'
    return code, syms

def bl(src, dst):
    """Thumb-2 BL (T1) from src to dst, encoded by hand (keystone gets absolute targets wrong)."""
    off = dst - (src + 4)
    assert -(1 << 24) <= off < (1 << 24) and off % 2 == 0
    s = (off >> 24) & 1
    i1, i2 = (off >> 23) & 1, (off >> 22) & 1
    imm10, imm11 = (off >> 12) & 0x3ff, (off >> 1) & 0x7ff
    j1, j2 = (~i1 ^ s) & 1, (~i2 ^ s) & 1
    hw1 = 0xF000 | (s << 10) | imm10
    hw2 = 0xD000 | (j1 << 13) | (j2 << 11) | imm11
    return struct.pack('<HH', hw1, hw2)

def fix_abs_calls(code, base, wanted):
    """Re-encode every bl whose target is within 4 bytes of an absolute routine."""
    code = bytearray(code)
    md = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_THUMB)
    for i in md.disasm(bytes(code), base):
        if i.mnemonic == 'bl':
            t = int(i.op_str.lstrip('#'), 0)
            for w in wanted:
                if t != w and abs(t - w) <= 4:
                    code[i.address - base:i.address - base + 4] = bl(i.address, w)
    return bytes(code)

def build(banner=b'FORGE0.1C '):
    code, syms = assemble()
    out = {}
    for name in ('LDSP_UPD.DAT', 'LDSP2UPD.DAT'):
        hdr, app, data, tail = sppack.split(open(os.path.join(SRC, name), 'rb').read())
        app = bytearray(app)
        o = CODE - BASE
        assert not any(app[o:o + len(code)]), 'code area not empty'
        assert CODE - BASE > 0x2EE52 and o + len(code) < len(app)
        app[o:o + len(code)] = code
        # hook 1: scanner type check (cmp r5,#3 ; bge 0x22d1c) -> bl capture
        site = 0x22CF6 - BASE
        assert bytes(app[site:site + 4]) == bytes.fromhex('032d10da'), app[site:site + 4].hex()
        app[site:site + 4] = bl(0x22CF6, syms['capture'])
        # hook 2/3: bl 0x1ee58 -> bl post
        for s in (0x1F038, 0x21662):
            assert bytes(app[s - BASE:s - BASE + 4]) == bl(s, OPENKITS), hex(s)
            app[s - BASE:s - BASE + 4] = bl(s, syms['post'])
        md = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_THUMB)
        ins = list(md.disasm(bytes(app[o:o + len(code)]), CODE))
        labels = {i.address for i in ins}
        for i in ins:
            if i.mnemonic == 'bl':
                t = int(i.op_str.lstrip('#'), 0)
                assert t in (READ, OPENKITS) or (t in labels and ins[[x.address for x in ins].index(t)].mnemonic.startswith(('push', 'add'))), ('bad call', hex(i.address), hex(t))
        for s_, t_ in ((0x22CF6, syms['capture']), (0x1F038, syms['post']), (0x21662, syms['post'])):
            i = next(md.disasm(bytes(app[s_ - BASE:s_ - BASE + 4]), s_))
            assert i.mnemonic == 'bl' and int(i.op_str.lstrip('#'), 0) == t_, (hex(s_), i.op_str)
        old = b'LDSP V1.1.00 2025-02-27'
        assert app.count(old) == 2 and len(banner) == 10
        app = bytearray(bytes(app).replace(old, b'LDSP V1.1.00 ' + banner))
        out[name] = sppack.pack(hdr, bytes(app), data, tail)
    return out, code, syms

if __name__ == '__main__':
    # usage: forge_patch.py OFFICIAL_DIR OUT_DIR (the folder holds the official v1.1.00 LDSP_UPD.DAT and LDSP2UPD.DAT)
    SRC, OUT = sys.argv[1], sys.argv[2]
    out, code, syms = build()
    print('code', len(code), 'bytes at', hex(CODE), {k: hex(v) for k, v in syms.items()})
    import os
    os.makedirs(OUT, exist_ok=True)
    for n, b in out.items():
        open(os.path.join(OUT, n), 'wb').write(b)
        assert sppack.pack(*sppack.split(b)) == b
    md = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_THUMB)
    for i in md.disasm(code, CODE):
        print(f'{i.address:06x}  {i.mnemonic:8} {i.op_str}')
