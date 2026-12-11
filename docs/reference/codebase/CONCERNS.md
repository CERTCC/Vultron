---
stakeholder_type: [project-contributor]
---

# Codebase Concerns

## Core Sections (Required)

### 1) Top Risks (Prioritized)

| Severity | Concern | Evidence | Impact | Suggested action |
|----------|---------|----------|--------|------------------|
| High | SQLite not suitable for multi-node/concurrent writes | `vultron/adapters/driven/datalayer_sqlite/` | Prototype-only scalability ceiling; federation requires a distributed or replicated store | Define a migration plan to PostgreSQL or equivalent before production deployment |
| High | Inbox authentication rests on seeded keys | `vultron/adapters/driving/fastapi/inbox_verification.py`, `vultron/wire/as2/signing.py` | The inbox verifies each activity's proof, but anyone who knows the seed scheme can compute a prototype actor's key and sign as it | Production keys (#1184) before any networked deployment; see §3 Security Concerns |
| High | Store-inspection and reset routes are mounted in every run mode | `vultron/adapters/driving/fastapi/routers/v2_router.py` (includes `datalayer.router` and `datalayer.admin_router` with no mode check), `vultron/adapters/driving/fastapi/routers/datalayer/admin.py` | A `PROD` server lets any caller read every object in an actor's store and `DELETE /admin/datalayer/reset/` clears every hosted actor's store; the demo trigger routes, by contrast, are mounted only in `PROTOTYPE` mode (TRIG-09-002) | Gate both `include_router` calls on `RunMode.PROTOTYPE`, as decided in the 2026-11-16 `learn` run (#6521) |
| Medium | Many production modules exceed the CS-18-001 500-line threshold, including core files | `git ls-files 'vultron/*.py' \| xargs wc -l \| sort -rn`; 51 tracked modules exceed 500 lines on 2026-12-11 (30 on 2026-11-16); largest in core: `vultron/core/services/report_case_inputs.py` (889), `vultron/core/behaviors/case/receive_activity_tree.py` (867, up from 772), `vultron/core/models/preview_object.py` (727) and `vultron/core/models/base/core_object.py` (648); largest overall: the generated `vultron/core/models/csaf/_internal.py` (3,411; never hand-edited, CSAF-05-003, the one pinned exemption), then `vultron/errors.py` (1,142), `vultron/metadata/docs/drafts_register.py` (1,093) and `vultron/measure/history/derive.py` (1,063) | Large mixed-responsibility modules are where merge conflicts and missed edits concentrate | Since 2026-12-07 `test/architecture/test_module_size_ratchet.py` fails a new oversized module and a PR that grows a baseline one; the 50-entry baseline in `test/architecture/_oversize_modules.py` only shrinks, and #7026 drives it to empty by splitting each module when it is next worked on (Epic #5417 is closed) |
| Medium | Inline lint suppressions baselined in production code | `# ruff-baseline #NNNN` markers in `vultron/` (find with `git grep "ruff-baseline" -- vultron/`), on 2026-12-11: 69 owned by #3353 (exception-handling rules), 18 by #3326 (broad `except Exception`), and 1 by #3989 (one broad catch in `vultron/demo/in_process.py`); #3768 (BT node broad catches) is closed and owns none | Broad catches can turn internal errors into refusals; each marker is a known deviation from CS-23-001 | Drain each issue's markers; RUF100 keeps a removed finding's stale marker from lingering |
| Medium | No test coverage measurement | `pyproject.toml` `[dependency-groups].dev` (no `pytest-cov`) | Coverage gaps are invisible; regressions in untested code go undetected | TB-02-001 (80% lines) and TB-02-002 (100% on critical paths) set the target; #4014 adds `pytest-cov` and the command, and keeps a CI coverage gate a separate decision |
| Low | Process-global py_trees blackboard | `vultron/core/behaviors/bridge/lock.py` (`_BT_GLOBAL_LOCK`, an `RLock`), `vultron/core/behaviors/blackboard_scope.py`, `test/core/behaviors/conftest.py` | Executions are serialized and execution-scoped keys are snapshotted and restored, and BT tests clear storage before each test; a key outside the managed sets can still outlive its execution | Add any new execution-scoped key to the managed set (BT-17-007) |
| Low | Architecture boundary tests fully passing | `test/architecture/test_core_no_adapter_imports.py`, `test/architecture/test_core_no_wire_imports.py` (`KNOWN_VIOLATIONS: frozenset()`) | Boundary is clean | Maintain: new violations fail the ratchet test immediately |

### 2) Technical Debt

| Debt item | Why it exists | Where | Risk if ignored | Suggested fix |
|-----------|---------------|-------|-----------------|---------------|
| `transitions` state machine library in core | Core state machines wrap `transitions`; third-party lib in domain layer | `vultron/core/states/em.py`, `rm.py`, `cs/`, `participant_embargo_consent.py`; `vultron/core/services/embargo_lifecycle/base.py` | Library API changes affect core domain directly | Decided 2026-11-02: no issue until `transitions` blocks a migration; then encapsulate it behind a domain-owned state-machine port |
| `vultron/demo/` imports from adapters | Demo is intentionally a user of adapters, but the boundary between demo and production code is fuzzy | `vultron/demo/` | Demo code mutating shared state could silently affect production code paths | Decided 2026-11-02: no issue. Only `vultron/metadata/` (dev tooling) imports demo code, and `test/architecture/test_core_no_demo_imports.py` guards core |
| Correlation logging built but not installed | `vultron/logging_correlation.py` landed ahead of its wiring | `vultron/logging_correlation.py`; only the case shadow tool (`vultron/shadow/`) calls `correlation_context()` and `install_correlation_logging()`; the server, demo and BT boundaries do not | SL-02-001 to SL-02-003 (`MUST`) stay unmet: log lines carry no `activity_id` or `actor_id` | Enter the context at the inbox, BT and poll boundaries and install it at each entry point (#3992) |
| pytest capped below 9.2 | pytest 9.2 stores node ids in a structured form, so pytest-xdist 3.8.0 drops every `xdist_group` mark (#6181, now closed; the cap and `test/test_xdist_loadgroup.py` stay) | `pyproject.toml` `[dependency-groups].dev`, `test/test_xdist_loadgroup.py` | The suite stays on an old pytest until pytest-xdist ships the fix | Lift the cap once a pytest-xdist release carries both fixes the `pyproject.toml` comment names; `test/test_xdist_loadgroup.py` decides |
| Unimplemented adapter stubs | Production delivery and the shared inbox are designed but not built | `vultron/adapters/driven/prod_http_delivery.py`, `vultron/adapters/driving/shared_inbox.py` | No production-ready transport | Delivery and shared inbox are production scope (OX-10, OX-11; #892 under Someday Epic #5418). The connector loader is built (ARCH-05-003), and the VINCE case reader is its first installed plugin (#5963) |

### 3) Security Concerns

| Risk | OWASP category | Evidence | Current mitigation | Gap |
|------|----------------|----------|--------------------|-----|
| Inbound proofs verify against seeded keys | A07 Identification & Authentication Failures | `vultron/adapters/driving/fastapi/inbox_verification.py`; `test/adapters/driving/fastapi/test_signed_delivery_refusal.py`, `test/core/use_cases/received/test_signed_ledger_entries.py` | ADR-0164: every outbox signs, and the inbox verifies each FEP-8b32 proof by the author's published key before it parses the body, a relayed ledger snapshot's author included; the pre-verification key fetch is one bounded attempt to public URLs only | Seeded keys let anyone who knows the scheme sign as a prototype actor, so production keys (#1184) are needed before any networked deployment |
| Secrets management strategy undocumented | A02 Cryptographic Failures | `.env.example` (only `PROJECT_NAME` documented); `vultron/config/secrets.py`, `vultron/config/vince.py` | Config loaded from YAML/env; no hardcoded secrets observed; a setting typed as a pydantic secret (today only `VULTRON_VINCE__API_TOKEN`) is read only from the environment, a config file naming one is refused, and validation errors omit the input (VSD-01-004, VSD-01-005) | Document required secrets, their lifecycle, and rotation procedure (#510) |
| Case content is served over HTTP with no request authentication | A01 Broken Access Control | `vultron/adapters/driving/fastapi/routers/actors/_case_object.py` (trusts a requester header), `vultron/adapters/driving/fastapi/routers/actors/_case_csaf.py` (checks no requester), `vultron/adapters/driving/fastapi/routers/v2_router.py` (datalayer reads in every mode) | The case-object read refuses a requester that is not an active participant, but the requester is only a claimed header; the CSAF read's docstring says a deployment must expose it to the operator alone | Anyone who can reach a node can name a participant and read case objects, read the `AMBER+STRICT` CSAF cut, or, through the datalayer routes, the whole store; HTTP-level request authentication is #509, and gating the datalayer routes is #6521 |
| SQLite single-file store accessible to any local process | A01 Broken Access Control | `vultron/adapters/driven/datalayer_sqlite/engine.py` | No file-system permission controls observed in code | For production, enforce OS-level file permissions or migrate to a server-based DB with access controls (with #511) |
| Log lines may carry embargoed report content or reporter details; ids are hashed in one shared use-case log call and in clear elsewhere | A09 Security Logging and Monitoring Failures | `vultron/core/use_cases/_helpers.py` (`_log_label()`); `specs/structured-logging.yaml` has no content rule | The prototype logs only demo data | Decide a log-content policy before a real deployment: Concern #5607 |

### 4) Performance and Scaling Concerns

| Concern | Evidence | Current symptom | Scaling risk | Suggested improvement |
|---------|----------|-----------------|-------------|-----------------------|
| SQLite serializes writes | SQLite architecture | Acceptable for prototype demos | Multi-actor or federated deployment cannot share one SQLite file | Plan data store migration for production (see §1) |
| BT execution is synchronous and globally serialized | `vultron/core/behaviors/bridge/lock.py` (`_BT_GLOBAL_LOCK`), `vultron/adapters/driving/fastapi/inbox_orchestration/pipeline.py` | Measured (#3033, #2898): 0.2–2.5 s per inbound BT tick under CI load. The inbox background task now runs the tick in a worker thread (IE-06-007), but every BT execution in a process still takes the one lock | Any new `async` adapter path that calls into the BT bridge inline reintroduces the event-loop stall; throughput is bounded by one tree at a time | Keep BT execution off the event loop: sync `def` routes run in Starlette's threadpool, async tasks use `asyncio.to_thread` (ratchet: `test/adapters/driving/fastapi/test_inbox_orchestration_offloop.py`) |
| Inbox queue replay holds the actor store's write lock for the whole attempt (one transaction per attempt since #5051) | `vultron/adapters/driving/fastapi/inbox_queue_drain.py` (one `actor_dl.transaction()` per attempt); a busy timeout of 5 s, the `sqlite3` driver's default, since `vultron/adapters/driven/datalayer_sqlite/engine.py` sets none | None observed. Attempts are rare (deferred items and startup only) and last one BT tick, measured at 0.2–2.5 s under CI load (#3033). Outbox writes from the event loop wait for the lock, briefly stalling the loop | Under heavy traffic to one actor, a large case or a slow disk, an attempt can pass the 5 s busy timeout, and the waiting outbox write fails with "database is locked" (the outbox retries it). The event-loop stall grows with the attempt | Before production, move outbox store writes off the event loop, or migrate to a server database (see the SQLite row) |
| High-churn files signal fragile areas | `git log --since=90.days` to 2026-12-11, highest churn first: `specs/case-management.yaml` (397), `docs/adr/index.md` (357), `AGENTS.md` (245), `specs/case-ledger-processing.yaml` (221), `docs/reference/glossary.md`, `notes/embargo-lifecycle.md`, `specs/em-behavior.yaml`, `notes/bt-integration.md` | The top 20 are specs, notes and docs, two test files (`test/core/behaviors/case/test_case_proposal_received_tree.py`, `test/core/use_cases/triggers/test_actor_triggers.py`) and one data file under `vultron/` (`vultron/metadata/docs/legacy_urls_baseline.txt`); no Python module and no lockfile | Low-risk day-to-day; heavy spec/ADR churn reflects active protocol design | Treat spec edits as design changes (see §5) |

### 5) Fragile/High-Churn Areas

| Area | Why fragile | Churn signal | Safe change strategy |
|------|-------------|-------------|----------------------|
| `vultron/measure/` | The measure layers the case shadow tool reads through: event history, sequences, baselines, scoring, standing, advice, action rules and profiles, each built on the one below | The highest-churn production package over the last 30 days to 2026-12-11 (337 commits); `history/derive.py` (1,063 lines) and `baselines/desiderata.py` are its most-changed files | Run `test/measure/` and `test/architecture/test_measure_layer_boundaries.py`; rebuild generated docs with `action-rules-docs`, `desiderata-docs` and `profile-docs --check` |
| `vultron/shadow/` (`dashboard/`, `analysis.py`) | The case shadow tool's Streamlit page and its standing record, new since 2026-11-16 | 146 commits over the last 30 days | Run `test/shadow/`, including the `AppTest` page tests and `test_packaging.py` |
| `vultron/errors.py` | The shared exception hierarchy, 1,142 lines and in the CS-18 baseline, so a change must extract before it adds | 29 commits over the last 30 days | Run `test/test_errors.py` and `test/architecture/test_error_sides.py` |
| `vultron/demo/scenario/rvcv_handoff_demo.py`, `rccv_handoff_demo.py`, `rvcv_extension_demo.py`, `rcvcv_demo/`, `rccv_extension_demo.py` | Multi-actor scenarios that exercise many layers and co-evolve | Each among the highest-churn demo files over 90 days, mostly under their names before the Finder-to-Reporter rename; quiet over the last 30 days | Run the targeted gate before touching demo scenarios; its `-m 'not ci_only'` keeps the selected demo tests in (PAD-18-011); run demo integration tests after scenario changes |
| `vultron/demo/helpers/polling/` | Causal-polling helpers shared by every scenario; the largest module in `vultron/` before its split | High churn over 90 days, 8 commits over the last 30 | Run `test/demo_unit/test_polling_helpers.py` and the demo suite |
| `vultron/core/behaviors/case/case_proposal_received_tree/` | Case proposal BT tree under active development (embargo initialization, MS-12 tree) | Among the highest-churn production files over 90 days | Verify BT spec IDs and run case-proposal tests |
| `vultron/core/behaviors/sender_entitlement/`, `vultron/core/ports/trigger_activity/` | The single home of every sender check (ADR-0115), and the port every trigger use case and BT node builds outbound activities through | High churn in core over the last 30 days (counted under their pre-split module names) | Run `test/architecture/test_sender_entitlement_ratchet.py` and the trigger and received-side suites |
| `vultron/core/behaviors/case/receive_activity_tree.py`, `vultron/core/behaviors/case/nodes/`, `vultron/core/behaviors/case/received_run/`, `vultron/core/behaviors/sync/` | The shared received-tree factory and its nodes, the received-tree runner that reads each verdict (ADR-0195), and the ledger-sync trees and nodes (announce, canonical entry, replay of held entries) | `case/nodes/` is the highest-churn core directory over the last 30 days (308 commits), and the factory the highest-churn Python file over 90 days (89) | Run `test/core/behaviors/`, `test/core/behaviors/case/test_received_run.py` and `test_receive_side_staged_order.py` |
| `vultron/core/behaviors/status/`, `vultron/core/behaviors/embargo/` | The participant-status trees and the embargo answer trees and nodes | Among the highest-churn core files over the last 30 days (`add_participant_status_tree.py`, `answer_trees.py`) | Run `test/core/behaviors/status/` and `test/core/behaviors/embargo/` |
| `vultron/wire/as2/factories/case/`, `vultron/wire/as2/extractor/` | Outbound case-activity factories, and event building at the parse edge | Highest churn in the wire layer over the last 30 days | Run `test/wire/` and `test_vocab_examples_dispatchable.py` |
| `vultron/adapters/driven/trigger_activity_adapter/actors/` | The adapter side of `TriggerActivityPort` | Highest churn in adapters over the last 30 days | Run `test/adapters/driven/` and the trigger route tests |
| `vultron/core/use_cases/received/embargo/` | Embargo proposal adjudication and relay through the CASE_MANAGER (ADR-0113); split into a per-verb package (#4105) | High churn over the last 30 days | Run embargo received-side and relay tests |
| `vultron/adapters/driving/fastapi/routers/trigger_*` (modules and packages) + `trigger_runner.py` | Every trigger route was cut over to `run_trigger` and the registry in 2026-09/10 (ADR-0110) | New since 2026-09-30 | Regenerate the OpenAPI snapshot deliberately; run `test_trigger_registry_ratchets.py` |
| `specs/*.yaml` + `docs/adr/index.md` + `AGENTS.md` + `mkdocs.yml` | Highest-churn files overall are design/spec/doc artifacts | See §4 | Treat spec edits as design changes; re-run `spec-lint` / `spec-check.yml` |

### 6) `[ASK USER]` Questions (2026-12-11 scan)

1. Case-content reads before #509: the case-object read trusts a claimed requester header, and the CSAF read checks no requester at all.
   Should these reads, like the datalayer routes under #6521, be mounted only in `PROTOTYPE` mode until HTTP request authentication lands, or is "a deployment must not expose them" enough for now?
2. Scope of the measure layer: `vultron/measure/__init__.py` calls it "CVD measures computed from a finished case's ledger", but `standing/`, `advice/` and the case shadow tool's live reader read a case still in progress, at its ledger's last entry.
   Is the measure layer meant to cover open cases too (so the docstring is stale), or should the open-case readings live elsewhere?
3. Third-party validators in core models: `vultron/core/models/package_identifiers.py` imports `packageurl-python` and `univers`, as core already depends on `transitions`.
   Is a third-party parsing library acceptable in `vultron/core/models/` when it defines a domain value, or should it sit behind a port as the 2026-11-02 `transitions` decision foresees for that library?

### 6a) Decisions on Earlier `[ASK USER]` Questions

The maintainer triaged the 2026-10-30 scan's questions on 2026-11-02.
Each answer is recorded here so a later scan does not raise it again.

1. HTTP Signatures in the delivery and shared-inbox stubs: deferred, not dropped.
   ADR-0164's content proof comes first (Epic #1156); HTTP Signatures follow with production keys (#1184, #892 under Someday Epic #5418).
   The stub docstrings and the OX-10-001 and OX-11-002 rationales say so (PR #5581).
2. Production database: tracked in #511; the backend choice belongs there.
3. Personal and embargoed data in logs: Concern #5607.
4. Coverage target: set by TB-02-001 and TB-02-002; tooling in #4014.
5. Connector adapters: the VINCE case reader is built and installed as the `vince` entry point (#5963); the entry-point loader is built (ARCH-05-003).
6. `scipy`: keep it, though nothing imports it.
   networkx computes `nx.pagerank()` with it, and `vultron/core/case_states/hypercube/model.py` calls that; the `pyproject.toml` comment says so (#5599).
7. Oversized modules: split issues went under Epic #5417, now closed; the CS-18 module-size ratchet and its owner #7026 took over on 2026-12-07.

### 7) Evidence

- `docs/reference/codebase/.codebase-scan.txt` (2026-12-11 scan, untracked); churn from `git log --since=90.days --name-only` and `git log --since=30.days` on 2026-12-11; the production TODO list was derived with `git grep -nE "TODO|FIXME|HACK" -- 'vultron/*.py'`, which finds no open TODO, only notes that earlier TODOs were removed and the PR-body linter's `<TODO>` placeholder checks
- `git log --since=30.days --name-only -- vultron/` and `git log --since=90.days --name-only -- 'vultron/*.py'` (production churn)
- `git ls-files 'vultron/*.py' | xargs wc -l` (module sizes)
- `test/architecture/test_core_no_adapter_imports.py`
- `test/architecture/test_no_bare_register_key_datalayer_nodes.py`
- `vultron/core/behaviors/bridge/`
- `vultron/core/behaviors/blackboard_scope.py`
- `vultron/adapters/driving/shared_inbox.py`
- `vultron/adapters/driven/prod_http_delivery.py`
- `vultron/adapters/driving/fastapi/routers/v2_router.py`
- `vultron/adapters/driving/fastapi/routers/datalayer/admin.py`
- `vultron/adapters/driving/fastapi/routers/actors/_case_object.py`
- `vultron/adapters/driving/fastapi/routers/actors/_case_csaf.py`
- `test/architecture/test_module_size_ratchet.py`
- `test/architecture/_oversize_modules.py`
- `vultron/adapters/driven/datalayer_sqlite/schema.py`
- `pyproject.toml` `dependencies`, `[dependency-groups].dev`, `[tool.ruff.lint]`
- `docs/adr/0164-actors-sign-content-with-object-level-proofs-from-seeded-keys.md`
- `specs/testability.yaml` (TB-14-006)
- `test/metadata/test_gate_ceiling.py`
- `notes/lint-tooling.md`
