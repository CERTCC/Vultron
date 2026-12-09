---
title: Inbox Orchestration — BT Module Design
status: active
kind: guidance
description: >
  Rules for the core BT-backed inbox orchestration module: orchestration
  belongs in core/, the narrow route-level guard exception, the two-adapter
  seam and verdict mapping, the path from receipt to permanent storage (ingress
  writes nothing; routing acts on the message as sent, ADR-0224; one held
  record per message holds a deferred activity),
  redelivery detection and the reused-id refusal, which evidence a routed copy
  carries, the door order and the seen-before door's answer to a resend, what
  each final outcome leaves (the archive, a receipt stub, the hold),
  when the per-case expiry window restarts,
  the internal-error fault for a raised dispatch,
  the queue replay's bounded retry and held fault, why a run starts over and
  the one input each stage boundary hands over (ADR-0153, ADR-0214), how a
  re-run is told from a first run by the record and finished on restart within the
  inbox retry budget, the
  sender-sequence hold that returns a record to HELD (ADR-0178),
  pending-queue port injection, and the test surface.
related_specs:
  - specs/sync-ledger-replication.yaml
  - specs/inbox-orchestration.yaml
  - specs/case-ledger-processing.yaml
  - specs/participant-case-replica.yaml
  - specs/use-case-organization.yaml
  - specs/handler-protocol.yaml
  - specs/inbox-endpoint.yaml
  - specs/datalayer.yaml
  - specs/signing.yaml
  - specs/idempotency.yaml
  - specs/protocol-asks.yaml
  - specs/actor-knowledge-model.yaml
  - specs/message-validation.yaml
related_notes:
  - notes/architecture-hexagonal.md
  - notes/use-case-protocol.md
  - notes/bt-integration.md
  - notes/architecture-adapters.md
  - notes/case-communication-model.md
  - notes/inbox-pipeline.md
relevant_packages:
  - vultron/core/behaviors/inbox
  - vultron/adapters/driving/fastapi
  - vultron/adapters/inbox_holding
  - vultron/wire/as2/rehydration
---

# Inbox Orchestration — BT Module Design

## Orchestration Belongs in `core/`

A change to inbox processing (parse, rehydrate, defer-check, dereference-check,
dispatch) belongs in
`vultron/core/behaviors/inbox/` (IO-02-001), never in the FastAPI router or a new
adapter-layer pipeline helper. `process_payload` is the sole caller-facing entry point
(IO-02-003) and all policy is internal to the BT. Logic in the router is unavailable to
non-HTTP entry points (CLI, tests) and violates ADR-0009.

The FastAPI inbox endpoint is thin glue: verify the body's proofs, parse it, return 202,
and schedule `process_payload` through `BackgroundTasks` with the verified body (never a
parsed activity, which carries no proof). The scheduled task is a coroutine, so it runs
`process_payload` and the pending-queue replay through `asyncio.to_thread`; a
synchronous BT tick on the event loop stalls every other request, delivery, and outbox
drain on the container (IE-06-003). See [bt-integration](bt-integration.md) §
"Concurrency Model".

---

## Exception: Synchronous Route-Level Guards

IO-03-003b forbids inbox policy in the FastAPI path, with one narrow exception
(IO-03-007): a **synchronous guard that refuses an activity before the 202** may live
at the route, because the sender needs a 4xx and the check must run before
`BackgroundTasks` schedules the handler. The addressing checks (IE-11-001,
IE-11-005; ADR-0068) are one example; proof verification (SIG-03-003, ADR-0164)
is the other, as its own dependency stage ahead of the parser
(`verified_delivery` in `routers/actors/_inbox.py`). A route-level guard:

- produces a synchronous HTTP response, not a flag for a downstream node;
- does not duplicate orchestration logic that belongs in the core BT;
- is justified in an ADR that acknowledges IO-03-003b.

---

## Two-Adapter Seam

`process_payload` takes exactly two adapters (`vultron/core/behaviors/inbox/models.py`):
`IngressPayloadAdapter` owns parse and rehydrate, keeping wire knowledge out of the BT;
`DispatchAdapter` runs the use-case path and returns its `HandlerResult` (IO-03-005).
Collapsing them re-couples parsing to dispatch; splitting further lets callers invoke
the steps out of order.

