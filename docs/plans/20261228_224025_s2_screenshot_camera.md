# #354 | Report the camera used for an inspection screenshot

## Evidence and scope

The private circuit review found 29 held track screenshots with the same logged eye, target and vertical field of view. Five distinct requested views include the approach to a crossing and the grid beyond it. The saved images visibly change. The track inspection scene supplies its own camera, while the successful screenshot message reads the underlying scene's camera. This is diagnostic evidence about our engine. It does not measure a historical camera or confirm the location of a timing gate.

## Design and checks

Use the same scene reference for the render call and the camera log. Keep the chosen view, image, message format, lighting, simulation and ordinary scene path unchanged. Check both inspection modes and the no-wrapper path. Verify the baseline mismatch against archived logs and source, then compile just the changed translation unit and link with compatible existing release objects if available. Use no new game images, original data or engine sessions. Check the diff and record any limitations.

## Result

The original render call selected the inspection wrapper when present. Its camera is set separately by `HoleCheckScene::Select` for both track and car inspections. `HoleCheckScene::Camera` returns that selected camera. The screenshot log always used the underlying scene instead. Inspection found no reselection or scene replacement between rendering and reporting. Both calls now use the same local `const IScene&`. With no wrapper it still denotes the ordinary scene. The message and the decision about which scene to draw are unchanged.

The source check for one shared scene binding failed before the change and passed afterwards. The changed translation unit compiled without warnings in the standard Windows x64 release configuration using C++17, /W4, /permissive-, /O2, /MD and /DNDEBUG. An isolated link passed against all 124 other release objects and the existing audio library after confirming the engine source, shaders and build script matched the unmodified base. This check omitted debug symbols and used the existing response file directly with the linker. The temporary outputs were discarded. `git diff --check` passed.

The isolated link did not run the engine. Original screenshots keep their existing metadata limitation. A future visual check should compare two distinct held views and an ordinary scene, using the same logged format and confirming that the two inspection poses follow the selected views.

## Isolated camera test

A private native harness compiled the inspection wrapper with an invented rectangular path and one car. It ran the baseline and candidate scene selection, render-call and formatted reporting statements with an observer in place of the renderer. The observer checked the selected eye, target and vertical field of view against the expected pose. Two held track views, a repeat of one, a wrapped index for the other, a car orbit and ordinary controls before and after inspection gave seven checks. The baseline reported the underlying camera in all five inspection cases. The candidate matched the selected pose in all seven cases. Both versions supplied the same poses to the observer and reported the same ordinary camera. The harness passed with /W4 /WX. It verifies selection and formatting without drawing pixels.

## Integration checks

Both Windows builds passed. The ordinary release and the opt-in setup build each matched the reference physics trace twice. Both public sample pack checks, all 15 native batches and all 115 focused Python checks passed. No new game screenshots or private files are part of this change.
