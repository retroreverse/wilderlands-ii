"""Merge the verified shards into the three code translation units of the link.

The target's CODE section shows three module contributions (each ends at a
DWORD-aligned address, two of them after a zero tail):

    W2A  0x40115c-0x40f878    W2B  0x40f878-0x41618c    W2C  0x41618c-0x419b1c

A shard covers a contiguous address range, but its functions are not in
address order and the shards name the same storage and routines with their
own types.  For each unit this tool

  * expands each shard with the C preprocessor (macros and common.h);
  * prefixes the file-scope names of a shard (pNN_) so shards can share a unit;
  * turns each external declaration into a type (`typedef ... pNN_x_t;`) and
    a view of the one canonical symbol at its address
    (`#define pNN_x (*(pNN_x_t *)&d_0041d694)`), the address being solved from
    the shard's own object and the target (solve.py);
  * writes the functions in address order, each under the `-k` state it had.

Nothing but C is written; the compiler's output is checked against the target
function by function in verify_units().
"""
from pathlib import Path
import json
import re
import subprocess
import sys

import pefile

from omf import read_obj
import solve as solver
import tools

HERE = tools.HERE
UNITS = [('W2A', 0x40115c, 0x40f878), ('W2B', 0x40f878, 0x41618c),
         ('W2C', 0x41618c, 0x419b1c)]
MODULE = (0x40115c, 0x419b1c)
# Source adjustments the merged form needs, by function.
#
# sub_00414B37: part08 declares the cell of `usaptr` as a `volatile` variable
# so that the compiler keeps the address of the next most used object in a
# register instead.  An import's cell cannot be declared volatile, so the unit
# states the same preference the way the shards do elsewhere: a reference-only
# expression, which emits no instruction.
ADJUST = {
    'sub_00414B37': [(' p08_g_41d69c=p08_g_41d690+i*0x1a8;',
                      ' p08_g_41d69c=p08_g_41d690+i*0x1a8; (void)p08_g_41d69c;')],
}
# Strings a shard copies as a dword and a tail: {address of the tail: the string}.
# The unit defines the one string and names the tail as an offset in it.
STRING_TAILS = {0x41bd0c: 0x41bd08, 0x41bd28: 0x41bd24, 0x41bd34: 0x41bd30,
                0x41bd40: 0x41bd3c, 0x41bdc0: 0x41bdbc, 0x41bdd4: 0x41bdd0}
# Fields and elements the shards name by address inside one array: {address: its array}.
# A shard's index over such an address (`g_41de44[which][i + 1]`, stride 100) is a
# member of the array's record; see STORED in data.py for the records.
INTERIOR = {0x41de1c: 0x41ddfc, 0x41de24: 0x41ddfc, 0x41de28: 0x41ddfc, 0x41de44: 0x41ddfc,
            0x42a1a0: 0x42a180}
