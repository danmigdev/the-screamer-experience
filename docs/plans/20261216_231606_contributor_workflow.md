# Contributor workflow for All tracks (#103, #104, #106)

## Goal and scope

Take contributors from a clean checkout and a private copy to a reproducible
measurement or a development race. The owner requested one test session
for related cards. These three share setup and documentation. Use one
branch, review, combined regression run and proposed patch release. Keep
the hosted checks required on the reviewed change and the release tag.

## Observations and design

The current CPU and GPU recipes specify the same Python environment.
CI lists its dependencies separately. Check a single requirements file
against both active recipes. Keep the product installer independent of
the contributor environment. Do not edit recipes or generation tools.

Document two separate paths. Observe only picture, sound and elapsed
time from a private DOSBox session. Use private data for an isolated
CPU generation and a set of individual stage runs. Distinguish reference
archives from an unverified edition and stage runs from recipe checks.
This batch changes no game rules or timing constants.

## Verification

- #103 Create a fresh ignored environment from the file. Exercise the
  version checks against both active recipes including deliberate drift.
- #104 Have a separate reader try the new guide on an open measurement
  question. Keep captures, words, personal information and local paths
  out of version control. Record exactly what could be verified.
- #106 Have a separate reader follow the guide through extraction,
  generation, individual stages, index, menus and a race. Compare the
  outputs. State the editions actually available.
- Run one release build, native and Python suites, sample pack checks,
  menu scripts and race comparisons on the combined change. Record the
  results and limitations here before review.

## Walkthrough results

- #103 A fresh environment installed the three pins and passed pip check
  and both active recipe checks. In-memory changes to Python, a package
  version, extra, missing or duplicate entries and each recipe separately
  triggered the expected test failures. No recipe was edited.
- #104 A second agent followed the guide on the first attract race for
  open question #118. DOSBox 0.74-3, high resolution, maximum cycles,
  fresh profiles and zero frameskip produced PNG, AVI and stereo WAV
  captures. In the 640 x 480 view, the right edge of the helmet's orange
  patch passed left of x = 200 and then x = 180. The first frames past
  each line were 178 to 196, 177 to 195 and 179 to 198 in three recordings
  at 70.007141 fps. The median was 18 frames (0.257 s), range 18 to 19
  frames. Camera motion and rotation both affect this screen displacement.
  World speed, collision and detail rules remain open for #118.
  Capture files and the extracted word list stayed local.
- #106 A separate agent used a clean environment and the reference copy.
  A replay placeholder caused a failure when scanning the whole install.
  Staging just the two archive directories worked twice, with matching
  hashes on all 712 extracted files. The generated index passed validation,
  a headless classic race and four menu scripts (225 checks).
- A controlled second input changed padding in one archive on a private
  copy. Every decoded member was unchanged. Generation warned and marked
  the copy unverified. Its worker and seven direct stages each matched
  all 167 reference payload files by SHA-256. No second commercial edition
  was available. This test establishes compatibility with this packaging
  change alone.
- The independent reference trial also finished all seven stages with
  the same 167 files, a second classic race and 165 more menu checks.
  Both controlled-input indexes ran a classic race too. The walkthroughs
  used headless races and scripted menus. No interactive driving was tested.

## Shared regression run

One release build, both CC0 sample packs, eleven native suites, 615 Python
tests with local content and all 893 checks across sixteen menu scripts
passed. Nine PowerShell examples parsed and 29 local links resolved.
The staged privacy and whitespace checks passed.

All eleven deterministic headless comparisons matched the local v0.7.2
build. Classic C and D reproduced the same body alignment failures in both
builds. The Classic trace excluding wall time had SHA-256
`80b8afad63df8367ec17b6cf43257ec44ad8ff4925589e267fb9af314e433485`.
The step log had SHA-256
`d4415281818a2f631aa07d0ecb62b7fd778d7e835449c87e49a3b8d95c2574d2`.
