@echo off
rem Runs the original-content demo: demo.bat [MAP1..MAP6 or a generated track] [engine options]
rem Extracts the game archives and exports the track on first use (needs tools\.venv).
rem Generated tracks (demo.bat list): MAPn_reverse, MAPn_mirror, MAPn_mirror_reverse, new
rem circuits and alternative routes such as MAP1_hills, MAP1_alt; made on first use by
rem tools\track_variants.py into work\ (or into the folder in DEMO_TRACKS when set).
rem Options after the track name go to the engine: demo.bat MAP5_alt --camera orbit
setlocal
set "ROOT=%~dp0"
set "TRACK=%~1"
if "%TRACK%"=="" set "TRACK=MAP1"
rem Original track the generated one comes from: MAP5_alt -> MAP5.
set "BASE=%TRACK:~0,4%"
set "PY=%ROOT%tools\.venv\Scripts\python.exe"
set "ARGS="
:args
shift
if "%~1"=="" goto args_done
set ARGS=%ARGS% %1
goto args
:args_done

if not exist "%PY%" (
    echo Python tools not set up. Run:
    echo   C:\Python312\python.exe -m venv tools\.venv
    echo   tools\.venv\Scripts\python.exe -m pip install capstone unicorn numpy pillow
    exit /b 1
)
if /i "%TRACK%"=="list" (
    "%PY%" "%ROOT%tools\track_variants.py" list
    exit /b 0
)
if not exist "%ROOT%build\release\bin\tse.exe" (
    call "%ROOT%build.bat" || exit /b 1
)
if not exist "%ROOT%work\extract\%BASE%H" (
    "%PY%" "%ROOT%tools\scrdat.py" extract-all "%ROOT%game\Screamer\SCREAMER" "%ROOT%work\extract" || exit /b 1
)
if not exist "%ROOT%work\%BASE%.scrm" (
    "%PY%" -W ignore "%ROOT%tools\export_track.py" "%ROOT%work\extract" %BASE% AUTO00 "%ROOT%work\%BASE%.scrm" || exit /b 1
)
rem HD textures (optional): the original textures upscaled x4 with Upscayl (Real-ESRGAN),
rem when Upscayl is in Downloads. F8 switches between original and HD in game.
set "UPSCAYL=%USERPROFILE%\Downloads\upscayl-2.15.0-win\resources"
if not exist "%ROOT%work\%BASE%_hd.png" if exist "%UPSCAYL%\bin\upscayl-bin.exe" (
    "%PY%" -W ignore "%ROOT%tools\hd_textures.py" "%ROOT%work\%BASE%.scrm" --upscayl "%UPSCAYL%"
)
rem Generated track: made from the original (and linked to its HD pack) on first use.
set "TRACKS=%ROOT%work"
if defined DEMO_TRACKS set "TRACKS=%DEMO_TRACKS%"
set "SCRM=%ROOT%work\%TRACK%.scrm"
if /i not "%TRACK%"=="%BASE%" set "SCRM=%TRACKS%\%TRACK%.scrm"
if not exist "%SCRM%" (
    "%PY%" -W ignore "%ROOT%tools\track_variants.py" make %TRACK% --out-dir "%TRACKS%" --base-dir "%ROOT%work" || exit /b 1
)
rem Original in-race HUD (labels, rev counter, fonts, sprites of GAME.DAT) upscaled x4; without
rem Upscayl the pixels are only replicated. Without the atlas the engine draws a simple HUD.
if not exist "%ROOT%work\GAME_hud.png" (
    if exist "%UPSCAYL%\bin\upscayl-bin.exe" (
        "%PY%" -W ignore "%ROOT%tools\hud_assets.py" --upscayl "%UPSCAYL%"
    ) else (
        "%PY%" -W ignore "%ROOT%tools\hud_assets.py" --nearest
    )
)
rem Borderless fullscreen on the RTX GPU's monitor: windowed mode is paced by the desktop
rem compositor of the primary monitor and drops a frame every ~1.75 s with mixed refresh rates.
"%ROOT%build\release\bin\tse.exe" --track "%SCRM%" --fullscreen%ARGS%
