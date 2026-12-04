# Downloads the NVIDIA Streamline SDK into third_party/streamline. The archive's SHA-256 is checked against the
# digest NVIDIA's GitHub release publishes for it before anything is unpacked.
# Usage: powershell -ExecutionPolicy Bypass -File tools\fetch_streamline.ps1 [-Version 2.14.16] [-Sha256 <hex>]
param(
    [string]$Version = "2.14.16",
    [string]$Sha256 = ""
)

$ErrorActionPreference = "Stop"
# Windows PowerShell 5.1 redraws its progress bar for every chunk of a download or an archive, which makes both many
# times slower; nothing here needs it.
$ProgressPreference = "SilentlyContinue"

# The SHA-256 of each known SDK archive (the release asset's digest). Another version needs -Sha256.
$known = @{ "2.14.16" = "32041e51db0cab709a271b72a352281b690c2abbd669a827809401a5dd23956b" }
if (-not $Sha256) {
    if (-not $known.ContainsKey($Version)) {
        throw "No known SHA-256 for Streamline ${Version}: pass -Sha256 with the digest of the release asset."
    }
    $Sha256 = $known[$Version]
}

$root = Split-Path -Parent $PSScriptRoot
$dest = Join-Path $root "third_party\streamline"
$zip = Join-Path $env:TEMP "streamline-sdk-v$Version.zip"
$url = "https://github.com/NVIDIA-RTX/Streamline/releases/download/v$Version/streamline-sdk-v$Version.zip"

if (Test-Path (Join-Path $dest "include\sl.h")) {
    Write-Host "Streamline already present in $dest"
    exit 0
}

# curl and tar ship with Windows 10 and 11 and are much faster than Invoke-WebRequest and Expand-Archive; those
# remain the fallback.
$curl = Join-Path $env:SystemRoot "System32\curl.exe"
$tar = Join-Path $env:SystemRoot "System32\tar.exe"

Write-Host "Downloading $url"
if (Test-Path $curl) {
    & $curl --fail --location --silent --show-error --retry 3 --output $zip $url
    if ($LASTEXITCODE -ne 0) { throw "Download failed (curl exit code $LASTEXITCODE)" }
} else {
    Invoke-WebRequest -Uri $url -OutFile $zip -UseBasicParsing
}

$actual = (Get-FileHash -Algorithm SHA256 $zip).Hash.ToLower()
if ($actual -ne $Sha256.ToLower()) {
    Remove-Item $zip
    throw "SHA-256 mismatch for $url`n  expected $Sha256`n  got      $actual"
}

$tmp = Join-Path $env:TEMP "streamline-sdk-v$Version"
if (Test-Path $tmp) { Remove-Item -Recurse -Force $tmp }
New-Item -ItemType Directory -Force $tmp | Out-Null
if (Test-Path $tar) {
    & $tar -xf $zip -C $tmp
    if ($LASTEXITCODE -ne 0) { throw "Unpacking failed (tar exit code $LASTEXITCODE)" }
} else {
    Expand-Archive -Path $zip -DestinationPath $tmp
}

# The archive may or may not contain a single top-level folder.
$inner = Get-ChildItem $tmp
if ($inner.Count -eq 1 -and $inner[0].PSIsContainer -and -not (Test-Path (Join-Path $tmp "include"))) {
    $tmp = $inner[0].FullName
}

New-Item -ItemType Directory -Force (Split-Path $dest) | Out-Null
if (Test-Path $dest) { Remove-Item -Recurse -Force $dest }
Move-Item $tmp $dest
Remove-Item $zip

Write-Host "Streamline $Version installed to $dest (archive SHA-256 verified)"
