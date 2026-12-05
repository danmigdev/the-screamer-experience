# Instructions for AI coding agents

This file is for AI coding assistants (Claude Code, Cursor, Copilot and similar) working on this
repository. Humans: the full guidelines are in [CONTRIBUTING.md](CONTRIBUTING.md); this is the same
rulebook in a form an agent can follow.

## What this project is

The Screamer Experience preserves **Screamer (1995)** entirely and runs it on a modern engine
(`tse.exe`: C++17, Direct3D 12, ray tracing, DLSS via NVIDIA Streamline). The original's screens,
flow, timing and rules are measured on the original game and reproduced; the engine changes how it
looks and runs, never what it is. Screamer 2, Screamer Rally, the "World" mode and multiplayer are
**frozen**: do not work on them unless the issue says so.

## Hard rules (never break these)

1. **No game data.** Never add original game files or anything extracted or generated from them
   (textures, models, sounds, music, texts, HD packs) to the repository. Game-derived content is
   generated locally on the user's machine from their own copy.
2. **Clean room.** Never copy, port or translate disassembled or decompiled code, its control flow
   or its data layouts, and never translate code from other reimplementations (OpenScreamer is
   GPL-3.0: read it only to understand behaviour). Write new code from a behavioural description.
   This applies to prompts too: do not paste decompiled code or another project's code into a
   model to "convert" it.
3. **No values from the game's data files in code.** Per-track, per-car, per-object and per-material
   numbers, texts and names are read at run time or during local generation from the user's files,
   never written in code, comments, tests or fixtures; a specific object is found by a rule (shape,
   material, animation), not by its name. Allowed: the names of the files and archive members to open,
   indices into the files (line, sprite, font face), format descriptions, the project's own design
   values; car and track names only as labels, never as data the code depends on. Menu scripts check
   the original's words by key. Tests and fixtures use invented data. Details: CONTRIBUTING.md
   section 5.
4. **No personal data.** Use repository-relative paths only. No absolute paths such as
   `C:\Users\<name>\...`, no e-mail addresses, no tokens or keys. `tools/test_no_local_paths.py`
   fails if you add any.
5. **No analysis tools for the original executables** (loaders, disassemblers, emulators) in the
   repository.
6. **Do not change what must stay the same.** Races launched from the command line keep
   byte-identical headless traces unless the issue asks for a change; historical recipe files in
   `tools/recipes/` are never edited (a change to a pinned tool means new recipe revisions).

## How to work

- One issue, one branch, one small pull request. Never push to `main`.
- For anything significant, write a plan first: `docs/plans/YYYYMMDD_HHMMSS_short_name.md` (local
  date and time) with the goal, the measured behaviour, the design, the tests and the evidence.
  Keep it updated.
- Fidelity work: describe how the original behaves (rules, timings, units) and how it was measured
  before implementing it. Constants that exist only inside the original program may be used if the
  plan lists them with their evidence.
- Follow the existing code style; comments explain behaviour, in English.
- Users start the real `tse.exe`; do not add batch or Python launchers as the product path.

## Build and test

```
build.bat release                                   engine -> build\release\bin\tse.exe
tools\test_classic_driving.bat                      native tests: also test_frontend_pack, test_s1_intro,
                                                    test_s1_attract, test_s1_menu, test_s1_sound,
                                                    test_s1_replay, test_s1_attack, test_tyre_support,
                                                    test_engine_units
set TSE_INSTALL_TEST_EXE=%CD%\build\release\bin\tse.exe
python tools\run_ci_tests.py                        the Python suite (Python 3.12, numpy, pillow, scipy)
```

These run without any game file; tests that need generated content skip themselves. With your own
copy and generated content, the menu scripts in `tests/menu/` run with
`tse.exe --menu-test <script> --content-index <index> --settings <file>`. The same build and tests
run on every pull request (`.github/workflows/tests.yml`); a pull request is merged only when they
pass.

## Where things are

- `src/`: the engine. `shaders/`: HLSL. `tools/`: local generation, converters and tests.
  `tests/menu/`: scripted front-end tests.
- `docs/S1_ORIGINAL_FLOW_INVENTORY.md`: everything the original game has and our status for each.
- `docs/LOCAL_GENERATION.md`, `docs/INSTALLATION.md`: how content is generated and installed.
- `docs/DISTRIBUTION_POLICY.md`: what may and may not be distributed.
- `docs/plans/`: the design history.
- `docs/agents/`: standard procedures for repeated tasks. Follow `car-rebuild.md` (bodywork, wheels,
  cockpit) and `car-mirrors.md` (exterior and interior mirrors) when an issue asks to rebuild a car.

## Commits and pull requests

- The human contributor signs off every commit (`git commit -s`): the sign-off is theirs, not the
  AI's. Mark AI help with a `Co-Authored-By:` line naming the assistant.
- Fill in the pull request template: what and why, how the behaviour was measured, the evidence
  (tests, trace hashes, pictures or a short video), and the checklist.
- Issues labelled `agent-ready` are specified well enough (goal, files, acceptance criteria, tests)
  to hand to an agent; start there.
