---
title: "A spec exception written into one requirement leaves the requirements it overrides unamended, and the code built to it breaks them"
type: learning
timestamp: "2026-11-30T17:30:00Z"
source: ISSUE-6762
signal: spec-contradiction
---

**Trigger.** You add an exception to a requirement ("save for X") or a new
requirement that says one actor may do what another rule forbids, such as
changing a received object before it is recorded.

**Claim.** The exception is written where the new behavior lives, so it is
easy to leave out the requirements that forbid the behavior elsewhere. Those
requirements then still forbid it, and the code built to the exception breaks
them. Tests written for the new requirement pass, because none of them
exercises the forbidding rule.

**Evidence.** The docs PR for CM-35 (#6767) added "save for the tracking-ID
fill of CM-35-004" to RSH-09-010: the CASE_MANAGER records the previous set in
the ledger for a received status that omits `trackingIds`. It did not amend
CLP-07-011 (a received `payloadSnapshot` is the verbatim body, nothing
patched) or SIG-04-001/002 (the snapshot keeps the sender's `proof`, and a
replica refuses an entry whose proof fails to verify). #6762 built the fill as
specified. The in-process tests passed. The pre-push review found that
`inbox_verification.py` already enforces SIG-04-002, so a replica that checks
proofs would refuse every filled entry (PR #6820, held as a draft).

**Implication.** When a spec change adds an exception, search the corpus for
the requirements that forbid the excepted behavior (here: "verbatim",
"patched", "proof"), and amend or reconcile each one in the same change.

**Resolution.** The user dropped the received-status fill from #6762: the
entry stays verbatim, and the carry-over for a received claim moves to #6654
(the case manager's own whole status for each claim).

**Promoted**: 2026-12-11 — the specific case is resolved on main (RSH-09-010 forbids the fill); the general lesson, with its second witness, is Concern #6862, captured in `notes/spec-authoring-rules.md` § "A Rule Change Amends Every Requirement That Restates the Old Rule" and the `plan-issue` skill.
Docs PR: https://github.com/CERTCC/Vultron/pull/7336.
