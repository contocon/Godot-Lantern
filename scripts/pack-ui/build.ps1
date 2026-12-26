param(
    [string]$Output,
    [string]$Icon
)
$ErrorActionPreference = 'Stop'
$project = (Get-Item -LiteralPath $PSScriptRoot).Parent.Parent.FullName
if (!$Output) { $Output = Join-Path $project 'Lantern-Pack.exe' }
if (!$Icon) { $Icon = Join-Path $project 'build\lantern.ico' }
if (![IO.Path]::IsPathRooted($Output) -or ![IO.Path]::IsPathRooted($Icon)) {
    throw 'Pass absolute paths to -Output and -Icon.'
}
if ([IO.Path]::GetExtension($Output) -ne '.exe') { throw 'Output must end in .exe' }
if (!(Test-Path -LiteralPath $Icon -PathType Leaf)) { throw 'Missing icon. Run scripts/icon.py in the project first.' }
$csc = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
if (!(Test-Path -LiteralPath $csc -PathType Leaf)) { throw 'Windows x64 with .NET Framework 4.8 is required.' }
[IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($Output)) | Out-Null
& $csc /nologo /target:winexe /platform:x64 /codepage:65001 /optimize+ /debug- /warnaserror+ /reference:System.Windows.Forms.dll /reference:System.Drawing.dll "/win32icon:$Icon" "/win32manifest:$PSScriptRoot\launcher.manifest" "/out:$Output" "$PSScriptRoot\Launcher.cs"
if ($LASTEXITCODE -ne 0) { throw "Launcher compilation failed ($LASTEXITCODE)" }
Write-Output $Output