INTERIOR.update({va: 0x42a14c for va in range(0x42a150, 0x42a174, 4)})
# The partial record views of the shards, by shard number (0: common.h, which each includes).
# A view becomes the record type of WLDREC.H, and its members take the names they have there.
# (view, record, {member of the view: member of the record}, what stands before the member)
ANY = r'(?:->|\.)'
RECORDS = {
    0: [('WLD_PLAYER_PREFIX', 'wld_player', dict(field_084='level', field_0fc='max_hits'), ANY)],
    1: [('PART01_RECORD', 'wld_player', dict(field_140='blind'), ANY),
        ('PART01_LIST88', 'wld_item', dict(a='charges', b='damage', c='kind'),
         r'\(\(PART01_LIST88 \*\)g_42a180\)\[[^;,]*\]\.'),
        ('PART01_LIST100', 'wld_monster', dict(a='hits', b='armor_class', c='experience'), r'\]\.')],
    2: [('PLAYER', 'wld_player', dict(carried='items', amounts='charges', carried_count='item_count',
                                      equipped='weapon', selected='armor'),
         r'\(\(PLAYER \*\)g_41d694\)->')],
    3: [('PART03_PLAYER', 'wld_player', dict(
        f64='hits', f68='last_exit', f6c='strength', f70='dexterity', f74='charisma', f8c='gold',
        ffc='max_hits', f100='armor', f104='make_mode', f108='in_game'), ANY)],
    4: [('P04_PLAYER', 'wld_player', dict(
        f_64='hits', f_78='constitution', f_7c='intelligence', f_80='wisdom', f_fc='max_hits',
        f_108='in_game', f_138='invisible', f_13c='sees_invisible', f_140='blind', f_148='race',
        f_18c='light'), ANY)],
    5: [('SESSION05', 'wld_user', dict(mode='substt'), ANY),
        ('PLAYER05', 'wld_player', dict(item='items', kind='class_id'), ANY),
        ('ITEM05', 'wld_item', dict(f40='no_mage', f44='no_cleric', f48='no_druid', f4c='no_ranger',
                                    f50='no_thief', f54='no_warrior'), r'\]\.'),
        ('TEXT05', 'wld_item_record', dict(
            f50='no_mage', f54='no_cleric', f58='no_druid', f5c='no_ranger', f60='no_thief',
            f64='no_warrior'), r'->'),
        ('RECORD05', 'wld_player', dict(value='hits', hidden='prompt_off'), r'\]\.')],
    6: [('WL_AREA', 'wld_item', dict(
        v20='charges', v24='damage', v28='kind', v2c='value', v30='attribute', v34='invoked_by',
        v38='becomes', v3c='modifier', v40='no_mage', v44='no_cleric', v48='no_druid',
        v4c='no_ranger', v50='no_thief', v54='no_warrior'), r'g_42a180\[[^;=]*\]\.'),
        ('WL_ITEM', 'wld_monster', dict(
            v20='hits', v24='armor_class', v28='damage', text='attack', v40='alignment',
            v44='experience', v48='gold', v4c='items[0]', v50='items[1]', v54='items[2]',
            v58='items[3]', v5c='items[4]', v60='items[5]'), r'g_41ddfc\[[^;=]*\]\.'),
        ('WL_CONDITION', 'wld_player', dict(condition='alignment'), ANY)],
    7: [('P07', 'wld_player', dict(a='strength', b='dexterity', c='charisma', d='constitution',
                                   e='intelligence', f='wisdom', hp='level'), r'player07->')],
    8: [('P08', 'wld_player', dict(
        balance='gold', values='charges', count='item_count', equipped='weapon', selected='armor',
        flag='invisible', rate='sees_invisible', value='blind', limit='shield'), ANY)],
    9: [('Player09', 'wld_player', dict(
        name='userid', gap1='name', place='room', health='hits', f068='last_exit', f06c='strength',
        f070='dexterity', f074='charisma', f078='constitution', f07c='intelligence', f080='wisdom',
        f084='level', value88='experience', f08c='gold', counts='charges', f0f0='item_count',
        f0f4='weapon', textf8='pronoun', maximum='max_hits', f100='armor', f148='race',
        text14c='home', text15b='class_name', text16a='god', f178='alignment', f17c='look_message',
        f180='class_id', f184='bank_gold'), r'(?:g_41d69[48]_alias|\(\*player\))->')],
    10: [('P10_MONSTER', 'wld_monster', dict(health='hits', weapon1='items[0]', weapon2='items[1]'),
          r'\]\.'),
         ('P10_ITEM', 'wld_item', {}, ANY)],
    12: [('P12_PLAYER', 'wld_player', dict(
        title='room', hp='hits', f68='last_exit', f6c='strength', stat='dexterity', f74='charisma',
        lives='constitution', f88='experience', f8c='gold', counts='charges', nitems='item_count',
        equipped='weapon', maxhp='max_hits', disguise='invisible', role='class_id',
        busy='theft_guard', flag19c='prompt_off', flag1a0='auto_combat', flag1a4='combat_target'),
          ANY)],
}
# The tags and members of WLDREC.H: a shard's own declarations must not rename them.
RECORD_TEXT = re.sub(r'/\*.*?\*/', '', (HERE / 'WLDREC.H').read_text(), flags=re.S)
RECORD_NAMES = set(re.findall(r'(\w+)(?:\[\w+\])?(?=[;,])', RECORD_TEXT)
                   + re.findall(r'^struct (\w+)', RECORD_TEXT, re.M))
KEYWORDS = set('''auto break case char const continue default do double else enum extern
float for goto if int long register return short signed sizeof static struct switch typedef
union unsigned void volatile while __cdecl _cdecl cdecl __stdcall _stdcall __import _import
__export _export __declspec dllimport dllexport __pascal pascal __fastcall __abs__ __far
__near __int64 __asm defined pragma option pack push pop'''.split())
TOKEN = re.compile(r'/\*.*?\*/|//[^\n]*|"(?:[^"\\\n]|\\.)*"|\'(?:[^\'\\\n]|\\.)*\'|'
                   r'[A-Za-z_]\w*|\d[\w.]*|\s+|.', re.S)
