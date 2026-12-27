# #361 | Preserve selector focus when Back is held

## Evidence and scope

The [scope decision](../S2_SCOPE.md) keeps the S2 title disabled.
The [earlier guard](20261227_205309_s2_selector_gates.md) covers held
Enter. In the release and opt-in builds at the source state of
`28d576f`, a synthetic keyboard event through `MenuInput::Poll` and
`Frontend::Handle` closed Settings and returned focus to Settings.
One repeat of Escape moved focus to Quit. A fresh Enter then issued
Quit. Backspace did the same. From Graphics, one press and a repeat
closed both Graphics and Settings. Outside a race the keyboard
translation discarded the repeat flag on both keys.

## Design

Preserve the repeat flag from the keyboard through menu dispatch.
Keep fresh Back and editable text deletion. Ignore repeated navigation
back on the title and its shared settings pages. Preserve race input
filtering and existing S1 controls. Keep the public gate, notices,
installation and file formats unchanged.

## Verification

Use the installed selector script and the native input path with
invented fixtures. Check held and fresh keys, focus, editable text,
race and S1 controls. Exercise an activated S1 launcher with a separate
validated synthetic S2 selection and after detachment, without optional
media. Check missing settings, isolation of player settings and explicit
reload from a temporary file. The menu harness cannot validate physical
hardware or the original title, dispatch, media playback, intro skip or
idle return.

## Results

- Both `build.bat release` and `build.bat release s2setup` passed on
  Windows. The [selector script](../../tests/menu/s2_selector_gates.txt)
  now sends `held-back` and `held-erase` after the first real navigation
  action. Leaving Graphics retains the Graphics row in Settings.
  Leaving Settings retains the Settings row on the selector. A fresh
  Back still focuses Quit and a fresh Enter issues Quit exactly once.
- A private native probe sent synthetic key codes and repeat bits
  through the compiled keyboard translator and menu on both builds.
  Escape and Backspace retained focus with separate samples and with
  one press and two repeats in one poll. A repeated Backspace still
  deleted a digit in an editable port. Race tests retained the existing
  fresh pause action and filtered repeated Escape and Backspace.
- The installed launcher passed 604 scripted checks across both
  builds. For each, the opt-in installer verified a separate invented
  CPU selection beside S1, then detached it. Each state passed with
  no player settings, with an existing player file, and with an
  explicit temporary settings file. The menu harness isolates the
  player's settings. Only the explicit case used `reload-settings`
  and verified a non-default preset. Installed file hashes stayed
  unchanged during every menu run. The S1 index still listed no S2
  tracks. The disabled notice accurately described that index. The
  fixtures included no optional media.
- All 22 focused tests passed on each build without skips, covering
  first run, installed launch, settings, S1 navigation and career,
  race transitions and repository paths. A separate 11-check
  synthetic career script on each build confirmed that held Erase
  stays on the welcome page and a keyboard Back repeat still leaves
  preparation as it did before this change.
- `tools/check_release_baseline.py --base 28d576f` on the open
  sample packs matched both candidates twice to their corresponding
  references. Every trace had SHA-256
  `337e023d14f31f9689b0ec166ab2d47d0fcc0e3f9b60ac5cbdcda2f69e992d48`.

The wait in the selector script only checks inactivity on the disabled
title. #361 still needs approved dispatch, startup, media, interruption,
timing and return checks within S2.
