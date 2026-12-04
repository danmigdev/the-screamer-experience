@echo off
rem Builds and runs the headless test of Screamer 1's replay models (src/S1Replay.*, the replay camera of src/S1Attract.*;
rem S1-072 increment 6) on invented data: the recording, the file and its refusals, the playback, the replay's timeline
rem and the R's blink, the replay camera's cuts, the kept replays' lifecycle.
setlocal
set "ROOT=%~dp0.."
set "VSWHERE=%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe"
set "VSPATH="
for /f "usebackq tokens=*" %%i in (`"%VSWHERE%" -all -latest -products * -property installationPath`) do set "VSPATH=%%i"
if not defined VSPATH exit /b 1
set "PATH=%ProgramFiles(x86)%\Microsoft Visual Studio\Installer;%PATH%"
call "%VSPATH%\VC\Auxiliary\Build\vcvars64.bat" >nul || exit /b 1
set "OUT=%ROOT%\build\s1-replay-tests"
if not exist "%OUT%" mkdir "%OUT%"
cl /nologo /std:c++17 /EHsc /W4 /permissive- /O2 /MD /MP4 /DUNICODE /D_UNICODE /I"%ROOT%\src" ^
   /Fo"%OUT%\\" "%ROOT%\tools\test_s1_replay.cpp" "%ROOT%\src\S1Replay.cpp" "%ROOT%\src\S1Attract.cpp" "%ROOT%\src\S1Records.cpp" ^
   "%ROOT%\src\S1RaceEnd.cpp" "%ROOT%\src\ClassicCamera.cpp" "%ROOT%\src\Json.cpp" "%ROOT%\src\Common.cpp" ^
   "%ROOT%\src\S1Profile.cpp" "%ROOT%\src\ContentIndex.cpp" ^
   /Fe"%OUT%\test_s1_replay.exe" /link user32.lib ole32.lib cabinet.lib || exit /b 1
"%OUT%\test_s1_replay.exe"
exit /b %errorlevel%
