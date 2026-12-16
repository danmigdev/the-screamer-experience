@echo off
rem Builds and runs the headless test of Screamer 1's TIME ATTACK models (src/S1Attack.*; S1-072 increment 7a) on invented
rem data: the ghost's recording, playback and file (and its refusals), the run's set-up (the grid places, the BEST LAP clock),
rem beaten or not, the end texts, POSITION against the ghost.
setlocal
set "ROOT=%~dp0.."
set "VSWHERE=%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe"
set "VSPATH="
for /f "usebackq tokens=*" %%i in (`"%VSWHERE%" -all -latest -products * -property installationPath`) do set "VSPATH=%%i"
if not defined VSPATH exit /b 1
set "PATH=%ProgramFiles(x86)%\Microsoft Visual Studio\Installer;%PATH%"
call "%VSPATH%\VC\Auxiliary\Build\vcvars64.bat" >nul || exit /b 1
set "OUT=%ROOT%\build\s1-attack-tests"
if not exist "%OUT%" mkdir "%OUT%"
cl /nologo /std:c++17 /EHsc /W4 /permissive- /O2 /MD /MP4 /DUNICODE /D_UNICODE /I"%ROOT%\src" ^
   /Fo"%OUT%\\" "%ROOT%\tools\test_s1_attack.cpp" "%ROOT%\src\S1Attack.cpp" "%ROOT%\src\S1Records.cpp" "%ROOT%\src\S1RaceEnd.cpp" ^
   "%ROOT%\src\Common.cpp" /Fe"%OUT%\test_s1_attack.exe" /link user32.lib ole32.lib cabinet.lib || exit /b 1
"%OUT%\test_s1_attack.exe"
exit /b %errorlevel%
