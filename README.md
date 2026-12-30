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

## Preservation & Rights Disclaimer

I claim **no ownership, copyright, or rights of any kind** over this software or this reconstructed source code. All rights remain with the original author(s) and rights holder(s).

This full decompilation is shared solely for historical preservation, education, bug fixing, and keeping decades-old software running on modern systems where the original source code is no longer publicly available. With modern LLMs, anyone can already decompile legacy binaries like this on their own—by sharing the finished reconstruction, I hope to save others from repeating the exact same compute-heavy experiments, wasting time, money, and electricity, and driving up power and GPU prices for everyone else.

- **If you are the original rights holder and lost your source code:** You are completely free to take this reconstruction and make it your own.
- **If you are the original rights holder and do not want this code hosted here:** Please contact me and I will gladly remove the reconstructed source code right away. If removed, I will replace it with a deterministic decompiler and script pipeline so that anyone who already owns an original binary can regenerate the code locally without needing an LLM—avoiding the wasted power, money, time, and hardware/energy cost of repeating the work.
