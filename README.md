# Godot Lantern · 提灯

Windows x64 · [简体中文](README.zh-CN.md)

## [Download v0.5.0 Beta](https://github.com/contocon/Godot-Lantern/releases/tag/v0.5.0-beta-mitnc)

Choose one file under **Assets**. Both builds include Python and require Windows 10/11 x64 with the Visual C++ v14 x64 runtime. Static scans of projects and standalone PCK v2/v3 files work without Godot.

| Build | Download | How to start |
| --- | --- | --- |
| Installer | `Godot-Lantern-0.5.0-beta-mitnc-Setup.exe` | Choose an empty folder you can write to. |
| Portable | `Godot-Lantern-0.5.0-beta-mitnc-Portable.zip` | Extract the entire archive to a new writable folder. Keep `_internal` and the other subfolders. |

These builds are unsigned. Check the release source and use PowerShell `Get-FileHash -Algorithm SHA256 -LiteralPath filename` to compare the download with its entry in `SHA256SUMS.txt` on the same release. Do not run a file if the hashes differ.

**First launch**　Open `Godot-Lantern.exe`. Read the [Windows additional conditions](packaging/windows/WINDOWS-TERMS.txt) and check the agreement box, then click **Agree and continue**. Both builds remember acceptance for the same Windows user and terms. If it cannot be saved, it applies only to the current session. [Third-party notices and LGPLv3 sources](THIRD_PARTY.md) · [Rebuilding](RELINK.md)

**Upgrading**　Close Lantern and back up `data`. Select the existing installation for setup. When upgrading from 0.4.2, setup checks the old game-specific probe files and removes verified originals after installation. If setup asks for an empty folder, keep your old installation and choose a new directory. Always extract the portable ZIP to a new directory. Copy your backed-up `data` there if needed. Rescan the project and replay any scenes marked for retesting.

**Uninstalling**　Run `unins000.exe` in the installation folder. This keeps `data`. If only `data` with a valid `lantern.db` remains, select that folder again to reinstall. If other files remain, leave them in place and install into an empty folder.

**If the database cannot open**, back up the whole data folder. Choose a separate empty folder in the startup dialog to continue. The default is data-recovery beside data. Original records stay in place. Select the same recovery folder next time or set LANTERN_HOME to it before launching.

