---
stakeholder_type: [project-contributor]
---

# Architecture

## Core Sections (Required)

### 1) Architectural Style

- **Primary style**: Hexagonal Architecture (Ports and Adapters) with an explicit wire-format layer
- **Why this classification**: Core domain logic is isolated behind Protocol-typed ports.
  Driving adapters (FastAPI HTTP routes, the CLI) call into the core through dispatcher ports; driven adapters (SQLite, outbound HTTP delivery, wire rendering, trigger-activity construction) implement outbound ports.
  Architecture-boundary tests enforce the dependency direction.
  Wire format (ActivityStreams 2.0) is a serialization of the one core object model (ADR-0099), not a domain dependency.
- **Primary constraints**:
  1. `vultron/core/` must not import from `vultron/adapters/`, `vultron/wire/` or `vultron/demo/` (enforced by `test/architecture/`)
  2. A use case's `execute()` must not call `dl.save/create/update/delete()`, directly or through a helper; DataLayer mutations happen in BT leaf nodes run through `BTBridge` so they pass the audit trail and ledger commit (BT-06-001, BT-15-001, CLP-10-020; ratchet `test_no_dl_mutations_in_execute.py`).
     A received use case goes further: it only builds its tree and hands it to the runner, so nothing under `vultron/core/use_cases/received/` calls the DataLayer or touches `BTBridge` (HP-01-044; `test_received_use_cases_reach_no_store.py`), and a trigger use case neither reads nor writes the store outside its tree, whose lookup nodes find what the request names (BT-15-001, BT-25-009; `test_trigger_use_cases_reach_no_store.py`).
     A BT node runs no tree of its own (BT-25-001, ADR-0207; `test_nodes_run_no_nested_tree.py`).
  3. A received use case's `execute()` runs one tree per delivery, through the received-tree runner `run_received_tree` in `vultron/core/behaviors/case/received_run/`, which runs it as the receiving actor and reads the verdict from what the tree's nodes declared (ADR-0195).
     Every runner or `BTBridge.execute_with_setup()` call it reaches, directly or through a use-case or core-services helper, counts, and calls on alternative branches add up (CLP-10-005, ADR-0135; `test_single_bt_execution_received_side.py`).
     Work that needs a second tree, such as a door check or a refusal, is composed into the one tree by its factory.
  4. Use-case entry points follow `UseCase.__init__(dl, request)` + `execute()`.
     Every received use case and every `SvcBTTriggerBase` subclass also takes `sync_port` and `wire_render_port` as required keyword arguments (HP-01-046).
     Received use cases return `HandlerResult` (ADR-0095); trigger use cases return their verb's `TriggerResult` subtype (ADR-0110); both live in `vultron/core/models/use_case_result.py`.
     Routing is table-driven on both sides: `use_case_map()` in `vultron/semantic_registry/` for received activities, `TRIGGER_REGISTRY` in `vultron/trigger_registry/` for trigger verbs.
  5. Every received-side tree is built by `create_receive_activity_tree()` in the order door guards (addressee check, seen-before door, [path stage], post-close boundary, [closed-sender door], [case resolution], [sender guard]) → intake → [ledger-position answer] → [clock decisions] → precondition guards → commit → `replica_effects` → `manager_effects` (ADR-0115, ADR-0135, ADR-0154, CLP-10-006, CLP-10-010). Nothing is written before the last door except two emit-only answers at the CASE_MANAGER: the post-close reply, and the refusal notice the sender guard's own stage sends to a refused participant of the case, never to an outsider (CLP-05-010, CLP-10-085). The seen-before door answers a resend from the message's one record, so nothing runs again.
     The ledger-position answer is the CASE_MANAGER's answer to the sender's stamped `ledgerPosition` (SYNC-18-004, SYNC-18-005, SYNC-18-007): it records a held position, replays a lag and re-seeds a split, commits nothing and never decides the act.
     Clock decisions are the CASE_MANAGER's own decisions from its clock, such as an expiry; the factory runs them only at the CASE_MANAGER, and a refused commit there logs a warning and lets the tree continue (CLP-10-025).
     The embargo end-time check is a clock decision of every tree with a case and both door guards, and a CASE_MANAGER-gated stage of every case-scoped trigger's tree, after its input lookups and ahead of its effects (EMB-13-003, BT-15-003); no dispatcher runs it as a hook.
     `refusal_effects`, when a tree passes them, run inside the guard stage only when a precondition guard refuses, and only at the CASE_MANAGER (CLP-10-042, CLP-10-043).
     They do not run for a redelivery, or for a guard failure that is an idempotent repeat the handler reports `SKIPPED` (`ReportsIdempotentRepeat` in `vultron/core/behaviors/idempotency.py`).
     The factory adds the refusal notice, `refusal_notice(case_id)` in `vultron/core/behaviors/case/nodes/refusal_notice.py`, as the first refusal effect of every tree that commits to a case and has precondition guards, to tell the asserting participant its assertion was refused (CLP-02-005, CLP-05-001).
     A tree goes without it only by naming a registered `RefusalNoticeExemption` (`refusal_notice_exemption`); `test/architecture/test_received_tree_refusal_notice.py` pins each use.
     The factory wraps `manager_effects` in the CASE_MANAGER gate and refuses an emit node in `replica_effects` that neither of BT-17-008's two guards bounds: the gate, or a leaf carrying `SpeaksForExecutingActor` that admits the executing actor alone.
     An emit that can carry neither names a registered `ReplicaEmitExemption`, which waives the requirement rather than meeting it.
     The path stage is the one role question a received message asks: `ReceivedPathNode` in `vultron/core/behaviors/case/nodes/received_path.py` reads `has_role(actor_id, case_id, CVDRole.CASE_MANAGER, dl)` once and picks the manager, participant-replica or no-case path (ADR-0153, CM-02-011).
     Work that belongs to some declared paths and not all of them is an `OnPaths` declaration among the precondition guards or the `replica_effects`, and the factory builds a `PathBranch` at that spot from that one answer, so no tree asks the role a second time (HP-01-042, HP-01-043).
     A tree gets it by declaring the paths its message type handles, with the factory's `paths=` argument; a delivery on a path the declaration omits is refused there, so no handler reads "not the manager" out of a gate skip (HP-01-005, HP-01-012, HP-01-038).
     The refusal reason is composed in one place, by `undeclared_path_reason()`, from the resolved path and the declaration, so every message type words it the same way and the reason is true of the receiver it refuses (HP-01-039).
     The case the stage reads the role in is the tree's commit case, else its `manager_case_id`, else the case its sender context names, which is how a tree that commits nothing still asks about the case the activity is about (HP-01-040).
     `has_role()` in `vultron/core/participants/role_predicate.py` is the only sanctioned way to ask whether an actor holds a role in a case, and `test/architecture/test_received_path_role_question.py` ratchets every received-side site that still asks it another way.
     The sender-guard stage is the per-use-case sender-entitlement check declared via `sender_entitlement` on the use-case class (HP-01-006, HP-01-007).
     The factory composes it from the declared `SenderRule` and a `SenderCheckContext` for the receiver's addressee side (`vultron/core/behaviors/sender_guard/`, HP-01-025); a tree cannot pass a guard of its own, and the ratchet's allow-list of guards not yet migrated is empty.
     The path stage's answer alone picks the guard's side: the manager path judges `at_case_manager`, the participant-replica path `at_participant`, and the no-case path `outside_case`, never a second role read or whether the context names a case (ADR-0153, HP-01-008, HP-01-036).
     A rule whose sides differ needs a path stage; composing one without a stage raises `VultronWiringError`.
     A tree whose sender may already be closed on the case passes `closed_sender=ClosedSenderCheck(...)`, saying whether its act closes the sender: the door declares the refusal of any other act (`REFUSED`), and the handler of a closing act reads a repeat as `SKIPPED` with `closed_sender_reader` in `vultron/core/behaviors/case/received_run/readers.py` (CM-23-018, CM-23-049, ID-05-003).
     A tree whose case is resolved at run time passes the read-only `CaseResolving` steps that resolve it as `case_resolution`, which run just before the guard, or, for a ledger activity, a `LedgerActivityContext`, whose nodes read the case from the carried entry.
     A tree whose case only the store holds, such as a report verdict, also passes a `case_lookup` node, which runs ahead of the path stage and publishes `/case_id` for every later stage (BT-25-009).
  6. An act (a trigger invocation, the processing of one inbound delivery, or a sweep) reads the clock once, through the `ClockPort` in `vultron/core/ports/clock.py`, after `open_act()` takes the tree lock (ADR-0176, CS-13-002).
     Its tree runs carry that instant as `/at`: `BTBridge.execute_with_setup(at=...)` places it for the outermost run, a nested run inherits it, and a ports node reads it with `_require_act_instant()`, which fails when the run has none.
     Nothing below an act's edge reads the clock: `test/architecture/test_clock_reads_at_act_edge.py` holds every clock read under `vultron/` to a pinned exemption set (the act clock's own wall-clock read, the two system clocks, named stopwatch reads, and the VINCE case reader's time of reading), and holds the modules that may name a clock to a second pinned set.
  7. Every message is point to point: one actor in `to`, and several recipients get one activity each through `_EmitToEachRecipientBase`; the outbox seal refuses any other addressing at run time (ADR-0232, OX-08-005 to OX-08-008), and `test/architecture/test_point_to_point_addressing.py` reads every sender before it runs.

