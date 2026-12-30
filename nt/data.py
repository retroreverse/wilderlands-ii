"""Write the module's data as typed C (WDATA.H / WDATA.C).

DATA section of the target:

    0x41b000-0x41b0c8  C0D32.OBJ startup data (Borland object)
    0x41b0c8-0x41d388  initialised module data          -> WDATA.C
    0x41d388-0x41d4fc  runtime library data (CW32MTI.LIB)
    0x41d4fc-0x434d60  uninitialised module data        -> WDATA.C
    0x434d60-          runtime library BSS

Objects start at every address the code or a relocated cell names.  Text is
written as string literals, relocated cells name their targets, objects the
shards declare take the declared type when it describes the bytes
(typed_data.py).  WDATA.C is included by W2A.C, the first module object,
which therefore carries the module's DATA and BSS contributions.
"""
from pathlib import Path
import json
import re

import pefile

import merge
import tools
import typed_data

HERE = tools.HERE
INIT = (0x41b0c8, 0x41d388)
BSS = (0x41d4fc, 0x434d60)

# The two record tables, the word table and the pointers to player records of the uninitialised
# data.  The loaders sub_00410666 (monsters) and sub_0041056C (items) of part06 store every member.
# Each table fills its storage exactly: 500 * 100 and 500 * 88 bytes, 10 * 4 bytes.
RECORDS = 'WLDREC.H'
STORED = """
extern struct wld_monster d_0041ddfc[500];
extern struct wld_item d_0042a180[500];
extern long d_0042a14c[10];
extern struct wld_player *d_0041d690;
extern struct wld_player *d_0041d694;
extern struct wld_player *d_0041d698;
extern struct wld_player *d_0041d6a0;
extern struct wld_room *d_0041d6a4;
extern struct wld_room *d_0041d6a8;
extern struct wld_room *d_0041d6ac;
extern struct wld_room *d_0041d6b0;
extern struct wld_room *d_0041d6b4;
extern struct wld_item_record *d_0041d6c4;
extern struct wld_item_record *d_0041d6c8[2];
"""


def stored_object(unit, stored, start, end):
    """The object STORED declares at an address; it must fill its storage."""
    name = 'd_%08x' % start
    if name not in stored.decls:
        return False
    kind = stored.decls[name][0]
    size = typed_data.size_of(kind, 1)
    assert size == end - start, (name, size, end - start)
    base = typed_data.element(kind)
    if base[0] == 'struct':
        unit.need_struct(base[1], 1)
    unit.keep([typed_data.Bss(name, start, size, kind)])
    return True


def generate(world, shards, defined_in_first):
    """world: merge.World; shards: {number: Shard}; defined_in_first: functions W2A defines."""
    pe, base = world.pe, world.base
    image = pe.get_memory_mapped_image()

    def get(a, b):
        return bytes(image[a - base:b - base])

    cells = sorted(base + e.rva for block in pe.DIRECTORY_ENTRY_BASERELOC
                   for e in block.entries if e.type == 3 and INIT[0] <= base + e.rva < INIT[1])
    points = set(json.loads((HERE / 'UNITS.JSON').read_text())['data_refs'])
    relocs = {}
    for cell in cells:
        value = int.from_bytes(get(cell, cell + 4), 'little')
        if value in world.functions:
            name = world.functions[value]
            decl = None if name in defined_in_first else 'extern void %s();' % name
            relocs[cell] = typed_data.Target('code', name, decl)
        elif value in world.thunk:
            name = world.cname(world.thunk[value][1])
            relocs[cell] = typed_data.Target('code', name, 'extern void %s();' % name)
        else:
            assert INIT[0] <= value < BSS[1], (hex(cell), hex(value))
            relocs[cell] = typed_data.Target('data', value)
            points.add(value)
    points |= {INIT[0], BSS[0]}

    # Types the shards declare for each address (their views, renamed dNN_).
    db = typed_data.TypeDB(int_size=4, default_pack=4)
    hints_at = {}
    for number, shard in sorted(shards.items()):
        text = '\n'.join(shard.preamble)
        text = re.sub(r'\bp%02d_' % number, 'd%02d_' % number, text)
        text = '\n'.join(l for l in text.split('\n') if not l.startswith('#define'))
        db.read(text)
        for name, va in shard.externs.items():
            kind = db.typedefs.get('d%02d_%s_t' % (number, name))
            if kind is not None and INIT[0] <= va < BSS[1]:
                hints_at.setdefault(va, [])
                if kind not in hints_at[va]:
                    hints_at[va].append(kind)

    # A string's first dword is declared as a number; the object is the string.
    for va in set(merge.STRING_TAILS.values()):
        hints_at.pop(va, None)

    def hints(va):
        return typed_data.order_hints(hints_at.get(va, []))

    def outside(va):
        raise AssertionError('address outside the module data: %x' % va)

    program = typed_data.Program(get, relocs, lambda va: 'd_%08x' % va, outside)
    records = re.sub(r'/\*.*?\*/', '', (HERE / RECORDS).read_text(), flags=re.S)
    known = set(re.findall(r'^struct \w+(?= \{)', records, re.M))
    unit = typed_data.Unit(program, pack=1, known_types=known)
    ordered = sorted(p for p in points if INIT[0] <= p < INIT[1]) + [INIT[1]]
    for start, end in zip(ordered, ordered[1:]):
        unit.add('d_%08x' % start, start, end, hints(start))
    first_bss = len(unit.atoms)
    ordered = sorted(p for p in points if BSS[0] <= p < BSS[1]) + [BSS[1]]
    stored = typed_data.TypeDB(int_size=4, default_pack=1)
    stored.read(records + STORED)
    for start, end in zip(ordered, ordered[1:]):
        if stored_object(unit, stored, start, end):
            continue
        unit.add_bss('d_%08x' % start, start, end, hints(start))
    stray = sorted(p for p in points if not (INIT[0] <= p < INIT[1] or BSS[0] <= p < BSS[1]))
    assert not stray, [hex(p) for p in stray]

    text = unit.render(['/* WDATA.C: generated by data.py.  Do not edit.',
                        ' * Module data 0x%x-0x%x and uninitialised data 0x%x-0x%x of the target.'
                        % (INIT + BSS),
                        ' * Each object is named for its address. */'])
    types = unit.types()
    defined = {atom.name for atom in unit.atoms}
    # declarations the header gives are not repeated before the definitions
    body = [line for line in text.split('\n')
            if line not in types and not (line.startswith('extern ') and
                                          re.search(r'\b(d_[0-9a-f]{8})\b', line) and
                                          re.search(r'\b(d_[0-9a-f]{8})\b', line).group(1) in defined)]
    marker = unit.atoms[first_bss].define(unit)
    at = body.index(marker)
    body.insert(at, '\n/* Uninitialised module data. */')
    header = ['/* WDATA.H: generated by data.py.  Do not edit.',
              ' * Types and declarations of the module data objects in WDATA.C. */']
    header += types
    header += [atom.extern(unit) + ';' if not atom.extern(unit).rstrip().endswith(';')
               else atom.extern(unit) for atom in unit.atoms]
    (HERE / 'WDATA.H').write_text('\n'.join(header) + '\n')
    (HERE / 'WDATA.C').write_text('\n'.join(body) + '\n')
    (HERE / 'DATA-TYPES.LOG').write_text(
        'data units written as: ' + typed_data.summary(program) + '\n' +
        '\n'.join(unit.notes) + '\n')
    return typed_data.summary(program)
