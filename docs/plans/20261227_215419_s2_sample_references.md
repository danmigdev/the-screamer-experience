# #394 | Verify stored sample locations and references

## Goal and evidence

The [first local inventory](20261226_124041_s2_audio_inventory.md) found
more stored RAW members than distinct references. A member can be shared by
several sound tables. The current report provides counts and table rows,
without distinguishing which stored ranges are unused. The archive reader
accepts flat ASCII names. Sound tables use Latin-1, whose uppercase mapping
can turn a malformed name into an existing ASCII name.

## Design

Keep the existing archive bounds and overlap checks. Record each stored
RAW member's half-open byte range and its table references, including empty
reference lists. Reject non-ASCII aliases before converting case. Diagnose
the table and one-based row of an unresolved reference without echoing the
input name. Compare declared loop lengths with the stored size and preserve
the count verbatim. These measurements do not identify audible loop points,
the meaning of repeat codes, channel layout or car assignments.

## Verification

Use invented archives with silent and pulse samples, shared and unused
members, byte-range boundaries, invalid names and unresolved engine rows.
Exercise the command and related archive and media tests on Python 3.12.
No source edition, playback, extraction, game process or setup changes.
Keep the original observations and edition comparisons open.

## Results

On the Windows checkout at `501d051`, an invented malformed reference
resolved to an unrelated stored member before the change. It now fails
with the same table and row diagnostic as a missing member. The test
command returns 1 for that source. The valid synthetic bank resolves eight
members out of nine and reports one unused range. A read guard prevented
access to sample bytes during the metadata inspection. Loop lengths of zero,
less than the stored size and equal to it are reported separately. An
oversized declaration remains an error.

From `tools/`, Python 3.12.6 passed 64 checks without skips using
`-B -m unittest test_s2_audio test_s2_media test_s2_archives test_safe_scrdat test_no_local_paths`.
No pinned code, native build or private recordings were used. This does
not settle cue selection by edition, playback timing, loop interpretation
or vehicle assignments under #394.

## Independent check on the supplied edition

The integration review also ran the old and new metadata commands on
the same private English DOS archive. Every table reference resolved
to exactly one reported member. Its length matched the half-open byte
range. Distinct ranges did not overlap. Removing the newly added fields
gave the same report as before, including the optional disc information.
The source archive digest was unchanged. No listening test was performed.
