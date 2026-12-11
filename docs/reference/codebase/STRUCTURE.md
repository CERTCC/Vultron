---
stakeholder_type: [project-contributor]
---

# Codebase Structure

## Core Sections (Required)

### 1) Top-Level Map

| Path | Purpose | Evidence |
|------|---------|----------|
| `vultron/` | Main Python package — all production source | `pyproject.toml` `[tool.setuptools.packages.find]` |
| `vultron/core/` | Domain layer: models, ports, use cases, states, behaviors, services, predicates, participants, scoring, case-state hypercube, and the two dispatchers (`dispatcher.py` for received activities, `trigger_dispatcher.py` for trigger verbs) | `vultron/core/AGENTS.md` |
| `vultron/wire/` | Wire format layer: AS2 vocabulary, parser, unknown-key disposition, rehydration, semantic extractor, factories; the CSAF 2.1 document reader and projection (`csaf/`), over the models core owns (`vultron/core/models/csaf/`) | `vultron/wire/as2/AGENTS.md`, `vultron/wire/csaf/__init__.py` |
| `vultron/adapters/` | Adapter layer: driving (FastAPI HTTP, CLI, shared-inbox stub), driven (SQLite, delivery, trigger-activity adapter, wire render), connectors, outbox dead-letter and sealed-body helpers | `vultron/adapters/AGENTS.md` |
| `vultron/semantic_registry/` | Ordered ActivityStreams pattern registry and `use_case_map()` for received activities | `vultron/semantic_registry/__init__.py` |
| `vultron/trigger_registry/` | Verb-keyed `TRIGGER_REGISTRY` table for trigger use cases, one sub-module per domain (ADR-0110); a data table for enumeration, not a router | `vultron/trigger_registry/__init__.py` |
| `vultron/bt/` | Original behavior tree simulator (read-only reference for the protocol BTs; backs the `vultrabot*` CLIs); production BTs live in `vultron/core/behaviors/` | `vultron/core/behaviors/AGENTS.md`, `vultron/bt/base/bt_node.py` |
| `vultron/config/` | Layer-neutral configuration models and loading logic, including the VINCE connector settings (`vince.py`), the type-declared secret settings a config file may not name (`secrets.py`), and the key-path-to-variable rule (`env_names.py`) | `vultron/config/app.py`, `vultron/config/actor.py`, `vultron/config/ledger.py`, `vultron/config/secrets.py` |
| `vultron/enums/` | Shared CVD-domain enums (roles, object types) imported by config and core | `vultron/enums/roles.py`, `vultron/enums/object_types.py` |
| `vultron/errors.py`, `vultron/primitives.py`, `vultron/logging_setup.py`, `vultron/logging_correlation.py`, `vultron/subclasses.py` | Shared exception hierarchy, shared type aliases (`NonEmptyString`), logging configuration and correlation ids on log records, the one subclass-tree walk (`all_subclasses`) | `vultron/errors.py`, `vultron/primitives.py` |
| `vultron/demo/` | Demo CLI, scenario registry, multi-actor scenarios (`scenario/`), single-exchange demos (`exchange/`), shared helpers (`helpers/`), stochastic fuzzers (`fuzzer/`), and the in-process recorder of each scenario's canonical case ledger for the UI's Log Replay (`recordings/`, `in_process.py`) | `vultron/demo/AGENTS.md`, `vultron/demo/cli/`, `vultron/demo/recordings/__init__.py` |
| `vultron/measure/` | Read-only measurement layer for CVD measures over a case's ledger. `ledger/` is the tolerant case-ledger JSONL reader, its field-spelling helpers, the display-name resolver, the object labels, the registry phrase render and the per-case complete-copy selection; `history/` derives a case's CVD event history and holds the `vultron-case-history` command that dumps it; `sequences/` projects one validated case-state sequence per vendor from that history (CEH-05); `baselines/` computes the exact chance baselines of the CVD desiderata from the state tables (ADR-0182) and the `desiderata-docs` catalog; `scoring/` scores each vendor's desiderata on its one-vendor walk; `preferences/` counts a case's path preferences; `standing/` reads where a case stands at its ledger's last entry: states, desiderata and open options (ADR-0190); `advice/` judges each open option of a case desideratum by desideratum, with its beats relation, no-harm options and what has to go right (ADR-0235); `action_rules/` holds the authored action rules over one vendor's RM, CS, EM and PEC states, the rules the desiderata already state (`covered.py`), the expectation and terms checks, and the `action-rules-docs` command that rebuilds their generated docs (ADR-0216); `profiles/` holds the benchmark profiles, rule lists from one source with a verdict per entry, the EU CRA Profile first, and the `profile-docs` command (ADR-0239, CEH-11); `fragments.py` is the `--write`/`--check` command those docs commands share (ADR-0128); the demo report imports the reader, the resolver, the labels and the phrase render | `vultron/measure/__init__.py`, `notes/case-event-history.md` |
| `vultron/adapters/connectors/` | Connector plugins, each implementing core ports listed in `CONNECTOR_PORTS` (`base.py`), and the entry-point loader | Being imported by `vultron/core/` (ARCH-05-001); importing from `vultron` anything but its own package, the ports it implements, the core models it translates into (not the hash-chained ledger), the shared errors and the primitives (ARCH-05-002) |
| `vultron/shadow/` | The case shadow tool, a standalone read-only advisor over one case (ADR-0190). `readers/` holds the Vultron case reader over a case-ledger file, the live Vultron case reader over a running node's ledger, and `select_case_reader`, which builds the reader for the source the analyst picks on the page: the recorded demo cases, an outside system, or a running node; `analysis.py` reads a case reading's standing record through the measure layer, and `hindsight.py` grades each narrative line by the options open before it (ADR-0235); `dashboard/` is the Streamlit page (ADR-0192), split into a Streamlit-free `view/` and the laid-out `page/`, and `vultron-shadow` starts it; `log_content/` keeps case content out of its log records (VSD-01-003) | `vultron/shadow/__init__.py`, `vultron/shadow/readers/__init__.py`, `vultron/shadow/dashboard/__init__.py` |
| `vultron/metadata/` | Project tooling: spec registry, history CLI, notes and ADR metadata, docs-site validators, demo-scenario sync, JSON-LD context generation (`wire_context/`), the generated ontology layers (`ontology/`, the only package that may import `rdflib`), CSAF model regeneration, corpus check and draft watch (`csaf/`), the committed-VINCE-data check and synthetic fixtures (`vince_data/`, VSD-02, ADR-0189), planning helpers (`planning/`), the file-size budgets behind the CS-18 module-size and `AGENTS.md` size ratchets (`size_budgets.py`), message-semantics mapping renderer; `file_loading.py` attributes every loader failure to its file (MS-17) | `vultron/metadata/AGENTS.md`, `vultron/metadata/file_loading.py` |
| `test/` | Pytest test suite (mirrors `vultron/` layout) | `pyproject.toml` `[tool.pytest.ini_options]` |
| `test/architecture/` | Architecture-boundary and ratchet tests | `test/architecture/test_core_no_adapter_imports.py` |
| `specs/` | Structured YAML specification files | `specs/README.md` |
| `third_party/` | Pinned local copies of third-party files, each under its own licence and never hand-edited, with a pin record of the shape `vultron/metadata/pin_record.py` defines: the CSAF 2.1 schemas (`csaf/`), read by `vultron/metadata/csaf/`, and the four JSON-LD context documents wire messages cite (`jsonld/`, VM-10-011), read by `vultron/metadata/wire_context/pin.py` for the VM-10-007 term check; neither is read at runtime | `third_party/README.md`, `third_party/csaf/pin.json`, `third_party/jsonld/pin.json` |
| `notes/` | Working notes that inform work not yet done, each declaring `kind: guidance`, `plan`, or `generated` (NF-08) | `notes/README.md`, `.agents/skills/shared/notes-writing-guide.md` |
| `archived_notes/` | Superseded design notes kept for reference | `archived_notes/README.md` |
| `docs/` | MkDocs documentation source | `mkdocs.yml` |
| `docs/reference/examples/` | Generated JSON examples of the activity vocabulary | `vultron/wire/as2/vocab/examples/vocab_examples.py` |
| `ontology/` | The generated Vultron ontology layers, their entry file `vultron.ttl` and Protégé catalog (ADR-0238), the 2024 reference ontologies they replace, and the pinned W3C AS2 vocabulary | `ontology/vultron.ttl`, `vultron/metadata/ontology/sync.py` |
| `plan/` | Agent workflow files: incoming learnings queue and history archive | `plan/history/`, `plan/incoming/` |
| `scripts/` | One-shot maintenance scripts (spec relabelling, story mapping, velocity report) | `scripts/velocity.py`, `scripts/relabel_spec_kinds.py` |
| `prompts/` | Standalone agent prompt files | `prompts/ARCHITECTURE_REVIEW_prompt.md` |
| `.agents/skills/` | Agent skills; `.claude/skills` is a symlink to it | `AGENTS.md` |
| `.github/workflows/`, `.github/actions/`, `.github/scripts/` | CI/CD pipeline definitions, composite actions, and the Python and shell scripts they run (the CI gate, publish gate, release promotion and frozen-draft archives) | `.github/workflows/python-app.yml`, `.github/actions/setup-python-uv/action.yml`, `.github/scripts/release.py` |
| `.githooks/` | Repository git hooks (pre-commit, post-commit, post-checkout) | `.githooks/pre-commit` |
| `.devcontainer/` | Dev container configuration | `.devcontainer/Dockerfile` |
| `docker/` | Containerized multi-actor demo (Dockerfile, two compose files, seed configs, entrypoint) | `docker/docker-compose-multi-actor.yml` |
| `integration_tests/demo/` | Shell drivers for the Docker-based demo integration runs, invoked by the `Makefile` `integration-test*` targets; not a pytest suite | `integration_tests/README.md`, `integration_tests/demo/run_multi_actor_integration_test.sh` |
| `ui/` | React/TypeScript swimlane-timeline demo of the protocol (Multi-Vendor simulation and Log Replay modes), with its own Node toolchain and `ui/AGENTS.md`; not part of the Python package (ADR-0104) | `ui/AGENTS.md`, `ui/package.json` |
| `overrides/` | MkDocs Material theme overrides | `overrides/partials/copyright.html` |

