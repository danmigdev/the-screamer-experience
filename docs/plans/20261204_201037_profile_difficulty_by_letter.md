# Screamer 1's profile keeps the difficulty as its file's letter

Created 2026-12-04 20:10:37. Issue #84 (part). Branch `cleanroom/profile-difficulty` from `main` (`0bb23a5`), worktree
`wt/profile-difficulty`. Evidence, scripts and logs: local only, never committed.

## Goal

Hard rule 3 (`AGENTS.md`; `CONTRIBUTING.md` section 5): no tables of names copied from the game's files in code,
comments, tests or fixtures. #91 made the classic race name a difficulty by its file's letter; one table of the
original's difficulty words remained: Screamer 1's profile (`s1_profile.json`, `src/S1Profile.cpp`) stored the OPTIONS'
difficulty as the word, and the menu-test command `expect profile difficulty` compared it (`src/FrontendTest.cpp`,
`tests/menu/s1_menu.txt`, `s1_options.txt`), with fixtures in `tools/test_s1_menu.cpp`. This change removes it. Neither
this plan nor the pull request quotes the words; they are "the original's difficulty words" (the three the OPTIONS page
offers).

## Decision (maintainer, 2026-12-04, on #84)

The profile stores the file's letter (A, B, C for the three OPTIONS values, as `s1difficulty::File` maps them). A
profile that holds an older value is not converted: its difficulty returns to the default (file B) the first time the
profile is opened, and everything else in it (name, options, records, kept replays, ghosts) is kept.

## Design

