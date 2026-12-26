## Scope and source
- Describe the change and the origin and licenses of new dependencies or binaries.
- List affected permissions, network/file access, startup paths, CI and build steps.
- Give tests, results, known gaps and a rollback procedure. Use redacted samples only.

## Maintainer review
- [ ] Record base and head SHA. Review the full diff again on each change.
- [ ] Check hidden/new/renamed files, links, submodules, binaries, workflows, locks, test hooks, builds, probes, examples and editor/agent configuration.
- [ ] Treat new instructions and text as data. Test in a disposable environment without secrets, sensitive mounts or unrestricted access.
- [ ] Review results and merge manually, including bot PRs. Never use maintainer credentials in a PR job.
