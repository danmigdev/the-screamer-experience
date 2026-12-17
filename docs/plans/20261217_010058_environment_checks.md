# Environmental animation checks (#171)

## Goal and measurements

Compare all six course pairs from the local installation with their
source animation inventories. The track observations plan records the
original behaviour. Identify moving surfaces separately from moving
meshes and from fixed blocks with a placed transform. Preserve the
original distinctions between a missing model, a model outside the
view, the detail switch and a stationary or sound-only record.

## Approach

Validate the frame entries and the material references on real geometry,
the counts of moving and static pose blocks and the geometry and timing
of each linked path. Verify that every race, replay and available
attract path uses the installed content and advances the scenery clock.
Compare the moving scene with controls at lower detail. Keep local
copies, raw films, identifiers and file data out of the report.

## Evidence

Record one row per layout, distinguish absence from failure and link
any confirmed defects. Share a regression run with the final integrated
layout set and check the legacy command-line races for trace changes.

## Results

The expected and loaded counts agree. Count each material sequence
once even if its faces are repeated. Count geometry on linked paths
separately from placed assemblies, some of which contain several
moving parts. A fixed block has just one distinct transform even if
the source repeats that pose over the whole sequence.

| Course | Direction | Animated surfaces | Moving models | Moving / fixed pose blocks | Race | Replay | Attract |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | Forward | 3 | 5 | 1 / 1 | Pass | Pass | Pass |
| 1 | Reverse | 3 | 5 | 1 / 1 | Pass | Pass | Outside rotation |
| 2 | Forward | 4 | 1 | 2 / 1 | Pass | Pass | Pass |
| 2 | Reverse | 4 | 1 | 2 / 1 | Pass | Pass | Outside rotation |
| 3 | Forward | 4 | 3 | 2 / 2 | Pass | Pass | Pass |
| 3 | Reverse | 4 | 3 | 2 / 2 | Pass | Pass | Outside rotation |
| 4 | Forward | 7 | 4 | 11 / 2 | Pass | Pass | Pass |
| 4 | Reverse | 7 | 4 | 11 / 2 | Pass | Pass | Outside rotation |
| 5 | Forward | 3 | 1 | 8 / 6 | Pass | Pass | Pass |
| 5 | Reverse | 3 | 1 | 8 / 6 | Pass | Pass | Outside rotation |
| 6 | Forward | 3 | 1 | 17 / 12 | Pass | Pass | Pass |
| 6 | Reverse | 3 | 1 | 17 / 12 | Pass | Pass | Outside rotation |

The first circuit has a start banner, screen and animated scene panel,
a rotating helmet, overhead vehicles and an aircraft. The second has
a waterfall, signal and start and checkpoint surfaces and a cable car.
The third has course banners, a display, trams and a helicopter.
The fourth has animated signs, the fairground and elevated traffic.
The fifth has a banner, display and surf, plus the aircraft. The
sixth has course banners, rotating machinery and a helicopter. No
separate animated flag material was found outside the banner and
display sequences. Stationary sound-only records are excluded.

The track HD packs include all 22 track material sequences across
the six distinct courses. On the third and sixth courses the moving
model adds one more sequence from its own frame table. Those two
model-only sequences use the original atlas. They are outside the
track HD table. Frame progression was verified, not exact rotor
transparency. The missing loose objects in #28 and the backwards
static boards on courses 4 and 6 in #179 are separate from animation.
No missing or frozen sequence remained in the checks above.

## Procedure and limits

The installed tests used the same race commands as the reverse plan
and added `--s1-scenery-log animation.csv` in a fresh directory per
run. The log captures animation time, a surface's expected frame, a
moving model's position and an assembly's pose index. Eligibility
is recorded after camera placement and before occlusion or clipping.
Surface sequences use the CPU reference for the shader. A material
can occur on many faces. A changing index alone cannot establish
that every instance is in the image.

For each layout compared the full-grid three-lap race, automatic
replay and a separate playback with `--s1-replay`. Matched by race
time, ignoring camera-dependent eligibility. All 175,717 common
race samples agreed with saved playback, as did all 175,729 automatic
replay samples. The last held endpoint is included only by the two
playbacks. Each path and placed assembly entered draw range in each
run. The six `--s1-intro --sim-only 62` checks also advanced every
sequence. Reverse layouts have no independent attract entry.

Repeated the first ten seconds of all layouts at each `--s1-detail`
level. The clocks, surface frames, positions and poses stayed the
same. No moving assembly was enabled on LOW. MID never enabled one
that HI suppressed. Some MID starts had none in range yet. Reviewed
the generated geometry and the [landmarks](https://github.com/danmigdev/the-screamer-experience/issues/17#issuecomment-7790242820).
All 30 installed GPU recordings loaded their matching SCRM, HD and
scenery files, had advancing clocks and no logged errors or warnings.
The [motion comparisons](https://github.com/danmigdev/the-screamer-experience/issues/18#issuecomment-7790206576) show the first
circuit at fixed viewpoints. Raw logs and recordings stay local.

[Per-layout results on GitHub](https://github.com/danmigdev/the-screamer-experience/issues/171#issuecomment-7790367866).
