# Enable eligible fitted-car materials on normal HD launches (#258)

## Observation and scope

The staged renderer and cockpit already use distinct surface roles. The
command-line option defaults off, so an ordinary installed launch bypasses
the finish even with new HD material tables. Check shell, contacts, tyres,
glazing and actual lamp evidence for every model. Locate the draw roles
after selection, paint swaps, cockpit placement and rendering.

## Approach

Use the reviewed staged runtime as a private baseline. Select the detail
automatically only on the new supported HD generation. Preserve original
and legacy behavior and retain explicit on and off testing switches. Keep
the Tiger's stock wheel surfaces unchanged. Missing evidence must fall back
safely. Show per-model decisions with verbose diagnostics. Preserve the
engine's driving state and generated source data.

## Verification

Check invented model and role cases with a CPU-only native test. Inspect
real fitted candidates and historical content with read-only CPU probes,
without running the game or GPU work. Keep baseline, candidate and patch
in `work/258_finish/20261218_160107/`. The integration owner can apply
the patch on the reviewed runtime and perform a separate engine review.

## Result

The intermediate body generation already carries replacement contact
surfaces. It only has one cockpit, so contact metadata alone would allow
unreviewed material changes. Automatic eligibility now requires a supported
shell and its contact, a complete fitted cockpit set including the selected
owner, an actual indexed body tile in the loaded HD atlas, glazing, four
measured physical tyres and a usable lamp pair. Reject non-finite bounds
and lens radii that cannot be encoded in the shell role. Evaluate the
selected body after changes to the grid and paint. Only reconstructed
wheels receive separate tread and hub roles.

The front end now forwards both finish controls and the HD override.
`--no-hd` disables the finish, `--no-car-finish` provides the visual control,
and `--car-finish` allows explicit comparison with earlier supported HD
shells. `--verbose` reports per-slot decisions, actual cabin, steering and
wheel role counts and any reason for skipping a shell.

- 33 native assertions passed. A standalone argument probe passed seven
  cases on both direct and front-end routes.
- Private CPU scene checks activated all seven models in both fitted
  lineups and generated revision 65 on the first three completed tracks.
  Each ten-car grid had ten cabin and steering pairs. Only the two cars
  with rebuilt wheels received additional tyre and hub roles.
- A swapped grid with five alternate paints retained all ten cabin and
  steering pairs. The Tiger kept stock wheel surfaces on both paints.
- Revision 47, the intermediate revision 61, a scene without HD textures
  and the disabled comparison each had zero active models by default.
  Explicit preview on revision 47 retained one eligible model.
- The private `finish_log.py` compares a single verbose HD launch with a
  matching control by slot, owner and paint. Three encoding cases passed
  and ten invalid samples were rejected. Use `--slots` and `--models` with
  the expected counts to detect truncated grids.

The private five-file patch is `finish-default.patch` in the verification
directory. It passed the clean application check on the staged runtime.
Rendered comparison and the full integration build remain with the
integration owner. No game executable or GPU was used for these checks.
