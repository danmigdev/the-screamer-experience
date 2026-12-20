# Upgrade the installed launcher for multiple cars (#296)

## Reproduction

A disposable installation made with v0.10.0 accepted an update built
on 9550d2d. The installed root launcher then rejected the new version.
The older launcher rebuilds an index containing the first car alone
and checks it against the entire installed index. The newer installer
kept that launcher even when it wrote an index covering more models.
Testing a fresh installation or running the new engine against an old
index misses this direction of compatibility.

## Design

Before publishing a version with any additional model, verify and
upgrade the root launcher under the installation writer lock. For setup,
use the release engine already checked by the local setup process. For
maintenance commands use the running installation tool. An inventoried
executable from a supplied package must never become the launcher.

Verify the old launcher against the recorded SHA-256. Persist the old
and new identities before an atomic same-directory replacement and
publish the updated metadata atomically. An interrupted replacement
must be resumable with the same verified engine. Reject unexpected
identities and reparse points. Keep the existing props compatibility
mode, CD link, unrelated metadata, profile and previous version. Leave
the version selection untouched until all checks pass. No changes to
generation, originals, gameplay, recipes or versioned inventories.

## Implementation

The setup process verifies the sibling engine against its local package
inventory again at activation. The stage and activate commands use the
running executable. A staged multi-car version made before the fix can
therefore be activated with the new tool. A first-car-only update keeps
the recorded launcher. The old track-props contract stays in force on
roots created before props were part of the index.

The writer records both SHA-256 values in `.bootstrap-pending.json`.
It verifies a new copy before replacing the launcher, then updates only
`bootstrap_sha256` in the existing metadata. A retry can finish with the
old launcher in place, the new launcher paired with the old metadata,
or the new launcher and updated metadata awaiting journal removal. Each
retry checks the new identity against the update build independently.

## Verification

Use synthetic multi-model receipts to check setup, separate staging
and activation, interruption on either side of the executable swap,
tamper rejection, pre-props compatibility, rollback and profile and CD
retention. Exercise a disposable v0.10.0 root with the new installer.
Run the check through the installed launcher after update and rollback.
Keep local installation outputs and original assets private.

## Local results

The release build passed all 20 track installation tests, including six
new regression cases. Both interruption points recovered. Tests rejected
a replaced launcher, a link and inconsistent journal identities. Both
repository path checks passed.

With the previous public Windows package and a private copy of its
generated content, the earlier candidate reproduced the failure on
the first installed check. A separate disposable v0.10.0 installation
updated successfully with the fixed build. The root executable matched
the new engine, validated the expanded roster, rolled back and restored
the update with the profile marker and selected CD intact. Running the
three menu scripts through that root executable passed 50 roster checks,
52 cockpit checks and 236 forward-race checks.
