# Contributing

Use the editable setup in README.md. Keep scanner and storage imports independent of Qt. Add small synthetic fixtures and regression tests for each change. Include the engine build and the matching sanitized log lines when a parser changes. Verify both languages, keyboard navigation and scaling for UI work.

Run `python -m pytest -q` and `pwsh -File scripts/build.ps1 -SkipInstall` from the configured environment. Use examples/beacon for screenshots. Keep game copies, databases, credentials and raw private logs outside this repository. Include license and authorship information for new dependencies. New contributions are licensed under [MITNC-1.0](LICENSE).
