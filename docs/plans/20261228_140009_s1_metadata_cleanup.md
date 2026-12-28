# #403 | Remove the temporary metadata after a failed switch

## Measured failure

On Windows with the installation code at `18f9a44`, a held or read-only
`current.json` prevents S1 rollback and reactivation. Both operations
report the failure, preserve the current selection and work on retry.
Each failure also leaves a new 288-byte transaction file in the root.
Four files remained after four refusals, successful retries and another
update and rollback. The same issue reproduced with and without the
opt-in setup worker. Both titles' profiles and an attached S2 workspace
remained intact.

## Design

Keep the existing transaction and error messages. Limit cleanup to the
specific private temporary file created by the failing operation, with
no search for existing files. Preserve the previous selection and any
unrelated transaction, lock, profile or workspace. Do not disturb
ordinary upgrades, bootstrap recovery or another writer's work.

## Verification

Use the repository's synthetic installer fixtures and disposable homes.
Reproduce the failed regression on an unchanged build. Verify the
selected and previous versions after each refusal, retry both operations
and check their exact effects. Include a pre-existing similarly named
sentinel, the ordinary menu relaunch, both titles' health and unrelated
file hashes. Check held and read-only Windows cases and report skips.
Do not touch an actual installation, release package or original files.

The original write handle must close before the write-through move.
Retain an attribute-only handle to the created file through that
operation so its identity cannot be recycled during cleanup. After
a failure, open the exact temporary name exclusively without following
a reparse point. Require a matching file and volume identity and a
single regular file. Dispose through the verified handle. Missing
identity information, changed ownership or a busy file must leave the
file alone and preserve the original refusal.

A separate check replaced the contents in place and kept the file ID.
The first ID-only guard removed the rewritten file. Also require the
same size and exact bytes from this write, checked in small blocks
through the verified handle. Only a failed publication takes this path.

## Results

The two pointer tests caught three leftovers with the unmodified
release build, one on a held activation and two on read-only rollback
and reactivation. Both Windows x64 variants were then relinked with the
changed installer and matching unchanged objects. Each passed 17 selected
installation cases and both source privacy tests. The bootstrap test
also checks that a blocked update leaves its recovery journal intact
and creates no stray transaction file.

An independent synthetic mixed install on each variant exercised
rollback and reactivation against both a held and a read-only pointer.
All eight refusals retained the original error and selection. All eight
retries worked while the settings and S2 pointer were held. Neither
root had any new temporary files. In each root the 12 profile files,
7 attached S2 files, 24 version files, three receipts and unrelated
transaction sentinel retained their hashes through a later upgrade and
rollback. Each run passed 11 sets of S1 health, opt-in S2 health and
installed menu checks.

A separate native probe of the cleanup helper passed nine cases. Two
unchanged writes were removed, including one over two buffers long.
The helper preserved renamed, replaced, linked, busy and rewritten
files, including a same-size edit beyond the first two buffers.

This is best-effort cleanup on a handled failure. An unavailable file
identity, a busy or changed file, or failed deletion can leave a
temporary file in place. Existing leftovers are untouched. These tests
used disposable synthetic installations. They do not address disk
exhaustion, process termination or clean-machine release qualification.
