@echo off
setlocal
set "ROOT=%~dp0.."
set "VSWHERE=%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe"
set "VSPATH="
for /f "usebackq tokens=*" %%i in (`"%VSWHERE%" -all -latest -products * -property installationPath`) do set "VSPATH=%%i"
if not defined VSPATH exit /b 1
set "PATH=%ProgramFiles(x86)%\Microsoft Visual Studio\Installer;%PATH%"
call "%VSPATH%\VC\Auxiliary\Build\vcvars64.bat" >nul || exit /b 1
set "OUT=%ROOT%\build\tyre-tests"
if not exist "%OUT%" mkdir "%OUT%"
cl /nologo /std:c++17 /EHsc /W4 /O2 /MD /MP4 /DUNICODE /D_UNICODE /I"%ROOT%\src" ^
   /Fo"%OUT%\\" "%ROOT%\tools\test_tyre_support.cpp" "%ROOT%\src\CollisionWorld.cpp" "%ROOT%\src\Common.cpp" ^
   "%ROOT%\src\Road.cpp" "%ROOT%\src\PlayerCar.cpp" /Fe"%OUT%\test_tyre_support.exe" /link user32.lib ole32.lib || exit /b 1
"%OUT%\test_tyre_support.exe"
exit /b %errorlevel%
