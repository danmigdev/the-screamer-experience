# #375 | Validate matched views for the private geometry review

## Goal and observation

The [previous review](20261226_185156_s2_geometry_review.md) compares views
at several distances. An image pair by itself cannot establish that the camera
and scene matched. This increment checks review evidence independently of
the renderer. It leaves the acceptance review open pending #352.

## Design and verification

Inspect the existing capture workflow, then check reported pose and scene
identity for paired original-resolution and enhanced views. Distinguish an
incomplete batch from a completed comparison. Exercise missing and mismatched
pairs with invented fixtures. Keep paths, local captures and derived data
private. Do not generate images or change the engine, recipes or gameplay.
Record the exact test results and outstanding visual checks here.

## Repeat the comparison

The existing screenshot tool records different views on a single tier.
The [new comparison](../../tools/s2/s2_view_pairs.py) reads two content
indices and an independent catalogue of expected tracks and cars in
the [coverage format](../../tools/s2/s2_coverage.py). It checks the
requested model owners and hashes each SCRM file once. The same bytes
must back the same selection in both tiers. HD sidecar presence comes
from the coverage check. #352 owns validation of the actual pack.

```
python -B -I tools/s2/s2_view_pairs.py CPU_INDEX HD_INDEX EXPECTED
python -B -I tools/s2/s2_view_pairs.py CPU_INDEX HD_INDEX EXPECTED --views CPU_VIEWS HD_VIEWS
```

For private camera checks use a JSON object with `tier` set to `cpu`
or `hd` and an array named `views`. Use one row per layout and view.
The [invented example](../../tools/test_s2_view_pairs.py) illustrates
the complete pair. Each row has the following fields.

| Field | Observation |
| --- | --- |
| `track`, `view` | Indexed layout ID and one of `near`, `mid`, `far`, `pan` |
| `scene_sha256` | SHA-256 of the SCRM used for this view |
| `size`, `frames` | Output width and height in pixels, and the frame count |
| `camera_fix` | Numeric `--camera-fix` arguments in engine order, with eye and target in metres. A moving shot adds the second eye position and duration in seconds. |

Use the same engine, simulation clock and display settings for both
tiers. The tool checks the reported values. It cannot infer the actual
camera from a picture, assess the speed of a pan, classify a defect or
verify that the two renders used the intended settings.

## Results

On Windows at `6a71bd6` the pinned Python environment passed 27 tests
without skips. Run from `tools/` with the following command.

```
python -B -m unittest test_s2_view_pairs test_s2_coverage test_s2_installed_races test_s2_installed_smoke
```

The CPU and offline HD indices matched across 12 layouts and 240 car
selections. The 24 corresponding SCRM files were byte-identical.
Matching geometry inputs do not establish renderer parity. The private
camera check reported a skip because paired records were unavailable.
No new captures were made. Near, mid and far views and a fast pan for
each layout still need visual review, including the before and after
evidence for any corrections. Keep #375 open.
