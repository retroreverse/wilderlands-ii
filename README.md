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

## Known Original Bugs & DOS/NT Divergences (For Future Light-Patch Pass)

> Kept verbatim in this repository to preserve byte-exactness (`cmp -s` exit 0). Planned for cleanup in a future light-patch branch.

- **Obsidian DOS vs. NT Audit Findings (P0/P1/P2):**
  - **Elwynor 3.00 ZIP:** Omits 93 files (69 scripts, 7 events, 5 entry files, 11 spells, 1 text file) and adds a startup licensing check.
- **Preserved original bugs / `(sic)` quirks:**
  - `W2A.C`: /* (sic) BCC32 -k keeps the original EBP frame for these routines. */
  - `W2A.C`: /* (sic) Taking the address keeps the comparison on the BCC32 stack without volatile loads. */
  - `W2A.C`: /* (sic) Repeated self-assignments preserve BCC32 reference counts and register allocation. */

