@echo off
rem The standalone Destruction suites use invented contacts, cars and arenas.
rem No installed content, window, GPU or engine process is required.
setlocal
set "ROOT=%~dp0.."
set "VSWHERE=%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe"
set "VSPATH="
for /f "usebackq tokens=*" %%i in (`"%VSWHERE%" -all -latest -products * -property installationPath`) do set "VSPATH=%%i"
if not defined VSPATH exit /b 1
set "PATH=%ProgramFiles(x86)%\Microsoft Visual Studio\Installer;%PATH%"
call "%VSPATH%\VC\Auxiliary\Build\vcvars64.bat" >nul || exit /b 1
set "OUT=%ROOT%\build\destruction-tests"
if not exist "%OUT%" mkdir "%OUT%" || exit /b 1
pushd "%OUT%" || exit /b 1
call :run
set "RESULT=%errorlevel%"
popd
exit /b %RESULT%

:run
set "UNITS=Common CollisionWorld Flipbook Damage DamageHeat"
set "UNITS=%UNITS% DestructionDamage DestructionGrid DestructionAI DestructionScore DestructionPlayoffs"
set "UNITS=%UNITS% DestructionStadium DestructionDocks DestructionBowl DestructionCircuit DestructionCross DestructionMerge"
set "CASES=damage round debris grid ai score playoffs stadium docks bowl cross merge"
set "SOURCES="
set "OBJECTS="
for %%s in (%UNITS%) do call :unit %%s
for %%s in (%CASES%) do call :test %%s
cl /nologo /std:c++17 /EHsc /W4 /O2 /MD /MP4 /DUNICODE /D_UNICODE /I"%ROOT%\src" /c %SOURCES% || exit /b 1
for %%t in (%CASES%) do (
    echo ==== Destruction %%t
    link /nologo /out:destruction_%%t_test.exe destruction_%%t_test.obj %OBJECTS% user32.lib ole32.lib || exit /b 1
    destruction_%%t_test.exe || exit /b 1
)
exit /b 0

:unit
set SOURCES=%SOURCES% "%ROOT%\src\%1.cpp"
set "OBJECTS=%OBJECTS% %1.obj"
exit /b 0

:test
set SOURCES=%SOURCES% "%ROOT%\tests\destruction_%1_test.cpp"
exit /b 0
