# GPU / RAM guard for the OpenScreamer agents. Every 5 s it samples the GPU (VRAM, temperature,
# power) and system RAM, logs a line to gpu_guard.log, and writes the status file that the GPU
# agents read before starting any GPU job (engine run, recording, Upscayl, music model):
#   <repository>\work\gpu_guard_status.txt
# First line: OK or HOLD, then the reason and the current values. HOLD when:
#   VRAM used > 10000 MiB, GPU temperature > 82 C, power draw > 185 W for 3 samples in a row,
#   or free system RAM < 8 GB. Agents must wait (poll every 15 s) while it says HOLD.
$status = Join-Path (Split-Path (Split-Path (Split-Path $PSScriptRoot))) 'work\gpu_guard_status.txt'
$log = Join-Path $PSScriptRoot 'gpu_guard.log'
$highPower = 0
while ($true) {
    $q = & nvidia-smi --query-gpu=memory.used,memory.total,temperature.gpu,power.draw,utilization.gpu --format=csv,noheader,nounits 2>$null
    $os = Get-CimInstance Win32_OperatingSystem
    $ramFree = [math]::Round($os.FreePhysicalMemory / 1MB, 1)
    $cpu = (Get-CimInstance Win32_Processor | Measure-Object -Property LoadPercentage -Average).Average
    if ($q) {
        $v = $q.Split(',') | ForEach-Object { $_.Trim() }
        $used = [double]$v[0]; $total = [double]$v[1]; $temp = [double]$v[2]; $pw = [double]$v[3]; $util = $v[4]
        if ($pw -gt 185) { $highPower++ } else { $highPower = 0 }
        $reasons = @()
        if ($used -gt 10000) { $reasons += "VRAM $used MiB > 10000" }
        if ($temp -gt 82) { $reasons += "GPU $temp C > 82" }
        if ($highPower -ge 3) { $reasons += "power $pw W > 185 for 15 s" }
        if ($ramFree -lt 8) { $reasons += "RAM free $ramFree GB < 8" }
        $state = if ($reasons.Count -gt 0) { 'HOLD' } else { 'OK' }
        $line = "{0:HH:mm:ss} {1} vram={2}/{3}MiB temp={4}C power={5}W gpu={6}% cpu={7}% ramfree={8}GB {9}" -f (Get-Date), $state, $used, $total, $temp, $pw, $util, $cpu, $ramFree, ($reasons -join '; ')
        Set-Content -Path $status -Value @($state, ($reasons -join '; '), $line) -Encoding utf8
        Add-Content -Path $log -Value $line
    }
    Start-Sleep -Seconds 5
}
