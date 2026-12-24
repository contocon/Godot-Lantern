# Changes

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
