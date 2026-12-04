# The classic race names a difficulty by its file's letter

Created 2026-12-04 19:41:46. Issue #84 (part). Branch `cleanroom/difficulty-names` from `main` (`ff81337`), worktree
`wt/difficulty-names`. Evidence, scripts and logs: the worktree's `work/difficulty84/` (local only, never committed).

## Goal

Hard rule 3 (`AGENTS.md`; `CONTRIBUTING.md` section 5): tables of names copied from the game's files do not appear in
code, comments, tests or fixtures. The progress note on #84 found one more entry after the audit: a table of the
original's difficulty names in the classic driving code (`src/ClassicDriving.cpp`), checked by its native test. This
change removes it. Neither this plan nor the pull request quotes the names; they are "the original's difficulty names"
(the three the OPTIONS page offers, and the unlockable one).

## What the table was for

Not for matching the user's files or choosing data: the race already picks every per-difficulty value by index (the
sidecar's `checkpoint_bonus_s` and `opponents`, one entry per difficulty file A..E in that order, read from the user's
`MAPnA..E.DTR` by the local generation). The table had two uses:

1. `ClassicDifficultyFile`: parsing `--difficulty`, which took the original's words (any case) or the file letters
   A..E. The S1 front end passed the word (`s1difficulty::Name`, a second copy of the three words in `S1Profile.h`).
2. `ClassicDifficultyName`: labelling the difficulty in three log lines of `src/Race.cpp` (and a test message).

## Design

- A difficulty is named by its file: the track's difficulty files are `MAPnA..E.DTR` (file names may appear in code),
  so `--difficulty` takes the file's letter, A..E in either case (the letters it already accepted, same files).
  Anything else (a word, another letter, a digit) logs a warning naming the expected letters and keeps the default, as
  an unknown value did before.
- `ClassicDifficultyLetter(file)` replaces `ClassicDifficultyName` for the logs ("difficulty file C").
- `ClassicDriveData::kNormal` becomes `kDefaultFile` (still 1, file B: the original's default, measured on a fresh copy
  in increment 3a); the comments describe the files by letter and the OPTIONS' values by their order.
- The S1 front end passes the letter of the OPTIONS' value (`s1difficulty::File`, which already mapped the three values
  in order to A, B, C); `s1difficulty::Name` goes. The words the OPTIONS page shows are still the user's menu text,
  read by index (`s1words::kDifficulty`), unchanged.
- `tests/menu/` (`s1_car_loading`, `s1_name_track`, `s1_options`): `expect arg --difficulty` checks the letter.
  `tools/test_s1_attack.py`, `test_s1_race_end.py`, `test_s1_replay.py` pass `--difficulty B`.
- The native test checks the letters (either case), invented words and other strings rejected, the letters for the
  logs, the round trip; its messages name files, not words.

