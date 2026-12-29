@echo off
rem Builds and runs the engine's small unit tests in tests\ (no game assets, no GPU): the animation
rem tables, surface metadata, terrain blend descriptors, toolchain setup and player saves.
setlocal
set "ROOT=%~dp0.."
set "VSWHERE=%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe"
set "VSPATH="
for /f "usebackq tokens=*" %%i in (`"%VSWHERE%" -all -latest -products * -property installationPath`) do set "VSPATH=%%i"
if not defined VSPATH exit /b 1
set "PATH=%ProgramFiles(x86)%\Microsoft Visual Studio\Installer;%PATH%"
call "%VSPATH%\VC\Auxiliary\Build\vcvars64.bat" >nul || exit /b 1
set "OUT=%ROOT%\build\unit-tests"
if not exist "%OUT%" mkdir "%OUT%"
cl /nologo /std:c++17 /EHsc /W4 /O2 /MD /DUNICODE /D_UNICODE /I"%ROOT%\src" ^
   /Fo"%OUT%\\" "%ROOT%\tests\post_picture_test.cpp" ^
   /Fe"%OUT%\post_picture_test.exe" || exit /b 1
"%OUT%\post_picture_test.exe" || exit /b 1
for %%t in (flipbook:Flipbook surfaces:Surfaces terrain_blend:TerrainBlend grass_clearance:Vegetation toolchain_setup:ToolchainSetup) do (
  for /f "tokens=1,2 delims=:" %%a in ("%%t") do (
    cl /nologo /std:c++17 /EHsc /W4 /O2 /MD /DUNICODE /D_UNICODE /I"%ROOT%\src" ^
       /Fo"%OUT%\\" "%ROOT%\tests\%%a_test.cpp" "%ROOT%\src\%%b.cpp" ^
       /Fe"%OUT%\%%a_test.exe" /link user32.lib ole32.lib || exit /b 1
    "%OUT%\%%a_test.exe" || exit /b 1
  )
)
cl /nologo /std:c++17 /EHsc /W4 /O2 /MD /DUNICODE /D_UNICODE /I"%ROOT%\setup" ^
   /Fo"%OUT%\\" "%ROOT%\tests\generation_progress_test.cpp" "%ROOT%\setup\GenerationProgress.cpp" ^
   /Fe"%OUT%\generation_progress_test.exe" || exit /b 1
"%OUT%\generation_progress_test.exe" || exit /b 1
cl /nologo /std:c++17 /EHsc /W4 /O2 /MD /MP4 /DUNICODE /D_UNICODE /I"%ROOT%\src" ^
   /Fo"%OUT%\\" "%ROOT%\tests\damage_reflections_test.cpp" ^
   "%ROOT%\src\Damage.cpp" "%ROOT%\src\DamageHeat.cpp" "%ROOT%\src\Common.cpp" ^
   /Fe"%OUT%\damage_reflections_test.exe" /link user32.lib ole32.lib || exit /b 1
"%OUT%\damage_reflections_test.exe" || exit /b 1
cl /nologo /std:c++17 /EHsc /W4 /O2 /MD /MP4 /DUNICODE /D_UNICODE /I"%ROOT%\src" ^
   /Fo"%OUT%\\" "%ROOT%\tests\damage_mirror_test.cpp" "%ROOT%\src\CarCollision.cpp" "%ROOT%\src\CollisionWorld.cpp" ^
   "%ROOT%\src\S1RaceCars.cpp" "%ROOT%\src\S1Paint.cpp" "%ROOT%\src\S1Scenery.cpp" ^
   "%OUT%\Damage.obj" "%OUT%\DamageHeat.obj" "%OUT%\Common.obj" ^
   /Fe"%OUT%\damage_mirror_test.exe" /link user32.lib ole32.lib || exit /b 1
"%OUT%\damage_mirror_test.exe" || exit /b 1
cl /nologo /std:c++17 /EHsc /W4 /O2 /MD /MP4 /DUNICODE /D_UNICODE /I"%ROOT%\src" ^
   /Fo"%OUT%\\" "%ROOT%\tests\damage_smoke_test.cpp" "%ROOT%\src\Effects.cpp" "%ROOT%\src\Waterfalls.cpp" ^
   "%OUT%\Damage.obj" "%OUT%\DamageHeat.obj" "%OUT%\Common.obj" ^
   /Fe"%OUT%\damage_smoke_test.exe" /link user32.lib ole32.lib || exit /b 1
"%OUT%\damage_smoke_test.exe" || exit /b 1
cl /nologo /std:c++17 /EHsc /W4 /O2 /MD /MP4 /DUNICODE /D_UNICODE /I"%ROOT%\src" ^
   /Fo"%OUT%\\" "%ROOT%\tests\player_saves_test.cpp" "%ROOT%\src\Ghost.cpp" "%ROOT%\src\Settings.cpp" ^
   "%ROOT%\src\Records.cpp" "%ROOT%\src\S1Profile.cpp" "%ROOT%\src\S1Records.cpp" ^
   "%ROOT%\src\Json.cpp" "%ROOT%\src\Common.cpp" ^
   /Fe"%OUT%\player_saves_test.exe" /link user32.lib ole32.lib || exit /b 1
