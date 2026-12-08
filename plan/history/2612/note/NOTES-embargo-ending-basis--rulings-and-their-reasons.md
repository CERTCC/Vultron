---
source: NOTES-embargo-ending-basis--rulings-and-their-reasons
timestamp: '2026-12-08T18:59:25.986408+00:00'
title: Rulings and Their Reasons — delivered teardown-cause and outlive-goal rulings
  (embargo-ending-basis)
type: note
---

**Archived:** 2026-12-08
**Reason:** delivered — EMB-13-018 (teardown cause, #6895 closed); outlive goal #6899, #6901 closed
**Superseded by:** EMB-13-018; CEH-04-019, CEH-04-020, CEH-08-001..006; VP-09-003, CSB-18-004, RSH-03-007; ADR-0226; vultron/measure/preferences, vultron/config/shadow.py outlive_allowance

---

- **The cause of a teardown is on the ledger.** An automatic teardown is a
  cascade of CASE_MANAGER entries started by the status update that set P, X or
  A. Reason: the reason for the teardown therefore belongs on that status update,
  not on a new act.
- **"The embargo does not outlive P, X or A" is a measured goal**, read from the
  ledger as it happened. Reason: the protocol's rule is instantaneous logic (a
  public vul makes the embargo moot, so it ends, VP-09-001), but a case lags the
  world. A participant notices and sends a status, which the CASE_MANAGER records
  on receipt; adopting a non-owner's P, X or A into the case, which starts the
  teardown, waits for the Case Owner's authorization by default (RSH-07-001),
  automatic or by a person. So P and an active embargo can hold together for a
  while, in the world and possibly in the case, and the measure reads that lag.
- **The rule centers on P.** Reason: X implies P, so it ends the embargo the same
  way, while A does not imply P (attacks can be seen without the vul being
  public), so A SHOULD end the embargo but is not required to (VP-09-003).
- **The SHOULD for A applies after adoption** (VP-09-003, ADR-0226). A case may
  declare A and keep its embargo; this codebase ends it in the adopting act as
  best practice (CSB-18-004, RSH-03-007, both `project`). Reason: A does not
  make the embargo moot, so declaring it does not contradict an active embargo.
- **A is judged like P and X, beside the time the embargo had left.** Every
  reading, A included, gets the 24-hour verdict, and records the delta from the
  first report to the exit, the time the embargo had left then, and the delta's
  share of it. Reason: the maintainer on #6899, "Yes, keep A's 24h pass/fail",
  and the share answers "was the embargo meaningfully shortened by the
  discovery of attacks occurring?" (CEH-08-004, CEH-08-005).
- **The goal is met within an allowance**, a documented **protocol default of 24
  hours** (`EMBARGO_OUTLIVE_ALLOWANCE`, a parameter of `path_preferences`), made
  configurable later (#6901). Reason: a small gap between the signal and the end
  is close enough.
