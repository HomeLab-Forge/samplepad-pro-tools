"""A kit's pad settings as a JSON file: read from the unit, and written back with every field checked (spadctl.py backup,
restore). Needs a SamplePad Pro on 1.0RC3 or later for the built-in sounds.

    {"format": "spad-kit", "version": 1, "kit": {"number": 1, "name": "Acoustic", "card": 0},
     "locations": {"pad1": {"sample": 130, "mode": "POLY", "sens": 2, "level": 6, ...}, ...}}

The locations are spadctl.LOCS, the fields those of `spadctl.py get pad`: `sample` is a built-in sound's number as the unit's
screen shows it, tune and pan -4..4, mode a name or its number, `card` where the sound comes from: 0 built-in (INT), 1 the card
(only in a card kit, and for an input whose card sample that kit loaded; 1.0RC4 or later can change it). A file may leave out locations and fields: what it does not name is not touched. A key that starts with `_` is a
comment. restore never saves: the unit's own Save Kit does that (SAVE_STEPS).

Some locations share one sensitivity (shared()): a file that gives them different ones is refused.
"""
import json
import spadctl as C

FORMAT, VERSION = 'spad-kit', 1
RANGE = {'card': (0, 1), 'tune': (-4, 4), 'sens': (1, 8), 'level': (0, 10), 'pan': (-4, 4), 'reverb': (0, 10), 'note': (0, 127), 'mode': (0, 6),
         'mgroup': (0, 16), 'sample': (1, C.NSAMPLE), **{k: (0, 127) for k in C.VELF}}
ORDER = ['card', 'sample', 'mode', 'sens', 'level', 'tune', 'pan', 'reverb', 'note', 'mgroup', *C.VELF]
HAT = C.MODES.index('HAT')
SAVE_STEPS = """To keep it, save on the unit (the kit must still be this one):
  1. on the home screen or in the play view hold Down + Right for over 1 s: the SAVE menu
  2. Up / Down to SAVE KIT, then Right: "Would you like to save the current kit?"
  3. Up / Down to Yes, then press Right once: "Kit ... has been saved"
  4. hold Up + Left for over 1 s, twice: back to the home screen"""


def read(u):
    """The current kit's file, every location and field."""
    s = u.state()
    if s['loading']:
        raise C.SpadError('a kit is loading: try again when it is there')
    locs = {}
    for i, loc in enumerate(C.LOCS):
        p = u.pad(i + 1)
        if 'sample' not in p:
            raise C.SpadError('this firmware does not report the built-in sound (1.0RC3 or later does)')
        d = {k: p[k] for k in ORDER if k not in ('card', 'sample') and not (k in C.VELF and not p['card'])}
        d['mode'] = C.MODES[p['mode']] if p['mode'] < len(C.MODES) else p['mode']
        locs[loc] = {'card': p['card'], **({} if p['card'] else {'sample': p['sample']}), **d}
    if u.state()['kit'] != s['kit']:
        raise C.SpadError('the kit changed while it was read: try again')
    return {'format': FORMAT, 'version': VERSION, 'kit': {'number': s['kit'], 'name': s['kit_name'], 'card': s['card_kit']},
            'locations': locs}


