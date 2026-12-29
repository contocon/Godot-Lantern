# Changes

## [0.5.0 Beta](https://github.com/contocon/Godot-Lantern/releases/tag/v0.5.0-beta-mitnc) · 2026-12-29

- Runtime results now follow the scanned project revision. Edit a script or scene, then rescan to see earlier loads in history. Unchanged rescans retain matching evidence.
- Double-click a potential dynamic reference to see the GDScript file and line. Simple constant arrays can suggest candidate paths. Only observed loads contribute to the runtime count.
- Automatic tracing on Godot 4.5 captures supported short-lived synchronous loads and the active scene in the play copy. Standalone PCK files support log import and explicit launch. The game-specific launcher, build steps and save handling have been removed.
- Back up data before upgrading. Setup retires the previous version's unmodified, bundled game-specific probe files. If setup asks for a new folder, keep the old installation and use an empty directory.

## [0.4.2 Beta](https://github.com/contocon/Godot-Lantern/releases/tag/v0.4.2-beta-mitnc) · 2026-12-27

- Windows setup and portable builds now ask for explicit agreement to the Windows additional conditions on first launch. Acceptance is shared across builds for the same local user and terms. If it cannot be saved, it applies to that session only.
- This release includes the six fixes reviewed in the local candidate below. Automatic rehearsal checks the staged assets before launch. Relative GDScript paths, Windows project history, storage recovery, reinstalling with retained data, and HTML run summaries have been corrected.
- Back up `data` and rescan after upgrading. If assets changed between a previous scan and rehearsal, replay the affected scenes and select the new runs for your report. Older observations remain in history.
- Refreshed the Windows build to CPython 3.13.17 and updated the runtime notices. Icon generation now uses Qt directly, removing the Pillow build dependency.
- Both unsigned Windows builds include Python. The [download guide](README.md) lists the package names and checksum steps. Static analysis supports Godot 4 projects and standalone PCK v2/v3.

## 0.4.1 Beta · Local maintenance candidate · 2026-12-27

Codex fixed six issues from the Windows review. Rehearsal checks the scanned assets before launch and requests a rescan on content changes. Relative GDScript load and preload paths follow their respective roots. Windows case variants share history for the same existing project. A startup dialog offers separate storage when the database is unavailable. Setup recognizes a retained data folder. HTML distinguishes missing or unselected sessions from zero observed loads.

## 0.4.1 Beta · MITNC edition · 2026-12-25

Lantern and Beacon use [MITNC-1.0](LICENSE). The application code is unchanged from 0.4.1.

## 0.4.1 · 2026-12-25

Codex restricted child environments and added Windows process-tree cleanup, test-save rollback, revision-aware history, retry handling, anonymous desktop exports, scan budgets, responsive filtering and checks for files changing during scans. Rehearse trusted projects only. Rescan before testing a changed build. Earlier sessions remain stored locally.

## 0.4.0 · 2026-12-24

Codex implemented Play & analyze, automatic temporary copy setup, isolated Godot import, optional bundled Windows adapter, first-time confirmations, a review shortcut and an HTML shortlist. [Workflow and compatibility](docs/enhanced.md).

## 0.3.0 · 2026-12-24

Codex added [opt-in runtime cache sampling](docs/enhanced.md), isolated profile directories for enhanced launches, paired imports, first-hit frames, coverage and query timings in reports. Includes GDScript and .NET adapter sources. Sequential retries retain both failures and successful completions. FMOD bank requests and atlas summaries are counted separately.

## 0.2.0 · 2026-12-24

Codex added standalone PCK analysis, a same-name game launch prompt, remap and UID resolution, package snapshots, runtime evidence filters and report fields. Tested a 17,357-entry release and two actual sessions. See [package validation and limits](docs/packages.md).

## 0.1.0 · 2026-12-24

Codex implemented the local scanner and SQLite history, two-way reference explorer, verbose log capture and merging, comparisons, reports, Beacon and a Windows build. Runtime evidence helps find files loaded through computed paths. Independent UI testing covered filtering and comparisons and led to fixes for selection persistence, scaling and relative paths. A failed Godot load can emit a completion line, so the parser removes paths with observed errors. Parallel reads reduced the 10,001-file benchmark time. See [validation](docs/validation.md) for measurements and remaining compatibility work.
