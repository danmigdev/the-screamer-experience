# Night road light on shaded car surfaces

## Goal and observation

In the owner's private night turntable the side opposite the row of floodlights is nearly black. A matched door crop before and after the wheelhouse work gives the same result. The daylight view is readable. The two exterior door textures agree closely in colour and the textured panels face outwards. The inverted untextured faces belong to the separate inner lining. The local floodlights illuminate the track from one side and the moon is on the same side. The current paint reflection sees a weak night environment. There is no road bounce to return any of the nearby pool light to the vehicle.

## Design

Estimate reflected light from nearby road points only where an active fixture lights the ground. Prefer a per-car CPU calculation using the selected fixture positions, measured cone angles, range, incidence and distance roll-off. Apply a restrained contribution to shaded, opaque exterior surfaces using their outward normals and height above the road. Preserve paint texture, wheel shading, direct lights, weather and light budgets. Daylight, unlit stretches, glass, cockpit and unrelated draws must not acquire a fill. Do not copy any game-specific data, alter meshes, camera or gameplay, or change recipes.

## Validation

Compare paired means from the private daylight and night views. Use synthetic cases for a road inside and outside the light cone, an unlit road, daylight, a high or turned surface and the fitted vehicle's opposite sides. Use the private source lamps to estimate the size and continuity of the change before any matched render. Keep CPU work light while guarded generation is running. Leave actual engine comparisons to integration.

## Pilot results

- The matched door regions were almost identical before and after the wheelhouse change. At night the shaded panel's mean red channel was about 9 out of 255 compared with 150 on the lit panel. The same side by day was about 129.
- One probe per eligible opaque draw uses only active fixtures and pool lights. Its bounded RGB and road height are appended to the object constants. The shader weights the returned light by remaining shadow, vertical clearance and normal direction before the vehicle finish. Beam depth, glass, cockpit trim, mirrors and the motion mask do not use the return.
- The standalone native finish suite passed all 57 checks. MSVC accepted the renderer in syntax-only mode. DXC compiled the scene vertex shader and both versions of the main pixel shader. Reflection retained every prior field offset. Both the old and new root descriptions passed the native CPU serializer. The new scene signature uses 63 of 64 words.
- With the private fixtures, the model predicts an addition about 8% of base red on a shaded mid-door sample before finish and reflections. A directly illuminated opposite panel receives zero. The predicted RGB stayed constant through a full orbit. More than a third of the sampled route had no fixture return.
- This approximation samples the nominal ground plane. It does not trace an additional ray for obstruction, read road colour or change what reflection rays see. Test integration with matched light and dark sides, a daylight control, a moving pass into an unlit stretch, glass, a cockpit mirror, replay and DLSS. These comparisons remain pending.

## Native calibration

A matched four-second rotation with the tighter wings and round shoulders
gave a mean red channel of 8.69 without the return and 17.74 with it on a
shaded door patch. Even with the number visible, the panel remained too
close to black. Try an earlier roll-off for painted surfaces on lit roads,
bounded by the shader's shadow transition width. Keep the existing wheel
response, which already separates the tyre from the arch. Compare opposite
panels, a daylight control and weak or absent illumination.

The follow-up engine rotation measured 36.38 red on the same shaded
panel, against 8.69 in the control. The opposite panel changed from
145.06 to 145.18. At noon the same two pairs were 119.81 to 119.80
and 63.18 to 63.17. These are averages on decoded clips. They
include codec variability and are not pixel equality checks. All
twelve native suites passed on this calibration, including the faint
light, wet surface and spinning wheel checks.
