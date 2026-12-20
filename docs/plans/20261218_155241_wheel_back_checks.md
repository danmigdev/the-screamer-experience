# Individual wheel back checks for #24, #25, #26 and #27

Follow the Hammer pilot on a fresh integrated candidate. Run a separate
identity, paint and defect probe for Rising Sun, Panther, Yankee and
Bullet. Enable only models that actually show the same missing reverse
side. Retain all original artwork, geometry and driving inputs. Leave
the Tiger and Shadow untouched.

Use the shared staged-body and saved-contact guards. Offer one transaction
for generation while keeping a per-car path and validation. Test per-car
scope, mixed or stale repairs, repeated passes and failure rollback with
invented exports. Compare every enabled model at neutral, left and right
lock, rebound and compression, with wheel spin. Verify the original
contact surfaces and wheel support, HD material assignments, alternate
paints where available and the original single entry on the Bullet.
Store the private probes under the Hammer pilot run, with separate
original member and layout checks. No engine run or change to recipes.

## Result

The private `lineup3` sample matched every requested source member and
paint entry. Each tyre assembly was checked separately from its body.
Probe views found missing coverage only after adding the spinning hub
pictures. The Bullet retained its single automatic entry. Both entries
were present for each other affected model.

The staged generation API is
`wheel_backs.repair_all(source, output, extract, track)`. Run it after
contact preservation, before or after adding exterior mirrors. Supply
the forward source track for either direction. A true return means the
separate output contains the repaired candidate. A false return means
the input was already current and nothing was written. Single-model runs
use `wheel_backs.repair(source, output, member, pivots=pivots)`. The
five allowed members are checked individually against the matched wheel
transforms, contact revision and source geometry. A failed stage leaves
the source and destination intact.

The private `lineup3/index.html` compares the original and the candidate
on all five cars. The outside rim, steering left and steering right images
were identical before and after the change. The inside edge and underside
views gained only missing pixels. The stage preserves existing tyre and
fender overlap at extreme steering and suspension positions. It does not
cut the arches or alter physical wheel clearance.

The 21 invented tests in `fulltests.log` passed using the staged body
and contact dependencies. In `lineup3/verified.log` every model passed
its repeat check. All 13 entries and all 404 HD material keys still match,
including the six wheel keys. Both original atlas bytes and UVs are
preserved. The fitted and mirrored MAP1 candidate SHA-256 is
`cfb0ffa38bda7b53f42ede47e95ccadb860d7c087d1de4369df4aa86414d4167`.

## Coverage

The CPU rasterizer tested 1,584 assembled views per model. The Hammer
pilot recorded 10,145 back-only pixels before treatment and zero after.
For each follow-up model, a single pass compared the assembly with and
without the reverse faces using the same projected samples. The original
front vertex data was verified byte for byte before this measurement.

| Model | Back-only pixels before | Back-only pixels after |
|---|---:|---:|
| Rising Sun | 3,988 | 0 |
| Panther | 5,881 | 0 |
| Yankee | 9,050 | 0 |
| Bullet | 2,644 | 0 |

Separate wheel-only sweeps found zero remaining back-only pixels on all
four additional models. On the Hammer two isolated tyre pixels remain
when the entire car is hidden. Both were confirmed to be original rubber
behind opaque bodywork in the respective views. Neither pixel belongs
to a hub. See `lineup3/hidden.log` and the per-member coverage reports.

All twelve private v61 driving exports, the original model members and
the material libraries matched the receipt before testing. The repair
and repeat check passed on each forward and reverse layout. Original
buffers, atlas and trailer bytes matched, and no unrelated part or
contact draw changed. Input hashes matched again. The private
`lineup3/layouts.json` records both SHA-256 values for each layout.
The installed engine, road trace, visual approval and jet effects remain
part of the integration session.
