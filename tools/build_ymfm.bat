@echo off
rem The caller sets up x64 MSVC and supplies a private object directory and configuration.
setlocal
set "OUT=%~1"
set "FM=%~dp0..\third_party\ymfm\src"
python -I -B "%~dp0fetch_ymfm.py" || exit /b 1
set "FLAGS=/O2 /MD /DNDEBUG"
if /i "%~2"=="debug" set "FLAGS=/Od /MDd /D_DEBUG"
rem Keep the dependency's conversion warnings local. /OPT:REF drops unused chip families and their preset data.
cl /nologo /std:c++17 /EHsc /permissive- /W3 /wd4244 /MP /Zi /Gy /Gw %FLAGS% /c ^
   /Fo"%OUT%\\" /Fd"%OUT%\ymfm.pdb" "%FM%\ymfm_opl.cpp" "%FM%\ymfm_adpcm.cpp" "%FM%\ymfm_pcm.cpp" || exit /b 1
lib /nologo /out:"%OUT%\ymfm.lib" "%OUT%\ymfm_opl.obj" "%OUT%\ymfm_adpcm.obj" "%OUT%\ymfm_pcm.obj"
exit /b %errorlevel%
