#requires -Version 7.0
<#
.SYNOPSIS
Verify a local release directory. Supply a SHA256SUMS.txt digest received independently.
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$Directory,
    [ValidatePattern('^[a-fA-F0-9]{64}$')][string]$ExpectedListHash
)
$ErrorActionPreference = 'Stop'
$item = Get-Item -LiteralPath $Directory -Force
if (!$item.PSIsContainer) {throw 'Expected a directory'}
for ($ancestor = $item; $ancestor; $ancestor = $ancestor.Parent) {
    if ($ancestor.Attributes.HasFlag([IO.FileAttributes]::ReparsePoint)) {throw 'Linked folder'}
}
$files = @(Get-ChildItem -LiteralPath $item.FullName -Force)
foreach ($file in $files) {
    if ($file.PSIsContainer -or $file.Attributes.HasFlag([IO.FileAttributes]::ReparsePoint)) {
        throw 'Unexpected folder or link'
    }
}
$list = Join-Path $item.FullName 'SHA256SUMS.txt'
$actual = (Get-FileHash -LiteralPath $list -Algorithm SHA256).Hash
if ($ExpectedListHash -and $actual -ne $ExpectedListHash) {throw 'Checksum list differs from trusted digest'}
if (!$ExpectedListHash) {Write-Warning 'Integrity check only. Confirm the list hash through a trusted independent channel.'}
$seen = @{'SHA256SUMS.txt'=$actual}
foreach ($line in (Get-Content -LiteralPath $list -Encoding utf8)) {
    if ($line -cnotmatch '^([0-9a-f]{64})  ([a-zA-Z0-9][a-zA-Z0-9._-]*)$') {throw 'Invalid checksum row'}
    $hash = $Matches[1]
    $name = $Matches[2]
    if ($seen.ContainsKey($name) -or $name -cnotin $files.Name) {throw 'Missing or duplicate output'}
    if ((Get-FileHash -LiteralPath (Join-Path $item.FullName $name)).Hash -ne $hash) {throw "Hash mismatch $name"}
    $seen[$name] = $hash
}
if ($files.Count -ne $seen.Count -or !$seen.ContainsKey('BUILD.json')) {throw 'Unexpected files or missing record'}
$build = Get-Content -LiteralPath (Join-Path $item.FullName 'BUILD.json') -Raw | ConvertFrom-Json -AsHashtable
if ($build.commit -cnotmatch '^[0-9a-f]{40}$' -or $build.files.Count + 2 -ne $seen.Count) {throw 'Incomplete build record'}
foreach ($name in $build.files.Keys) {
    if (!$seen.ContainsKey($name) -or $build.files[$name] -ne $seen[$name]) {throw 'Build record mismatch'}
}
Write-Output ("Verified {0} files, commit {1}" -f ($seen.Count-1), $build.commit)