`DispatchNode` is the only place a verdict becomes an outcome (HP-01-004):
`APPLIED`/`SKIPPED` → `processed`, `DEFERRED` → `deferred`, `REFUSED` → `rejected` with
the handler's reason. A dispatch that returns no `HandlerResult` is rejected ("did not
raise" is not a verdict), and semantics with no use case get a `REFUSED` "no use
case found" verdict from the dispatcher, so they are rejected too (UCORG-05-012).
`run_inbox_pipeline` logs every `rejected` outcome at WARNING with actor and activity
ids (UCORG-05-013); the BT nodes log their own outcome writes at INFO, so a refusal is
not reported twice.

Every deferral gate asks `is_deferral_exempt()` (`core/models/events/case_context.py`),
never `is_case_bootstrap()`: a stub Invite is exempt because it precedes its case by
design, but it seeds no case, so only a bootstrap triggers the replay (PCR-06-005, #4915).

Activities held pending a case bootstrap are replayed only when the bootstrap's verdict
maps to `processed` (the legacy adapter paths gate on `HandlerResult.took_effect`): a
refused or deferred bootstrap has not made the case available, so replay would only
defer them again. A replay that raises is logged and does not turn an applied bootstrap
into `rejected` (MV-01-007).

---

## From Receipt to Permanent Storage

An inbound activity reaches the receiver's permanent store in three steps, and only
the last one writes what it carries:

1. **Ingress writes nothing** (DL-06-006, CLP-10-038). Not the activity: a row under
   the id its sender chose is read as one of the receiver's own by every "did I send
   it" scan (`case_is_announced`, `recorded_stub_invites`, #4866). Not its inline
   objects: a stored inline object *is* the receiver's record, so a stored case is a
   replica whose trust check trusts the sender's own snapshot (PCR-03-004, #4674).
2. **Routing acts on the message as sent** (ADR-0224). The routed activity is the
   parsed one, with each inline object as its sender sent it; only references are
   resolved against the receiver's store (`resolve_received_references`, called by
   `InboxHolding` in `vultron/adapters/inbox_holding/holding.py`): a bare id, and a
   typed reference whose held object is of the type it names (MV-10-011). Reason:
   a store read merges what the sender said with what the receiver holds, so a held
   copy silently replaces a carried status or type (#6625, #6632). An embedded act of
   another actor routes as carried too, held or not: the inbox verified its author's
   proof before parsing (SIG-03-006), so no held record stands in for it and nothing
   compares the two. A guard that needs the receiver's record reads it by id
   (HP-08-006).
3. **The handler writes the core record, after its guards** (CLP-10-039). Once the
   door guards admit the message, intake records the received body as a `HELD`
   `ReceivedActivityRecord` under the receiver's key (CLP-10-010, CLP-10-017), and an
   effect node writes any record from the copy the event carries (the add-note tree's
   `StoreReceivedObjectNode`, `SeedCaseReplicaNode`). A door's refusal writes nothing,
   and a guard's nothing past that record, so nothing is left to remove.
4. **The outcome stage decides what is kept** (CLP-10-073). It is a decorator on
   `DispatchNode`, so it runs on every path the dispatch can take and returns the
   dispatch's status unchanged: applied or skipped moves the record to `ARCHIVED` with
   its sealed body; refused gives the body up for a receipt stub, written from the
   delivery's own body when a door refused before intake; deferred leaves the holding
   record. It is a decorator and not a sibling because the inbox pipeline is a
   `Sequence`, whose later children do not run once a refusal fails the dispatch.

A reader that needs a received activity later loads its body: core through
`read_received_activity` (a read-only view), a reply through
`vultron/adapters/received_archive.py`; never under the sender's id. A reader *inside*
the run that embeds the body of the message being handled — the refusal notice — reads
it through `held_received_body`, from the holding record, whatever body-bearing stage
it is in (CLP-10-073). None of them finds a body on a receipt stub.

**A refusal keeps the receipt, not the message** (CLP-10-018). What is left of a
refused delivery is a `REFUSED`-stage record with no body: the sender, the sender's
activity id, the time of receipt the record already carried, the reason, and the
digest of the body (`received_body_digest`, the one definition both this and the
reused-id check at ingress use). Write it only through
`vultron/core/services/received_outcome.py`. Two things it refuses: a delivery whose
body is still owed to a replay, because that replay would route a body the stub had
dropped; and a second refusal, which leaves the first reason standing.

**No verdict is not an outcome** (CLP-10-074). A dispatch that raised and one that
returned no `HandlerResult` leave the record exactly as it is, in holding (`HELD` or
`HANDLED`) with its body:
the act rolled back keeping nothing (ADR-0214), so the resend or re-run must be able to
run it again from that body. The outcome stage tells them apart by the disposition
`DispatchNode` publishes, which is written only when a verdict came back. A semantic
type no use case handles is not one of them: it is `REFUSED`, so it leaves a stub,
because a body kept for it would let any sender make the receiver store whatever it
liked by choosing a type the receiver does not handle (ADR-0214).

**The doors run before anything is written, in ADR-0214's order** (CLP-10-010):
addressed to me, seen before, which path, open to writes and the sender entitled
(the post-close boundary beside the closed-sender door and the sender guard), then
intake, then the handling tree. A message a door turns away costs one read and a
receipt stub. Never place a writer, or a reader of what intake wrote, ahead of the
last door.

**A resend is answered from its record, never re-run** (ADR-0214). The seen-before
door (`case/nodes/seen_before.py`) reads the one record and its stage only: a stub is
`REFUSED` again with its reason, an archive is `SKIPPED`, a record owed a replay is
`SKIPPED`, and nothing after the door runs, so no refusal notice goes out again. A
`HELD` or `HANDLED` record owing nothing lets the delivery through: inbox runs are
serialized per actor, so a resend never meets a run in progress, only a run that ended
with no verdict, which must run again. A nested received tree (the close-case tree's
inner one) has no door of its own (`nested=True`). The door compares no
bodies: ingress does that once, so a reused id never reaches it (IE-10-002). Handlers
read its answer through `door_refusal`, which may now return `SKIPPED`.

**One message, one record** (ADR-0214). An activity the inbox defers is held on its
own `ReceivedActivityRecord`, the same row intake records to, under the key the
receiver derives. `DeferredInboxActivity` and the `VultronPendingCaseInbox` activity
list are retired into it. The record carries two facts, and both values of the flag
are reachable in holding, so neither can be read off the other:

- `stage` — `HELD` for a message in holding (waiting, being handled, or left by a run
  with no verdict), `HANDLED` for one a later run's intake found left in holding and
  is handling again (CLP-10-080), `ARCHIVED` once the outcome stage archived an
  applied message (CLP-10-073), `REFUSED` for a receipt stub, which keeps no body at
  all (CLP-10-018);
- `replay_owed` — whether a replay is still owed from the held body, because the
  delivery that carried it ended without routing it. It waits on its case
  (`awaiting_case_id`), on a ledger gap (SYNC-14-001), on an object fetch
  (AKM-05-007), on a retry, or, at the CASE_MANAGER, on a gap in its sender's
  `senderSequence` (SYNC-21-010).

**A sender-sequence hold turns the record back to `HELD`** (`hold_unjudged_for_replay`):
the activity has not been judged, so its replay is recorded afresh by intake and
judged as a first delivery, refusal notice included (CLP-02-005). A record still
owed a replay is `HELD`, never archived, so a resend meets the seen-before door's
"waiting" answer and the replay is the only run that judges it. What is due is
read from the `SenderSequenceOrder` record, never kept in a second list, and the inbox's
`dispatch` queues it after every dispatch (`queue_due_held_activities`).

An archive never owes a replay, and the record's validator refuses one: a replay of
an applied message would apply it twice. A buffered `Add(CaseLedgerEntry)` is
the case that tempts it: intake recorded it and the handler then held it for its gap,
so it stays `HELD`, owing a replay, and the outcome stage does not archive it. Its
release hands the body to the replay, which records it again as a delivery of its own
(IO-03-009); its eviction drops it, body and all (SYNC-14-013). A message already at
its outcome is never held again. Go through
`vultron/core/services/received_holding.py` for every one of those transitions — it
is the one place the pairing is kept straight.

`replay_owed` is also what decides whether a routed copy carries received evidence,
which is why the decision reads the record and not a record type: a replay routes the
held body **with** its evidence, because the copy routed is the delivery held
(VM-08-008); a *new* delivery answered by a record that still owes a replay routes
the held copy **without** evidence, because that copy is not this delivery and will
carry the evidence when it is replayed (VM-08-010); and a new delivery answered by a
record owing nothing routes the held body **with** its evidence, because that body is
the first delivery's (VM-08-009).

**What waits for a case is read from the waiting messages**, each naming its case in
`awaiting_case_id`, in arrival order (`received_at`); `records_awaiting_case` is the
read. `VultronPendingCaseInbox` keeps only what is per case: the stub Invite's trust
anchor, and `queued_at`, the one clock that opens the CBT-03-001 window. Keeping that
clock per case preserves its restart when an anchor-only record takes its first
waiting message, so an invitee's thinking time is not charged to the queue.

**The record's optional fields are checked, not conventional.** `received_body` is
required in every stage but `REFUSED`, and `sender_id`, `refusal_reason` and
`body_hash` only in `REFUSED`, so four fields are `X | None` against ARCH-10-001's
fail-fast rule. A discriminated union or a separate stub class would have typed them,
but the seen-before door must be one read of one row, which a union makes two. The
price is paid by `_a_stub_keeps_no_body`, a `mode="after"` validator that refuses a
body-bearing stage with no body, a body-bearing record carrying any of the stub's
three, a stub that kept its body, a stub missing any of its three, and a stub that
owes a replay. Extend that validator rather than adding a second mechanism, and pin
any new pairing in both directions.

**Read "was anything already waiting?" before the hold, never after.** The hold is
what makes an activity one of the waiting, so a reading taken afterwards always
finds at least this activity and cannot tell a first arrival from a redelivery of
the only waiter — which is what decides whether `queued_at` restarts
(`_case_window_is_open`, CBT-03-001). Taking it after reopened the expiry window on
every redelivery, so a sender redelivering inside the window held the pre-bootstrap
queue open for ever, against CBT-03-003's bound. The retired `activity_ids` list hid
this by answering membership directly; a list replaced by a derived read loses that,
and any "is this the first one?" question over such a read has the same trap.

**Hold before you queue**: the record is the activity's only copy, so an id queued
with nothing held behind it is lost, and `hold_for_replay` raises rather than queue
one (DL-06-006).

**A redelivery is detected from the receiver's own key** (IE-10-001): a deferred
record routes the held copy, without received evidence, and keeps it for the
replay; a record owing nothing routes the held body's parse, carrying that body as
its evidence, because it is the first delivery's sealed body (VM-08-009, VM-08-010). The
tree's seen-before door then answers it from the record's stage (ADR-0214). Never
route the redelivered body.

**Compare the body before you route the held copy** (IE-10-002): only a resend
whose sealed body exactly matches the held one is a redelivery. A different body
under a held id is refused with a WARNING naming the activity id and sender, and
neither body is routed nor anything written; routing the held copy in its place
silently dropped the new body (#3762). The match is exact, with no normalisation,
so a body re-serialized with a different key order is refused too. The rule covers
every activity type: an `Add(CaseLedgerEntry)` hydrated in place (SYNC-13-004)
gets the same comparison, and only a same-body repeat reaches SYNC-12-003's gate.
Both sides of the match are always sealed: a deferred record holds only the sealed
body (ADR-0149), and an unsealed activity can neither be deferred nor compared, so it
raises `VultronWiringError` (ARCH-15-001) rather than guess a match
(`test_ingress_received_evidence.py`).

**A failed act stays in holding, not in the archive.** A received act that failed kept
no entry and no verdict, so its record stays in holding and its redelivery runs again,
committing the held body; an applied act's redelivery is `SKIPPED` at the seen-before
door. `CommitCaseLedgerEntryNode` keeps the first entry when the ledger already
records the activity as the same semantic, which covers a tree whose own repeat
guard sits after the commit: RM engage guards only its CASE_MANAGER effects, so
the commit's equivalence check is what keeps that entry single (#5006). Add no
repair pass and no "redelivered, so skip" shortcut at ingress (ADR-0214,
`test_failed_act_redelivery.py`).

**A raised dispatch is answered with a fault** (ASK-07-010, ASK-07-011):
`DispatchNode` logs it once at ERROR with the activity and sender ids and queues
one internal-error `Create(ProcessingFault)` to the sender through `DispatchAdapter`.
A live delivery is never retried, so only the sender's own resend, which the fault
invites, can later succeed. A queued replay is retried (IE-06-004,
`inbox_queue_drain.py`), so its
`ReplayDispatchAdapter` holds the fault and sends it only when the item is
dead-lettered or dropped as a protocol violation, never on a re-queue, or a later
success would follow a false fault (ASK-07-007). A raise after the dispatch returned
(the post-bootstrap replay) is logged by `DispatchNode` and is neither retried nor
answered. Never answer a raised
`Create(ProcessingFault)` with a fault (`answers_with_internal_error_fault`,
ASK-07-019), or two peers failing alike answer each other forever. The fault goes to
the `actor`, whose proof the inbox verified before the parse (SIG-03-002); who made
the HTTP request is still not authenticated (#509). It is never
ledgered (ASK-07-008).

**The queue replay retries back to back and settles on what it saw.** A re-queued item
goes to the back of the inbox queue and is attempted again in the same drain, so the
retries are not spaced in time; the persisted count matters across runs. The replay's
re-parse releases the held record, so a rejection after it and before dispatch (a node
that caught its own raise, such as extraction) is retried like a raise, or the item is
lost; a handler's verdict is final. A dead-lettered item stays held for the operator, so
a resend of it routes the held copy as a redelivery (IE-10-001) and does not release it.

**A run starts over, and a stage reads only the input its boundary hands over.** A
delivery whose run ended with no verdict runs again from its door guards, never from a
later stage (CLP-10-083), so no stage depends on what a lost run held in memory. Add no
receiver-role gate outside the path stage. A handling-tree node reads no in-memory state
a door left except the path the path stage resolved (CLP-10-084, ADR-0214): an act that
changes who the CASE_MANAGER is mid-run would make a second role read disagree with the
door (HP-01-036).

**A re-run is told from a first run by the record, at intake.** Intake writes a new
message `HELD` and moves a `HELD` record an earlier run left to `HANDLED`, so a stage
after intake asks `began_in_an_earlier_run(..., intake_ran=True)` and reads `HANDLED`.
A stage before intake (the post-close stage) asks with `intake_ran=False`: a record in
holding owed no replay. Only intake may write the mark. A later write leaves a crash
window in which a re-run reads as a first run (ADR-0214,
`test_received_stages_read_the_record.py`). A received tree nested inside another for
one delivery is built `nested=True` and runs no door or intake of its own. A second
intake would read the first run as a re-run. At startup, `rerun_left_in_holding` runs
each record left in holding owed no replay again, before the inbox queue
(`test_interrupted_run_restart.py`). Count each re-run against the inbox retry budget
before it starts, and dead-letter a spent record: a message that stops the process
when handled would otherwise stop every start (IE-06-015).

---

## Pending-Queue Port Injection

The defer-check step reads and writes the pending-case queue through the injected
`PendingCaseQueuePort` (IO-03-002), never by importing `inbox_pending_queue` from the
adapter layer. The FastAPI adapter supplies the concrete implementation; tests supply an
in-memory stub. This keeps `core/` free of adapter imports (ADR-0009).

The dereference-check step does the same through `ObjectDereferencePort`
(`vultron/core/ports/object_dereference.py`): core decides what an activity must fetch
first (`references_to_fetch`, AKM-05-007), and the port holds the activity and records
the fetch. Never fetch inside the step or under the actor's inbox lock: a fetch can
wait out its retries, and the actor's deliveries must not wait with it (IE-06-002). The
adapter makes open fetches after the inbox run, on the event loop, and settles each
under the lock (`inbox_dereference.resolve_open_fetches`), so the replay goes through
the same drain as any queued item (IE-06-004).

---

## Test Surface

Tests target `process_payload` and observe `InboxOutcome.status`, `context_id`, and the
queue port's recorded calls. They MUST NOT monkeypatch internal BT node helpers.