def check(d):
    """A file's wishes -> {location number: {field: value}}, modes as numbers. Raises SpadError for anything it does not know."""
    def bad(why): raise C.SpadError('the kit file: ' + why)
    def whole(v): return isinstance(v, int) and not isinstance(v, bool)
    if not isinstance(d, dict) or d.get('format') != FORMAT or d.get('version') != VERSION:
        bad('not a %s file of version %d' % (FORMAT, VERSION))
    if not isinstance(d.get('kit'), dict) or not whole(d['kit'].get('number')):
        bad('no kit number')
    if not isinstance(d.get('locations'), dict):
        bad('no locations')
    out = {}
    for loc, fields in d['locations'].items():
        if loc.startswith('_'):
            continue
        if loc not in C.LOCS:
            bad('unknown location %r' % loc)
        if not isinstance(fields, dict):
            bad('%s: not a list of fields' % loc)
        want = {}
        for f, v in fields.items():
            if f.startswith('_'):
                continue
            if f not in RANGE:
                bad('%s: unknown field %r' % (loc, f))
            if f == 'mode' and v in C.MODES:
                v = C.MODES.index(v)
            if not whole(v) or not RANGE[f][0] <= v <= RANGE[f][1]:
                bad('%s %s: %r is not %s..%s' % (loc, f, v, *RANGE[f]))
            want[f] = v
        for a, b in (C.VELF[:2], C.VELF[2:]):
            if a in want and b in want and want[a] > want[b]:
                bad('%s: %s %d is above %s %d' % (loc, a, want[a], b, want[b]))
        out[C.LOCS.index(loc) + 1] = want
    return out


def shared(modes):
    """The locations that share a sensitivity, {location number: mode} given: lists, the one whose handler stores what the
    unit loads again first. Ext 1 has one trigger channel, its rim's value is the last loaded. Open, mid and closed
    hi-hat go with the first input in HAT mode, which takes theirs on a load; pedal and splash are stored together."""
    hat = [i for i in sorted(modes) if modes[i] == HAT][:1]
    return [[10, 9], [13, 14, 15] + hat, [16, 17]]


def groups(want, now):
    """-> [(the location to write, all of them, value)] for the sensitivities the file names; raises SpadError when it contradicts itself"""
    out = []
    for g in shared({i: want.get(i, {}).get('mode', now[i]['mode']) for i in now}):
        named = {i: want[i]['sens'] for i in g if 'sens' in want.get(i, {})}
        if len(set(named.values())) > 1:
            raise C.SpadError('one sensitivity on the unit, different ones in the file: ' +
                              ', '.join('%s %d' % (C.LOCS[i - 1], v) for i, v in sorted(named.items())))
        if named:
            out.append((g[0], g, next(iter(named.values()))))
    return out


def plan(u, d):
    """-> [(location, field, the value now, the value wanted)], in the order to write them; raises SpadError when the
    unit cannot take them, before anything is written."""
    want, s = check(d), u.state()
    if s['kit'] != d['kit']['number']:
        raise C.SpadError('the file is for kit %d, the unit is on kit %d (%s): select it first (spadctl.py kit %d)'
                          % (d['kit']['number'], s['kit'], s['kit_name'], d['kit']['number']))
    if s['card_kit'] and d['kit'].get('name') not in (None, s['kit_name']):
        raise C.SpadError('the file is for the card kit %s, kit %d on this card is %s' % (d['kit']['name'], s['kit'], s['kit_name']))
    if s['loading'] or s['page']:
        raise C.SpadError('the unit must be on the home screen (or the play view) with no kit loading')
    every = {i + 1: u.pad(i + 1) for i in range(len(C.LOCS))}
    groups(want, every)
    first, rest = [], []
    for loc, fields in want.items():
        now = every[loc]
        card = fields.get('card', now['card'])
        if card and not now['card'] and not s['card_kit']:
            raise C.SpadError('%s: a card sample needs a card kit' % C.LOCS[loc - 1])
        for f in ORDER:
            if f not in fields:
                continue
            if f == 'sample' and f not in now:
                raise C.SpadError('this firmware cannot set the built-in sound (1.0RC3 or later can)')
            if f == 'sample' and card or f in C.VELF and not card:
                raise C.SpadError('%s plays a %s: its %s cannot be set' % (C.LOCS[loc - 1], 'card sample' if card else 'built-in sound', f))
            if now[f] != fields[f]:
                (first if f in ('card', 'sample', 'mode') else rest).append((loc, f, now[f], fields[f]))
        # a layer's range moves up by its end first, so that its start never passes its end
        for a, b in (C.VELF[:2], C.VELF[2:]):
            i = [k for k, c in enumerate(rest) if c[0] == loc and c[1] in (a, b)]
            if len(i) == 2 and rest[i[0]][3] > rest[i[1]][2]:
                rest[i[0]], rest[i[1]] = rest[i[1]], rest[i[0]]
            elif len(i) == 1 and not (fields.get(a, now[a]) <= fields.get(b, now[b])):
                raise C.SpadError('%s: %s would be above %s' % (C.LOCS[loc - 1], a, b))
    return first + rest          # every mode before the sensitivities: a HAT pad's is the hi-hat's