"%OUT%\player_saves_test.exe" || exit /b 1
cl /nologo /std:c++17 /EHsc /W4 /O2 /MD /MP4 /DUNICODE /D_UNICODE /I"%ROOT%\src" ^
   /Fo"%OUT%\\" "%ROOT%\tests\profile_store_test.cpp" "%ROOT%\src\ProfileStore.cpp" ^
   "%OUT%\Settings.obj" "%OUT%\Records.obj" "%OUT%\S1Profile.obj" "%OUT%\S1Records.obj" ^
   "%OUT%\Json.obj" "%OUT%\Common.obj" ^
   /Fe"%OUT%\profile_store_test.exe" /link user32.lib ole32.lib || exit /b 1
"%OUT%\profile_store_test.exe" || exit /b 1
cl /nologo /std:c++17 /EHsc /W4 /O2 /MD /MP4 /DUNICODE /D_UNICODE /I"%ROOT%\src" ^
   /Fo"%OUT%\\" "%ROOT%\tests\profile_session_test.cpp" "%ROOT%\src\ProfileSession.cpp" ^
   "%ROOT%\src\ContentIndex.cpp" "%OUT%\ProfileStore.obj" "%OUT%\Settings.obj" "%OUT%\Json.obj" "%OUT%\Common.obj" ^
   /Fe"%OUT%\profile_session_test.exe" /link user32.lib ole32.lib || exit /b 1
"%OUT%\profile_session_test.exe" || exit /b 1
cl /nologo /std:c++17 /EHsc /W4 /O2 /MD /MP4 /DUNICODE /D_UNICODE /I"%ROOT%\src" ^
   /Fo"%OUT%\\" "%ROOT%\tests\s2_replay_test.cpp" "%ROOT%\src\S2Replay.cpp" "%ROOT%\src\S1Replay.cpp" ^
   "%OUT%\S1Records.obj" "%OUT%\Common.obj" ^
   /Fe"%OUT%\s2_replay_test.exe" /link user32.lib ole32.lib cabinet.lib || exit /b 1
"%OUT%\s2_replay_test.exe" || exit /b 1
cl /nologo /std:c++17 /EHsc /W4 /O2 /MD /I"%ROOT%\src" ^
   /Fo"%OUT%\\" "%ROOT%\tests\s2_canopy_test.cpp" /Fe"%OUT%\s2_canopy_test.exe" || exit /b 1
"%OUT%\s2_canopy_test.exe" || exit /b 1
cl /nologo /std:c++17 /EHsc /W4 /O2 /MD /I"%ROOT%\src" ^
   /Fo"%OUT%\\" "%ROOT%\tests\s2_portal_test.cpp" /Fe"%OUT%\s2_portal_test.exe" || exit /b 1
"%OUT%\s2_portal_test.exe" || exit /b 1
cl /nologo /std:c++17 /EHsc /W4 /O2 /MD /MP4 /DUNICODE /D_UNICODE /I"%ROOT%\src" ^
   /Fo"%OUT%\\" "%ROOT%\tests\s2_driving_view_test.cpp" "%ROOT%\src\S2DrivingView.cpp" "%ROOT%\src\Cockpit.cpp" ^
   "%ROOT%\src\S2Driver.cpp" ^
   "%OUT%\Common.obj" /Fe"%OUT%\s2_driving_view_test.exe" /link user32.lib ole32.lib || exit /b 1
"%OUT%\s2_driving_view_test.exe" || exit /b 1
cl /nologo /std:c++17 /EHsc /W4 /O2 /MD /MP4 /DUNICODE /D_UNICODE /I"%ROOT%\src" ^
   /Fo"%OUT%\\" "%ROOT%\tests\s2_tree_clearance_test.cpp" "%ROOT%\src\S2Trees.cpp" ^
   "%ROOT%\src\S2TreeClearance.cpp" "%ROOT%\src\S2TreeModel.cpp" "%ROOT%\src\CollisionWorld.cpp" ^
   "%OUT%\Common.obj" /Fe"%OUT%\s2_tree_clearance_test.exe" /link user32.lib ole32.lib || exit /b 1
"%OUT%\s2_tree_clearance_test.exe" || exit /b 1
cl /nologo /std:c++17 /EHsc /W4 /O2 /MD /I"%ROOT%\src" ^
   /Fo"%OUT%\\" "%ROOT%\tests\window_timing_test.cpp" ^
   /Fe"%OUT%\window_timing_test.exe" || exit /b 1
