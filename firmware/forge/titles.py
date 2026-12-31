"""A tile's title: the pad's number and the drum role of its sample (roles.py)."""
from .asm import table, text32
from .stock import HATMODE
from .layout import TITLEW
from .font import FONT
from .roles import BROLES_BIN, RNAMES_BIN, RNAME_AT, ROLES_BIN

TITLES = f"""
title:
    @ 0.19: (input 0..7, 8 Ext 1 or 10 Ext 2, left x, y): a tile's title: 'P1 ' .. 'P8 ', 'E1 ', 'E2 ' and the role of what
    @ it plays (rolep; an Ext without a sample 'N/A', a pad its prefix alone), cut from the end to TITLEW px. It depends on the
    @ kit alone: not on the zone, layer or hi-hat location hit last, nor on the width of the field to its right
    push {{r4, r5, r6, r7, lr}}
    sub sp, #20
    mov r4, r0
    mov r6, r1
    mov r7, r2
    bl rolep
    {text32('r2', 'P1 ')}
    cmp r4, #8
    blo tt_p
    subs r4, #8
    lsrs r4, r4, #1
    subs r2, #{ord('P') - ord('E')}
    cbnz r0, tt_p
    adr r0, na_text
tt_p:
    lsls r4, r4, #8
    add r2, r4
    str r2, [sp]
    add r5, sp, #3
    cbz r0, tt_tr
    movs r3, #14
tt_c:
    @ copy the name up to its NUL (card: or '_'), 14 characters at most
    ldrb r2, [r0], #1
    cbz r2, tt_tr
    cbz r1, tt_st
    cmp r2, #0x5f
    beq tt_tr
tt_st:
    strb r2, [r5], #1
    subs r3, #1
    bne tt_c
tt_tr:
    @ trailing spaces cut
    ldrb r2, [r5, #-1]!
    cmp r2, #0x20
    beq tt_tr
    mov r2, sp
tt_fit:
    movs r0, #0
    strb r0, [r5, #1]
    bl pwid
    subs r5, #1
    cmp r0, #{TITLEW}
    bhi tt_fit
    mov r0, r6
    mov r1, r7
    bl ptext
    add sp, #20
    pop {{r4, r5, r6, r7, pc}}

hatin:
    @ 0.19: (input) -> r0 non-zero when it is a hi-hat trigger: in HAT mode, or its role reads Hi-Hat
    push {{lr}}
    bl rolep
    adr r1, rnames
    adds r1, #{RNAME_AT['Hi-Hat']}
    subs r0, r0, r1
    rsbs r1, r0, #0
    adcs r0, r1
    pop {{pc}}

rolep:
    @ (input) -> r0 the name of what it plays (0 none), r1 non-zero when the name ends at a '_' too. A card sample named
    @ <KIT>_<CODE>_<A|B>: the role for CODE from the table below (the code itself when it is not there, the whole name
    @ when it has no '_'). A built-in sample: its role by a pattern in the stock name (the record at 0x35088), else that
    @ name. 0.19: an input in HAT mode: Hi-Hat, whichever location the pedal picks
    push {{r4, r5, r6, lr}}
    mov r4, r0
    bl inrec
    movs r5, r0
    beq pr_out
    ldrb r6, [r0, #0xd]
    ldrb r0, [r0, #0xa]
    movs r5, #{RNAME_AT['Hi-Hat']}
    cmp r0, #{HATMODE}
    beq pr_name
    mov r0, r4
    bl sname
    mov r5, r0
    cbz r0, pr_out
    ldrb r0, [r0]
    cmp r0, #0
    beq pr_none
    cbz r6, pr_bi
    @ 0.3Z: a card input with neither layer present (+0x1D of both layer records, set from the file's 0x80 / 0xA0
    @ being 0xAA) reads N/A instead of a name
    mov r0, r4
    bl lweight
    cbnz r0, pr_card
    adr r5, na_text
    b pr_bnone
pr_card:
    mov r0, r5
pr_us:
    ldrb r1, [r0], #1
    cbz r1, pr_out
    cmp r1, #0x5f
    bne pr_us
    mov r5, r0
    @ r2 the code after the '_', up to 4 letters (r1 its bits); longer: the name from there
    movs r2, #0
    movs r1, #0
pr_cw:
    ldrb r3, [r0], #1
    cbz r3, pr_cwd
    cmp r3, #0x5f
    beq pr_cwd
    cmp r1, #32
    bhs pr_out
    lsls r3, r1
    orrs r2, r3
    adds r1, #8
    b pr_cw
pr_cwd:
    cbz r2, pr_out
    adr r0, roles
pr_tl:
    ldr r1, [r0]
    cbz r1, pr_out
    bic r1, r1, #0xff000000
    cmp r1, r2
    beq pr_bhit
    adds r0, #4
    b pr_tl
pr_bi:
    @ 0.3U: a built-in name: the role of the first BROLES pattern found in it, else the name
    adr r0, broles
pr_bl:
    ldrb r1, [r0]
    cbz r1, pr_bnone
    mov r2, r5
pr_bp:
    ldrb r1, [r2]
    cbz r1, pr_bnext
    movs r3, #0
pr_bc:
    ldrb r1, [r0, r3]
    cbz r1, pr_bhit
    ldrb r4, [r2, r3]
    cmp r1, r4
    bne pr_bmis
    adds r3, #1
    cmp r3, #3
    blo pr_bc
pr_bhit:
    @ (card codes too) r0 at the table entry: its name in rnames
    ldrb r5, [r0, #3]
pr_name:
    adr r0, rnames
    add r5, r0
pr_bnone:
    @ a role, a built-in name or N/A: up to its NUL
    movs r6, #0
pr_out:
    mov r0, r5
    mov r1, r6
    pop {{r4, r5, r6, pc}}
pr_bmis:
    adds r2, #1
    b pr_bp
pr_bnext:
    adds r0, #4
    b pr_bl
pr_none:
    movs r5, #0
    b pr_out
"""

TABLES = f"""
    .align 2
{table('font', FONT)}
    .align 2
{table('roles', ROLES_BIN)}
{table('broles', BROLES_BIN)}
{table('rnames', RNAMES_BIN)}
    .align 2
{table('na_text', b'N/A'.ljust(8, b'\0'))}
"""
