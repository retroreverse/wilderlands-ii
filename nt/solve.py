"""Solve the address of every external a shard object names.

Each shard is a verified match of its span of the target CODE section, so an
OMF fixup field and the target's bytes at the same place give the address of
the symbol the field names.  Fails if a symbol solves to two addresses or a
function body differs from the target outside its fixup fields.
"""
from pathlib import Path
import json
import re

import pefile

from omf import read_obj
import tools


def load_target():
    pe = pefile.PE(str(tools.TARGET))
    base = pe.OPTIONAL_HEADER.ImageBase
    return pe, base


def solve(obj_path, pe, base):
    obj = read_obj(obj_path)
    code = [k for k, s in obj['segments'].items() if s['class_name'] == 'CODE']
    assert len(code) == 1, obj['segments']
    seg = code[0]
    data = obj['segments'][seg]['data']
    funcs = sorted((off, name) for name, (s, off) in obj['publics'].items() if s == seg)
    va_of = {}
    for off, name in funcs:
        m = re.fullmatch(r'_sub_([0-9A-Fa-f]{8})', name)
        assert m, name
        va_of[name] = int(m.group(1), 16)
    bounds = [(off, name) for off, name in funcs] + [(len(data), None)]
    spans = {}
    for (off, name), (end, _) in zip(bounds, bounds[1:]):
        spans[name] = (off, end)
    externs = {}
    problems = []
    fix = sorted((f for f in obj['fixups'] if f['segment'] == seg), key=lambda f: f['offset'])
    for name, (off, end) in spans.items():
        va = va_of[name]
        orig = pe.get_data(va - base, end - off)
        mine = bytearray(data[off:end])
        for f in fix:
            if not off <= f['offset'] < end:
                continue
            at = f['offset'] - off
            add = int.from_bytes(mine[at:at + 4], 'little') + f['displacement']
            want = int.from_bytes(orig[at:at + 4], 'little')
            if not f['absolute']:
                want = (want + va + at + 4) & 0xffffffff
            if f['target_method'] == 2:
                value = (want - add) & 0xffffffff
                sym = f['target']
                if sym in va_of:
                    if va_of[sym] != value:
                        problems.append((name, at, sym, hex(value)))
                elif externs.setdefault(sym, value) != value:
                    problems.append((name, at, sym, hex(value), hex(externs[sym])))
            else:
                # Same-segment field (switch table or label): offset in object.
                local = va - off + add
                if local != want:
                    problems.append((name, at, 'segment', hex(want), hex(local)))
            mine[at:at + 4] = orig[at:at + 4]
        if bytes(mine) != orig:
            diff = sum(a != b for a, b in zip(mine, orig))
            problems.append((name, 'body', diff))
    return dict(functions=[(name, va_of[name], spans[name][1] - spans[name][0]) for _, name in funcs],
                externs=externs, problems=problems,
                other_segments={s['name']: s['size'] for k, s in obj['segments'].items() if k != seg})


if __name__ == '__main__':
    pe, base = load_target()
    out = {}
    for i in range(1, 13):
        n = 'part%02d' % i
        r = solve(tools.HERE / 'probe' / (n + '.OBJ'), pe, base)
        out[n] = r
        print(n, len(r['functions']), 'functions', len(r['externs']), 'externs',
              'problems', r['problems'][:6], r['other_segments'])
    (tools.HERE / 'probe' / 'SOLVE.JSON').write_text(json.dumps(out, indent=1))
