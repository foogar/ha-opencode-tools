# ha-opencode-tools

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Home Assistant: 2026.8+](https://img.shields.io/badge/Home%20Assistant-2026.8+-blue.svg)](https://www.home-assistant.io/)
[![Node: >=18](https://img.shields.io/badge/Node-%3E%3D18-green.svg)](https://nodejs.org/)
[![Python: 3.11+](https://img.shields.io/badge/Python-3.11+-blue.svg)](https://www.python.org/)

Read-only Home Assistant tools for AI coding agents, shipped as a native `llm.py` integration. Provides two production tools, one parked tool, and a standalone Matter node diagnostics script.

> **Written with AI assistance.** The code in this repository was authored with OpenCode, an AI coding agent, and is disclosed as such. Disclosure is deliberate — you should know before you run it, not afterwards.

---

## Table of Contents

- [Quick Start](#quick-start)
- [Tools Overview](#tools-overview)
- [Installation](#installation)
  - [Native Home Assistant Integration](#native-home-assistant-integration)
  - [Standalone CLI](#standalone-cli)
- [Usage](#usage)
  - [Native Tools (via MCP)](#native-tools-via-mcp)
  - [CLI Tool](#cli-tool)
  - [Matter Node Diagnostics](#matter-node-diagnostics)
- [Architecture & Design Decisions](#architecture--design-decisions)
  - [Why Validate Against `hass.states`, Not the Registry](#why-validate-against-hassstates-not-the-registry)
  - [Exclusion List](#exclusion-list)
  - [Safety Philosophy](#safety-philosophy)
- [Delivery Status](#delivery-status)
- [Why `rename_entity` Is Not Shipped](#why-rename_entity-is-not-shipped)
- [Project Structure](#project-structure)
- [Testing](#testing)
- [Contributing](#contributing)
- [License](#license)
- [Acknowledgements](#acknowledgements)

---

## Quick Start

**Native Integration (recommended for HA users):**

```bash
# 1. Copy the integration
cp -r native/ha_dev_tools/ /path/to/your/ha/config/custom_components/

# 2. Add to configuration.yaml
echo 'ha_dev_tools:' >> /path/to/your/ha/config/configuration.yaml

# 3. Restart Home Assistant Core (required — reload does NOT work)
ha core restart

# 4. Verify: tools appear on /api/mcp/assist for your AI agent
```

> ⚠️ **A Core restart is mandatory.** Adding a new integration does not load on `reload_all` or `reload_core_config` — both succeed and neither loads it. This is the single most common reason a correctly installed tool appears to be missing.

> ⚠️ **A new agent session is needed to see the tools.** After the Core restart, any AI agent connected to the native MCP endpoint (`/api/mcp/assist`) must start a fresh session to pick up the newly registered tools.

> ⚠️ **The tools will not appear on every MCP surface, and that is not a misconfiguration.** A native `llm.py` provider is served through Home Assistant's *native* MCP endpoint (`/api/mcp/assist`). An add-on's own MCP server keeps a separate tool registry and cannot reach it. Seeing the tool on one surface and not another is expected.

**Standalone CLI (requires Node.js ≥18):**

```bash
# Find which config files reference an entity
node scripts/find-entity-references.mjs lock.front_door
```

The CLI scans `/homeassistant` by default. On a machine without that path, pass `--config-dir /path/to/config`.

**Matter Diagnostics (standalone, no HA required):**

```bash
# Query all Matter nodes for reboot count, uptime, firmware, etc.
python3 scripts/matter_attrs.py
```

---

## Tools Overview

| Tool | Type | Status | Description |
|------|------|--------|-------------|
| `ha_dev_tools__find_entity_references` | Native (MCP) | ✅ Shipped | Given entity IDs, reports which configuration files name them (with line numbers). Use before rename/delete. |
| `ha_dev_tools__find_dangling_references` | Native (MCP) | ✅ Shipped | Reports configuration pointing at entity IDs that don't exist: triggers that never fire, unavailable cards, typos. |
| `ha_dev_tools__rename_entity` | Not delivered | 🚫 Parked | Complete logic, tested, but no safe delivery route to tool catalog yet. |
| `find-entity-references.mjs` | CLI (Node.js) | ✅ Shipped | Standalone equivalent of `find_entity_references`. Zero install, runs anywhere with Node ≥18. |
| `matter_attrs.py` | CLI (Python) | ✅ Shipped | Standalone Matter node diagnostics: reboot count, uptime, boot reason, firmware via matter-server WebSocket. |

> **Key distinction:** `find_entity_references` and `find_dangling_references` answer *disjoint* questions. A rename leaves working references behind; a typo leaves a reference with nothing behind it. Neither substitutes for the other.

---

## Installation

### Native Home Assistant Integration

**Requirements:**
- Home Assistant Core 2026.8 or newer (native `llm.py` platform)
- No additional dependencies — `requirements: []` in manifest, stdlib only
- No HACS involved

**Steps:**

1. **Copy the integration** into your HA config directory:
   ```bash
   cp -r native/ha_dev_tools/ /config/custom_components/
   ```

2. **Enable in `configuration.yaml`:**
   ```yaml
   ha_dev_tools:
   ```

3. **Restart Home Assistant Core** (mandatory):
   ```bash
   # A config reload will NOT load a newly added integration
   # homeassistant.reload_all and reload_core_config both succeed but don't pick it up
   ha core restart
   ```

4. **Verify installation:**
   - `ha_dev_tools` appears in `get_config` → `components`
   - Tools appear in your agent's session tool catalog (on `/api/mcp/assist`)
   - Calling either tool gives the same answer as the standalone CLI

### Standalone CLI

No installation required. Requires Node.js ≥18.

```bash
# From the repo root
node scripts/find-entity-references.mjs <entity_id> [entity_id...]
```

The CLI defaults to scanning `/homeassistant`. On a machine without that path, use `--config-dir /path/to/config`.

---

## Usage

### Native Tools (via MCP)

Once installed and Home Assistant is restarted, the tools are available on the native MCP endpoint (`/api/mcp/assist`). Any MCP client bridging this endpoint can invoke them.

**`ha_dev_tools__find_entity_references`**
```json
{
  "entity_ids": ["light.living_room", "switch.kitchen"]
}
```
Returns: configuration files referencing each entity, with line numbers.

**`ha_dev_tools__find_dangling_references`**
```json
{}
```
Returns: configuration entries (triggers, cards, etc.) pointing to non-existent entity IDs.

> **Note on exposure gating:** The native LLM platform uses `LLM_API_ASSIST` and `async_should_expose` for tools that act on entities. A tool whose input is a file path does not touch entities, and it is served on the Assist endpoint without issue.

### CLI Tool

```bash
# Single entity
node scripts/find-entity-references.mjs lock.front_door

# Multiple entities
node scripts/find-entity-references.mjs light.living_room switch.kitchen sensor.temp

# Output is text by default; use --format for JSON
node scripts/find-entity-references.mjs lock.front_door --format json

# Custom config directory (default: /homeassistant)
node scripts/find-entity-references.mjs --config-dir /path/to/config lock.front_door

# Help
node scripts/find-entity-references.mjs --help
```

### Matter Node Diagnostics

Standalone script — no Home Assistant required. Connects to matter-server WebSocket (`core-matter-server:5580/ws` by default).

```bash
# Query all nodes the server knows
python3 scripts/matter_attrs.py

# Query specific node IDs
python3 scripts/matter_attrs.py 13 14

# Query arbitrary attribute paths
python3 scripts/matter_attrs.py -p 0/51/2 14

# JSON output
python3 scripts/matter_attrs.py --json 13

# Custom host/port (or set MATTER_WS_HOST / MATTER_WS_PORT env vars)
python3 scripts/matter_attrs.py --host 192.168.1.10 13
```

**Default attribute paths:**

| Path | Attribute | Meaning |
|------|-----------|---------|
| `0/51/1` | RebootCount | Best-effort reset count since factory reset |
| `0/51/2` | UpTime | Seconds since boot |
| `0/51/3` | TotalOperationalHours | Operational hours since factory reset |
| `0/51/4` | BootReason | 1=power-on, 2=brownout, 3=software watchdog, 4=software update, 5=software reset, 6=hardware watchdog |
| `0/40/10` | SoftwareVersionString | Firmware version |
| `0/40/3` | ProductName | Basic Information cluster 0x28 |

**Example output:**
```
now 2026-01-01 12:00:00Z
node  14  Example Lamp       fw 1.0.0    reboots 5     uptime 7h26m    booted 2026-01-01 04:34:00Z  reason power-on     op_hours 12
```

**Important caveats:**
- A sleeping node can take up to `--timeout` seconds to answer, so querying every node may be slow; pass specific node ids for a faster check.
- `read_attribute` polls the device. If a read fails or times out, the cached subscription value from `start_listening` is used when available and marked `cached` in the text output (and in `cached_paths` in JSON). A failed read with no cached value shows `timeout` or `ERR`.
- Boot timestamps are derived from uptime and are approximate within the device's reporting interval.

See `--help` for all options.

---

## Architecture & Design Decisions

### Why Validate Against `hass.states`, Not the Registry

**This is the most critical design decision — read twice.**

An entity declared in `configuration.yaml` under a platform with no `unique_id` (e.g., an MQTT sensor) exists in the **state machine** but is in **no registry at all**. The entity registry is not a list of what exists; it is a list of what has been *registered* — and those are different sets.

A tool that checks the registry reports working entities as missing. Acting on that report **deletes working configuration** — an automation and a dashboard card that were both fine a minute earlier. A `grep` for a broken entity and a registry lookup can agree perfectly and both be wrong, because they answer an easier question than the one you asked.

This is not hypothetical: it happened during development. The entity involved is now a regression fixture in `native/tests/test_references.py`. If that test ever fails, the tool is dangerous rather than merely wrong.

**General rule:** Before you trust an absence, confirm the source was capable of showing you the thing. "Not found" from a partial index means "not in the index." Nothing in the output tells you which one you got.

### Exclusion List

The scanners deliberately exclude:
- `secrets.yaml`
- `.storage/`
- `.cloud/`
- `deps/`
- `tts/`
- `node_modules/`
- `custom_components/`

This is a **deliberate design property**, not an oversight to fix. An agent grepping a config directory while investigating is a different act from a tool that scans one on every run for anyone who installs it, and the tool is held to the stricter standard.

Additional safeguards:
- Service names (`light.turn_on`) share the `domain.object` shape with entity IDs → service calls are excluded explicitly
- Matches whole entity IDs, not fragments
- Caps own output
- Needs no credentials, never calls Home Assistant

### Safety Philosophy

- **Absence of data is always reported as a result, never as safety** — a failed scan says `scanned: false` rather than returning an empty list that reads like a clean bill of health
- **Read-only by default** — a tool that mutates must be preview-first, require exact confirmation, and verify the result Home Assistant returned
- **Filesystem access is injected** so logic is testable without a real configuration directory
- **Never read secrets or HA internals**, even for a match count
- **Test fixtures use invented entity IDs** — a real one leaks the install it came from

---

## Delivery Status

| Tool | Status | Notes |
|------|--------|-------|
| `find_entity_references` | ✅ **Shipped** | Installs with the integration; served on `/api/mcp/assist`. CLI is standalone equivalent. |
| `find_dangling_references` | ✅ **Shipped** | Second tool under `ha_dev_tools`. Pure logic in `references.py`, covered by same test suites + contract checks. |
| `rename_entity` | 🟡 **Parked** | Logic complete, reviewed, tested. No delivery route reached a tool catalog. See [below](#why-rename_entity-is-not-shipped). |
| Device duplicate detection | 🔴 **Abandoned** | Measurement showed true-positive rate worse than false-positive traps on well-kept installs. Registry *anomalies* (null manufacturer/model, missing area, phantom vendor entries) are the better target. |

---

## Why `rename_entity` Is Not Shipped

Three delivery routes were explored. Two fail on blockers; the third was declined on risk grounds. **None is a defect in the logic.**

| Route | Status | Blocker |
|-------|--------|---------|
| **Patch built-in MCP server** | ❌ Failed | Requires editing `index.js` inside a published image → shadowing that file forever. Upstream adds tools constantly; change lands in `TOOLS` array and dispatch switch — exactly where conflicts occur. |
| **External local MCP server** (`external_mcp_config`) | ❌ **Blocked by upstream bug** | Add-on's `init-opencode` runs `chmod 700 /data/.config/opencode` on *every* start. Local MCP server runs as uid 61000 and must exec under `/data/.config/opencode/bin/`. Child cannot traverse 0700 parent → spawn fails with `EACCES` even though config validation passes. Loosening to 0711 works but mode resets on restart → recurring papercut. |
| **Startup hook running root HTTP server** | 🚫 **Declined** | Not a blocker — a judgement call. Running an unauthenticated listener as root on every start is a large blast radius for a convenience tool. Declined rather than attempted. |

> **Route 2 is worth reporting upstream:** Any Home Assistant install with 0700 `/data/.config/opencode` cannot use the documented `type: "local"` external MCP path at all. The tool is blocked on someone else's bug — the piece most likely to change.

---

## Project Structure

```
ha-opencode-tools/
├── native/                          # Home Assistant native integration
│   ├── ha_dev_tools/
│   │   ├── __init__.py              # TYPE_CHECKING import only
│   │   ├── const.py                 # DOMAIN constant
│   │   ├── llm.py                   # Thin HA layer: async_get_tools, tool classes
│   │   ├── manifest.json            # Integration manifest (no requirements)
│   │   ├── references.py            # Dangling-reference scanner (stdlib only)
│   │   └── scanner.py               # Reference scanner (stdlib only) — source of truth
│   ├── run-tests.sh                 # 80 unittest tests, no HA needed
│   └── tests/
│       ├── test_scanner.py          # Scanner logic tests
│       ├── test_references.py       # References logic + regression fixtures
│       └── test_integration_contract.py  # Static AST checks for llm.py
├── lib/                             # JavaScript originals (verified against Python)
│   ├── entity-references.js         # Scanner logic (JS)
│   └── entity-rename.js             # Plan/apply logic for guarded entity-registry rename
├── scripts/
│   ├── find-entity-references.mjs   # CLI over the scanner (Node.js)
│   └── matter_attrs.py              # Standalone Matter node diagnostics (stdlib only)
├── test/                            # Vitest coverage for JavaScript
│   ├── entity-references.test.js
│   ├── entity-rename.test.js
│   └── find-entity-references-cli.test.js
├── .github/                         # GitHub workflows
├── CONTRIBUTING.md                  # Contributing guidelines
├── LICENSE                          # MIT
├── package.json                     # Node.js project config (vitest only)
└── README.md                        # This file
```

---

## Testing

| Suite | Command | Count | Coverage |
|-------|---------|-------|----------|
| **JavaScript (Vitest)** | `npm test` | 28 tests | `lib/`, `scripts/find-entity-references.mjs` |
| **Python (unittest)** | `./native/run-tests.sh` | 80 tests | `native/ha_dev_tools/scanner.py`, `references.py` |
| **Integration Contract** | (static) | — | AST checks for `llm.py` (cannot import without `homeassistant` package) |

```bash
# Run all tests
npm test
./native/run-tests.sh
```

**Why static checks for `llm.py`?** It cannot be imported without the `homeassistant` package installed. The contract test (`test_integration_contract.py`) catches signature bugs (e.g., `async_setup`) that would stop the integration loading at all — a failure mode with no runtime error to debug.

---

## Contributing

See **[CONTRIBUTING.md](CONTRIBUTING.md)** for design principles, development workflow, and code style guidelines.

---

## License

MIT — see [`LICENSE`](LICENSE).

You may copy `references.py` or `scanner.py` into your own project if that is easier than installing the integration; attribution in a comment is all that is required.

---

## Acknowledgements

- Built with [OpenCode](https://opencode.ai/) — an AI coding agent.
- **Consumed via [magnusoverli/opencode](https://github.com/magnusoverli/opencode) Home Assistant add-on** — bridges OpenCode to HA's native MCP endpoint (`/api/mcp/assist`). Any MCP client can use these tools; this add-on is the recommended path for HA users.
- Home Assistant's native `llm.py` platform for tool delivery.
- `matter-server` WebSocket API for Matter diagnostics.
