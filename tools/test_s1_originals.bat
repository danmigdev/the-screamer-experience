@echo off
rem Check first-run archive validation with invented DATs, without a game copy or graphics.
setlocal
set "ROOT=%~dp0.."
set "VSWHERE=%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe"
set "VSPATH="
for /f "usebackq tokens=*" %%i in (`"%VSWHERE%" -all -latest -products * -property installationPath`) do set "VSPATH=%%i"
if not defined VSPATH exit /b 1
set "PATH=%ProgramFiles(x86)%\Microsoft Visual Studio\Installer;%PATH%"
call "%VSPATH%\VC\Auxiliary\Build\vcvars64.bat" >nul || exit /b 1
set "OUT=%ROOT%\build\s1-originals-tests"
if not exist "%OUT%" mkdir "%OUT%"
powershell -NoProfile -ExecutionPolicy Bypass -File "%ROOT%\tools\build_s1_originals.ps1" -OutputFile "%OUT%\S1Originals.inc" || exit /b 1
cl /nologo /std:c++17 /EHsc /W4 /permissive- /O2 /MD /MP4 /DUNICODE /D_UNICODE /I"%ROOT%\src" /I"%OUT%" ^
   /Fo"%OUT%\\" "%ROOT%\tools\test_s1_originals.cpp" "%ROOT%\src\S1Originals.cpp" ^
   /Fe"%OUT%\test_s1_originals.exe" || exit /b 1
"%OUT%\test_s1_originals.exe"
exit /b %errorlevel%
