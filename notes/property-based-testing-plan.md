---
title: "Property-Based Testing with Hypothesis: Planning Input for #6846"
status: draft
kind: plan
tracks:
  - "#6846"   # explore property-based testing with Hypothesis
  - "#5303"   # epic: fewer tests, same confidence
description: >
  Forward-looking research input for planning #6846: where Hypothesis
  property tests would add value (a stateful ledger-replication machine
  first), how the harness would drive the real use cases, how it fits the
  repo's test rules, spike exit criteria, and which inherited test-suite
  constraints the spike should measure rather than assume. Written before
  planning; every conclusion is to be re-verified when #6846 is planned and
  built.
related_specs:
  - specs/testability.yaml
  - specs/case-ledger-processing.yaml
  - specs/sync-ledger-replication.yaml
  - specs/outbox.yaml
  - specs/idempotency.yaml
  - specs/case-management.yaml
related_notes:
  - notes/testing-pitfalls.md
  - notes/tla-model-checking-plan.md
  - notes/outbox-delivery-reliability.md
---

# Property-Based Testing with Hypothesis: Planning Input for #6846

> **Read this first: forward-looking, unverified at time of use.** This note was
> written on 2026-12-11 as research input for planning #6846, before that planning
> started. It is not a decision and not a design that has been agreed. Every
> `file:line` citation, measured number and conclusion below was true at
> `origin/main` `c4faf09d3d` and may have drifted by the time you read it. Before
> acting on any part of it during planning or implementation:
>
> - re-check each cited `file:line` and spec ID against current `main`;
> - re-run the measurements (§5.1, Appendix A) rather than reusing them;
> - treat the suspected flaws (H1–H10) as hypotheses to reproduce, even H1;
> - treat §10's constraints as open questions, not settled rules.
>
> The prototype scripts in Appendix A ran from `/tmp` and were not kept. The
> companion TLA+ study (when model checking would be worth adding on top of
> this work) is [tla-model-checking-plan.md](tla-model-checking-plan.md), input
> for #7339.

Property labels (S1–S12 safety, L1–L5 liveness) are defined in §2. Suspect labels
come from the study; the ones used here are:

| ID | Suspected flaw (unverified unless stated) |
|---|---|
| H1 | Commit stamps can decrease along the ledger: the stamp is the arrival time, taken before the lock wait, and held messages replay at their old stamp (CLP-14-003). Reproduced at the use-case tier only (Appendix A) |
| H2 | A replica holds zero `CASE_OWNER`s mid-transfer (CM-02-014) |
| H3 | A lost last ledger entry is not repaired while the case is quiet (SYNC-17-011) |
| H4 | A hard crash mid-batch loses popped outbox rows; accepted by ADR-0066/0112 but in tension with OX-13-008/009 |
| H5 | The once-per-case default-embargo guard assumes EM never returns to `NONE`, but REJECT allows PROPOSED→NONE (EP-04-012) |
| H7 | Messages are processed in lock order, not arrival order (BT-11-001) |
| H8 | One failed recipient makes the whole activity re-send to every recipient |
| H9 | A dead-lettered row leaves a gap in its per-recipient lane order |
| H10 | The runtime joint-state check admits a fix with no Accept |

## 0. TL;DR

- **Recommendation (confidence: high on the target, medium on the budget numbers).**
  Adopt Hypothesis as a dev-only dependency. Lead with **one stateful machine over
  ledger replication**, built on the existing `LedgerNetwork` harness
  (`test/core/use_cases/received/_ledger_network.py:241`). Its rules are network
  actions (arrive, process in any order, deliver, duplicate, drop, replay held,
  crash outbox), and its invariants are the properties S1–S4 (§2).
- **H1 is real, and the prototype machine finds it unaided.** A hand-written
  two-act probe on real use-case code commits `log_index 1` two seconds *before*
  `log_index 0`, which violates CLP-14-003 (Appendix A.1). A throwaway
  `RuleBasedStateMachine` over `LedgerNetwork` found the same violation after
  12 examples, in about 4 s. It shrank the failure to the minimal 4-step program:
  arrive, arrive, process the second, process the first (A.3). The fix is out of
  scope here. That program is the spike's first regression test.
- **Under today's rules, the budget is the constraint.** A CASE_MANAGER act costs
  about 150–180 ms, and a replica apply about 66 ms (measured, A.1). The unit-tier
  budget is 15 s per test (`test/AGENTS.md:66-69`). If that budget applied, a
  gate-profile run would get roughly 80–100 acts in total, for example 8 examples ×
  10 steps. That budget was set for example tests and is not a given for property
  tests. §10 lists it, and the plan's other inherited constraints, as questions for
  the spike to answer with data.
- **Four repo-specific traps.** Traps 1 and 2 were confirmed by prototype. Traps 3
  and 4 follow from the code.
  1. A `pytest-timeout` trip inside a Hypothesis test does not end the test.
     Hypothesis catches pytest's `Failed`, shrinks, and reports a
     `FlakyFailure`. A 2 s ceiling ran for 21 s (A.2).
  2. Shrinking a slow machine runs long. The H1 shrink reached the minimal program
     but kept trying for Hypothesis's 5-minute cap, 317 s in all (A.3). The gate
     profile must therefore skip or bound the shrink phase (§4.2).
  3. Autouse resets run once per *test*, not once per *example*. The machine must
     reset the blackboard, stores, sender numbers and `NETWORKS` itself.
  4. `LedgerNetwork` replicas open `sqlite:///:memory:` by actor id (`:315`). An
     engine is cached per URL (`notes/testing-pitfalls.md:537-547`), so without
     disposal, example *n+1* reaches example *n*'s rows (DL-07-004).
- **Determinism.** Register Vultron's own profiles in `test/conftest.py`. Do not rely
  on the built-in `ci` profile, which loads only when a `CI` variable is set. The
  gate profile uses `derandomize=True`, `database=None` and an explicit `deadline`.
  `.hypothesis/` is already gitignored (`.gitignore:51`).
- **Rank of #6846's own candidates.** The replication machine is first, then the
  embargo register and consent machine (S8–S10, H5), then the AS2 round-trip
  (the Pydantic spike). Forward-only transitions and CS-08-002 come last, because
  exhaustive data-driven tests and ratchets already cover them (§2).

---

## 1. What #6846 asks, and where each answer is

