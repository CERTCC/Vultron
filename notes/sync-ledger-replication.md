---
title: Sync Log Replication — Design Notes
status: active
kind: guidance
description: >
  Rules for replicating the canonical case ledger to participants: single-writer
  log, hash-chain sync, canonical serialization, commit and replica invariants,
  the sync-port wiring rule, the commit as an `Add` to the case's named ledger
  that acknowledges the act it commits (ADR-0204), fan-out recipients and the
  embargo pause, ingress never writing the ledger, the held out-of-order `Add`,
  arrival-order independence (SYNC-19), divergence recovery and the case copy held
  until its chain reaches it, the sender's ledger position on every case activity,
  replay rate limiting, the resend of unanswered
  Invites on a position statement (SYNC-20), the sender sequence that orders one
  participant's activities (SYNC-21, ADR-0178), what a `Reject(CaseLedgerEntry)`
  names in `inReplyTo` (RF-08-004), and SYNC test patterns.
related_specs:
  - specs/sync-ledger-replication.yaml
  - specs/response-format.yaml
  - specs/message-semantics-mapping.yaml
  - specs/case-ledger-processing.yaml
  - specs/case-proposal.yaml
  - specs/case-management.yaml
  - specs/behavior-tree-integration.yaml
  - specs/participant-case-replica.yaml
  - specs/protocol-asks.yaml
  - specs/received-status-handling.yaml
  - specs/idempotency.yaml
  - specs/embargo-policy.yaml
  - specs/handler-protocol.yaml
related_notes:
  - notes/case-ledger-authority.md
  - notes/case-actor-cluster.md
  - notes/case-ledger-parsing.md
  - notes/outbox-delivery-reliability.md
  - notes/flaky-tests.md
  - notes/case-state-model.md
  - notes/message-type-reference.md
  - notes/testing-pitfalls.md
  - notes/participant-embargo-consent.md
  - notes/case-joining.md
  - notes/core-wire-rendering-port.md
  - notes/bt-pitfalls.md
  - notes/case-communication-model.md
  - notes/participant-case-replica.md
  - notes/demo-ci-diagnostics.md
  - notes/peer-broadcast-failure-semantics.md
relevant_packages:
  - vultron/core/behaviors
  - vultron/wire/as2
---

# Sync Log Replication — Design Notes

Normative requirements: `specs/sync-ledger-replication.yaml` (SYNC). Multi-node
CaseActor clustering is unbuilt; its plan is
[case-actor-cluster.md](case-actor-cluster.md).

## Architecture Overview

- **Single writer.** The CASE_MANAGER alone appends to the hash-chained canonical
  log; all replicated state is a deterministic projection of it. This is a
  single-node Raft cluster: always the leader, every append an immediate commit.
  Do not assume failover semantics anywhere in the participant-replication code.
- **Eventual consistency.** Participants converge by applying replicated
  entries.
- **Only admitted entries are replicated.** Refusals go to the asserter and the
  process log, never the ledger (CLP-04-007), so replication needs no
  disposition filtering.
- **Leadership guard.** The BT bridge's `is_leader` port (SYNC-09-003,
  `vultron/core/behaviors/bridge/leadership.py`) is always `True` in single-node;
  it is the seam the cluster plan fills.
- **Leadership is not ownership.** Case Ownership governs lifecycle permissions;
  replication leadership governs who accepts writes. An ownership transfer
  implies a leadership change, not the reverse.

## Hash-Chain Design

Each entry carries a hash of its own content and its predecessor's hash. Sync
position is reported as a hash, not an index: a hash is self-verifying, and it
survives renumbering after compaction or migration. The CASE_MANAGER replays
everything after the last hash a participant reports.