### 2) Entry Points

- **Main ASGI app** (uvicorn/production): `vultron.adapters.driving.fastapi.main:app`, which mounts the API sub-app at `/api/v2`.
- **Sub-app for dev/tests**: `vultron.adapters.driving.fastapi.app:app_v2`
- **CLI scripts** (`[project.scripts]` in `pyproject.toml`):
  - `vultron-demo` → `vultron.demo.cli:main`; its scenario sub-commands are built from the scenario registry at import time.
    `vultron-demo-report` → `vultron.demo.report:main`
  - `vultrabot` / `vultrabot_cvd` → `vultron.bt.base.demo.cvd:main`; `vultrabot_pacman` → `...demo.pacman:main`; `vultrabot_robot` → `...demo.robot:main`
  - `spec-dump` / `spec-dump-llm-json` → `vultron.metadata.specs.render:main_llm_json`
  - `spec-lint` → `vultron.metadata.specs.lint:main`.
    Hard errors exit 1, and that includes the MS-12 kind tree (`vultron/metadata/specs/kind_classification.py`).
    An unverified `MUST`/`MUST_NOT` requirement without its own `verification_debt` marker is a hard error.
    The marked ones are printed as one line per kind, `--list-unverified` names the IDs, `--check-debt-owners` reports an owner issue that is closed, and `--check-closing-pr N` fails a PR that closes an owner still in use (both run in `verification-debt-owners.yml`).
    It also prints one `[INFO]` line per MS-12 `lint_suppress` code, giving the live total of specs that carry it.
    `--changed-since REF` adds the checks scoped to what the branch changed (MS-10-027, PD-10-002, MS-03-007, SR-05-021), which `create-pr` runs before the first push.
    `--list-compound` prints only the compound-requirement backlog, by spec file (MS-03-001).
  - `vultron-shadow` → `vultron.shadow.dashboard.cli:main` (starts the case shadow tool's Streamlit page, ADR-0192); `vultron-case-history` → `vultron.measure.history.cli:main` (dumps one case's CVD event history)
  - `action-rules-docs` → `vultron.measure.action_rules.pages:main`, `desiderata-docs` → `vultron.measure.baselines.pages:main`, `profile-docs` → `vultron.measure.profiles.pages:main`: each rebuilds (`--write`) or checks (`--check`) the measure layer's generated docs fragments, failing on a stale or left-over fragment (ADR-0128, `vultron/measure/fragments.py`)
  - `ontology` → `vultron.metadata.ontology.cli:main`, run as `uv run --group ontology ontology`: `--check` fails when a generated layer under `ontology/` is missing or differs from a fresh generation, `--write` rewrites the stale ones, and `--report` lists what the implementation does beyond the formal protocol and never fails (ADR-0238)
  - `vince-data` → `vultron.metadata.vince_data.check:main`: refuses committed VINCE-shaped JSON that is not a synthetic fixture or a cleared case (VSD-02-001 to VSD-02-005), run by the `vince-data-check` pre-commit hook and `.github/workflows/vince-data-check.yml`; it also generates and sanitizes the fixtures
  - `execute-artifact` → `vultron.metadata.planning.execute_artifact:cli` (checks the shape of `pr-execute`'s `.claude/pr-{number}-execute.json` against `.agents/skills/pr-execute/REFERENCE.md`, #6098)
  - `spec-coverage` → `vultron.metadata.specs.coverage:main`
  - `spec-backstop` → `vultron.metadata.specs.backstop:main` (spec groups governing the changed code, checked against a Spec manifest)
  - `story-gaps` → `vultron.metadata.specs.story_gaps:main` (every `kind: protocol` requirement with no `stories:`, grouped by spec file then priority and marking the `missing_story_reference` carriers; one summary line per file by default, `--list` for the per-requirement worklist, and a spec-file or requirement-ID-prefix selector, TRACE-03-004).
    It is a read, not a gate: its only non-zero exit is 2, for a selector that matches nothing (SR-07-011).
  - `spec-rationale` → `vultron.metadata.specs.rationale:main`.
    Its `history` and `adr-links` reports list rationales that may narrate history, and requirements a live decision record names that their `adr:` does not cite (MS-10-015).
    `--file specs/<name>.yaml` narrows a report to one spec file; the reports are advisory, so it exits 0 whatever they find.
  - `pr-body-lint` → `vultron.metadata.planning.pr_body_lint:cli` (the mechanical PR body rules of `pr-body-guide.md`, PAD-20)
  - `glossary-index` → `vultron.metadata.docs.glossary_index:main` (term index of `docs/reference/glossary.md`)
  - `adr-index` → `vultron.metadata.adr.index_gen:main`
  - `adr-back-edges` → `vultron.metadata.adr.back_edges:main`.
    It reports each live decision record that no requirement's `adr:` edge and no `specs/` or `notes/` citation points back to, unless it is in the record-only exemption set, and each exemption that is no longer needed.
  - `docs-frontmatter` → `vultron.metadata.docs.page_frontmatter:main`.
    It validates the `stakeholder_type`, `level` (DF-11-001), `page_type` (DF-11-018) and `subject` (DF-11-025) every reader-facing `docs/` page declares, and refuses `level`, `page_type` and `subject` on working-record pages (DF-11-033, DF-11-036) and every key on include fragments.
    It also fails a working-record page that is in the nav or matched by no `not_in_nav` pattern (DF-11-003).
    It validates the `thread:` each start page under `docs/start/` declares, and refuses the key on any other page (DF-11-013).
  - `docs-normative-banner` → `vultron.metadata.docs.normative_banner:main`.
    It fails when a normative-set page does not include `docs/includes/normative.md` itself, or when any other page or fragment includes it, naming that include's `path:line` (DF-12-006, DF-12-016).
    It also fails when a listed page or the banner does not exist, or when the docs tree or the normative set is empty (DF-09-009).
    It applies the same rules to `docs/includes/specification_governs.md` and the protocol-design pages it declares, and also fails a declared protocol-design page whose `subject` is not `protocol` or that carries the not-normative banner too (DF-12-007).
    `docs/reference/conventions.md` is exempt, because it shows the banners as examples.
  - `docs-nav-subjects` → `vultron.metadata.docs.nav_subjects:main`.
    It fails when a `mkdocs.yml` nav group, at any depth, holds both a `subject: protocol` page and a `subject: implementation` page, naming the group's label trail and the pages of its less numerous subject (DF-11-020).
    It also fails on a nav entry naming a missing file, and when the nav resolves no section or no page (DF-09-009).
  - `docs-level-order` → `vultron.metadata.docs.level_order:main`.
    It fails when a `docs/` page uses a glossary term that a higher-level page declares in `introduces:`, unless the page links that introducing page at or before the first use or the use itself links to the glossary (DF-11-002).
    Working-record pages and pages with no level are skipped, and include fragments are checked at their lowest host's level.
    Pre-existing violations sit in a shrink-only baseline, pinned by key in its test, where each entry names a reason; `--prune-baseline` drops entries that are no longer violations.
  - `docs-site` → `vultron.metadata.docs.site_sync:main` (`--write` also writes the reading-path box fragments under `docs/start/_paths/` and deletes stale ones; `--check` reports both, DF-11-023; it also writes the listing on the cross-tab lookup page `docs/lookup.md` and checks that the home page and every start page link it, DF-11-042; and it writes the Protocol Specification's known-gaps fragment `docs/reference/vultron-spec/_known-gaps.md` from each requirement's coverage state, so a `test/` change alone can make it stale, DF-12-020).
    `--write` regenerates the contents listing of each section landing page whose `index.md` declares `contents: generated`, at any nav depth, from the `mkdocs.yml` nav and each listed page's `description:` frontmatter.
    It also checks that a `contents: routing` index links every member of its section, directly or through a fragment it includes uncut (DF-11-029), and regenerates `docs/includes/stakeholder_types.md` from the page schema (DF-11-011) and `notes/site-coverage-matrix.md` (DF-11-008).
    It regenerates each start page's reading-path listing from the page's `thread:` frontmatter (DF-11-014).
    It writes the Protocol Specification's status box `docs/reference/vultron-spec/_status.md` and one Revision Log status table per draft under `docs/reference/vultron-spec/_drafts/` from the drafts register `docs/reference/vultron-spec/drafts.yaml`, deletes the table of a draft the register no longer holds, and refuses a malformed register or a Revision Log that does not include each draft's table once, newest first, under its own `## Draft N` heading (DOCBW-08-002, DOCBW-08-004, DOCBW-08-005).
    `--check` fails if any committed copy is stale.
  - `drafts-register` → `vultron.metadata.docs.drafts_register:main`.
    `show [--ref REF]` prints the current draft and every released draft with its release tag as JSON, read from the checkout or from a git ref, for the promote and deploy workflows.
    `check-releases` fails when a released entry differs from the register at its release tag, or names an existing tag whose register does not hold it (DOCBW-08-003).
    `release [--release TAG --date YYYY-MM-DD]` fetches the tags and marks the open draft released, with the next release tag and the date of the next scheduled publish that `.github/scripts/release.py next-freeze` predicts, then regenerates the fragments (DOCBW-08-043).
  - `docs-threads` → `vultron.metadata.docs.threads:main`.
    It fails when a start page declares no thread, a thread lists a page twice or a page that is missing, working record, or not a page, or no thread resolves at all (DF-11-016).
  - `docs-thread-order` → `vultron.metadata.docs.thread_order:main`.
    It fails when a thread member, or a fragment it renders, uses a term a later member introduces without linking out for it first (DF-11-024).
    It reuses the `docs-level-order` scan, and its shrink-only baseline is `vultron/metadata/docs/thread_order_baseline.txt`.
  - `docs-withheld` → `vultron.metadata.docs.withheld:main` (a withheld artifact produces no `site/` files), `docs-links` → `vultron.metadata.docs.links:main` (every internal reference in the built `site/` resolves), `docs-path-boxes` → `vultron.metadata.docs.path_boxes:main` (every member page and start page renders its reading-path boxes, DF-11-045), `docs-legacy-urls` → `vultron.metadata.docs.legacy_urls:main` (a URL the site once published still answers)
  - `docs-duplicates` → `vultron.metadata.docs.duplicates:main`.
    It lists paragraphs repeated across `docs/` pages, as exact copies or as drifted copies that share most of their sentences, for `lint-docs` to report as SG-43 findings.
    It is advisory and exits 0 whatever it finds, except that it fails when it resolves no target pages (DF-09-009).
  - `demo-scenarios` → `vultron.metadata.demo_scenarios.sync:main`.
    `--write` regenerates the artifacts derived from the demo scenario registry.
    `--check` verifies those, and also the consumers that are checked rather than generated: the `mkdocs.yml` nav, the `notes/` scenario tables (including their semantic-type columns, resolved from the invariant-harness constants), the `DEMOCI-06-002`/`-003` spec enumerations, and the register of scenarios that are specified but not yet built.
    It also rejects a restated scenario count and a stray `include-markdown` directive.
  - `wire-context` → `vultron.metadata.wire_context.cli:main` (generates the normative JSON-LD `@context` from the wire vocabulary, VM-10-001; `--check` also refuses a wire field with no JSON-LD term that no owner's ratchet in `test/metadata/wire_term_ratchets.py` excuses, VM-10-007)
  - `bundle-fit` → `vultron.metadata.planning.bundle_fit:main` (two-stage issue-bundle selection for the `propose-bundle` skill); `pr-size` → `vultron.metadata.planning.size_bands:main` (the `size:` label band table; `--calibrate` re-runs the band survey over recently merged `main` PRs through `gh`, and reports later bug fixes and heavy review per band, tracing each bug-fix PR with `git blame` in the local clone; the arithmetic is in `vultron.metadata.planning.size_calibration`); `targeted-tests` → `vultron.metadata.planning.targeted_tests:main` (every local test gate, derived from a diff: the first push's gate, each fix commit's, the gate for the conflicted files after a conflict merge, and the base-overlap check; no diff escalates it to the full suite, PAD-18); `prepush-ci-mirror` → `vultron.metadata.planning.ci_mirror:main` (runs, on the branch diff before each push, the CI pull-request checks that answer in seconds to a couple of minutes, running pyright on the branch's changed files only, leaving the suites, the container demos, whole-project pyright, the spec-corpus suite, the guard tests and the site build to CI, with a parity test against `.github/workflows/` and an exclusion reason for every step it skips, PAD-18-021 to PAD-18-023); `pyright-changed` → `vultron.metadata.planning.pyright_changed:main` (pyright on the branch's changed Python files inside `pyrightconfig.json`'s scope, the local type check of `run-linters`, PAD-18-026); `build-context` → `vultron.metadata.planning.build_context:cli` (hands the context `build` loaded forward to the later pipeline phases, as `.claude/pr-context-<branch>.json`; an optimization, never a precondition, and it records facts found rather than the author's reasoning so a fresh reviewer still reviews with a fresh eye, PAD-07-001); `ask-check` → `vultron.metadata.planning.ask_check.cli:cli` (two fresh `claude -p --bare` calls read a question, queue item or group brief before the maintainer answers it: a cold reader with no tools, and a premise checker with read-only repository tools; also run as the `AskUserQuestion` hook in `.claude/settings.json`, and never as a `Stop` hook, since a reply is on screen by then, and a reader that cannot run lets the text through with a warning, #6836); `theme-labels` → `vultron.metadata.planning.theme_labels:main` (reports drift between GitHub's `theme:` labels and the catalog block in `notes/epic-themes.md`, and creates or edits labels with `--apply`; never deletes, PAD-02-019 to PAD-02-021); `theme-fit` → `vultron.metadata.planning.theme_fit:main` (read-only structural theme check over every open Issue, with coherence per Schedule tier and a Markdown report body; PAD-01-002, PAD-01-007, PAD-02-008, PAD-02-014, PAD-02-015, PAD-02-017, PAD-02-018 and PAD-02-028, and the Epic title and body form checks of PAD-02-030, PAD-02-032, PAD-02-034 and PAD-02-038; lists parentless non-Epics as untriaged rather than as findings); `theme-gate` → `vultron.metadata.planning.theme_fit.gate:main` (the create-time check `manage_github_issue.sh` and `create_epic.sh` run: one active theme, a `Theme:` line, and a same-theme parent, and for an Epic a title with no ID or `Epic:` label, a `Design idea:` line, and no body line that restates the title or another line; PAD-02-023, PAD-02-025)
  - `learnings-index` → `vultron.metadata.history.incoming:main` (validates and indexes `plan/incoming/learnings/`)
  - `notes-tracks` → `vultron.metadata.notes.tracks:main` (lists `plan` notes whose tracked issues are all closed, NF-09; advisory, never archives)
  - `export-demo-states` → `vultron.metadata.demo_scenarios.export_states:main`, `export-demo-semantics` → `vultron.metadata.demo_scenarios.export_semantics:main`, `export-demo-tree` → `vultron.metadata.demo_scenarios.export_tree:main` (the protocol state machines, the semantic registry and the scenario tree as JSON under `ui/src/data/`), `export-demo-ledger-types` → `vultron.metadata.demo_scenarios.export_ledger_types:main` (the ledger-line types as TypeScript, `ui/src/data/ledgerTypes.ts`); `export-demo-recordings` → `vultron.demo.recordings.cli:main` (records every scenario's canonical case ledger for `ui/`, run on main by `demo-recordings.yml`); `compare-demo-runs` → `vultron.demo.recordings.compare:main` (records a scenario's run at a pull request's base and at its head and compares the two on their normalized ledgers and their check trees, DEMOCI-11-055; commits nothing, exits 4 on a difference and 3 on an empty scenario set, and takes `--allow-difference` for a `demo-verdict-change` pull request)
  - `spec-retire` → `vultron.metadata.specs.retire:main` (removes a requirement and archives its last text under `plan/retired-specs/`, MS-09-005)
  - `adr-lifecycle-check` → `vultron.metadata.adr.lifecycle:main` (ADR lifecycle epochs, ADR-0120, MS-14)
  - `msm-occasions` → `vultron.metadata.msm.occasions:main` (generates and checks the occasion table and its fragments, ADR-0128, MSM-06-001)
  - `nav-usability` → `vultron.metadata.docs.nav_usability:main` (the scripted stages of the navigation usability test, ADR-0136)
  - `ratchet-owners` → `vultron.metadata.ratchet_owners:main` (ratchet baselines whose `# owner: #N` issue is not open, ARCH-18-004)
  - `ratchet-close-guard` → `vultron.metadata.ratchet_close_guard:main` (fails a pull request whose body closes an issue a non-empty ratchet still names as its owner, ARCH-18-012)
  - `csaf-models` → `vultron.metadata.csaf.regenerate:main` (generates `vultron/core/models/csaf/` from `third_party/csaf/`; `--check` fails when they differ, CSAF-05-003); `csaf-corpus` → `vultron.metadata.csaf.corpus:main` (optional: counts how many of the CSAF TC's test documents in a local `oasis-tcs/csaf` clone the models accept); `csaf-draft-watch` → `vultron.metadata.csaf.draft_watch:main` (the `CSAF Draft Watch` workflow's comparison of the pinned and upstream drafts, CSAF-05-005)
  - `append-history` → `vultron.metadata.history.cli:main`; `show-history` → `vultron.metadata.history.show_history_cli:main`; `backfill-implementation-history` → `vultron.metadata.history.backfill_implementation:main`
- **How entry is selected**: via `[project.scripts]` in `pyproject.toml`; uvicorn deployment (`docker/Dockerfile`) uses `vultron.adapters.driving.fastapi.main:app`.
  The `Makefile` `api_dev` target runs the same app with `--reload` on port 7999 and sets `VULTRON_ACTOR__CASE_ACTOR_SERVICE_URL` to that server.

### 3) Module Boundaries

| Boundary | What belongs here | What must not be here |
|----------|-------------------|------------------------|
| `vultron/core/` | Domain models, ports (Protocol classes), use cases, states, behaviors, services, predicates | FastAPI, wire-format (AS2), adapter or demo imports |
| `vultron/core/predicates/` | Pure predicate functions over domain values (role checks, embargo eligibility, state invariants) | I/O, DataLayer, `behaviors/`, `services/`, `ports/` imports |
| `vultron/core/participants/` | Neutral participant-layer helpers below both `behaviors/` and `use_cases/`; resolves role-based authority (ADR-0088) | `behaviors/`, `use_cases/`, adapter imports |
| `vultron/core/behaviors/` | py_trees trees and nodes, run through `BTBridge` | `use_cases/` imports |
| `vultron/wire/as2/` | AS2 vocabulary (Pydantic models), parser, semantic extractor, factories | Any `vultron/core/` package other than `models/` and `states/`; FastAPI |
| `vultron/wire/csaf/` | The CSAF 2.1 document reader and projection, over the models generated into `vultron/core/models/csaf/` from the pinned local copy of the schemas in `third_party/csaf/` (never hand-edited, ADR-0225) | Any `vultron/core/` package other than `models/` and `states/`; `datamodel-code-generator` (a dev tool, imported only by `vultron/metadata/csaf/`) |
| `vultron/trigger_registry/` | One `TriggerEntry` row per trigger verb | Per-verb behavior (ADR-0110) |
| `vultron/adapters/` | HTTP handlers, SQLite data layer, outbound delivery, CLI, connectors | Core domain logic (no business rules) |
| `vultron/config/` | Configuration models and loading only | Imports from `vultron.adapters` or `vultron.core` |
| `vultron/enums/` | Shared CVD enums usable by `config/` and `core/` | Adapter or wire-specific types |
| `vultron/measure/` | Read-only readers and measures over case-ledger files | Any write to a store, a ledger or a file other than a command's own output (CEH-01-002); being imported by `vultron/core/`, `vultron/wire/` or `vultron/adapters/` (CEH-01-001) |
| `vultron/adapters/connectors/` | Connector plugins, each implementing core ports listed in `CONNECTOR_PORTS` (`base.py`), and the entry-point loader | Being imported by `vultron/core/` (ARCH-05-001); importing from `vultron` anything but its own package, the ports it implements, the core models it translates into (not the hash-chained ledger), the shared errors and the primitives (ARCH-05-002) |
| `vultron/shadow/` | The case shadow tool: reads a case only through a `CaseReader` and the measure layer; the only importer of Streamlit | Importing the outbox, an activity emitter or an HTTP delivery adapter (SHD-01-001); a module under `vultron/adapters/`, since it imports the measure layer (CEH-01-001); a Streamlit import anywhere else in `vultron/` (`test/shadow/test_packaging.py`) |
| `vultron/demo/` | Demo scenarios driven through HTTP triggers | `vultron/bt/` imports (sole permitted exception: `vultron/demo/cli/vultrabot_commands.py`, DC-01-001) |

Enforced by: `test/architecture/test_core_no_adapter_imports.py`, `test/architecture/test_core_no_wire_imports.py`, `test/architecture/test_core_no_demo_imports.py`, `test/architecture/test_wire_core_import_allowlist.py`, `test/architecture/test_behaviors_no_use_case_imports.py`, `test/architecture/test_enums_import_graph.py`, `test/architecture/test_demo_no_bt_imports.py`, `test/architecture/test_trigger_registry_ratchets.py`, `test/architecture/test_measure_layer_boundaries.py`, `test/architecture/test_connector_boundaries.py`, `test/shadow/test_packaging.py`

### 4) Naming and Organization Rules

- **File naming**: `snake_case.py` for modules (e.g., `bt_node.py`, `receive_activity_tree.py`); leading `_` marks package-private modules (e.g., `_inbox.py`, `_entry.py`)
- **Class naming**: `PascalCase`.
  The `as_` prefix marks a wire class only for unpaired AS2 vocabulary (e.g., `as_Activity`, `as_Link`); for the paired domain types, `as_VulnerabilityCase` and `VulnerabilityCase` are the same class (ADR-0099, ARCH-14-001).
- **Domain abbreviation**: `vul` (not `vuln`) for vulnerability; `em` for embargo management; `rm` for report management; `cs` for case state
- **Role enum**: `CvdRole.OBSERVER` (alias `O`, formerly `OTHER`) identifies monitoring participants, in `vultron/enums/roles.py` and `vultron/bt/roles/enums.py`
- **Use-case naming**: trigger use cases are `Svc` + verb + noun + `UseCase` (e.g., `SvcLeaveCaseUseCase`, `SvcEngageCaseUseCase`); received-message use cases end in `ReceivedUseCase` (e.g., `CreateReportReceivedUseCase`); see `vultron/core/AGENTS.md`
- **Directory organization**: by architectural layer (`core/`, `wire/`, `adapters/`) then by CVD domain area within layers
- **Import conventions**: absolute `vultron.*` imports dominate; relative imports appear in some package `__init__.py` files and in the `datalayer_sqlite/` and `trigger_activity_adapter/` subpackages.
  Core must not import from adapters or wire, and split modules re-export from `__init__.py` (CS-18-003).

### 5) Notable New Modules (2026-09 to 2026-10)

| Module | Purpose |
|--------|---------|
| `vultron/trigger_registry/` | `TRIGGER_REGISTRY`, the verb-keyed table that every trigger route, the dispatcher and the ratchets read (ADR-0110) |
| `vultron/core/ports/clock.py` + `vultron/core/behaviors/bridge/act_instant.py` + `vultron/adapters/driven/clock.py` | The act and bookkeeping clock ports, `open_act()` and the `/at` tree-run key, and the system clocks behind the ports (ADR-0176) |
| `vultron/core/ports/trigger_dispatcher.py` + `vultron/core/trigger_dispatcher.py` | One-method `TriggerDispatcher` port and its `RegistryTriggerDispatcher` implementation; replaced the deleted `TriggerService` facade |
| `vultron/adapters/driving/fastapi/trigger_runner.py` | `run_trigger()`, the single call every trigger route makes; it resolves a case-scoped request's `case_id` to the full id, then schedules a drain of the emitting actor's outbox after the use case returns |
| `vultron/adapters/driving/fastapi/actor_reference.py` | `with_full_actor_id()`: a trigger request's actor reference promoted to the actor's full id, by full id or short id, before the use case runs (ADR-0032) |
| `vultron/adapters/driving/fastapi/case_reference.py` | `find_case()`, `require_case_id()`, `with_full_case_id()`: the edge's one lookup of a client's case reference, by full id or short id (ADR-0032) |
| `vultron/core/use_cases/triggers/request_bodies/` | Trigger request-body models; the core `*TriggerRequest` models derive from them and add `actor_id` |
| `vultron/core/behaviors/case/receive_activity_tree.py` + `receive_stages/` + `nodes/intake.py` + `nodes/seen_before.py` | Staged received-side tree factory (door guards → intake → ledger-position answer → clock decisions → precondition guards → commit → effects), its stage builders split by concern (`tree`, `doors`, `decisions`, `guards`, `effects`), the seen-before door that answers a resend from its record, and the intake node that records every admitted activity (ADR-0135, ADR-0154) |
| `vultron/core/behaviors/case/nodes/clock_decision_stage.py` | The clock-decision stage the factory builds from `clock_decisions`: the CASE_MANAGER's expiries, a refused commit logged and passed over (CLP-10-025) |
| `vultron/core/behaviors/case/case_clock_decisions.py` | The clock decisions about the case itself (the embargo end-time check) that every case tree with both door guards, and every case-scoped trigger, runs in that stage (EMB-13-003, BT-15-003) |
| `vultron/core/behaviors/trigger_lookups.py` + `report/nodes/offer_lookup.py` + `case/nodes/reply_position_lookup.py` + `case/nodes/ownership_trigger_lookups.py` + `case/nodes/invite_trigger_lookups.py` | The lookup nodes a trigger tree runs first, ahead of its clock decisions: the executing actor, the case, its CASE_MANAGER, a stored object or report, an Offer's report, a held Invite, a full-case Invite reply's ledger position, an ownership Offer's case and transferee, and what refuses a suggestion or a direct Invite, each miss the trigger's own refusal (BT-25-009) |
| `vultron/core/behaviors/embargo/trigger_lookups.py` + `vultron/core/services/embargo_answer_target.py` | The embargo accept, reject, withdraw and terminate triggers' lookups: the Invite an answer names and which act it is, the embargo a withdrawal leaves, and how a termination ends the embargo, recorded for the tree's fork and its pending-repeat check (BT-25-009) |
| `vultron/core/behaviors/condition_fork.py` + `local_act_keys.py` + `pending_repeat.py` | `fork_on()`: two exclusive arms a condition picks when the tree ticks; `LocalActKeys`: a subtree whose per-act key writes end with its tick; `PendingRepeatNode`: the in-tree answer to a trigger repeated while its ask is pending (BT-25-007, BT-25-011, SYNC-11-002) |
| `vultron/core/behaviors/trigger_role_fork.py` | `by_case_manager_role()` and `skip_at_case_manager()`: the in-tree fork a trigger takes when its act differs at the CASE_MANAGER, shared by the embargo, add-note and direct-invite triggers, so the use case reads no role before the run (BT-25-009) |
| `vultron/adapters/driving/fastapi/routers/demo_triggers/case_authority.py` | `committing_actor_id()`: the edge finds the actor the demo `sync-log-entry` commit runs as (the case's CASE_MANAGER, hosted on this container) and carries it on the core request, because the tree's store follows that actor (BT-05-005, ADR-0032) |
| `vultron/core/models/received_activity_record.py` | The receiver's archive record for one received activity (CLP-10-036) |
| `vultron/core/behaviors/embargo/nodes/relay.py` | The CASE_MANAGER relays an adjudicated embargo proposal as Invites to the other participants (ADR-0113) |
| `vultron/core/services/embargo_lifecycle/` | `EmbargoLifecycle` split into a per-responsibility package (activation, answers, consent, PEC, proposals) |
| `vultron/adapters/driving/fastapi/outbox_lanes.py` | Per-recipient ordered delivery lanes for one actor's outbox (ADR-0112) |
| `vultron/adapters/outbox_sealed_body.py` | Seals the outbound activity JSON at emission so delivery relays it byte for byte (VM-08-003) |
| `vultron/wire/as2/unknown_keys.py` | Inbound unknown-key disposition at the parse edge (MV-11) |
| `vultron/wire/as2/context_agreement.py` | Parse-edge refusal of an activity whose parts' `context` name different cases (HP-08-015); `object_chain` walks an activity's `object` chain |
| `vultron/metadata/specs/kind_classification.py`, `vultron/metadata/specs/yaml_items.py` | MS-12 kind-tree enforcement for `spec-lint`, and the spec-YAML item slicer shared by `scripts/` |
| `vultron/metadata/specs/growth_guard/` | PR-only growth guard: runs a per-item extractor at the merge base and on the working tree and reports only the items the branch added; backs the protocol-coverage (SR-05-005), `missing_story_reference` (MS-12-007), compound-statement (MS-03-007), `verification_debt` (MS-10-016) and untested-edit (SR-05-019, `vultron/metadata/specs/untested_edits.py`) guards |
| `vultron/metadata/specs/rationale.py` | `spec-rationale`: the advisory history-narration and candidate-`adr:`-link worklists (MS-10-015) |
| `vultron/demo/exchange/report_with_embargo_demo.py` + `vultron/demo/helpers/embargo_outcome.py` | Exchange demo where the Reporter proposes embargo terms with the report, and its creation-time embargo checks |

### 5a) Notable New Modules (2026-11)

| Module | Purpose |
|--------|---------|
| `vultron/core/behaviors/case/received_run/` | `run_received_tree()`, which runs a received tree once as the receiving actor and reads the `HandlerResult` from what its nodes declared (`reading.py`, `readers.py`, `doors.py`, `sequence.py`, `lookup.py`); replaced the use-case-side verdict package `_bt_verdict` (ADR-0195) |
| `vultron/core/services/receiving_actor.py` | Whose replica a received message is applied to, one answer shared by the runner and the use cases (BT-17-005, BT-17-009) |
| `vultron/core/behaviors/case/nodes/held_case.py` | The `held_case=` declaration for acts that name their case by reference (`Join`, `Ignore`, `Leave`, the ownership-transfer proposal), refused on the no-case path (AKM-03-004, AKM-03-006) |
| `vultron/core/models/case_reading.py` + `vultron/core/ports/case_reader.py` | `CaseReading` (ledger, citations, inferences, untranslated and unobservable facts, CRD-02-001) and the read-only `CaseReader` port that returns one (ADR-0197) |
| `vultron/shadow/readers/` | The Vultron case reader over a case-ledger file (`vultron_ledger.py`), the live Vultron case reader over a running node, which reads a case once or follows it over the node's ledger event stream (`vultron_node.py`), the server-sent event parser it follows with (`event_stream.py`), the shadow tool's own `CaseFollower` protocol the dashboard follows through (`following.py`), the case reading both readers build (`ledger_reading.py`), `CaseSource` and `select_case_reader` (`selection.py`), and the reader each source reads through as the settings set it up (`configured.py`) |
| `vultron/core/models/type_terms.py` | `type_terms()`: a core reader asks whether a body's `type` names a type, so an AS2 list `type` reads correctly (ADR-0196) |
| `vultron/wire/as2/vocab/extension_activities.py` | Vultron extension activity types, each sent as the list `[own type, AS2 core type]` with a `vultron:` context term (VM-03-005) |
| `vultron/core/behaviors/embargo/nodes/pending_refusal.py`, `proposer_port.py`; `vultron/core/behaviors/status/nodes/target_participant.py` | Nodes that took over work the use cases did: closing the receiver's pending embargo ask on the manager's refusal (formerly a use-case helper; EP-09-018), publishing whose terms an embargo proposal carries for the adjudication (ADR-0093), and the status trees' guard that the receiver holds the target participant |
| `vultron/logging_correlation.py` | `correlation_context()`, `CorrelationFilter` and `CorrelationFormatter`, which put `activity_id` and `actor_id` on log records from context (SL-02-003); the case shadow tool installs it (#3992 tracks the server and demo) |
| `vultron/shadow/log_content/` | The case shadow tool's log records name the case, its tracker reference and the correlation ids, never case content: what is content (`content.py`), the case context (`context.py`), argument and exception rendering (`render.py`), and the log record factory and handler `vultron-shadow` installs (`records.py`) (VSD-01-003) |
| `vultron/config/secrets.py`, `env_names.py`, `model_walk.py`, `vince.py` | Type-declared secret settings refused from config files, the setting-to-variable name rule, the settings-model walk both use, and `VinceConfig` |
| `vultron/measure/baselines/values.py` | Each vendor's expected desiderata values from any point of a joint walk, and a step's expected change (ADR-0182) |
| `vultron/metadata/text_cache.py`, `vultron/metadata/pin_record.py`, `vultron/metadata/wire_context/pin.py` | The on-disk parse cache shared across processes (#5880); the pin-record shape shared by `third_party/csaf/` and `third_party/jsonld/`; the JSON-LD context pin reader and term lister |
| `.github/scripts/frozen_draft.py`, `serve_frozen_drafts.py`, `github_releases.py` + `.github/actions/serve-frozen-drafts/` + `.github/workflows/publish_after_release.yml` | Build and verify a released Protocol Specification draft's frozen-pages archive, serve each released archive into the built site, read GitHub Release state for the promote, and publish the site once a release is published (ADR-0188, DOCBW-06-032, DOCBW-08) |

### 5b) Notable New Modules (2026-11-16 to 2026-12-11)

| Module | Purpose |
|--------|---------|
| `vultron/measure/sequences/`, `scoring/`, `preferences/`, `standing/`, `profiles/`, `fragments.py` | The measure layers above the event history: per-vendor case-state sequences, desiderata scores, path-preference counts, a case's standing, benchmark profiles, and the shared generated-fragments command (see the `vultron/measure/` row above) |
| `vultron/shadow/dashboard/`, `analysis.py`, `hindsight.py` | The case shadow tool's Streamlit page, the standing record it shows, and each narrative line's hindsight mark (ADR-0192, ADR-0235) |
| `vultron/config/shadow.py` | `ShadowConfig`: the shadow's case source settings and the thresholds of its outlive and extension goals |
| `vultron/adapters/inbox_holding/` | Routes a delivery as received, references resolved and inline objects kept as sent, and holds it for replay; ingress writes nothing to the receiver's store (ADR-0224, IO-03-004, DL-06-006) |
| `vultron/wire/as2/embedded_acts.py`, `vultron/adapters/carried_object_index.py` | The acts a body embeds, each verified by its own author's key, and where each signed version of another author's object sits in a held body (ADR-0222, SIG-01-004) |
| `vultron/core/models/package_identifiers.py` | The one definition of a valid PURL and a canonical VERS range, used by the product field types (CM-36-003) |
| `vultron/metadata/ontology/` | The generated ontology layers and their `ontology` command (ADR-0238) |
| `vultron/metadata/vince_data/` | The committed-VINCE-data check, the synthetic fixture generator and the sanitizer (VSD-02, ADR-0189) |
| `vultron/metadata/size_budgets.py` + `test/architecture/test_module_size_ratchet.py` + `test/architecture/_oversize_modules.py` | The CS-18 module-size ratchet: a baseline of modules already over 500 lines that only shrinks and may not grow, owned by #7026, plus a pinned exemption set (CS-18-001, CS-18-005) |

### 6) Evidence

- `vultron/` directory listing
- `pyproject.toml` `[project.scripts]`
- `vultron/core/AGENTS.md`
- `vultron/trigger_registry/__init__.py`
- `notes/architecture-hexagonal.md`
- `vultron/core/behaviors/AGENTS.md`
- `AGENTS.md`
- `Makefile`
- `ui/AGENTS.md`
- `test/architecture/test_core_no_adapter_imports.py`
- `test/architecture/test_wire_core_import_allowlist.py`
- `test/architecture/test_connector_boundaries.py`
- `third_party/README.md`
- `vultron/core/behaviors/case/received_run/__init__.py`
- `vultron/shadow/__init__.py`
- `vultron/measure/__init__.py`
- `vultron/shadow/dashboard/__init__.py`
- `vultron/metadata/size_budgets.py`
