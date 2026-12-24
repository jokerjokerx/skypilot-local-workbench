# Contributing / 参与贡献（待主项目许可确定后启用）

SkyPilot is a personal, selected-input workbench: help people finish a small real workflow, keep original files intact, and make every potential data handoff visible. This is not an autonomous cross-application controller.

Before accepting patches, the owner must confirm the project-wide license and contribution terms. Do not assume a third-party dependency's MIT license grants permission to distribute the entire project. Preserve all upstream notices (THIRD-PARTY.md).

## Report and discuss first

Use issue templates with **fictional** minimal reproduction. List the exact version and environment, distinguish a real app defect from missing system capability, and explain what should happen after cancel/clear/Stop. For new features, include a daily work scenario, bounded data flow and an observable acceptance criterion. No real customer documents, secrets, account identifiers, private paths or raw diagnostic logs in an issue.

## Local checks

From a fresh extracted candidate source tree:

1. Verify `sha256sum -c SHA256SUMS.txt` without rewriting the manifest. New authored changes require a newly reviewed pin. Keep source checkout byte-stable (.gitattributes) and executable launcher modes.
2. Use the pinned toolchain and offline dependency instructions in [docs/CORE-WORKFLOWS.zh-CN.md](docs/CORE-WORKFLOWS.zh-CN.md#从源码构建) and [docs/RELEASE-ENGINEERING.zh-CN.md](docs/RELEASE-ENGINEERING.zh-CN.md).
3. Run independent Node helper and Python packager tests with synthetic data; see tests/README.md in the source ZIP (developer-only). A test that never launches the actual GUI cannot certify a real desktop session.
4. For any modified web panel, test a real local browser with normal and small viewport, keyboard/focus, cancel and stale-confirm behavior. Block other origins; no provider calls in synthetic acceptance. Assert saved file bytes if testing an export. Report direct results rather than screenshots alone.
5. Build the exact release pair in a separate directory with reviewed source and web manifest pins, then re-extract and verify it. Keep binary/runtime verification separate from source-only verification.

Scope fixes to the reported problem. Do not add automatic model execution, OS/shell control, background capture, account credential handling, or unreviewed data submission as a convenience shortcut. Keep original input unchanged and be explicit about unavailable features.

## Pull request evidence (when contribution is enabled)

- Bug/feature and changed files
- Minimal synthetic test(s), pass count and scope
- Actual browser / runtime / OS and not-tested list
- Data/export/support boundaries and changes to docs
- Dependencies, provenance and retained notices
- Confirm no build caches, logs, private records or secrets in source package

Do not submit a binary build as source. Update CHANGELOG for a reviewed functional change, and keep private candidate numbers distinct from publicly released tags.