IDENT = re.compile(r'[A-Za-z_]\w*\Z')


def tokens(text):
    return TOKEN.findall(text)


def split_items(text):
    """Top-level items: ('pragma', text), ('func', text, name, header), ('decl', text)."""
    items, cur, depth = [], [], 0
    toks = tokens(text)
    i = 0

    def flush(kind):
        body = ''.join(cur).strip()
        cur.clear()
        if body:
            items.append([kind, body])

    line_start = True
    while i < len(toks):
        t = toks[i]
        if depth == 0 and line_start and t == '#':
            flush('decl')
            j = i
            while j < len(toks) and '\n' not in toks[j]:
                j += 1
            items.append(['pragma', ''.join(toks[i:j]).strip()])
            i = j
            continue
        if t.isspace():
            if '\n' in t:
                line_start = True
            cur.append(t)
            i += 1
            continue
        line_start = False
        cur.append(t)
        if t == '{':
            depth += 1
        elif t == '}':
            depth -= 1
            if depth == 0:
                text_so_far = ''.join(cur)
                head = text_so_far[:text_so_far.index('{')]
                code = re.sub(r'/\*.*?\*/', '', head, flags=re.S).rstrip()
                if code.endswith(')'):
                    flush('func')
        elif t == ';' and depth == 0:
            flush('decl')
        i += 1
    flush('decl')
    for item in items:
        if item[0] == 'func':
            head = item[1][:item[1].index('{')]
            code = re.sub(r'/\*.*?\*/', '', head, flags=re.S)
            name = re.search(r'([A-Za-z_]\w*)\s*\(', code).group(1)
            item += [name, head.strip()]
    return items


def depth0_identifiers(text):
    out, depth = [], 0
    for t in tokens(text):
        if t == '{':
            depth += 1
        elif t == '}':
            depth -= 1
        elif depth == 0 and IDENT.match(t):
            out.append(t)
    return out


def rename(text, table):
    return ''.join(table.get(t, t) for t in tokens(text))


def record_types(number, text):
    """The shard's text with its partial views replaced by the records of WLDREC.H."""
    for view, record, members, before in RECORDS[0] + RECORDS.get(number, []):
        body = r'typedef\s+struct(?:\s+%s)?\s*\{[^{}]*\}\s*%s\s*;' % (view, view)
        text, count = re.subn(body, 'typedef struct %s %s;' % (record, view), text)
        assert count == 1, (number, view, count)
        if members:
            text = re.sub(r'(%s)(%s)\b' % (before, '|'.join(members)),
                          lambda m: m.group(1) + members[m.group(2)], text)
    return text


class Shard:
    def __init__(self, number, solved, world):
        self.n = number
        self.prefix = 'p%02d_' % number
        self.world = world
        name = 'part%02d' % number
        source = subprocess.run(
            ['cpp', '-P', '-C', '-undef', '-nostdinc', '-x', 'c', '-w',
             '-I', str(tools.SRC), str(tools.SRC / (name + '.c'))],
            check=True, text=True, stdout=subprocess.PIPE).stdout
        source = record_types(number, source)
        self.functions = {fn[1:]: va for fn, va, _ in solved['functions']}
        self.externs = {}
        for sym, va in solved['externs'].items():
            self.externs[sym[1:] if sym.startswith('_') else sym] = va
        items = split_items(source)
        scope = set()
        for item in items:
            if item[0] == 'decl':
                scope.update(tokens(item[1]) if re.search(r'\benum\b', item[1])
                             else depth0_identifiers(item[1]))
        # a shard's own name that is also an import's name would hide the import
        scope.update(set(tokens(source)) & world.import_names)
        scope = {t for t in scope if IDENT.match(t)} - KEYWORDS - set(self.functions)
        scope -= RECORD_NAMES - set(self.externs)
        table = {t: self.prefix + t for t in scope}
        self.preamble, self.bodies = [], {}
        frame = '-k-'
        for item in items:
            if item[0] == 'pragma':
                m = re.fullmatch(r'#\s*pragma\s+option\s+(-k-?)', item[1])
                if m:
                    frame = m.group(1)
                else:
                    self.preamble.append(item[1])
            elif item[0] == 'func':
                assert item[2] in self.functions, (name, item[2])
                self.bodies[item[2]] = (frame, rename(item[1], table), rename(item[3], table))
            else:
                self.preamble.extend(self.declaration(item[1], table))
        missing = set(self.functions) - set(self.bodies)
        assert not missing, (name, missing)

    def declaration(self, text, table):
        declared = [t for t in dict.fromkeys(depth0_identifiers(text)) if t in self.externs]
        if not declared:
            return [rename(text, table)]
        imported = bool(re.search(r'\b__import\b|__declspec\s*\(\s*dllimport\s*\)', text))
        local = dict(table)
        for name in declared:
            local[name] = self.prefix + name + '_t'
        body = rename(text, local)
        body = re.sub(r'__declspec\s*\(\s*dllimport\s*\)|\b__import\b', '', body)
        body, count = re.subn(r'\bextern\b', 'typedef', body, count=1)
        if not count:
            body = 'typedef ' + body
        out = [body]
        for name in declared:
            out.append('#define %s%s %s' % (
                self.prefix, name,
                self.world.view(self.externs[name], self.prefix + name + '_t', imported)))
        return out


