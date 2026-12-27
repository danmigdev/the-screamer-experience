@echo off
rem Builds The Screamer Experience with MSVC + dxc. Usage: build.bat [release^|debug] [devsl]
rem   devsl: copy the Streamline development DLLs (on-screen debug info) instead of production ones.
setlocal enabledelayedexpansion

set "ROOT=%~dp0"
set "CONFIG=release"
set "S2_SETUP="
set "S2_DIALOG="
set "SLBIN=%ROOT%third_party\streamline\bin\x64"
for %%a in (%*) do (
    if /i "%%a"=="debug" set "CONFIG=debug"
    if /i "%%a"=="release" set "CONFIG=release"
    if /i "%%a"=="s2setup" set "S2_SETUP=1"
    if /i "%%a"=="devsl" set "SLBIN=%ROOT%third_party\streamline\bin\x64\development"
)

if not exist "%ROOT%third_party\streamline\include\sl.h" (
    echo Streamline SDK missing, fetching...
    powershell -NoProfile -ExecutionPolicy Bypass -File "%ROOT%tools\fetch_streamline.ps1" || exit /b 1
)

set "VSWHERE=%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe"
set "VSPATH="
rem -all also lists instances the installer flags as incomplete but that still have MSVC.
for /f "usebackq tokens=*" %%i in (`"%VSWHERE%" -all -latest -products * -property installationPath`) do set "VSPATH=%%i"
if not defined VSPATH (
    echo Visual Studio C++ build tools not found.
    exit /b 1
)
if not exist "%VSPATH%\VC\Auxiliary\Build\vcvars64.bat" (
    echo vcvars64.bat not found under !VSPATH!
    exit /b 1
)
set "PATH=%ProgramFiles(x86)%\Microsoft Visual Studio\Installer;%PATH%"
call "%VSPATH%\VC\Auxiliary\Build\vcvars64.bat" >nul || exit /b 1

set "DXC=dxc.exe"
if exist "%WindowsSdkVerBinPath%x64\dxc.exe" set "DXC=%WindowsSdkVerBinPath%x64\dxc.exe"

set "OUT=%ROOT%build\%CONFIG%"
set "SH=%ROOT%build\shaders"
rem BUILD_NAME=xyz builds into build\xyz (own shaders and objects): parallel builds do not collide.
if defined BUILD_NAME set "OUT=%ROOT%build\%BUILD_NAME%"
if defined BUILD_NAME set "SH=%ROOT%build\%BUILD_NAME%\shaders"
set "OBJ=%OUT%\obj"
if not exist "%OBJ%" mkdir "%OBJ%"
if not exist "%OUT%\bin" mkdir "%OUT%\bin"
if not exist "%SH%" mkdir "%SH%"

