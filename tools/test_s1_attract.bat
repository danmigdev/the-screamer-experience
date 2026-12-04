@echo off
rem Builds and runs the headless test of the original S1 attract cameras (src/S1Attract.*) and the S1 profile's attract
rem rotation (src/S1Profile.*) on synthetic posts and cars: posts file, each car's post and close-in, the 10.02 s change
rem of filmed car, the hand-over and post cuts, the fly-across, the lens, the rotation over the installed tracks.
setlocal
set "ROOT=%~dp0.."
set "VSWHERE=%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe"
set "VSPATH="
for /f "usebackq tokens=*" %%i in (`"%VSWHERE%" -all -latest -products * -property installationPath`) do set "VSPATH=%%i"
if not defined VSPATH exit /b 1
set "PATH=%ProgramFiles(x86)%\Microsoft Visual Studio\Installer;%PATH%"
call "%VSPATH%\VC\Auxiliary\Build\vcvars64.bat" >nul || exit /b 1
set "OUT=%ROOT%\build\s1-attract-tests"
if not exist "%OUT%" mkdir "%OUT%"
cl /nologo /std:c++17 /EHsc /W4 /permissive- /O2 /MD /MP4 /DUNICODE /D_UNICODE /I"%ROOT%\src" ^
   /Fo"%OUT%\\" "%ROOT%\tools\test_s1_attract.cpp" "%ROOT%\src\S1Attract.cpp" "%ROOT%\src\S1Profile.cpp" "%ROOT%\src\S1Records.cpp" ^
   "%ROOT%\src\ClassicCamera.cpp" "%ROOT%\src\ContentIndex.cpp" "%ROOT%\src\Json.cpp" "%ROOT%\src\Common.cpp" ^
   /Fe"%OUT%\test_s1_attract.exe" /link user32.lib ole32.lib || exit /b 1
"%OUT%\test_s1_attract.exe"
exit /b %errorlevel%