### 2) System Flow

Received activity (inbox):

```text
HTTP POST /actors/{actor_id}/inbox  (wire: AS2 JSON)
  -> inbox route                   `vultron/adapters/driving/fastapi/routers/actors/_routes/mailbox.py`
  -> parse_activity (structural)   `vultron/wire/as2/parser.py`
     + unknown-key disposition     `vultron/wire/as2/unknown_keys.py`
  -> HTTP 202 Accepted; work continues in a BackgroundTasks task
  -> inbox orchestration           `vultron/adapters/driving/fastapi/inbox_orchestration/pipeline.py`
     (BT work runs in a worker thread via asyncio.to_thread, IE-06-007)
  -> rehydrate() as received       `vultron/adapters/inbox_holding/holding.py`, `vultron/wire/as2/rehydration/`
     (references resolved, inline objects kept as sent, ADR-0224; ingress writes nothing, DL-06-006, IO-03-004;
      a deferred activity is held as its sealed body on its own `ReceivedActivityRecord`, marked as owing a replay)
  -> semantic extraction           `vultron/wire/as2/extractor/`
     (AS2 pattern -> MessageSemantics + VultronEvent)
  -> dispatcher                    `vultron/core/dispatcher.py` (port: `vultron/core/ports/dispatcher.py`)
  -> use_case_map() lookup         `vultron/semantic_registry/`
  -> *ReceivedUseCase.execute()    `vultron/core/use_cases/received/`
  -> BTBridge runs the received tree  `vultron/core/behaviors/bridge/`
     door guards (seen-before answers a resend) -> intake -> [ledger-position answer] -> [clock decisions] -> precondition guards -> commit -> effects
  -> outcome stage                 `vultron/core/behaviors/inbox/nodes/outcome_stage.py`
     (the handler's verdict becomes the record's final stage: applied or skipped is archived,
      refused leaves a bodiless receipt stub, deferred stays in holding, CLP-10-073, CLP-10-018)
  -> DataLayer                     `vultron/adapters/driven/datalayer_sqlite/` (one store per actor, ADR-0073)
  -> outbox handler + lanes        `vultron/adapters/driving/fastapi/outbox_handler/drain.py`, `outbox_lanes.py`
     (sealed body relayed as stored; per-recipient order, ADR-0112)
  -> outbound delivery             `vultron/adapters/driven/http_delivery.py`
     (`prod_http_delivery.py` is a NotImplementedError stub; demo uses `demo_http_delivery.py`)
```

