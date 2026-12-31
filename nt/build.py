"""Build wld2.DLL from C with Borland C++ 5.0 (BCC32, IMPLIB, TLINK32).

    python3 build/whole-dll/build.py          regenerate sources, compile, link, compare

merge.py writes and checks the three code units and the typed data they
carry (W2A.C includes WDATA.C).  The link runs TLINK32 under headless Wine on
a private session clock, because the linker stores the DOS date and time of
the link in the PE header.  Nothing is patched after the link.
"""
from pathlib import Path
import datetime
import hashlib
import json
import os
import re
import subprocess
import sys
import time

import pefile

import merge
import tools

HERE = tools.HERE
BC = tools.BC
FAKETIME_LIB = Path.home().joinpath('agent/dedos/research/elwynor-rebuilds/'
                    'ezedmpst/classic/EZEDMPST/libfaketime.so.1')
PREFIX = HERE / 'faketime-prefix'
# The Worldgroup 3.0 SDK's export list for WGSERVER.EXE; read for its order only.
SDK_DEF = Path(os.environ.get('RETRO_WORKSPACE', '.')) / 'research/wg3-x64/lib/wg30/wgserver.def'
OUT = 'wld2.DLL'
IMPORTS = [('WGSERVER.EXE', 'WGS'), ('GALGSBL.dll', 'GSBL')]
OBJECTS = ['W2A', 'W2B', 'W2C']


def import_names(pe, dll):
    return sorted(entry.name.decode() for group in pe.DIRECTORY_ENTRY_IMPORT
                  if group.dll.decode().lower() == dll.lower() for entry in group.imports)


def sdk_order(names):
    """Put the host's imports in the order of the SDK export list.

    TLINK32 breaks ties between import slots by the order of the members in the
    import library, and IMPLIB keeps the order of the DEF file.  The SDK lists
    `_fsdrhd` before `_fsdrft`; an alphabetical DEF swaps their two slots.
    """
    exports = re.findall(r'^\s*(\w+)', SDK_DEF.read_text(errors='replace'), re.M)
    rank = {}
    for i, name in enumerate(exports):
        rank.setdefault(name, i)
    missing = [name for name in names if name not in rank]
    if missing:
        raise RuntimeError('not in the SDK export list: ' + ', '.join(missing))
    return sorted(names, key=rank.get)


def link_time(pe):
    """TLINK32 writes the packed DOS date and time of the link into the PE header."""
    stamp = pe.FILE_HEADER.TimeDateStamp
    date, clock = stamp & 0xffff, stamp >> 16
    return datetime.datetime(1980 + (date >> 9), (date >> 5) & 15, date & 31,
                             clock >> 11, (clock >> 5) & 63, (clock & 31) * 2)


def prepare_link(target):
    for dll, stem in IMPORTS:
        names = import_names(target, dll)
        if stem == 'WGS':
            names = sdk_order(names)
        (HERE / (stem + '.DEF')).write_text(
            '\n'.join(['LIBRARY ' + dll, 'EXPORTS'] +
                      ['    ' + name for name in names]) + '\n')
        (HERE / (stem + '.LIB')).unlink(missing_ok=True)
        tools.tool('IMPLIB.EXE', [stem + '.LIB', stem + '.DEF'], stem + '.LOG')
    (HERE / 'WLD2.DEF').write_text(
        'LIBRARY WLD2\nEXPORTS\n'
        '    _init__wld2=_initialize_wilderlands @1\n'
        '    __DebuggerHookData @2\n')
    objects = [BC / 'LIB/C0D32.OBJ'] + [HERE / (name + '.OBJ') for name in OBJECTS]
    libraries = [BC / 'LIB/CW32MTI.LIB', BC / 'LIB/IMPORT32.LIB']
    libraries += [HERE / (stem + '.LIB') for _, stem in IMPORTS]
    win = tools.win
    (HERE / 'LINK.RSP').write_text(
        '-V3.10 -Tpd -ap -m -L' + win(BC / 'LIB') + ' ' +
        '+'.join(win(p) for p in objects) + ',' + win(HERE / OUT) + ',' +
        win(HERE / 'wld2.MAP') + ',' + '+'.join(win(p) for p in libraries) + ',' +
        win(HERE / 'WLD2.DEF') + '\n')


def link(target):
    when = link_time(target)
    normal = dict(tools.HEADLESS, WINEPREFIX=str(PREFIX), TZ='UTC')
    if not (PREFIX / 'system.reg').exists():
        result = tools.run(['wineboot', '-u'], normal)
        if result.returncode:
            raise RuntimeError(result.stdout[-1200:])
    tools.run(['wineserver', '-k'], normal, 20)
    fake = dict(normal, LD_PRELOAD=str(FAKETIME_LIB),
                FAKETIME=when.strftime('%Y-%m-%d %H:%M:%S'),
                FAKETIME_DONT_FAKE_MONOTONIC='1')
    subprocess.Popen(['wineserver', '-p'], cwd=HERE, env=fake,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True)
    time.sleep(1)
    try:
        (HERE / OUT).unlink(missing_ok=True)
        result = tools.run(['wine', str(BC / 'BIN/TLINK32.EXE'),
                            '@' + tools.win(HERE / 'LINK.RSP')], fake, 120)
        (HERE / 'LINK.LOG').write_text(result.stdout)
        print('TLINK32 exit', result.returncode, 'errors', result.stdout.count('Error:'),
              'warnings', result.stdout.count('Warning:'), 'clock', when)
        if result.returncode:
            raise RuntimeError(result.stdout[-2000:])
    finally:
        tools.run(['wineserver', '-k'], fake, 20)


def compare():
    target = tools.TARGET.read_bytes()
    assert hashlib.sha256(target).hexdigest() == tools.TARGET_SHA
    built = (HERE / OUT).read_bytes()
    pe = pefile.PE(data=target)
    regions = {'headers': (0, pe.OPTIONAL_HEADER.SizeOfHeaders)}
    for s in pe.sections:
        regions[s.Name.rstrip(b'\0').decode()] = (s.PointerToRawData,
                                                   s.PointerToRawData + s.SizeOfRawData)
    result = dict(target_sha256=tools.TARGET_SHA,
                  built_sha256=hashlib.sha256(built).hexdigest(),
                  target_size=len(target), built_size=len(built), regions={})
    total = abs(len(target) - len(built))
    for name, (a, b) in regions.items():
        differ = sum(x != y for x, y in zip(target[a:b], built[a:b])) + \
            max(0, (b - a) - len(built[a:b]))
        first = next((a + i for i, (x, y) in enumerate(zip(target[a:b], built[a:b])) if x != y), None)
        result['regions'][name] = dict(bytes=b - a, differing=differ,
                                       first=hex(first) if first is not None else None)
        total += differ
        print('%-8s %6d bytes, %5d differ%s' % (name, b - a, differ,
                                               ', first at file offset 0x%x' % first if first is not None else ''))
    result['total_differing'] = total
    (HERE / 'RESULT.JSON').write_text(json.dumps(result, indent=1) + '\n')
    print('size', len(built), 'of', len(target), '; sha256', result['built_sha256'])
    print('IDENTICAL' if built == target else 'DIFFERENT: %d bytes' % total)
    return built == target


def main():
    if '--link-only' not in sys.argv:
        merge.build_sources()
        import audit
        audit.verify_sources()
        merge.compile_units()
        if merge.verify_units():
            return 1
    target = pefile.PE(str(tools.TARGET))
    prepare_link(target)
    link(target)
    return 0 if compare() else 1


if __name__ == '__main__':
    raise SystemExit(main())