- `S1Profile::ToJson` writes `"difficulty": "A" | "B" | "C"` (`s1difficulty::File`). The word table goes.
- `S1Profile::FromJson` reads a single letter A..C in either case (the convention of `--difficulty`). Anything else
  present under `difficulty` (the word an older build wrote, another file's letter such as D or E, an empty string, a
  number, null) gives the default difficulty and is reported through a new optional out-parameter; every other field is
  read exactly as before. A file without the member (increment 2's, before the options existed) keeps the default
  silently, as before.
- `S1Profile::Load` logs one warning for such a profile (its path, the letters expected, the default used), next to the
  existing warning for a file that is not a Screamer 1 profile. The warning does not print the value read.
- Opening the file does not write it (as with a damaged profile): it holds the letter from its next save, which every
  change makes (an option, the name, a record, a car or track choice, an attract race: entering Screamer 1 starts one,
  so in practice the first visit writes it). Until then each start uses the default and logs it once.
- Format version: `kVersion` stays 1. The code's convention is that the version is written and never read: fields added
  since the first version are optional and older files keep the defaults. The old value reads as the default (no
  conversion) and the rest of the file as before, so nothing would read a new version differently. A file that is not
  a Screamer 1 profile (or not JSON) is still refused and a fresh profile used, unchanged. A file from a newer build is
  read leniently as before.
- `FrontendTest`: `expect profile difficulty A|B|C` compares the letter (`s1difficulty::File`); its word table goes.
- `tests/menu/s1_menu.txt`, `s1_options.txt`: expect the letters; their comments describe the values by file.
- `tools/test_s1_menu.cpp`: fixtures and check messages with letters and descriptions; a new `ProfileDifficulty` test:
  each letter written and read back (either case), a file without the member, a file that is not a profile, and a
  profile with every field (options, name, unlock level, car, track, a table with a kept replay) whose difficulty is
  replaced by invented unknown values (an invented word, D, E, empty, two letters, a number, null, true, an object):
  loads, reports, default B, and writes back the same file with B; the same through `Load` from a temporary file.
- `src/S1Profile.h`: the options comment describes the difficulty by order and file letter.

Not changed: the OPTIONS page shows the user's own menu text, read by index (`s1words::kDifficulty`); the front end
passes `--difficulty` with `s1difficulty::File` of the same value as after #91. `src/S1Menu.h`'s comment that names the
words next to the menu-text index stays (menu words in comments are allowed, #84). `tools/physics_decode.py` (pinned)
labels its decoded rows with the words and `tools/s1_drive_data.py` names the default by its word in a comment: open
items of #84, outside this change.

## Must stay the same

Command-line races keep byte-identical traces. S1 races started from the front end with each OPTIONS value pass the
same `--difficulty` letter as after #91 and give byte-identical traces.

## Tests and evidence

- Pinned sources: none of the changed files is in `tools/recipes/`.
- Builds: main `0bb23a5` (`build/main_0bb23a5`) and this branch, `build.bat release` with `BUILD_NAME`, 4 CPUs,
  BelowNormal.
- Native tests (the CI's eight), the Python suite, `tools/test_no_local_paths.py`.
- Menu scripts on the owner's installed index with both runtimes (scratch settings and profile).
- Headless races on the owner's installed content: for each OPTIONS value, the `--difficulty` letter the front end
  passes (read from each runtime's menu test: `expect arg --difficulty`), main against the branch; the default classic
  race and `--difficulty A..E` on the command line.

## Results

- Builds: main `0bb23a5` (`build/main_0bb23a5`, tse.exe `2c34f5d2...`) and this branch (`build/branch1`, `1dd91c89...`),
  both with the same two existing warnings (`Installation.cpp`, `PhysicsTrace.cpp`).
- Native tests, 0 failed each: `test_classic_driving` 343, `test_frontend_pack` 41, `test_s1_intro` 107,
  `test_s1_attract` 67, `test_s1_menu` 385 (main 338: the new `ProfileDifficulty` checks), `test_s1_sound` 62,
  `test_s1_replay` 2762, `test_s1_attack` 893. `test_s1_menu`'s `Load` check logs the warning once.
- Menu scripts on the owner's installed index (a scratch settings file and profile per script): main with its scripts
  and the branch with this change's scripts give the same counts; every S1 script passes on both (`s1_attract` 37,
  `s1_boot` 37, `s1_car_loading` 60, `s1_menu` 91, `s1_name_track` 67, `s1_options` 102, `s1_race_end` 64,
  `s1_records` 78, `s1_replay` 108, `s1_special` 122, `selector` 19); the five development-content scripts
  (`content_index`, `options_roundtrip`, `pause_results`, `quick_race_s1`, `video_script`) fail the same checks on both,
  as on any installed index. Every profile the branch's scripts leave behind holds `"difficulty": "B"`.
- The front end's launches: a local copy of `s1_options.txt` that prints each launch's command line (the menu test's
  `launch` verb after each `expect command launch`), run with both runtimes: the six command lines are identical
  (the scratch folder's name normalised); the OPTIONS' third value launches with `--difficulty C` (NORMAL GAME and TIME
  ATTACK), the first with `A`, the second (default) with `B`.
- An old profile, end to end: main's runtime wrote a profile with the OPTIONS' third difficulty and 5 laps (its old
  value, taken from main's own output), spliced into main's `s1_replay` profile (ten record rows, five kept replays)
  with an invented name. Made read-only so the menu test's start cannot delete it, the branch's runtime opened it: one
  warning; difficulty B; laps, name, attract counter, detail, speech, music, unlock level, car and track as in the file;
  all ten record rows with their times, names and kept-replay marks; the OPTIONS page; NORMAL GAME launches with
  `--difficulty B` and the file's laps (33 checks, 0 failed). The profile and the five replay files are unchanged.
- Headless races (`compare_races.py`, the owner's installed content: MAP1 `740ebcee...`, `MAP1_drive.json`
  `3f8d54ed...`; 75 s, 3 laps, the original's test driver), main against the branch: all 11 runs byte-identical (trace
  without the wall clock, 4502 rows each, and the step log), the same hashes as #91 recorded:

  | run | trace | step log | exit |
  |---|---|---|---|
  | classic (no `--difficulty`) | `80b8afad63df` | `d4415281818a` | 0 |
  | `--difficulty A` | `db898478d0f0` | `58d8be265220` | 0 |
  | `--difficulty B` | `80b8afad63df` | `d4415281818a` | 0 |
  | `--difficulty C` | `21b8333ad93b` | `864990d99925` | 1 |
  | `--difficulty D` | `93127a66a7af` | `769b9279558b` | 1 |
  | `--difficulty E` | `eb87bb7baf65` | `1a273dac492c` | 0 |
  | OPTIONS value 1 (`A` on both) | `db898478d0f0` | `58d8be265220` | 0 |
  | OPTIONS value 2 (`B` on both) | `80b8afad63df` | `d4415281818a` | 0 |
  | OPTIONS value 3 (`C` on both) | `21b8333ad93b` | `864990d99925` | 1 |
  | arcade, autopilot | `006b8431d6aa` | - | 0 |
  | default race, autopilot | `006b8431d6aa` | - | 0 |

  Exit 1 on files C and D on both runtimes: the existing sim-only body check (increment 3b's open risk), unchanged.
- Python suite (`tools/run_ci_tests.py`, the pinned environment, the branch's build): 440 tests, 0 failures, 0 errors,
  34 skipped. With `TSE_S1_CONTENT` set to the owner's installed content, the three S1 race tests
  (`test_s1_race_end`, `test_s1_replay`, `test_s1_attack`): 26 tests, OK, none skipped.
- `tools/test_no_local_paths.py`: OK.
