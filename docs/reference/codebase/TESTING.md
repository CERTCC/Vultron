---
stakeholder_type: [project-contributor]
---

# Testing Patterns

## Core Sections (Required)

### 1) Test Stack and Commands

- **Primary test framework**: pytest >=9.1.1,<9.2, with pytest-timeout and pytest-xdist
- **Assertion/mocking tools**: pytest built-in assertions; `unittest.mock` (standard library) and `monkeypatch`; no dedicated mocking library
- **Type checking in tests**: pyright (`pyrightconfig.json` includes `test`) covers `test/`: changed test files locally through `pyright-changed`, all of `test/` in CI

```bash
# The local gate, in every pipeline phase that has one: the test files
# `targeted-tests` derives from the diff. No local gate runs the whole suite
# (PAD-18-003, PAD-18-008, PAD-18-015) — CI runs both, as parallel parts over
# disjoint slices of test/ (TB-11-002), and GitHub's required `CI gate`
# (.github/workflows/ci-gate.yml) refuses the merge until that run passes.
# Gate form: redirect, read the exit line (never end a gate command with a pipe).
# The log name carries the worktree's directory because parallel sessions share
# /tmp: a fixed name lets one session read, or overwrite, another's run.
logs="/tmp/vultron-$(basename "$(git rev-parse --show-toplevel)")"
git fetch -q origin main || { echo "fetch failed — stop and report"; exit 1; }; gate=$(PYTHONPATH= uv run targeted-tests --base origin/main --pytest); rc=$?
[ "$rc" -eq 0 ] && { eval "$gate" > "$logs-gate.log" 2>&1; rc=$?; tail -20 "$logs-gate.log"; }; printf '\nexit: %s\n' "$rc"; (exit $rc)
```

```bash
# The two commands below are CI's shape, for reading a failure by hand. Neither
# is a local gate: no gate runs the whole suite (PAD-18-003, PAD-18-008).
# Unit tests only (default — integration excluded)
uv run pytest --tb=short

# Integration tests only
uv run pytest -m integration

# Specific test file, while writing it
uv run pytest test/test_config.py --tb=short
```

### 2) Test Layout

- **Test directory**: `test/` at repo root; mirrors `vultron/` package layout (`test/core/`, `test/wire/`, `test/adapters/`, `test/metadata/`, `test/measure/`, `test/shadow/`, `test/bt/`, `test/fuzzer/`, `test/docker/`)
- **Naming convention**: `test_<module>.py` files; test functions named `test_<behavior>()`.
  Files named `test_*_planned.py` hold strict-`xfail` tests for requirements whose implementation issue is still open.
- **Architecture tests**: `test/architecture/` — boundary-enforcement and ratchet tests (import-graph checks, write-site ratchets, naming/hygiene ratchets).
  Beyond the core/wire/demo import-boundary tests it includes, e.g., `test_no_bare_register_key_datalayer_nodes.py` (BTND-03-009), `test_no_dl_mutations_in_execute.py` (CLP-10-020), `test_receive_side_staged_order.py` and `test_receive_side_bt_commit_ordering.py` (ADR-0154), `test_trigger_registry_ratchets.py` and `test_trigger_port_single_method.py` (ADR-0110), `test_vocab_examples_dispatchable.py`, `test_role_authority_resolver.py`, `test_spec_coverage_ratchet.py`, `test_spec_kind_ratchet.py`, `test_codebase_docs_paths.py` (validates path references in these very docs), `test_ratchet_hygiene.py`, `test_module_size_ratchet.py` (CS-18-005), `test_received_use_cases_reach_no_store.py` and `test_trigger_use_cases_reach_no_store.py` (HP-01-044, BT-25-009), `test_nodes_run_no_nested_tree.py` (BT-25-001) and `test_point_to_point_addressing.py` (ADR-0232).
- **Demo tests**: `test/demo/` holds the integration-tier demo and scenario tests (marked `integration` by `test/demo/conftest.py`); `test/demo_unit/` holds unit-tier tests of demo code (scenario registry, CLI factory, actor roles, polling helpers).
- **Demo recordings**: `test/demo_recordings/` smoke-tests the in-process recorder behind `export-demo-recordings` and `compare-demo-runs` (`vultron/demo/recordings/`), including that a recorded run carries a check tree whose reads name cast members.
- **CI tests**: `test/ci/` checks workflow files (SHA pinning, path filters, failure notification, publication gates) and the `.github/scripts/` they run, including the release promote and the frozen-draft archives (`test_release.py`, `test_frozen_drafts.py`, `test_serve_frozen_drafts.py`).
- **CI invariant harness**: `test/ci/invariants/universal_harness.py` — factory for the universal ledger-invariant test functions injected into each scenario module via `globals().update(make_universal_invariant_tests(...))` (ISSUE-2007).
  Read the inventory from the factory's `result` dict, not a count quoted here.
  Diagnostic guidance per invariant lives in `notes/demo-ci-diagnostics.md`, which `test/ci/invariants/test_diagnostic_map_sync.py` ratchets against the factory (ISSUE-3337).
