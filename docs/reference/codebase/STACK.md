---
stakeholder_type: [project-contributor]
---

# Technology Stack

## Core Sections (Required)

### 1) Runtime Summary

| Area | Value | Evidence |
|------|-------|----------|
| Primary language | Python 3.14+ | `pyproject.toml` `requires-python = ">=3.14"` |
| Runtime version (CI) | Python 3.14 | `.github/actions/setup-python-uv/action.yml` (default: `"3.14"`) |
| Package manager | uv (CI syncs with `--dev --frozen`) | `Makefile`, `uv.lock`, `.github/actions/setup-python-uv/action.yml` |
| Build system | setuptools + setuptools-scm | `pyproject.toml` `[build-system]` |
| Version source | git tags, three-component `N.N.N` with optional `v` prefix and no pre-release suffix (ADR-0006); `git describe` matches `v[0-9]*`; fallback `0.0.0+dev`; written to `vultron/_version.py` | `pyproject.toml` `[tool.setuptools_scm]` |

### 2) Production Frameworks and Dependencies

| Dependency | Version | Role in system | Evidence |
|------------|---------|----------------|----------|
| FastAPI | >=0.141.1 | HTTP API server (driving adapter) | `pyproject.toml` |
| Pydantic v2 | ==2.14.4 | Data validation; domain + wire models | `pyproject.toml` |
| email-validator | via `pydantic[email]` (`uv.lock` resolves the version) | `EmailStr` fields of the CSAF 2.1 models generated from the pinned local copy of the schemas (CSAF-05-002) | `pyproject.toml`, `vultron/core/models/csaf/` |
| pydantic-settings | >=2.15.0 | Layered settings (YAML, env, defaults) | `pyproject.toml`, `vultron/config/app.py` |
| SQLModel | >=0.0.39 | SQLite-backed data layer (ORM/schema) | `pyproject.toml` |
| uvicorn | >=0.52.3 | ASGI server for FastAPI | `pyproject.toml`, `docker/Dockerfile` |
| py-trees | >=2.6.0 | Behavior tree engine for `vultron/core/behaviors/` | `pyproject.toml` |
| networkx | >=3.5 | Graphs in the legacy BT simulator, the case-state hypercube and the spec registry | `vultron/bt/base/bt_node.py`, `vultron/core/case_states/hypercube/`, `vultron/metadata/specs/registry.py` |
| transitions | >=0.9.3 | State machine definitions (EM, RM, CS, PEC) | `vultron/core/states/` |
| pandas | >=3.0.5 | Tabular case-state analysis and the legacy simulator demo | `vultron/core/case_states/hypercube/`, `vultron/bt/base/demo/cvd.py` |
| scipy | >=1.18.0 | Never imported directly: networkx computes `nx.pagerank()` with it, which the case-state hypercube model calls | `pyproject.toml`, `vultron/core/case_states/hypercube/model.py` |
| PyYAML | >=6.0 | YAML config + spec file parsing | `pyproject.toml` |
| python-frontmatter | >=1.3.0 | YAML frontmatter in Markdown notes, ADRs and docs pages | `vultron/metadata/` |
| pathspec | >=0.12.1 | Glob matching for docs page-schema and What's New tooling | `vultron/metadata/docs/page_schema/working_record.py`, `vultron/metadata/docs/whats_new.py` |
| isodate | >=0.7.2 | ISO 8601 duration/date parsing | `pyproject.toml` |
| click | >=8.4.2 | CLI entry points | `vultron/demo/cli/` |
| cryptography | >=50.0.2 | Ed25519 signing and verification of object integrity proofs (ADR-0164); imported only by the signing module | `vultron/wire/as2/signing.py` |
| rfc8785 | >=0.1.4 | RFC 8785 JSON canonicalization for `eddsa-jcs-2022` proofs | `vultron/wire/as2/signing.py` |
| base58 | >=2.1.1 | Multibase base58btc for `Multikey` values and `proofValue` | `vultron/wire/as2/signing.py` |
| streamlit | >=1.67.0 | The case shadow tool's dashboard page (ADR-0192); imported only under `vultron/shadow/dashboard/`, and its page tests run Streamlit's `AppTest` | `vultron/shadow/dashboard/app.py`, `test/shadow/dashboard/page/conftest.py` |
| packageurl-python / univers | >=0.17.6 / >=32.0.1 | Validate a product's Package URL (ECMA-427) and canonical VERS range, the CSAF 2.1 mandatory tests 6.1.13 and 6.1.50 (CM-36-003); imported only by one core models module | `vultron/core/models/package_identifiers.py` |
| httpx2 | unpinned (`uv.lock` resolves the version) | Async HTTP client for outbound delivery, imported as `httpx` | `vultron/adapters/driven/http_delivery.py` |
| mkdocs + mkdocs-material | >=1.6.1 / >=9.7.7 | Documentation site generation | `pyproject.toml`, `mkdocs.yml` |
| mkdocs plugins | `mkdocstrings`, `mkdocstrings-python`, `mkdocs-autorefs`, `mkdocs-include-markdown-plugin`, `mkdocs-redirects`, `mkdocs-print-site-plugin`, `markdown-exec` | API docs, include fragments, redirects, executable blocks | `pyproject.toml`, `mkdocs.yml` |