echo [1/3] Shaders
call :shader Scene.hlsl vs_6_0 VSMain Scene_VS g_SceneVS || exit /b 1
call :shader Scene.hlsl ps_6_0 PSMain Scene_PS g_ScenePS || exit /b 1
call :shader Scene.hlsl ps_6_5 PSMain SceneRT_PS g_SceneRTPS -DRT || exit /b 1
call :shader Scene.hlsl vs_6_0 VSBeam Beam_VS g_BeamVS || exit /b 1
call :shader Scene.hlsl ps_6_0 PSBeam Beam_PS g_BeamPS || exit /b 1
call :shader Scene.hlsl ps_6_0 PSGlass Glass_PS g_GlassPS || exit /b 1
call :shader Scene.hlsl ps_6_5 PSGlass GlassRT_PS g_GlassRTPS -DRT || exit /b 1
call :shader Scene.hlsl vs_6_0 VSSky Sky_VS g_SkyVS || exit /b 1
call :shader Scene.hlsl ps_6_0 PSSky Sky_PS g_SkyPS || exit /b 1
call :shader Vegetation.hlsl vs_6_0 VSVeg Veg_VS g_VegVS || exit /b 1
call :shader Vegetation.hlsl ps_6_0 PSVeg Veg_PS g_VegPS || exit /b 1
call :shader Vegetation.hlsl ps_6_5 PSVeg VegRT_PS g_VegRTPS -DRT || exit /b 1
call :shader Vegetation.hlsl cs_6_0 CSGrass Grass_CS g_GrassCS || exit /b 1
call :shader Vegetation.hlsl cs_6_5 CSGrass GrassRT_CS g_GrassRTCS -DRT || exit /b 1
call :shader Vegetation.hlsl vs_6_0 VSGrass Grass_VS g_GrassVS || exit /b 1
call :shader Vegetation.hlsl ps_6_0 PSGrass Grass_PS g_GrassPS || exit /b 1
call :shader Vegetation.hlsl vs_6_0 VSImpostor VegImp_VS g_VegImpVS || exit /b 1
call :shader Vegetation.hlsl ps_6_0 PSImpostor VegImp_PS g_VegImpPS || exit /b 1
call :shader Vegetation.hlsl ps_6_5 PSImpostor VegImpRT_PS g_VegImpRTPS -DRT || exit /b 1
call :shader Vegetation.hlsl cs_6_0 CSGrassFar GrassFar_CS g_GrassFarCS || exit /b 1
call :shader Vegetation.hlsl cs_6_5 CSGrassFar GrassFarRT_CS g_GrassFarRTCS -DRT || exit /b 1
call :shader Vegetation.hlsl vs_6_0 VSGrassFar GrassFar_VS g_GrassFarVS || exit /b 1
call :shader Vegetation.hlsl ps_6_0 PSGrassFar GrassFar_PS g_GrassFarPS || exit /b 1
call :shader Vegetation.hlsl vs_6_0 VSGrassGround GrassGround_VS g_GrassGroundVS || exit /b 1
call :shader Vegetation.hlsl ps_6_0 PSGrassGround GrassGround_PS g_GrassGroundPS || exit /b 1
call :shader Blit.hlsl vs_6_0 VSMain Blit_VS g_BlitVS || exit /b 1
call :shader Overlay.hlsl vs_6_0 VSParticle ParticleVS g_ParticleVS || exit /b 1
call :shader Overlay.hlsl ps_6_0 PSParticle ParticlePS g_ParticlePS || exit /b 1
call :shader Overlay.hlsl ps_6_0 PSRain RainPS g_RainPS || exit /b 1
call :shader Overlay.hlsl vs_6_0 VSGlow GlowVS g_GlowVS || exit /b 1
call :shader Overlay.hlsl ps_6_0 PSGlow GlowPS g_GlowPS || exit /b 1
call :shader Overlay.hlsl vs_6_0 VSHud HudVS g_HudVS || exit /b 1
call :shader Overlay.hlsl ps_6_0 PSHud HudPS g_HudPS || exit /b 1
call :shader Blit.hlsl ps_6_0 PSMain Blit_PS g_BlitPS || exit /b 1
call :shader Effects.hlsl vs_6_0 VSSkid FxSkidVS g_FxSkidVS || exit /b 1
call :shader Effects.hlsl ps_6_0 PSSkid FxSkidPS g_FxSkidPS || exit /b 1
call :shader Effects.hlsl vs_6_0 VSSmoke FxSmokeVS g_FxSmokeVS || exit /b 1
call :shader Effects.hlsl ps_6_0 PSSmoke FxSmokePS g_FxSmokePS || exit /b 1
call :shader Effects.hlsl vs_6_0 VSSpark FxSparkVS g_FxSparkVS || exit /b 1
call :shader Effects.hlsl ps_6_0 PSSpark FxSparkPS g_FxSparkPS || exit /b 1
call :shader Effects.hlsl vs_6_0 VSFlame FxFlameVS g_FxFlameVS || exit /b 1
call :shader Effects.hlsl ps_6_0 PSFlame FxFlamePS g_FxFlamePS || exit /b 1
call :shader Effects.hlsl vs_6_0 VSFlameLight FxFlameLightVS g_FxFlameLightVS || exit /b 1
call :shader Effects.hlsl ps_6_0 PSFlameLight FxFlameLightPS g_FxFlameLightPS || exit /b 1
call :shader Effects.hlsl vs_6_0 VSHaze FxHazeVS g_FxHazeVS || exit /b 1
call :shader Effects.hlsl ps_6_0 PSHaze FxHazePS g_FxHazePS || exit /b 1
call :shader Effects.hlsl vs_6_0 VSWetTrack FxWetTrackVS g_FxWetTrackVS || exit /b 1
call :shader Effects.hlsl ps_6_0 PSWetTrack FxWetTrackPS g_FxWetTrackPS || exit /b 1
call :shader Effects.hlsl vs_6_0 VSWater FxWaterVS g_FxWaterVS || exit /b 1
call :shader Effects.hlsl vs_6_0 VSDrop FxDropVS g_FxDropVS || exit /b 1
call :shader Effects.hlsl ps_6_0 PSDrop FxDropPS g_FxDropPS || exit /b 1
call :shader PostFx.hlsl cs_6_0 CSPrepare PostPrepare_CS g_PostPrepareCS || exit /b 1
call :shader PostFx.hlsl cs_6_0 CSNeighborMax PostNeighbor_CS g_PostNeighborCS || exit /b 1
call :shader PostFx.hlsl cs_6_0 CSBloomDown PostBloomDown_CS g_PostBloomDownCS || exit /b 1
call :shader PostFx.hlsl cs_6_0 CSBloomUp PostBloomUp_CS g_PostBloomUpCS || exit /b 1
call :shader PostFx.hlsl vs_6_0 VSFinal PostFinal_VS g_PostFinalVS || exit /b 1
call :shader PostFx.hlsl ps_6_0 PSFinal PostFinal_PS g_PostFinalPS || exit /b 1
call :shader PostFx.hlsl ps_6_0 PSPicture PostPicture_PS g_PostPicturePS || exit /b 1
call :shader PostFx.hlsl ps_6_0 PSCameraCarMask PostMask_PS g_PostMaskPS || exit /b 1
call :shader EnvDamage.hlsl vs_6_0 VSDecal EnvDecalVS g_EnvDecalVS || exit /b 1
call :shader EnvDamage.hlsl ps_6_0 PSDecal EnvDecalPS g_EnvDecalPS || exit /b 1

