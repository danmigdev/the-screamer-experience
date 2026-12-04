# Runs the front end's headless tests (no window, no GPU): every tests\menu\*.txt script with
# --menu-test, at below-normal priority. Usage (from the repository root):
#   powershell -ExecutionPolicy Bypass -File tools\menu_tests.ps1 [-Exe build\release\bin\tse.exe]
#                                       [-Index work\content_index.json] [-Log DIR]
param(
    [string]$Exe = "build\release\bin\tse.exe",
    [string]$Index = "",
    [string]$Log = ""
)
$fail = 0
foreach ($t in Get-ChildItem tests\menu\*.txt | Sort-Object Name) {
    $a = @('--menu-test', $t.FullName)
    if ($Index) { $a += @('--content-index', $Index) }
    $out = if ($Log) { Join-Path $Log ($t.BaseName + '.log') } else { [System.IO.Path]::GetTempFileName() }
    $p = Start-Process -FilePath $Exe -ArgumentList $a -NoNewWindow -PassThru -RedirectStandardOutput $out -RedirectStandardError "$out.err"
    $null = $p.Handle # keeps the exit code readable
    try { $p.PriorityClass = 'BelowNormal' } catch {}
    $p.WaitForExit()
    $summary = (Get-Content $out | Select-String 'Menu test .*checks').Line
    $errors = Get-Content "$out.err" | Select-String 'FAILED|unknown'
    if ($p.ExitCode -ne 0) { $fail++; "FAIL  $($t.Name)  $summary"; $errors | Select-Object -First 5 | ForEach-Object { "      $($_.Line)" } }
    else { "ok    $($t.Name)  $summary" }
}
if ($fail) { "$fail test(s) failed"; exit 1 } else { "all menu tests passed" }
