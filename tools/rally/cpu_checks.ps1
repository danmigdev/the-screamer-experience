# CPU checks of the exported Screamer Rally tracks (no window, no GPU), one job at a time:
# cropped top-down map, chase views along the racing line, track_check (lines on the road,
# grid, bank), and a headless --sim-only race in the engine.
#
#   powershell -File tools\rally\cpu_checks.ps1 -Work C:\...\sc\work\agent_rally -Exe C:\...\tse.exe [-Tracks "1,2,3"] [-SimSeconds 300] [-Only "map,views,check,sim"]
#
# Outputs (derived from the game data, keep local): <Work>\maps, <Work>\previews, <Work>\logs.
param(
    [Parameter(Mandatory = $true)][string]$Work,
    [string]$Exe = "",
    [string]$Tracks = "1,2,3,4,5,6,7",
    [int]$SimSeconds = 300,
    [string]$Only = "map,views,check,sim"
)
$ErrorActionPreference = "Continue"
$trackList = $Tracks.Split(",") | ForEach-Object { [int]$_ }
$steps = $Only.Split(",")
$env:OMP_NUM_THREADS = 4; $env:OPENBLAS_NUM_THREADS = 4; $env:MKL_NUM_THREADS = 4; $env:NUMEXPR_NUM_THREADS = 4
$py = Join-Path $Work "venv\Scripts\python.exe"
$tools = Split-Path -Parent $MyInvocation.MyCommand.Path
$names = @{1 = "WALES"; 2 = "SWEDEN"; 3 = "CHINA"; 4 = "CANADA"; 5 = "ITALY"; 6 = "ARIZONA"; 7 = "STADIUM" }
foreach ($d in "maps", "previews", "logs", "sim") { New-Item -ItemType Directory -Force (Join-Path $Work $d) | Out-Null }
foreach ($n in $trackList) {
    $nm = "RALLY${n}_$($names[$n])"
    $scrm = Join-Path $Work "scrm\$nm.scrm"
    if ($steps -contains "map") {
        & $py -I "$tools\rviews.py" map $scrm (Join-Path $Work "maps\${nm}_map.png") --size 1400 | Out-Null
    }
    if ($steps -contains "views") {
        & $py -I "$tools\rviews.py" views $scrm (Join-Path $Work "previews\${nm}_views.png") | Out-Null
    }
    if ($steps -contains "check") {
        & $py -I "$tools\run_tool.py" track_check $scrm *> (Join-Path $Work "logs\check_$nm.log")
    }
    if ($steps -contains "sim" -and $Exe) {
        Push-Location (Join-Path $Work "sim")
        & $Exe --track $scrm --sim-only $SimSeconds --verbose *> (Join-Path $Work "logs\sim_$nm.log")
        Pop-Location
    }
    "$nm done"
}
