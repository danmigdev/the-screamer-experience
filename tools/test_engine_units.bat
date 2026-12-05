@echo off
rem Builds and runs the engine's small unit tests in tests\ (no game assets, no GPU): the animation
rem tables (Flipbook), the surface metadata parser (Surfaces) and the terrain blend descriptors
rem (TerrainBlend). Each test links only the module it checks.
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
for %%t in (flipbook:Flipbook surfaces:Surfaces terrain_blend:TerrainBlend) do (
  for /f "tokens=1,2 delims=:" %%a in ("%%t") do (
    cl /nologo /std:c++17 /EHsc /W4 /O2 /MD /DUNICODE /D_UNICODE /I"%ROOT%\src" ^
       /Fo"%OUT%\\" "%ROOT%\tests\%%a_test.cpp" "%ROOT%\src\%%b.cpp" ^
       /Fe"%OUT%\%%a_test.exe" /link user32.lib ole32.lib || exit /b 1
    "%OUT%\%%a_test.exe" || exit /b 1
  )
)
exit /b 0
