# Contributing to ha-opencode-tools

Thank you for considering a contribution. This document outlines the design principles that guide this project and the practical workflow for contributors.

---

## Design Principles

These principles are not optional — they are the guardrails that keep the tools safe and trustworthy.

### 1. Read-Only by Default
A tool that mutates Home Assistant state must:
- Be **preview-first** (show what would change before applying)
- Require an **exact confirmation** (not a generic "yes")
- **Verify the result** Home Assistant returned after the mutation

### 2. Inject Filesystem Access
All filesystem access must be injected (passed as a parameter or interface) so the core logic is testable without a real Home Assistant configuration directory. This enables the 80+ unittest suite to run without HA installed.

### 3. Never Read Secrets or Internals
Scanners must never read:
- `secrets.yaml`
- `.storage/`
- `.cloud/`
- Home Assistant internal databases or APIs
- Any credential material

Even for a "harmless" match count — the tool has no business knowing what secrets exist.

### 4. Test Fixtures Use Invented Entity IDs
- **Never use real entity IDs** from a live installation in test fixtures.
- A real entity ID leaks the install it came from (privacy).
- A fixture that reads like someone's actual house (`light.bedroom_lamp`) invites a future maintainer to treat it as real configuration.
- Use obviously synthetic IDs: `light.test_fixture_1`, `sensor.invented_temperature`, `switch.fake_001`.

### 5. Failure to Scan = Explicit Result, Never Empty Success
- A scan that cannot complete **must** return `scanned: false` (or equivalent).
- **Never** return an empty list for a scan that did not run — an empty list reads like "clean bill of health" and will be trusted when it should not be.
- This applies to: permission errors, missing directories, I/O failures, timeouts.

---

## Development Workflow

### 1. Source Lives in Version Control
**Do not edit directly in `custom_components/`.**

A Home Assistant config directory is usually not a git repository. An integration written directly there has:
- No history
- No code review
- No diff

Keep the source in this repository. When you want to test in a live HA instance:
```bash
cp -r native/ha_dev_tools/ /path/to/ha/config/custom_components/
# Diff to confirm no drift
diff -r native/ha_dev_tools/ /path/to/ha/config/custom_components/ha_dev_tools/
```

### 2. Run Both Test Suites Before Committing
```bash
# JavaScript tests (lib/, scripts/)
npm test

# Python tests (native/ha_dev_tools/scanner.py, references.py)
./native/run-tests.sh
```

The integration contract test (`native/tests/test_integration_contract.py`) runs as part of the Python suite — it performs static AST checks on `llm.py` since it cannot be imported without the `homeassistant` package.

### 3. Adding a New Tool
1. Implement pure logic in `native/ha_dev_tools/` (stdlib only, injected FS).
2. Add unit tests in `native/tests/` (unittest).
3. Expose via `llm.py` with a tool class.
4. Update the delivery status table in README.md.
5. If the tool mutates state, it **must** follow Principle #1 (preview → confirm → verify).

### 4. Modifying Scanner Logic
- The Python `scanner.py` and `references.py` are the **source of truth**.
- The JavaScript `lib/entity-references.js` is the verified original — keep them in sync.
- Run both test suites; they share fixtures via the CLI test.

### 5. Commit Messages
Use conventional commits where practical:
```
feat: add support for script.yaml in reference scanner
fix: handle YAML anchors in dangling reference check
test: add regression fixture for MQTT sensor without unique_id
docs: update Matter diagnostics attribute table
```

---

## Code Style

| Language | Style |
|----------|-------|
| Python | `black` compatible, type hints where useful, stdlib only in `ha_dev_tools/` |
| JavaScript | ESM (`type: "module"`), `vitest` for tests, no external deps in `lib/` |
| Shell | `set -euo pipefail`, POSIX-compatible where possible |

---

## Reporting Issues

- **Bugs:** Include HA version, tool invoked, input given, expected vs actual output.
- **Design questions:** Open a Discussion — the principles above are the framework for evaluation.
- **Security:** If you find a way the tools could read secrets or mutate state unexpectedly, open a GitHub issue or contact the maintainer via GitHub (see `manifest.json` codeowners).

---

## License

By contributing, you agree that your contributions will be licensed under the MIT License (see `LICENSE`).