- **Case shadow tool**: `test/shadow/` tests the readers, the analysis and the packaging (`test_packaging.py`: Streamlit stays in the shadow package, and nothing it imports can deliver an activity, SHD-01-001); `test/shadow/dashboard/page/` drives the Streamlit page through Streamlit's `AppTest` (`test/shadow/dashboard/page/conftest.py`).
- **Fixtures**: `test/fixtures/vince/` holds the synthetic VINCE API fixtures, the only place `vince-data` lets VINCE-shaped JSON be committed (VSD-02).
- **Shared helpers**: `test/support/`, among them (clock pinning, blank-string cases, core-vocab registry restore, trigger-result helpers, `signing.py` for signing what a test delivers to an inbox, `signatures.py` for reading a callable's signature without evaluating `TYPE_CHECKING`-only annotations (PEP 649), `case_reader.py` for an in-memory fake `CaseReader`, `sender_guard.py` for composing a sender guard as the receive-tree factory does, `pool_kind_stores.py` for one store per SQLite pool kind, and `store_sharing.py` for failing a run that opens one actor's store under two authorities)
- **Setup files**: `test/conftest.py` — root conftest; sets `VULTRON_DATABASE__DB_URL=sqlite:///:memory:` before any `vultron` import, registers the `spec` marker, applies the integration timeout tier, warns on unknown spec IDs, and provides `reset_datalayer()`-based isolation and the `isolated_core_registries` fixture.
  `test/core/behaviors/conftest.py` clears the py_trees blackboard before every BT test.

### 3) Test Scope Matrix

| Scope | Covered? | Typical target | Notes |
|-------|----------|----------------|-------|
| Unit | Yes | Domain models, use cases, BT nodes, state machines, config, metadata tooling | Default suite; excludes the integration and `ci_only` markers |
| Integration | Yes | Full HTTP stack with FastAPI + SQLite; demo scenarios in-process | Marked `@pytest.mark.integration`; excluded from default `uv run pytest`, included in CI's `-m ""` run |
| CI-only | Yes | A test that cannot fit its time or memory budget even after its cost is cut | Marked `@pytest.mark.ci_only("<reason>")`; excluded from default `uv run pytest` and from the targeted gate, included in CI's `-m ""` run (TB-14-012, TB-14-013, TB-14-014) |
| Architecture boundary | Yes | Import graph enforcement, write-site and ordering ratchets | `test/architecture/` using AST/import scanning |
| Spec compliance | Yes | Any test with `@pytest.mark.spec("ID")` | Spec IDs validated against `SpecRegistry` at collection |
| API contract | Yes | Trigger/demo route set and response keys | `test/adapters/driving/fastapi/test_trigger_registry_routes.py` and `test_trigger_routes_contract.py` (TRIG-12-007, TRIG-12-001, TRIG-12-002) |
| Guard set | Yes | The limit- and agreement-enforcing tests whose inputs are Markdown, `specs/`, `AGENTS.md` or `notes/` | `.github/workflows/guard-tests.yml`, which runs them on every pull request with no `paths` filter, because `python-app.yml`'s filter lists none of those inputs (PAD-18-023); the local mirror no longer runs them, and `test/ci/test_guard_tests_workflow.py` pins the list |
| E2E (demo CI) | Yes | Multi-actor demo via Docker Compose | `.github/workflows/demo-integration.yml`, matrix from `.github/demo-scenarios.json`; separate from the pytest suite |
| Demo verdict (base vs. head) | Yes | What a composed scenario records and checks, between a pull request's merge base and its head | `.github/workflows/demo-verdict.yml` records every registered scenario in-process at both commits and runs `compare-demo-runs`, which compares each scenario's verdict (an allow-list of ledger fields plus the check tree), not ids, times or signatures; a difference fails the job unless the pull request carries `demo-verdict-change` (DEMOCI-11-054 to DEMOCI-11-064, DEMOCI-11-070 to DEMOCI-11-072), and `test/ci/test_demo_verdict_workflow.py` pins the job |
| Demo UI (`ui/`) | Lint, unit tests of pure modules, and build | ESLint, Vitest (`npm test`, `src/**/*.test.ts`) and `tsc -b && vite build` | `.github/workflows/ui.yml`; `ui/vite.config.ts` |
| Case shadow tool image | Yes | The built `shadow` image and its running Compose service | `.github/workflows/shadow-image.yml` builds the image with a marker credential in the build environment and fails if any layer holds it (`.github/scripts/find_in_image.py`, SHD-02-003), checks that the image declares no volume and the container has no mount (SHD-02-001), then starts `docker compose up shadow` and waits for `ok` from `/_stcore/health` on `127.0.0.1:8501` (SHD-02-002), then starts the demo stack's `case-actor` node beside it, creates a case on the node, and checks that the image's own live reader reads it (`.github/scripts/shadow_live_read.py`); `test/ci/test_find_in_image.py` tests the search and `test/ci/test_shadow_live_read.py` the live-read check |
| Docker config | Yes | Compose file validity + env-var wiring | `test/docker/test_compose_env_vars.py`, `test/docker/test_docker_compose_config.sh`, `test/demo/test_multi_actor_compose.py` |

