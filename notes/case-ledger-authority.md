---
title: Case Ledger Authority and Assertion Recording
status: active
kind: guidance
description: >
  Rules for the canonical case ledger: participant assertions versus
  CASE_MANAGER-admitted entries, the three authority/address/store questions,
  what belongs in the ledger, one entry per change and one transaction per
  act, the two timestamps, native
  case-initialization entries, the genesis hash, the one fill of a received
  snapshot (omitted tracking IDs), and why an unrecorded transition is
  invisible to every replica.
related_specs:
  - specs/architecture.yaml
  - specs/code-style.yaml
  - specs/case-ledger-processing.yaml
  - specs/case-management.yaml
  - specs/case-proposal.yaml
  - specs/sync-ledger-replication.yaml
  - specs/sync-behavior-trees.yaml
  - specs/embargo-policy.yaml
  - specs/handler-protocol.yaml
  - specs/message-validation.yaml (MV-11-003, MV-11-004)
related_notes:
  - notes/bt-integration.md
  - notes/case-joining.md
  - notes/case-proposal.md
  - notes/demo-interactive-ui.md
  - notes/activitystreams-semantics.md
  - notes/case-communication-model.md
  - notes/participant-embargo-consent.md
  - notes/case-state-model.md
  - notes/configuration.md
  - notes/domain-validation.md
  - notes/embargo-lifecycle.md
  - notes/ownership-transfer.md
  - notes/sync-ledger-replication.md
  - notes/case-ledger-parsing.md
  - notes/case-event-history.md
  - notes/case-ledger-genesis-hardening.md
  - notes/wire-artifact-immutability.md
  - notes/outbox-delivery-reliability.md
  - notes/participant-case-replica.md
  - notes/demo-ci-diagnostics.md
  - notes/rfc-review-rubric.md
relevant_packages:
  - vultron/wire/as2
  - vultron/core/models
  - vultron/core/behaviors
---

# Case Ledger Authority and Assertion Recording

Normative requirements are in `specs/case-ledger-processing.yaml` (CLP). This note
holds the rules that keep code near the commit boundary from repeating known
mistakes.

## Assertions and Admitted Entries

Inbound case-scoped activities from participants are **assertions** by
default: `Add(Note)` asserts that a note was added, `Invite`/`Accept`/`Reject`
that the sender did those things. No `mode = asserted` marker is needed; the
sender role and path already say it. Logging starts when the CASE_MANAGER creates
the case: report receipt and case proposal come before the case, so they write
no entry (CLP-02-013, ADR-0041).

A **canonical `CaseLedgerEntry`** is the CASE_MANAGER's record that an assertion
was **admitted** (CLP-04-007). The vocabulary is *asserted* / *admitted* /
*refused*, never "intent vs event".

The CASE_MANAGER is the single writer of shared history. It receives an
assertion, validates it, appends an entry, and replicates only that entry.
Participant replicas never update shared state straight from peer messages.

## Three Questions That Look Like One (ADR-0088)

Code near the commit boundary asks three questions that all sound like "who is
the CaseActor here?". Conflating any two has produced bugs.

| Question | Answered by | Signal |
|---|---|---|
| Am I the authority? | `resolve_case_manager_id` / `CheckIsCaseManagerNode` | The `CVDRole.CASE_MANAGER` role, and nothing else |
| What address do I route to? | `_find_case_actor_id` | The role-holder's id, or a `ReportCaseLink`-recorded address during bootstrap |
| May *this store* append here? | `DeclineForeignLedgerCommitNode` / `store_for_actor` | Whether the store in hand holds the log |

- **Authority is the role (CM-02-011).** Not a hosting location or URL shape.
  "Case Actor" is a demo label; no protocol logic may branch on the string
  (CM-02-013, `test/architecture/test_role_authority_resolver.py`).
- **Address resolution is downstream of authority** (ARCH-24-005). A `None` from
  `_find_case_actor_id` means "no resolvable address", never "no authority".
- **The store guard is not an authority check** (ARCH-24-005). It raises when a
  commit would mint an index in a store that is not the log's home, which would
  fork the chain; no sanctioned path gets there (CLP-10-014, ADR-0109).
