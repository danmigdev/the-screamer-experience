# Keep the original car contact surfaces (#22, #126–131)

## Goal and evidence

The approved Tiger stage keeps the original wheels and the body from
#126. The separate wheel prototype is out of scope. Use the same contact
preservation step with each of the six body-only adapters.

The body adapters append their replacement vertices and indices to a
local SCRM export and repoint a single body part at that new range.
Revision -1 leaves the original range in the file. BuildCollision uses
the visible shell unless the loader supplies a contact range. A visual
change can therefore affect the original footprint and mass. In addition,
setting the reconstructed flag changes suspension and CarBox behaviour.
BuildSuspension reads the original tyre vertices and wheel pivots directly.

## Design and verification

Given the export immediately before and after the body stages, validate
the pairing and each runtime owner. Require the original vertex and
index buffers as exact prefixes and all wheel parts and other data
unchanged. Retain the staged body ranges and all visible geometry. Add a
kind 6 reference to each original body range and mark its corresponding
body with the legacy contact revision. The loader patch against #255
must require the matching contact revision and preserve legacy physics.
No other stage, vehicle geometry, game files or installed content change.

Exercise invented single and multi-owner scenes, mismatched data and
revisions, changed wheels, atomic replacement and repeat validation.
Check the available staged scenes against their source exports, including
forward and reversed layouts. Compare every contact triangle, all wheel
parts and the complete visible buffers. Native trace and integration
checks are separate. Keep all private artifacts and the isolated #255
patch under `work/22_contacts/20261218_151601/`.

## Interface

The adapters establish the model identities against the original members.
Use those verified runtime owners for the whole set of body-only changes
between the two files. Leave any #255 stage in both inputs. Run before
the optional mirrors. The command accepts multiple owners in any order.

```
python -I -B tools/car_contacts.py ORIGINAL.scrm REBUILT.scrm OUT.scrm --owners SLOT [SLOT ...]
```

`preserve_contacts(original, rebuilt, output, owners)` returns true for
an atomic write. The private rebuilt file can be replaced in place.
Repeating with an already paired input validates the entire pairing,
returns false and leaves the output untouched. The source path is
protected. The adapter checks both original wheel draws at all four
corners, every unchanged part record, original geometry prefixes, the
appended body ranges and all trailing bytes.

`loader.patch` applies to #255 and keeps its contact requirement for
revisions -7 and -8. Revision -9 bodies require a matching -9 contact
reference to an earlier index range. Reserved revision -10 lets a later
mirror pass keep the same contacts. Both retain legacy physics.

## Result

The five asset-free tests passed, including altered wheel data, bad
contact records, multiple owners, no-op validation and simulated rename
failure. The private loader patch passed an application check on #255.
The independent verifier recorded 84 paired scenes in `verified.jsonl`.
All 12 combined v53 layouts and 72 isolated v47 body stages matched the
original export hashes in their respective receipts. All visible buffers
and trailing chunks matched the staged scenes byte for byte. All original
contact triangles, wheel records and indexed wheel vertices were
identical. All 84 repeats returned false. The combined MAP1 SHA-256 is
`8bf1185d6c91aa3817d37903c686b16b5d75414037245043a85a31f7c42974b2`.
Engine traces and maintainer visual review remain separate.