### 4) Mocking and Isolation Strategy

- **Database**: all tests use a real `sqlite:///:memory:` database — no DB mocking
- **HTTP**: outbound delivery tests patch `httpx2.AsyncClient.post` with `unittest.mock.AsyncMock` (`test/adapters/driven/test_delivery_backoff.py`); outbox-handler tests `monkeypatch` `handle_outbox_item` (`test/adapters/driving/fastapi/test_outbox_handler.py`)
- **BT blackboard**: the py_trees blackboard is process-global; the autouse fixture in `test/core/behaviors/conftest.py` clears `Blackboard.storage` before each BT test, and several other BT test modules clear it themselves
- **Registries**: tests that define local `CoreObject`/`CoreRecord` subclasses request `isolated_core_registries`, so `CORE_TYPE_MAP` is restored afterwards
- **Isolation guarantee**: per-actor in-memory stores are named shared-cache SQLite URLs, so the root conftest's autouse `_dispose_actor_stores_between_tests` fixture calls `reset_datalayer()` and `reset_store_claimants()` after every test (ADR-0073); without it, two tests using the same actor id would share rows.
  It never disposes under a running sender-sequence hold timer, because closing a store under the timer's read segfaults the worker (#6148).
  A timer the test left running is stopped first, and the test then fails with `HoldTimerLeakedError`.
  The fixture then closes each connection that a disposed in-memory store opened during the test, and fails that test with `OrphanStoreConnectionError`, which names the opening stack (`test/support/orphan_store_connections.py`, #6001).
  Every test that uses the demo `client` fixture also fails if it opens an actor's store under a second authority, the engine's "shared by two distinct actor ids" warning (`test/support/store_sharing.py`, #6085).
- **Common failure mode**: tests that import `vultron.*` before `os.environ["VULTRON_DATABASE__DB_URL"]` is set will bind to the on-disk default — prevented by conftest import ordering

### 5) Coverage and Quality Signals

- **Coverage tool**: none yet — no `pytest-cov` in `[dependency-groups].dev` (#4014); the target is TB-02-001 and TB-02-002
- **Current reported coverage**: [TODO]
- **Warnings**: `filterwarnings = ["error", ...]` turns every warning into a failure, except the two spec-gate warnings exempted after it and one ignored pydantic `UnsupportedFieldAttributeWarning` about FastAPI's `alias`
- **Known gaps/flaky areas**:
  - Core-boundary ratchet tests (`test_core_no_wire_imports.py`, `test_core_no_adapter_imports.py`) have `KNOWN_VIOLATIONS: frozenset()`, so a new violation fails CI immediately.
  - Wire-boundary test (`test_wire_core_import_allowlist.py`) is an allow-list, not a ratchet: wire MAY import `vultron/core/models/` and `vultron/core/states/` and nothing else under `vultron/core/` (ARCH-22-001 as amended by ADR-0099).
    A new core package is forbidden by default, and the rule is keyed on the importing directory so relocating a file cannot evade it.
    Imports under `if TYPE_CHECKING:` are exempt.
  - Case-ledger invariant tests require `devlogs/` JSONL artifacts (skipped when absent; `case_ledger_invariants` marker).
    The structural ratchets in the same directory (`test_universal_semantic_types.py`, `test_diagnostic_map_sync.py`) and the `test_common.py` helper tests carry no marker and run everywhere.
    The `_AllSkipGuard` in that directory's `conftest.py` (DEMOCI-10-017) fails a session in which every test skipped, so CI invokes one harness file at a time rather than the whole directory.
  - Demo CI integration tests run against Docker Compose and are not part of `uv run pytest`.
  - Content signing (ADR-0164) has landed, and its tests run as ordinary tests with no `xfail` marker: `test/adapters/driving/fastapi/test_signed_delivery_refusal.py` and `test/core/use_cases/received/test_signed_ledger_entries.py`.
  - The spec-marker reader and the test-file import index (`index_test_file`) cache their parse of each test file on disk, shared across processes, in `$XDG_CACHE_HOME/vultron/` (`vultron/metadata/text_cache.py`, #5880); an entry is keyed by the text's SHA-256 and the reader's code version, so it is never stale.
  - pytest is held below 9.2 (`pyproject.toml` `[dependency-groups].dev`), because pytest 9.2 silently disables every `xdist_group` mark under pytest-xdist 3.8.0 (#6181); `test/test_xdist_loadgroup.py` decides when the cap can lift.
  - TB-14-006 requires a `timeout-minutes` cap on every job in every workflow, and `test_every_workflow_job_has_a_timeout` in `test/metadata/test_gate_ceiling.py` now checks all of them, skipping only a job that calls a reusable workflow.
  - The pytest-timeout unit tier is 30 s (raised from 5 s in #2270; integration tier 120 s, sized in #5188).
    `timeout_method = "signal"` fails only the test that trips, and the run goes on to its summary.
    `--max-worker-restart=0` in `addopts` fails the run when an xdist worker dies, instead of hanging it.
    Run with `--timeout=0` to disable when diagnosing suite-level hangs.
    `TestTheUnitCeilingIsLive` in `test/test_integration_timeout_tier.py` pins that the tier is actually applied, because the ceiling lives in `pyproject.toml` and a probe run from outside the repo tree gets no `configfile` and so no ceiling at all (#5597).
  - Every `xfail` under `test/` must be strict (TB-17-001): `xfail_strict = true` is set in `[tool.pytest.ini_options]`, and `test_every_xfail_is_strict` in `test/architecture/test_ratchet_hygiene.py` fails otherwise, and a bare `@pytest.mark.xfail` counts as non-strict.
    A non-strict goal xfail keeps passing after the work lands, so the marker outlives its defect and the assertion it guards silently stops being checked.
  - `caplog` captures log records emitted during fixture setup, not just the test body; set `caplog.set_level()` inside the test, not in a fixture.
  - Test-only TODO: `test/core/use_cases/test_reporting_workflow.py:127` asks whether dispatcher routing to the right handler should be tested there.

### 6) Evidence

- `pyproject.toml` `[tool.pytest.ini_options]`
- `pyrightconfig.json`
- `test/conftest.py`
- `test/core/behaviors/conftest.py`
- `test/demo/conftest.py`
- `test/support/`
- `vultron/metadata/text_cache.py`
- `test/test_xdist_loadgroup.py`
- `test/ci/test_frozen_drafts.py`
- `test/architecture/test_core_no_adapter_imports.py`
- `test/architecture/test_wire_core_import_allowlist.py`
- `test/architecture/test_no_bare_register_key_datalayer_nodes.py`
- `test/adapters/driving/fastapi/test_trigger_registry_routes.py`
- `test/adapters/driven/test_delivery_backoff.py`
- `test/ci/invariants/common.py` (and per-scenario `test/ci/invariants/test_*_invariants.py`)
- `test/ci/invariants/universal_harness.py`
- `test/ci/invariants/test_diagnostic_map_sync.py`
- `.github/workflows/python-app.yml`
- `.github/workflows/ci-gate.yml`
- `test/shadow/test_packaging.py`
- `test/architecture/test_module_size_ratchet.py`
- `.github/workflows/guard-tests.yml`
- `.github/workflows/demo-integration.yml`
- `.github/workflows/demo-verdict.yml`
- `test/ci/test_demo_verdict_workflow.py`
- `.github/workflows/ui.yml`
- `.github/workflows/shadow-image.yml`
- `test/metadata/test_gate_ceiling.py`
- `test/demo_recordings/test_recorder_smoke.py`
