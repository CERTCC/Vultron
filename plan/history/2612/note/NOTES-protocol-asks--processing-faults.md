---
source: NOTES-protocol-asks--processing-faults
timestamp: '2026-12-08T19:03:21.756506+00:00'
title: Processing faults (with What is recorded, and what is not)
type: note
---

**Archived:** 2026-12-08
**Reason:** delivered and redundant — `_FaultMixin` (adapters/driven/trigger_activity_adapter/fault.py) and `answers_with_internal_error_fault()` (core/behaviors/inbox/nodes/dispatch.py) are built; every design point is an ASK-07 requirement with its reasoning in the rationale (Create not Reject and dedicated type: ASK-07-003; pointer: ASK-07-004/012; authenticated only: ASK-07-002; RFC 9457 and URIs: ASK-07-005/013; no diagnostics: ASK-07-006; inbox catch and retries: ASK-07-011/014/017; not ledgered: ASK-07-008/009; never answered with a fault: ASK-07-019). Tracked #4981 and #6057 are closed. The four-row answer table and the VP-03-010 exclusion rule moved to notes/bt-pitfalls.md § "Asks, Faults and Delivery"
**Superseded by:** ASK-07-001..019; notes/bt-pitfalls.md § "Asks, Faults and Delivery"

---

## Processing faults

`Create(ProcessingFault)` tells an **authenticated** sender that its message
could not be processed. It is one object type, not a port of the simulator's
RE/EE/CE/GE/GI message family, which ADR-0049 declined.

Design points that are easy to get wrong:

- **`Create`, not `Reject`.** `Reject` presupposes something rejectable;
  unreadable traffic provides no such object. `Create(<minted object>)` is the
  established idiom (`Create(CaseProposal)`).
- **A dedicated object type, not a reason field** (SE-08-003).
- **A pointer, never a required echo.** When a payload fails validation, a typed
  copy of it cannot be constructed, because constructing it is what failed.
  Echoing sender-supplied content is also a reflection hazard.
- **Authenticated senders only** (ASK-07-002). Explaining a parse failure to a
  stranger is a parser oracle, and an unauthenticated identity is not a
  trustworthy reply address.
- **RFC 9457 Problem Details, with failure classes as URIs** minted in the
  Vultron namespace (VM-10-001, ADR-0069). The canonical list is then
  dereferenceable and extensible without a schema change.
- **No implementation diagnostics** (ASK-07-006). Faults replicate to every
  participant. Stack traces and parser internals go in the actor's own log,
  governed by `specs/structured-logging.yaml`.

### What is recorded, and what is not

Four things that look alike and are not:

| Situation | Where it lands |
|---|---|
| I read your assertion, understood it, refuse it | refusal notice (`Refuse`) to you alone, not recorded (CLP-05-001, CLP-04-007) |
| I read your ask, my answer is no | `Reject` reply, ordinary recorded entry |
| I could not read what you sent | a fault; the unreadable message is **not** recorded |
| I read what you sent, but processing it failed | an internal-error fault, once, after the rollback (ASK-07-010, ASK-07-015) |

The third is not a decision — nothing was adjudicated, so there is no legible
assertion to snapshot, and CLP-03-002 already excludes unrouteable inbound from
the ledger. Do **not** reach for the refusal notice here: it answers an
assertion that was *understood and refused*.

The fourth row is the inbox's job, not a tree's: one catch covers every received
use case. Send no fault for an attempt that will be retried, only when none
follows, or a retry that succeeds leaves a false fault that closes the ask
(ASK-07-014, ASK-07-017, ASK-07-007).

The **fault statement itself** stays out of the ledger too (ASK-07-008). A fault
reports how a message was handled and changes nothing in the case, so it is not
a case event (CLP-02-013); its sender already holds its own record of the failed
message. Do not add a commit node to the fault use case.

**A fault is never answered with a fault** (ASK-07-019). Each answering fault is
a new activity, so the one-fault-per-activity bound (ASK-07-015) cannot stop two
actors that cannot process each other's faults. The inbox's
`answers_with_internal_error_fault()` exempts a received fault; a new rule that
answers some received activity with a fault excludes a fault, as VP-03-010 does.
