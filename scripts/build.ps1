#requires -Version 7.0
<#
.SYNOPSIS
Build a development copy. For a release, use scripts/package_release.py.
.DESCRIPTION
-SkipInstall reuses a development venv. -PythonHome specifies its root.
-GameCopy explicitly opts in to a separate local-only probe build.
-StageOnly leaves the new folder under build for the calling packager.
#>
[CmdletBinding()]
param([switch]$SkipInstall, [string]$GameCopy, [string]$PythonHome, [switch]$StageOnly)
$ErrorActionPreference = "Stop"
Set-Location -LiteralPath (Split-Path $PSScriptRoot)
if ($StageOnly -and $GameCopy) {throw 'Keep local probes out of staging.'}
foreach ($path in 'build','dist','.venv') {
    $item = Get-Item -LiteralPath $path -Force -ErrorAction SilentlyContinue
    if ($item -and $item.Attributes.HasFlag([IO.FileAttributes]::ReparsePoint)) {throw 'Build root is a link.'}
}
if (!$StageOnly -and (Test-Path -LiteralPath 'dist/Godot-Lantern')) {
    throw 'Choose a clean development directory. Existing dist/Godot-Lantern was preserved.'
}
$env:PYTHONPATH = "$pwd\src"
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD = '1'
$env:QT_QPA_PLATFORM = 'offscreen'
$stage = Join-Path "$pwd/build" ("stage-" + [guid]::NewGuid().ToString("N").Substring(0,10))
New-Item -ItemType Directory -Path $stage | Out-Null
$env:PYINSTALLER_CONFIG_DIR = "$stage\cache"
$env:TMP = $env:TEMP = "$stage\tmp"
New-Item -ItemType Directory -Path $env:TEMP | Out-Null
if (!$PythonHome) { $PythonHome = "$pwd\.venv" }
$python = Join-Path $PythonHome 'Scripts/python.exe'
if (!(Test-Path -LiteralPath $python -PathType Leaf)) {
    if ($SkipInstall -or $PSBoundParameters.ContainsKey('PythonHome')) {throw 'Development venv missing'}
    py -3.13 -m venv .venv
    if ($LASTEXITCODE) {throw 'Cannot create venv'}
}
function Invoke-BuildPython {
    & $python -I -X utf8 @args
    if ($LASTEXITCODE) { throw 'Build step failed. See output above.' }
}
if (!$SkipInstall) {
    Invoke-BuildPython -m pip install --no-cache-dir -e ".[dev]"
}
Invoke-BuildPython -m pytest -q
Invoke-BuildPython scripts/icon.py
Invoke-BuildPython -m PyInstaller --onedir --windowed --noupx --name Godot-Lantern --icon "$pwd/build/lantern.ico" --paths "$pwd/src" --add-data "$pwd/assets;assets" --specpath $stage --workpath "$stage/work" --distpath $stage --exclude-module tkinter --exclude-module PySide6.QtQml --exclude-module PySide6.QtQuick --exclude-module PySide6.QtNetwork --exclude-module PySide6.QtOpenGLWidgets src/lantern/main.py
$app = "$stage\Godot-Lantern"
$filtered = "$stage\filtered\Godot-Lantern"
Invoke-BuildPython scripts/stage_windows.py $app $filtered
if ($GameCopy) {
    & ./probes/sts2/build.ps1 -GameCopy $GameCopy -Output "$stage/probe"
    [IO.File]::Copy("$stage/probe/LanternProbe/LanternProbe.dll", "$filtered/probes/sts2/LanternProbe.dll")
    Write-Host "Private probe build only: $filtered"
    return
}
if ($StageOnly) {
    [IO.File]::Move("$pwd/build/lantern.ico", "$stage/lantern.ico")
    return
}
[IO.Directory]::CreateDirectory("$pwd/dist") | Out-Null
$out = "$pwd/dist/Godot-Lantern"
$zip = "$pwd/dist/Godot-Lantern-0.4.1-beta-mitnc-win64.zip"
if ((Test-Path -LiteralPath $out) -or (Test-Path -LiteralPath $zip)) { throw 'Existing dist preserved.' }
Compress-Archive -LiteralPath $filtered -DestinationPath "$stage/dev.zip"
[IO.Directory]::Move($filtered, $out)
[IO.File]::Move("$stage/dev.zip", $zip)
Get-FileHash -LiteralPath $zip