The docs toolchain is declared as a production dependency, not a dev group.

The `ui/` visualization demo is a separate Node toolchain (ADR-0104): React 19, TypeScript (in `strict` mode) and Vite, with Vitest for unit tests, locked by `ui/package-lock.json`.
CI lints, tests and builds it on Node 22 in `.github/workflows/ui.yml`, path-filtered to `ui/**` and to the Python sources of the artifacts it imports.
It has no backend; it reads JSON and TypeScript exported from the Python side (`export-demo-states`, `export-demo-semantics`, `export-demo-tree`, `export-demo-ledger-types`, `export-demo-recordings`) under `ui/src/data/` and `ui/src/recordings/`.

### 3) Development Toolchain

| Tool | Purpose | Evidence |
|------|---------|----------|
| ruff | Linter, formatter and import sorter (>=0.16.9; line-length 79, max complexity 10; ADR-0221). Replaced black, flake8 and isort; scope is declared in `[tool.ruff]`, so every caller runs it bare. `[tool.ruff.per-file-target-version]` holds the scripts that run on another `python3` to that interpreter's syntax (`.github/scripts/**` at `py312`, the codebase scan at `py38`, two host-side scripts at `py39`), so the `py314` formatter never writes PEP 758 `except A, B:` into them | `pyproject.toml` `[tool.ruff]`, `[dependency-groups].dev` |
| pyright | The only static type checker (>=1.1.411, `basic` mode) over `vultron` and `test`: on the branch's changed files locally through `pyright-changed` (PAD-18-026), on the whole project in CI (PAD-18-027) | `pyrightconfig.json`, `[dependency-groups].dev` |
| pre-commit | Git hook runner (>=4.6.2); hooks include codespell, actionlint, markdownlint-cli2, frontmatter validators, generated-artifact sync checks, ruff and spec-lint | `.pre-commit-config.yaml`, `[dependency-groups].dev` |
| codespell | Spelling floor for docs (en-GB to en-US only) | `pyproject.toml` `[tool.codespell]`, `.pre-commit-config.yaml` |
| pytest | Test runner (>=9.1.1,<9.2; the cap keeps `xdist_group` marks working, #6181) | `pyproject.toml` `[dependency-groups].dev` |
| pytest-timeout | Per-test timeout (30 s unit tier, raised from 5 s in #2270; 120 s integration tier, #5188) | `pyproject.toml` `[tool.pytest.ini_options]`, `test/conftest.py` |
| pytest-xdist | Parallel test execution (>=3.8.0) | `[dependency-groups].dev` |
| pandas-stubs / types-networkx / types-pyyaml | Type stubs for third-party deps | `[dependency-groups].dev` |
| graphifyy | Codebase knowledge-graph tooling (>=0.9.43) | `[dependency-groups].dev` |
| datamodel-code-generator | Generates the CSAF 2.1 models in `vultron/core/models/csaf/` from the pinned local copy of the schemas (==0.90.0, exact, because a test compares the committed models with a fresh generation byte for byte, CSAF-05-003); run `uv run csaf-models` | `[dependency-groups].dev`, `vultron/metadata/csaf/regenerate.py` |
| rdflib | Builds and checks the generated ontology layers under `ontology/` (>=7.6.0; ADR-0238). It is in the `ontology` group, which a plain `uv sync` leaves out, so no deployed image carries it; tests, CI and the dev container install the group by name, and only `vultron/metadata/ontology/` may import it (IMPLTS-06-003) | `[dependency-groups].ontology`, `vultron/metadata/ontology/` |
| markdownlint-cli2 | Markdown linting (not a Python dependency) | `mdlint.sh`, `.markdownlint-cli2.yaml`, `Makefile` |

### 4) Key Commands

```bash
# Install all deps (including dev, and the ontology group's rdflib)
uv sync --dev --group ontology

# Run unit tests (default — integration and ci_only tests excluded)
uv run pytest --tb=short

# Run ALL tests (unit, integration and ci_only) on xdist workers. CI runs this command as
# parallel parts, each over a disjoint slice of test/ (TB-11-002). Reference
# only: no local gate runs it (PAD-18-003, PAD-18-008, PAD-18-015). The gate
# an agent runs is `targeted-tests` — see docs/reference/codebase/TESTING.md.
uv run python .agents/skills/shared/run-heavy.py uv run pytest -m "" -n auto --tb=short

# Format and lint (ruff takes no path arguments)
uv run ruff format
uv run ruff check

# Type-check the branch's changed files (the whole project is CI's, PAD-18-027)
uv run pyright-changed

# Regenerate the CSAF 2.1 models from the pinned local copy (--check to compare)
uv run csaf-models

# Check the generated ontology layers under ontology/ (--write to regenerate)
uv run --group ontology ontology --check

# Build package
uv build

# Serve docs locally
uv run mkdocs serve

# Spec registry: map first, then targeted LLM-friendly JSON
PYTHONPATH= uv run spec-dump --index
PYTHONPATH= uv run spec-dump --topic CS --text
```

### 5) Environment and Config

- Config sources, in precedence order: the YAML file named by `VULTRON_CONFIG` (default `config.yaml`), then `VULTRON_`-prefixed environment variables with `__` as the nested delimiter, then Pydantic defaults.
  `config.example.yaml` is the committed example.
- Environment variables (most are documented in the `vultron/config/__init__.py` docstring; the rest are read from the field docstrings in `vultron/config/app.py`, `vultron/config/actor.py` and `vultron/config/ledger.py`):
  - `VULTRON_CONFIG` — path to the YAML config file; a set-but-missing path raises an error.
  - `VULTRON_SERVER__BASE_URL`, `VULTRON_SERVER__LOG_LEVEL`, `VULTRON_SERVER__LEDGER_STREAM_POLL_SECONDS` — server settings.
  - `VULTRON_DATABASE__DB_URL` — SQLite URL (tests force `sqlite:///:memory:`).
  - `VULTRON_MODE` — runtime mode (`RunMode`, default `PROTOTYPE`).
  - `VULTRON_MAX_INBOX_RETRY_ATTEMPTS` (12), `VULTRON_PRE_BOOTSTRAP_QUEUE_TIMEOUT_SECONDS` (300), `VULTRON_MAX_OBJECT_FETCH_ATTEMPTS` (3), `VULTRON_OBJECT_FETCH_TIMEOUT_SECONDS` (30) and `VULTRON_VERIFICATION_KEY_FETCH_TIMEOUT_SECONDS` (5) — the top-level `AppConfig` bounds: inbox attempts before dead-letter (IE-06-004), how long a pre-bootstrap inbox queue is held (CBT-03-003), and the attempts and timeouts of an object fetch (AKM-05-008) and of the one verification-key fetch (SIG-02-001) (`vultron/config/app.py`).
  - `VULTRON_ACTOR__CASE_ACTOR_SERVICE_URL` — base URL of the dedicated CaseActor service; unset by default, and the nodes that send a case proposal fail rather than guess one (CP-08-001, `vultron/config/actor.py`).
    The `Makefile` `api_dev` target and `docker/docker-compose.yml` set it to the server's own `http://localhost:7999/api/v2`; `docker/docker-compose-multi-actor.yml` points it at the `case-actor` container.
  - `VULTRON_LEDGER__CLOCK_SKEW_TOLERANCE_SECONDS`, `VULTRON_LEDGER__FUTURE_TOLERANCE_SECONDS`, `VULTRON_LEDGER__STALENESS_WINDOW_DAYS` — ledger timestamp tolerances (`vultron/config/ledger.py`).
  - `VULTRON_LEDGER__POSITION_STATEMENT_INTERVAL_SECONDS` (off by default), `VULTRON_LEDGER__INVITE_RESEND_COOLDOWN_SECONDS` (30 s), `VULTRON_LEDGER__INVITE_RESEND_MAX_COOLDOWN_SECONDS` (600 s) — the participant position-statement interval and the CASE_MANAGER unanswered-Invite resend cooldown (SYNC-17-011, SYNC-20-005).
  - `VULTRON_VINCE__BASE_URL`, `VULTRON_VINCE__API_TOKEN` — the VINCE API endpoint and credential the shadow's VINCE connector reads (`vultron/config/vince.py`).
    The VINCE case reader needs the base URL to be the VINCE Comm API root, ending in `/api`, and refuses a read otherwise.
    It also refuses an `http` base URL whose host is not loopback (`localhost`, 127.0.0.0/8 or `::1`), and it ignores environment proxies for an `http` read, so the credential never crosses a network in cleartext.
    The credential is a `SecretStr` read only from the environment: a config file that names it is refused at load, and pydantic does not append the input to a config validation error (`hide_input_in_errors`; VSD-01-004, VSD-01-005).
  - `VULTRON_SHADOW__CONNECTOR`, `VULTRON_SHADOW__LEDGER_DIR`, `VULTRON_SHADOW__NODE_URL`, `VULTRON_SHADOW__NODE_ACTOR_ID`, `VULTRON_SHADOW__OUTLIVE_ALLOWANCE`, `VULTRON_SHADOW__SMALL_EXTENSION_SHARE`, `VULTRON_SHADOW__EXTENSION_QUORUM_SHARE` — which case reader the case shadow tool reads through, and the thresholds its outlive and extension goals use (CEH-08-006, CEH-09-030; `vultron/config/shadow.py`).
    The `shadow` service of `docker/docker-compose.yml` passes them through, and sets `VULTRON_SHADOW__LEDGER_DIR` to the recorded demo cases under `ui/src/recordings`.
- Secret settings are declared by type alone: any field typed `SecretStr`, `SecretBytes` or `Secret[...]` is found by `secret_setting_paths()` in `vultron/config/secrets.py`, and the YAML source refuses a file that names one (SHD-02-003).
  `vultron/config/env_names.py` derives each setting's `VULTRON_` variable name from its key path (CFG-03-001, CFG-03-002), and `vultron/config/model_walk.py` walks a settings model's sections and leaf fields for both.
- `XDG_CACHE_HOME` (default `~/.cache`): the spec-marker reader and the test-file import index (`targeted-tests`, `spec-backstop`) cache their parse of each test file in `$XDG_CACHE_HOME/vultron/`, keyed by the text's SHA-256 and the reader's code version, so every pytest worker and tool run shares one parse (`vultron/metadata/text_cache.py`, #5880).
- `VULTRON_ASK_CHECK_SKIP`: when set, the `ask-check` hooks in `.claude/settings.json` do nothing; the check's own `claude -p` calls set it, so a check never checks itself (`vultron/metadata/planning/ask_check/`, #6836).
- `.env.example` documents only `PROJECT_NAME` (default `vultron`), which the Docker Compose files use for image names.
- Deployment/runtime constraints: Python 3.14+; runs via uvicorn as the ASGI app `vultron.adapters.driving.fastapi.main:app`.
- Containerized multi-actor demo: `docker/docker-compose.yml` and `docker/docker-compose-multi-actor.yml` (single Dockerfile at `docker/Dockerfile`, entrypoint `docker/demo-entrypoint.sh`, seed configs under `docker/seed-configs/`), used by the `demo-integration.yml` CI workflow.
  The codebase scan's "No containerization configs detected" is a false negative, because it does not scan the `docker/` subdirectory.
- Case shadow tool image: the `shadow` stage of `docker/Dockerfile` and the `shadow` service of `docker/docker-compose.yml`; the `shadow-image.yml` CI workflow builds it, searches every layer for a marker credential, starts the service, and checks that its live reader reads a case off the demo stack's `case-actor` node.

### 6) Evidence

- `pyproject.toml`
- `uv.lock`
- `pyrightconfig.json`
- `.pre-commit-config.yaml`
- `.env.example`
- `config.example.yaml`
- `vultron/config/__init__.py`
- `vultron/config/app.py`
- `vultron/config/actor.py`
- `vultron/config/ledger.py`
- `vultron/config/vince.py`
- `vultron/config/shadow.py`
- `vultron/core/models/package_identifiers.py`
- `vultron/config/secrets.py`
- `vultron/config/env_names.py`
- `vultron/metadata/text_cache.py`
- `ui/package.json`
- `.github/workflows/ui.yml`
- `.github/actions/setup-python-uv/action.yml`
- `.github/workflows/python-app.yml`
- `docker/Dockerfile`
- `Makefile`
