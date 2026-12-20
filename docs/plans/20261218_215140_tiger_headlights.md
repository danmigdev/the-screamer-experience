# Tiger headlamp placement (#22)

## Goal and observation

The owner reports that at night the bright areas sit on top of the bonnet above the painted lenses. Verify this against the private installed daylight and night views, both body finishes, the source texture and the geometry used to position lamps. Keep the existing driving model, beam switch, original wheels, proportions and artwork intact.

## Design

Trace the lamp detector and each consumer of its results. Derive a fix from a measured property of the owner's model. Use local geometry and frame colours, with no dimensions or palette values copied into code. Preserve the other cars and existing fallback. Keep all generated material and private comparison views out of version control.

## Additional case and measured cause

The comparison also exposed the same central glare on the Yankee plate. The current detector averages all bright neutral texels in each half of the nose. A bright number sharing the lens panel or a plate on the bumper can bias it inward and inflate its radius. On both affected shells in ordinary daylight layouts, the weighted centres lie in the central area and both radius estimates hit the upper limit.

Revisit only ambiguous painted pairs on the body-only fitted shells. Seek compact symmetrical patches on the outer front surfaces. Permit dim neutral glass on upright faces, while rejecting highlights on shallow top faces. Retain the established beam dip by taking the horizontal component of the fitted lens orientation. Keep the existing estimates when the evidence is one-sided, diffuse or mismatched.

## Additional body and light emission

The same double clamp exposed a second mechanism on the Bullet. Pale paint extends outside two much brighter cores. The original night variant of the Yankee also has lit cores on top of its nose. Seek a compact, nearly white pair first. Use the upright grey patches only if there are no such cores on either side. The original support for other cars and older shells remains unchanged.

In the private HD sample the source neutral glass falls below the threshold for lens emission. The bloom texture also follows a sphere around the forward-shifted shadow origin, spreading the emission over nearby paint. Distinguish the two fitted lens types in the existing light flags. Measure the falloff at the panel and retain the forward offset for shadow rays. Use a short horizontal aperture and a neutral threshold for the dim glass. Check emission against both painted shells with the unmodified HD colour tiles, then compare to the detector-only pilot.

## Verification

The native beam tests use invented samples for clamped and compact estimates, one-sided glare, mismatched patches, glass eligibility and the transfer of lens flags without changing the shadow origin. One bright patch vetoes the dim fallback because the result is ambiguous. Only a complete absence of bright patches permits the upright glass pass.

The detector and panel-emission candidate passed these private checks before the combined build.

- All 78 assertions in the focused high-beam, rear-panel and finish executables passed. All nine scene shader entries compiled, including both ray-traced pixel shaders.
- A standalone CPU probe compared the prior and revised lamp measurements across all twelve generated layouts. Only the three affected front pairs changed. Rear lamps, the other four front pairs and the legacy opt-out matched exactly.
- The existing race and four impact traces supplied 276,100 transformed lamp observations. Both facing and placement remained within bounds, with no broken pairs.
- The CPU probe sampled the visible body triangles with the original atlas and bilinear HD texels, using the same two light flags and surface falloff on each available finish. All 120 side, finish and layout cases lit the expected patch. The largest estimated distance from the fitted centre to the emission centroid was under 14 mm. This measures the lens term before reflections, bloom and glow sprites.
- The 50 recorded source and generated input digests matched after testing. No wheel, model, physics or recipe change belongs to the lamp fix.

The integration comparison uses the separate front-fender correction on both builds. The first detector-only pilot still illuminated nearby paint. A second pilot retains the same lamp positions and confines the emissive term to the fitted surface. Matched native views, visual approval, shared regression tests and sign-off remain integration steps.
