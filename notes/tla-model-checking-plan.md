---
title: "TLA+/TLC Beyond Hypothesis: Decision and Planning Input for #7339"
status: draft
kind: plan
tracks:
  - "#7339"   # decide whether TLA+/TLC adds value beyond Hypothesis
  - "#5303"   # epic: fewer tests, same confidence
description: >
  Forward-looking input for #7339. It first frames the decision: what TLA+/TLC
  could check that the #6846 Hypothesis machines cannot, with observable
  trigger criteria for yes and for no. Then, only for a yes, it gives a
  focused path: rules to actions, invariants to invariants, generated
  transition tables, model-based replay and trace validation through the
  Hypothesis harness, staged effort, and constraints to revisit. Written
  before planning; re-verify every claim when #7339 is planned.
related_specs:
  - specs/case-ledger-processing.yaml
  - specs/sync-ledger-replication.yaml
  - specs/outbox.yaml
  - specs/idempotency.yaml
  - specs/case-management.yaml
  - specs/em-behavior.yaml
related_notes:
  - notes/property-based-testing-plan.md
  - notes/outbox-delivery-reliability.md
---

# TLA+/TLC Beyond Hypothesis: Decision and Planning Input for #7339

> **Read this first: forward-looking, unverified at time of use.** This note was
> written on 2026-12-11 as research input for #7339, before #6846 (the Hypothesis
> work it builds on) was planned or built. It is not a decision. Every
> `file:line` citation, effort estimate and conclusion was true at `origin/main`
> `c4faf09d3d` and may have drifted by the time you read it. Before acting on it:
>
> - re-check each cited `file:line` and spec ID against current `main`;
> - replace this note's assumptions about the Hypothesis harness with what #6846
>   actually built and measured;
> - treat the suspected flaws (H2–H10) as hypotheses to reproduce;
> - treat §12's constraints as open questions, not settled rules.

