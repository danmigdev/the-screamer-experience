# CPU guard for the OpenScreamer agents: every 10 s, any agent tool process (python, compiler,
# linker, shader compiler, ffmpeg, engine, upscaler) is set to BelowNormal priority and kept off
# logical processors 0-3, so the desktop always has 4 free logical cores and priority over them.
# Logs changes to cpu_guard.log next to this script.
$names = @('python', 'pythonw', 'cl', 'link', 'dxc', 'fxc', 'ffmpeg', 'ffprobe', 'OpenScreamerRTX', 'upscayl-bin', 'MSBuild', 'mspdbsrv', 'vctip')
$mask = [IntPtr]0xFFF0   # logical processors 4..15
$log = Join-Path $PSScriptRoot 'cpu_guard.log'
while ($true) {
    # Processes of other projects (e.g. the hyperrig session) are left alone.
    $other = @{}
    Get-CimInstance Win32_Process -ErrorAction SilentlyContinue | Where-Object { $_.CommandLine -match 'hyperrig' -or $_.ExecutablePath -match 'hyperrig' } | ForEach-Object { $other[[int]$_.ProcessId] = $true }
    foreach ($p in Get-Process -Name $names -ErrorAction SilentlyContinue) {
        if ($other.ContainsKey($p.Id)) { continue }
        try {
            $changed = @()
            if ($p.PriorityClass -ne 'BelowNormal' -and $p.PriorityClass -ne 'Idle') {
                $old = $p.PriorityClass; $p.PriorityClass = 'BelowNormal'; $changed += "prio $old"
            }
            if ($p.ProcessorAffinity -ne $mask) { $p.ProcessorAffinity = $mask; $changed += 'affinity' }
            if ($changed.Count -gt 0) {
                Add-Content -Path $log -Value ("{0:HH:mm:ss} {1} {2}: {3}" -f (Get-Date), $p.Name, $p.Id, ($changed -join ', '))
            }
        } catch { }
    }
    Start-Sleep -Seconds 10
}
