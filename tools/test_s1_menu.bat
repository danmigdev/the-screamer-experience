@echo off
rem Builds and runs the headless test of the original S1 letter-cube menu's model (src/S1Menu.*): the page layout,
rem the ripple, line and value changes, the fly-ins, the fade-in and logos, the pull-back and roll, the blink; and
rem Screamer 1's profile with the original's options (src/S1Profile.*); ENTER YOUR NAME's ring and TRACK SELECTION's
rem row (src/S1Select.*); the race's start lights, end screen and PLAY AGAIN? (src/S1RaceEnd.*, increment 5a).
setlocal
set "ROOT=%~dp0.."
set "VSWHERE=%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe"
set "VSPATH="
for /f "usebackq tokens=*" %%i in (`"%VSWHERE%" -all -latest -products * -property installationPath`) do set "VSPATH=%%i"
if not defined VSPATH exit /b 1
set "PATH=%ProgramFiles(x86)%\Microsoft Visual Studio\Installer;%PATH%"
call "%VSPATH%\VC\Auxiliary\Build\vcvars64.bat" >nul || exit /b 1
set "OUT=%ROOT%\build\s1-menu-tests"
if not exist "%OUT%" mkdir "%OUT%"
cl /nologo /std:c++17 /EHsc /W4 /permissive- /O2 /MD /MP4 /DUNICODE /D_UNICODE /I"%ROOT%\src" ^
   /Fo"%OUT%\\" "%ROOT%\tools\test_s1_menu.cpp" "%ROOT%\src\S1Menu.cpp" "%ROOT%\src\S1Select.cpp" "%ROOT%\src\S1Profile.cpp" ^
   "%ROOT%\src\S1RaceEnd.cpp" "%ROOT%\src\S1Records.cpp" "%ROOT%\src\S1MenuScene.cpp" ^
   "%ROOT%\src\FrontEndPack.cpp" "%ROOT%\src\ContentIndex.cpp" "%ROOT%\src\Json.cpp" "%ROOT%\src\Common.cpp" ^
   /Fe"%OUT%\test_s1_menu.exe" /link user32.lib ole32.lib || exit /b 1
"%OUT%\test_s1_menu.exe"
exit /b %errorlevel%
