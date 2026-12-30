# WilderLands II NT: humanized, byte-identical reconstruction

The generator pipeline recreates readable C and the exact original `wld2.DLL`.
All work stays in this directory; no commits or pushes were made.

| Result | Verified value |
|---|---|
| Image | 126,976 bytes |
| SHA-256 | `8a17bcecb897786b741028c66471ac2f017cb3438453a73c69406b0c061c88c8` |
| Functions | 279/279, zero differences, relocations resolved |
| Whole-image comparison | Identical, including headers and every PE section |
| Source audit | Seven tests; also runs before compilation on every full build |

## Source cleanup

Distinct identifier counts before → after (categories are disjoint):

| Category | Before | After |
|---|---:|---:|
| `sub_*` functions | 279 | 0 |
| `d_*` canonical data names/types | 609 | 0 |
| `pNN_*` shard aliases/types | 2,426 | 0 |
| `dNN_*` storage-view tags | 2 | 0 |
| `fNN` inferred data fields | 16 | 0 |
| `s_*`, `g_*`, `loc_*`, `lab_*`, numbered arg/var/tmp | 0 | 0 |
| pad/unk/gap placeholders | 0 | 0 disallowed |
| **Total disallowed identifiers** | **3,332** | **0** |

Two explicitly permitted unreferenced members remain in the completed room record:
`unk_0x46[2]` and `unk_0x48b`. They describe three alignment bytes; no observed
caller names a value at either position. Token-aware counts exclude dialogue and comments
(the ordinary words “padded” and “padding” were false positives in a text-only search).
`baseline-counts.json` retains the original main-category occurrence counts.

- `goto`: **0 → 0**, with **0** goto exceptions. The starting code was already structured.
- Purpose/parameter/side-effect blocks ending in `Original address: 0xXXXXXXXX.`: **0 → 279**.
- Explicit member offsets: **0 → 143** (124 in `WLDREC.H`, 19 in `WDATA.H`).
- Five `(sic)` comments document BCC32 frame/reference-count constraints and the
  original current/target wisdom behavior, which tests the old value before addition.
- Both partial room views now use the complete 0x494-byte `wld_room` layout. The mixed
  inventory ABI uses a named `wld_record_view` union with full room/player/item/user members.
- All part-1 `->d[...]` accesses now name typed record members, including array elements
  and exit restrictions. No dword-indexed accesses remain.
- Canonical room/item-record pointers in `WDATA.*` use shared record types. The original
  two-cell item-pointer allocation remains two cells.

## Where to edit

`build.py` regenerates all three C units and both data files. Edit the generators, not
those outputs. `merge.py` collects verified shards; `data.py` and `typed_data.py` emit
storage; `WLDREC.H` owns shared layouts. `record_access.py` converts mixed raw views to
named members. `polish.py` applies the reviewed `names.json` manifest and emits comments
and offsets. Names describe observed use, not the original author's spelling.

The object verifier restores provenance names **in memory only**. It modifies neither
objects nor DLLs. `UNITS.JSON` and `probe/SOLVE.JSON` keep address identities. The export
`_init__wld2` now names the readable initializer. IMPLIB retains SDK export order:
`_fsdrhd` precedes `_fsdrft`, preserving their import slots. Existing checks still cover
DATA bytes, BSS size/object positions, HIGHLOW fields and every function's resolved fixups.

A rename initially collided with a preprocessor alias and redirected a record reference.
The byte verifier caught it. The permanent gate now rejects duplicate manifest names
before compilation; tests cover the whole namespace, all comments, every shared layout
and field annotation, structured control flow, forbidden emission shortcuts, typed scalar
conversions, and required solver inputs. This closes the namespace-wide blind spot.

Wine compilation uses local `wineprefix/`; the deterministic-clock link uses local
`faketime-prefix/`. Both disable `winemenubuilder.exe`. Every wineserver shutdown carries
its local prefix. TLINK32 retains two pre-existing import-qualification warnings.
No assembly, emission intrinsics, raw hex-byte runs or post-link patching are used.

## Pruned artifacts

Verified no Python-script references before deleting `probe/W2B_V1.C`,
`probe/T1.C`, `probe/T1.LOG`, `probe/T1.OBJ`, `probe/T2.C`, `probe/T2.LOG`, `probe/T2.OBJ`.
**Kept** `probe/SOLVE.JSON`, `probe/IMPORTS.JSON`, and all twelve shard objects/logs;
`solve.py` needs the objects. The temporary manifest-seeding script was removed;
`names.json` is the maintained presentation input.

## Exact verification commands

From `/home/retroreverse/agent/dedos/reconstructions/wilderlands2-decomp`:

```sh
# Optional clean: remove only reproducible outputs.
python3 - <<'PY'
from pathlib import Path
root = Path('build/whole-dll')
for name in ('W2A.C', 'W2B.C', 'W2C.C', 'WDATA.C', 'WDATA.H',
             'W2A.OBJ', 'W2B.OBJ', 'W2C.OBJ', 'WGS.LIB', 'GSBL.LIB',
             'wld2.DLL', 'wld2.MAP'):
    (root / name).unlink(missing_ok=True)
PY
python3 build/whole-dll/build.py
cmp -s /home/retroreverse/agent/dedos/rmbbs/oracle/byo-modules/wilderlands2/nt/WLD2/WLD2.DLL build/whole-dll/wld2.DLL
python3 build/whole-dll/fdiff.py --all
python3 build/whole-dll/audit.py --identity
sha256sum build/whole-dll/wld2.DLL
```

Each command exits 0. `fdiff.py --all` prints `279/279 functions match (0 differences)`.
`audit.py --identity` runs seven tests, exact image size/hash/byte comparisons and the
relocation-aware function/data checks. It writes `SOURCE-AUDIT.JSON` with current counts.
`fdiff.py <readable_name>` retains individual-function diagnostics.

Evidence: `CLEAN-BUILD.LOG`, `FDIFF.LOG`, `AUDIT.LOG`, `RESULT.JSON`, `SOURCE-AUDIT.JSON`.
The DLL has not been loaded in a host.