Trigger (actor-initiated action):

```text
HTTP POST /actors/{actor_id}/trigger/{verb}  (or /actors/{actor_id}/demo/{verb} for demo-only verbs)
  -> trigger router                `vultron/adapters/driving/fastapi/routers/trigger_*.py`, `demo_triggers.py`
  -> run_trigger()                 `vultron/adapters/driving/fastapi/trigger_runner.py`
  -> with_full_actor_id()          `vultron/adapters/driving/fastapi/actor_reference.py` (short actor id -> full id; unknown actor -> 404)
  -> with_full_case_id()           `vultron/adapters/driving/fastapi/case_reference.py` (short case id -> full id; unknown case -> 404)
  -> TriggerDispatcher port        `vultron/core/ports/trigger_dispatcher.py`
  -> RegistryTriggerDispatcher     `vultron/core/trigger_dispatcher.py` (row from `TRIGGER_REGISTRY`)
  -> Svc*UseCase.execute()         `vultron/core/use_cases/triggers/` (BT-backed via `SvcBTTriggerBase`; lookup nodes in `vultron/core/behaviors/trigger_lookups.py` find what the request names)
  -> TriggerResult subtype -> response model; outbox drain of the emitting actor scheduled
```

The `OutboxMonitor` in `vultron/adapters/driving/fastapi/outbox_monitor.py` also drains registered actor outboxes in a background loop.

