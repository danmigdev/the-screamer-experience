# #352 | Check the origin of derived surface entries

## Goal and evidence

The [source field checks](20261228_145149_s2_surface_tags.md) compare road entries with the source table and compare corresponding face assignments across both rosters. At `3febf4a` an invented material-only copy of a road could keep the original raw grip, switch its kind to −1 and change its rolling effect without failing verification. The same contradiction on matching faces in both rosters also passed if another face still referenced a road.

## Design

Review the [surface writer](../../tools/surfaces.py), the S2 export path and the existing synthetic cases. Check the provenance of referenced entries only in the [edition verifier](../../tools/s2/s2_verify_edition.py). Preserve the distinction between the empty entry, a material-derived entry and a road with a nonnegative source ID. Zero is a possible source ID and a possible grip value. Keep the general codec, runtime, recipes and timing evidence unchanged.

## Verification

Reproduce the failures on invented exports before changing the verifier. Exercise genuine entry zero, source kind zero, zero and nonzero raw grip, legitimate derived values, unused rows, material-only references and corresponding faces. Run focused Python checks. Repeat the two structural comparisons against existing installed editions with fresh private reports and confirm input identity. No generation, renderer, playback, setup or original execution.

## Export contract

The [S2 export](../../tools/s2/s2_export.py) supplies its road source to [the track exporter](../../tools/export_track.py). The surface writer reserves entry zero for no surface and initializes every numeric field there to zero except kind −1. Its class-based entries carry a nonempty class, the derived flag and three zero raw grip values. Their normalized grip and effects come from class defaults. Only source-backed entries receive the road's raw grip. Terrain refinement and roster expansion preserve the entry table.

Apply these checks to the union of face and material references. The existing scene checks reject kinds below −1 and require a source-backed face. The new comparison leaves names and unused values alone. These requirements describe this edition's generator. The general [codec tests](../../tools/test_surfaces.py) also round-trip an invented S1 record with the default negative kind and nonzero raw grip.

## Synthetic results

On Windows and Python 3.12.6, the two new tests reproduced nine false successes before the change. Two concerned material-only references. Five modified the empty entry, and two modified a derived face in both rosters. Both tests then passed, including their positive controls. In a separate set of 46 invented controls the edition check accepted 17 and rejected 28. The codec rejected the remaining invalid empty class before writing. Signed zeros, reordered equivalent entries and legitimate nonzero class defaults passed.

From `tools/` the following checks passed all 83 tests without skips and verified all 69 recipe inputs and prepared dependencies.

```text
python -B -m unittest test_s2_verify_edition test_s2_scene_checks test_s2_verify test_surfaces test_s2_setup.SetupPayload test_no_local_paths
python -B -I s2/s2_generation.py
```

Consistent derived tags do not establish which material a source polygon originally used. The existing cross-roster comparison covers corresponding faces. It cannot prove the identity of material-only defaults after a later mesh edit. No effects, grip response, audio lookup or independent timing measurements follow from these checks.

## Installed structural checks

Ran `s2_verify_edition.py` in `--structure-only` mode with `--compare-hd` against the existing offline HD and GPU-derived HD installations in turn. Both reports matched the prior reports byte for byte. Each pair passed 24 CPU entries, 24 HD entries and all 24 corresponding HD packs, with no structural errors. Each report explicitly skipped 48 timing checks. All 384 installed files and selection records retained their hashes, sizes and modification times. The independent timing reference remains open.
