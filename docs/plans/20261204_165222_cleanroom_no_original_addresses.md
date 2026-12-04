# Clean room: no pointers into the original executables in comments

Created 2026-12-04 16:52:22. Branch `cleanroom/no-original-addresses` from `main` (`e458518`), worktree
`wt/cleanroom`. Evidence, scripts and logs: `sc/work/agent_cleanroom/20261204/` (local only, never committed).

## Goal

The owner decided on 2026-12-04, for clean-room hygiene, that the public repository's code comments and docstrings name
no address and no routine name of the original game's executables. A comment that points into a disassembly (a
`sub_` routine name, a code or data address) suggests the clean room was not respected, even where the code was written
from a behavioural description. This plan quotes none of the removed values either. Each such comment is rewritten so that it still describes the behaviour, the format or
the measured values in plain words; only the pointers into the executable go.

Also `demo.bat` tells a user who has no tools environment to install `capstone` and `unicorn` (a disassembler and an
emulator): no tool in the repository uses them, and they clash with hard rule 5 (no analysis tools for the original
executables). The message keeps `numpy` and `pillow`.

## Rules

- Removed: routine names (`sub_` and an address), code addresses, data addresses (in brackets or bare), and offsets
  into the running program's own structures (the car structure's fields).
- Kept: the behaviour and the numbers that describe it (positions, sizes, factors, formats); file-format constants
  (`0x100000` in the grid formula, the record offsets of the files' layouts such as `+0x04` in `scrspl.py`), record sizes
  (`0x58 bytes`), palette indices (`0x75`), test colours (`tools/test_flipbook.py`'s `0x123456`), and plain mentions that
  the original program reads a data file (`STARTH.EXE reads MENU.DTR's CD_TRACKS`).
- Comments and docstrings only, plus one diagnostic string of `tools/physics_decode.py` that is written only to that
  tool's own `misc.json` (never by a stage of the S1 recipes, which pass `--no-surfaces` and do not run the decoder's
  `write_tables`); checked by the payload comparison below.
- Not edited: `docs/plans/` (design history) and `tools/recipes/` (historical recipes are never edited).
- Nine of the changed tools are pinned by source hash in the current recipes: a source change gets new recipe
  revisions (Real-ESRGAN v12, CPU v13) that differ from v11 / CPU v12 only in the pinned hashes of the changed sources
  (the nine tools and `tools/s1_generate.py`, whose defaults point at the new revisions), plus id and version, as in
  #70 (`912cf1b`); v11 / CPU v12 stay byte-unchanged, historical and no longer selectable. The generated payload must
  stay byte-identical.
- The installer (`src/Installation.cpp`) accepts any receipt with a nonempty recipe id and version: no change, as in
  #70.
- C++ and HLSL changes are comments only: command-line races keep byte-identical traces by construction.
- CPU work BelowNormal, at most 4 threads; no GPU (the Real-ESRGAN recipe is not run).

## Steps

- [x] 1. Rewrite the comments: `src/Overlay.cpp` (8 comments, 10 pointers), `src/Flipbook.cpp` (1), `shaders/Scene.hlsl`
      (1, found by the same search over the whole repository), `tools/physics_decode.py` (8 places, one of them the
      diagnostic string), `tools/scrspr.py` (3), `tools/waterfalls.py` (1 paragraph), `tools/flipbook.py` (2),
      `tools/surfaces.py` (1), `tools/lzw.py`, `tools/scrdat.py`, `tools/scrmap.py`, `tools/scrspl.py` (1 each). The search
      `git grep -n -i -E '(sub|loc|off|unk|dword|byte|word)_[0-9A-F]{5,}|\b0x0[0-9A-F]{5}\b|\b0x1[0-3][0-9A-F]{4}\b|\[0x[0-9A-F]{5,}\]'`
      over everything but `docs/plans/` and `tools/recipes/` now finds only the two kept constants (`0x100000` in
      `tools/scrspr.py`'s grid formula, `0x123456` in `tools/test_flipbook.py`). Also dropped, in sentences already being
      rewritten: two offsets into the running program's car structure (`tools/physics_decode.py`), and the stale
      `S2_GEAR_FACTORS` note that pointed at a reader of the executable that does not exist (`exe_gear_factors`).
- [x] 2. `demo.bat`: `pip install numpy pillow` (no `capstone unicorn`); nothing outside `docs/plans/` names them.
- [x] 3. Recipes Real-ESRGAN v12 / CPU v13 (`pin_cleanroom_recipes.py` in the evidence folder: every pinned source
      rehashed, any changed hash outside the ten expected refused, the new file textually the old one with 12 lines
      changed: id, version, ten hashes), `tools/s1_generate.py` defaults, tests (`tools/test_s1_generate.py`: the v12/v13
      contract against v11/v12, the v11/v12 contract against v10/v11 now by name; `tools/test_s1_upscaler.py`) and
      documents (`docs/LOCAL_GENERATION.md`, `docs/REALESRGAN.md`; `README.md` and `docs/INSTALLATION.md` no longer name
      a revision). The installer needs no change.
- [x] 4. Evidence: CPU generation with CPU v12 (from `main`'s sources) and CPU v13 (this branch) on the owner's
      originals, in the pinned numerical environment; every payload file byte-identical, receipts differing only by the
      recipe identity and the changed tools' hashes; the originals unchanged.
- [x] 5. Search clean, `py_compile` of the changed tools, `tools/run_ci_tests.py` (system Python and the pinned
      environment), `tools/test_no_local_paths.py`.
- [x] 6. Signed-off commit on the branch; pull request and its checks.

## Results

- Base: rebased (fast-forward) on `main` `a899bf5` (#77, documentation only); the same search finds nothing in its
  new documents.
- Recipes: `s1_map1_realesrgan_v12.json` `e956608f1ef5d009b2c09ea5a5f9412deb9514378b6242beef34450331cdaacd`,
  `s1_map1_cpu_v13.json` `3ee3ef9c4e8149e923eecaf23ea4d7aafe86e9f6a7fb8962e3ebe9ca13883cdf`: 10 of the 44 pinned
  source hashes changed (`flipbook.py`, `lzw.py`, `physics_decode.py`, `scrdat.py`, `scrmap.py`, `scrspl.py`,
  `scrspr.py`, `surfaces.py`, `waterfalls.py`, `s1_generate.py`), plus id and version; notes, inputs, toolchain,
  front-end methods and the upscaler lock unchanged. v11 (`07a7c202...`) and CPU v12 (`362a65c5...`) byte-unchanged.
- CPU generation, owner's originals, pinned environment (CPython 3.12.6, numpy 2.5.5, Pillow 13.0.0, scipy 1.18.1),
  BelowNormal, affinity 0xF0, no GPU: CPU v12 from `main`'s tools (exported from `e458518`, every pinned source matching
  the recipe) 181.5 s, receipt `8a67661b...` (the same receipt as #70's CPU v12 generation); CPU v13 from this branch
  178.6 s, receipt `79541aa6...`. 167 payload files (152 of them the front-end pack, 200,657,360 bytes) byte-identical,
  none added or missing (payload listing digest `f295aaeb...`); `generation.json` differs only by the recipe (id,
  version, SHA256) and the ten source hashes (in the source lock and the stage import records); `content.json` only by
  the recipe's id, SHA256 and version and `generation.json`'s row. No generated file of either run contains a removed
  address or the old diagnostic string (`gen_cars_dtr`). Originals (51 files) unchanged.
- C++ and HLSL: comments only (no build needed for the evidence; the pipeline builds it).
- `py_compile` of the nine tools: OK.
- `tools/run_ci_tests.py` with `TSE_INSTALL_TEST_EXE` set to a current build of `main`: in the pinned environment 411
  tests, 0 failures, 0 errors, 34 skipped; with the system Python (numpy 2.4.2, Pillow 12.1.0, scipy 1.17.1, not the
  recipe's pins) 411 tests, 3 failures, 3 errors, 34 skipped: the six tests that run the generation's toolchain check,
  failing the same way on `main`'s tools. `test_no_local_paths` passes in both.