### 3) Layer/Module Responsibilities

| Layer or module | Owns | Must not own | Evidence |
|-----------------|------|--------------|----------|
| `vultron/core/` | Domain models, ports (Protocols), use cases, state enums, behavior trees, services, scoring, both dispatchers | FastAPI, SQLModel, AS2 wire classes | `notes/architecture-hexagonal.md`, `test/architecture/` |
| `vultron/core/behaviors/` | py_trees trees and nodes; `BTBridge` execution under a module-level `RLock`; blackboard snapshot/restore (`blackboard_scope.py`) | `use_cases/` imports | `vultron/core/behaviors/bridge/`, `test/architecture/test_behaviors_no_use_case_imports.py` |
| `vultron/core/predicates/` | Pure predicate functions (role checks, embargo eligibility, role-gated state invariants) — no I/O, no DataLayer | `behaviors/`, `services/`, `ports/` imports (cycle risk) | `notes/predicates-rule-layer.md` |
| `vultron/core/ports/` | Protocol contracts: `DataLayer`, `ActivityDispatcher`, `TriggerDispatcher`, `WireRenderPort`, `TriggerActivityPort`, `SyncActivityPort`, the read-only `CaseReader`, emitter and persistence ports | `BaseModel` types in port signatures | `vultron/core/ports/AGENTS.md` |
| `vultron/wire/as2/` | AS2 vocabulary (Pydantic), parser, unknown-key disposition, rehydration, semantic extractor, activity factories | Core logic beyond `core/models/` and `core/states/` imports; FastAPI | `vultron/wire/as2/AGENTS.md` |
| `vultron/wire/csaf/` | The CSAF 2.1 document reader and projection; they import the generated models from `vultron/core/models/csaf/`, which core owns so a core record can adopt a CSAF type (ADR-0225) | Core logic beyond `core/models/` and `core/states/` imports; the generator (`datamodel-code-generator`, a dev tool used only by `vultron/metadata/csaf/`) | `vultron/wire/csaf/__init__.py` |
| `vultron/semantic_registry/` | Ordered received-activity patterns and `use_case_map()` | Use-case logic | `vultron/semantic_registry/__init__.py` |
| `vultron/trigger_registry/` | One `TriggerEntry` per trigger verb (request model, use case, result type, exposure, spec IDs) | Per-verb behavior | `vultron/trigger_registry/__init__.py` |
| `vultron/adapters/driving/` | FastAPI routers, inbox orchestration, outbox handling and monitor, CLI; `shared_inbox.py` is a `NotImplementedError` stub | Business logic, persistence | `vultron/adapters/driving/fastapi/` |
| `vultron/adapters/driven/` | SQLite data layer (CRUD + queues), outbound HTTP delivery, sync adapter, trigger-activity adapter, wire render adapter | Core domain rules | `vultron/adapters/driven/datalayer_sqlite/`, `vultron/adapters/driven/wire_render/` |
| `vultron/adapters/connectors/` | Outside-system connector plugins, each implementing a port in `CONNECTOR_PORTS` (today only `CaseReader`; the VINCE package translates a case's records into a case reading, #6444, and its case reader fetches a case from the VINCE API, #5963), and the entry-point loader | Direct protocol handling; any `vultron` import beyond its own package, its ports, the core models it translates into, the node configuration, the shared errors and primitives (ARCH-05-002) | `vultron/adapters/connectors/base.py`, `test/architecture/test_connector_boundaries.py` |
| `vultron/config/` | Settings models, YAML + env loading, `get_config()` | Adapter or core imports | `vultron/config/app.py`, `vultron/config/actor.py` |
| `vultron/measure/` | Read-only case-ledger readers, the CVD event history, per-vendor case-state sequences, the desiderata chance baselines and scores, path preferences, a case's standing, case advice, the action rules and the benchmark profiles (ADR-0182, ADR-0235, ADR-0239) | Store or ledger writes (CEH-01-002); being imported by `core/`, `wire/` or `adapters/` (CEH-01-001) | `vultron/measure/__init__.py`, `test/architecture/test_measure_layer_boundaries.py` |
| `vultron/shadow/` | The case shadow tool: a standalone read-only advisor over one case, reading it only through a `CaseReader` (the Vultron ledger-file reader over the recorded demo cases by default; an outside system's reader or the live reader over a running node's ledger when the analyst picks that source, `select_case_reader`) and the measure layer (ADR-0190); its Streamlit dashboard (ADR-0192) | An inbox, outbox or activity delivery (SHD-01-001) | `vultron/shadow/__init__.py`, `vultron/shadow/readers/selection.py`, `test/shadow/test_packaging.py` |
| `vultron/bt/` | Legacy BT simulator (custom engine, read-only reference for protocol BTs) | Use by production code or demo scenarios | `vultron/core/behaviors/AGENTS.md`, `test/architecture/test_demo_no_bt_imports.py` |

### 4) Reused Patterns

| Pattern | Where found | Why it exists |
|---------|-------------|---------------|
| Port / Protocol | `vultron/core/ports/` | Decouple domain from adapter implementations; structural conformance without inheritance |
| Use-Case class (`UseCase` Protocol) | `vultron/core/ports/use_case.py`, `vultron/core/use_cases/` | Encapsulate one business operation; consistent `__init__(dl, request, *, sync_port, wire_render_port) + execute()` contract |
| Table-driven dispatch | `vultron/semantic_registry/` (`use_case_map()`), `vultron/trigger_registry/` (`TRIGGER_REGISTRY`) | Route inbound events and trigger verbs to use cases without per-handler decorators; the trigger table also feeds route-to-row and exposure ratchets |
| py_trees behavior trees behind `BTBridge` | `vultron/core/behaviors/` | Encode CVD sub-protocol logic as composable, testable trees; the bridge owns setup, blackboard scope and the global lock |
| Shared received-tree factory | `vultron/core/behaviors/case/receive_activity_tree.py`, with its stage builders in `case/receive_stages/` | One composition order (door guards, the seen-before door and the path stage among them → intake → [ledger-position answer] → [clock decisions] → precondition guards → commit → `replica_effects` → `manager_effects`) for every received tree; the factory owns every declared path branch and every CASE_MANAGER gate, including the one around `clock_decisions` and the one around `refusal_effects`, which run only when a precondition guard refuses (ADR-0115, ADR-0135, ADR-0154, BT-17-008, CLP-10-022, CLP-10-025) |
| CASE_MANAGER gate | `create_case_manager_gated_tree` in `vultron/core/behaviors/case/nodes/role_gates.py`, applied to a received tree only by `create_receive_activity_tree` through `manager_effects`; a tree that acts only at the CASE_MANAGER declares that path alone, so `ReceivedPathNode` refuses every other receiver, and one whose replica path acts states the replica's refusal with `ReplicaRefusalNode` (`vultron/core/behaviors/case/nodes/received_path.py`) | Effects owned by the CASE_MANAGER run only on that actor; another receiver reports `REFUSED`, never `SKIPPED`, and no handler reads the store after the run to decide it (BT-17-001, HP-01-005, HP-01-039) |
| Sender-entitlement package | `vultron/core/behaviors/sender_entitlement/` | Single home for all sender-entitlement nodes and declarations; each received use case declares its `sender_entitlement` (a `SenderRule` composed of `SenderEntitlementKind` members per addressee side, or a `SenderExemption`); the architecture ratchet in `test/architecture/test_sender_entitlement_ratchet.py` enforces coverage (HP-01-006, HP-01-007, ADR-0115) |
| Factory function per object type | `vultron/wire/as2/factories/` | Construct outbound AS2 activities in one place |
| `pydantic-settings` layered config | `vultron/config/app.py` | Merge YAML file + env vars + defaults in a single `AppConfig` object |
| Typed ports on BT DataLayer nodes | `vultron/core/behaviors/` (`INPUT_PORTS`/`OUTPUT_PORTS`) | Declare blackboard key dependencies as typed class attributes instead of calling `register_key()` at runtime; enforced by `test/architecture/test_no_bare_register_key_datalayer_nodes.py` (BTND-03-009) |
| `WireRenderPort` driven port | `vultron/core/ports/wire_render.py` + `vultron/adapters/driven/wire_render/as2.py` | Lets core obtain wire-shaped (AS2 camelCase) JSON without importing `vultron/wire/`; the adapter returns the `CoreObject`'s own by-alias dump (ADR-0099) and refuses anything that is not a `CoreObject` |
| List-valued extension `type` | `vultron/wire/as2/vocab/extension_activities.py`, `vultron/core/models/type_terms.py` | A Vultron extension activity is sent as `[own type, AS2 core type]` so a plain AS2 reader still understands it; core readers ask whether a body's `type` names a type (`type_terms()`), never compare the raw value (VM-03-005, ADR-0196) |
| Sealed outbound body | `vultron/adapters/outbox_sealed_body.py` | The JSON a factory produced is the ledger snapshot and the delivered body, byte for byte (VM-08-003) |

### 5) Known Architectural Risks

- **Core-boundary ratchets fully passing**: `KNOWN_VIOLATIONS` is `frozenset()` in both `test_core_no_adapter_imports.py` and `test_core_no_wire_imports.py`.
- **Wire→core imports are governed by an allow-list, not a ratchet**: `test_wire_core_import_allowlist.py` enforces that wire MAY import `vultron/core/models/` and `vultron/core/states/`, and nothing else under `vultron/core/` (ARCH-22-001, ARCH-22-002 as amended by ADR-0099).
  The substantive rule is ARCH-01-003: no handler, case or journal logic in wire.
- **State machine coupling via the transitions library**: `vultron/core/states/` and `vultron/core/services/embargo_lifecycle/base.py` import `transitions` directly, so a third-party state machine library sits in core.
- **Process-global py_trees blackboard**: BT executions share `py_trees.blackboard.Blackboard.storage`.
  `BTBridge` serializes executions with a module-level `RLock`, and `blackboard_scope.py` snapshots and restores execution-scoped keys, but any key outside those managed sets can leak between trees.
- **Modules over the CS-18 size cap**: 51 tracked modules under `vultron/` exceed the 500-line threshold of CS-18-001 on 2026-12-11; the largest hand-written core files are `vultron/core/services/report_case_inputs.py` (889) and `vultron/core/behaviors/case/receive_activity_tree.py` (867).
  Since 2026-12-07 `test/architecture/test_module_size_ratchet.py` keeps each one in a shrink-only baseline that a PR may not grow (owner #7026) or in a pinned exemption set (see `CONCERNS.md`).
- **Store-inspection routes in every run mode**: `vultron/adapters/driving/fastapi/routers/v2_router.py` mounts the `/actors/{actor_id}/datalayer/...` read routes and the node-level `DELETE /admin/datalayer/reset/` with no run-mode check, so a `PROD` server lets any caller read an actor's whole store or clear every hosted actor's store, though the demo trigger routes are mounted only in `PROTOTYPE` mode (TRIG-09-002); #6521 tracks gating them.
- **Content signing built with seeded keys**: ADR-0164 (`accepted-provisional`) chooses object-level proofs inside each activity (FEP-8b32, `eddsa-jcs-2022`) from seeded keys, with strict verification and no switch.
  The one signing module, `vultron/wire/as2/signing.py`, creates and verifies proofs: each outbox signs what it seals, and the inbox verifies each body before it parses it (`vultron/adapters/driving/fastapi/inbox_verification.py`), and the proof of every act the body embeds by that act's own author's key, a relayed ledger entry's snapshot included (`vultron/wire/as2/embedded_acts.py`, ADR-0222).
  Each received record keeps, from intake's first save, the author, key id and fetched public key of every proof the inbox verified on it (SIG-03-004), and the docs example renderer signs each documentation example, and each act it embeds, as that act's own `actor` (`signing.sign_docs_example`).
  Seeded keys make no security claim; production key handling is #1184.
- **Demo layer mixed into `vultron/demo/`**: demo code imports from adapters, which is appropriate, but the boundary between "demo" and "production use case" is not always clear.

### 6) Evidence

- `notes/architecture-hexagonal.md`
- `docs/adr/0164-actors-sign-content-with-object-level-proofs-from-seeded-keys.md`
- `AGENTS.md`
- `vultron/core/AGENTS.md`
- `specs/architecture.yaml` (ARCH spec group)
- `vultron/adapters/driving/fastapi/main.py`
- `vultron/adapters/driving/fastapi/routers/actors/_routes/`
- `vultron/adapters/driving/fastapi/inbox_orchestration/`
- `vultron/adapters/driving/fastapi/trigger_runner.py`
- `vultron/core/dispatcher.py`
- `vultron/core/trigger_dispatcher.py`
- `vultron/core/ports/datalayer.py`
- `vultron/core/ports/use_case.py`
- `vultron/core/ports/wire_render.py`
- `vultron/core/behaviors/bridge/`
- `vultron/core/behaviors/blackboard_scope.py`
- `vultron/core/behaviors/case/receive_activity_tree.py`
- `vultron/core/behaviors/case/receive_stages/`
- `vultron/semantic_registry/__init__.py`
- `vultron/trigger_registry/__init__.py`
- `vultron/adapters/driven/wire_render/as2.py`
- `vultron/core/behaviors/case/received_run/__init__.py`
- `vultron/core/ports/case_reader.py`
- `vultron/shadow/__init__.py`
- `vultron/wire/as2/vocab/extension_activities.py`
- `test/architecture/test_core_no_adapter_imports.py`
- `test/architecture/test_core_no_wire_imports.py`
- `test/architecture/test_wire_core_import_allowlist.py`
- `test/architecture/test_no_bare_register_key_datalayer_nodes.py`
- `test/architecture/test_no_dl_mutations_in_execute.py`
- `test/architecture/test_received_use_cases_reach_no_store.py`
- `test/architecture/test_trigger_use_cases_reach_no_store.py`
- `test/architecture/test_point_to_point_addressing.py`
- `test/architecture/test_module_size_ratchet.py`
- `vultron/adapters/driving/fastapi/routers/v2_router.py`