This note assumes the Hypothesis work in
[property-based-testing-plan.md](property-based-testing-plan.md) (below, "the
plan") is in place, and does not repeat its harness, rule list or profiles.

## The decision comes first

Issue #7339 asks one question before any TLA+ work: **is there something TLA+/TLC
can do for us beyond what Hypothesis does?** Answer it from #6846's results, using:

- §2, what Hypothesis cannot answer *in kind* (liveness, exhaustive bounded
  search, design before code), as opposed to what it answers slowly;
- §3.1, the trigger criteria for yes, and §3.2, the conditions for staying with
  Hypothesis only;
- §12, which constraints on the Hypothesis side could be relaxed instead (a gap
  that a larger test budget closes is not a reason for TLA+).

Record the answer and the triggers that fired. A "no" closes #7339 with a list of
what would reopen it. Only a "yes" makes §7–§11 the starting point for a plan, and
that plan should cover only the gaps the triggers named.

## 0. TL;DR

- **Default: stay with Hypothesis.** It runs the real code, so there is no
  abstraction gap. It already reaches H1, which the plan's prototype confirmed at
  the use-case tier: two committed entries whose stamps go backwards (plan,
  Appendix A.1, A.3). It can also reach H5 and the other short-sequence suspects,
  though none of them has been tried yet.
- **Invest in TLA+ only when a trigger in §3 fires.** The strongest triggers are a
  liveness question that a bounded run cannot settle (L1–L5; H3, H4), a design
  that has no code yet (case-manager handoff; multi-process actors, H6), and
  findings that only appear past the test budget.
- **The translation is mechanical by design.** Each Hypothesis rule is one TLA+
  action, and each `@invariant` is one TLA+ invariant (plan §3.6). The per-machine
  relations are generated from `machine_tables()`
  (`vultron/core/states/machine_tables.py:221`), not hand-copied.
- **The bridge back to the code is the Hypothesis machine itself.** It replays TLC
  traces as rule sequences (model-based testing). It also emits per-step NDJSON
  that a TLA+ trace spec checks (trace validation), before any production
  instrumentation is needed.
- **Effort, as an increment on the plan:** about 3–5 person-weeks for the
  replication, embargo and ownership modules plus trace validation, against the
  4–7 weeks first estimated. Confidence: medium-low. Tooling still needs approval:
  a JVM plus `tla2tools.jar` is outside the authoritative stack (`AGENTS.md:59`).

---

## 1. What the Hypothesis work already provides

| Provided by the plan | Where | What TLA+ reuses |
|---|---|---|
| Rule list = action list (arrive, process any, deliver, duplicate, drop, replay held, crash outbox, restart, trigger) | plan §3.3, §3.5 | `Next` disjuncts and their names |
| Invariant list S1–S4, S6 | plan §3.5 | TLA+ invariants with the same names |
| Rule ↔ action ↔ code table | plan §3.6 | The refinement mapping |
| Logical clock and arrival-stamp semantics | plan §3.2 | `clock`, `arrivedAt` variables |
| Counterexample → explicit pytest workflow | plan §6 | Stage 5 below |
| A confirmed H1 reproduction | plan A.1, A.3 | A known-bad behaviour to validate the model against |

The model's first acceptance test follows from this. **TLC must find H1 too.** If
the model cannot reproduce a bug the code is known to have, the abstraction is
wrong.

---

## 2. What Hypothesis cannot answer

| Gap | Why Hypothesis is weak | TLA+ answer |
|---|---|---|
| **Liveness** (L1–L5: SYNC-19-002, CM-10-006, CBT-03, OX-13-008/009, EMB-13) | A finite run can show "not yet converged", never "never converges". The plan's teardown check is a bounded safety stand-in (plan §3.5) | Temporal properties under `WF`/`SF` fairness |
| **Exhaustive bounded search** | Random sequences, plus shrinking. Under today's unit budget the gate gets about 8 examples × 10 steps (plan §4.1). That number moves if the plan's C1/C6 change (plan §10); the gap in kind does not | Every interleaving within the bounds |
| **Rare deep interleavings** | A 30-step specific path is unlikely to be drawn. AWS's DynamoDB trace had 35 steps (§9) | Found if within bounds |
| **Designs before code** | It needs code to run | Model the design first |
| **Slow shrinking of a slow system** | The prototype's H1 shrink reached the minimal program, but it ran 317 s to Hypothesis's 5-minute cap, because it cannot prove minimality cheaply (plan A.3) | TLC's breadth-first search returns a shortest counterexample directly |

---

## 3. Trigger criteria

### 3.1 Invest in TLA+ when any of these is observed

Each criterion is observable from the issue tracker, CI logs or the Hypothesis
statistics. Record which one fired in the ADR that approves the tool.

| # | Trigger | How you observe it | Example today |
|---|---|---|---|
| T1 | **A liveness property stays unanswerable.** A convergence or termination question is asked twice, in an issue or review, and the bounded teardown check cannot settle it | An issue that asks "does X always eventually …", with no test that can fail on "never" | H3: is a dead-lettered tail entry ever repaired while the case is quiet (SYNC-17-011)? L4 / H4: does every outbox row terminate, given the accepted crash loss (`drain.py:268-275` vs OX-13-008/009)? |
| T2 | **A bug appears only past the budget.** A `deep` profile failure that the gate profile cannot reproduce, or a shrunk counterexample longer than about 15 steps. Both thresholds are relative to whatever property-test budget the plan settles on (plan §10, C1–C6), so check the budget can't simply grow before treating this as a TLA+ trigger | `deep` workflow artifact; shrunk program length | none yet |
| T3 | **A protocol change is being designed before code exists** | An ADR in `proposed` that changes message order, roles or the commit path | Case-manager handoff: CM-02-014 requires a gap-free handoff, but no code path exists (`offer_case_participant_role_received_tree.py:21`, `:38`; `term` never bumped, `chain.py:285`) |
| T4 | **Multi-process actors are adopted** (H6) | A deployment or ADR change from one uvicorn process per actor (`docker/Dockerfile:65`), or #6402 changing the act's transaction scope | #6402 is open |
| T5 | **A finding cannot be shrunk or reproduced** | `FlakyFailure`; a shrink that gives up (plan A.3); a failure that the `print_blob` replay does not reproduce | Not yet. The H1 shrink reached the minimal 4-step program, then ran on to Hypothesis's 5-minute cap (plan A.3). It becomes a trigger when a finding's shrink stops short of a program that explains it |
| T6 | **Two fixes in a row for the same property** | Two issues closed against the same spec ID (for example CLP-14-003, SYNC-19-002) within a quarter | — |
| T7 | **Cross-replica derivation is changed** | A change to replica-local recomputation, such as the TERMINATE CANCEL set (`vultron/core/models/embargo_apply/changes.py:165-178`) | — |

### 3.2 Stay with Hypothesis only while all of these hold

- Every open question is a safety property over sequences short enough for the
  property-test budget to reach: about 15 steps today, more if the plan's §10
  constraints are relaxed.
- Every Hypothesis finding shrinks to a readable trace and becomes an explicit test
  (plan §6).
- The gate and `deep` profiles find nothing new for two release cycles. That means
  either the code is sound in the explored space, or the space is the wrong one,
  which a coverage review (`event()` statistics) can tell apart.
- The deployment stays one process per actor, and the act is atomic under the
  locks (`vultron/core/behaviors/bridge/lock.py:31`;
  `.../inbox_orchestration/pipeline.py:71`).
- No `proposed` ADR changes the replication, embargo or ownership protocol.

---

## 4. Properties drawn from the repo's own specs

`H?` says whether the Hypothesis plan's machines check the property. "Bounded"
means checked only as safety at the end of a finite run.

### 4.1 Safety (state invariants)

| # | Property | Spec IDs | Code enforcing it | H? |
|---|---|---|---|---|
| S1 | At most one effect per activity id per receiver | ID-02-001, ID-02-003, IE-10-001..004 | `vultron/core/behaviors/case/nodes/seen_before.py:86-151` | yes (tier B) |
| S2 | Manager ledger is a gapless hash chain | CLP-14-005, SYNC-08-005, CLP-04-003 | `vultron/core/behaviors/sync/nodes/chain.py:398-411`; `sync_helpers/ledger_reads.py:140-215` | yes |
| S3 | Every replica's chain is a prefix of the manager's; replica position never regresses | SYNC-08-002/004, SYNC-16-024 | `sync/nodes/receive.py:183` | yes |
| S4 | Commit stamps never decrease in `log_index` order | CLP-14-003 | Nowhere at commit. Checked only post hoc: `test/ci/invariants/common.py:1607`, `:1647` | yes, **fails (H1)** |
| S5 | Only the CASE_MANAGER appends; at most one actor resolves as manager | CLP-09-001, CM-02-001/011, ARCH-24-008/009 | `vultron/core/participants/authority.py:23-43` | partly |
| S6 | Exactly one `CASE_OWNER` at every ledger prefix | CM-21-001, CM-21-023, CM-02-014 | `.../case/nodes/ownership_transfer_apply.py:68-131` | rank 3 |
| S7 | At most one open ownership Offer | CM-21-014 | `.../case/nodes/ownership_offer_guard.py:145` | rank 3 |
| S8 | Register structure: ≤1 ACTIVE, ≤1 TERMINATED, never both; no PROPOSED beside TERMINATED; SUPERSEDED only beside exactly one ACTIVE/TERMINATED | EMB-18-*, EP-08-004 | `vultron/core/states/embargo_register.py:150-182` | rank 2 |
| S9 | A final entry's consent row never changes; a repeated answer is a no-op | CM-18-003, CM-13-005, EMB-17-003/005/006 | `vultron/core/models/case_participant/_consent.py:148-193` | rank 2 |
| S10 | Creation-time embargo init runs at most once per case | EP-04-012 | `.../case/nodes/embargo_resolution.py:80-125` | rank 2 |
| S11 | Joint-state entailments (RM↔VF, VF↔D, PXA↔EM) on every record | CSB-17, CSB-18-001..004 | `vultron/core/states/composite_state_invariants.py:94-296` | rank 5 |
| S12 | Received RM declarations: forward only, never out of CLOSED | RSH-06-001/002, RSH-09-001..003 | `vultron/core/states/rm.py:259-326` | rank 5 |

### 4.2 Liveness (needs fairness on delivery, retry and timeouts)

| # | Property | Spec IDs | H? |
|---|---|---|---|
| L1 | Every active replica eventually equals the manager's case file, under reordering, duplication and loss with retry | SYNC-19-002 | bounded |
| L2 | A paused peer is eventually backfilled | CM-10-006 | bounded |
| L3 | A deferred pre-bootstrap message is eventually replayed or dropped | CBT-03-001..005, IE-06-004/008 | bounded |
| L4 | Every outbox row ends delivered or dead-lettered | OX-13-008/009 | bounded |
| L5 | An embargo eventually ends at its end time via one path; overdue Invites time out | EMB-13-003/006, CM-18-002 | no |

Every "bounded" row is a T1 candidate.

---

## 5. Suspected flaws

Status: **C** = confirmed by a prototype, **H** = hypothesis, **A** = accepted by
design but in conflict with a spec.

| ID | St. | Hypothesis | Evidence | Who checks it |
|---|---|---|---|---|
| **H1** | **C**¹ | **Commit stamps decrease.** The stamp is the arrival time, read before the message queues for the locks (`mailbox.py:191-193`). A held message replays at its original stamp (`_process_payload.py:231-239`). Triggers read their clock inside the lock (`act_instant.py:84-97`). The commit stamp is that instant (`chain.py:398-411`), and envelope `published` is copied from it (`vultron/core/models/case_ledger/record.py:201-202`). A docstring still says these hold "by construction" (`sync/nodes/canonical_entry.py:258-262`) | Plan A.1: two applied notes commit at `:14.39` then `:12.39`. Plan A.3: the stateful machine finds it unaided in about 4 s and shrinks it to 4 steps | Hypothesis (done). TLA+ only to explore fixes |
| **H2** | H | **A replica has zero owners mid-transfer.** The prefix after the first `Update` has no `CASE_OWNER`. The code's docstring says the order is chosen so no replica holds *two* owners (`ownership_transfer_apply.py:112-113`), but CM-02-014 also forbids *none* | `ownership_transfer_apply.py:105-118` | Hypothesis rank 3 (S6 at every prefix) |
| **H3** | H | **A lost tail entry is never repaired while the case is quiet.** Gaps are noticed only when a later entry or position statement arrives | SYNC-17-011; `receive.py:183`, `:243`; `bookkeeping.py:119-136` | **TLA+ (T1)**. Hypothesis shows "stale at teardown" only |
| **H4** | **A** | **A hard crash mid-batch loses outbox rows.** ADR-0066/0112 accept this (`drain.py:268-275`). It conflicts with OX-13-008/009, and the note contradicts itself (`notes/outbox-delivery-reliability.md:57-58` vs `:91-92`) | `drain.py:298-311` | Policy decision first; then TLA+ L4 with `Crash` (T1) |
| **H5** | H | **The once-per-case default-embargo guard rests on a false premise.** Its docstring says "the register never returns EM to `NONE` once it has left it" (`embargo_resolution.py:92-93`). But a register whose only entry is REJECTED derives `NONE` (`embargo_register.py:185-199`; the EM table also has REJECT: PROPOSED→NONE, `em.py:91-93`) | as cited | Hypothesis rank 2 |
| **H6** | H | **Single-writer and dedup rest on process-local locks.** The doors and intake sit outside the act's transaction (#6402 open). A unique `(case, log_index)` constraint was not found (not re-verified) | `lock.py:31`; `pipeline.py:71`; ADR-0214 `:130-131`; `docker/Dockerfile:65` | **TLA+ (T4)**: split `ProcessInbox` into read-door and write steps with 2 workers |
| **H7** | H | **Lock order is not arrival order** (BT-11-001 requires FIFO) | `pipeline.py:164`; `bt_bridge.py:256` | Hypothesis: `process_any` (plan §3.3) |
| **H8** | H | **Partial failure re-sends the whole activity to every recipient** | `vultron/adapters/driven/http_delivery.py:179-193` | Hypothesis: `deliver(dup=True)` |
| **H9** | H | **A dead letter leaves an order gap in its lane** | `.../fastapi/outbox_lanes.py:41-43` | Hypothesis (safety). L1 is TLA+ |
| **H10** | H | **The runtime joint check admits F without Accept** ("the protocol's runtime check is unchanged") | `vultron/measure/baselines/joint.py:40-45` | Hypothesis rank 5 |
| — | — | OX-13-002 says the attempt budget MUST be configurable, but it is a constant | `.../outbox_handler/bookkeeping.py:45` | Direct fix |

¹ Confirmed at the use-case tier, where each act runs at its arrival stamp. A
reproduction through `process_payload` and a real lock race is still owed (plan §9).

One hypothesis is **probably refuted**: an Invite sent while its commit rolls back.
The outbox append runs inside the same SQLite transaction, and the drain is notified
only after commit (`vultron/adapters/driven/datalayer_sqlite/transaction.py:121-162`;
`.../queues/mailboxes.py:147-189`). Model the outbox append and the commit as one
action.

---

## 6. Implementation facts that fix the model's grain

| Surface | Implemented behaviour | Evidence |
|---|---|---|
| Inbox accept | Proofs, parse and addressing are checked; the arrival is stamped; 202 plus a `BackgroundTasks` job. Nothing is stored before the 202 | `.../routers/actors/_routes/mailbox.py:96-206`, `:191-197` |
| Per-actor serialization | One `asyncio.Lock` per actor, held across the thread hop | `.../inbox_orchestration/pipeline.py:64-78`, `:163-165` |
| Process-wide serialization | One `threading.RLock` over every BT run | `vultron/core/behaviors/bridge/lock.py:31`; `bt_bridge.py:256`; `act_instant.py:84-131` |
| Triggers | Take only the BT lock; read the clock inside it | `bt_bridge.py:256`; `act_instant.py:84-97` |
| Dedup | By activity id, at ingress and at the seen-before door | `.../inbox_orchestration/ingress.py:269`, `:314`; `seen_before.py:86-151` |
| Atomic act | Commit plus effects in one `ActTransaction`; intake, clock decision and refusal sit outside it | ADR-0214 `:126-131` (#6402 open) |
| Verdict → record | Applied/skipped → archive; refused → bodiless stub; deferred → holding | ADR-0214 `:133-139`; `vultron/core/behaviors/inbox/nodes/dispatch.py:61-64` |
| Outbox | Pops a batch; per-recipient lanes; re-appends stalled rows. 3 HTTP retries, 3 attempts per pass, 12 in total, then dead letter | `.../outbox_handler/drain.py:253-311`; `http_delivery.py:72`, `:191-193`; `bookkeeping.py:45`, `:55`, `:119-136` |
| Outbox write vs commit | Emit writes the outbox row before the ledger commit, in one transaction | `vultron/core/behaviors/helpers/emit.py:40-55`; `sync/commit_tree.py:51-57` |
| Replica apply | Already stored → success; no case → hold plus genesis Reject; hash mismatch → hold if ahead, always Reject with the last hash | `sync/add_log_entry_tree/factory.py:64-200`; `receive.py:183`, `:243`, `:269`, `:437-480` |
| Manager repair | On a Reject: update peer state, pre-seed an Announce, replay missing entries (rate-bounded) | `sync/reject_tree.py:22-120` |
| Before bootstrap | DEFERRED, held per case, replayed on bootstrap at the held stamp, dropped on expiry | `inbox_pending_queue.py:252`; `dispatch.py:146`; CBT-03-001..005 |
| Deployment | One uvicorn process per actor container, `--reload` | `docker/Dockerfile:65` |

**Grain: one act of one actor is one TLA+ action**, which is one Hypothesis rule.
This holds only while T4 has not fired.

**Where code and formal protocol diverge.** The RM and EM tables match the
formal-model docs (`rm.py:132-170` vs
`docs/topics/process_models/rm/formal_model.md:105-113`; `em.py:80-112` vs
`docs/topics/process_models/em/formal_model.md:205-209`). The divergence is in what
the docs leave out:

- **Asymmetric admission.** A receiver admits any forward RM move, and a trigger
  admits only adjacent steps (`rm.py:271-326`; RSH-06-001; RSH-09). A peer's view
  of RM is therefore its own variable.
- **The runtime joint check is incomplete** (H10).
- **No CASE_MANAGER handoff exists** (T3). Model the manager as a constant.
- **Replica-local derivation** (T7). Check "replica register = manager register
  at index i".

---

## 7. Translation path: Hypothesis machine → TLA+

### 7.1 Rules → actions, invariants → invariants

| Hypothesis | TLA+ | Notes |
|---|---|---|
| Machine fields (`net` stores, `pending`, `clock`, the outbox in each store) | `VARIABLES ledger, held, seen, outbox, inflight, net, deferred, clock, arrivedAt` | One variable per field that an invariant reads |
| `@initialize genesis` | `Init` | 1 case, manager M, participants P1 and P2 |
| `@rule` *name(args)* | *Name(args)* `==` guard `/\` primed updates | Same name and argument names. The `@precondition` becomes the enabling guard |
| `st.data()` draws ("which", "item") | `\E i \in DOMAIN pending[a]`, `\E m \in net` | Hypothesis samples; TLC enumerates |
| `@invariant` *name* | *Name* `==` state predicate, listed under `INVARIANT` | Same name; the docstring's spec ID goes in a comment |
| teardown convergence check | `L1 == <>[](\A r: ledger[r] = ledger[M])` under fairness | Becomes a real temporal property |
| Rule-enable flags (`crash_enabled`) | `CONSTANT CrashOn` | Model-check with and without |

The action set follows the plan's §3.6 table: `Accept`, `ProcessInbox`, `Trigger`,
`Deliver`, `Duplicate`, `Drop`, `HandleReject`, `ReplayDeferred`,
`ExpireDeferred`, `DrainPop`, `Requeue`, `DeadLetter`, `Crash` and `Restart`.
`DrainPop`, `Requeue` and `DeadLetter` split the plan's single `crash_outbox` rule
and the retry counter out of `http_delivery.py`, which Hypothesis exercised only
through patched failures.

### 7.2 Generating transition tables

`machine_tables()` (`machine_tables.py:221`) returns typed `MachineTable` rows
(`:121`) of `MachineTransition` (`:105`) for every `ProtocolMachine` (`:78`).
A ~50-line script, `uv run`, emits one `.tla` module per machine with
`<Machine>Next == { <<from, trigger, to>>, ... }` as a constant set. Check it
in CI: regenerate and diff, the same pattern as the CSAF regeneration check
(`pyproject.toml` dev-group comment on `datamodel-code-generator`). The RM, EM
and PEC relations then cannot drift from the code. Cross-check reachable counts
against `vultron/measure/baselines/walk/solver.py:118` and
`vultron/measure/baselines/walk/size.py`.

### 7.3 Abstraction choices

| Concrete | Abstract | Why it is safe | Risk |
|---|---|---|---|
| SHA-256 entry hash | `<<idx, obj>>` | The chain checks equality only | Misses hash-input bugs (Hypothesis covers them) |
| Activity UUIDs | small set `Ids` | Dedup is by equality | — |
| Datetimes | `1..MaxTime`, ordered | CLP-14-003 is an order property | Window guards (`chain.py:383-395`) abstracted to a predicate |
| HTTP, retries | bag `net` plus `attempts` counter, `MaxAttempts = 2` | Only reaching dead letter matters | — |
| Signatures, Pydantic validation, AS2 parsing | omitted | Hypothesis and example tests cover them | Abstraction gap, mitigated by §8 |
| Participants | `SYMMETRY Permutations({P1, P2})` for safety | Interchangeable | Not with liveness. I did not verify that caveat from a primary source |

---

## 8. The bridge back to code: the Hypothesis machine

### 8.1 Model-based testing (TLC → code)

1. TLC writes behaviours: a counterexample with `-dumpTrace json cex.json`, or random
   traces with `-simulate file=…,num=…`
   (<https://github.com/tlaplus/tlaplus/blob/master/general/docs/current-tools.md>).
2. A small replayer reads each step's action label and arguments, then calls the
   **same-named rule** on a fresh `ReplicationMachine`, with Hypothesis's draws
   replaced by the trace's choices. Every `@invariant` runs after each step, so the
   real code is checked at the model's chosen interleaving.
3. A divergence, where the model allows a step that the code refuses or the other
   way round, is either a code bug or a model bug. Either way it becomes an explicit
   pytest (plan §6).

This is what MongoDB reported as "highly successful" for Realm Sync, while their
trace-checking of the Server was "impractical" (Davis, Hirschhorn, Schvimer,
"eXtreme Modelling in Practice", PVLDB 13(9), 2020,
<https://arxiv.org/abs/2006.00915>; I read only the abstract).

### 8.2 Trace validation (code → TLC)

1. **Source 1, no production change:** the machine writes one NDJSON line per rule,
   holding the action name and the variables it changed, as the trace-validation
   paper recommends.
2. **Source 2:** the manager's ledger from demo CI runs (`test/ci/invariants/`;
   `vultron/measure/history/derive.py:989`). Each entry maps to
   `IsEvent("Commit")`.
3. **Source 3, later:** DEBUG NDJSON at the production linearization points
   (`inbox.accept`, the `seen_before` verdict, `ledger.commit`, `outbox.append`,
   `outbox.pop`, `replica.apply`/`hold`/`reject`) through the structured logger.
4. Write `VultronReplicationTrace.tla` per Cirstea, Kuppe, Loillier and Merz: load
   with `ndJsonDeserialize(IOEnv.TRACE_PATH)`, wrap each action as
   `IsEvent(e) /\ Action`, and accept on `TLCGet("stats").diameter - 1 = Len(Trace)`.
   Partial logs are allowed, and TLC fills unlogged variables nondeterministically
   (<https://arxiv.org/abs/2404.16075>, v2; tools at
   <https://github.com/lbinria/trace_validation_tools/>).

Source 1 makes the `deep` profile a trace generator. Thousands of real executions
per night get checked against the spec, which is the drift alarm.

---

## 9. Tooling and evidence (first-party)

- **AWS.** Model checking found a DynamoDB bug whose "shortest error trace …
  contained 35 high-level steps". The same paper says of code conformance: "we do
  not know" (Newcombe et al., CACM 58(4), 2015; excerpt at
  <https://lamport.azurewebsites.net/tla/amazon-excerpt.html>).
- **TLC.** `-simulate`, `-dumpTrace json|tla`, `-dump dot`, `-workers auto`. Needs
  Java 11+; `java -jar tla2tools.jar` (<https://github.com/tlaplus/tlaplus>).
  Latest stable v1.7.4 (2024-08-05), plus a rolling v1.8.0 pre-release, per the
  GitHub releases API as checked for the first version. Not re-checked today.
- **Apalache.** Symbolic, bounded, "still experimental"; v0.63.0 (2026-11-10)
  (<https://apalache-mc.org/docs/apalache/index.html>). Useful for inductive checks
  of S2 and S3.
- **Quint.** `quint run --mbt --out-itf` emits ITF traces. The only official
  connector is Rust (<https://quint.sh/docs/model-based-testing>). The §8.1 replayer
  makes a Python connector unnecessary.
- **Modelator.** Python, Apalache-based; last push 2025-03-12. Low maintenance
  (<https://github.com/informalsystems/modelator>).
- **Hypothesis stateful.** <https://hypothesis.readthedocs.io/en/latest/stateful.html>;
  details in the plan.

---

## 10. Staged plan, as increments on the Hypothesis work

The premise is that the plan's spike 1 has landed: the machine, `example_reset()`,
the `at=` threading and the `deep` profile. The "was" column is the first version's
estimate.

| Stage | Was | Now | Starts when | What is saved |
|---|---|---|---|---|
| 0. Approval and tooling: ADR, JVM in CI via `actions/setup-java`, pinned jar with checksum, `formal/` directory, devcontainer JDK (deployment-adjacent, needs approval) | ½–1 day | ½–1 day | a §3.1 trigger fires | nothing |
| 1. `VultronReplication.tla`: S1–S4, then L1 and L4 under fairness, with and without `Crash` | 1–2 wk | 4–7 days | Stage 0 | Variables, actions and invariants are already named and validated against code. H1 is a known-bad acceptance test |
| 2. `VultronEmbargo.tla`: S8–S10, register equality, L5 | 1 wk | 3–5 days | Stage 1, plus the plan's rank 2 machine | Generator script (§7.2); H5 already settled by Hypothesis |
| 3. `VultronOwnership.tla` and joint state: S6, S7, S11, S12; handoff design (T3) | 1 wk | 3–5 days, plus the handoff design itself | T3 fires, or after Stage 2 | Rank 3 machine. The handoff part is new work |
| 4. Trace validation: Source 1, then Source 2, then Source 3 | 1–2 wk | 4–6 days | Stage 1 stable | Source 1 needs no production change |
| 5. Counterexample → code replay → pytest | per finding | ½ day per finding | any | The §8.1 replayer replaces a bespoke in-process driver |
| **Total, Stages 1–4** | **4–7 wk** | **≈ 3–5 wk** | | Confidence: medium-low |

Order of first checks in Stage 1: (1) S3 and S2 as a smoke test; (2) H1 found by TLC
as the acceptance test; (3) S1 under `Duplicate`; (4) L1 with `DeadLetter` and no
later trigger, which is H3; (5) L4 with `Crash`, which is H4, after the policy
decision.

Bounds for Stage 1: `Actors = {M, P1, P2}`, 1 case, `MaxEntries` 3–4, `MaxBag` 4–6,
`MaxAttempts = 2` and `Times` as a small ordered set.

---

## 11. Risks and limits

- **Two harnesses drift.** The machine and the spec each encode the action list.
  Mitigations: identical names, the §8.1 replayer in CI, and §8.2 Source 1 trace
  validation every night.
- **State explosion.** The duplicating bag is the main blow-up. Bound `MaxBag`, use
  `SYMMETRY` for safety only, use `-simulate` for depth, and Apalache for inductive
  S2/S3.
- **Semantic churn.** There are about 86 `MessageSemantics` members
  (`vultron/core/models/events/base.py:30`). Model mechanisms (chain, door, outbox,
  register, consent), not semantics.
- **Atomicity premise.** Everything assumes one act is one action. T4 voids it.
- **Skill and owner.** Nobody writes TLA+ in the repo today. Without a named owner,
  the specs rot. That argues for waiting for a trigger rather than starting
  speculatively.
- **Process.** A new tool needs approval and an ADR (`AGENTS.md:59`, `:188`). A
  finding that changes protocol behaviour goes to specs/ADRs first.

---

## 12. Constraints to investigate, not assume

The plan's §10 lists the test-suite constraints that limit Hypothesis. Several of
them also move the TLA+ triggers, because a deeper Hypothesis budget postpones T2.
This section lists the constraints this report took as given on the TLA+ side.

| # | Constraint taken as given | Source | Effect on this report | If it were adapted | How to find out |
|---|---|---|---|---|---|
| K1 | **Hypothesis depth is capped by today's unit budget** | plan §4.1; plan §10 C1–C6 | T2 fires at about 15 steps; §2 treats depth as a large gap | A property-test budget and a faster harness shrink the depth gap. T2 then fires later, or for fewer bugs | The plan spike's depth-vs-budget curve |
| K2 | **A JVM is outside the stack, and a devcontainer JDK is deployment-adjacent** | `AGENTS.md:59`; §10 Stage 0 | Stage 0 is framed as a big approval | TLC can run only in a CI job (`actions/setup-java`) or a throwaway container, with no devcontainer or runtime change. That narrows the approval to one CI-only tool. CI workflows are in agent scope, but the new tool itself still needs approval | Ask the maintainer whether a CI-only JVM is an acceptable scope |
| K3 | **Wait for a trigger, because nobody writes TLA+ today** | §11 | No TLA+ work starts until §3.1 fires, so the skill is absent when it's needed | A small time-boxed learning spike, such as the H1 kernel only (manager, one replica, a stamp and a lock), builds the skill and tests the §7 translation path cheaply. T3 (the case-manager handoff) may need TLA+ as a design tool soon anyway | Time the kernel spike takes; whether TLC finds H1 in it |
| K4 | **Stage 1 bounds sized for a laptop** (`MaxEntries` 3–4, `MaxBag` 4–6) | §10 | Bugs needing more entries or messages are out of reach | A scheduled CI job on a larger runner, `-simulate` for depth, or Apalache for inductive S2/S3 lifts the bounds | State counts and run time at each bound step |
| K5 | **"Two release cycles with nothing new" as the stay signal** | §3.2 | An arbitrary window | Tie it to coverage instead: `event()` statistics showing every rule and every refusal branch was exercised | Rule and branch coverage from the `deep` profile |
| K6 | **One act is one atomic action** | §6; `lock.py:31` | The model's grain depends on it; T4 voids it | Already a trigger, not a fixed assumption. Listed here so a change to #6402's transaction scope is caught as one | Watch #6402 and the Dockerfile's process count |

---

## Appendix A: embargo actions → code

| Action | Trigger use case | Received use case | Lifecycle / tree |
|---|---|---|---|
| Propose | `vultron/core/use_cases/triggers/embargo/propose.py:30` | `.../received/embargo/invite.py:172` | `vultron/core/services/embargo_lifecycle/proposals.py:96` |
| Revise | `.../triggers/embargo/revise.py:30` | same Invite path | `vultron/core/behaviors/embargo/trigger_tree/proposal.py:176` |
| Accept / Reject (consent) | `.../triggers/embargo/accept.py:60`, `reject.py:57` | `.../received/embargo/accept.py:85`, `reject.py:32` | `.../embargo_lifecycle/answers.py:47`, `consent.py:138` |
| Activate / reject (owner) | `.../embargo/trigger_tree/answer.py:294`, `:332` | `.../received/embargo/owner_decision.py:72`, `:111` | `.../embargo_lifecycle/activation.py:136`; `.../embargo_register/builders.py:50-69` |
| Terminate | `.../triggers/embargo/terminate.py:57` | `.../received/embargo/terminate.py:37` | `.../embargo_lifecycle/activation.py:86`; `builders.py:77-95` |
| Threat teardown | — | — | `vultron/core/behaviors/status/nodes/threat_termination.py:84` |
| Default init | — | — | `vultron/core/behaviors/case/embargo_tree.py:59`; `.../embargo_lifecycle/creation.py:129` |
| Register step | — | — | `vultron/core/models/embargo_register/step.py:188-252`; `vultron/core/models/case/_embargo.py:60-92` |
| Consent write | — | — | `vultron/core/models/case_participant/_consent.py:101-219` |

This appendix came from a delegated survey in the first version. None of these
files changed between `23e8c1c6e0` and `c4faf09d3d` (`git diff --name-only`). I
did not re-read every line.
