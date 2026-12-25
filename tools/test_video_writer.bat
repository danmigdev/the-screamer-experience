@echo off
rem Synthetic encoder process and RGBA frames. No GPU, ffmpeg or game files needed.
setlocal
set "ROOT=%~dp0.."
set "VSWHERE=%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe"
set "VSPATH="
for /f "usebackq tokens=*" %%i in (`"%VSWHERE%" -all -latest -products * -property installationPath`) do set "VSPATH=%%i"
if not defined VSPATH exit /b 1
set "PATH=%ProgramFiles(x86)%\Microsoft Visual Studio\Installer;%PATH%"
call "%VSPATH%\VC\Auxiliary\Build\vcvars64.bat" >nul || exit /b 1
set "OUT=%ROOT%\build\video-writer-tests"
if not exist "%OUT%" mkdir "%OUT%"
cl /nologo /std:c++17 /EHsc /W4 /permissive- /O2 /MD /MP3 /DUNICODE /D_UNICODE /I"%ROOT%\src" ^
   /Fo"%OUT%\\" "%ROOT%\tools\test_video_writer.cpp" "%ROOT%\src\VideoWriter.cpp" "%ROOT%\src\Common.cpp" ^
   /Fe"%OUT%\test_video_writer.exe" ole32.lib windowscodecs.lib || exit /b 1
"%OUT%\test_video_writer.exe"
exit /b %errorlevel%