- **A resolver that cannot answer says so.** Never fall back to "the first
  `Service` in the store": a failed lookup must not look like a successful one.

## `CaseLedgerEntry` Is the Canonical Content Object

The canonical object is a neutral `CaseLedgerEntry`, not a renamed copy of the
activity and not the transport envelope. It carries the asserted activity (or a
deterministic snapshot of it) plus the CASE_MANAGER's recording metadata
(`log_index`, `entry_hash`, `received_at`, `prev_log_hash`, `term`). `Add`
is only the replication wrapper around it.

Replicas need the asserted content to rebuild state, so the hash chain is
computed over entries that each include the payload snapshot, never over pointers
to prior assertions.

**`semantic_type` is the registry's label for the payload (ADR-0140).** Every
payload is a valid AS2 activity, and an entry's `semantic_type` must equal the
semantic type the registry assigns to its `payload_snapshot`, including for the
CASE_MANAGER's own acts, which are registry entries with no received use case.
Name the type through `MessageSemantics`, never a string literal: the demo and
per-actor-store harnesses check every written entry against the matcher
(`test/support/ledger_labels.py`), and a ratchet refuses a literal in
`vultron/core/behaviors/` (#4724).

**One shape, one semantic type, and observations are not ledgered (ADR-0152,
proposed).** A pattern never sees the sender, so a CASE_MANAGER act with a
participant's verb and object carries the participant's semantic type; a
replica that must act differently tells them apart after routing, by `actor` and
`attributedTo`. A fact any replica can derive (a passed `Offer` `endTime`, a
completed closure) gets no entry, only the case-file change it causes.

**The field is `semantic_type`, wire key `semanticType` (CLP-02-014).** The
glossary names "event type" as a term to avoid for it. The hash chain hashes
the field under its own name, as `object_id` already is. The former `eventType`
key is never aliased: a stored entry carrying it is refused as an unknown key,
and a received one has it set aside (MV-11-003, MV-11-004, ADR-0175;
`notes/datalayer-design.md`).

## Refusals Go to the Process Log

Only admitted assertions enter the ledger; there is no disposition field.

- A message that cannot be tied to a case or proto-case is a transport/actor
  diagnostic: Python `logging` only.
- A case-resolvable message refused by a precondition guard gets a `Refuse` sent
  to the asserting participant alone (CLP-05-001) plus a log event. Nothing enters
  the hash chain (CLP-04-007). Other participants need canonical history, not
  failed attempts.
- The `Refuse` wraps the refused activity inline, `inReplyTo` its id, with the
  guard's reason in `summary` (ADR-0141, ADR-0196). `create_receive_activity_tree` adds
  it to every tree that commits to a case and has precondition guards
  (CLP-10-022); a tree never sends it itself, nor from `execute()`, and none
  needs an answer of its own: the close-case tree's CM-23-011 refusal takes the
  notice too. A tree whose refusals must be answered otherwise names a
  registered `RefusalNoticeExemption` (`case/nodes/refusal_notice.py`) that says
  how, pinned by `test_received_tree_refusal_notice.py`. A sender-guard refusal and a
  `SKIPPED` repeat get none, and neither does a CASE_MANAGER's refusal of its own
  activity (`EmitRefusalNoticeNode` skips it): a notice to itself is refused on
  arrival (CLP-02-005). A guard that can fail as a repeat implements
  `ReportsIdempotentRepeat` (`behaviors/idempotency.py`), or the stage reads its
  repeat as a refusal and answers it. The reason is read by the sender, so it
  names the sender's own standing only.
- A refusal notice is a `Refuse`, never a plain `Reject`, so a refusal of an
  `Invite` or an `Offer` reaches the refusal-notice use case, not the decline's;
  a participant's `Reject` of a request stays a decline (ADR-0196). Reason: the
  receiver must tell who decided from the message alone.

The Python log is per-actor and ephemeral; never replicate it or rely on it for
protocol semantics (ADR-0019).

## Every Change Is an Entry; Replicas Copy (ADR-0124, CLP-07-013)

Two replicas at the same ledger position hold identical case files only if the
replica decides nothing:

- **One act can commit several entries.** The act's entry comes first, then one
  CASE_MANAGER-authored entry per further change, in write order, each carrying
  the object in full (CLP-07-021): `Add(Object)` with the case as `target` for a
  record that joins one of the case's lists (participants, reports, notes,
  statuses, vulnerability items, case references), `Create(Object)` for any other
  new record, `Update(Object)` for a changed one. Reason: a `Create` names no list,
  so the replica would have to pick one (CM-23-044). A stub Invite is the Invite's
  entry plus an `Add(CaseParticipant)` for the inert invitee.
