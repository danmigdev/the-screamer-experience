# Follow the wood panel above the Hammer's instruments (#23)

## Goal and observation

Resolve the suspected step above the wood panel recorded on #23 and
check the adjacent raised console. Check the narrower lower rim on the
Rising Sun (#24) against its original knob housings and pod as a control.
The Hammer is body owner 2, with both gearbox paints. Both share the same
instrument geometry. No changes are intended to the car, driving rules,
view, controls or dial calibration.

I compared the owner's local dashboard artwork, the fitted outline and
the v94 standing-start render. The top of the wood runs smoothly across
the dials. The measured rim follows a shading edge over the left dial,
then changes to the panel edge over the right one. Across a short run
the measured gap shrinks by about twelve picture rows. This step survives
the hood loft, visible immediately above the wheel. The raised console has
its own front panel, a pair of knobs and four display windows. The adjacent
dash silhouette is continuous. The other car's narrower rim separates the
dials from the knobs and round pod, as the original picture does.

## Design

For a fitted wood panel, look for a well-supported warm upper edge in the
original picture. Correct only the uneven clearance above that edge.
Keep the existing layout for ambiguous samples, all other materials,
the outer ends and the sides. Preserve all texture boxes and the measured
positions of controls. Leave historical recipes intact. New generation
pins and installed renders are coordinated separately.

## Verification

- Add invented images covering shading, hidden areas, stable outlines,
  rejected evidence and unrelated materials.
- Check every dashboard using the original local inputs. Verify the panel
  location, projected rim, control clearance, both paints and the source of
  the console lip. Keep the local evidence in
  `work/23_hammer/20261220_104214/`.
- Compare the original with the previous installed frame and the corrected
  view for maintainer review. No game files or captures enter the repository.



## Results

The pivot, glass and body guard matched the Hammer before measurement.
The local input inventory recorded 786 hashes, including the extraction,
v95 scene, paint keys, cabin and tool inputs, plus source and native views.
The installed content lists both gearbox choices for the model.

The correction fits a quadratic through the upper boundary of the existing
wood sample mask. It rejects weak coverage, a steep or incoherent edge,
an already consistent gap, and fits too close to either dial. It eases
into the original shoulders. The indicator positions, dials, material
samples and texture box still come from the original fitted layout.

- All six track palettes yielded a smooth edge between the two dials.
  The former step of about eleven picture rows becomes a gentle incline
  of about two rows in the same interval. After the rolled rim is inset,
  the panel still clears the bezels by at least 3.36 stretched pixels.
  See `contour2.json` in the private run folder.
- The pilot changed only the static instrument surround. All other
  de-indexed triangle records, part descriptions and model metadata
  matched the earlier generation. The texture atlas rebased to identical
  source pixels. The two knobs and four radio display centres were visible
  in every probe across the console, with identical coverage before and
  after. The lip at the upper corner was unchanged.
- The focused suite passed 100 tests including four new synthetic cases.
  Its optional local fitted-cabin check was then run separately and passed
  on the Hammer and Rising Sun. The release build with the new recipe pair
  passed. The existing variable-shadow warning in PhysicsTrace.cpp remains.
- `review.html` compares the original picture, two matched CPU projections
  with the steering assembly hidden, and the earlier installed day and
  night frames. A native comparison and owner approval remain separate.

### Rising Sun control

The round pod stands clear of the cluster. A closer check from the reference
eye, with the steering assembly omitted, shows that the rolled rim masks
three of the four adjacent knobs. The separate probe in `knobs.json`
records 1, 0, 0 and 81 visible samples out of 81 per knob. This is a
distinct #24 fit concern. The wood correction never runs on that dashboard.
