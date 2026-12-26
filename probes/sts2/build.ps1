#requires -Version 7.0
<#
.SYNOPSIS
Build the optional probe for a trusted, local v0.113.0 test copy.
.DESCRIPTION
Use a clean Windows x64 .NET 9 SDK and a NEW external output directory.
Only the LanternProbe child folder is for the test copy. Never redistribute the output.
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory)][ValidateNotNullOrEmpty()][string]$GameCopy,
    [Parameter(Mandatory)][ValidateNotNullOrEmpty()][string]$Output
)
$ErrorActionPreference = 'Stop'
if (!$IsWindows -or ![Environment]::Is64BitProcess) { throw 'Windows x64 PowerShell 7 is required.' }

function Get-ProbePath([string]$Path) {
    if ($Path -match '(^[\\/]{2}|(^|[\\/])\.\.([\\/]|$)|[;$%*?"<>|])') {
        throw 'Use a normal local path without parent traversal or build expressions.'
    }
    $full = [IO.Path]::TrimEndingDirectorySeparator([IO.Path]::GetFullPath($Path, $PWD.ProviderPath))
    if ($full -notmatch '^[a-z]:\\' -or $full.Substring(2).Contains(':') -or
        [IO.DriveInfo]::new($full.Substring(0, 3)).DriveType -ne [IO.DriveType]::Fixed) {
        throw 'Use a local fixed drive.'
    }
    $cursor = $full.Substring(0, 3)
    foreach ($part in $full.Substring(3).Split('\')) {
        $cursor = [IO.Path]::Combine($cursor, $part)
        if ([IO.File]::GetAttributes($cursor).HasFlag([IO.FileAttributes]::ReparsePoint)) {
            throw 'Links and reparse points are prohibited.'
        }
    }
    return $full
}

function Assert-ProbeAssembly([string]$Path, [string]$Name) {
    $file = Get-ProbePath $Path
    $assembly = [Reflection.AssemblyName]::GetAssemblyName($file)
    if ($assembly.Name -cne $Name) { throw "Unexpected reference identity for $Name" }
}

$game = Get-ProbePath $GameCopy
$meta = Get-ProbePath (Join-Path $game 'release_info.json')
if ([IO.FileInfo]::new($meta).Length -gt 65536 -or
    ([IO.File]::ReadAllText($meta) | ConvertFrom-Json).version -cne 'v0.113.0') {
    throw 'Expected the supported v0.113.0 game copy.'
}
$data = Get-ProbePath (Join-Path $game 'data_sts2_windows_x86_64')
$source = Get-ProbePath $PSScriptRoot
$dotnet = Get-ProbePath (Join-Path ([Environment]::GetFolderPath('ProgramFiles')) 'dotnet\dotnet.exe')
if ($Output -match '(^[\\/]{2}|(^|[\\/])\.\.([\\/]|$)|[;$%*?"<>|])') {
    throw 'Choose a simple local output path.'
}
$dest = [IO.Path]::GetFullPath($Output, $PWD.ProviderPath).TrimEnd('\')
$null = Get-ProbePath ([IO.Path]::GetDirectoryName($dest))
if ($dest.Substring(2).Contains(':') -or $dest.StartsWith("$game\", [StringComparison]::OrdinalIgnoreCase) -or
    $dest.StartsWith("$source\", [StringComparison]::OrdinalIgnoreCase) -or
    (Test-Path -LiteralPath $dest)) {
    throw 'Choose a new output outside the game copy and probe sources.'
}

function Invoke-ProbeSdk([string[]]$Arguments) {
    $start = [Diagnostics.ProcessStartInfo]::new($dotnet)
    $start.UseShellExecute = $false
    $start.CreateNoWindow = $true
    $start.RedirectStandardOutput = $true
    $start.RedirectStandardError = $true
    $start.WorkingDirectory = $project
    foreach ($arg in $Arguments) { $start.ArgumentList.Add($arg) }
    $start.Environment.Clear()
    $settings = @{
        SystemRoot = [Environment]::GetFolderPath('Windows')
        WINDIR = [Environment]::GetFolderPath('Windows')
        PATH = [Environment]::SystemDirectory
        DOTNET_CLI_TELEMETRY_OPTOUT = '1'
        DOTNET_NOLOGO = '1'
        DOTNET_GENERATE_ASPNET_CERTIFICATE = 'false'
        DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE = 'true'
        DOTNET_CLI_HOME = $workspace
        DOTNET_MULTILEVEL_LOOKUP = '0'
        HOME = $workspace
        USERPROFILE = $workspace
        APPDATA = $workspace
        LOCALAPPDATA = $workspace
        ProgramData = $workspace
        ProgramFiles = [Environment]::GetFolderPath('ProgramFiles')
        'ProgramFiles(x86)' = [Environment]::GetFolderPath('ProgramFilesX86')
        TEMP = $workspace
        TMP = $workspace
        NUGET_PACKAGES = (Join-Path $workspace 'packages')
        NUGET_HTTP_CACHE_PATH = (Join-Path $workspace 'cache')
        MSBuildEnableWorkloadResolver = 'false'
        LanternGameData = $data
    }
    foreach ($key in $settings.Keys) { $start.Environment[$key] = $settings[$key] }
    $child = [Diagnostics.Process]::Start($start)
    try {
        $stdout = $child.StandardOutput.ReadToEndAsync()
        $stderr = $child.StandardError.ReadToEndAsync()
        if (!$child.WaitForExit(120000)) {
            $child.Kill($true)
            throw 'Probe SDK timed out.'
        }
        $text = $stdout.GetAwaiter().GetResult() + $stderr.GetAwaiter().GetResult()
        if ($child.ExitCode -ne 0) {
            $errorCode = [regex]::Match($text, '\b(?:MSB|CS|NETSDK|NU)\d+\b').Value
            throw "Probe SDK failed ($($child.ExitCode)) $errorCode. Check .NET 9 and the reference files."
        }
        return $text.Trim()
    } finally {
        $child.Dispose()
    }
}

$handles = [Collections.Generic.List[IO.FileStream]]::new()
try {
    # Deny replacement and writes while the SDK consumes the two explicit references.
    foreach ($name in @('GodotSharp','sts2')) {
        $file = Get-ProbePath (Join-Path $data "$name.dll")
        $handles.Add([IO.File]::OpenRead($file))
        Assert-ProbeAssembly $file $name
    }
    $null = New-Item -ItemType Directory -Path $dest
    $null = Get-ProbePath $dest
    $workspace = (New-Item -ItemType Directory -Path (Join-Path $dest 'private-build')).FullName
    $project = (New-Item -ItemType Directory -Path (Join-Path $workspace 'src')).FullName
    foreach ($name in 'global.json','NuGet.Config','LanternProbe.csproj','Measure.cs','LanternProbe.json') {
        [IO.File]::Copy((Get-ProbePath (Join-Path $source $name)), (Join-Path $project $name))
    }
    $sdk = Invoke-ProbeSdk @('--version')
    if ($sdk -notmatch '^9\.0\.[0-9]+$') { throw 'A stable .NET 9 SDK is required.' }
    $artifacts = Join-Path $workspace 'artifacts'
    $null = Invoke-ProbeSdk @('build', 'LanternProbe.csproj', '--disable-build-servers',
        '-c', 'Release', '--artifacts-path', $artifacts, '--configfile', (Join-Path $project 'NuGet.Config'),
        '-p:ImportDirectoryBuildProps=false', '-p:ImportDirectoryBuildTargets=false',
        '-p:ImportDirectoryPackagesProps=false', '-p:BuildProjectReferences=false')
    $release = Get-ProbePath (Join-Path $artifacts 'bin\LanternProbe\release')
    foreach ($item in (Get-ChildItem -LiteralPath $release -Force)) {
        if ($item.Name -cnotin 'LanternProbe.dll','LanternProbe.deps.json' -or $item.PSIsContainer) {
            throw 'Unexpected files in probe SDK build output.'
        }
    }
    $binary = Get-ProbePath (Join-Path $release 'LanternProbe.dll')
    $handles.Add([IO.File]::OpenRead($binary))
    Assert-ProbeAssembly $binary 'LanternProbe'
    $mod = (New-Item -ItemType Directory -Path (Join-Path (Get-ProbePath $dest) 'LanternProbe')).FullName
    [IO.File]::Copy($binary, (Join-Path $mod 'LanternProbe.dll'))
    [IO.File]::Copy((Get-ProbePath (Join-Path $project 'LanternProbe.json')), (Join-Path $mod 'LanternProbe.json'))
    Write-Output $mod
} finally {
    foreach ($handle in $handles) { $handle.Dispose() }
}
