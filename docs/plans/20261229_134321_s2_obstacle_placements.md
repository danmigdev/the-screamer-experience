# #356 | Recover missing roadside obstacle placements for inspection

## Observation

The independently observed diverging rows of markers at the junction are missing in installed day and night views. Checking faces over the approach found road surface only. The supplied layout has a separate obstacle point list and a table of model references. The points have coincident horizontal handles. The model row occupies the elevation field. Their positions form the two independently observed rows and the end of one row lies near the measured rail contact. The road surface, collision wall and loose markers must remain separate.

## Design

Resolve placement, model and support from the owner's local files. Reject ambiguous input instead of guessing model rows or applying an unexplained height. Review the supplied geometry in an explicitly generated, isolated scene using the existing atlas, without changing production recipes or overwriting installed scenes. Keep the extra draw independent of collision, terrain, lines, and car geometry. A nearest road heading where no yaw is authored is an inspection convention. It requires comparison with the original. Which events affect a loose object and how an impact changes motion need independent evidence. Do not claim a static inspection is a simulation of these interactions.

## Verification

Use invented fixtures to cover placement, malformed input, scene bounds and isolation. Check every supplied layout and both rosters locally. Verify that an inspection leaves all existing contact inputs identical and that the ordinary release trace stays unchanged. Record the results without original assets or per-course constants.

## Findings

The new inspection tool is separate from the generation recipes. It uses the point list, three agreeing model columns, the highest near-coincident road support within one centimetre and the nearest recorded road direction. It appends an isolated final draw. This is intentionally a camera aid, with no placement or response in standard generated tracks. Its output folder must be new. For private HD review only, the harness paired copies with the same verified lighting and HD sidecars that belonged to the input.

Both standard and developer builds matched the released reference trace twice each. The ordinary Python suite passed 1,245 tests with 77 skips, including five new test methods in the passing set. Eight malformed scene controls failed as expected, covering wrong ownership, range alignment and bounds, overlap and absent game identity.

All 24 supplied exports were checked across both rosters. Sixteen produced previews, the other eight had neither model entries nor point lists. Where the source had placements, both rosters produced identical placement geometry. The original vertices, indices and all data following the indices were unchanged. The second generation reproduced every output digest. All sixteen three-lap comparisons matched on every CSV column except the machine's wall clock.

At the junction, both lighting variants produced paired recordings with identical pose and event bodies. All four recordings passed full playback. A private frame sampler compared twelve chase views at matching camera transforms with and without the preview for each lighting and texture configuration. The missing right row is visible in all six configurations. The left row intersects the recorded vehicle. The preview has no interaction rules, so it cannot establish impact behaviour or replace a normal race pack. The independent steering trial, timing checks and final visual acceptance remain separate.

## Cars-only inspection follow-up

The command-line inspection switch is assigned before the first scene update. Track hiding affects draw zero and the scenery filter starts after the separate preview draw. Check the preview's exact index range in a private, non-rendering observer before and after guarding its insertion. Exercise an ordinary view and cars-only inspection on the same scenes. Confirm that the car meshes remain present and that the ordinary view retains the extra draw. Use an isolated link with the existing object set and a replacement object confined to the observer directory.

The isolated developer build reproduced the leak on all 16 cars-only samples before the guard. The observer checked two consecutive updates on eight inputs, covering both lighting variants and both rosters without HD, plus the first roster with each matching HD set. A fresh scene was loaded for each mode. The HD cases used byte-identical scene files and confirmed the HD atlas was loaded. After guarding the draw, no visible range overlapped the preview in any of the 16 cars-only samples. All 16 ordinary samples retained exactly one matching range before and after the change. Every sample kept all ten car bodies visible in the draw list and hid the track only in cars-only mode. These are draw-list checks without rasterization.
