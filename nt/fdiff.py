"""Show where a function of a merged unit departs from the target (disassembly)."""
import os
import json, sys
sys.path.insert(0, os.path.join(os.environ.get('RETRO_WORKSPACE', '.'), 'reconstructions/cybertank-nt-decomp/build/whole-dll/vendor'))
import capstone, pefile
from omf import read_obj
import tools, merge
if len(sys.argv) == 1 or sys.argv[1] == '--all':
    different = merge.verify_units()
    print('%d/279 functions match (%d differences)' % (279 - different, different))
    raise SystemExit(1 if different else 0)
import polish
name = sys.argv[1]
name = next((k for k,v in polish.names().items() if v == name), name)
ctx = int(sys.argv[2]) if len(sys.argv) > 2 else 8
rep = json.load(open(tools.HERE / 'UNITS.JSON'))['units']
pe = pefile.PE(str(tools.TARGET))
for unit, low, high in merge.UNITS:
    for n, va, size in rep[unit]['functions']:
        if n != name: continue
        obj = polish.original_object(read_obj(tools.HERE / (unit + '.OBJ')))
        seg = next(k for k, s in obj['segments'].items() if s['class_name'] == 'CODE')
        off = obj['publics']['_' + n][1]
        nxt = min([o for _, (s, o) in obj['publics'].items() if s == seg and o > off] + [obj['segments'][seg]['size']])
        mine = bytes(obj['segments'][seg]['data'][off:nxt]); orig = pe.get_data(va - 0x400000, size)
        fx = {f['offset'] - off: f for f in obj['fixups'] if f['segment'] == seg and off <= f['offset'] < nxt}
        md = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_32)
        def dis(b):
            return [(i.address, i.size, i.mnemonic + ' ' + i.op_str) for i in md.disasm(b, 0)]
        a, b = dis(mine), dis(orig)
        k = 0
        def norm(ins, blob):
            addr, sz, text = ins
            if any(addr <= p < addr + sz for p in fx) or blob[addr] in (0xe8,): return text.split(' ')[0]
            return text
        while k < min(len(a), len(b)) and norm(a[k], mine) == norm(b[k], orig) and a[k][1] == b[k][1]: k += 1
        print(name, 'mine', len(mine), 'orig', size, 'first differing instruction index', k)
        for j in range(max(0, k - ctx), min(max(len(a), len(b)), k + ctx)):
            l = '%04x %s' % (a[j][0], a[j][2]) if j < len(a) else ''
            r = '%04x %s' % (b[j][0], b[j][2]) if j < len(b) else ''
            print('%s %-50s | %s' % ('>' if j == k else ' ', l, r))
