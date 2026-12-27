# Validate Screamer 2 archive sets (#348)

## Evidence and goal

The installed edition in the owner's ZIP has 142 indexed DAT containers and one non-archive replay placeholder. The legacy tool traverses all DATs, silently skips damaged directories and writes files before the full set has been inspected. The shared bounded reader accepts all 142 indexed directories without modifying the pinned tools. Bring the Screamer 2 development path behind that boundary.

## Design

Validate the local installation read-only, scope extraction to resource directories, canonicalize relative names, distinguish optional resources from required categories and reject duplicate, malformed and oversized input. Use the same required inventory as media detection. Keep diagnostics relative and include a member ordinal on decoding errors. Check the whole set before publishing any output. Inventory and extraction share validation. Do not mix local outputs with sources or existing directories. No executable analysis or reproduction of game assets in the repository.

## Verification

Run synthetic archives with missing, malformed, unsafe, overlapping and compressed members. Include a later corrupt archive to guard publication. Check the user's own available edition by inventory in private, checking required resources including model/palette pairs, menu resources and sound metadata. Summarize only category counts and open coverage.

## Results

The #347 discovery API identifies the selected installation. Resource selection ignores replay state, shares the 63 required directory signatures, and checks every referenced palette, model and track member group. The implementation uses bounded validation and decoding from the existing pinned reader. It checks aggregate size and count before staging, verifies input identity on reread, and publishes only fully decoded outputs to a new directory. A failed stage is retained privately for diagnosis. The indexed inventory is local only.

- Windows and Python 3.12.6, release source c8bc9ae plus the #347 media adapter. From the project root, run `python -B tools/test_s2_archives.py`. Seven initial tests passed, including bad directory ranges, truncated and duplicate entries, unsafe names, corrupt compressed input, missing palette, changed input, no-overwrite and independent installed directory and ZIP inventories.
- Ran `python -I tools/s2/s2dat.py inventory SOURCE NEW.csv` on the owner's installed ZIP and matching CUE with its BIN. All 142 archives decoded to 1,904 members in each case. The two CSV reports matched byte for byte, including decoded member identities. The non-archive replay placeholder was excluded.
- Ran `python -I tools/s2/s2dat.py extract-all SOURCE NEW_DIRECTORY` on the isolated installation directory. The same 1,904 members were published. The directory omitted CD media and reported missing audio while validating all required resources. No other edition was available. Downstream gameplay, installer activation and rendering are separate checks.