"%OUT%\window_timing_test.exe" || exit /b 1
cl /nologo /std:c++17 /EHsc /W4 /O2 /MD /DUNICODE /D_UNICODE /I"%ROOT%\src" ^
   /Fo"%OUT%\\" "%ROOT%\tests\camera_history_test.cpp" "%OUT%\Vegetation.obj" ^
   /Fe"%OUT%\camera_history_test.exe" /link user32.lib ole32.lib || exit /b 1
"%OUT%\camera_history_test.exe" || exit /b 1
cl /nologo /std:c++17 /EHsc /W4 /O2 /MD /MP4 /DUNICODE /D_UNICODE /I"%ROOT%\src" ^
   /Fo"%OUT%\\" "%ROOT%\tests\high_beam_test.cpp" "%ROOT%\src\Environment.cpp" ^
   "%ROOT%\src\Common.cpp" ^
   /Fe"%OUT%\high_beam_test.exe" /link user32.lib ole32.lib || exit /b 1
"%OUT%\high_beam_test.exe" || exit /b 1
cl /nologo /std:c++17 /EHsc /W4 /O2 /MD /I"%ROOT%\src" ^
   /Fo"%OUT%\\" "%ROOT%\tests\loading_progress_test.cpp" ^
   /Fe"%OUT%\loading_progress_test.exe" || exit /b 1
"%OUT%\loading_progress_test.exe" || exit /b 1
cl /nologo /std:c++17 /EHsc /W4 /O2 /MD /DUNICODE /D_UNICODE /I"%ROOT%\src" ^
   /Fo"%OUT%\\" "%ROOT%\tests\cabin_seat_test.cpp" "%ROOT%\src\Cockpit.cpp" "%ROOT%\src\Common.cpp" ^
   /Fe"%OUT%\cabin_seat_test.exe" /link user32.lib ole32.lib || exit /b 1
"%OUT%\cabin_seat_test.exe" || exit /b 1
cl /nologo /std:c++17 /EHsc /W4 /O2 /MD /MP4 /DUNICODE /D_UNICODE /I"%ROOT%\src" ^
   /Fo"%OUT%\\" "%ROOT%\tests\contact_sparks_test.cpp" "%ROOT%\src\Effects.cpp" "%ROOT%\src\Common.cpp" ^
   "%ROOT%\src\Waterfalls.cpp" /Fe"%OUT%\contact_sparks_test.exe" /link user32.lib ole32.lib || exit /b 1
"%OUT%\contact_sparks_test.exe" || exit /b 1
cl /nologo /std:c++17 /EHsc /W4 /O2 /MD /MP4 /DUNICODE /D_UNICODE /I"%ROOT%\src" ^
   /Fo"%OUT%\\" "%ROOT%\tests\tunnel_lighting_test.cpp" "%ROOT%\src\Environment.cpp" "%ROOT%\src\Common.cpp" ^
   /Fe"%OUT%\tunnel_lighting_test.exe" /link user32.lib ole32.lib || exit /b 1
"%OUT%\tunnel_lighting_test.exe" || exit /b 1
cl /nologo /std:c++17 /EHsc /W4 /O2 /MD /DUNICODE /D_UNICODE /I"%ROOT%\src" ^
   /Fo"%OUT%\\" "%ROOT%\tests\rear_lamp_panel_test.cpp" ^
   /Fe"%OUT%\rear_lamp_panel_test.exe" || exit /b 1
"%OUT%\rear_lamp_panel_test.exe" || exit /b 1
cl /nologo /std:c++17 /EHsc /W4 /O2 /MD /DUNICODE /D_UNICODE /I"%ROOT%\src" ^
   /Fo"%OUT%\\" "%ROOT%\tests\car_finish_test.cpp" ^
   /Fe"%OUT%\car_finish_test.exe" || exit /b 1
"%OUT%\car_finish_test.exe" || exit /b 1
cl /nologo /std:c++17 /EHsc /W4 /O2 /MD /DUNICODE /D_UNICODE /I"%ROOT%\src" ^
   /Fo"%OUT%\\" "%ROOT%\tests\mountain_coverage_test.cpp" ^
   /Fe"%OUT%\mountain_coverage_test.exe" || exit /b 1
"%OUT%\mountain_coverage_test.exe" || exit /b 1
cl /nologo /std:c++17 /EHsc /W4 /O2 /MD /DUNICODE /D_UNICODE /I"%ROOT%\src" ^
   /Fo"%OUT%\\" "%ROOT%\tests\render_fallback_test.cpp" ^
   /Fe"%OUT%\render_fallback_test.exe" || exit /b 1
"%OUT%\render_fallback_test.exe" || exit /b 1
cl /nologo /std:c++17 /EHsc /W4 /O2 /MD /I"%ROOT%\src" ^
   /Fo"%OUT%\\" "%ROOT%\tests\hud_track_map_test.cpp" ^
   /Fe"%OUT%\hud_track_map_test.exe" || exit /b 1
"%OUT%\hud_track_map_test.exe" || exit /b 1
exit /b 0
