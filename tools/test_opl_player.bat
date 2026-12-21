@echo off
rem Synthetic OPL register writes, with the same library as the engine.
setlocal
set "ROOT=%~dp0.."
set "VSWHERE=%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe"
set "VSPATH="
for /f "usebackq tokens=*" %%i in (`"%VSWHERE%" -all -latest -products * -property installationPath`) do set "VSPATH=%%i"
if not defined VSPATH exit /b 1
set "PATH=%ProgramFiles(x86)%\Microsoft Visual Studio\Installer;%PATH%"
call "%VSPATH%\VC\Auxiliary\Build\vcvars64.bat" >nul || exit /b 1
set "OUT=%ROOT%\build\opl-tests"
if not exist "%OUT%" mkdir "%OUT%"
call "%ROOT%\tools\build_ymfm.bat" "%OUT%" release || exit /b 1
cl /nologo /std:c++17 /EHsc /W4 /permissive- /O2 /MD /MP4 /DNDEBUG /I"%ROOT%\src" /I"%ROOT%\third_party\ymfm\src" ^
   /Fo"%OUT%\\" "%ROOT%\tools\test_opl_player.cpp" "%ROOT%\src\OplPlayer.cpp" "%OUT%\ymfm.lib" ^
   /Fe"%OUT%\test_opl_player.exe" /link /OPT:REF || exit /b 1
"%OUT%\test_opl_player.exe"
exit /b %errorlevel%