class World:
    """Canonical names for every address the shards refer to."""

    def __init__(self):
        self.pe = pefile.PE(str(tools.TARGET))
        self.base = self.pe.OPTIONAL_HEADER.ImageBase
        imports = json.loads((HERE / 'probe/IMPORTS.JSON').read_text())
        self.thunk = {int(k, 16): v for k, v in imports['thunk'].items()}
        self.iat = {int(k, 16): v for k, v in imports['iat'].items()}
        self.functions = {}
        self.import_names = {self.cname(name) for _, name in
                             list(self.thunk.values()) + list(self.iat.values())}
        self.used = None
        self.data_refs = set()
        layout = HERE / 'DATA.JSON'
        self.objects = json.loads(layout.read_text()) if layout.exists() else None

    @staticmethod
    def cname(import_name):
        return import_name[1:] if import_name.startswith('_') else import_name

    def locate(self, va):
        """(symbol, offset) of a module data address."""
        start = STRING_TAILS.get(va, INTERIOR.get(va, va))
        return 'd_%08x' % start, va - start

    def view(self, va, type_name, imported):
        if va in self.functions:
            self.used.add(('func', self.functions[va]))
            return '(*(%s *)&%s)' % (type_name, self.functions[va])
        if va in self.thunk:
            dll, name = self.thunk[va]
            self.used.add(('thunk', self.cname(name), dll))
            return '(*(%s *)&%s)' % (type_name, self.cname(name))
        if va in self.iat:
            dll, name = self.iat[va]
            self.used.add(('iat', self.cname(name), dll))
            # TLINK32 gives a field that names an `__import` symbol the address
            # of the import's cell.  A shard variable at the cell holds the
            # import's address; a shard's `__import` object is the import.
            if imported:
                return '(*(%s *)&%s)' % (type_name, self.cname(name))
            return '((%s)&%s)' % (type_name, self.cname(name))
        section = next(s for s in self.pe.sections if s.Name.startswith(b'DATA'))
        low = self.base + section.VirtualAddress
        assert low <= va < low + section.Misc_VirtualSize, hex(va)
        symbol, delta = self.locate(va)
        self.data_refs.add(va - delta)
        self.used.add(('data', symbol))
        if delta:
            return '(*(%s *)((char *)%s + %d))' % (type_name, symbol, delta)
        return '(*(%s *)&%s)' % (type_name, symbol)


