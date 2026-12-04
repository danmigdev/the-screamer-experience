@echo off
rem Builds and runs the headless test of the original S1 intro's timeline and layout (src/S1Intro.*): credit
rem blocks, their order and timing, the fades, the race start, the skip and the end, the slides from the screen edges.
setlocal
set "ROOT=%~dp0.."
set "VSWHERE=%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe"
set "VSPATH="
for /f "usebackq tokens=*" %%i in (`"%VSWHERE%" -all -latest -products * -property installationPath`) do set "VSPATH=%%i"
if not defined VSPATH exit /b 1
set "PATH=%ProgramFiles(x86)%\Microsoft Visual Studio\Installer;%PATH%"
call "%VSPATH%\VC\Auxiliary\Build\vcvars64.bat" >nul || exit /b 1
set "OUT=%ROOT%\build\s1-intro-tests"
if not exist "%OUT%" mkdir "%OUT%"
cl /nologo /std:c++17 /EHsc /W4 /permissive- /O2 /MD /MP4 /DUNICODE /D_UNICODE /I"%ROOT%\src" ^
   /Fo"%OUT%\\" "%ROOT%\tools\test_s1_intro.cpp" "%ROOT%\src\S1Intro.cpp" ^
   /Fe"%OUT%\test_s1_intro.exe" || exit /b 1
"%OUT%\test_s1_intro.exe"
exit /b %errorlevel%
