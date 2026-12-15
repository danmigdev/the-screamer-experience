# Embed only the input identities. A standalone setup has no Python or recipe directory.
param([Parameter(Mandatory = $true)][string]$OutputFile)
$ErrorActionPreference = 'Stop'
$generator = Get-Content -LiteralPath (Join-Path $PSScriptRoot 's1_generate.py') -Raw
if ($generator -cnotmatch "(?m)^RECIPE_PATH\s*=\s*TOOLS/'(recipes/[a-zA-Z0-9_]+\.json)'\s*$") {
    throw 'Cannot find the default S1 generation recipe.'
}
$recipe = Get-Content -LiteralPath (Join-Path $PSScriptRoot $Matches[1]) -Raw | ConvertFrom-Json
if ($recipe.format -ne 'tse-generation-recipe' -or !$recipe.inputs) {
    throw 'The generation recipe has no archive identities.'
}
$seen = @{}
$lines = foreach ($archive in $recipe.inputs) {
    if ($archive.path -notmatch '^[a-z0-9_]+/[a-z0-9_]+\.dat\z' -or $seen.ContainsKey($archive.path) -or
        $archive.sha256 -cnotmatch '^[0-9a-f]{64}\z' -or $archive.size -notmatch '^[1-9][0-9]*\z' -or
        [long]$archive.size -gt 128MB) {
        throw 'Invalid or duplicate S1 archive identity.'
    }
    $seen[$archive.path] = $true
    '{"' + $archive.path + '", ' + $archive.size + ', "' + $archive.sha256 + '"},'
}
Set-Content -LiteralPath $OutputFile -Value $lines -Encoding Ascii
