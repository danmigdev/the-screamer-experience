# Restore the Shadow's measured instrument panel (#154)

## What was observed

The local dashboard sheet and the matching original countdown frame
show independent gear lenses. The selected gear is bright while the rest
remain dark. A smaller inset lies above them. The recent day and night
cockpit frames show a row of coloured rectangles with no selected gear.
The bespoke cluster generates those boxes as solid decoration. Its lamps
list is empty. The custom branch also draws replacement dial faces and
additional fixed pointers absent from the source sheet.

## Approach

Start from the staged driving fit in its own worktree. Inventory this
car's local artwork and compare the measurements with the inventory.
Use measured image features for the instrument apertures, face art and
lamp placement. Keep separate recessed solids, lens surfaces and native
gear lamp parts. Keep the driver's approved seat, wheel, mirror, controls,
console and cabin fit. Respect the existing identity guard. Fail clearly
if a required source feature cannot be found. Never use a per-car table
of artwork coordinates as a fallback.

## Evidence and verification

Keep the inventory, input hashes, any derived material and CPU visibility
evidence private under `work/154_shadow/20261218_161108/`. Exercise the
builder with invented pictures and the local matched source. Check the
lamp functions, eye visibility, finite geometry, animated needles and the
night layers. The integration owner will pin new revisions and assess
the whole payload, native before and after frames under matching cameras
and maintainer approval. No installation, native runs or release here.

## Result

The shared measured-details pass found the original gear lenses and
small face. The bespoke builder now recovers the dark strip from its
outline and recovers a screw in the uneven rim only if it matches an
opposite screw's actual slot pattern. It fits the measured hood and
apertures together behind the wheel, uses the original face artwork and
measured sweeps, and exposes the gear lenses as native switched parts.
No new engine role or part kind is necessary. It preserves the approved
controls, wheel and seating, window trim, vents, mirror and console.

All 24 Shadow interior tests passed on the staged sources. The isolated
one-car generation succeeded for both paints with the existing paired
encoder. It accepted only colour changes, preserving geometry, atlas,
indices and part metadata. In the generated binary, the driver has a
clear line to every dial and lens centre at neutral steering. All 780
sampled needle vertex checks against the steering wheel and static
interior passed over thirteen positions including both endpoints.
The CPU images use the same overlay layer bias as the engine.

The private inventory describes remaining limits. Overlay previews
select individual lamp layers directly. They cannot verify native
switching or night emission. The existing fitted vents retain their
mountings and louvres. Their exact correspondence to the pictured
outlets is still open, as is maintainer review under matched cameras.