Not in this change (other entries for #84, reported on the pull request): the S1 profile file (`s1_profile.json`)
stores the OPTIONS' difficulty as the original's word, through a table of the three words in `S1Profile.cpp`, and the
menu test command `expect profile difficulty` compares that word (`FrontendTest.cpp`, `tests/menu/s1_menu.txt`,
`s1_options.txt`, `tools/test_s1_menu.cpp`'s fixture); changing the profile's format needs a decision on the existing
profiles (read the old word, or reset it to the default).
`tools/physics_decode.py` (pinned) labels its decoded rows with the words. Comments that name the original's menu
words are allowed by the maintainers' decision on #84 and stay where this change does not touch them.

## Must stay the same

Races launched from the command line keep byte-identical headless traces; S1 races with the owner's content behave as
before (the front end now passes the letter of the same file).

## Tests and evidence

- Pinned sources: no file changed here is in `tools/recipes/` (C++ sources, menu scripts and test scripts only).
- Builds: main `ff81337` (`build/main_ff81337`) and this branch, `build.bat release` with `BUILD_NAME`, 4 CPUs,
  BelowNormal.
- Native tests (the CI's eight), the Python suite, `tools/test_no_local_paths.py`.
- Headless races (`compare_difficulty.py`, the owner's installed content, MAP1, 75 s, 3 laps, the original's test
  driver): the default classic race; `--difficulty A` .. `E` on both runtimes; the S1 pages' three values (main with
  the word its front end passed, read from main's own source by the script, the branch with the letter); arcade and the
  default race. Trace without the wall clock and the test driver's step log compared byte for byte.
- Menu scripts on the owner's installed index with both runtimes.

## Results

- The main checkout's release build (19:06) predates #89 (comments in `src/`), so main `ff81337` was built again
  (`build/main_ff81337`, tse.exe `9ce9e69b...`); this branch's final build is `build/final` (`3e75fe2c...`). Both build
  with the same two existing warnings (`Installation.cpp`, `PhysicsTrace.cpp`).
- Native tests, 0 failed each: `test_classic_driving` 343 checks (main 328: the name checks replaced by the letter,
  invented-word and round-trip checks), `test_frontend_pack` 41, `test_s1_intro` 107, `test_s1_attract` 67,
  `test_s1_menu` 338 (main 339: the two difficulty checks are one), `test_s1_sound` 62, `test_s1_replay` 2762,
  `test_s1_attack` 893.
- Headless races (`cmp2`, main against the final build; MAP1 `740ebcee...`, `MAP1_drive.json` `3f8d54ed...` of the
  owner's installed version): all 11 runs byte-identical (trace without the wall clock, 4502 rows each, and the step log):

  | run | trace | step log | exit |
  |---|---|---|---|
  | classic (no `--difficulty`) | `80b8afad63df` | `d4415281818a` | 0 |
  | `--difficulty A` | `db898478d0f0` | `58d8be265220` | 0 |
  | `--difficulty B` | `80b8afad63df` | `d4415281818a` | 0 |
  | `--difficulty C` | `21b8333ad93b` | `864990d99925` | 1 |
  | `--difficulty D` | `93127a66a7af` | `769b9279558b` | 1 |
  | `--difficulty E` | `eb87bb7baf65` | `1a273dac492c` | 0 |
  | OPTIONS value 1 (main: its word; branch: A) | `db898478d0f0` | `58d8be265220` | 0 |
  | OPTIONS value 2 (main: its word; branch: B) | `80b8afad63df` | `d4415281818a` | 0 |
  | OPTIONS value 3 (main: its word; branch: C) | `21b8333ad93b` | `864990d99925` | 1 |
  | arcade, autopilot | `006b8431d6aa` | - | 0 |
  | default race, autopilot | `006b8431d6aa` | - | 0 |

  The default classic race's trace and step log are the ones increment 3b recorded (`80b8afad...`, `d4415281...`).
  Exit 1 on files C and D on both runtimes: the existing sim-only body check (an opponent's drawn body off its chassis
  for a few frames after a contact, the open risk recorded in increment 3b), unchanged. A first comparison (`cmp1`)
  with the branch's first build, before a comment and the help text were shortened, gave the same hashes.
- Menu scripts on the owner's installed index: main with its scripts and the branch with this change's scripts give the
  same counts. Every S1 script passes on both (`s1_attract` 37, `s1_boot` 37, `s1_car_loading` 60, `s1_menu` 91,
  `s1_name_track` 67, `s1_options` 102, `s1_race_end` 64, `s1_records` 78, `s1_replay` 108, `s1_special` 122,
  `selector` 19); the five development-content scripts (`content_index`, `options_roundtrip`, `pause_results`,
  `quick_race_s1`, `video_script`) fail the same checks on both, as they do on an installed index.
- Python suite (`tools/run_ci_tests.py`, the pinned environment, the final build): 440 tests, 0 failures, 0 errors,
  34 skipped. `tools/test_no_local_paths.py`: OK. With `TSE_S1_CONTENT` set to the owner's installed content, the
  three S1 race tests that pass `--difficulty B` (`test_s1_race_end`, `test_s1_replay`, `test_s1_attack`): 26 tests, OK,
  none skipped.
- The native tests ran before the last edit of `src/Race.cpp` (a comment and the help text); none of them compiles it.
