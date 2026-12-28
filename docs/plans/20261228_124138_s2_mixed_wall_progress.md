# Preserve earned distance after an isolated wall correction on a mixed grid (#372)

## Goal and evidence

The solo correction excludes any second car because the scene can combine wall and vehicle corrections. In private synthetic controls a stationary rear wall overlap after manual local S2 placement moved a car 62 mm across a lap boundary with another car present. The next projection timed an unearned lap. An obstacle car could cause the same displacement. In 16 of 72 reconstructed-body controls the first pass and event list showed only the wall while the suspension settling pass also separated two cars. These are measurements of the project engine on invented geometry, without any reference-game observations.

## Design

The solver marks each body that receives a wall push, a vehicle push or an impulse. The scene combines those flags before the early return for a zero net response. Each car retains its own flags through all substeps and silent pose corrections. The next driver step consumes the result before the scene clears the flags.

The existing local reset check now requires an unambiguous wall separation. A different car can touch a wall independently. A vehicle correction or impulse on the local car leaves its existing accounting intact. The original stationary, forward-only and single-step guards still apply. The change adds two bytes of state per car in existing padding on the tested x64 builds, without allocating a new buffer or querying geometry again.

## Tests

- `tools/test_classic_driving.bat` passed 566 checks. The new controls preserve a wall push through a clear substep and reject rebasing when a later footprint change adds vehicle contact. They also cover expiration, an impulse, eventless separation and a pinned pair. A post can emit several environmental contacts, so the control checks their source independently of the count.
- A private CPU-only harness built the affected translation units against existing dependencies in standard and setup configurations. It compared the signed baseline `d4a473d` with the candidate using the real scene advance, reset, contact, suspension and progress callbacks. Each configuration ran twice. All 168 invented two-car cases repeated exactly. Both slot orders and all 252 reported contact records agreed. Sizes and checked field offsets were unchanged within each configuration.
- Only the 66 eligible forward separations changed the progress result. They retained the existing lap and queued time. The 102 unchanged cases include 50 non-impulsive mixed contacts, 12 pure vehicle corrections, 16 impulses, 16 cases without a correction and eight wall corrections outside the rule. All 128 cases with independent passive source observations matched those observations, including the 16 hidden pair corrections.
- In 12 acceleration controls, the clear, wall and four-substep wall placements earned the same driven distance. The first 0.94 mm counted immediately. The first sample beyond the remaining 30 mm was at 33.6 mm and earned one lap. Only the two-lap race finished. A separate rerun of the earlier boundary matrix preserved all 74 solo outcomes and corrected its two additional-car cases.
- The standard trace writer produced 168 two-frame PTRC pairs on synthetic fixtures. The 102 unaffected comparisons were byte-identical. In the 66 corrected cases only the local driver's progress field `s` in the second sample differed. Headers, clocks, first samples, other cars, transforms and contact fields were unchanged.

## Limits

The second car used controlled poses and the ordinary contact response. The trace check used invented transforms without rendering. These tests cover the reset accounting rule in the project engine. They do not establish original recovery behaviour, validate every installed grid, change mixed-source accounting or resolve a separate automatic stall. No game files or public selector changes were involved.

Both builds still credited a lap in 58 cases with zero local velocity and no impulse after placement. These included all 50 mixed wall and vehicle corrections and 8 of 12 vehicle-only corrections. Of those 58, 56 finished the race. The flags identify which corrections occurred but cannot distinguish overlap caused by placement from another car moving into the player during that step.
