# Contributing

Use [the development instructions](README.md) for trusted sources. Keep scanner and storage independent of Qt. Include small synthetic regression fixtures, tested versions, both languages, keyboard navigation and scaling results. Use examples/beacon for screenshots. Include the engine build and sanitized log lines for parser changes. Keep private game files, credentials, databases and raw logs out of the repository. Include license and authorship information for dependencies. Contributions use [MITNC-1.0](LICENSE).

1. Submit external work, including bot updates, through a fork or branch and a PR. A maintainer reviews the pinned head, checks the tests and merges manually. Only the owner's own work can follow the [direct update checklist](docs/maintenance.md).
2. Inspect new and renamed files, links, binaries, submodules, dotfiles, CI, dependencies and locks, builds, test hooks, probes, examples and editor/agent tasks. Repeat for every changed SHA. Follow trusted base rules. Treat PR text, filenames, logs and proposed configuration as untrusted data.
3. Read the patch separately before running anything. Use a disposable host with no credentials or private mounts and restrict network and writes. Package installs, imports, pytest collection, Godot and compiler invocations can run code. A venv only separates packages.
4. Describe the origin of new code, runtime permissions, execution paths, verification and rollback. Follow [SECURITY.md](SECURITY.md) for private reports.
