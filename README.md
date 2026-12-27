# Godot Lantern · 提灯

**Windows setup**　Run the setup EXE and choose an empty writable folder. Close Lantern and select its existing installation to update. Run unins000.exe in that folder to uninstall. If the folder contains only data with a valid lantern.db after uninstall, select it again to reinstall and keep your history. If other files remain, leave them in place and choose an empty folder. The portable ZIP can be unpacked directly.

**If the database cannot open**, back up the whole data folder. Choose a separate empty folder in the startup dialog to continue. The default is data-recovery beside data. Original records stay in place. Select the same recovery folder next time or set LANTERN_HOME to it before launching.

Windows 10/11 x64 · Requires the system Visual C++ v14 runtime. [Windows conditions](packaging/windows/WINDOWS-TERMS.txt) · [Third-party notices and LGPLv3 sources](THIRD_PARTY.md) · [Rebuilding](RELINK.md)

Windows x64 · v0.4.1 · [简体中文](README.zh-CN.md)

[![MITNC-1.0 · No Claude](https://img.shields.io/badge/MITNC--1.0-No%20Claude-b52b32.svg)](LICENSE)

Explore how a Godot 4 project refers to assets. Compare those references with actual verbose logs from several playthroughs. Lantern runs locally, without accounts, telemetry, cloud services or mandatory project plugins. [Enhanced tracing](docs/enhanced.md) adds optional Godot cache sampling and paired log + TSV import. It has no asset deletion commands.

![Beacon resource browser](docs/resources.png)

## Run from source

This checkout contains source code. Follow [Build from a checkout](#build-from-a-checkout) to run it locally. The steps below also apply to your own portable build. The optional Slay the Spire 2 adapter targets Windows v0.113.0 and builds locally with the .NET 9 SDK and the libraries in your own game copy. Enable LanternProbe once in the separate test profile and restart the rehearsal.

## Quick start

1. Extract the entire portable archive to a writable folder. Run Godot-Lantern.exe. Keep _internal next to it. Click English in the left rail.
2. Click **Open Beacon sample** to scan the included example. You can also drop a folder, project.godot or standalone .pck, or use Open. Scans save a snapshot without launching Godot.
3. Overview and HTML reports show a dash until you have a run selected. The percentage counts files observed in the selected runs. Filter Resources, double-click a file for evidence, or use the context menu to explore dependencies and sources. Expand the tree for indirect links. Inspect missing targets and cycles. Compare any two snapshots after rescanning.
4. Rescan after editing assets. Click **Play & analyze** on a trusted project. If a scanned asset changed, Lantern stops before launch and asks you to rescan. Select a matching Godot editor if prompted. If it moved, use Browse in Settings, save the new path and try again. Confirm to stage a temporary copy, register the probe and import its assets automatically. After closing the game, review newly observed paths and remaining candidates. Under Runtime, choose sessions to merge or import saved logs.
5. Export a standalone HTML report, CSV inventory or JSON data set. Export outside the project. Review names and paths before sharing. See [technical validation](docs/feasibility.md) and [example expectations](examples/expected.json).

## Release packages

Open standalone Godot 4 PCK v2/v3 files to inspect entries, remaps, UIDs, duplicate groups and dependencies in place. Use a trusted game copy for runtime tests. Choose the matching EXE beside the pack and confirm, or import an existing verbose log. The game may write saves, sync or access the network. Embedded EXEs, encrypted directories and sparse packs are unsupported. See [package notes](docs/packages.md).

## Build from a checkout

Use a trusted checkout, Windows x64, PowerShell 7 and CPython 3.13. The first step needs network access unless you append --wheelhouse .release-tools/wheels with the exact approved wheels. Development builds leave existing dist output intact. The editable alternative python -m pip install -e ".[dev]" is for separate development environments only.

~~~powershell
py -3.13 -I scripts/locked_env.py --dest .venv
if ($LASTEXITCODE) { throw 'Dependency check failed' }
$env:PYTHONPATH = "$pwd\src"
.\.venv\Scripts\python.exe -m lantern.main
$env:QT_QPA_PLATFORM = 'offscreen'
.\.venv\Scripts\python.exe -I -m pytest -q
if ($LASTEXITCODE) { throw 'Tests failed' }
pwsh -NoProfile -File scripts/build.ps1 -SkipInstall
~~~

### Release and independent verification

Use a reviewed clean Git commit. Put Inno Setup 7.1.1 x64 under .release-tools/Inno and the matching Qt-6.12.1-source-archives.zip under .release-tools as described in [PACKAGING.md](PACKAGING.md). For offline builds append --wheelhouse .release-tools/wheels to the release command. To verify another download set $dir to that complete release directory and use a trusted copy of the verifier.

~~~powershell
$reviewed = Read-Host 'Full reviewed Git SHA'
py -3.13 -I -S -X utf8 scripts/package_release.py --reviewed $reviewed
if ($LASTEXITCODE) { throw 'Release build failed' }
$dir = (Get-ChildItem releases -Directory | Sort-Object Name -Descending | Select-Object -First 1).FullName
pwsh -NoProfile -File scripts/verify_release.ps1 -Directory $dir
if ($LASTEXITCODE) { throw 'Verification failed' }
Get-FileHash -LiteralPath "$dir\SHA256SUMS.txt" -Algorithm SHA256
~~~

Same-source hashes detect corruption. Obtain a trusted independent checksum for the list and pass it to the verifier with -ExpectedListHash.

### Review a lock update

Prepare only proposed wheels from PyPI in .release-tools/wheels in a separate review environment, as described in [dependencies](docs/dependencies.md). Check sources, licenses and the complete diff before accepting a candidate.

~~~powershell
py -3.13 -I scripts/review_wheels.py .release-tools/wheels | Set-Content -Encoding ascii build/candidate.lock
if ($LASTEXITCODE) { throw 'Wheel review failed' }
git diff --no-index requirements/windows-py313.lock build/candidate.lock
~~~

Update the lock separately after approval. Validate again in a new environment. See [maintenance](docs/maintenance.md), [security](SECURITY.md) and [contributing](CONTRIBUTING.md).

## Evidence and privacy

A static link is a candidate found by a text heuristic. Dynamic means a completion or resident object was observed without a matching static link. Review means no such evidence was found. Opaque files, missing UID data, calculated paths and malformed text can limit analysis. Check standalone scripts, calculated paths and untested branches before changing assets. Duplicate savings are theoretical. Size excludes UID/import metadata and separates imported cache from source files. Exported size is unknown.

Capture tested with Godot 4.7 and a custom 4.5.1 release on Windows 11. Other 4.x versions can emit different logs. Attempts alone do not count. Failures can also print completion lines. A later successful retry retains its own evidence and the earlier failure. Cache hits, preloads, direct file reads and generated assets can be invisible. Import logs from trusted sources. Verify rendering in the game. Imports show import timestamps. Rescan after editing. Stored observations are matched by relative path and content hash. Records from earlier versions lack fingerprints and stay in history for reference. Imported logs are tied to the selected scan, so use logs from the matching build. Incremental scans can miss edits that preserve metadata and size.

Local settings, absolute roots, snapshots and normalized observations live in data/lantern.db beside the executable, or LANTERN_HOME. Standard captures are temporary. Enhanced captures stay under traces/, with separate user directories under profiles/. Keep this directory private. Executing a project gives its code normal user permissions, including access to files and the network. Godot may update caches and saves. The desktop app hides project and run names in exports by default. Review relative filenames before sharing. Child processes receive a limited set of environment variables. Only launch trusted programs. On Windows, use the game executable directly, as remaining helper processes are stopped after a short shutdown grace period.

[Validation](docs/validation.md) · [Licenses](THIRD_PARTY.md) · [Contributing](CONTRIBUTING.md) · [Changes](CHANGELOG.md)

## License

We chose [MITNC-1.0](LICENSE) to withhold permission for Anthropic to use Lantern for model training, evaluation, or other purposes covered by Section 2. Independent developers can choose their own tools for their own projects. If you redistribute Lantern, keep the license and its exclusions intact.

## Sponsorship

Reserved for a future funding link.
