---
source: NOTES-as2-vocabulary-alignment--ledger-and-status-histories-are-named-ordered-collections
timestamp: '2026-12-08T18:56:19.538468+00:00'
title: Ledger and Status Histories Are Named Ordered Collections
type: note
---

**Archived:** 2026-12-08
**Reason:** delivered — #6247 and #6484 to #6486 closed; no notes/ or docs/ page outside the ADRs still names the retired forms
**Superseded by:** ADR-0204; SYNC-16, SYNC-18, MSM-05; add_log_entry_activity in vultron/wire/as2/factories/sync.py

---

## Ledger and Status Histories Are Named Ordered Collections

Issue: #6247. Record: ADR-0204.

**Decision.**

1. The case ledger gets wire identity: `<case>/ledger`, an `OrderedCollection` whose
   items are the entries in order, position = `logIndex`. Identity only — no fetch
   surface; no ledger fetch surface exists today (#5089).
2. The CASE_MANAGER publishes a commit as `Add(CaseLedgerEntry,
   target=<case>/ledger)`, replacing `Announce(CaseLedgerEntry)` (built: #6484). A
   replica receiving it appends to its copy.
3. That `Add` is the positive acknowledgment: it carries `inReplyTo` = the committed
   act and no `result` (below). No separate ack message. A refusal stays the
   refusal notice.
4. Every position statement is `Read(<case>/ledger)[ledgerPosition=N]`. The empty
   ledger's position (log index −1 with the genesis hash, SYNC-18-001) says the sender
   holds no entry; the CASE_MANAGER replays everything after N. This
   replaces both `Read(<bare entry id>)` and the objectless `Reject` replay request
   (SYNC-16-027). The NAK stays `Reject(CaseLedgerEntry)`, pointing `inReplyTo` at
   the `Add`.
5. Each `CaseParticipant` gets `<participant>/statuses` and the case gets
   `<case>/statuses`, both `OrderedCollection`s (identity only). A participant asserts
   with `Add(ParticipantStatus, target=<participant>/statuses)`; the CASE_MANAGER
   records with `Add(CaseStatus, target=<case>/statuses)`. The newest item is the
   current status. Status records are never updated. ADR-0137's one message form per
   act holds.
6. Every case activity carries `context` = the case, the ledger `Add` and
   `Add(ParticipantStatus)` included.

**AS2 basis.** VOC OrderedCollection: members "are assumed to always be strictly
ordered"; pages carry `first`/`last`/`current`/`next`/`prev`/`partOf`/`startIndex`.
VOC Add: "the actor has added the object to the target". Announce is "calling the
target's attention to the object" (issues #179, #196). Primer: `result` is for
"changes of state or indirect outcomes"; VOC Ex 148 is an `Accept` whose `result`
lists the activities it caused.

**Today.** The ledger `Add` is built (#6484): `add_log_entry_activity` names the
ledger, the case and the committed act. Every position statement is
`Read(<case>/ledger)`, and no pattern accepts a bare object id or an objectless
`Reject` (#6485). Both status `Add` forms name their history and case (#6486).
Delivery receipts are an open question
(`docs/topics/future_work/_oq-delivery-receipts.md`).

**Touches.** SYNC-16, SYNC-17 (its "not a request" wording changes: a position at −1
or behind triggers replay), SYNC-18, MSM-05, CLP-10, ADR-0107, ADR-0124, ADR-0156,
ADR-0137 and ADR-0155 (partially superseded by ADR-0204), `READ_CASE_LEDGER`,
`REJECT_CASE_LEDGER_ENTRY`, `ADD_CASE_STATUS_TO_CASE`,
`ADD_PARTICIPANT_STATUS_TO_PARTICIPANT`. The ledger-commit part
(`ADD_CASE_LEDGER_ENTRY_TO_LEDGER` and the notes naming the replication channel,
whose rule "keep `Add(CaseLedgerEntry)` ids freshly minted; never derive them"
stands) is done (#6484), and so are the position statement
(`READ_CASE_LEDGER`, #6485) and the status forms (#6486). What remains is prose:
`notes/case-ledger-authority.md`,
`notes/participant-embargo-consent.md`, `notes/received-status-authorization.md`, and
every docs page naming these forms, among them
`docs/reference/messages/ledger_replication.md` and
`docs/reference/messages/faults_and_acknowledgements.md`.

**Resolved in planning.** The ledger `Add` carries no `result`. An act a commit
causes names its cause in its own `inReplyTo`, so causation is read from effect to
cause, with no ids derived in advance and no waiting for follow-on commits (ADR-0204).
