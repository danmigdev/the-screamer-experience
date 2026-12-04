# Downloads the NVIDIA Streamline SDK into third_party/streamline.
# Usage: powershell -ExecutionPolicy Bypass -File tools\fetch_streamline.ps1 [-Version 2.14.16]
param(
    [string]$Version = "2.14.16"
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$dest = Join-Path $root "third_party\streamline"
$zip = Join-Path $env:TEMP "streamline-sdk-v$Version.zip"
$url = "https://github.com/NVIDIA-RTX/Streamline/releases/download/v$Version/streamline-sdk-v$Version.zip"

if (Test-Path (Join-Path $dest "include\sl.h")) {
    Write-Host "Streamline already present in $dest"
    exit 0
}

Write-Host "Downloading $url"
Invoke-WebRequest -Uri $url -OutFile $zip -UseBasicParsing

$tmp = Join-Path $env:TEMP "streamline-sdk-v$Version"
if (Test-Path $tmp) { Remove-Item -Recurse -Force $tmp }
Expand-Archive -Path $zip -DestinationPath $tmp

# The archive may or may not contain a single top-level folder.
$inner = Get-ChildItem $tmp
if ($inner.Count -eq 1 -and $inner[0].PSIsContainer -and -not (Test-Path (Join-Path $tmp "include"))) {
    $tmp = $inner[0].FullName
}

New-Item -ItemType Directory -Force (Split-Path $dest) | Out-Null
if (Test-Path $dest) { Remove-Item -Recurse -Force $dest }
Move-Item $tmp $dest
Remove-Item $zip

Write-Host "Streamline $Version installed to $dest"
