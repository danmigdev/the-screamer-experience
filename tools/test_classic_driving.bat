@echo off
rem Builds and runs the classic S1 driving model unit test (src/ClassicDriving.*, src/ClassicCamera.*, src/ClassicTestDriver.*, src/DrivingChoice.*, the obstacle of src/CarCollision.*, src/KnockProps.*) on synthetic data.
setlocal
set "ROOT=%~dp0.."
set "VSWHERE=%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe"
set "VSPATH="
for /f "usebackq tokens=*" %%i in (`"%VSWHERE%" -all -latest -products * -property installationPath`) do set "VSPATH=%%i"
if not defined VSPATH exit /b 1
set "PATH=%ProgramFiles(x86)%\Microsoft Visual Studio\Installer;%PATH%"
call "%VSPATH%\VC\Auxiliary\Build\vcvars64.bat" >nul || exit /b 1
set "OUT=%ROOT%\build\classic-tests"
if not exist "%OUT%" mkdir "%OUT%"
cl /nologo /std:c++17 /EHsc /W4 /permissive- /O2 /MD /MP4 /DUNICODE /D_UNICODE /I"%ROOT%\src" ^
   /Fo"%OUT%\\" "%ROOT%\tools\test_classic_driving.cpp" "%ROOT%\src\Input.cpp" "%ROOT%\src\Settings.cpp" "%ROOT%\src\ClassicDriving.cpp" "%ROOT%\src\ClassicCamera.cpp" "%ROOT%\src\ClassicTestDriver.cpp" "%ROOT%\src\DrivingChoice.cpp" "%ROOT%\src\ContentIndex.cpp" "%ROOT%\src\Road.cpp" ^
   "%ROOT%\src\CollisionWorld.cpp" "%ROOT%\src\CarCollision.cpp" "%ROOT%\src\KnockProps.cpp" "%ROOT%\src\PlayerCar.cpp" "%ROOT%\src\Json.cpp" "%ROOT%\src\Common.cpp" "%ROOT%\src\Cockpit.cpp" ^
   /Fe"%OUT%\test_classic_driving.exe" /link user32.lib ole32.lib xinput.lib || exit /b 1
"%OUT%\test_classic_driving.exe"
exit /b %errorlevel%
