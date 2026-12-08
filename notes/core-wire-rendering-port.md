---
title: Core-to-Wire Rendering Port
status: active
kind: guidance
description: >
  Why core needs wire-shaped JSON at all, why core-side renderings with per-field
  patches are the wrong way to get it, and the driven-port seam core uses
  instead. Under ADR-0211 the port is the `CoreObject`'s own `by_alias` dump;
  core logic never dumps `by_alias` itself (ARCH-20-001, empty baseline in
  `test_core_by_alias_dumps.py`), and every received use case and trigger is
  given the port as a required argument. Also: why `extra="forbid"` is the
  only guard for dropped flat fields, why persisted rows are unaffected, and
  why no wire class subclasses a core root.
related_specs:
  - architecture.yaml (ARCH-01-004, ARCH-12-001, ARCH-12-002, ARCH-12-003,
    ARCH-20-001, ARCH-20-002, ARCH-20-003, ARCH-20-005, ARCH-20-006, ARCH-21-002,
    ARCH-25-002 through ARCH-25-005)
  - vocabulary-model.yaml (VM-10-001, VM-08-002, VM-08-003)
  - case-ledger-processing.yaml (CLP-07-006, CLP-07-009, CLP-07-010, CLP-07-011,
    CLP-07-013, CLP-07-020, CLP-09-002)
  - status-dimension-objects.yaml (SDO-03-003, SDO-03-005, SDO-03-008, SDO-03-009)
  - datalayer.yaml (DL-05-001)
  - handler-protocol.yaml (HP-01-046)
  - sync-ledger-replication.yaml (SYNC-02-003)
related_notes:
  - notes/wire-core-boundary.md
  - notes/vocabulary-registry.md
  - notes/wire-artifact-immutability.md
  - notes/sync-ledger-replication.md
related_adrs:
  - ADR-0063
  - ADR-0211
  - ADR-0107
---

# Core-to-Wire Rendering Port

Core logic obtains wire-shaped JSON through a driven port (`WireRenderPort`,
`vultron/core/ports/wire_render.py`), never by dumping or patching its own objects
(ADR-0063). Under ADR-0211 the adapter behind the port is
the core object's own `by_alias` dump, because core types carry the AS2 spelling
themselves (ARCH-25-002).

## The legitimate need

Core needs wire-shaped (AS2 camelCase) JSON in one situation: building the
`CaseLedgerEntry.payloadSnapshot` values the CASE_MANAGER authors. The ledger wraps
things received or sent in managing the case, which are wire-shaped by definition:
the snapshot MUST be the asserted AS2 activity verbatim (CLP-07-011), carrying the
objects it records in full (CLP-07-006), so a receiver can reconstitute it.
camelCase is correct there; the question is only *how* it is produced. A received
entry needs no rendering at all: its snapshot is the received body, carried on the
event (`VultronEvent.received_body()`).

**When a core-side mechanism needs a per-field patch to reach the wire shape, the
mechanism is in the wrong layer.** A hand-patched snapshot dict (writing
`emConsentState` or `caseStatus` keys by hand) is a partial reimplementation of
the projection that drifts from it, and leaves every other nested type
unreconstitutable (CLP-07-010).

## The seam

A driven port, per ARCH-01-004 and the `SyncActivityPort` precedent.

- **Port**: `vultron/core/ports/wire_render.py`, `render(obj) -> dict[str, Any]`.
- **Adapter**: `vultron/adapters/driven/wire_render/as2.py`, returning
  `model_dump(by_alias=True, exclude_none=True, mode="json", serialize_as_any=True)`.
  No registry lookup,
  no `from_core()` (ARCH-20-002): aliases come from `CoreObject`'s
  `alias_generator=to_camel`, `@context` from its `by_alias` serializer, in
  exactly one place (VM-10).
