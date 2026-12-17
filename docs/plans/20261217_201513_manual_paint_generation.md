# Installed manual paint generation for #35

## Goal and measurements

Expose the second paint for the installed player model in CAR SELECTION
and in a race. Keep the existing automatic, other cars and older
installations usable. The manual gearbox evidence is recorded separately.

The local menu converter already selects the second group of four frames
for an alternate car colour. The race converter distinguishes the lit
and unlit lamp frames in each group. All six supplied forward courses
retain the alternate texels in the ordinary SCRM atlas. In the installed
model 16 keys change, including the two lamp states. None had matching
alternate HD rectangles. The paired reverse geometry uses the same keys
and atlas. The key maps differ between forward courses.

In a private in-memory check on all six forwards, changing only those
texture addresses before building the cockpit changed only packed vertex
colours. The positions, normals, texture coordinates, part records,
indices and atlas stayed byte-identical. No original data or generated
files belong in this contribution.

## Design

Derive a validated material mapping from the local model and material
table. Build the cockpit with each paint in memory, retain the automatic
as before and save only checked colour differences. Add a bounded SPNT
sidecar per forward course with the texture mapping and colour changes.
Include those keys in the standard HD pass and its independent validation
for both directions. Keep the existing HD table and cockpit formats.
Bind the new outputs into the recipe and receipt. Preserve all issued
recipe files and support old inputs without this sidecar.

## Verification

Use synthetic mappings, lamp states, colours, malformed data and receipt
tests. Check both new recipe locks, then exercise the CPU stages against
a private copy of the generated first course and its reverse. Check the
old scene, automatic cockpit and original HD materials remain usable.
Provide the generated sample privately for runtime integration.

## Implementation and first check

The cockpit pass now precedes HD conversion. It writes the ordinary
SCKP and compares a second build in memory. The SPNT file keeps a
strictly ordered texture mapping and a sparse list of vertex indices
with previous and new RGBA values. Multiple source materials can share
a destination. Texture addresses use the same linear stride as the
scene. Some valid tiles span a row boundary, so bounds checks use the
last addressed texel in the full atlas.

The new locks are GPU v39 and CPU v40. The receipt inventories the six
forward paint files alongside the existing HD assets. Earlier recipes
are unchanged. Standalone conversion without an explicit paint request
keeps its old set of materials. Reverse validation accepts older pairs
without a paint file. The setup payload allowlist includes the new
generation module.

In the first private CPU check the pinned cockpit and HD stages ran on
the first installed scene. The reverse, driving and camera stages then
rebuilt its paired layout. Both passed track validation. The paint file
was 11,404 bytes, including 16 source keys and 931 colour changes. The
two lamp states retain separate source keys. There were 15 additional
HD tiles because two mappings shared one destination. The source scene
and automatic cockpit retained their original hashes.

All 95 focused tests passed. A repeat on all six forward circuits preserved the automatic cockpit hashes. All twelve layouts retained the original HD keys and animation sequences and gained fifteen alternate tiles each. Two private CPU generations of the first pair matched byte for byte for paint, cockpit, metadata and HD outputs. The five synthetic paint tests are now in the shared Python suite.
