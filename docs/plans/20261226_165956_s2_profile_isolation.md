# #351 game and profile ownership

## Goal and observed behaviour

Protect local preferences, career data and records as optional content changes. In release base `c8bc9ae`, Settings.cpp and Records.cpp choose a shared folder by default. S1Profile.cpp derives `s1_profile.json` from the settings path. The release upgrade check also preserves recordings and backups in that folder. Existing S1 saves contain no independent game and player-slot identity. Leave those files in place. Do not infer an S2 career, import an original save or enable a selector.

## Design

Introduce an isolated native storage component and invented tests. The caller supplies an existing trusted local profile folder, a supported game, numeric slot and eligible entries. Use fixed, separate file names and validate an explicit version, owner and shape. Keep preferences per owner. Keep unlock, difficulty and record data behind the active eligibility list, retaining absent entries for later. Leave rule semantics and eligibility derivation to the game after #345.

Bound reads, reject unreadable, newer or foreign files, recheck disk state on save and retain an owned previous copy before replacement. Expose messages for refusal and recovery. Recovery is an explicit action and must preserve corrupt bytes. The shipped S1 settings, records, career, setup, dispatcher and trace behaviour remain unchanged. No migration of unowned legacy files.

## Verification

Use temporary test directories only. Exercise existing S1 serializers with invented data and compare unrelated file bytes before and after new saves, switches, content removal, refusal of a newer version, truncation, repair and a blocked write. Compile the isolated test in the native unit suite. Record results and any remaining dependencies below.

## Storage and integration contract

`ProfileStore` takes an existing trusted, absolute local profile directory. The caller must supply that directory from the installation's profile owner and serialize writers. The component never enumerates other slots or resolves a default, original-game or installation path. It checks the immediate folder and rejects linked or unreadable save files. It rechecks current bytes on publication to catch stale sessions. This optimistic comparison does not provide a cross-process lock.

The private file name is `slot-<game>-<unsigned slot>.json`. Only `s1` and `s2` are accepted. Version 1 of `tse-player-slot` uses compact JSON with game, slot, preferences and entries, bounded to 1 MiB, 1,024 entries and 160 characters per stable entry ID. These are storage limits of this new component. Preferences and per-entry data are objects. A game adapter must supply eligibility and encode the exact progression, difficulty and record fields after those rules are verified. Disabled entries remain in the document but cannot be queried or changed through the game-specific entry interface.

Open a new store on every game or player switch. Check `State()` and present `Message()` on errors. A first save only claims a missing slot. Before changing an existing valid slot, the writer saves its verified bytes to the same owner's `.previous` file. Newer, foreign and unsupported documents are blocked. A missing or truncated primary with a verified backup requires an explicit `Recover()`. The existing player save helper preserves the truncated bytes in a unique `.bak` before restoring the backup. Do not initialize a fresh slot over an unrecognized file.

There is no supported historical S2 slot schema to migrate on this base. Leave the existing S1 default in place. Any future explicit schema conversion must identify its source owner, preserve a verified original before conversion, validate the result and publish only to a separate destination. Never infer ownership from a display name or a shared track/model number.

## Results

On Windows x64, `tools/test_engine_units.bat` compiled and passed all 22 native executables under MSVC C++17 with optimization. The focused `profile_store_test.exe` also passed a second standalone run. Synthetic settings, records and S1 career data round-tripped through the shipped serializers. Direct byte comparisons confirmed that the legacy files and unrelated game and player slots were unchanged. Removing and restoring an eligible entry retained its progress. The test rejected cross-game and unknown IDs, duplicate entries, stale sessions, newer versions, a foreign slot, a hard-linked file and a write blocked by a read-only backup. Explicit recovery restored the previous valid document byte for byte and retained the truncated bytes.

The engine build compiles the storage component with the other source files. Only the native tests call it. UI presentation, ownership by the running application, a game-specific adapter, eligibility evidence, original-flow verification and packaged upgrade testing remain open. The isolated tests used invented data and left player folders and the selector untouched.
