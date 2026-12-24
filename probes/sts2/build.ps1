param(
    [Parameter(Mandatory)][string]$GameCopy,
    [Parameter(Mandatory)][string]$Output
)
$ErrorActionPreference = 'Stop'
$data = Join-Path (Resolve-Path -LiteralPath $GameCopy).Path 'data_sts2_windows_x86_64'
foreach ($name in @('GodotSharp.dll','sts2.dll')) {
    if (!(Test-Path -LiteralPath (Join-Path $data $name) -PathType Leaf)) {
        throw "Missing $name in $data"
    }
}
if (Test-Path -LiteralPath $Output) { throw "Choose a new output directory." }
$dest = (New-Item -ItemType Directory -Path $Output).FullName
$previous = $env:LanternGameData
try {
    $env:LanternGameData = $data
    & dotnet build "$PSScriptRoot/LanternProbe.csproj" -c Release --artifacts-path "$dest/artifacts" --configfile "$PSScriptRoot/NuGet.Config"
    if ($LASTEXITCODE) { throw "Build failed" }
    $mod = New-Item -ItemType Directory -Path "$dest/LanternProbe"
    Copy-Item -LiteralPath "$dest/artifacts/bin/LanternProbe/release/LanternProbe.dll","$PSScriptRoot/LanternProbe.json" -Destination $mod.FullName
    Write-Output $mod.FullName
} finally {
    $env:LanternGameData = $previous
}
