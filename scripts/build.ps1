param([switch]$SkipInstall, [string]$GameCopy, [string]$ReleaseStage, [string]$PythonHome)
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot)
$env:PYTHONPATH = "$pwd\src"
$env:PYINSTALLER_CONFIG_DIR = "$pwd\build\cache"
$env:TMP = $env:TEMP = "$pwd\build\tmp"
New-Item -ItemType Directory -Force $env:TEMP | Out-Null
if (!$PythonHome) { $PythonHome = "$pwd\.venv" }
$python = "$PythonHome\Scripts\python.exe"
if (!(Test-Path $python)) {
    if ($ReleaseStage) { throw "Release environment missing" }
    py -3.13 -m venv .venv
    if ($LASTEXITCODE) {throw "venv"}
}
function Invoke-BuildPython {
    & $python @args
    if ($LASTEXITCODE) { throw "Python step failed: $args" }
}
if (!$SkipInstall) {
    Invoke-BuildPython -m pip install --no-cache-dir -e ".[dev]"
}
Invoke-BuildPython -m pytest -q
Invoke-BuildPython scripts/icon.py
$stage = "build\stage-" + [guid]::NewGuid().ToString("N").Substring(0,8)
Invoke-BuildPython -m PyInstaller --onedir --windowed --noupx --name Godot-Lantern --icon build/lantern.ico --paths src --add-data "assets;assets" --specpath . --distpath $stage --exclude-module tkinter --exclude-module PySide6.QtQml --exclude-module PySide6.QtQuick --exclude-module PySide6.QtNetwork --exclude-module PySide6.QtOpenGLWidgets src/lantern/main.py
$app = "$stage\Godot-Lantern"
Copy-Item packaging/licenses "$app\licenses" -Recurse
Copy-Item LICENSE,THIRD_PARTY.md,README.md,README.zh-CN.md,CONTRIBUTING.md,CHANGELOG.md $app
Copy-Item docs $app -Recurse
Copy-Item probes $app -Recurse -Exclude '*.dll','*.pdb','obj','bin'
if ($GameCopy) {
    & ./probes/sts2/build.ps1 -GameCopy $GameCopy -Output "$stage/probe"
    Copy-Item -LiteralPath "$stage/probe/LanternProbe/LanternProbe.dll" -Destination "$app/probes/sts2/"
}
Copy-Item "$PythonHome\Lib\site-packages\pyside6_essentials-*.dist-info\sboms\pyside6-essentials-*.cdx.json" "$app\licenses\PySide6.cdx.json"
$base = & $python -c "import sys;print(sys.base_prefix)"
Copy-Item "$base\LICENSE.txt" "$app\licenses\Python.txt"
Copy-Item "$PythonHome\Lib\site-packages\pyinstaller-*.dist-info\licenses\COPYING.txt" "$app\licenses\PyInstaller.txt"
Copy-Item examples $app -Recurse -Exclude '.godot','__pycache__','*.pyc'
$filtered = "$stage\filtered\Godot-Lantern"
Invoke-BuildPython scripts/stage_windows.py $app $filtered
$app = $filtered
if ($ReleaseStage) {
    if (Test-Path -LiteralPath $ReleaseStage) { throw "Release stage already exists" }
    Copy-Item -LiteralPath $app -Destination $ReleaseStage -Recurse
    return
}
New-Item -ItemType Directory -Force dist | Out-Null
$out = "dist\Godot-Lantern"
if (Test-Path $out) {
    if ((Test-Path "$out\data") -or (Get-Item $out).Attributes.HasFlag([IO.FileAttributes]::ReparsePoint)) {
        throw "Existing portable data or link detected. Preserve the old folder before rebuilding."
    }
    Move-Item -LiteralPath $out -Destination "$stage\previous"
}
Move-Item -LiteralPath $app -Destination $out
Compress-Archive -Path $out -DestinationPath dist/Godot-Lantern-0.4.1-beta-mitnc-win64.zip -Force
Get-FileHash dist/Godot-Lantern-0.4.1-beta-mitnc-win64.zip
