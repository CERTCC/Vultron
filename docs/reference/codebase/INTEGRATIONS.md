---
stakeholder_type: [project-contributor]
---

# External Integrations

## Core Sections (Required)

### 1) Integration Inventory

| System | Type | Purpose | Auth model | Criticality | Evidence |
|--------|------|---------|------------|-------------|----------|
| SQLite (via SQLModel/SQLAlchemy) | Database | Persistent storage for domain objects, received-activity archive, inbox/outbox queues, and inbox/outbox dead-letter stores | None (local file or `:memory:`) | High | `vultron/adapters/driven/datalayer_sqlite/` |
| Peer Vultron actors (HTTP/AS2) | Outbound HTTP API | ActivityStreams 2.0 message delivery to other actors' inboxes | None implemented. ADR-0164 (`accepted-provisional`) puts an object-level proof (FEP-8b32, `eddsa-jcs-2022`, seeded Ed25519 keys) inside every sent activity and defers HTTP Signatures to productionization (#1184); the `prod_http_delivery.py` stub docstring still describes HTTP Signatures (OX-10-004) | High | `vultron/adapters/driven/prod_http_delivery.py`, `vultron/adapters/driven/demo_http_delivery.py` |
| ActivityPub / AS2 (inbound) | Inbound HTTP | Receive CVD coordination activities at `POST /actors/{actor_id}/inbox` | ADR-0164 object proofs: the inbox verifies each body's FEP-8b32 proof by the key its author's profile publishes, before it parses the body, and refuses a missing or invalid proof with 422; keys are seeded and make no security claim (#1184); the shared-inbox stub (OX-11-001 to OX-11-004) still plans signature validation | High | `vultron/adapters/driving/fastapi/inbox_verification.py`, `vultron/adapters/driving/fastapi/routers/actors/_inbox.py`, `vultron/adapters/driving/shared_inbox.py`, `test/adapters/driving/fastapi/test_signed_delivery_refusal.py` |
| Object fetch from case hosts and actor profiles | Outbound HTTP API | A replica that lacks an object a received activity names fetches it from the case's CASE_MANAGER at `GET {host}/cases/{case key}/objects?object_id=…` (AKM-05-006, AKM-05-007), and the verification-key resolver fetches `{actor}/profile` (AR-10-001, SIG-02-001) | None: the request names the fetching actor in a requester header, which the case host trusts as a claim and checks against its active participants; HTTP-level request authentication is #509 | High | `vultron/adapters/driven/http_object_fetch.py`, `vultron/adapters/driven/http_actor_profile_fetch.py`, `vultron/adapters/driving/fastapi/routers/actors/_case_object.py` |
| Dedicated CaseActor service | Outbound HTTP API | A case proposal goes to the CaseActor at `{case_actor_service_url}/actors/case-actor`, one per container (CP-04-005, CP-08-001) | None (as for peer actors) | High | `vultron/config/actor.py`, `docker/docker-compose-multi-actor.yml` |
| Outside systems (VINCE) | Connector adapter | Implement the core ports for outside systems, today the read-only `CaseReader`, which returns one case as a case reading; plugins are discovered through the `vultron.connectors` entry-point group | The VINCE API token, `VULTRON_VINCE__API_TOKEN`, a `SecretStr` read only from the environment (`vultron/config/vince.py`, VSD-01-004); the VINCE translation turns one case's API records into a case reading by the crosswalk (`translate_case`, #6444); the VINCE case reader (`VinceCaseReader`, #5963) fetches them with one `GET` per per-case read below `case/<vuid>/`, sending the token as `Authorization: Token <key>` only over `https` or to a loopback host, makes one attempt per read and raises a named `VinceReadError` subclass on an auth, rate-limit, not-found or unreachable failure; it is declared as the `vince` entry point in `pyproject.toml` | Low | `vultron/adapters/connectors/vince/`, `vultron/adapters/connectors/vince/reader.py`, `vultron/adapters/connectors/loader.py`, `vultron/config/vince.py` |
| Running Vultron node (case shadow tool) | Inbound HTTP read, demo-only | The live Vultron case reader reads one case from a node in prototype run mode through the CASE_MANAGER's demo case-ledger endpoints: once through `GET {node}/actors/{actor}/demo/cases/{case}/log?format=ndjson`, or followed through the server-sent event stream beside it (`/log/stream`), which re-reads the actor's store on `VULTRON_SERVER__LEDGER_STREAM_POLL_SECONDS` | None (demo routes, mounted only in `PROTOTYPE` mode) | Low | `vultron/shadow/readers/vultron_node.py`, `vultron/shadow/readers/event_stream.py`, `vultron/adapters/driving/fastapi/ledger_stream.py` |
| Docker Compose (multi-actor demo) | Orchestration | Stands up multiple actor containers sharing an AS2 network for the end-to-end demo | None (local demo) | Low | `docker/docker-compose-multi-actor.yml`, `docker/demo-entrypoint.sh` |
| GitHub Pages | Static hosting | Publishes the MkDocs site from `publish-YYYY-MM-DD.N` tags on weekday mornings, on demand, and once a GitHub Release is published; every publish serves each released Protocol Specification draft's frozen pages at `spec/draft-N/` (ADR-0171, ADR-0188, DOCBW-06-032) | GitHub Actions token | Low | `.github/workflows/deploy_site.yml`, `.github/workflows/publish_after_release.yml`, `.github/scripts/serve_frozen_drafts.py` |
| GitHub Releases | Release hosting | A maintainer-started promote tags a publish with the next `vYYYY.M.P` and opens a draft release, attaching a released draft's frozen-pages archive and its SHA-256 manifest; the maintainer publishes it (DOCBW-07, DOCBW-08-021 to DOCBW-08-023) | GitHub Actions token | Low | `.github/workflows/promote_release.yml`, `.github/scripts/release.py`, `.github/scripts/frozen_draft.py`, `.github/scripts/github_releases.py` |
| `oasis-tcs/csaf` (CSAF 2.1 draft) | Upstream repository, read by CI | A weekday job checks it out at the pinned commit and at its head, and opens one issue when the draft moves to a new OASIS stage or changes what the CSAF models depend on (CSAF-05-005); nothing at runtime reads it | None (public, read-only checkout) | Low | `.github/workflows/csaf-draft-watch.yml`, `vultron/metadata/csaf/draft_watch/` |

### 2) Data Stores

| Store | Role | Access layer | Key risk | Evidence |
|-------|------|--------------|----------|----------|
| SQLite (one file per actor, or `:memory:`) | Per-actor activity store: each hosted actor gets its own store holding only that actor's knowledge (ADR-0073) | `SqliteDataLayer` in `vultron/adapters/driven/datalayer_sqlite/`, resolved per actor by `get_datalayer(actor_id)` | Single-process SQLite has no concurrent multi-writer support and is not suitable for multi-node deployment without migration; there is no migration path from a pre-ADR-0073 shared store | `vultron/adapters/driven/datalayer_sqlite/schema.py`, `vultron/adapters/driven/datalayer.py` |
| In-memory (tests) | Isolated per-test data store | `reset_datalayer()` + `sqlite:///:memory:` | None (intended ephemeral use) | `test/conftest.py` |

### 3) Secrets and Credentials Handling

- **Credential sources**: `VULTRON_CONFIG` YAML file and/or `VULTRON_`-prefixed environment variables; only `PROJECT_NAME` is documented in `.env.example`.
  The one credential setting today is `VULTRON_VINCE__API_TOKEN`; a setting typed as a pydantic secret is read only from the environment, and a config file that names one is refused at load (`vultron/config/secrets.py`, VSD-01-004, SHD-02-003)
- **Hardcoding checks**: no hardcoded credentials observed in source; the database URL is injected via config
- **Rotation or lifecycle notes**: no secrets manager integration observed.
  ADR-0164 computes each prototype actor's signing key from a fixed seed, which makes no security claim; production key generation, private-key storage and rotation are deferred to #1184.
  Seeded keys are computed by `vultron/wire/as2/signing.py`, which publishes each hosted actor's key on its profile and signs what each outbox seals; production keys are not implemented.

### 4) Reliability and Failure Behavior

- **Per-recipient retry**: `HttpDeliveryAdapter` in `vultron/adapters/driven/http_delivery.py` retries 5xx and network errors with exponential backoff (`DEFAULT_MAX_RETRIES`, `DEFAULT_INITIAL_DELAY`, `DEFAULT_BACKOFF_MULTIPLIER`, `DEFAULT_MAX_DELAY`; SYNC-05-001, SYNC-05-002).
  A 4xx response is terminal and raises `DeliveryError` at once without consuming retries (OX-13-005).
- **Position statements**: each hosted participant sends `Read(<case>/ledger)` stating its tail for each case it holds after every restart, so a lost last entry is replayed (SYNC-17-007; `ledger_position_statements.py`).
  It repeats every `LedgerConfig.position_statement_interval_seconds`, which defaults to `None` (off).
  A participant also sends one when a case copy first seeds its replica, naming the copy's position, so the CASE_MANAGER can resend an Invite the participant dropped before the copy arrived (SYNC-17-008; `StateSeededLedgerPositionNode` in `case_copy.py`).
- **Unanswered-Invite resend (CASE_MANAGER)**: when a participant states a position its ledger holds, the CASE_MANAGER requeues the sealed body of each Invite that participant still owes an answer to, through `SyncActivityPort.resend_sealed_activity` (SYNC-20; `ResendOwedInvitesNode` in `sync/nodes/invite_resend.py`).
  The cooldown per Invite and participant starts at `LedgerConfig.invite_resend_cooldown_seconds` (30 s) and doubles per resend up to `LedgerConfig.invite_resend_max_cooldown_seconds` (600 s).
- **Total-attempt bound (outbox)**: `outbox_handler/bookkeeping.py` counts cumulative attempts per activity across drain passes and moves an activity to the outbox dead-letter store at `MAX_TOTAL_ATTEMPTS` (ADR-0066, OX-13-002; `vultron/adapters/outbox_dead_letter.py`).
- **Total-attempt bound (inbox)**: `run_inbox_pipeline` (`inbox_orchestration/pipeline.py`) counts cumulative processing attempts per activity it replays from the inbox queue using the same `QueueAttemptEntry` table and moves an exhausted item to the inbox dead-letter store after `AppConfig.max_inbox_retry_attempts` attempts (IE-06-004; `InboxDeadLetterEntry` in `vultron/adapters/outbox_dead_letter.py`).
  Each attempt commits as one DataLayer transaction (IE-06-005), and the app lifespan replays every hosted actor's queue once at startup (IE-06-006; `inbox_startup_replay.py`).
  Before that queue replay, it runs again every received record a stopped run left in holding (IE-06-014; `rerun_left_in_holding`).
  Each re-run is counted against the inbox retry budget before it starts, so a record whose budget is spent is dead-lettered and not run again (IE-06-015).
- **Ordering**: delivery is per recipient in enqueue order, with one drain per actor (ADR-0112, `outbox_lanes.py`); the outbound body is the sealed JSON stored at emission (`vultron/adapters/outbox_sealed_body.py`).
- **Object fetch**: `vultron/adapters/driven/http_retry.py` is the one bounded exponential-backoff loop for delivery and object fetch; a 4xx answer ends either at once (`TerminalAttemptError`, OX-13-005), and running out of attempts raises `RetriesExhaustedError`.
  An object fetch makes up to `AppConfig.max_object_fetch_attempts` (3) attempts of `object_fetch_timeout_seconds` (30 s) each, and the waiting activity goes on without the object when they fail (AKM-05-008).
  The fetch of the profile that lists a proof's key runs before the sender is verified, so it is one attempt of `verification_key_fetch_timeout_seconds` (5 s), with no retry (SIG-02-001).
- **Timeout policy**: outbound HTTP requests use `DEFAULT_DELIVERY_TIMEOUT` (30 s) unless the adapter is constructed with another value
- **Circuit-breaker or fallback**: not observed

### 5) Observability for Integrations

- **Logging around external calls**: `logging.getLogger(__name__)` is used throughout; delivery success logs at INFO, retries at WARNING and terminal failures at ERROR in `http_delivery.py`
- **Metrics/tracing**: no dedicated metrics or distributed tracing framework observed (no Prometheus, OpenTelemetry, Datadog)
- **Correlation ids**: `vultron/logging_correlation.py` defines the context, filter and formatter that put `activity_id` and `actor_id` on every record inside a processing boundary (SL-02-003). The case shadow tool installs it and enters it per ledger entry (`vultron/shadow/log_content/`); the server, the demo and their boundaries do not yet (#3992), so their log lines still carry no correlation ids
- **Missing visibility gaps**: no health-check metrics for outbound delivery failures beyond the dead-letter store

### 6) Evidence

- `vultron/adapters/driven/datalayer_sqlite/`
- `vultron/adapters/driven/http_delivery.py`
- `vultron/adapters/driven/prod_http_delivery.py` (stub — not yet implemented)
- `vultron/adapters/driven/demo_http_delivery.py`
- `vultron/adapters/driving/fastapi/outbox_handler/`
- `vultron/adapters/driving/fastapi/outbox_lanes.py`
- `vultron/adapters/outbox_dead_letter.py`
- `vultron/adapters/outbox_sealed_body.py`
- `vultron/adapters/driving/shared_inbox.py` (stub — not yet implemented)
- `vultron/adapters/driving/fastapi/routers/actors/_routes/`
- `vultron/adapters/connectors/vince/reader.py`
- `vultron/adapters/driven/http_object_fetch.py`
- `vultron/adapters/driven/http_retry.py`
- `vultron/adapters/driving/fastapi/routers/actors/_case_object.py`
- `vultron/shadow/readers/vultron_node.py`
- `vultron/config/app.py`
- `vultron/adapters/connectors/loader.py`
- `.github/workflows/deploy_site.yml`
- `.env.example`
- `vultron/config/actor.py`
- `vultron/config/vince.py`
- `vultron/config/secrets.py`
- `vultron/logging_correlation.py`
- `.github/workflows/promote_release.yml`
- `.github/workflows/publish_after_release.yml`
- `docs/adr/0164-actors-sign-content-with-object-level-proofs-from-seeded-keys.md`
