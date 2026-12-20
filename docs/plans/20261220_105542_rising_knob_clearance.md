# Rising Sun instrument surround and control clearance (#24)

## Question and measured behaviour

The original picture shows two pairs of controls flanking the narrower
lower instrument panel, with a round display farther out. Check that the
fitted 3D panel preserves all four. The user identified this area in the
#24 follow-up to #148. Owner 3 has two gearbox paints and one dashboard
layout. Verify identity against the extracted wheel pivots and glass.

I compared the owner's local dashboard with a CPU projection of the
current cockpit from its own eye. With the wheel and hands out of the
way, the rolled rim remains in front of three knobs. Of 81 rays across
each knob face, only 1, 0, 0 and 81 encountered the controls ahead of
the rim. The first three centres lie 60–89 mm behind the crest. The
backing panel is registered for control placement but the projecting
rim is absent from that support query. The pod, gauges and lower outline
should stay where they are.

## Design

Fit the small switch housings from their measured knob locations and
sizes. Check their projected footprint against the instrument surround.
Build a raised support only where the surround masks controls and seat
the knobs in it. Preserve all other dashboards, dial calibration, camera,
steering and bodywork. Historical recipes stay frozen. New pins and the
installed engine check are coordinated separately.

## Checks

1. Test invented clear and blocked controls and verify support geometry.
2. Check the original cockpit geometry, projected control clearance,
   gauges and materials for each finish. Inspect the other dashboards
   for the same failure mode.
3. Compare CPU views and instrument light state, then use matched installed
   frames for visual acceptance. Keep all private data and evidence in
   `work/24_rising/20261220_105542/`.



## Results

The pivot and body guard matched with the owner's local files. The
private inventory recorded the inputs and tool hashes in `before.json`.
Both gearbox entries use this instrument layout. The other fitted
dashboards have five measured knobs between them. The Hammer's two
and the Yankee's three were already clear on all 405 probes. The
remaining fitted dashboards have no such controls. The Shadow uses
a separate instrument builder.

The correction samples each collar around its circumference. If it
crosses the raised rim, it seats the control just ahead of the crest
and returns a dark sleeve through the surround into the actual dash.
The button keeps the original measured angular position. The door
continues to meet the existing mounting footprint. The first pilot
revealed that following the rim alone left parts of a sleeve suspended
and that feeding the projecting cap back into the door fit moved a
panel. Both problems were corrected before the final comparison.

- All 324 control probes clear the rim. Each of the 624 rear sleeve
  checks reaches the backing or surround. Only the four knob ranges
  change in the pilot, 488 out of 43,048 triangles. The atlas samples,
  metadata, doors, indicators, dials and every other draw compare equal.
- All 244 tested glow, lamp and glass vertices across 15 draws stay
  visible past the new controls. In 15 steering and lean poses, even
  the bounding boxes for each moving triangle and each complete knob
  stay at least 196 mm apart.
- The 38 focused tests, including the invented control and real local
  cabin checks, passed without skips. The cockpit reader emitted its
  existing unclosed-file warnings during the individual opt-in check.
- `review.html` compares the original with two CPU views from the same
  eye, showing the controls with and without the wheel. The wheel and
  gloves can still pass in front of them. The CPU check covers projected
  visibility and material identity. In-engine lighting and owner review
  remain separate.
- The stanceJ release build using the new recipe pair passed. All seven
  runtime files were verified. All 12 native suites passed, including
  fitted lighting, scenery, tyre support and driving. The prior variable
  shadow warning in PhysicsTrace.cpp is still present. Build and suite
  logs are in the private run folder and `work/qstanceJ/`.
