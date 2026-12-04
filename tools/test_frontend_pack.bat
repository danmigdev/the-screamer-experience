@echo off
rem Builds and runs the unit test of the original S1 front-end pack reader (src/FrontEndPack.*) and the content
rem index's s1_frontend entry on a synthetic pack.
setlocal
set "ROOT=%~dp0.."
set "VSWHERE=%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe"
set "VSPATH="
for /f "usebackq tokens=*" %%i in (`"%VSWHERE%" -all -latest -products * -property installationPath`) do set "VSPATH=%%i"
if not defined VSPATH exit /b 1
set "PATH=%ProgramFiles(x86)%\Microsoft Visual Studio\Installer;%PATH%"
call "%VSPATH%\VC\Auxiliary\Build\vcvars64.bat" >nul || exit /b 1
set "OUT=%ROOT%\build\frontend-pack-tests"
if not exist "%OUT%" mkdir "%OUT%"
cl /nologo /std:c++17 /EHsc /W4 /permissive- /O2 /MD /MP4 /DUNICODE /D_UNICODE /I"%ROOT%\src" ^
   /Fo"%OUT%\\" "%ROOT%\tools\test_frontend_pack.cpp" "%ROOT%\src\FrontEndPack.cpp" "%ROOT%\src\ContentIndex.cpp" ^
   "%ROOT%\src\Json.cpp" "%ROOT%\src\Common.cpp" ^
   /Fe"%OUT%\test_frontend_pack.exe" /link user32.lib ole32.lib || exit /b 1
"%OUT%\test_frontend_pack.exe"
exit /b %errorlevel%