def build_sources():
    solved = json.loads((HERE / 'probe/SOLVE.JSON').read_text())
    world = World()
    for part in solved.values():
        for name, va, _ in part['functions']:
            world.functions[va] = name[1:]
    sizes = {va: size for part in solved.values() for _, va, size in part['functions']}
    report = {}
    every = {}
    for unit, low, high in UNITS:
        world.used = set()
        shards = []
        for number in range(1, 13):
            part = solved['part%02d' % number]
            if any(low <= va < high for _, va, _ in part['functions']):
                shards.append(Shard(number, part, world))
        order = sorted((va, s, name) for s in shards for name, va in s.functions.items()
                       if low <= va < high)
        defined = {name for _, _, name in order}
        lines = ['/* %s.C: generated by merge.py.  Do not edit.' % unit,
                 ' * Module code 0x%x-0x%x of the target, %d functions from %s,' % (
                     low, high, len(order), ', '.join('part%02d' % s.n for s in shards)),
                 ' * in address order.  Names prefixed pNN_ are a shard\'s own view of a',
                 ' * canonical symbol; see merge.py. */']
        for kind, name, *rest in sorted(world.used):
            if kind == 'func' and name not in defined:
                lines.append('extern void %s();' % name)
            elif kind == 'thunk':
                call = '__stdcall ' if rest[0].upper().startswith('KERNEL32') else ''
                lines.append('extern void %s%s();' % (call, name))
            elif kind == 'iat':
                lines.append('extern __import char %s[];' % name)
            elif kind == 'data':
                lines.append('extern char %s[];' % name)
        for s in shards:
            lines.append('\n/* ---- part%02d: types and views ---- */' % s.n)
            lines.extend(s.preamble)
        lines.append('\n/* ---- functions of this unit ---- */')
        for va, s, name in order:
            lines.append(s.bodies[name][2] + ';')
        frame = None
        for va, s, name in order:
            state, body, _ = s.bodies[name]
            if state != frame:
                lines.append('#pragma option ' + state)
                frame = state
            lines.append('/* 0x%x, part%02d */' % (va, s.n))
            for before, after in ADJUST.get(name, ()):
                assert body.count(before) == 1, name
                body = body.replace(before, after)
            lines.append(body)
        report[unit] = dict(functions=[(name, va, sizes[va]) for va, _, name in order],
                            lines=lines, defined=defined)
        for s in shards:
            every[s.n] = s
    (HERE / 'UNITS.JSON').write_text(json.dumps(
        dict(units={u: dict(functions=r['functions']) for u, r in report.items()},
             data_refs=sorted(world.data_refs)), indent=1))
    # The first module object carries the module's data: it reads the data
    # declarations in place of plain externs and ends with the definitions.
    import data
    first = UNITS[0][0]
    print('data:', data.generate(world, every, report[first]['defined']))
    for unit, r in report.items():
        lines = r['lines']
        if unit == first:
            lines = [l for l in lines if not re.fullmatch(r'extern char d_[0-9a-f]{8}\[\];', l)]
            lines.insert(4, '#include "WDATA.H"')
        lines.insert(4, '#include "WLDREC.H"')
        if unit == first:
            lines += ['', '/* ---- module data ---- */', '#include "WDATA.C"']
        (HERE / (unit + '.C')).write_text('\n'.join(lines) + '\n')
    import polish
    polish.apply()
    return report, world


def compile_units():
    for unit, _, _ in UNITS:
        out = tools.bcc32(HERE / (unit + '.C'), HERE / (unit + '.OBJ'), ['-w-'])
        errors = [l for l in out.splitlines() if l.startswith('Error')]
        print(unit, 'compiled', 'errors', len(errors))


def verify_data(obj, bases, world, names):
    """The first unit's DATA and BSS contributions against the target."""
    import data as layout
    pe, base = world.pe, world.base
    image = pe.get_memory_mapped_image()
    bad = 0
    for k, s in obj['segments'].items():
        if s['class_name'] == 'BSS':
            want = layout.BSS[1] - layout.BSS[0]
            print('BSS bytes 0x%x, wanted 0x%x' % (s['size'], want))
            bad += s['size'] != want
            for name, (ps, off) in obj['publics'].items():
                if ps == k and re.fullmatch(r'_d_[0-9a-f]{8}', name) and \
                        int(name[3:], 16) != layout.BSS[0] + off:
                    bad += 1
                    print('BSS object', name, 'at 0x%x' % (layout.BSS[0] + off))
        if s['class_name'] != 'DATA':
            continue
        low, high = layout.INIT
        mine = bytearray(s['data'])
        fields = set()
        for f in obj['fixups']:
            if f['segment'] != k:
                continue
            at = f['offset']
            add = int.from_bytes(mine[at:at + 4], 'little') + f['displacement']
            if f['target_method'] == 2:
                sym = f['target']
                if sym.startswith('_sub_'):
                    target = int(sym[5:], 16)
                elif re.fullmatch(r'_d_[0-9a-f]{8}', sym):
                    target = int(sym[3:], 16)
                else:
                    target = names[sym]['thunk']
            else:
                target = bases[f['target']]
            assert f['absolute']
            fields.add(low + at)
            mine[at:at + 4] = ((target + add) & 0xffffffff).to_bytes(4, 'little')
        orig = bytes(image[low - base:high - base])
        differ = sum(a != b for a, b in zip(mine, orig)) + abs(len(mine) - len(orig))
        highlow = {base + e.rva for b in pe.DIRECTORY_ENTRY_BASERELOC for e in b.entries
                   if e.type == 3 and low <= base + e.rva < high}
        print('DATA bytes 0x%x, wanted 0x%x, differing %d, relocated cells %d of %d' % (
            len(mine), high - low, differ, len(fields), len(highlow)))
        if differ:
            first = next((i for i in range(min(len(mine), len(orig))) if mine[i] != orig[i]), None)
            print(' first difference at', hex(low + first) if first is not None else 'end')
        bad += bool(differ) + (fields != highlow)
        for name, (ps, off) in obj['publics'].items():
            if ps == k and re.fullmatch(r'_d_[0-9a-f]{8}', name) and int(name[3:], 16) != low + off:
                bad += 1
                print('DATA object', name, 'at 0x%x' % (low + off))
    return bad