| #6846 question | Answer |
|---|---|
| Where do properties add value? | §2 (ranked) |
| How does it fit TB-06, TB-12, xdist and TB-11-002? | §4 |
| How are the database and seeds pinned so CI stays deterministic? | §4.3, §4.4 |
| Spike 1, stateful (`RuleBasedStateMachine`) | §3, §5.1 |
| Spike 2, Pydantic (`st.builds` / `from_type`) | §5.2 |
| Measure run time and defects found | §5 exit criteria; Appendix A |
| Decide, write an ADR, get dependency approval | §7 |
| Which current test rules should bend for property tests? | §10 |

---

## 2. Where properties add value, ranked

Ranked by expected defect yield per hour. "Covered today" says why a lower rank is
low.

| Rank | Target | Properties | Suspects reached | Covered today |
|---|---|---|---|---|
| 1 | **Replication machine** (stateful): manager plus 2 replicas, network bag | S1 at most one effect per id (ID-02-001); S2 gapless chain; S3 replica prefix (SYNC-03-001, SYNC-08-004); S4 commit stamps non-decreasing (CLP-14-003); bounded convergence after a drain (SYNC-19-002, safety form only) | **H1** (reproduced), H7, H8, H9; H3 and H4 only as "stale at end of run" | CLP-14-003 is checked only post hoc on demo ledgers (`test/ci/invariants/common.py:1607`, `:1647`). No test checks it at commit. `LedgerNetwork` tests are hand-picked orders |
| 2 | **Embargo register plus consent machine** (stateful): propose, revise, accept, reject, activate, terminate, redeliver `Create(CaseProposal)` | S8 register invariants (`embargo_register.py:150-182`); S9 final consent rows frozen (CM-18-003); S10 creation init at most once (EP-04-012); replica register equals manager register | **H5** | Register tests are per-step examples (`test/core/states/test_embargo_register.py`) |
| 3 | **Ownership transfer** on top of rank 1 | S6 exactly one `CASE_OWNER` at every replica prefix (CM-21-001, CM-02-014); S7 at most one open Offer | H2 | Per-example tests only |
| 4 | **AS2 parse/render round-trip** (Pydantic spike) | `parse_activity(json.loads(dump_outbound_body(x)))` equals `x`, for factory-built activities with generated field values | Wire/core alias drift (ARCH-12-003) | Per-type examples under `test/wire/as2/` |
| 5 | **Received-RM and joint-state sequences** | S11 entailments after any received sequence; S12 forward only | H10 | Single steps are covered exhaustively |
| 6 | Forward-only RM/EM/CS *tables* (#6846 candidate) | Table closure, monotone predicates | none | **Already exhaustive.** `test_cs_monotonic_predicates.py:86-134` takes `itertools.product` over all states. `test_rm_declaration.py:35`, `:45` run `all_cases()`. `test_machine_tables.py` checks every table against its enums. 70 CS histories are enumerated (`cs_invariants/history.py:256`). Hypothesis would sample a space that is already enumerated |
| 7 | CS-08-002 non-empty strings (#6846 candidate) | Every optional string refuses blank | none | **Already central.** `test/architecture/test_core_reference_fields_reject_blank.py` and its wire sibling sweep every declared string leaf with `""` and `"   "`. At most, one small `@given(st.text())` test of `is_blank_string` adds Unicode whitespace (`vultron/primitives.py:46-54`) |

As agreed, the spike targets ranks 1 and 4. Ranks 2 and 3 are the follow-on if the
decision is to adopt. Rank 6 should be closed as not useful, which serves Epic #5303
("fewer tests, same confidence") better than adding a sampled duplicate of an
exhaustive test.

---

## 3. Harness design for the stateful target

### 3.1 Which real entry points the rules call

There are three tiers. The spike uses tier A first and tier B for the doors.

| Tier | Entry point | What it exercises | Cost | Use |
|---|---|---|---|---|
| **A. Use-case tier** | `LedgerNetwork` (`_ledger_network.py:241`): `receive` (`:381`), `queued` (`:560`), `lose` (`:577`), `deliver` (`:602`), `replay_ledger` (`:655`), `reopen` (`:341`, a restart). It runs `run_use_case` (`test/support/ledger_rebuild.py:105`): `use_case_map()` with real ports, then `replay_inbox` (`:137`) | Real extractor, use cases, BT trees, ledger commit, outbox write and replica apply/hold/Reject. One SQLite store per actor (TB-06-007) | about 150 ms per manager act, 66 ms per replica apply (A.1) | **Spike 1** |
| **B. Pipeline tier** | `run_inbox_pipeline(payload, actor_dl, actor_id, dispatcher, emitter, *, arrived_at)` (`.../inbox_orchestration/pipeline.py:213`), or `process_payload(..., *, arrived_at)` (`vultron/core/behaviors/inbox/_process_payload.py:219`). The `ReplicaInbox` helper (`test/adapters/driving/fastapi/_ledger_inbox.py:65`) wraps it with `deliver`, `deliver_only` and `replay_queue` | Adds ingress, the seen-before door, intake, outcome records and the pre-bootstrap queue (CBT-03) | not measured; expected to be higher | Spike 1 stretch: S1 through the real door, and `ReplayDeferred` |
| C. HTTP in-process | `vultron/demo/in_process.py`: `InProcessRouter` (`:171`) implements `ActivityEmitter` and posts to each actor's `TestClient` on a thread (`:150`, `:220`). `IsolatedActorApp` (`:344`), `create_isolated_actor_app` (`:420`) | Everything, including threads and BackgroundTasks | `integration` tier (120 s ceiling), threaded | **Not for Hypothesis.** Threads break replay determinism, and `test/demo/` is auto-marked `integration` (`test/demo/conftest.py:114-140`). Keep it for counterexample replays only |

For the outbox, use the `ActivityEmitter` port (`vultron/core/ports/emitter.py:38`).
`RecordingEmitter` (`test/support/emitter.py:22`) is a fake that collects into a
list, which is the network bag at the drain tier. The drain entry is
`handle_outbox_item(actor_id, activity_id, dl, emitter)`
(`.../outbox_handler/drain.py:90`). `test_ledger_add_delivery.py:62-116` shows a
real `HttpDeliveryAdapter` with patched `httpx` failures, which is how the machine
can reach retry and dead-letter (`bookkeeping.py:45`, `:53`).

The CASE_MANAGER's own commits come from triggers. Use the trigger use cases with
`clock=FixedClock(at)` (`test/support/act_runner.py:71`), wired as
`test/core/use_cases/triggers/case/test_create.py:127-138` builds
`SvcCreateCaseUseCase` (that test passes `SystemClock()`; substitute
`FixedClock(at)`). A trigger reads its clock inside the BT lock
(`act_instant.py:84-97`), while a received act uses its arrival stamp
(`:100-131`). That asymmetry is what H1 needs.

### 3.2 Injecting a controlled clock, so H1 is reachable

- **Production semantics.** The inbox stamps arrival once, before any lock
  (`mailbox.py:191-193`, `stamp_arrival`, `act_instant.py:100`). Every act that
  processes the message, replays included, runs at that stamp
  (`open_received_act`, `:116-131`; `_process_payload.py:231-239`). The commit's
  `received_at` is that instant (`chain.py:398-411`), and the envelope
  `published` is copied from it (`vultron/core/models/case_ledger/record.py:201-202`).
- **The gap in tier A.** `run_use_case` calls `run_in_act(...)` without `at`
  (`ledger_rebuild.py:132`), so every act runs at the wall clock *at processing
  time*. Stamps are then monotone by construction, and **H1 cannot be reached
  through `LedgerNetwork` as it stands.**
- **Fix for the harness (test-support only).** Thread an `at: datetime | None`
  keyword through `run_use_case` → `run_in_act(..., at=at)`, and through
  `LedgerNetwork.receive` / `receive_event`. The prototype did this in a copy
  (`/tmp/hproto/h1_probe_lib.py`). Replays from `replay_inbox` must then pass
  each held record's stored stamp, as production does
  (`test_arrival_stamp.py:272`, "a held message replays at its original arrival
  stamp").
- **The machine owns a logical clock.** `arrive` takes `clock += δ` as the arrival
  stamp, and `trigger` uses `FixedClock(clock)`. Keep `δ` small (10 ms) and the
  claimed `published` inside the ledger's staleness and future windows
  (`chain.py:390-395` passes `future_tolerance`, `staleness_window`,
  `skew_tolerance`). Otherwise the guard refuses generated acts and the machine
  explores only refusals. The pipeline tier takes `arrived_at=` directly. Over
  HTTP, `app.dependency_overrides[get_act_clock]` pins it
  (`.../fastapi/deps.py:322`; used in `test_arrival_stamp.py`).

### 3.3 The network as a bag the machine controls

No HTTP. The bag is each sender's **outbox** in its own store, plus a list of
accepted-but-unprocessed inbox deliveries:

- `arrive(m)`: append `(body, stamp)` to `pending[a]`. This models
  `mailbox.py:193` (stamp, then 202).
- `process_any(a, i)`: pop *any* index, not the head. This models H7: lock order
  is not arrival order, and triggers bypass the per-actor lock
  (`pipeline.py:164`; `bt_bridge.py:256`).
- `deliver(sender → r, item)`: read the sealed body (`read_sealed_body_dict`) and
  `net.receive(r, body)`. Then either remove it from the bag (`net.lose(..., ids=)`)
  or leave it for a **duplicate**. `LedgerNetwork.deliver` deduplicates by
  `_delivered` (`:622-625`), so call `receive` directly to get duplicates.
- `drop(sender → r, item)`: `net.lose(...)` without delivering. This is loss in
  transit.
- `crash_outbox(a, k)`: pop `k` rows the way the drain does (`drain.py:298-303`)
  and do **not** re-append them. This is the hard-crash loss that ADR-0066/0112
  accept (`drain.py:268-275`) and that `notes/outbox-delivery-reliability.md:57-58`
  says cannot happen (contrast `:91-92`). Keep it behind a flag, so the run can
  check with and without the accepted loss.
- `restart(a)`: `net.reopen(a)`, so only persisted state survives.

### 3.4 Per-example isolation (the process-global pitfalls)

Hypothesis runs many examples inside one pytest test. pytest fixtures therefore
run once for all of them. The docs say this about `@given`: "Function-scoped
fixtures run once for the whole function, not once per test case"
(<https://hypothesis.readthedocs.io/en/latest/reference/api.html#hypothesis.HealthCheck.function_scoped_fixture>).
State machine rules cannot take fixtures at all
(<https://hypothesis.readthedocs.io/en/latest/stateful.html>). So the machine's
`__init__` and `teardown()` must do what the root autouse fixtures do per test:

| Global | Reset in | The machine must |
|---|---|---|
| py_trees blackboard (storage, clients, metadata) | `test/conftest.py:442-492` (TB-06-005) | Clear it under `_BT_GLOBAL_LOCK`, the same way |
| Per-actor in-memory stores | `_dispose_actor_stores_between_tests` (`test/conftest.py:327`) | Call `dispose_actor_stores_between_tests()` (`test/support/hold_timers.py`). Better: switch `LedgerNetwork` replicas from `"sqlite:///:memory:"` (`_ledger_network.py:315`) to `fresh_memory_url(purpose)` (`.../datalayer_sqlite/engine.py:205`, DL-07-004) |
| In-process sender numbers | `test/conftest.py:314` | `reset_test_sender_numbers()` |
| `NETWORKS` and the rebuild check | `test/core/use_cases/received/conftest.py:99-120` | Clear `NETWORKS`, and call `rebuild_every_network([self.net])` in `teardown()`. The autouse check would otherwise rebuild every example's network once, at the end |
| `_actor_inbox_locks` (tier B) | not reset centrally; each test clears it (`pipeline.py:71`) | Clear it per example |
| `_drain_slots` (drain tier) | not reset (`drain.py:242`) | Clear it per example |

Also use a unique case id per example (`hm-<n>`), and per-example note ids.

**Add one support module, not a per-file copy:** `test/support/hypothesis_isolation.py`
with an `example_reset()` that the root fixtures and the machine both call. That
keeps one reset list, as `notes/testing-pitfalls.md:557-570` requires ("Do not add
a per-directory copy").

### 3.5 Rule and invariant sketch

```python
class ReplicationMachine(RuleBasedStateMachine):
    # state: self.net (LedgerNetwork), self.clock, self.pending[actor]
    @initialize()            def genesis(self): ...           # Init
    @rule(a=participants)    def arrive(self, a): ...          # Accept(M, m)
    @precondition(has_pending)
    @rule(data=st.data())    def process_any(self, data): ...  # ProcessInbox(M)
    @rule()                  def trigger_commit(self): ...     # Trigger(M, obj)
    @rule(r=replicas, data=st.data(), dup=st.booleans())
                             def deliver(self, r, data, dup):  # Deliver / Duplicate
    @rule(r=replicas, data=st.data())
                             def drop(self, r, data): ...      # Drop
    @rule(a=actors)          def replay_held(self, a): ...     # ReplayDeferred(a)
    @precondition(crash_enabled)
    @rule(k=st.integers(1, 3)) def crash_outbox(self, k): ...  # Crash(M)
    @rule(a=actors)          def restart(self, a): ...         # Restart(a)

    @invariant() def at_most_one_effect_per_id(self): ...      # S1
    @invariant() def manager_chain_gapless(self): ...          # S2
    @invariant() def replica_is_prefix(self): ...              # S3
    @invariant() def commit_stamps_non_decreasing(self): ...   # S4 / H1
    @invariant() def one_owner_every_prefix(self): ...         # S6 (rank 3)
    def teardown(self):
        drain_everything(); assert_replicas_equal_manager()   # SYNC-19-002, bounded
        rebuild_every_network([self.net]); example_reset()
```

The teardown check is the *bounded* form of L1 (every replica eventually equals
the manager, SYNC-19-002). After a final fair drain with no
loss, every replica must equal the manager. A failure under `crash_outbox` or after
a dead-letter, with no later trigger, is **H3/H4 evidence, not a proof.** Liveness
proper stays with TLA+ (companion TLA+ study).

### 3.6 Mapping to the future TLA+ actions and properties

| Hypothesis rule / invariant | TLA+ action / property (companion TLA+ study) | Code under test |
|---|---|---|
| `genesis` | `Init` | `LedgerNetwork.__init__` (`:244`) |
| `arrive` | `Accept(a, m)` | `mailbox.py:191-206` |
| `process_any` | `ProcessInbox(a)`, any-of-queue | `_process_payload.py:219`; `pipeline.py:164` |
| `trigger_commit` | `Trigger(M, obj)` | `bt_bridge.py:256`; `act_instant.py:84` |
| `deliver(dup=False)` / `deliver(dup=True)` | `Deliver(m)` / `Duplicate(m)` | `http_delivery.py:179-193` |
| `drop` | `Drop(m)` | (network) |
| `replay_held` | `ReplayDeferred(a)` / `ExpireDeferred(a)` | `inbox_pending_queue.py:252`; `dispatch.py:146` |
| (Reject handling, inside `deliver`) | `HandleReject(M, p)` | `sync/reject_tree.py:22-113` |
| `crash_outbox` | `Crash(a)` | `drain.py:268-275`, `:298-311` |
| `restart` | `Restart(a)` | `LedgerNetwork.reopen` (`:341`) |
| `at_most_one_effect_per_id` | S1 | `seen_before.py:86-151` |
| `manager_chain_gapless` | S2 | `chain.py:398-411` |
| `replica_is_prefix` | S3 | `receive.py:183` |
| `commit_stamps_non_decreasing` | S4 | (unchecked at commit) |
| teardown convergence | L1 (bounded safety stand-in) | SYNC-19-002 |

Keep the rule names and argument names equal to the TLA+ action names. The rule
list is then the TLA+ `Next` disjunct list, and a Hypothesis failure trace reads as
a TLA+ behaviour.

---

## 4. Fit with the repo's test rules

### 4.1 Budgets and markers

This section fits the machine to today's rules, so the spike can start without a
rule change. Every number here is a starting point. §10 asks whether each rule
should bend for property tests.

- **Budget.** A unit-tier test has a 15 s budget under a 30 s ceiling. An
  `integration` test has a 60 s budget under a 120 s ceiling (`test/AGENTS.md:64-77`;
  `pyproject.toml:398`, `timeout = 30`; TB-14-012). Hypothesis's defaults are 100
  examples × 50 steps
  (<https://hypothesis.readthedocs.io/en/latest/reference/api.html#hypothesis.settings.max_examples>,
  `#hypothesis.settings.stateful_step_count`). At about 150 ms per act, that is
  about 750 s, or 50× over budget.
- **Gate profile sizing.** Give the gate about 80 acts (≤ 12 s), for example
  `max_examples=8, stateful_step_count=10`, plus a few `@example`-pinned
  regressions, which run without counting towards `max_examples`
  (`#hypothesis.example`). Re-measure in the spike, because shrinking adds runs
  after a failure.
- **Marker.** Use a plain unit-tier test under `test/core/use_cases/received/`.
  Do not mark it `integration` to buy time (`notes/testing-pitfalls.md:863-905`:
  "Do not mark a heavy test `integration` to move it out of the unit run"). That rule
  is about hiding heavy *example* tests. A property-test tier with its own declared
  budget is a different question (§10, C1–C2). The
  plugin adds `@pytest.mark.hypothesis` automatically
  (<https://hypothesis.readthedocs.io/en/latest/reference/integrations.html#the-hypothesis-pytest-plugin>).
  Registering no new mark of our own is a judgment call, not a rule. If a mark is
  added, its `pyproject.toml` entry, any workflow that names it and the tests
  that apply it land in one change (TB-11-001).
- **TB-12.** TB-12-001/002 govern BT scenario tests on `BTTestScenario`, and a
  state machine is not one. Its tree runs go through `run_in_act`
  (`test/support/act_runner.py:124`), as `notes/testing-pitfalls.md:572` requires.
  Treat TB-12-003's "5 s per test case" as **per example**. That is advisory
  (SHOULD). The prototype measured about 0.3–0.5 s per example of up to 20 steps
  (A.3), which fits it.

### 4.2 Timeouts and shrinking: the confirmed traps

`timeout_method = "signal"` makes pytest-timeout call `pytest.fail(...)`
(installed `pytest_timeout.py:485-502`). Hypothesis counts `_pytest.outcomes.Failed`
as a test failure (`hypothesis/core.py:804-817` in 6.173.0), so it shrinks and
replays. The prototype (A.2) set `timeout = 2`. It **ran for 21 s** and ended in
`FlakyFailure ... Failed on the first call but did not on a subsequent one`. The
SIGALRM fires once, so the shrink phase has no ceiling. This defeats TB-14-002's
intent, and it reports a slow example as a flaky one.

Mitigations, all needed:

1. Set an explicit per-example `deadline` in every Vultron profile. The built-in
   CI profile sets `deadline=None` (`hypothesis/_settings.py:1225-1231`). A
   `DeadlineExceeded` is a normal, shrinkable failure that names the slow example.
2. Size the gate profile so that the whole test, shrinking included, stays well
   under the ceiling (§4.1).
3. In the deep profile, run under the CI job's `timeout-minutes` (TB-14-006) and pass
   `--timeout=0` explicitly for that job only. Bound the work with `max_examples` and
   `stateful_step_count`, not with the signal.
4. **Do not shrink in the gate.** In the A.3 prototype, the first failure came at
   4.1 s, and shrinking then ran until Hypothesis's own 5-minute cap. Shrinking did
   reach the minimal program, but it could not stop sooner. Set
   `phases=[Phase.explicit, Phase.reuse, Phase.generate]` in `gate`, so a failure
   reports the unshrunk program and a `print_blob` at once. The developer then
   shrinks locally under `dev`, with `--hypothesis-seed` or the blob, before writing
   the explicit test (§6). `Phase.explain` "Requires `Phase.shrink`"
   (`#hypothesis.settings.phases`), so the gate also loses the explanation. That is
   no loss: in A.3 it pointed at a correlate, the claimed-time regression branch
   (`canonical_entry.py:340-343`), not at the cause.

### 4.3 Determinism (TB-06-006) and profiles

TB-06-006: "All tests MUST be deterministic and produce the same result on every
run." With default settings, Hypothesis is random per run and replays failures from
a local database. Neither is acceptable in the gate or CI.

| Profile | Where | Settings | Why |
|---|---|---|---|
| `gate` (default, loaded in `test/conftest.py`) | local gate, CI `test` parts | `derandomize=True`, `database=None`, no shrink phase (§4.2), `deadline=1s` (tune in the spike), `max_examples` and `stateful_step_count` per §4.1, `print_blob=True`, `suppress_health_check=[HealthCheck.too_slow]` | `derandomize` seeds "using a hash of the test function" (`#hypothesis.settings.derandomize`), so every run of the same code explores the same inputs. No database means no hidden state between runs |
| `dev` | an agent or developer exploring by hand, `--hypothesis-profile=dev` | `derandomize=False`, the default `DirectoryBasedExampleDatabase` in `.hypothesis/examples` | Finds new cases; replays a local failure first |
| `deep` | a scheduled workflow (nightly or weekly) | `derandomize=False`, `max_examples` about 200, `stateful_step_count` about 40, `deadline` kept, the database uploaded as an artifact | Depth beyond the gate. A finding becomes an explicit regression test (§6) before it can affect the gate |

- **Do not rely on the built-in `ci` profile.** It loads automatically "if the `CI`
  environment variable is set" (`#built-in-profiles`; `hypothesis/_settings.py:395`,
  `:411-415`, `:1238-1239`). GitHub Actions sets `CI`, but the devcontainer does
  not, so the local gate and CI would explore differently. Call
  `settings.load_profile(os.environ.get("VULTRON_HYPOTHESIS_PROFILE", "gate"))` in
  the root conftest. `--hypothesis-profile` still overrides it.
- **A changed test changes its seed.** `derandomize` hashes the test function, so
  editing a machine re-rolls its inputs. A gate run can then turn red on code it did
  not touch, because the inputs moved, not because the code did. That is acceptable
  but must be documented: the red run is a real counterexample, and it goes to §6.
- **`--hypothesis-seed=<int>`** reproduces a run (`#the-hypothesis-pytest-plugin`).

### 4.4 Where the example database lives

- The default is `.hypothesis/examples` in the working directory
  (`#hypothesis.settings.database`). `.gitignore:51` already ignores `.hypothesis/`,
  so nothing is committed by accident.
- **Do not commit the database.** The 6.173.0 docstring allows committing
  `.hypothesis/examples/`, but "only makes sense if you also pin to an exact
  version of Hypothesis" (`hypothesis/database.py:420-436`). Durable regressions go
  in as `@example` or explicit tests instead (§6).
- For the deep workflow, the documented pattern pairs a local directory database
  with `ReadOnlyDatabase(GitHubArtifactDatabase(...))` through
  `MultiplexedDatabase`, and uploads the directory as an artifact
  (`hypothesis/database.py:819-878`; `#hypothesis.database.GitHubArtifactDatabase`).
  Per `notes/ci-workflow-authoring.md`, the artifact name carries `run_attempt`, and
  the job needs `notify-failure` and `timeout-minutes` (CISEC-05, TB-14-006). This is
  optional; the plain artifact is enough to start.

### 4.5 xdist and the four CI partitions

- **xdist.** Each worker is its own process, and a Hypothesis test runs wholly
  inside one worker. The gate profile has no database, so workers share nothing.
  In `dev`, `DirectoryBasedExampleDatabase.save` writes through `mkstemp` and then
  a rename (`hypothesis/database.py:511-516`). From that source, concurrent workers
  writing the same directory look safe, but I found no docs page that states it.
  The plugin drops its junit statistics under xdist
  (`_hypothesis_pytestplugin.py:362-366`), which is cosmetic.
- **`--dist loadgroup`** (`pyproject.toml:376`). A machine needs no `xdist_group`,
  because it resets its own globals (§3.4, TB-13-006).
- **Four parts (TB-11-002).** A file under `test/core/...` runs in the `core` part
  (`.github/workflows/python-app.yml:214-215`). No change to the matrix is needed.
  No Hypothesis test may assert over the whole collection
  (`notes/testing-pitfalls.md:939-950`).
- **Memory.** Each example builds 3 SQLite stores. Disposing them per example (§3.4)
  keeps peak RSS flat. Check this with `--budget-report` (TB-14-012/015) in the
  spike.

### 4.6 Spec markers

Put `@pytest.mark.spec("CLP-14-003", "SYNC-08-002", "ID-02-001", ...)` on each
machine's `TestCase` (`test/AGENTS.md:125-136`, SR-05-004). Each
`@invariant` docstring names its spec ID, so a shrunk failure shows the requirement.

---

## 5. Spike plan with exit criteria

### 5.1 Spike 1: replication machine (tier A, then tier B)

Steps: (1) add the `at=` threading to `run_use_case` and `LedgerNetwork`; (2) add
`example_reset()`; (3) write the machine with rules `arrive`, `process_any`,
`deliver(dup)`, `drop` and invariants S3, S4; (4) add `trigger_commit`,
`replay_held` (tier B), `crash_outbox` and `restart`, plus S1, S2 and the teardown
convergence check.

| Criterion | Pass threshold | Prototype baseline (A.3) |
|---|---|---|
| Time per example, gate profile | ≤ 1.5 s, 10 steps | 0.3–0.5 s, ≤ 20 steps |
| Whole test, gate profile, no shrink | ≤ 15 s (unit budget) | 6 s at 30 × 20; failure found at 4.1 s |
| Shrink, `dev` profile | minimal program in ≤ 60 s | minimal 4-step program, but the run took 317 s (5-minute cap) |
| Steps per run | ≥ 80 acts in the gate; ≥ 5,000 per deep run | — |
| **Rediscovers H1** | yes, and shrinks to ≤ 4 steps | yes, 4 steps (A.3) |
| **Rediscovers H5** | yes, in the rank-2 follow-on, or an explicit "unreachable because …" | not tried |
| New defects | report the count; 0 is a valid result if H1 is found | — |
| Flakiness | 20 consecutive gate runs, same verdict, under `-n auto` | not run |
| Peak RSS | within TB-14-012's +512 MiB | not measured |
| Noise | 0 failures from a harness artefact (wrong reset, out-of-window claimed times) | — |

### 5.2 Spike 2: AS2 round-trip (Pydantic target)

- Use `st.builds(<factory>, ...)` over the `vultron.wire.as2.factories` functions
  (AGENTS.md § "Constructing Outbound Activities"), not `from_type(as_Activity)`.
  Factories carry the required-field rules that `from_type` would have to rediscover
  through `assume`, which trips `HealthCheck.filter_too_much`
  (`#hypothesis.HealthCheck`).
- Strategies: `NonEmptyString` values from `st.text(min_size=1).filter(not blank)`,
  URIs from a small IRI strategy, and aware datetimes.
- Property: `parse_activity(json.loads(dump_outbound_body(a)))` equals `a`, with a
  semantic-type equality check (`extract_event`) as a second property.
- Exit: ≤ 2 s per test at 100 examples. Any found mismatch counts as a defect, or as
  a documented, intended normalization.

### 5.3 Decision rule

Adopt if spike 1 rediscovers H1 with zero harness noise across 20 runs, **or**
either spike finds a new defect. Otherwise, record "no-adopt" with the measurements,
and keep the prototype harness changes (the `at=` threading and `example_reset()`),
which help example tests anyway.

Do not make adoption depend on fitting today's unit budget. Record the cost of each
finding instead: examples, steps and wall time to first failure. Then decide the
budget for property tests in the ADR, as a separate question (§10). A machine that
needs 60 s to find bugs regularly is a budget decision, not a reason to reject the
tool.

---

## 6. From counterexample to regression test and fix

1. **Read the shrunk program.** Hypothesis prints "a very short program that will
   demonstrate the problem" that you can usually "copy and paste … into a test"
   (<https://hypothesis.readthedocs.io/en/latest/stateful.html>). Keep the rule
   names domain-named (§3.6), so the program reads as a protocol trace.
2. **Pin it in two ways.**
   - In the machine, add the failing run as a fixed example, so the gate replays it
     regardless of seed. For `@given` tests, use `@example(...)`, which does not
     shrink and does not count towards `max_examples` (`#hypothesis.example`). For
     a state machine, pin it by writing the explicit test below. I did not find a
     documented `@example` form for `RuleBasedStateMachine` in 6.173.0, so treat
     this as unverified.
   - Add an **ordinary example test** next to the existing `LedgerNetwork` tests,
     using the shrunk steps as plain calls, `@pytest.mark.spec(<ID>)` and a
     docstring that states the property. While the bug is open, mark it as a strict
     `xfail` naming the issue (`test/AGENTS.md:135`; `xfail_strict = true`).
3. **Never commit `@reproduce_failure`.** It "is not intended to be a permanent
   addition" and "will error if used on a different Hypothesis version"
   (`#hypothesis.reproduce_failure`).
4. **Fix through the normal path.** A protocol-visible fix goes to specs/ADR first
   (AGENTS.md:50, :188). H1's fix, whether it moves the stamp or refuses or
   re-stamps on commit, changes ADR-0176 semantics, so it needs an ADR.
5. **Close the loop with TLA+ later.** The explicit test is also the
   counterexample-replay target named in the companion TLA+ study.

---

## 7. Dependency approval and the ADR

- **Approval rule.** "No other frameworks/package managers without approval"
  (`AGENTS.md:59`). Hypothesis is a test library inside pytest, not a framework or
  package manager. It still adds a dependency, and #6846 step 3 asks for the
  approval rule. **Ask the maintainer explicitly.**
- **Where it goes.** Add it to the existing `[dependency-groups] dev` list
  (`pyproject.toml:448-469`), beside `pytest`, `pytest-timeout` and `pytest-xdist`.
  Add a comment that gives the reason and the pin policy. Use a floor pin
  (`hypothesis>=6.173`), because the database is not committed (§4.4). Pin
  exactly only if a database is ever committed. 6.173.0 is current (PyPI, uploaded
  2026-12-11), requires Python ≥ 3.11, and lists the Python 3.14 classifier. It is
  not a runtime dependency.
- **ADR.** Write one if adopting. Use `docs/adr/_adr-template.md`
  (`AGENTS.md:188`). Scope: Hypothesis as a dev dependency; the profile policy
  (§4.3); "machines reset their own globals" (§3.4); the timeout rule (§4.2); the
  regression-test rule (§6); the deep workflow. Candidate spec items, as a TB group:
  a property test MUST be deterministic in the gate; a found counterexample MUST
  become an explicit test; a property test MUST set a `deadline`.
- **Agent scope.** Adding a dev dependency and a CI job is in scope
  (AGENTS.md § Scope; "CI workflows are in scope"), once approved.

---

## 8. Risks

| Risk | Likelihood | Mitigation |
|---|---|---|
| Today's unit budget allows too few acts to find deep bugs | high | The gate catches only short sequences (H1 is 2 steps). Depth goes to `deep`. Measure the depth findings need, then set a property-test budget (§10, C1). Depth past that is a TLA+ trigger (companion TLA+ study) |
| Harness noise: refusals from out-of-window claimed times, leaks between examples | medium | Logical clock with claimed times inside the window; `example_reset()`; a "no-refusal-only runs" statistic via `--hypothesis-show-statistics` or `event()` |
| A timeout trip becomes a `FlakyFailure` (confirmed) | certain without mitigation | `deadline` in every profile; sizing; `--timeout=0` only in `deep` (§4.2) |
| A seed re-roll on test edits turns the gate red on unrelated PRs | medium | Document it; the red run is a real finding (§4.3) |
| Shrinking a slow machine runs to the 5-minute cap (confirmed, A.3) | certain on any failure | No shrink in `gate`; shrink under `dev` (§4.2) |
| Printed programs are not replayable when draws are run-time ids (confirmed: the A.3 program drew `urn:uuid:` ids that differ on every run) | certain unless designed out | Draw **indices** into the bag, not ids; seed deterministic activity ids per example |
| Abstraction gap at tier A (no doors, no intake) | medium | Tier B for S1 and `ReplayDeferred`; tier C only for replays |
| Duplicate coverage against Epic #5303's goal | low | Do not add rank 6/7 tests; replace hand-picked ordering tests that the machine subsumes |
| H4 is an accepted loss (ADR-0066/0112), so a crash rule "fails" by design | certain | Flag the rule. Report it, don't fail on it, until the maintainer settles the OX-13-008/009 and note contradiction |

---

## 9. Not verified

- No Hypothesis docs page states that a `DirectoryBasedExampleDatabase` is safe
  under concurrent xdist writers. I inferred it from the `mkstemp` + rename in the
  6.173.0 source.
- `@example` support for `RuleBasedStateMachine`: not found in the docs pages I
  read. I treat it as absent.
- Whether invariants run after `@initialize` steps: the stateful page does not say.
- **The H1 runs did not go through `process_payload`.** The prototypes run each
  use case at its arrival stamp in tier A (`run_in_act(..., at=stamp)`), which
  copies what `process_payload` does (`_process_payload.py:231-239`,
  `open_received_act`). I did not drive the doors, intake and outcome stages, or a
  real lock race. I read no code on that path that compares a commit stamp with
  the tail's, but a tier-B reproduction is the spike's first job. The production
  orderings that reach H1 are a trigger committing while a stamped message waits
  for the BT lock, and a held message replaying at its old stamp. They are argued
  from code (`act_instant.py:84-131`), not observed.
- H5 reachability through real code: not prototyped.
- Tier B (`run_inbox_pipeline`) per-act cost: not measured.
- Peak memory and 20-run flakiness: not measured.
- The `stateful.html` URL is the one I fetched. The docs site is mid-reorganization
  (`reference/api.html` holds the settings reference), so anchors may move.

---

## 10. Constraints to investigate, not assume

§3–§5 fit Hypothesis to the repo's current rules so the spike can start at once.
Those rules were written for example-based tests and for code as it is today.
Adopting a new kind of test is a reason to look at them again. Each row below
names a constraint the plan inherited, what it costs Hypothesis, what adapting it
would improve, and what the spike should measure to decide. None of these is a
recommendation yet. Each is a question for the planning that follows the spike,
and the ADR (§7) records the answers.

| # | Constraint taken as given | Source | Cost to Hypothesis under it | If it were adapted | Data to collect in the spike |
|---|---|---|---|---|---|
| C1 | **15 s unit budget, 30 s ceiling per test; a test that outgrows the tier is made faster, not given room** | `test/AGENTS.md:64-77`; `pyproject.toml:377-398`; TB-14-003, TB-14-012 | About 8 examples × 10 steps in the gate. Only short bugs are reachable at PR time | A declared property-test budget, for example 60–120 s for a few machines, raises gate depth 4–8×. More bugs are caught before merge instead of in a nightly run | Steps and wall time to first failure for H1, H5 and any new finding; how depth found varies with budget (one curve per machine) |
| C2 | **No new markers or tiers; don't use `integration` to buy time** | `notes/testing-pitfalls.md:863-905` | The machine must hide inside the unit tier or not run at PR time | A `property` marker selected by its own CI job (registered with that job in one change, TB-11-001) gives property tests their own budget, parallelism and failure reporting, without loosening unit-test rules | Total property-test time per PR; whether a separate job shortens or lengthens wall-clock CI |
| C3 | **TB-12-003: 5 s per test case**, read as per example | TB-12-003 (SHOULD) | Caps steps per example near 15–20 | Longer examples reach multi-round sequences (Reject → replay → re-Reject) in one run | Distribution of shrunk-failure lengths; whether any finding needs more than 20 steps |
| C4 | **`timeout_method = "signal"`, and `@pytest.mark.timeout` only as an interim measure** | `pyproject.toml:379-385`, `:393`; TB-14-003 | A timeout trip turns into `FlakyFailure` and an unbounded shrink (§4.2, A.2) | The `thread` method is not the answer: it ends the whole xdist worker (#4809, per the pyproject comment). Options are a standing per-test timeout for property tests, sized from data, or a small conftest hook that makes a timeout trip end the Hypothesis run instead of being shrunk. Either makes the ceiling honest, so shrinking can run in the gate under a real bound | Whether `deadline` alone keeps runs bounded; shrink time on each finding; whether the hook is feasible with the plugin's API |
| C5 | **No shrinking in the gate** | follows from C1 and C4 | A failing PR gets an unshrunk, long program; the developer re-runs locally | With a larger budget (C1) and an honest ceiling (C4), the gate can report the minimal program directly. That saves a local round trip per finding | Shrink time to a minimal program, per finding (H1: reached early, then ran to the 5-minute cap) |
| C6 | **Per-act cost of 150–180 ms** | measured, A.1 | It sets every budget calculation above | Profiling the harness may cut it a lot: store setup per example, signature work, BT construction, SQLite file vs memory. Halving it doubles depth at any budget | A profile of one example: time in store creation, BT build, signing, SQLite and the use case itself |
| C7 | **Determinism: same inputs on every run** (TB-06-006) | TB-06-006 | The gate re-explores one fixed corner forever; new ground is found only in `deep` | A non-blocking randomized PR job, or a seed that rotates daily and is recorded, would explore new inputs on every PR while keeping blocking checks deterministic. Needs a TB-06 amendment | How often `deep` finds something the derandomized gate never reaches |
| C8 | **Don't commit the example database** | `hypothesis/database.py:420-436`; §4.4 | Every run starts cold; known-interesting inputs are lost between machines and CI | An exact version pin plus a committed or artifact-shared database replays past failures and near-misses first | How many `deep` findings the gate would have caught with the shared database |
| C9 | **The four CI partitions stay as they are** | TB-11-002; `python-app.yml:214-215` | Property tests compete for the `core` part's time | A fifth partition or a dedicated job (with C2) isolates their cost and timing | Time added to the `core` part |
| C10 | **Fixed production constants: retry budget, staleness and future windows** | `bookkeeping.py:45`; `chain.py:390-395` | Reaching dead letter takes about 12 failed attempts. Claimed times must stay inside the windows, or the machine explores only refusals | Making them configurable in tests (OX-13-002 already requires a configurable attempt budget) reaches dead letter in 2–3 steps and lets the machine probe window edges deliberately | Share of generated steps spent on retries; share of runs that are refusals only |
| C11 | **Process-global state: blackboard, lock tables, drain slots, sender numbers** | `test/conftest.py:314-492`; `pipeline.py:71`; `drain.py:242` | Every machine needs a reset list, and a missed reset is harness noise | Per-instance state behind the ports would remove the reset list and make parallel examples possible. This is a larger refactor with benefits beyond Hypothesis | Count of harness-noise failures traced to a missed reset |
| C12 | **Threaded tier C is unusable** | §3.1 | Real threads and BackgroundTasks are never explored by the machine | A deterministic scheduler in `InProcessRouter`, run inline on demand, would let the machine choose the interleaving at tier C too | Whether any tier-C-only bug appears in demo CI that tiers A and B miss |

How to use this table:

- **Run the spike under today's rules first.** That gives a baseline and shows
  which constraints actually bind. The table's "data to collect" column is the
  spike's extra measurement list, beyond §5.1.
- **Then change one constraint at a time and measure again.** C1, C4 and C6 are
  the likely biggest wins and the cheapest to try. C7, C11 and C12 change shared
  rules or code, so they need their own issue or ADR.
- **A constraint that is not binding stays.** If H1-class bugs are all found in
  under 15 s, C1 doesn't need to change.

---

## Appendix A: Prototype runs

Everything was in `/tmp/hproto/`, run from `/app` with `PYTHONPATH=/app`. Hypothesis
came only from `uv run --with hypothesis==6.173.0`. Afterwards `git status` showed
no change to tracked files.

### A.1 H1 probe (no Hypothesis): `uv run python /tmp/hproto/h1_probe.py`

Two `Add(Note)` activities from the bystander go to the CASE_MANAGER through
`LedgerNetwork`. Each use case ran at an explicit act instant, as `process_payload`
runs it. Note *a* arrived at `T` and took the lock first; note *b* arrived at
`T − 2 s`.

```text
verdicts: applied applied None
0 add_note_to_case 2026-12-11T15:36:14.391792+00:00
1 add_note_to_case 2026-12-11T15:36:12.391792+00:00
CLP-14-003 holds: False
import 3.63s  network 0.117s  two acts 0.263s
per-act ms: min 121 median 151 max 311
network build ms: [30, 30, 30, 30, 29]
delivered 22 broadcast items to replica in 1.46s; dispositions: ['applied']
```

The replica applied every entry, the decreasing one included. Nothing on the apply
path checks CLP-14-003 either.

### A.2 Timeout trap: `/tmp/hproto/to/test_to.py`

`@given(st.integers(0, 100))` sleeps 3 s when `n ≥ 50`, under `timeout = 2`,
`timeout_method = signal`.

```text
hypothesis.errors.FlakyFailure: Hypothesis test_slow_on_big(n=59) produces
unreliable results: Failed on the first call but did not on a subsequent one
E       Failed: Timeout (>2.0s) from pytest-timeout.
1 failed in 21.13s
```

### A.3 Stateful prototype: `/tmp/hproto/ledger_machine.py 10 10`

Rules: `arrive_note`, `process_any`, `deliver_one(dup)`. Invariants:
`commit_stamps_non_decreasing`, `replica_is_prefix`. Settings: `derandomize=True`,
`database=None`, `deadline=None`.

Runs, sequential, on the devcontainer, with logging disabled:

| Run | Phases | Result | Wall | Examples | Counted steps | First failure |
|---|---|---|---|---|---|---|
| 10 × 10 | no shrink | no failure | 4.1 s | 22 | 61 | — |
| 30 × 20 | no shrink | CLP-14-003 | 6.0 s | 13 | 148 | 4.3 s, example 12 |
| 100 × 20 | no shrink | CLP-14-003 | 5.9 s | 18 | 248 | 4.5 s, example 17 |
| 30 × 20 | all (shrink, explain) | CLP-14-003 | 317.5 s | 177 | 1,351 | 4.1 s, example 12 |

"Counted steps" counts rules that did work. A `deliver_one` on an empty queue
returns early and is not counted. Hypothesis also stopped some runs before
`max_examples` once it had found a failure.

The shrunk program from the last run is the minimal H1 trace:

```text
state = Replication()
state.arrive_note()
state.arrive_note()
Draw 1 (which): 1
state.process_any(data=data(...))
Draw 2 (which): 0
state.process_any(data=data(...))
state.teardown()
```

That run also printed: "Hypothesis has spent more than five minutes working to
shrink a failing test case, and stopped because it is making very slow progress."

Two lessons for the real harness:

- The unshrunk programs drew outbox `urn:uuid:` ids with `sampled_from(q)`, which
  differ on every run, so those printed programs cannot be pasted back. Draw
  indices instead.
- Every replica delivery drawn out of chain order produced a `Reject` (logged at
  WARNING by `SendRejectLogEntry`), which is correct behaviour. With logging on, the
  first unbounded run spent most of its output on these. Leave log capture to
  pytest and keep it below WARNING in the machine's tests, or the log volume itself
  becomes a cost.

Commands:

```bash
cd /app
PYTHONPATH=/app uv run python /tmp/hproto/h1_probe.py [--quiet]
PYTHONPATH=/app uv run -q --with hypothesis==6.173.0 \
  python /tmp/hproto/ledger_machine.py 30 20 [--noshrink]
cd /tmp/hproto/to && uv run --no-project -q --with hypothesis==6.173.0 \
  --with pytest --with pytest-timeout pytest -p no:cacheprovider -q test_to.py
```
