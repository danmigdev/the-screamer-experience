# Exterior wheel clearance on the Shadow (#125)

## Goal

Measure clearance to the rebuilt body and the road for each moving wheel.
This is a check of the remaster's generated geometry and renderer. It
requires no reconstruction of original program logic. Keep the physics,
the body and all installed content unchanged. Record any confirmed
intrusion separately for repair.

## Inputs and measurements

Use a fresh private directory and hash the generated content and its
source extraction before and after the check. Match the body with the
wheel pivots from its own model archive member, then inspect the engine's
pose limits, draw transforms and contact constraints. The automatic and
manual versions share geometry. Colour differences belong to #19.

## Approach

Compare posed wheel surfaces against body triangles in model space.
Measure the tyre against the support plane separately. Include full
steering each way, full compression and extension and intermediate
positions during spin. Distinguish a geometric intersection, a gap,
touching surfaces and any exposure to the outside camera. Describe
the limitations of a finite sample.

## Verification

Test the measuring method on invented geometry, check the native tyre
support tests and compare with recorded contact scenarios. Inspect the
extreme poses and a rotating 900-frame, 60 Hz exterior video at 1920
by 1080. The video, pose tables, hashes and raw diagnostics stay local.
Record the results and any follow-up issues here.

## Results

The local CPU v45 generation supplied the first forward track, HD atlas
and matching extraction. All 356 generated payload hashes, the extraction
members and 47 tool pins were verified against the receipt and matching
source snapshot. The final hashes of the 358 content files and 712
extraction files match the initial hashes. The engine tests used the
generated track directly. No new generation or installation was needed.

### Stationary rig

Run from the repository with matching paths in place of CONTENT and
EXTRACT and a new path for the output.

```text
python -I -B tools/check_shadow_clearance.py CONTENT/MAP1.scrm --extract EXTRACT --track MAP1 --out work/wheel-poses.json
```

The check requires the current repair revision and the source wheel
pivots. It uses the engine's rotating hub and fixed-roll tread, turns
the front wheels around their centres and imposes travel relative to
the level body. The ground is the support plane one measured tyre radius
below the wheel centre. Each wheel-to-body distance is the minimum over
both moving surfaces. A vertex-pair upper bound, boxes and spheres prune
the search. The remaining triangle pairs are checked for plane crossings
and closest face, edge and vertex features.

The rig used the two limits of the classic steering lock at rest (18
degrees from `ClassicCore::SteerLock`), the wider scene limit in both
directions (0.55 radians), and straight ahead. Rear wheels remain straight.
Each pose used all three travel settings from `ScreamerSuspension.cpp`
(80 mm compression, neutral and 120 mm extension) and five hub angles.
All 180 corner poses passed. Minimum clearance was 6.36 mm. The level
tread-to-road gaps were within 0.00003 mm of zero.

A private diagnostic build of the renderer held the car stationary on
a flat start straight. It drove the wider steering and suspension ranges
through four cycles over one camera rotation with the hubs spinning,
using the engine's usual wheel and body draw transforms. A second orbit
at 4.65 m avoided a trackside post. The private video is 900 frames at
1920 by 1080 and 60 Hz. Frames at 1, 7 and 13 seconds were inspected.
The initial scene update precedes the first recorded frame. A separate
triangle search with a spatial tree measured each of the 3,600 recorded
wheel poses using the actual draw matrices. The smallest gap was 6.11 mm
on the rear left at video frame 123 (zero-based). This is a staged
envelope test. It excludes the changing angles between chassis and body
found during real driving.

### Road and body tilt

The native tyre support tests and all five standard Shadow contact
scenarios passed. The largest apparent tread penetration into the road
was 0.031 mm rounded up, within the runner's 2 mm limit. These checks
cover the road, other cars and walls. They leave the gap between each
car's own tyre and body unmeasured.

A separate pass reconstructed tyre triangles using each trace's wheel
centres, steering angle and chassis basis. Transforming them into the
drawn body's frame accounts for its independent tilt. The trace omits
hub spin phase, so this pass covers the tyres only. The spatial search
found 918 intersections among 98,432 tyre poses from the normal race
and rear, wall, T-bone and side runs. Rechecking each against all
non-matte surfaces isolated 802 crossings confined to the matte liners,
trim returns or underside. The other 116 also contacted non-matte
surfaces in the normal race.

The standard 130-second race reproduces both right-hand contacts on the
other instance of the same model. The trace checker returns a nonzero
exit status and keeps a JSON report for this failing example.

```text
tse.exe --track CONTENT/MAP1.scrm --sim-only 130 --physics-trace work/race.ptrc --music off --no-damage --verbose
python -I -B tools/check_shadow_clearance.py CONTENT/MAP1.scrm --extract EXTRACT --track MAP1 --trace work/race.ptrc --slot 7 --sample 6493 --out work/wheel-tilt.json
```

At sample 6493 the body tilts about 7.19 degrees relative to the chassis.
With the front right at full bump, an outward ray from the centre of an
affected painted triangle reaches the outermost body face about 0.09 mm
away and exits the tyre about 3.53 mm away. The tyre therefore protrudes
about 3.44 mm beyond that surface on this ray. The rear right also
intersects at full extension. Some crossings are hidden behind other
panels. The private review includes a horizontal section through the
front contact and a level-body control at the same steering and travel.

The combined tilt and travel defect is tracked in #255. This completes
the measurements for #125. Final acceptance of the Shadow in #20 still
requires a repair and a repeat of the moving checks.

### Test coverage and limits

Nine asset-free tests exercise crossing, coplanar, separated and collapsed
triangles, broad-phase selection, front and rear motion, the extraction
guard and trace transforms. A local comparison of 100 random triangle
pairs against independent constrained minimisation agreed within 0.001 mm.
The measurements describe the sampled geometry and simulation steps.
They are not a guarantee of continuous clearance or a count of visible
pixels. The review files and raw traces remain local.
