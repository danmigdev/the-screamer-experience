# Preserve progress during delayed settling of a stationary pair (#372)

## Goal and evidence

The earlier [stationary reset study](20261228_125336_s2_static_reset_contacts.md) removed the first false lap for a stationary pair. In a separate release check a manual local reset placed an invented two-car scene 2 mm short of a lap. The pair was clear beforehand. The other car had a prescribed pitch. After the initial separation, each car received only a vehicle position adjustment on two later fixed steps. There were no new reported events and neither car had planar speed or yaw rate. A positive gap between the footprints persisted between adjustments.

In four trials the two pushes occurred on fixed steps 10 and 18 and earned 2.105713 mm on step 19. In four other trials they occurred on steps 17 and 28 and earned 2.151489 mm on step 29. Each case finished. Sixteen level or previously settled trials stayed clear through step 30. The 24 controls without a reset remained apart throughout. Separate controls show that suspension can also separate a pair without any reset. These are measurements of the project on synthetic inputs. They do not measure original rules or establish frequency on installed courses.

## Design

Keep the existing first-step rule. Continue watching only after a clear stationary two-car grid has a forward correction from a direct pair overlap on placement. Both cars must remain stationary and active. Discard the watch on motion, a new ordinary collision, an impulse, an obstacle or a wall. Permit only quiet steps and vehicle separation during suspension settling. Consume only a positive projection change, before new input can earn distance. A clear interval by itself does not end settling. Use no timeout, distance threshold, solver change or arbitrary grace period.

## Checks

Use the earlier synthetic harness for the 48 near-line cases, including both slot orders and all no-reset controls. Retain the 234 placement cases, 168 two-frame comparisons, 84 solo observations, legitimate acceleration, prior overlap and negative displacement. Add a delayed acceleration and interruption control. Run the focused native tests on invented data. Only build the affected objects and fixtures against matching reviewed release libraries. Check that later push accounting leaves the actual contact response and pose unchanged.

## Results on the reviewed release

A private Windows x64 probe linked just the revised driver, race and synthetic fixtures with the existing release libraries from the reviewed build. The compiler reported identical race class layouts byte for byte, including size 4,576 and field offsets around the reset state. The latter still occupies one byte. All 12 reported size and offset checks on the two-car fixture agreed. No solver or scene source changed.

- The focused native fixture passed 580 checks, including the new delayed separation, interruption, retreat, impulse and no-reset cases. Existing shadowing warnings in the wall tests remained.
- The 48 near-line cases repeated exactly within each build. The previous release finished four on step 19 and four on step 29. All 24 reset trials now record zero earned distance through step 30. The 24 no-reset trials and the 16 previously successful reset trials were unchanged. Across all common samples the reported pose, gaps, motions and contact records agreed.
- In an extra 80 paired controls, 16 delayed accelerations began one or two steps after the first late push. They earned 0.946 mm on the first driven step and crossed on the second at 2.823 mm, matching early acceleration. The previous release had finished on the first driven step. The other 64 cases matched the previous release, including a new ordinary contact, a genuine impulse, an existing overlap with and without reset, interrupted rest, yaw, early acceleration and a level peer.
- The previous 234 placement cases, 408 contact records, 84 solo observations and 888 separate grid comparisons retained their reported results. All 168 two-frame synthetic physics traces were byte-identical to the reviewed release. Those short traces cover initial placement. The later steps were checked separately with the saved numerical records.

## Limits

The delayed cases use a prescribed stationary peer and observe 30 fixed steps. No original, installed race, physical device, restart, replay or rendering was tested here. This selective build only covers the standard release configuration. An initial mixed contact, an already overlapping grid, movement or a new ordinary contact invalidates the extension. The separate eight unresolved first-step credits in the earlier mixed-grid study remain outside this correction. A later credit after interrupted rest may therefore still occur. These controls do not establish wider traffic or recovery rules.

## Follow-up before changing the first step

The two complete builds matched the release trace twice each. The opt-in
build requires the matching setup define when compiling a probe. The
first probe incorrectly used the standard class layout and crashed.
With matching headers and flags, all 48 near-line cases and the 80
additional cases agreed between the complete builds. The only output
difference was the expected eight-byte size difference in the class
layout diagnostic. All 15 native batches and 355 focused tests passed.

Four more stationary finishes in the earlier mixed study involved
wall corrections on both cars. Compare the same pair with a single
car, no wall, tilted walls, rotated cars, active motion and both
slot orders. An observer on the position adjustment path and a clean
comparison agreed across 420 invented trials. In the four original
cases the car separation was lateral and the wall moved the player
forward by about 62 mm. In 128 stationary trials both cars received
both kinds of correction and the player finished without driving.
In 40 of those cases the car correction also had a longitudinal
component. In all 128 trials the peer already overlapped a wall.
The individual corrections cannot all be attributed to the reset.

Treat a positive projection change as unearned only during the
stationary placement step when both members of an otherwise isolated
pair received both position corrections in the ordinary solver.
Keep the existing clear initial gap and stationary tests, require
both bodies to be active and reject obstacles, impulses, unrelated
peer-wall cases and larger grids. Do not follow such a mixed contact
into a later step. Compare the 128 results and 292 controls twice
per build, including the 56 moving examples with identical source
masks. Keep the four ambiguous external velocity cases unchanged.
Rerun the earlier delayed settling and legitimate motion checks.

## Combined result

The [eight later finishes](20261228_125336_s2_static_reset_contacts.md#limits)
now remain clear through all 30 steps. The 24 controls without a reset
are unchanged. Both full builds reproduced those 48 cases and all 80
additional interruption and acceleration controls. The 16 delayed
starts retained their first driven movement.

The two complete builds each reproduced the 420 mixed trials twice.
Of these, 128 stationary results now retain the original lap and no
earned distance. All 292 other outcomes were unchanged, including
the 56 moving examples and 20 retreats. Contact events, solver source
flags, positions and velocities matched the previous run. In the
separate 234 placement trials the only changes to lap accounting
were four stationary finishes. The 58 continuation and 18 drive
observations matched. Four ambiguous cases involving externally set
motion remain, including two finishes. Their prescribed peer velocity
does not establish the movement of a real opponent.

The 168 two-frame synthetic traces matched across the two builds.
Compared with the first-step-only fix, 164 files were byte identical.
The other four changed only the local car's second `s` value to
exclude the unearned 62 mm. The independent command-line release
comparison matched SHA-256
`337e023d14f31f9689b0ec166ab2d47d0fcc0e3f9b60ac5cbdcda2f69e992d48`
twice on each build. The standard and opt-in executable SHA-256
prefixes were `c3b974af6100` and `731492cb60d1`.

The native driving test now checks the delayed state through a final
push and the first driven step. All 590 assertions passed. The native
fixture supplies contact eligibility directly. The private end-to-end
comparisons exercise the actual race ordering. No original timing,
physical input, installed recovery or traffic rule is inferred here.
