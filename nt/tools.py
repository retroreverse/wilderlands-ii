"""Shared paths and the headless Wine runner for the Borland C++ 5.0 tools."""
from pathlib import Path
import os
import subprocess

HERE = Path(__file__).resolve().parent
ROOT = Path(os.environ.get('RETRO_WORKSPACE', '.'))
SRC = ROOT / 'src'
BC = Path(os.environ.get('RETRO_WORKSPACE', '.')) / 'research/wg-astring/toolchain/BC5'
TARGET = Path(os.environ.get('WLD2_NT_DLL', str(
    Path(os.environ.get('RETRO_WORKSPACE', '.')) / 'rmbbs/oracle/byo-modules/wilderlands2/nt/WLD2/WLD2.DLL')))
TARGET_SHA = '8a17bcecb897786b741028c66471ac2f017cb3438453a73c69406b0c061c88c8'
HEADLESS = dict(os.environ, DISPLAY='', SDL_VIDEODRIVER='dummy',
                SDL_AUDIODRIVER='dummy', WINEDEBUG='-all',
                WINEDLLOVERRIDES='winemenubuilder.exe=d;winedbg.exe=d')
CFLAGS = ['-c', '-3', '-Od', '-k-']


def win(path):
    return 'Z:' + str(Path(path).resolve()).replace('/', '\\')


def env():
    return dict(HEADLESS, WINEPREFIX=str(HERE / 'wineprefix'),
                TEMP=win(HERE), TMP=win(HERE))


def run(args, environ=None, timeout=300, cwd=HERE):
    return subprocess.run(args, cwd=cwd, env=environ or env(), text=True,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          timeout=timeout)


def tool(name, args, log, environ=None, cwd=HERE):
    result = run(['wine', str(BC / 'BIN' / name), *args], environ, cwd=cwd)
    (Path(cwd) / log).write_text(result.stdout)
    if result.returncode:
        raise RuntimeError(f'{name} exited {result.returncode}: {result.stdout[-3000:]}')
    return result.stdout


def bcc32(source, obj, flags=(), log=None, cwd=HERE):
    return tool('BCC32.EXE', [*CFLAGS, *flags, '-I' + win(BC / 'INCLUDE'),
                              '-o' + win(obj), win(source)],
                log or (Path(obj).stem + '.LOG'), cwd=cwd)
