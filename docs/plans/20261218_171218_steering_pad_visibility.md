# Keep fitted gear displays visible at rest for #154

## Evidence

Original internal camera recordings show the Yankee indicator advancing
down the strip through the highest gear. The final digit is visible in
each of three manual trials. In the first fitted display build the ray
from the driver to that final digit hits the steering assembly with the
rim centred. Other displayed states already clear the wheel.

## Approach

The first hypothesis was the high pad. Both pad variants hit the same
triangle at 92.51 percent of the distance to the mark. The triangle is
on the steering column near its mounting point. The pad also clipped the
lower edge of the digit. Test the original shaft against the actual gear
centres after the driver's reach is solved. On obstruction, taper its end
through the boot and reuse the low pad. A concentric shaft stays centred
as the wheel turns. Preserve the existing round lamp and shift indicator
rules. Leave the eye, grip, wheel axis, reach and gear artwork untouched.

## Checks

Rebuild the affected model with its archived scene and extraction. Compare
before and after neutral wheel rays to every gear mark using the stored
geometry. Check unchanged dial pivots, camera, wheel controls, inactive
artwork, atlas and other cars. Exercise synthetic high, low, off-centre
and absent indicators. The integration owner handles any new recipe,
engine comparison, final approval and broader generation tests.

## Result

The opt-in test failed before the change, including with only the low pad
enabled. All 16 fitted-cabin tests passed with the correction and the
archived scene and matching extraction. A synthetic regression verifies
the centre and four corners of an obstructed digit. High, off-axis,
inactive and absent marks leave the original steering geometry unchanged.

A separate generation on either side of the change confirmed that the
baseline wheel positions match the original integrated output exactly.
On an 11 by 15 grid covering the last digit, 119 of 165 rays were blocked
before and none afterwards. All state centres are clear. Exactly 143
steering assembly vertices changed. All other vertices, part and model
records, indices, atlas data and generated cockpit metadata remained
byte-identical. Replaying all seven recorded steering poses with their
own mark centres through both shaft builders left the other six meshes
unchanged. This last comparison covers the assembled steering parts,
with a full new fleet generation reserved for integration.