echo [2/3] C++ (%CONFIG%)
powershell -NoProfile -ExecutionPolicy Bypass -File "%ROOT%tools\build_s1_originals.ps1" -OutputFile "%OBJ%\S1Originals.inc" || exit /b 1
python -I -B "%ROOT%tools\build_generation_payload.py" "%OBJ%\GenerationPayload.inc" || exit /b 1
call "%ROOT%tools\build_ymfm.bat" "%OBJ%" %CONFIG% || exit /b 1
set CFLAGS=/nologo /std:c++17 /EHsc /W4 /permissive- /MP /Zi /DUNICODE /D_UNICODE
if defined S2_SETUP (
    python -I -B "%ROOT%tools\build_s2_payload.py" "%OBJ%\S2Payload.inc" || exit /b 1
    rc.exe /nologo /fo "%OBJ%\S2Setup.res" "%ROOT%setup\S2Setup.rc" || exit /b 1
    set S2_DIALOG="%OBJ%\S2Setup.res"
    set CFLAGS=!CFLAGS! /DTSE_S2_SETUP
)
if /i "%CONFIG%"=="debug" (
    set CFLAGS=!CFLAGS! /Od /MDd /D_DEBUG
) else (
    set CFLAGS=!CFLAGS! /O2 /MD /DNDEBUG
)
rem Keep __FILE__ and the debug directory free of private workstation paths.
pushd "%ROOT%" || exit /b 1
call :compile
set "COMPILE_RC=!errorlevel!"
popd
if not "!COMPILE_RC!"=="0" exit /b !COMPILE_RC!

echo [3/3] Streamline runtime (%SLBIN%)
if not exist "%OUT%\licenses\ymfm" mkdir "%OUT%\licenses\ymfm"
copy /y "%ROOT%third_party\ymfm\LICENSE" "%OUT%\licenses\ymfm\LICENSE" >nul || exit /b 1
for %%f in (sl.interposer.dll sl.common.dll sl.dlss.dll nvngx_dlss.dll) do (
    copy /y "%SLBIN%\%%f" "%OUT%\bin\" >nul || exit /b 1
)
copy /y "%ROOT%third_party\streamline\bin\x64\nvngx_dlss.license.txt" "%OUT%\bin\" >nul

echo Build OK: %OUT%\bin\tse.exe
exit /b 0

:shader
"%DXC%" -nologo -T %2 -E %3 -O3 -Fh "%SH%\%4.h" -Vn %5 %6 "%ROOT%shaders\%1"
exit /b %errorlevel%

:compile
rem Keep a parallel rebuild from starving an active race. Wait for the real compiler exit code.
start "" /b /wait /belownormal cl.exe %CFLAGS% /I"src" /I"%OBJ%" /I"%SH%" /I"%ROOT%third_party\streamline\include" /I"%ROOT%third_party\ymfm\src" ^
   /Fo"%OBJ%\\" /Fd"%OBJ%\vc.pdb" "src\*.cpp" "%OBJ%\ymfm.lib" %S2_DIALOG% /Fe"%OUT%\bin\tse.exe" ^
   /link /SUBSYSTEM:CONSOLE /DEBUG /PDBALTPATH:%%_PDB%% /OPT:REF ^
   d3d12.lib dxgi.lib dxguid.lib user32.lib gdi32.lib ole32.lib windowscodecs.lib uuid.lib ws2_32.lib xinput.lib
if errorlevel 1 exit /b 1

rem The CPU progress window shares the installer and tool checks. Link only the modules it uses.
(for %%f in ("src\*.cpp") do if /i not "%%~nf"=="main" echo "%OBJ%\%%~nf.obj") > "%OBJ%\setup-inputs.rsp"
lib /nologo /out:"%OBJ%\setup.lib" @"%OBJ%\setup-inputs.rsp" || exit /b 1
cl %CFLAGS% /I"src" /I"%OBJ%" /Fo"%OBJ%\\" /Fd"%OBJ%\setup.pdb" "setup\*.cpp" ^
   "%OBJ%\setup.lib" "%OBJ%\ymfm.lib" /Fe"%OUT%\bin\tse-setup.exe" /link /SUBSYSTEM:WINDOWS /DEBUG /PDBALTPATH:%%_PDB%% /OPT:REF ^
   user32.lib gdi32.lib ole32.lib shell32.lib windowscodecs.lib uuid.lib || exit /b 1
exit /b 0