def shown(f, v): return C.MODES[v] if f == 'mode' and v < len(C.MODES) else str(v)


def describe(changes): return ['%-10s %-10s %s -> %s' % (C.LOCS[l - 1], f, shown(f, a), shown(f, b)) for l, f, a, b in changes]


def write(u, d):
    """Writes what differs, then reads every field of the file back. -> the changes made; raises SpadError with each field
    that is not as the file has it. A second look at what differs: a mode can change the sensitivity the hi-hats show."""
    done = []

    def put(loc, f, v):
        try:
            u.setpad(loc, f, v)
        except C.SpadError as e:
            raise C.SpadError('%s %s: %s\n%d changes written before it, NOT saved' % (C.LOCS[loc - 1], f, e, len(done)))
    for _ in range(3):
        changes = plan(u, d)
        if not changes:
            break
        for loc, f, a, v in changes:
            put(loc, f, v)
            done.append((loc, f, a, v))
    if done:
        # a shared sensitivity is stored once per location, and reads as set when only one was: a step away and back
        # stores the one the unit loads again
        for loc, _, v in groups(check(d), {i + 1: u.pad(i + 1) for i in range(len(C.LOCS))}):
            put(loc, 'sens', v - 1 if v > 1 else v + 1)
            put(loc, 'sens', v)
    wrong, s = [], u.state()
    if s['kit'] != d['kit']['number']:
        raise C.SpadError('the kit changed to %d while it was written: do not save' % s['kit'])
    for loc, fields in check(d).items():
        now = u.pad(loc)
        wrong += ['%s %s is %s, wanted %s' % (C.LOCS[loc - 1], f, shown(f, now[f]), shown(f, v)) for f, v in fields.items() if now[f] != v]
    if wrong:
        raise C.SpadError('NOT as the file has it, do not save:\n  ' + '\n  '.join(wrong))
    return done


def load(path):
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError) as e:
        raise C.SpadError('%s: %s' % (path, e))


def dump(d):
    """The file's text: a line per location."""
    row = lambda v: json.dumps(v, ensure_ascii=False)
    return ('{\n "format": %s, "version": %d,\n "kit": %s,\n "locations": {\n' % (row(d['format']), d['version'], row(d['kit'])) +
            ',\n'.join('  %s: %s' % (row(k), row(v)) for k, v in d['locations'].items()) + '\n }\n}\n')


def main(u, verb, path, dry=False, out=print):
    """spadctl.py backup FILE | restore FILE [--dry-run]"""
    if verb == 'backup':
        d = read(u)
        try:
            with open(path, 'x', encoding='utf-8') as f:
                f.write(dump(d))
        except FileExistsError:
            raise C.SpadError('%s is there already: not overwritten' % path)
        out('kit %d %s: %d locations to %s' % (d['kit']['number'], d['kit']['name'], len(d['locations']), path))
        return
    d = load(path)
    if dry:
        changes = plan(u, d)
        out('\n'.join(describe(changes) + ['%d changes, nothing written (dry run)' % len(changes)]))
        return
    changes = write(u, d)
    out('\n'.join(describe(changes) + ['%d changes written and every field of the file read back as it is there' % len(changes)]))
    if changes:
        out(SAVE_STEPS)
