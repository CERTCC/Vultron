# AGENTS.md — `vultron/core/behaviors/`

Agent guidance for implementing and reviewing BT nodes and subtrees in this package.

---

## No God Nodes (BT-22-003)

A BT leaf node's `update()` method MUST NOT exceed ~20–30 lines. If it does,
it is doing too much.

**What belongs in the tree structure, not in a node:**

- Precondition checks (use `DataLayerCondition` subclasses)
- Routing guards (use condition nodes before state-mutation nodes;
  see BT-19-001)
- Idempotency checks (use a `DataLayerCondition` that queries the DataLayer
  for existing outbox or state records — not a module-level in-memory set)
- Multi-step action sequences (compose as a `Sequence` of simple leaf nodes)

Specs: BT-22-003 (smell signals), BTND-02-001 through BTND-02-004.

---

## Compose and Reuse at Every Depth (BTC-01 to BTC-04)

Locate the behavior in `notes/vultron-bt.txt` and its `vultron/bt/` class first; its
children are the structure to replicate (BTC-01). A node or subtree takes roles as
constructor parameters and per-act values from slash-free blackboard keys
(BTND-01-001/008/009), imports no `vultron.demo` and reads no environment variable or
singleton (BTND-04-002, BTND-01-002), is defined once and instantiated per use (BTC-02,
BTC-04-002/003, BTND-02-001), and runs standalone, as a child, and in isolated tests.

---

## Idempotency — DataLayer over Process State

BT condition nodes that guard "has this action already fired?" MUST query the
DataLayer (outbox or domain objects), not a module-level in-memory set or dict —
those are per-process, do not survive restarts, and are invisible to the BT audit
trail. The adapter-level `ValueError` on duplicate `dl.create()` is a safety net;
the BT-level guard is authoritative. Why, and the race it caused:
`notes/bt-pitfalls.md` § "Use DataLayer Outbox for Idempotency".

---

## Precondition Pattern — Condition Before Action

Put preconditions as positively named condition nodes ahead of the action in a
`Sequence` (any FAILURE skips the rest), so the conditions read left to right.
Never use a "skip-unless" `Selector` whose first child returns SUCCESS to skip:
it hides the skip logic (BTND-08-001, BTND-08-002). Worked shapes:
`notes/bt-design-patterns.md` § "Handler / Routing BTs: Precondition-Sequence".

---

## Routing Guards Must Precede State Mutation

Resolve routing prerequisites (e.g., Case Manager ID) in a read-only condition
or guard node BEFORE any state-mutation or emit node. See BT-19-001, BT-19-002.

---

## `Blackboard.get()` Raises `KeyError` on Unset READ Keys

`py_trees.Blackboard.get(key)` raises `KeyError` — it does not return `None` —
when a key is registered `READ` but not yet written. An `update()` that calls
`blackboard.get()` MUST wrap it in `try/except KeyError`, set
`feedback_message`, and return an explicit `Status` (SUCCESS or FAILURE per
best-effort vs. fail-fast). Audit `register_key(..., access=Access.READ)` sites
when adding a node.

Mechanism, the silent node-shadowing variant, and the full rules:
`notes/bt-pitfalls.md` § "py_trees `blackboard.get()` Raises KeyError".

---

## PEC Consent Writes — Never Direct-Assign `embargo_consents`

(CM-18-005, CM-18-016; ADR-0212)

```python
# WRONG — skips the transition table
participant.embargo_consents = [EmbargoConsent(embargo_id=e, state=AGREED)]
# CORRECT — checks the table and the entry's register status, then persist
participant.apply_pec_transition(e, PEC_Trigger.AGREE, entry_status=status)
dl.save(participant)
```

Every row is written (`UNINVITED` first), so attach a new participant *before*
storing it. "Signatory" and "lapsed" are reads, never writes (ADR-0212); see
`notes/participant-embargo-consent.md`.

---

## Received Trees: Doors, Then Intake (ADR-0214)

