# WilderLands II (`Win32 PE32 DLL`)

Unified MajorBBS / Worldgroup source repository (DOS + NT + support utilities).

## Status Summary

| Field | Value |
|---|---|
| **Module / Game** | WilderLands II |
| **DLL / Binary ID(s)** | `Win32 PE32 DLL` |
| **Version(s)** | WG NT |
| **DOS Platform** | No |
| **NT Platform** | Yes (BC++ 5.0 PE32) |
| **DOS Byte-Exact** | N/A |
| **NT Byte-Exact** | Whole-DLL Exact (`wld2.DLL`, `cmp -s` exit 0) |
| **Humanization** | Full (Paladine-polished) |
| **Source Unification** | NT whole-DLL Paladine-humanized byte-exact (`nt/`, `wld2.DLL`) |
| **Support Utilities** | None |

## Build & Verification

```bash
python3 build.py                 # build & verify all targets (DOS, NT, utils)
python3 build.py --target dos    # DOS only (or BUILD_TARGET=dos)
python3 build.py --target nt     # NT only  (or BUILD_TARGET=nt)
python3 build.py --target utils  # support utilities only
```

Original per-target handoff and recovery notes are preserved in `dos/`, `nt/`, `utils/`, or `docs/`.