def verify_units(world=None):
    """Every function of every unit against the target, fixups resolved."""
    world = world or World()
    report = json.loads((HERE / 'UNITS.JSON').read_text())['units']
    pe, base = world.pe, world.base
    highlow = {base + e.rva for b in pe.DIRECTORY_ENTRY_BASERELOC for e in b.entries if e.type == 3}
    names = {}
    for va, (dll, name) in world.thunk.items():
        names.setdefault(name, {})['thunk'] = va
    for va, (dll, name) in world.iat.items():
        names.setdefault(name, {})['iat'] = va
    bad = total = 0
    for unit, low, high in UNITS:
        import polish
        obj = polish.original_object(read_obj(HERE / (unit + '.OBJ')))
        seg = next(k for k, s in obj['segments'].items() if s['class_name'] == 'CODE')
        data = obj['segments'][seg]['data']
        for k, s in obj['segments'].items():
            assert k == seg or s['size'] == 0 or unit == UNITS[0][0], (unit, s['name'], s['size'])
        offsets = {name: off for name, (s, off) in obj['publics'].items() if s == seg}
        import data as layout
        bases = {seg: low}
        for k, s in obj['segments'].items():
            if s['class_name'] == 'DATA':
                bases[k] = layout.INIT[0]
            elif s['class_name'] == 'BSS':
                bases[k] = layout.BSS[0]
        if unit == UNITS[0][0]:
            bad += verify_data(obj, bases, world, names)
        cursor = 0
        fixups = sorted((f for f in obj['fixups'] if f['segment'] == seg), key=lambda f: f['offset'])
        for name, va, size in report[unit]['functions']:
            total += 1
            off = offsets['_' + name]
            problems = []
            if off != va - low:
                problems.append('at 0x%x, wanted 0x%x' % (off, va - low))
            orig = pe.get_data(va - base, size)
            mine = bytearray(data[off:off + size])
            fields = set()
            for f in fixups:
                if not off <= f['offset'] < off + size:
                    continue
                at = f['offset'] - off
                add = int.from_bytes(mine[at:at + 4], 'little') + f['displacement']
                if f['target_method'] == 2:
                    sym = f['target']
                    if sym[1:] in [n for n, _, _ in sum((u['functions'] for u in report.values()), [])]:
                        target = int(sym[5:], 16)
                    elif re.fullmatch(r'_d_[0-9a-f]{8}', sym):
                        target = int(sym[3:], 16)
                    elif sym in names:
                        kinds = names[sym]
                        target = kinds.get('iat' if f['absolute'] else 'thunk',
                                           next(iter(kinds.values())))
                        if f['absolute'] and 'thunk' in kinds and 'iat' in kinds:
                            want = int.from_bytes(orig[at:at + 4], 'little')
                            target = kinds['thunk'] if want - add == kinds['thunk'] else kinds['iat']
                    else:
                        problems.append('unknown symbol ' + sym)
                        continue
                    value = target + add
                else:
                    value = bases[f['target']] + add
                if f['absolute']:
                    fields.add(va + at)
                else:
                    value -= va + at + 4
                mine[at:at + 4] = (value & 0xffffffff).to_bytes(4, 'little')
            if bytes(mine) != orig:
                first = next(i for i in range(size) if mine[i] != orig[i])
                problems.append('%d bytes differ, first at +0x%x' % (
                    sum(a != b for a, b in zip(mine, orig)), first))
            expected = {r for r in highlow if va <= r < va + size}
            if fields != expected:
                problems.append('HIGHLOW fields differ: %d vs %d' % (len(fields), len(expected)))
            if problems:
                bad += 1
                print(unit, name, problems)
        end = len(data)
        print(unit, 'object code bytes 0x%x, span 0x%x' % (end, high - low))
    print('functions', total, 'differing', bad)
    return bad


if __name__ == '__main__':
    if '--verify-only' not in sys.argv:
        build_sources()
        compile_units()
    raise SystemExit(1 if verify_units() else 0)
