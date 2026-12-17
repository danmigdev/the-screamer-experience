@echo off
rem Check the moving scenery reader with invented geometry. No game files or GPU.
setlocal
set "ROOT=%~dp0.."
set "VSWHERE=%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe"
set "VSPATH="
for /f "usebackq tokens=*" %%i in (`"%VSWHERE%" -all -latest -products * -property installationPath`) do set "VSPATH=%%i"
if not defined VSPATH exit /b 1
set "PATH=%ProgramFiles(x86)%\Microsoft Visual Studio\Installer;%PATH%"
call "%VSPATH%\VC\Auxiliary\Build\vcvars64.bat" >nul || exit /b 1
set "OUT=%ROOT%\build\s1-scenery-tests"
if not exist "%OUT%" mkdir "%OUT%"
cl /nologo /std:c++17 /EHsc /W4 /permissive- /O2 /MD /MP4 /DUNICODE /D_UNICODE /I"%ROOT%\src" ^
   /Fo"%OUT%\\" "%ROOT%\tools\test_s1_scenery_native.cpp" "%ROOT%\src\S1Scenery.cpp" "%ROOT%\src\S1Paint.cpp" "%ROOT%\src\S1Props.cpp" "%ROOT%\src\KnockProps.cpp" ^
   /Fe"%OUT%\test_s1_scenery_native.exe" || exit /b 1
"%OUT%\test_s1_scenery_native.exe"
exit /b %errorlevel%
