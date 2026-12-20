# Exterior reflection orientation (#24 and #25)

## Observation

The paired seated views show what looks like inverted road and sky in the
left mirrors of the Rising Sun and Panther, and a distorted reflection on
the Yankee. Preserve the existing exterior styling and the original eye,
arm and camera locations. Protect the known working views on the other
cars and both mounts on the centred car.

## Approach

Read the supplied generated body and cockpit data. Independently sample
each plate from the matching driver's eye. Check normals, winding, frame,
inclination and the directions reflected above and below the centre.
Test the eye-to-plate and plate-to-road segments against the geometry.
Distinguish a blocked flank or a reversed aim from a rendering defect
before editing source. Reuse the current body identity guards.

## Verification

Record the input hashes privately. Compare the old and corrected plate
while keeping other mesh fragments unchanged. Use invented tests for
any revised optical rules. Check each car independently and inspect
the fitted results before integration. No engine run, recipe change,
publication, downloaded data or change to a user's installation here.

## Diagnosis and correction

The generated plates have constant normals. A separate CPU replay of
the body's normal smoothing showed that the bevel shares positions with
the plate. Area weighting tilts the plate's edges towards that bevel.
On two left plates, reflected elevation decreases from bottom to top.
The same effect distorts reflections on other cars.

Keep the existing neighbourhood and crease calculations for paint,
seals and lamps. At the final write only, preserve the authored normal
of each reflector, including reflectors tagged for detachment. Verify
with a native fixture of a plate next to a shallow bevel, comparing
ordinary material normals with a control. This changes neither the
generated geometry nor the input to the shared smoothing pass.

## Results

The native mirror regression and breakaway checks passed. The fixture
exercises bare and breakaway-tagged plates against the same bevel. It
also verifies that the bevel's own smoothed normals match a control.

On the private seven-car sample the native pass preserves all 590 plate
normals exactly, up from zero. The other 282,439 body and lamp vertex
records are byte-identical across the two runs. An independent check of
the reflected vertical direction found 188 triangles with reversed
elevation before the fix and none afterwards. All 14 centre rays clear
the body and point rearward. The seated view of every left plate and
both plates on the centred car keeps the centre visible. At least 93%
of the sampled area on those plates is clear of the cabin and housing.
The other passenger plates lie outside the default field of view.

The native checks cover optical direction and geometry. Inspect the
matched seated images from a rebuilt renderer before visual approval.