[![MITNC-1.0 · No Claude](https://img.shields.io/badge/MITNC--1.0-No%20Claude-b52b32.svg)](LICENSE)

Explore how a Godot 4 project refers to assets. Compare those references with actual verbose logs from several playthroughs. Lantern runs locally, without accounts, telemetry, cloud services or mandatory project plugins. [Enhanced tracing](docs/enhanced.md) adds optional Godot cache sampling and paired log + TSV import. It has no asset deletion commands.

![Beacon resource browser](docs/resources.png)

## Run from source

For a local build, use the matching source tree and follow [Build from a checkout](#build-from-a-checkout).

## Quick start

1. Open Lantern. Click **English** in the left sidebar to switch from Chinese.
2. Click **Open Beacon sample** to scan the included example. You can also drop a folder, project.godot or standalone .pck, or use Open. Scans save a snapshot without launching Godot.
3. Overview and HTML reports show a dash until you select a run for this revision. The percentage counts files observed in those runs. Filter Resources, double-click a file for evidence, or use the context menu to explore dependencies and sources. Expand the tree for indirect links. Inspect missing targets and cycles. Compare any two snapshots after rescanning.
4. Rescan after editing assets. Click **Play & analyze** on a trusted project. If a scanned asset changed, Lantern stops before launch and asks you to rescan. Select a matching Godot 4 editor if prompted. The bundled probe targets Godot 4.5 and later. If it moved, use Browse in Settings, save the new path and try again. Confirm to stage a temporary copy, register the probe and import its assets automatically. After closing the game, review newly observed paths and remaining candidates. Under Runtime, choose sessions to merge or import saved logs.
5. Export a standalone HTML report, CSV inventory or JSON data set. Export outside the project. Review names and paths before sharing. See [technical validation](docs/feasibility.md) and [example expectations](examples/expected.json).

## Inspect a game package

Open standalone Godot 4 PCK v2/v3 files to inspect entries, remaps, UIDs, duplicate groups and dependencies in place. Choose **Runtime** to import a verbose log. To run a trusted copy, rescan it and confirm the matching EXE beside the pack. For enhanced capture, add the GDScript probe to your development copy before export. The game may write saves, sync or access the network. PCK v4, packs embedded in EXEs, encrypted directories and sparse packs are unsupported. See [package notes](docs/packages.md).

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

### Recover from a failed development setup

- `Destination already exists`: the locked environment creator intentionally does not overwrite an existing directory, even after a failed attempt. Leave it intact and choose a fresh path. Use that same path for the app, tests and build.
- `Remove pip source/target overrides`: a process-level `PIP_INDEX_URL`, `PIP_EXTRA_INDEX_URL`, `PIP_FIND_LINKS` or another source/target override is set. Check names only with `Get-ChildItem Env:PIP_* | Select-Object -ExpandProperty Name`; do not paste values into an issue. Use a clean PowerShell session without those overrides. If a new session inherits an unwanted override, remove just that variable from the current session (for example, `Remove-Item Env:PIP_INDEX_URL`); leave your machine-wide settings intact. Do not turn off hash checks.
- `Missing or unexpected wheelhouse entry` or `Wheel digest mismatch`: when offline, compare the filenames with [the lock](requirements/windows-py313.lock) and obtain the exact reviewed wheels again in a separate directory.
- `Existing dist/Godot-Lantern was preserved`: build from a fresh trusted checkout if you need a second output. The script does not overwrite the earlier build.

For example, after a failed first environment setup, run from the repository root in PowerShell 7 (choose a different unused name if this one exists):

~~~powershell
py -3.13 -I scripts/locked_env.py --dest .venv-retry
if ($LASTEXITCODE) { throw 'Dependency check failed' }
$env:PYTHONPATH = "$pwd\src"
.\.venv-retry\Scripts\python.exe -m lantern.main
$env:QT_QPA_PLATFORM = 'offscreen'
.\.venv-retry\Scripts\python.exe -I -m pytest -q
if ($LASTEXITCODE) { throw 'Tests failed' }
pwsh -NoProfile -File scripts/build.ps1 -SkipInstall -PythonHome "$pwd\.venv-retry"
~~~

When reporting a reproducible setup problem, include the first error, Windows/Python/Godot versions (as applicable) and whether it occurred during dependency setup, app launch, tests or packaging. Do not attach credentials, raw private logs or the local database.

### Release and independent verification

Use a reviewed clean Git commit. Put Inno Setup 7.1.1 x64 under .release-tools/Inno and the matching Qt-6.12.1-source-archives.zip under .release-tools as described in [PACKAGING.md](PACKAGING.md). For offline builds append --wheelhouse .release-tools/wheels to the release command. For a full download check, put all 10 release assets in an empty folder with their original filenames. Keep the source snapshots generated by GitHub elsewhere. Set `$dir` to the folder and run the verifier from a trusted source checkout.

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

**Potential dynamic reference** identifies a path a script can build from a constant string array. Double-click a file for the script and line. Only runtime evidence contributes to the loaded count.

**Historical load** marks a path observed on an older or unverified revision. Rescan and replay affected scenes after editing code, scenes or assets. Lantern compares the paths and contents of the scanned files, so an unchanged rescan retains matching evidence.

A static link is a candidate found by a text heuristic. Dynamic means a completion or resident object was observed without a matching static link. Review means no such evidence was found. Opaque files, missing UID data, calculated paths and malformed text can limit analysis. Check standalone scripts, calculated paths and untested branches before changing assets. Duplicate savings are theoretical. Size excludes UID/import metadata and separates imported cache from source files. Exported size is unknown.

Capture tested with Godot 4.7 and 4.5.1 on Windows 11. Other 4.x versions can emit different logs. Attempts alone do not count. Failures can also print completion lines. A later successful retry retains its own evidence and the earlier failure. Cache hits, preloads, direct file reads and generated assets can be invisible. Import logs from trusted sources. Verify rendering in the game. Imports show import timestamps. Rescan after editing. Stored observations are matched by relative path and content hash. Records from earlier versions lack fingerprints and stay in history for reference. Imported logs are tied to the selected scan, so use logs from the matching build. Incremental scans can miss edits that preserve metadata and size.

Local settings, absolute roots, snapshots and normalized observations live in data/lantern.db beside the executable, or LANTERN_HOME. Standard captures are temporary. Enhanced captures stay under traces/, with separate user directories under profiles/. Keep this directory private. Executing a project gives its code normal user permissions, including access to files and the network. Godot may update caches and saves. The desktop app hides project and run names in exports by default. Review relative filenames before sharing. Child processes receive a limited set of environment variables. Only launch trusted programs. On Windows, use the game executable directly, as remaining helper processes are stopped after a short shutdown grace period.

[Validation](docs/validation.md) · [Licenses](THIRD_PARTY.md) · [Contributing](CONTRIBUTING.md) · [Changes](CHANGELOG.md)

## License

We chose [MITNC-1.0](LICENSE) to withhold permission for Anthropic to use Lantern for model training, evaluation, or other purposes covered by Section 2. Independent developers can choose their own tools for their own projects. If you redistribute Lantern, keep the license and its exclusions intact.

## Sponsorship

Reserved for a future funding link.
