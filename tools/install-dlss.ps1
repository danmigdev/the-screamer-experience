# Optional installation from the root of an extracted Windows release. Never run by tse.exe.
param([string]$Archive)

$ErrorActionPreference = 'Stop'
$version = '2.14.16'
$expected = '32041e51db0cab709a271b72a352281b690c2abbd669a827809401a5dd23956b'
$url = "https://github.com/NVIDIA-RTX/Streamline/releases/download/v$version/streamline-sdk-v$version.zip"
$bin = Join-Path $PSScriptRoot 'bin'
if (-not (Test-Path -LiteralPath (Join-Path $bin 'tse.exe') -PathType Leaf)) {
    throw 'Extract the whole Windows release before running Install-DLSS.ps1.'
}

# The engine looks for the interposer first. Make it available only after all dependencies are in place.
$files = 'nvngx_dlss.dll', 'sl.common.dll', 'sl.dlss.dll', 'sl.interposer.dll'
foreach ($name in $files) {
    if (Test-Path -LiteralPath (Join-Path $bin $name)) {
        throw "$name already exists. Use a fresh release folder to avoid mixing runtime versions."
    }
}

Add-Type -AssemblyName System.IO.Compression
Add-Type -AssemblyName System.IO.Compression.FileSystem
$stage = Join-Path $bin ([IO.Path]::GetRandomFileName())
$installed = @()
[IO.Directory]::CreateDirectory($stage) | Out-Null
try {
    if (-not $Archive) {
        $Archive = Join-Path $stage 'sdk.zip'
        Write-Host "Downloading NVIDIA Streamline $version (276 MB) from $url"
        & "$env:SystemRoot\System32\curl.exe" --disable --fail --location --proto '=https' --silent --show-error --output $Archive $url
        if ($LASTEXITCODE) { throw 'Download failed. See README.md for offline installation.' }
    }

    # Hash and read from the same open file. Only extract the four production DLLs.
    $stream = [IO.File]::OpenRead((Get-Item -LiteralPath $Archive).FullName)
    try {
        if ((Get-FileHash -InputStream $stream -Algorithm SHA256).Hash -ne $expected) {
            throw "SHA-256 mismatch. Use the original NVIDIA Streamline $version SDK archive."
        }
        $stream.Position = 0
        $zip = [IO.Compression.ZipArchive]::new($stream)
        try {
            foreach ($name in $files) {
                $entry = $zip.GetEntry("bin/x64/$name")
                [IO.Compression.ZipFileExtensions]::ExtractToFile($entry, (Join-Path $stage $name))
            }
        } finally { $zip.Dispose() }
    } finally { $stream.Dispose() }

    foreach ($name in $files) {
        $target = Join-Path $bin $name
        [IO.File]::Move((Join-Path $stage $name), $target)
        $installed += $target
    }
    Write-Host 'DLSS runtime installed. Start bin\tse.exe as usual.'
} catch {
    foreach ($path in $installed) { [IO.File]::Delete($path) }
    throw
} finally {
    [IO.Directory]::Delete($stage, $true)
}
