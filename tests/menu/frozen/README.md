# Frozen menu tests

These scripts test front-end flows that start from SCREAMER WORLD: World Tour, races on Screamer 2
and Screamer Rally tracks, and multiplayer. SCREAMER WORLD is greyed out in the game selector while
its work is frozen (#63), so the flows cannot be reached and the scripts cannot pass.

They are kept here, outside `tools/menu_tests.ps1`'s `tests/menu/*.txt`, as the starting point for
when the work is unfrozen: move them back to `tests/menu/` together with the change that makes
SCREAMER WORLD selectable again.