- **An act whose activity states the change is that change's entry.**
  `Add(Note)[target=VulnerabilityCase]` is applied by copying the note; an invitee's `Accept`
  of the stub Invite is the entry for its consent row and `joined` mark
  (CM-31-012). No second entry records either again (CLP-07-002).
- **A replica copies.** Applying an entry mints no id, reads no clock, reads no
  policy or state outside the case, and runs no lifecycle logic (CM-23-044).
  Lifecycle and policy code runs on the CASE_MANAGER before the commit.
- **Moving the case's position is not a change.** Storing an entry moves the
  case's `ledger_position` to it in the same transaction (`store_ledger_entry()`),
  as part of applying it; it takes no entry of its own (SYNC-16-005).
- **Case file vs. case bookkeeping (CLP-07-014).** The recommendation index,
  offer records and pending markers are the CASE_MANAGER's working records: not
  ledgered, not replicated, never read to compute a case-file value.
- **No allow-list.** A write with no entry is a defect. `NO_REPLICA_EFFECT` in
  `test/architecture/test_ledger_semantic_types_are_replayed.py` lists committed
  types that change nothing a replica holds; it is not a place to park an
  unreplayed write. `EXEMPT` in `test/architecture/test_ledger_commit_coverage.py`
  lists routed activities that commit nothing: each row is a CLP-02-013 ground
  (not a case event) or the open issue that owns the missing commit. A handler
  believed to need no entry that fits no ground is an amendment to CLP-02-013
  first, never a new row.
- **The rebuild check.** Every exchange demo and every `LedgerNetwork` scenario
  is rebuilt from the CASE_MANAGER's ledger into an empty store when it ends,
  and its roster, participant records, consent rows and embargo register must
  equal the CASE_MANAGER's (`test/support/ledger_rebuild.py`, #4294). A test
  that writes the CASE_MANAGER's store outside the ledger on purpose, as setup,
  calls `LedgerNetwork.bypass_ledger()`; a production write with no entry is
  the defect the check exists to find, never a reason to bypass it.

