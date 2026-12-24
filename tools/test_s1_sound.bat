@echo off
rem Builds and runs the headless test of the original S1 menu sounds (src/S1Sound.*): the measured action -> sample
rem mapping with its level, pitch and pan, the SOUND_FX table reader, the 8-bit decoding, the effects mixer and the peak
rem limiter. Synthetic samples and table only.
setlocal
set "ROOT=%~dp0.."
set "VSWHERE=%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe"
set "VSPATH="
for /f "usebackq tokens=*" %%i in (`"%VSWHERE%" -all -latest -products * -property installationPath`) do set "VSPATH=%%i"
if not defined VSPATH exit /b 1
set "PATH=%ProgramFiles(x86)%\Microsoft Visual Studio\Installer;%PATH%"
call "%VSPATH%\VC\Auxiliary\Build\vcvars64.bat" >nul || exit /b 1
set "OUT=%ROOT%\build\s1-sound-tests"
if not exist "%OUT%" mkdir "%OUT%"
cl /nologo /std:c++17 /EHsc /W4 /permissive- /O2 /MD /MP4 /DUNICODE /D_UNICODE /I"%ROOT%\src" ^
   /Fo"%OUT%\\" "%ROOT%\tools\test_s1_sound.cpp" "%ROOT%\src\S1Sound.cpp" "%ROOT%\src\S1RaceSound.cpp" "%ROOT%\src\S1Speech.cpp" "%ROOT%\src\S1EngineMix.cpp" "%ROOT%\src\S1RaceEnd.cpp" "%ROOT%\src\Wav.cpp" ^
   /Fe"%OUT%\test_s1_sound.exe" || exit /b 1
"%OUT%\test_s1_sound.exe" "%OUT%"
exit /b %errorlevel%