- **Injection**: `BTBridge(wire_render_port=...)` publishes it to the blackboard,
  as `sync_port` is. When a node renders, declare `WIRE_RENDER_PORT_INPUT`
  (required) and read the port with `read_wire_render_port()` in
  `initialise()` (BTND-03-011). Do not check for the port by hand: a run
  without it raises `NoDataAvailable` when the node starts, which `BTBridge`
  reports as an internal error, never a fallback (`helpers/ports_base.py`,
  #4187).
- **Reach**: every received use case gets the port, because a received tree may
  write and commit records the CASE_MANAGER authors (CLP-07-013). The inbox
  dispatcher wraps each port factory with `with_received_baseline_ports()`
  (`inbox_port_factories.py`), which also supplies `SyncActivityPort`
  (SYNC-02-003). Triggers get it through `RegistryTriggerDispatcher` and
  `SvcBTTriggerBase` (#3930). Both ports are required keyword arguments of
  every received use case and BT trigger, never `X | None` (HP-01-046,
  ARCH-10-001), so pyright refuses a construction without them; a test passes
  `**use_case_ports(dl)` (`test/support/use_case_ports.py`).

`render()` raises `VultronValidationError` only when the object is not a
`CoreObject` (a bare `CoreRecord` has no AS2 spelling, ARCH-20-003). **Never add a
core-shaped fallback**: a silently core-shaped snapshot is indistinguishable from
a correct one at the call site, which is what CLP-07-020 prevents.

The port is not ledger-specific: emitters, sync fan-out and the AS2 HTTP routes
need the same rendering. HTTP routes serve only a `CoreObject` or `as_Base`, and
`AS2JSONResponse` refuses anything else (ARCH-20-006).

### What did *not* move

Only *rendering* sits behind the port. The canonical commit stays in the
role-gated `CommitCaseLedgerEntryNode` (CLP-09-002). If you are designing "a
ledger-writing adapter", stop and re-read CLP-09.

### No new `by_alias` dumps in core

`test/architecture/test_core_by_alias_dumps.py` holds `by_alias=True` calls under
`vultron/core/` to an empty baseline (ARCH-20-001). Do not reopen it because a
subject is "already wire-shaped": `request.activity` in a received handler is the
extractor's core-branch `VultronActivity`, not the wire object that arrived. Where
core holds an AS2 form, it gets it from the adapter that built it: the
trigger-activity port returns `(activity_id, activity_blob)` (VM-08-003), and the
parse edge carries the received body on the event (VM-08-002).

**Never render `request.activity` as a received snapshot.** It is the
extractor's summary, a chosen subset of the inbound fields, so its rendering is
the receiver's reconstruction, not what was sent (see
`notes/wire-artifact-immutability.md` § "Received Evidence").

## Dropped flat fields: `extra="forbid"` is the guard

`ParticipantStatus` and `CaseStatus` carry no flat-field shim
(`_migrate_flat_fields`, SDO-03-003). The flat keys (`rmState`,
`emConsentState`, …) are the AS2 spelling of each dimension field (ARCH-25-005),
accepted through `AliasChoices` as several spellings of one declared field.

A key matching no field must raise, never be dropped: under Pydantic's default
`extra="ignore"` a lost `rmState` silently resets `rm.state` to `RM.START`, a
whole RM ladder lost with no error (#2232). `CoreObject`'s `extra="forbid"`
(ARCH-12-003) is the guarantee SDO-03-008 requires. Do not add a per-class
`model_validator(mode="before")` reject-guard for those keys; SDO-03-009 forbids
it.

## Persisted rows are not affected

`Record.from_obj` dumps without `by_alias`, so persisted rows are snake_case and
carry no `@context`. The inherited `alias_generator` never implies a
persistence-schema migration. Check it rather than trusting a claim either way:
dump `Record.from_obj(ParticipantStatus(...)).data_` and look at the keys.

## The `as_Object.model_config` override is gone, and why

**Rule:** never make a wire class subclass `CoreRecord` or `CoreObject` to reuse a
field or hook. `as_Base` stands on `pydantic.BaseModel` directly (ARCH-12-001)
and core has exactly two roots (ARCH-12-002); with no cross-branch inheritance,
`validate_assignment` from `CoreRecord` has no MRO path to leak into the wire
branch (ARCH-21-002), so `as_Object` needs no override to cancel it.

Ratchets: `test_wire_vocabulary_inherits_nothing_from_core` and `TestCoreRoots`
in `test/architecture/test_hierarchy_invariants.py`,
`test_core_roots_are_not_shared_with_the_wire_branch` in
`test/architecture/test_validate_assignment_ratchet.py`, and
`test_as_base_stands_directly_on_base_model` in
`test/wire/as2/vocab/base/test_wire_base_hierarchy.py`.