**Pitfall: "one act, one entry".** That reading leaves the second change an act
causes with nowhere to be recorded, and replicas rebuild it with their own ids
and times (#4425).

**Pitfall: "a failed commit is retried by the next act".** It is not: a repeated
trigger starts a new act and a redelivered one stops at its idempotency guard. So
an act never leaves work for a later run: `commit_and_apply_embargo_entries()`
trial-applies, commits every entry and saves the case file inside one
`CasePersistence.transaction()`, and any failure writes nothing. Never add a
stored plan, a finishing node or a per-act repair pass; put the act's writes
inside the transaction instead (CLP-07-015, ADR-0146). A later node that commits
a consequence of the act (the stub re-issue, a relay, a status entry, a close
step, a notice) runs in the same transaction, in one `ActTransaction`
(`vultron/core/behaviors/act_transaction.py`). For every received tree that
commits to a case this is the default: `create_receive_activity_tree` runs the
guarded commit of the act's own entry and every effect after it in one
`{name}Act` block, so a failed received act keeps no entry and a later delivery
is not stopped as a repeat (ADR-0214). A tree runs outside one only by naming a
registered `OneActExemption` (none is registered); a trigger arm passes
`create_case_manager_gated_tree(as_one_act=True)` (#4949). So a received act
never needs "resume" logic for a redelivery: a guard that admits a recorded act
to finish a missing consequence is dead code, because no recorded act lacks
one (#4983).

### Two Meanings of "Reject"

| What | Word | Ledgered? |
|---|---|---|
| A participant's AS2 `Reject` / `TentativeReject` answering an `Offer` or `Invite` | Reject (the activity) | **Yes** — a case event, like the matching `Accept` |
| The CASE_MANAGER's verdict that an assertion does not enter the ledger | **refused** (never "rejected") | No (CLP-04-007) |
| The notice the CASE_MANAGER sends the asserter about that verdict, and a replica's `Reject(CaseLedgerEntry)` sync-repair request | Reject (the activity), about the ledger itself | No — not case events (CLP-02-013) |

The positive verdict is **admitted**, not "accepted". `HandlerDisposition.REFUSED`
is the handler-level form of the refused verdict.

**Pitfall: "a decline changes nothing, so there is nothing to commit".** A Reject
closes a request/reply pair, and whether a pair is open is read from the ledger
(CLP-11-001). An unledgered Reject leaves every replica holding a request that
never closes (#3748).

**Whether an activity is ledgered is not decided per handler.** Every admitted
case event is ledgered (CLP-02-001). CLP-02-013 closes the list of activities
that are not case events, and `test/architecture/test_ledger_commit_coverage.py`
(CLP-09-005, CLP-09-006) fails any routed use case that reaches no commit without one of
those grounds or an open tracking issue. Read that list instead of opening a
design question. A handler only a participant runs, receiving what the
CASE_MANAGER sent, has nothing to commit there: the entry, if the activity is a
case event, is the CASE_MANAGER's at sending (CLP-09-001, CLP-09-003).

## `pending_assertions`: Local Decision-Suppression Memory

Actor-local `pending_assertions` (`vultron/core/models/pending_assertion/`)
suppresses duplicate emits during the canonical round trip. It is temporary local
memory, not a second source of truth. A timeout marks the assertion `timed_out`
and logs an error but never auto-retries; a matching canonical entry clears it.

## Canonical Entry Criteria: What Belongs in the Log

The ledger is a protocol ledger, not a process log (ADR-0019). Each act's entry
has the verbatim asserted AS2 activity (or a deterministic normalization) as its
`payloadSnapshot`, followed by its consequence entries (CLP-07-021).

**Belongs:** `Offer(VulnerabilityReport)`, `Add(Note)`, `Add(ParticipantStatus)`,
`Offer`/`Add`/`Reject(EmbargoEvent)`, the stub and full-case `Invite`s with
their `Accept`/`Reject` (routed through the CASE_MANAGER, PCR-08),
`Announce(VulnerabilityCase)`, and any other activity that changes
protocol-visible state.

**Does not belong:** checkpoint markers (`demo_verification`), runtime
diagnostics, "reached step N" traces, cascade triggers, sentinels, scheduling
events, and anything whose `payloadSnapshot` would be empty or whose
`logObjectId` names the case itself. Those go to Python `logging`
(`specs/structured-logging.yaml`).

**Why:** the ledger is replicated and hash-chained. Non-protocol content would
force replicas to filter it, make the chain sensitive to runtime timing, and stop
operators adding log detail freely.

### `Add` Envelope vs. `payloadSnapshot` Actor

The `Add` envelope's `actor` is always the CASE_MANAGER. The
`payloadSnapshot.actor` keeps the original asserter, and replicas apply the
snapshot's asserter. Never rewrite `payloadSnapshot.actor` to the CASE_MANAGER;
it erases provenance (CLP-07-003).

### An Act and Its Consequences Are Separate Entries

CLP-07-002 bars two entries for the *same* change, but an act and the changes it
causes are different facts. For a `Leave`, the CASE_MANAGER commits the
`close_case` entry, then one participant-status entry per RM transition it writes
for the leaver (`V → D → C` is two), in that order (CM-23-022). Replicas apply
the status entries and never derive a closure path from their own state.

The status entries are the CASE_MANAGER's own writes, so their
`payloadSnapshot.actor` is the CASE_MANAGER; the leaver's act stays attributed to
the leaver in `close_case`. A replica copies each step as carried; it refuses
only a step whose composite state is impossible (RSH-09-006), and then writes
nothing in its place. Every activity-typed RM move works the same way: the
report verdicts, engage/defer and the full-case Invite replies commit the act,
then the status the CASE_MANAGER wrote (`CommitParticipantStatusEntriesNode`,
CLP-07-013); the act's own entry changes nothing on a replica.

### A Sent Message Is Committed After Its Outbox Write (SYNC-09-002)

Queue the activity, then commit the entry that records it; only
`Add(CaseLedgerEntry)` follows its commit, because it delivers the record
(SYNC-09-002, SBT-04-004, ADR-0119). A retry must rebuild the activity under its
first id or it sends it twice; see
[outbox-delivery-reliability](outbox-delivery-reliability.md) § "A Response to an
Inbound Activity Takes Its Id From the Request".

### Commit-Boundary Enforcement

The commit boundary refuses entries that break CLP-07-001 through CLP-07-004
before they enter the chain (CLP-07-005). Failing at commit keeps the chain clean
and surfaces bugs at once instead of as replica divergence.

The CLP-07-003 actor-identity check lives in `CommitCaseLedgerEntryNode`
(`vultron/core/behaviors/case/nodes/lifecycle.py`), where the original
`activity.actor_id` is available, **not** in `_validate_canonical_entry`. A
CASE_MANAGER may legitimately self-assert participant activities (ADR-0088), and
a commit-boundary identity check false-rejects those (#3282). Do not move the
comparison back. `_validate_canonical_entry` checks a signature, never its
author. Who may author an act is decided by sender entitlement at receipt
(HP-01-006, HP-01-007) and by the role gate at commit (CLP-09-001), so no
author-scoped signature set exists; a second one would be read only by tests.

### An Entry Has Two Timestamps, and They Belong to Different Layers

`CaseLedgerEntry.published` is the CASE_MANAGER's **commit** stamp.
`payloadSnapshot.published` is the asserter's **claimed** event time (CLP-14,
CLP-15, ADR-0079). Pick the wrong one and a check is vacuous or falsely refuses.

- Commit-time invariants hold by construction (one writer, one clock). Only the
  conformance harness (`check_clp14_timestamp_invariants`) sees a whole ledger,
  so they belong there; an entry never sees its predecessor, so the model layer
  cannot enforce them.
- Claimed-time invariants (CLP-14-007, CLP-14-008, CLP-14-013, CLP-15-003) cannot
  hold by construction, so they belong in `_validate_entry_timestamps` at the commit
  boundary.

Rules:

1. **Claimed-time monotonicity is per snapshot actor.** Comparing across actors
   is the wall-clock ordering ADR-0079 rejected.
2. **CLP-15-003 is reported, never refused.** The CASE_MANAGER sees arrival
   order, not causal order (ADR-0037). Refusing loses the assertion entirely,
   because the guarded commit precedes the effects (CLP-10-006). Report at
   `INFO` within the clock-skew tolerance, `WARNING` beyond it.
3. **A snapshot built on a participant's behalf carries that participant's
   claimed time**, from the activity that prompted it. Stamping the manager's
   clock under a participant's URI puts a foreign clock in its stream. A snapshot the
   CASE_MANAGER genuinely authors (its own URI, such as the `Leave` closure
   status entries) uses its own clock. A decision the CASE_MANAGER takes for
   someone else, such as an invitation expiry, is its own act, never a
   snapshot under the other party's URI (ADR-0140). Do not copy the CASE_MANAGER's
   clock to any other entry a participant's own entries can follow.
4. **A missing or blank top-level inbound `published` is refused at parse**
   (CLP-15-008, MV-03-002): the wire default would otherwise pose the
   receiver's clock as the sender's claim. A present, non-blank but unreadable
   value stays a schema fault. A nested whole object without `published` is
   refused too, at any depth, except an actor profile, a collection or an
   `EmbargoConsent` row; a typed reference, a URI and a `Link` carry no time,
   and a case preview is a projection of the object it names, read with its
   contents as its sender showed them (CLP-15-011, MV-12-006, ADR-0198,
   ADR-0205). An omitted `updated` is carried as
   absent (CLP-15-007). Rebuild core
   objects from a snapshot through `project_wire_snapshot_to_core`, never
   `Model.model_validate(snapshot)`,
   or the `default_factory` stamps the replica's clock.
5. **Never gate a whole guard on one optional argument.** Gate each check on the
   context it needs, and test enforcement through the production node, not the
   private validator.

CLP-15-001/002 bind the participant and CLP-15-005 forbids the CASE_MANAGER from
reconstructing a participant's causal order; they are verified by
`check_causal_edges` (DEMOMA-22-005), not per assertion.

## Native Case-Initialization Entries (ADR-0041)

The CASE_MANAGER commits every initialization entry natively in
`CommitNativeLedgerEntriesNode` (`vultron/core/behaviors/case/nodes/proposal_ledger.py`)
while handling `Create(CaseProposal)` (CM-22-003, CLP-09-001). The create-case
trigger composes the same node (`create_case_trigger_tree.py`), its creator being
owner and CASE_MANAGER, so both creation paths commit one sequence; do not add a
second copy (CLP-07-013). Order:

1. `create_case` — the `Create(VulnerabilityCase)` the creation queued, its
   sealed body verbatim: one activity, delivered and ledgered (CLP-07-011,
   ADR-0157), actor CASE_MANAGER
2. `create_embargo_event` — `Create(EmbargoEvent)` in full, once per embargo
   the register names (the default embargo, and a contested creation's losing
   terms), actor CASE_MANAGER. The genesis carries only the active embargo
   inline, and a replica copies each record from its own entry (ADR-0124), so
   without it a replica rebuilt from the ledger lacks the end time (#5122,
   VAM-05-016)
3. `add_report_to_case` — actor CASE_MANAGER
4. per seated record, `add_case_participant_to_case` —
   `Add(CaseParticipant)[target=VulnerabilityCase]` carrying the record as
   created (roles, consent rows, its first status), then
   `add_participant_status_to_participant` for each later status (the
   CASE_MANAGER's VALID, ACCEPTED; CM-23-007) — actor CASE_MANAGER
5. `add_case_status_to_case` — actor CASE_MANAGER; the vendor that set the
   genesis status stays in the status's `attributed_to`

An entry's `actor` is always the actor that signs it; `attributed_to` names
the actor that initiated the thing only when that is another actor, and is
absent otherwise, since it would repeat the `actor` (SIG-05-005).

Each later snapshot is the CASE_MANAGER's factory-built activity, sealed and
committed verbatim: the `record_*` methods of `TriggerActivityPort`
(`trigger_activity_adapter/ledger.py`). Core builds no snapshot dict itself
(VM-08-003; `test/architecture/test_no_hand_built_payload_snapshots.py`).
A record is sealed, not stored as an activity (`_seal_record`): it is no
message, and a scan for the messages sent (one `Create(VulnerabilityCase)` per
case, CP-09-009) must not count it. Its id is derived from the CASE_MANAGER and
what changed, so a retry hands back the first sealed body (ID-04-004).

- **Exactly one participant-status entry per participant** (CM-18-007). The
  default embargo is set before PEC state is fixed, so the single snapshot already
  carries the true consent value. A second entry shifts every downstream
  `log_index` and breaks "`log_index` order is causal order".
- **Every creation entry is required.** The first entry that fails to commit
  stops the sequence and the node returns FAILURE, so no later entry lands out
  of order (CLP-07-013, #4442). On both paths the node runs after the `Create`
  is queued (CM-14-011, CP-09-009, SYNC-09-002). Both paths write the case, its
  records, the queued `Accept`/`Create` and the entries in one `ActTransaction`
  (ADR-0146), so a failed entry rolls back all of them and delivery is never told
  of the activities (DL-02-004). A redelivered proposal starts afresh.
- **Step 4 names the vendor** because the vendor set the genesis status. The
  validator checks the signature, not its author, so a single-actor deployment
  (vendor is the CASE_MANAGER) validates too. The report receiver still authors
  no initialization entry (CM-22-003, ADR-0041).

## Per-Case Genesis Hash (CLP-08)

The genesis hash is
`SHA-256(case_id + "|" + format_timestamp(created_at) + "|" + owner_actor_id)`,
the time in the fixed six-digit form (CS-13-007), with `owner_actor_id` the case
owner (`attributed_to` at creation), on every creation
path (ADR-0117). There is one formula, `compute_genesis_hash`, called by the
`VulnerabilityCase` validator when no hash is supplied:

- A creator sets `attributed_to` and passes no hash.
- A replica keeps the `genesisHash` it received. A received case with none
  derives it from its carried `attributedTo` and `published` (ADR-0103).

A computable hash still leaves a targeted-DoS gap; the planned fix is in
[case-ledger-genesis-hardening.md](case-ledger-genesis-hardening.md).

## Snapshots Are the Body Sent

- The stub Invite emit (`_StubInviteEmitBase`) commits its entry through
  `create_commit_log_entry_tree`, and every entry passes
  `_validate_canonical_entry`; there is no bypass (CLP-04-007).
- The `payloadSnapshot` is `json.loads(activity_blob)`, the exact blob the outbox
  delivers (VM-08-003). Core never strips or patches it.
- That Invite commit is the only one (ADR-0109, CM-17-006). An Invite that loops
  back to the CaseActor (for example via `cc:`) would be committed twice; one
  entry per `payloadSnapshot.id` is asserted by the invariant harness (CLP-07-002).
- A received entry's `payloadSnapshot` is the received body verbatim, read from
  `VultronEvent.received_body()` (CLP-07-011). Core never inlines, patches or
  rebuilds it; there is no fallback when the event carries no evidence.
- The one exception is a `LedgerObjectFill`: a status that omits `trackingIds`
  means "no change", so the CASE_MANAGER sets the previous set on the
  snapshot's object, and only a key the object lacks (CM-35-004, RSH-09-010).
  A new omission whose meaning the CASE_MANAGER records needs its own spec
  exception first; see `LedgerObjectFill.filled` in `ledger_payload.py`.
- `_validate_canonical_entry` refuses a bare-string `object` only: its type is
  half the signature. Any other slot is recorded as sent, references included
  (CLP-07-006). Do not add a core-side rewrite to satisfy the validator; fix the
  factory.

## A Store-Local State Change Is Invisible to Every Replica

The ledger is the only channel by which state crosses actors, so **an unrecorded
transition did not happen** for every replica and every ledger-derived check. A
clause like CM-23-033 ("each transition MUST be recorded as a `CaseLedgerEntry`")
is the visibility contract, not bookkeeping.

A replica effect keys off its own entry's `payloadSnapshot.actor`, so one
actor's transition can never be inferred from an entry attributed to someone
else. Hence the CASE_MANAGER's own `RM.CLOSED` needs its own entry
(`CommitRMClosureEntriesNode`, `case/nodes/leave/record.py`); neither
`close_case` (the leaver) nor the Case Owner's own steps can stand in.

Owner-close order: `close_case`, one `TIMED_OUT` `Update(EmbargoConsent)` per
pending Invite, the Case Owner's RM steps, then the CASE_MANAGER's own steps
(CM-23-002, CM-23-014). The settle step comes first because a Case Owner may
hold CASE_MANAGER too, and then its own steps are the boundary. The
CASE_MANAGER's status entry reaching `RM.CLOSED` is the write
boundary; no marker entry follows, because it would record nothing a replica
lacks (ADR-0152). Every boundary check asks `entry_closes_case_manager`
(`core/predicates/case_closure.py`). `close_case` has no replay slot
(CM-23-024, CM-23-044).

- **Recording is best-effort.** The node warns and returns SUCCESS where it
  cannot produce the entry, because a FAILURE would skip the rest of the owner
  arm and the enclosing Selector would misreport it. A nested result flagged
  `internal_error` still raises `VultronBTInternalError`, so a bug never reads as
  a WARNING (#4113).
- **It is committed inline, not through the loopback.** CM-23-002 needs a fixed
  order, which a background outbox task cannot honour. The commit runs where
  `receiving_actor_id == case_actor_id` (ADR-0021), and
  `DeclineForeignLedgerCommitNode` keeps any other store from minting an index
  (CLP-10-014).

**When reviewing any write node, ask what a different actor learns from it.** If
the answer is "nothing", the node is incomplete, and no check that reads the
writer's own store will notice. See
[sync-ledger-replication.md](sync-ledger-replication.md) for fan-out.