Every received tree is built by `create_receive_activity_tree`
(`case/receive_activity_tree.py`): **doors → intake → guards → guarded commit →
effects** (CLP-10-006, CLP-10-010). Doors: addressed, seen before
(`case/nodes/seen_before.py`, answers a resend from its record), path, post-close,
closed sender, sender guard; nothing is written before the last. Intake **records the
mail**: the event's sealed `received_evidence`, verbatim, as a `HELD`
`ReceivedActivityRecord` keyed by the **receiver** (`build_id(sender_id)`), nothing else
(CLP-10-036, CLP-10-038); the inbox's outcome stage archives or stubs it. A body-less
event fails (hand-built test events need `with_evidence`). An inline object (case,
note, status, embargo) is a message, not core's record — an effect node writes it from
the event's copy after the guards (PCR-03-004). Never add a store node or helper for
the received activity (CLP-10-019). Run any factory-built tree with `activity=<event>`
or intake fails (`ACTIVITY_UNAVAILABLE`). Only a canonical `(type, object)` signature
commits (CLP-10-013); the exempt `Announce(VulnerabilityCase)` (#4304, CLP-10-034)
passes `case_id=None`; a test delivering twice first calls `settle_as_the_inbox`.

**The factory owns the CASE_MANAGER gate (BT-17-008).** Pass effects as
`replica_effects` (every replica, ungated) and `manager_effects` (gated by the
factory on `manager_case_id`, after `replica_effects`; `manager_gate_name`
names the gate). Never call `create_case_manager_gated_tree` in a received-tree
module. An `EmitCapable` node in `replica_effects` outside a `CaseManagerGate`
raises `VultronWiringError` unless `replica_emit_exemption` names a registered
`ReplicaEmitExemption` (`replica_emit_exemptions.py`) whose `covers` lists it.
A new emit node class reaching the outbox mixes in `EmitCapable` (or inherits
it from its base). A tree declaring `paths=` asks the role once in the path stage,
giving it path-only work as `OnPaths` (HP-01-035..041). Write-ups:
`notes/bt-pitfalls.md` § "A Received Tree Gets Its CASE_MANAGER Gate From the
Factory", `notes/bt-integration.md` § "The Received-Side Stages".

---

## Compose Before Create: Node Discovery Gate

Before writing any new BT emit, send, or state-transition node in this
package, run the BT Domain section of
`.agents/skills/shared/compose-before-create.md` (node inventory grep,
then return here), then apply these BT-specific checks
(BTND-07-005, BTND-07-009, BTND-07-010):

1. **Use the domain base class**: for emit/send nodes, subclass the
   appropriate base from the table below and override only `_call_factory()`
   and the hook methods. Do not write a new `update()` from scratch.

   | Domain | Base class | File |
   |--------|-----------|------|
   | Report | `_EmitCaseActorReportActivityBase` | `report/nodes/emit.py` |
   | Embargo (send); CASE_MANAGER's own act (build → queue if addressed → commit sealed blob, in one transaction) | `_SendEmbargoActivityBase` (reads `/case_id`); `_ComposedCaseManagerActivityBase` for one entry (CASE_MANAGER notes, the demo log entry; commit composed as the node's child), `_CommitCaseManagerActivityBase` for the multi-entry embargo commits (its child is a work-list loop over the commit subtree, `sync/commit_entries.py`) | `embargo/nodes/emit.py`; `case_manager_commit.py` |
   | Participant-status | `_EmitParticipantStatusActivityBase` | `report/nodes/develop_fix.py` |
   | Single-activity (invite, ownership, other case domains) | `_EmitSingleActivityBase`; `EmitsWithComposedCommit` when the send commits one ledger entry | `helpers/emit.py`; `sync/commit_tree.py` |

   **If no base exists for your domain: create it first, then write the
   concrete node.** Do not implement `update()` inline in a concrete node
   class unless you have confirmed no existing base covers your
   guard+emit+outbox pattern.

2. **AC-1 compliance**: any node reading EM/RM/CS state MUST go through
   `Read*StateNode`; any node writing it MUST go through `Write*StateNode`.
   Inline reads/writes are AC-1 violations.

Specs: BTND-07-005, BTND-07-009, BTND-07-010, BTC-01-001.

---

## EM State Reads Must Use ReadEmStateNode; Writes Route Through EmbargoLifecycle

**Never read `case.em_state` inline inside a BT node** — go through
`ReadEmStateNode` (`embargo/nodes/em_state.py`; AC-1, #1474). EM is derived
from the embargo register (ADR-0212): **never apply a register step directly**
(EMB-18-001) — every embargo change routes through `EmbargoLifecycle`
(`vultron/core/services/embargo_lifecycle/`; `WriteEmStateNode` was retired
in issue #2712). Direct access is invisible to the BT audit trail. In-node
reads call `read_case_em_state()` (same module; raises):
`notes/embargo-lifecycle.md` § "Guidance for Agents". Source: CONCERN-2559

---

## Port `data_type` Is Enforced — `object` Makes It Inert

py_trees checks `data_type` on **both** sides — `_set_output()` and `get_input()`
each raise `TypeError` — so the declaration *is* the enforcement.
**Declare the concrete class whenever the writer guarantees one.** `object`
accepts anything and turns the check off; reserve it for Protocol-typed
injections (`datalayer`, `actor_id`, `trigger_activity_factory`, `sync_port`,
`wire_render_port`) and polymorphic `activity` payloads. Elsewhere it is a latent
bug: the node narrows with `cast(Foo, ...)`, so a wrong-typed value surfaces as an
`AttributeError` inside `update()` instead of at the port.

Two consequences before tightening one: a violation fails the **whole tree**, not
the one node (BTND-03-021: `_try_get_input()` never catches `TypeError`), and a
contract test MUST find its roster reflectively (`test/core/behaviors/port_contract.py`)
— a hard-coded list cannot police a shared key. Details in `notes/bt-pitfalls.md`
§ "`NoDataAvailable` Surfaces in `initialise()`"; examples in each domain's
`test_typed_ports.py`, `test_optional_port_read.py`; ADR-0044; BTND-03-009.

---

## See Also

- `notes/bt-integration.md` — architecture decisions, actor isolation,
  concurrency model
- `notes/bt-canonical-reference.md` — canonical-tree subtree map
- `notes/bt-pitfalls.md` — blackboard, idempotency, role guards
- `notes/bt-design-patterns.md` — idiomatic BT construction patterns
- `specs/behavior-tree-integration.yaml` — BT-06 through BT-22 requirements
- `specs/behavior-tree-node-design.yaml` — BTND node design requirements
