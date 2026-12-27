# #363 | Preserve settings across held and reconnected controls

## Evidence and scope

The [earlier input check](20261226_185156_s2_controller_review.md)
covered synthetic driving inputs. At `501d051`, the shared menu still
clears the previous button and binding masks after a disconnect. A
held button on the first new sample then looks newly pressed. The
title and pause pages ignore repeated Enter, but settings and results
accept it. That can navigate, alter options or restart again while
the user is still holding the key.

## Design and verification

Keep the first sample after device loss quiet until release and
re-press, including controls awaiting a binding and stick directions.
Retain normal startup and navigation. Filter repeated confirmation
on the affected shared screens. Check fresh presses, conflicts,
manual shifts, dead zone, display and sound settings across pause,
restart and a fresh process. Use existing menu events and invented
fixtures. Compare release traces and run native and Python checks.

Keep S2 dispatch disabled. This work covers shared controls available
before #361 activation. Physical XInput, device identification and a
live S2 race remain separate acceptance checks.

## Result

- Before the fix, the new script entered Graphics while Enter was
  held after opening Settings. The quality changed from High to Low
  and queued a settings update without another press. This control
  used the separate selector-notice build with unchanged shared
  settings input.
- The options, options detail and results screens now ignore repeated
  confirmation. A lost menu pad latches all button and binding bits
  until the next sample. That sample releases unheld bits. A direction
  already held must return to centre before navigation resumes.
- `build.bat release`, `tools/test_s1_menu.bat` (1,151 checks) and
  `tools/test_classic_driving.bat` (547 checks) passed. New synthetic
  tests cover reconnection while holding buttons and directions,
  partial release, binding changes and a neutral reconnection.
- All 17 focused Python tests passed with the candidate executable,
  including the [27-check transition script](../../tests/menu/shared_settings_transitions.txt).
  Synthetic mouse and keyboard events changed display, graphics,
  audio, gear controls and the pad dead zone. After pause and restart
  the changes remained. A second process read the saved values
  without altering the file. The existing synthetic S1 reader emitted
  file-handle warnings during fixture creation.
- A separate three-process check used an invented S2 entry and an
  existing temporary profile folder. Setting a gear key, swapping the
  shoulder buttons and changing fullscreen and vsync succeeded. A
  second edit combined a conflicting driving key with a vsync change.
  The command refused it. A fresh profile query returned the first
  choices and all slot files remained byte-identical.
- `tools/check_release_baseline.py --base 501d051` passed. Both runs
  on open packs matched the release trace SHA-256
  `337e023d14f31f9689b0ec166ab2d47d0fcc0e3f9b60ac5cbdcda2f69e992d48`.

The script exercises a generic menu session with injected events.
It cannot establish real XInput behaviour, audio output, live display
changes, S2 replay transitions or S2 startup and countdown handling.
