# Rival pace inputs for #36

## Goal and evidence

Establish whether each installed layout already supplies the individual speed,
acceleration and lap marker inputs needed by the rival controller. The
[inventory](../S1_ORIGINAL_FLOW_INVENTORY.md) describes separate racing lines
and a marker multiplier on each rival's difficulty speed in R11. P3 describes
the current averaging approach and I1 the attract mode. This audit concerns
data coverage only. It cannot establish the original's driving rules by itself.

## Approach

Trace the local converter and readers to identify units, indexing, layout
direction and any lossy reductions. Check existing generated metadata and
recorded metrics without opening executables, saves or packed game data.
Prefer the existing driving sidecar. Agree on any missing interface before
changing a converter or recipe.

## Checks

Check all installed forward and reverse layouts for complete, finite
per-difficulty rows and a usable association between markers and racing lines.
Separate what the format can express from what existing code consumes. Keep
private values and assets out of the repository and use invented inputs if
additional automated tests are needed.

## Findings and design

The [difficulty measurements](20261203_215011_s1_front_inc3b_sounds_options.md)
report agreement between individual acceleration rows and the normal grid.
The installed version 4 files retain the mean speed and acceleration and a
row count. They omit the individual rows. The [marker format](20261202_204005_s1_original_driving_model.md)
identifies an AI float separate from the slide factor. The existing parser
discards it. An audit using the project's text and marker parsers matched
every installed mean and every existing zone across all twelve layouts.
The direction-specific sources contain finite inputs. One marker exceeds
unity. Preserving its value avoids inventing a correction. The current
racing-line check covers the first path, with separate off-road reports for
the other paths. One layout has such a report.

Write version 5 of the existing driving JSON. Retain the old means and add
the five ordered fields from each difficulty row and the marker pace in
layout order. Convert linear rates to SI units and keep the last coefficient
and marker multiplier unscaled. Braking and skill use the rate interpretation
of the documented columns. Their effects and the handling of unusual marker
values remain separate questions for the driving measurements.

Check driver counts and means, finite ranges, row order and independent
marker fields with synthetic inputs. Update the receipt checks and standalone
index tool, retaining support for earlier installed data. Pin fresh CPU and
GPU recipes, verify both locks without running inference, and compare the
private regenerated layouts against the earlier sidecars field by field.

## Validation results

The CPU driving stage regenerated all twelve layouts from a private extraction.
The comparison checked 60 difficulty tables and 444 rows in file order,
including the shorter grids. Scaling the four linear quantities back to
source units recovered every value. All 191 marker factors and unscaled
coefficients matched their parsed inputs. After removing the new fields and
restoring the version number, every JSON record matched the earlier version
4 sidecar, including the 120 racing-line reports and source identities.

The GPU v41 and CPU v42 recipes both passed source verification. The
generation payload still has 47 files. A separate run of the pinned CPU
worker reproduced all twelve driving JSONs byte for byte with no inference.
No GPU work, game launches or
observations of private program state were needed for this audit.

The focused run passed 98 tests across `test_s1_drive_data`,
`test_s1_generate`, `test_s1_upscaler`, `test_content_index` and
`test_no_local_paths`. The two new recipes and this plan also passed the
privacy checks before staging.