- **A receiver checks an entry's own hash before its place in the chain**
  (SYNC-03-006). The predecessor check proves position, not content. Build the
  stored entry with `HashChainLedgerRecord.to_ledger_entry()` and check one with
  `ledger_entry_hash_intact()`, never a hand-built `CaseLedgerEntry`: hashed
  fields such as `received_at` then default to a fresh clock (#3744).
- **One hash predicate, wherever an entry is checked.** The receiver's check, the
  CASE_MANAGER's check of its own copy on a hash-mismatch fault, and the send-side
  check all call `ledger_entry_hash_intact()`. A second copy of the hashing logic
  can disagree with the first and blame the wrong side (SYNC-03-010, #5095).
- **The CASE_MANAGER holds back an entry it cannot verify** (SYNC-03-009). Every
  `send_add_log_entry` call (fan-out, `Reject` replay, embargo backfill,
  join-time backfill, and `Read` position-statement replay) goes through one core
  helper that checks first, so no send path can skip it. The helper sits at the port
  call, below `send_ledger_suffix`, because the fan-out of a new entry bypasses that
  loop. A replay stops at the broken entry: a replica
  can only hold what follows as a forward gap. Fan-out checks the entry it built in
  memory; it announces no reused recorded entry (§ Commit Discipline), and a paused
  peer's backfill reads the stored copy, so a storage round-trip bug usually
  surfaces at replay, which reads the stored copy.
- **A held-back send fails its node, except a fan-out's catch-up.** The node
  that holds back an entry returns `FAILURE` (BT-14-001), and inside an act's
  transaction the act then keeps nothing (CLP-07-015). So a broken *new* entry
  refuses its commit, and an Accept whose join backfill reaches a broken entry
  cannot commit. The `Reject` and `Read` replays commit nothing, so the entries
  queued before the broken one stay queued. The one exception is the fan-out's
  catch-up of a let-back-in, paused peer: that peer keeps its pause and is skipped
  for the new entry, every other recipient gets it, and the fan-out succeeds.
  Failing there would refuse every later commit in the case, since the peer's
  pause brings the same catch-up back each time (BT-14-003, #5120).
- **A hash refusal is reported, not recovered.** The replica sends
  `LedgerEntryRefused/HashMismatch`; the CASE_MANAGER logs it at ERROR and checks its
  own copy, and does nothing else. Replay and re-seed resend the same content, so
  neither can repair it; the replay cooldown bounds the loop (SYNC-03-007/008/010).

## Canonical Serialization

The hashed form must be fixed **before** entries are signed; changing it later
invalidates every chain. It needs deterministic key order, an explicit field set
(signatures and cache fields excluded), and no optional whitespace.
[RFC 8785 (JCS)](https://www.rfc-editor.org/rfc/rfc8785) is required
(SYNC-01-008); the current serializer is not JCS, and its strict `xfail` names
the gap, #3659. Leaf hashes must stay valid if the chain later becomes a Merkle
tree (SYNC-01-005).

## Every Case Activity States Its Sender's Ledger Position (SYNC-18)

- **One slot, `ledgerPosition`.** Every case activity carries its sender's tail as
  the activity's `ledgerPosition`, the term and shape SYNC-16-005 puts on a case
  copy, so one fact keeps one wire form (ADR-0156). Add no position to `content` or
  `context`: the full-case Invite, its replies and `Reject(CaseLedgerEntry)` use
  `ledgerPosition` too (VAM-04-011..014, SYNC-16-007).
- **Stamp in the factory, from the sender's store.** The adapter that builds the
  activity reads the tail with `ledger_tail_position()` and has
  `stamp_ledger_position()` put it on (`with_sender_ledger_position`), before the
  activity is stored or sealed, so the stored activity, the sealed body and the
  CASE_MANAGER's own entry agree. A resend relays the sealed body, so it keeps the
  first position (SYNC-18-009, OX-07-001).
- **Scope is decided by the receiver's event class.** A `LedgerPositionedEvent`
  requires the position at the parse edge (SYNC-18-015); every other received
  semantic is listed with its reason in `test/wire/as2/test_ledger_position_scope.py`.
  The sender stamps whenever its store holds the case's ledger, so an activity sent
  before that is never stamped. `Read(<case>/ledger)` is in scope: the position it
  states is the sender's tail. `Create(ProcessingFault)` is out: any receiver sends
  one, even for a body it could not parse, and it names no case (ASK-07-001).
  `Reject(CaseLedgerEntry)` admits no position, from a peer that holds no case yet.
- **A lag is a record, never a refusal.** Log it at DEBUG and judge the act as
  before (SYNC-18-004, SYNC-18-010). An answer to a replaced embargo is already
  caught, because its consent row accepts no trigger (CM-18-003); CM-11-012's
  floor is the one per-activity rule.
- **A split is a repair.** A position the CASE_MANAGER does not hold means the
  sender's chain split from the canonical ledger: log at ERROR and re-seed an
  active participant through SYNC-16-003's rate-bounded path (SYNC-18-011,
  SYNC-18-012).
- **The stamp is a position statement.** It says the sender has applied up to
  that entry, the fact `Read(<case>/ledger)` states in a quiet period. Answer it
  the same way: record the acknowledged position and replay a lag, for active
  participants only (SYNC-18-007, composing SYNC-17-003/004).
- **The answer is a factory stage, never a tree's own.** `create_receive_activity_tree`
  places `create_ledger_position_stage()` after the door guards of every tree whose
  `SenderCheckContext` names a case; a tree that answers the position itself names
  a `LedgerPositionExemption` (only `Read`). Reason: a per-tree copy is missed by the
  next tree, and a subtree without a sender guard would answer twice (CLP-10-005).
- **A test delivering to a CASE_MANAGER stamps in step with it.** Pass the receiver's
  store as `at=` to `received_event()` / `delivered()`; the bare
  `TEST_SENDER_POSITION` is not held by any real ledger, so the CASE_MANAGER reads it
  as a split and re-seeds the sender (SYNC-18-012), which adds an
  `Announce(VulnerabilityCase)` to the outbox or a wiring fault without a trigger port.

### Open Questions

- **How the CASE_MANAGER answers a split position.** SYNC-18-005 admits the act
  and re-seeds the sender. Two alternatives stay open: log only, waiting for the
  participant's own divergence fault (SYNC-16-001), or refuse the act, as
  CM-11-012 refuses a full-case reply naming an entry the ledger lacks. Refusing
  makes the stamp a gate after all; revisit when a split is seen outside a test.
  The `Read` answer to a split differs today (SYNC-17-005: WARNING, nothing sent);
  decide both together.

## Commit Discipline

An entry is **committed** once durably appended; in single-node every append
commits. **Emit after commit**: external messages, including the participant
fan-out `Add(CaseLedgerEntry)`, go out only after their entry is committed,
so an act a node claims cannot be rolled back.

Invariants every component touching state, messaging or storage must preserve:

1. **Append-only integrity**: committed entries are immutable, identified by
   content hash.
2. **Deterministic projection**: the same log prefix yields the same state.
3. **Idempotent replay**: reprocessing any prefix, duplicates included, changes
   nothing.
4. **Monotonic visibility**: a replica never regresses its acknowledged
   position. It copies each status an entry carries, id, times and every
   dimension as carried, and carries no local value over it (CM-23-016): the
   CASE_MANAGER never commits a regression, so a ratchet would only make a
   diverged replica disagree further.
   - An entry whose composite state violates the RM↔VF, RM↔D or VF↔D entailments
     is not applied; the replica emits `Create(ProcessingFault)`
     `StatusAssertionRefused/ImpossibleState` to the CASE_MANAGER (RSH-09-006).
   - The carried status is saved even when an object with its id is already
     stored, so the CASE_MANAGER's copy replaces one a trigger stored without
     attaching it (RSH-08-006).
5. **Reject on divergence**: an entry that does not extend the chain is rejected
   and triggers resynchronization.

**A recorded entry is announced once, when it is committed.** The commit tree
persists the entry and fans it out in one `ActTransaction`, so a recorded entry
always has its announcements queued. A rebuilt act that finds its entry recorded
(`CreateLogEntryNode` reuses it) announces nothing (`FanOutLogEntryNode`). Reason:
a second announcement goes out under a new id, which no receiver can tell from a
new message (SYNC-09-002, #5047).

**A commit is `Add(CaseLedgerEntry, target=<case>/ledger)`, with `context` the
case and `inReplyTo` the committed act, and no `result`.** The factory reads all
three from the entry, so no caller names them, and a replica refuses an `Add`
that contradicts its entry at the parse edge. Reason: the `Add` is the act's
positive acknowledgement, and an act a commit causes names its cause in its own
`inReplyTo` (SYNC-02-006 to SYNC-02-010, MSM-05-009, ADR-0204). `<case>/ledger`
is an identity only; do not add a route for it (IE-02-003).

**Keep `Add(CaseLedgerEntry)` ids freshly minted; never derive them.** A
replica refuses an entry that does not extend its tail or arrives before its case
is seeded, then asks for a replay (SYNC-03-001, SYNC-15-001). A derived id would
give the replayed copy the refused copy's id, the seen-before door would refuse it
again from the receipt stub, and the gap would never fill. Stop a duplicate by
not sending it, as above and as the position answer does for an activity already
judged in order (SYNC-18-007, SYNC-21-018).

## The Sync Port Is a Required Argument

Every received use case and BT-backed trigger takes `sync_port` as a required
keyword argument, never `X | None` (HP-01-046, ARCH-10-001, #4187). A committed
entry that is never announced breaks SYNC-02-003, so the port must reach every
commit; the type makes pyright refuse a construction that leaves it out.

**Rule**: when a node sends through the sync port, declare `SYNC_PORT_INPUT`
(required) and read the port with `read_sync_port()` in `initialise()`
(BTND-03-011). Do not check for the port by hand. A run without it then raises
`NoDataAvailable` when the node starts, and `BTBridge` reports an internal error;
a hand-written check is a second place to skip the send and report success
(BT-14-001).

**Rule**: when a node only hands the port on to a nested commit's `BTBridge`
(the embargo relays, `commit_emitted_activity`, `copy_commit`), declare the input
optional and pass the value on unchanged. Do not branch on it. The fan-out node
inside the nested commit requires the port, so a commit that sends still fails
fast. A required read here fails a tree that sends nothing for want of a port it
never uses (a reinvite with no trigger port, #4187).

- The inbox dispatcher gives every semantic the port via
  `with_received_baseline_ports()` (`inbox_port_factories.py`).
- Every received use case passes it to the `BTBridge` constructor through
  `run_received_tree`, which requires it, never as an `execute_with_setup`
  kwarg (`test/architecture/test_use_cases_require_ports.py`).
- Tests that build a use case pass `**use_case_ports(dl)`
  (`test/support/use_case_ports.py`), or `MagicMock(spec=SyncActivityPort)`
  when not about fan-out. `BTTestScenario` injects the real adapter.

A missing port is the fan-out node's `NoDataAvailable`. A node that holds
the commit as its child (`ComposesLedgerCommit`) lets it reach the outer run as an
internal error, so the handler raises instead of reporting `REFUSED` (ADR-0095);
a commit still run as a nested tree must call `raise_if_internal()`. See
[bt-pitfalls.md](bt-pitfalls.md) § "…And That Idiom Is Why `internal_error`
Cannot See a Nested Crash".

## Fan-Out Recipients and the Embargo Gate (CM-10-005, CM-10-006)

Every sender of ledger entries (the fan-out collectors, `SendMissingEntriesNode`,
`AnnounceCaseOnGenesisRejectNode`) applies the CM-10-004 content gate through
`vultron/core/participants/recipients/` (`case_content_recipients()`,
`is_case_content_recipient()`; CM-10-007). A peer that is not an active
participant gets no entries, and its `Reject(CaseLedgerEntry)` replays nothing
and seeds no case.

- **The reject tree checks the sender first** (`SenderIsActiveLedgerParticipantNode`,
  SYNC-03-005, ADR-0115) and answers `REFUSED` before writing replication state;
  the replay and pre-seed gates are defence in depth.
- **A closed peer keeps this one act**: the use case declares `LEDGER_PEER`, not
  `ACTIVE_PARTICIPANT`, because every `ACTIVE_PARTICIPANT` guard refuses a sender
  at RM `CLOSED` (CM-23-018). Its replay stops at its own closure entries
  (`closed_participant_ledger_cutoff()`, CM-23-048).
- **Answering a Reject is the CASE_MANAGER's act alone.** Replication state,
  pre-seed and replay sit in the reject tree's `manager_effects`, in that order,
  behind the factory gate (BT-17-008). A pre-seed whose gate is undecidable fails
  the tree before the replay rather than reading as a skip.
- **Only a joined, inactive participant is paused**: one the active embargo
  withholds, or one the Case Owner removed (CM-31-001).
  `inactive_joined_participants()` names them and the collectors publish them as
  `fanout_withheld`. A participant that has not joined is inert and gets its case
  through the join path (ADR-0213); no pause record is created for it.
- **The pause** is `VultronReplicationState.embargo_paused_from_index`, the first
  withheld `log_index`; a later withheld entry keeps the earlier index. Helpers:
  `sync/nodes/embargo_pause.py`.
- **On admission** the participant is backfilled in log order from that index
  through `send_ledger_suffix()` (the replay's own sender), and the pause cleared.
  A backfill sends entries only, never the case; a participant paused from 0
  buffers it (SYNC-15-004) and its genesis Reject gets the case seeded
  (SYNC-15-002).

Admission is caught at two points:

- **At fan-out.** `SendLogEntryToEachNode` backfills every admitted paused peer up
  to the entry it is sending, covering paths that change state first and commit
  after (for example `terminate_embargo_bt` then `EmitCaseStatusUpdateNode`). It
  recomputes the gate over the whole case, so a closed withheld peer is never read
  as admitted.
- **After an admitting received effect.** A received activity commits and fans out
  *before* its effect admits anyone (CLP-10-006), so
  `BackfillAdmittedParticipantsNode` (`embargo_admission_backfill_nodes()`) runs
  after the effect: accepted Invite, termination `Update(EmbargoEvent)` teardown,
  an honored late Accept (EMB-17-001), and the owner's
  `Update(EmbargoEvent{status: ACTIVE})` activating a revision a paused participant
  already accepted.

An admitted peer's own Reject clears the pause too: its replay resends everything
past its contiguous prefix (SYNC-10-004), and duplicates are idempotent
(SYNC-12-003). Why the gate pauses a whole stream is in
[participant-embargo-consent.md](participant-embargo-consent.md) § "Embargo
Messages Reach Non-Signatories".

## Ingress Never Writes the Ledger (SYNC-13)

`CheckLedgerEntryAlreadyStoredNode` (SYNC-12) treats a stored `CaseLedgerEntry`
as proof its effects were applied and skips `ProcessAndStore`. That is sound only
if the core write path that applies effects is the sole writer. So:

1. Ingress stores no inline object (CLP-10-038), and `_stage_inline_object`
   does not stage a `CaseLedgerEntry` even in the throwaway routing store
   (SYNC-13-002). An adapter pre-store makes the gate skip effects on first
   delivery.
2. `FastAPIIngressAdapter.rehydrate` hydrates the in-memory `Add(CaseLedgerEntry)`
   instead of re-reading it by id, so the inline entry survives for routing
   (SYNC-13-003/004). A bare-string `object_` matches no Add
   pattern (SE-01-006), so the entry would be read as
   `UNKNOWN_UNRESOLVABLE_OBJECT`, and a ledger entry is never fetched (AKM-05-007).
3. Inline nested subtypes survive serialization end to end
   (`serialize_as_any=True`; the entry inside a stored `Add` stays inline in
   `_dehydrate_data`).
4. The wire parser never recurses into `payload_snapshot`; coercing it into a
   typed activity down-casts the entry to `as_Object`.

For tests: a participant must hold the case replica (with its genesis hash)
before it can validate a replicated entry (CLP-08-005). Seed the case on the
peer; never rely on a pre-stored entry.

## Out-of-Order Delivery and the Held Ledger Add (SYNC-10-004)

The transport promises no order, and other implementations may share the wire,
so a replica can get an entry before its predecessor. One drain per actor with
per-recipient lanes (ADR-0112, OX-01-004/005/006) makes this rare, and a replay
does not re-queue an `Add` the outbox already holds for that peer
(SYNC-15-012). The hold below is the backstop for loss, not the steady state.

- **The inbox never defers a ledger `Add`.** The `Add` names its case in
  `context` (ADR-0204), so the unknown-case gate would otherwise queue a
  pre-seed entry instead of letting the tree hold it; `SELF_HOLDING_SEMANTICS`
  in `core/models/events/case_context.py` exempts it (SYNC-15-004).
- **Hold the Add, never the entry alone** (SYNC-14-010). The body intake
  archived is marked as owing a replay on its own `ReceivedActivityRecord`
  (IO-03-009); a `HeldLedgerAnnounce` row indexes it. This is the one hold that
  lands on an already-archived record, so releasing or discarding it leaves the
  archive standing and only gives up the replay (CLP-10-018). Reason: an entry held alone
  can only reach the inbox again inside an Add the replica makes up and
  attributes to the CASE_MANAGER (ISSUE-5012). Both live in the receiver's store,
  never as a `CaseLedgerEntry` (SYNC-14-011), so a restart keeps them.
- **Keyed on `prev_log_hash`**, so the successor of a new tail is one read
  (`HeldLedgerAnnounce.build_id(case_id, tail_hash)`). The operations live in
  `vultron/core/services/held_ledger_announces.py`.
- **On mismatch**, a genuine forward gap (`log_index > tail_index + 1`) is held,
  and a `Reject(CaseLedgerEntry)` is **still always sent** as the loss backstop.
  At-or-behind-tail entries go straight to the reject.
- **On commit**, `ReplayHeldSuccessorNode` (`sync/nodes/replay_held.py`, last in
  the participant arm, and after the seed in every seed tree: the case
  Announce, and both arms of the `Create(VulnerabilityCase)` bootstrap) asks
  `InboxReplayPort` to replay the one held Add that extends the new tail,
  by its own id (SYNC-14-009). That delivery's tree replays the next, so the
  cascade needs no loop and runs the in-order path by construction
  (SYNC-14-008). Reason: running the successor inline made one delivery run
  several trees (CLP-10-005, ADR-0214).
- **Every tree that seeds a case drains**, and its use case's semantic is in
  `_LEDGER_REPLAY_SEMANTICS` so it gets the port. Reason: the reporter's case
  arrives from the report receiver (CBT-01-001), not the CASE_MANAGER whose
  entries it holds, so nothing orders the two; a seed without the drain leaves
  them to the rate-limited replay (SYNC-15-005, #5521).
- **The adapter queues, it never processes.** `InboxReplayAdapter` checks the
  body is held and calls `inbox_append`; the inbox loop pops it afterwards and
  replays it through `process_payload` under the same actor lock, parsed again
  from the held body, so it carries the first delivery's evidence and intake
  archives nothing new. A missing port is a `VultronWiringError`, never an inline
  apply.
- **Replay only after success.** The node runs after the entry is stored (or
  found stored), never on a refusal: an entry refused and held is keyed on the
  current tail, so replaying on failure would loop it into itself.
- **Bounded** (SYNC-14-006, SYNC-14-013): a full holding area drops the Add
  farthest ahead, body and all, with a WARNING; the Reject already sent recovers it.

Enqueuing for another actor means opening that actor's store explicitly
(`store_for_actor`, DL-07-005) and calling `outbox_append` on it.

## No Decision Depends on Arrival Order (SYNC-19)

The ledger's `log_index` is the one order the protocol defines, and eventual
consistency is its guarantee (ADR-0161). Every other arrival order is noise, so a
decision that reads it is a bug against SYNC-19-001. The maintained list of direct
messages and their verdicts is the table in
`docs/topics/case_lifecycle/case_ledger_sync.md` § "Messages the CASE_MANAGER sends
outside the ledger".

- **The CASE_MANAGER's observation order is the order.** Taking concurrent
  assertions from different senders as they arrive is correct: the ledger records
  that order, and the later one is refused with a notice the ledger explains.
  Reason: CLP-14-001 makes that order the case's causal order.
- **Never count on per-recipient order.** Our outbox delivers in order per
  recipient (OX-01-005), which hides reordering in end-to-end runs; a lost
  `Add` replayed later breaks it. Test a race by delivering the messages in
  every order through `LedgerNetwork.receive`, never through the outbox
  (SYNC-19-003).
- **A direct message is stored, not applied.** A message the CASE_MANAGER sends
  outside the ledger stores a record or closes a pending assertion; the replica
  takes its effect from the ledger entry (RSH-08-003). Reason: a message that
  writes case state races the entry that writes it too. The ending notices to a
  paused signatory are the exception: a `Remove` naming a revision the replica
  has not applied activates it first, so either order ends the same (CM-31-042).
- **A replica's answer must not turn on its related entry.** A relayed message can
  arrive before or after the entry it relates to, so a guard reading the state that
  entry changes answers twice differently. Read the state with the related entry set
  aside while it is still open, as the owner's auto-accept reads EM without the
  proposal's own `PROPOSED` entry (`VulnerabilityCase.em_state_without_proposal`,
  #5199). Never set aside a decided entry: dropping an `ACTIVE` one beside a
  `SUPERSEDED` one breaks a register invariant, and the decision is already made.
- **A replica-local index must end where the ledger puts it.**
  `pending_embargo_proposal_index` is written by relayed Invites, by ledger apply and
  by case copies, so every writer filters through
  `VulnerabilityCase.undecided_proposals` and none records a decided proposal
  (EP-08-003). Write such an index idempotently and prune it against the register,
  whichever writer arrives last.
- **A pruned index is no replay latch.** Once an entry leaves the index, it no longer
  marks the Invite as handled, so a redelivered Invite needs a latch that outlives
  the decision. The invitee's automatic answer has an id derived from (actor,
  Invite), and `EmbargoInviteNotYetAnsweredNode` skips an Invite already answered
  (ID-04-004). A deliberate answer keeps a fresh id, so a changed answer is not
  dropped as a redelivery (CM-18-003, IE-10-001).
- **Order one sender's assertions by its `senderSequence`, never by arrival.** Both
  assertions carry the same `ledgerPosition`, so only the sender's per-case number
  tells the CASE_MANAGER which came first (SYNC-21, ADR-0178). It orders an Accept
  and a Reject of one Invite (#5202), and an assertion and the sender's own Leave
  of the case or the embargo (#5203). Do not add a sender-side gate for either;
  the record rejects that option.
- **Expect the relayed Invite before its emission entry.** The CASE_MANAGER commits
  each emission after queueing it (SYNC-09-002), so the steady state delivers the
  Invite first; the replica arm must not need its emission entry.
- **Every new direct message gets a verdict.** Classify it by the rules above, add a
  row to the docs table, and add it to
  `test/core/use_cases/received/test_arrival_order.py` if it can race its ledger
  entries ([`vultron/core/AGENTS.md`](../vultron/core/AGENTS.md) § "Adding a New
  Message Type").

## A Refusal That Extends the Chain Is Divergence (SYNC-16)

When the apply function refuses an entry whose predecessor the replica holds, no
replay can help: the replica's case file has diverged, and the replay resends the
same entry forever (ADR-0142).

- **Report it, never patch it.** The replica sends `Create(ProcessingFault)`
  `LedgerEntryRefused/CaseDiverged` and keeps holding the entry; the CASE_MANAGER
  answers an active participant with a fresh `Announce(VulnerabilityCase)`.
- **Never ledger it.** A fault about applying an entry is replication signalling,
  like the gap Reject; the replica that sent it could not apply its entry
  (SYNC-16-002).
- **Find the case through the refused `Add`.** The fault carries no case
  (ASK-07-006); its `inReplyTo` names the `Add(CaseLedgerEntry)` the
  CASE_MANAGER stored when it sent it, so the fault tree's lookup node
  (`FindRefusedLedgerEntry`, via `announced_ledger_entry()`) reads the entry, and
  with it the case and index, from there, and its miss guard refuses a fault
  naming none (SYNC-16-003, BT-25-009, BT-25-010).
- **A `Reject(CaseLedgerEntry)` names the Add that prompted it.** Its
  `object` is the entry, and `inReplyTo` is required and set by the sender: the
  `Add(CaseLedgerEntry)` on a mismatch or a genesis wait, the
  `Announce(VulnerabilityCase)` after a copy ahead of the chain (RF-08-004).
  `inReplyTo` does not key the derived id, so a resent body names the first copy.
- **One response per failure class.** `CreateProcessingFaultReceivedUseCase`
  maps each class with an effect to a `FaultResponse` (tree builder and a reader
  that never refuses, HP-01-045) in `responses`; a new class adds an entry, never
  a branch in `execute()`, which runs one tree whatever the class (CLP-10-005).
  Every acting class shares the one declared sender rule (HP-01-007).
- **Re-seed a replica only through `ReseedPeerNode`.** It holds the CM-10-004
  gate, the per-peer cooldown and the record of the copy's position, so any other
  trigger for a fresh copy to a replica that holds the case (SYNC-18-005) composes
  it (SYNC-16-004). The genesis pre-seed is a first seed bounded by the replay
  guard instead (SYNC-15-014); both build the copy with `announce_case_to_peer()`.
- **A case stores the ledger position it is a projection of.** Only
  `store_ledger_entry()` moves it, in the transaction that stores the entry, on
  every commit and replica store. A node that saves or snapshots a case it read
  before committing passes it through `at_stored_position()` first, or the save
  puts the position back and the snapshot names a stale one (SYNC-16-015,
  SYNC-16-017).
- **A case never names an entry its chain does not store.** The case is a
  projection of the ledger, so a replica's case lags its chain only while entries
  that have arrived are not yet applied (SYNC-16-005, #7029). A copy ahead of the
  chain, a first seed's or a replacement's, is held as its `Announce`
  (`HeldCaseCopy`, `services/held_case_copies.py`) and adopted when the chain
  reaches its position: `ReplayHeldCaseCopyNode` replays it then, and the Announce
  tree's `CaseCopyAtChainTailNode` lets it adopt (SYNC-16-007). Adopted first, the
  replica would state the copy's position in its `Read` and its empty chain's on
  its next stamp, a position that moves back (SYNC-08-004).
- **Every statement reads one position.** `stated_ledger_position()` is the
  stored case's position, or -1 with the held copy's genesis hash before the case
  is held; the stamp, the `Read` and the backfill `Reject` all call it, so no two
  readers can disagree again (SYNC-18-001).
- **A position never moves back, and a held copy's entries do not move it.**
  `store_ledger_entry()` stores an entry the held copy reflects without touching
  the case, and before the case exists anchors the chain on the held copy's
  genesis hash (`chain_genesis_hash()`); the adoption sets the position
  (SYNC-16-024).
- **A different entry at the position is refused, never stored.** The case
  names no hash for the entries before its position, so it shows a divergence
  among them only at the position's index. `CheckEntryAgreesWithCasePositionNode`
  refuses that entry at ERROR before any effect, and `store_ledger_entry()`
  raises for it, so the chain never names one entry and the case another
  (SYNC-16-025, SYNC-16-026).
- **A stored entry is never replaced.** `store_ledger_entry()` also raises for
  a different entry under the id of one already stored, at any index, so a
  committed entry stays immutable at the one write every path shares
  (SYNC-08-001, #7021). The same entry again writes nothing, since fields
  outside the hash (`published`, `updated`) could still differ. No path
  reaches it today: a commit takes the tail plus one, and a replica's
  already-stored door skips a stored id first. It is defence in depth, so
  the next caller cannot overwrite an entry.
- **A case copy is judged by the position it names.** Chain already past it, or a
  held copy past it: stale, `SKIPPED`, because an old copy can arrive late.
  A different entry at its index, in the chain or the held copy: `REFUSED` at
  ERROR. Otherwise it is adopted at the chain's tail, or held, `DEFERRED`, with a
  copy not behind it replacing the held one, so a copy at the held one's position
  asks for its backfill again (SYNC-16-006). A repeat of an earlier
  Add takes the same judgement, so it replaces the case only while it is still
  current (`services/case_copy.py`).
- **A copy carries each record as the store holds it now.** `_case_for_wire`
  re-reads a participant or report the case holds inline, because a current
  copy replaces the replica's participant records unconditionally; a stale
  inline snapshot regressed a replica's RM (#4797). The CASE_MANAGER skips a
  copy of its own, as it receives its broadcast as a participant: its case is
  the source.
- **Adopt in one transaction.** `SeedAnnouncedCaseNode` writes the
  participants, reports, the case at the copy's position and the held copy's
  removal together (ADR-0146); a split write could leave a held row naming a copy
  that is already the case.
- **An entry the held copy reflects is gated once, before every apply node.**
  `EntryReflectedByCaseCopyNode` stores an entry at or before the held copy's
  position without effects, so no apply node needs its own "copy is past" test;
  `case_file_is_past()` stays for the embargo register's own replays. That
  includes the held refused entry, which the hold drains before any replay
  arrives, and the backfill after a join (SYNC-16-023).
- **An entry past a held copy waits for its adoption.** Once the chain reaches the
  copy its replay is queued but has not run, so `EntryNotAheadOfHeldCaseCopyNode`
  holds a later entry's `Add` for the adoption's drain; applied then, its effects
  would land on a case that does not reflect the entries before it.
- **A held copy row that owes no replay is no copy.** `held_case_copy()` answers
  only while the held `Announce` still owes its replay, so a replay that did not
  adopt leaves nothing that blocks later entries.
- **An empty chain still asks, with a `Read`.** A replica with no stored entry
  states `Read(<case>/ledger)` at index -1 with the case's genesis hash, the held
  copy's before it holds the case (SYNC-16-027, ADR-0204); every `Reject` names an
  object (SYNC-16-028). The CASE_MANAGER replays every entry and sends no copy
  ahead of them. A joiner's first seed asks this way too, so its backfill arrives
  twice, and the already-stored door skips the second.
- **A reflected entry still copies what the copy names by id.** A copy carries
  participants, reports and the active embargo inline but names notes, statuses
  and other embargoes by id; the held row keeps those ids, and
  `StoreRecordsReflectedEntryCarriesNode` stores the records from the reflected
  entry, or the replica ends short of seed-plus-replay (CM-23-016, #5052).
- **Divergence is a starting-state mismatch, not invalid content.** An entry that is
  wrong in itself, like an impossible participant status, takes RSH-09-013's fault:
  a fresh copy cannot repair it (SYNC-16-001).

## Genesis-Unavailable Buffer-and-Reject (SYNC-15)

An entry can arrive before the case is seeded, so `ReconstructChainTailNode`
cannot derive the genesis hash (CLP-08-005). Both case-creation trees emit the
case seed first (CP-09-009, CM-17-009), so this is recovery, not the steady state.

- `ReconstructChainTailNode` writes sentinels (`tail_hash=""`, `tail_index=-1`)
  before FAILURE, and the `ReconstructOrRejectOnMissingCase` Selector in
  `add_log_entry_tree/factory.py` falls back to
  `SendGenesisRejectOnMissingCaseNode`, so a Reject with
  `last_accepted_hash=""` ("replay from genesis") goes out (SYNC-15-001/002).
  Without it the CASE_MANAGER never learns of the failure.
- **Ask once per wait, not once per held entry** (SYNC-15-016/017, ADR-0168). One
  genesis Reject asks for the case and the whole ledger, and the held entries
  drain on seed, so a Reject per early entry only draws duplicate full replays;
  on a loaded host they delayed unrelated messages by about 20 s (#5552). The
  participant records when it last asked about the case (SYNC-15-021), deletes
  that record on seed (SYNC-15-023), and asks again only for an early entry after
  the interval, which is the replay ceiling (SYNC-15-020): the
  `GenesisRejectRecord` read by `SendGenesisRejectOnMissingCaseNode` and deleted
  by both seed nodes. Recovery after a lost
  case copy waits for such an entry: replayed entries inside the interval are
  withheld, so no timer re-asks on a quiet case (ADR-0168).
- **A re-ask is a new activity.** The entry-keyed Reject id repeats for a
  replayed copy of an entry already rejected, and the CASE_MANAGER drops a known
  id as a duplicate (ID-02-001), so a request after the interval must not reuse
  an earlier Reject's id (SYNC-15-017). The genesis Reject passes `asked_at` to
  `send_reject_log_entry`, which joins the derived id's key.

### Pre-Genesis Buffering and Drain on Case Seed (SYNC-15-004/005)

The forward-gap test never fires with no chain, so pre-genesis entries need their
own hold, in the same holding area (ADR-0059):

- `BufferPreGenesisEntryNode` (`sync/nodes/receive.py`) is the first child of the
  `ReconstructOrRejectOnMissingCase` fallback, under `FailureIsSuccess` so the
  genesis Reject limit still runs. It applies no forward-gap check.
- Seeding the case is enough to anchor the chain, because the genesis hash comes
  from the case object alone (CLP-08). The `Announce(VulnerabilityCase)` tree ends
  in the same `ReplayHeldSuccessorNode` the announce path uses, which finds the
  Add keyed on the genesis hash and replays it (SYNC-15-005, SYNC-14-009).

## Reject/Replay Amplification (SYNC-15-003)

A peer that cannot anchor its chain Rejects every replayed entry, so unconditional
replay is a self-sustaining storm that starves unrelated work. The guard in
`vultron/core/behaviors/sync/nodes/replay_guard.py` (`should_replay()` then
`record_replay()`, state on `VultronReplicationState`) bounds replay rate per
peer. Three properties are load-bearing; tests are in
`test/core/behaviors/sync/nodes/test_replay_guard.py` and
`test/core/behaviors/sync/test_reject_tree.py`:

- **Rate limit, not suppression** (30 s at an unchanged position). A permanent
  block would strand a peer whose replayed entry was lost.
- **The cooldown doubles per no-progress replay, capped at 600 s** (SYNC-15-013).
  A fixed one stops the loop only when a round trip beats it, so a slow host
  livelocks; `replays_at_position` resets on progress (#4882).
- **The genesis case pre-seed follows the replay decision** (SYNC-15-014): an
  unguarded pre-seed sends one case per Reject inside a suppressed window.
- **Ask and record are separate.** Record only after at least one entry went
  out; recording a zero-entry decision suppresses the peer's next, genuinely
  stale Reject once the ledger grows.
- **Genesis gets a short cooldown (2 s), not an exemption.** A long cooldown
  starves bootstrap (SYNC-15-001/002 rely on the following replay); an exemption
  readmits the storm, since an unanchored peer reports genesis every time.
- **A genesis Reject the last replay already answered sends nothing**
  (SYNC-15-019, SYNC-15-022 to SYNC-15-025). The 2 s base is shorter than a
  loaded host's handling gap between queued Rejects, so the cooldown alone let
  each one through. Reject of an entry at or below the last genesis replay's
  highest index, within the ceiling, while the recorded position is still
  genesis: no replay, no case copy, record untouched. Reason: the CASE_MANAGER
  cannot rely on a participant from another implementation to ask once; a peer
  that moved past genesis and reports it again has lost its copy.
- **Every limit is a rate limit, never a stop** (SYNC-15-018). The protocol rules
  are `SHOULD`/`MAY`; the numbers and records here are this codebase's
  (`project`, SYNC-15-008 to SYNC-15-014, SYNC-15-020 to SYNC-15-025).

## A Participant Checks with Read(<case>/ledger) (SYNC-17, ADR-0155, ADR-0204)

The CASE_MANAGER learns how far a participant has got only from the participant.
Reason: the gap `Reject` fires only when a later entry arrives, so a lost last entry
before a quiet period leaves the replica behind with no signal on either side.

- **`Read`, never `Reject`, for a check** (SYNC-17-001). `Read` states how far the
  sender has read the case's ledger; a `Reject` of an entry nothing refused would
  mislead other implementations. Its object is the ledger, `<case>/ledger`, by `id`
  and `type` alone, so no position needs a bare entry id, and -1 asks for the whole
  ledger (ADR-0204).
- **One answer**: record the position, replay if behind (SYNC-17-003/004). The
  position stated on every case activity composes the same nodes
  (`create_ledger_position_stage`, SYNC-18-007), never a copy of them.
- **No CASE_MANAGER sweep.** `last_acknowledged_hash` is written only by a stated
  position or a `Reject`, so comparing it with the tail on a timer or on commit
  reads every quiet peer as behind; and a paused peer lags on purpose.
- **Active senders only** (SYNC-17-002): a removed, unconsented or closed peer's
  `Read` is `REFUSED`, with no replication state and no replay; its catch-up is
  CM-10-006's backfill. The Invite resend below is the one exception, so the
  `Read` use case declares `PARTICIPANT` and checks "active" after the resend.
- **Same replay guard.** A `Read` replay goes through `should_replay()` /
  `record_replay()` and the outbox de-duplication, like a `Reject` replay. A `Read`
  can predate entries already in flight, so only the rate bound limits the
  redundant replays.
- **Never ledgered** (SYNC-17-006): a `Read` is an observation (ADR-0152).
- **A fresh id per statement**, unlike a rebuildable send (SYNC-09-002): a repeat
  is a new observation the CASE_MANAGER must answer, and a derived id would be
  skipped as a redelivery (`SyncActivityAdapter.send_read_ledger`).
- **The empty-chain `Read` answers a copy, so its id is derived** (SYNC-16-027,
  ID-04-004): it keys on the case and the copy's position, not the `Announce`, so
  a repeat of the same copy queues one `Read` and a later copy asks anew
  (`SyncActivityAdapter.send_empty_chain_read`). A fresh id would queue one more
  `Read` per copy and leave only the replay rate bound to stop them.
- **A first seed states the copy's position once it is adopted** (SYNC-17-008):
  the copy waits for its chain, so at adoption the case's position is the chain's
  tail (`stated_replica_position`). A replacing copy sends none; its gap goes by the
  SYNC-16-007 `Reject`, or the empty-chain `Read` above. The send is the adoption's
  last effect and a redelivery is stale, so the restart statement, which also uses
  `stated_replica_position`, is what recovers a failed one.
- **The restart round waits for the startup inbox replay** (IE-06-006), so the
  stated tail includes every entry the queue held; a shutdown during that wait
  states nothing (`ledger_position_statements.py`).

## A Position Statement Resends Unanswered Invites (SYNC-20, ADR-0163)

A held position from any roster participant, not removed or closed, has the
CASE_MANAGER resend each Invite it still owes an answer to. Reason: the statement
is the first sign its replica holds the case, so a dropped Invite can now be
answered (CBT-03-003).

- **Runs apart from the active check** (SYNC-20-001). An inert joiner whose Invite
  to the embargo now in force was dropped is the one to ask again; a resent Invite
  is not case content (CM-10-009). Put `ResendOwedInvitesNode` before
  `PeerActiveParticipantNode`, in the `Read` tree and in the stamp stage.
- **Owed is read from the ledger** (SYNC-20-002, `owed_invites`): the last
  `invite_to_embargo_on_case` entry per embargo whose row is `INVITED`, embargo
  `PROPOSED` or `ACTIVE`, deadline not passed; the full-case Invite until a reply
  entry names it. Exclude the Invite the stating activity answers: the stamp is
  read before that activity's commit, so its row still says `INVITED`.
- **Requeue, never rebuild** (SYNC-20-003): `SyncActivityPort.resend_sealed_activity`
  queues the sealed body under its first id; `PENDING` is the outbox refusing a
  second row (OX-06-002) and is not counted (SYNC-20-004).
- **The cooldown is not replication state.** `InviteResendRecord` per (Invite,
  participant), so an inert sender gets a cooldown without SYNC-17-002's forbidden
  replication record. The doubling is `doubling_cooldown_seconds`, shared with the
  replay bound (SYNC-15-013, SYNC-20-005).

## Document Boundary: Internal Spec vs. External Companion

`specs/sync-ledger-replication.yaml` is normative.
`docs/reference/draft-vultron-replication-spec.md` is the external companion
rendering of the same protocol (ADR-0077). When a SYNC requirement changes, update
the companion in the same change.

## SYNC Replication Test Patterns

- **Happy path (SYNC-901).** Two `create_isolated_actor_app` instances plus a
  shared `InProcessRouter` emitter fallback, which POSTs to each app's
  `TestClient` inbox (the only sanctioned in-process transport, ADR-0042 /
  OX-12-003; no hand-rolled `httpx.ASGITransport`). Use `post_actor_inbox` for
  inbound activities.
- **Predecessor mismatch (SYNC-902).** Do not inject via `post_actor_inbox`:
  `CheckLedgerEntryAlreadyStoredNode` can short-circuit before hash validation.
  Call `handle_inbox_item(dl, activity)` directly, then drive outbox replay from
  the CASE_MANAGER.
