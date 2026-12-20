# Fit the Shadow steering column and driving posture (#258)

## Observation

The owner sees an unusually long exposed column ahead of the wheel and a
driver whose build looks small in the seat. The original dashboard view
sets the visual reference for instrumentation. The wheel depth and the
seated driver's proportions are local design choices of the 3D cockpit.

## Design

Measure the fixed cluster face and the moving steering assembly in the
car's own cockpit frame. Leave a short exposed section where the wheel
meets the shroud. Adjust the visible driver and arm lengths together,
keeping the approved seat, eye, rear-view and side mirrors, dashboard and
all other vehicles unchanged. Retain the identity guard and the native
two-bone reach limit. Keep the approved paint variants aligned.

## Verification

Record the input hashes before and after the private build. Test synthetic
clearance and reach limits, then exercise the supplied model across the
steering and body lean range. Inspect close-up, driver and side views,
including clearance at the dashboard, roof and seat. Compare all unrelated
pack records with the prior build. Keep all generated data and comparison
frames private. Coordinate the production pins and native checks separately.

## Implementation and evidence

The old shaft combined a fixed tube with the dashboard recess divided by
the shaft's forward component. In the side view a long straight tube ran
between the wheel and the low edge of the pod. Move the wheel forward by
105 mm and lower its centre by 37 mm. Move the instrument face along its
previous sightlines, allowing for the swept rim, gloves and rolled edge.
Keep the back of the surround on its mount. A fixed tapered housing with
a bored bearing leaves 40 mm of bellows visible behind the hub. The
instrument light follows the gauges. The fascia, outlets, console and
seat stay in place.

Raise and widen the shoulders, bring the upper body forward from the
same hips and give the jacket and sleeves more volume. Lift the helmet
slightly within the existing roof. The 360 mm upper arm and 340 mm
forearm retain the current two-bone solver and moving wrist anchors.

- All 27 synthetic interior tests passed. These include the closed bore,
  a full-turn swept clearance bound, neutral outlet and instrument rays,
  the steering and lean envelope and independence from the seat setting.
- A private seven-model build used the supplied extraction and generated
  the automatic and alternate paint data together. The shared atlas,
  wipers, eye and camera, and all six other models' records, de-indexed
  geometry and metadata match the preceding body-revision control.
- On the generated driver, 65 steering angles crossed with nine body
  leans gave 585 poses. The furthest wrist needed 678.19 mm of reach
  rounded up, with error below one nanometre. No leg triangles crossed
  the wheel, gloves or sleeves. The helmet cleared the roof and lining,
  with at least 26.5 mm to the roof datum. All seven lens centres and
  their 336 rim samples were clear of the steering assembly at neutral.
- Reviewed private CPU eye, side, lock and hub views. The input hashes
  were rechecked. The integrated recipe revisions and native checks are
  separate steps.

## Native preview

The maintainer accepted the paired in-game views of the revised posture,
steering column and front wheel position. The local comparison has 13
matched cameras, including both sides, the two finishes and the illuminated
instruments. A native screenshot from the driver position used the same
eye, target and field of view as the control.

The new Real-ESRGAN and CPU recipe revisions are v94 and v95 respectively.
Both preflights verified the 31 original inputs and 63 source hashes. Only
the interior module, cockpit generator and revision selector change in
these two source lists. Existing recipes are preserved. The private
preview is separate from fresh generation and installation tests.

## Fresh installation

Both complete generations finished and verified all 79 stages and
357 files in each profile. The twelve layouts kept the same cockpit
geometry between profiles. Installed v94 day and night frames of the
driving position matched the two accepted preview images byte for
byte, including the driver's hands, instrument hood and mirror view.
A 1,200-frame instrument run in each installation recorded the moving
wheel, gauges, gears, night lighting and wipers. Neither run showed
a hand attachment error at the recorded precision.

The first recorded pause input arrived at car selection. Corrected
the private script to confirm the car before pausing and repeated
the day and night sessions from a new profile. In both 750-frame
recordings the high forward seat moved independently of the wheel,
the left mirror preview responded at both extremes, the confirmed
seat survived cancelling a reset and the grid stayed still. The
upper windscreen surround is visible at this extreme. The default
position and the adjusted position are separate comparison frames.
