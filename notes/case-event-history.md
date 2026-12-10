---
title: Case Event History — Deriving CVD Events From a Case Ledger
status: active
kind: guidance
description: >
  Rules for changing the read-only layer that turns a case ledger into CVD event
  histories and per-vendor scores (`vultron/measure/`): what the derivation reads,
  which entry points a measure scores through, how desiderata are grouped, how
  action rules are compared with case advice and their docs rebuilt, why case
  advice reads one likelihood per desideratum, how participants' roles are
  recorded over time, which admitted case references yield the defensive facts,
  the ledger
  shapes the recorded test corpus does not cover, and where the shared JSONL
  walker lives.
related_specs:
  - specs/case-event-history.yaml
  - specs/demo-report.yaml
  - specs/case-ledger-processing.yaml
  - specs/cs-behavior.yaml
  - specs/em-behavior.yaml
  - specs/case-management.yaml
  - specs/case-shadow.yaml (SHD-05)
related_notes:
  - notes/case-ledger-parsing.md
  - notes/case-ledger-authority.md
  - notes/case-state-model.md
  - notes/embargo-ending-basis.md
  - notes/embargo-terms.md
related_adrs:
  - docs/adr/0174-cvd-measures-read-a-case-ledger-through-a-read-only-event-history.md
  - docs/adr/0228-mitigations-detections-and-published-fixes-are-case-facts-read-from-tagged-case-references.md
  - docs/adr/0182-cvd-measures-take-chance-from-the-smallest-model-holding-each-desideratum.md
  - docs/adr/0190-shadow-mode-is-a-standalone-read-only-advisor-that-translates-a-case-on-request.md
  - docs/adr/0234-every-desideratum-takes-chance-from-the-current-model-the-2021-twelve-included.md
  - docs/adr/0235-case-advice-judges-each-option-goal-by-goal-by-what-it-meets-breaks-and-leaves-in-play.md
  - docs/adr/0075-split-vfd-state-machine.md
  - docs/adr/0060-re-express-legacy-cs-invariants.md
relevant_packages:
  - vultron/measure
  - vultron/demo
  - vultron/core/states
---

# Case Event History — Deriving CVD Events From a Case Ledger

The reader-facing catalogue of events, clocks and gaps is
`docs/topics/measuring_cvd/what_a_case_records.md`; the symbol table is
`docs/topics/measuring_cvd/_case_events.md`. The decisions that weighed an
alternative and rejected it are in ADR-0174 and ADR-0182, and the normative rules
are in `specs/case-event-history.yaml`. This note holds the traps and the layout
that neither carries.

## What the Derivation Reads

These rules live in `vultron/measure/history/` (`derive.py`, `snapshot.py`).

- **Read only the activity's carried `object`.** An `Add(ParticipantStatus)`'s
  `target` holds the participant as stored when the snapshot was taken, which can
  already hold the statuses the next entries add: in `rccv-extension` entry 48's
  target holds the `CLOSED` that entry 49 records (CM-23-022).
- **Identify a status by its `id`.** A carried participant or case repeats its whole
  status list, so a status seen before is a restatement, never a regression; only an
  unseen status is compared with the state reached (CEH-04-013, CEH-04-015).
- **Only the Invite that opens a register entry is a proposal.** The CASE_MANAGER
  ledgers relayed copies and re-invites a late accepter to registered terms
  (EMB-17-003), so the proposal event comes from the first `Invite(EmbargoEvent)`
  of an embargo; its proposer is `attributedTo`, else `actor` (CM-24-021,
  CEH-04-024). An opening Invite naming no proposer still opens the entry, since
  the reached EM state reads the register; a later Invite naming the proposer
  while the entry is still proposed records the event.
- **A closed proposal is read from the rebuilt register, not from one act.** An
  entry that moves a register entry out of `PROPOSED` to `REJECTED` or
  `CANCELLED` is one event naming who closed it (CEH-04-025). Reason: four steps
  close a proposal — the owner's rejection, the CASE_MANAGER's `Undo` or `Reject`
  of its Invite (EMB-16-001), a termination (EP-08-004), a carried register —
  and a relayed copy moves nothing. The CASE_MANAGER's `Reject` of an embargo
  Invite is that cancellation, never a consent answer: it relays and never
  answers, and the payload's `actor` tells it apart, as a replica does.
- **Roles are recorded per change, from the reached state.** `StepRecorder`
  (`tracker.py`) keeps one `ParticipantRoles` each time a participant's roles or
  joined flag change after a row (CEH-04-028). Reason: a measure judging an
  earlier decision needs the roles at it, and an ownership transfer moves the
  Case Owner role; the reached state is already the walk's answer, so no second
  reading of the records is needed.
- **A defensive fact comes from the CASE_MANAGER's `Add(CaseReference)`, never a
  carried copy.** The reference offer and its `Accept` or `Reject` carry the
  reference too (CEH-04-014). Reason: the case holds a reference only once the
  CASE_MANAGER admits it as its own entry (CM-34-005). A fix published waits for the
  case status that raises P or X, and names the `patch` reference, since that entry
  alone does not say which reference it was (CEH-04-031, CEH-04-033).
- **Skip everything under an `Offer`.** A recommendation and an ownership offer both
  carry copies that are not the record's own state (CEH-04-014).
- **Read the case's public state from case statuses only.** A case status nested in
  a participant status is that participant's report; adoption is the event
  (CEH-03-012).
- **Read public-state bases from every status, as observations.** The P, X or A
  event carries only its adopting case status's bases (CEH-04-021), but a
  participant's report is ledgered first, so the history keeps every stated basis,
  and each flag an author first raises with none, as an observation beside the
  events (CEH-04-022). A breach is one per embargo, read from those observations,
  and never counted against a participant (CEH-08-007, CEH-08-009).
- **Activation is the owner's consent.** The Case Owner's activating
  `Update(EmbargoEvent)` makes its own row `AGREED`, and a revision ending no
  later carries every signatory over, so derive both from the activation entry
  rather than from a later snapshot that shows the row (CM-10-001,
  `EmbargoLifecycle` activation).
- **The creation sequence is genesis plus the CASE_MANAGER's unbroken run after it.**
  Its events carry the seated-at-creation label (CM-14-001, CEH-03-011).
- **Read the case's EM from the register the walk rebuilds.** The walk keeps each
  embargo register entry's status from the steps the ledger records (`derive_case`,
  or `derive_case_steps` for the state after each entry,
  `vultron/measure/history/reached.py`), and a measure that needs EM derives it from
  those statuses with `derive_em`, not from the stamped `CaseStatus.em`. Reason: EM
  is derived from the register, and the stamp is only a copy written when a case
  status is added (ADR-0212); in `rcv-embargo` the stamp reads `ACTIVE` while a
  proposal holds the register in `REVISE`.
- **An invitation is a row newly `INVITED` with an RSVP deadline.** Emit it with
  the deadline, and emit nothing for a row invited with none (CEH-04-017). Reason:
  the answered-before-deadline count counts Invites, and a row can hold several
  (EMB-17-003). The first stub Invite records no deadline on the row, so it yields
  no event; a re-issued stub (CM-11-016) and an embargo Invite relayed to an inert
  invitee record one, so each yields an event before the invitee joins.
- **The case closes at the Case Owner's `Leave`**, read against the roles the walk
  holds at that entry (CEH-04-018). Reason: the close's sweep times Invites out
  before their deadline (CM-23-014), which a measure must tell from a pocket veto,
  and after an ownership transfer the closing owner is the new one.

## Score Through the Measure Layer's Entry Points

A measure scores each vendor against a baseline from the current model: one vendor
and the case's shared events, or two vendors for a desideratum relating them
(ADR-0182). The twelve 2021 desiderata take chance from the one-vendor model too,
never from the six-event model (ADR-0234). Reason: a walk over the whole case grows
with the participant count, and its baselines change with that count, so no table
would serve every case; and every desideratum is counted the same. Do not build a
whole-case walk, and do not key a baseline on the number of participants. An
incomplete case is scored through the ends its walk can still reach (expected, best
and worst), and a case reports per-vendor scores with their unweighted median and
spread (`score_case`).

Take the spread as the range (highest minus lowest), never a variance. Reason: the
vendors share P, X and A, so their scores are not a sample, and the spread reads as
evenness across vendors, not across users (ADR-0182).

Score every desideratum of a vendor's scope on that vendor's one-vendor walk, in two
parts: the end part (every theme but Embargo, the original twelve included) and the
embargo part (the Embargo theme, `F_i ≺ Ex_own` included)
(`vultron/measure/scoring/scope.py`). Reason: a scope is one vendor and case advice
compares the end part first (ADR-0200), and a walk that reads one vendor never
combines the vendors (CEH-05-006). Leave out `F_i ≺ P`, the twelve's `F ≺ P`, and
the `CONTESTED` desiderata: `V_i ≺ F_j` (#6502) and the four fix-first ones, which
reward a walk that ends sooner (CEH-11-006, #7281). Read a best and worst summed
over the two parts (the total) as a bound, not a reachable score: the walks share
events.

Count each group of equivalent desiderata once in a part, through `count_once`.
Reason: `E ≺ P`, `E ≺ X` and `E ≺ A` hold together, and so do the three `Ex_own`
ones, so counting each adds the same skill three times (`judging_against_chance.md`
§ "Equivalence and implication").

Read a vendor's scope list from `vultron.measure.baselines.scope_desiderata()`, not
from a filter of the catalog in the consumer: case advice sums it, the case score's
parts are cut from it, and the case shadow tool's Desiderata table shows it. Reason:
two lists built apart drift, and the table then shows a different set from the one
the advice weighs (#6669).

Score a case term whose scope the case never enters as met: it adds its full
`1 − f_d`, and an open term adds `1 − f_d` times its `ChanceReading.outcome`. Reason:
the case-advice rule below, and one combining function, `expected_outcome`, serves
both case scoring and case advice.

Score through `vultron.measure.baselines`, never a second walk: `frequency` and
`ChanceValues` serve any joint-model query, from the start or from where the case
stands. Reason: one walk keeps the reachable ends and the baselines under the same
chance model (ADR-0182). Its joint models obey only enforced rules — a SHOULD never
constrains them, because the desiderata measure exactly those preferences. Read the
six-event model only through `vultron.measure.baselines.report_2021`, for the pages
that show the 2021 report's baselines; no measure takes chance from it (ADR-0234).

Never make an active embargo lower the chance of public awareness in the walk. To
show what an embargo protects, read the same walk among the walks that keep it
(`given` the own-terms exit), label it with that condition, and show it beside the
bands; never add it into an option's shift from chance. Reason: a slowdown is a
number the state model does not give, and it raises the baseline of `Ex_own ≺ P`,
so chance takes over the adherence that desideratum measures; the kept reading
assumes that adherence (#6492,
`docs/topics/measuring_cvd/embargo_protection_chance.md`).

Take a path preference's chance value from `vultron.measure.baselines.consent`
(`path_counts`, an expected count solved by `ExpectedCounts`), never from a second
walk or a hand-copied number. Reason: its models are the one-vendor model with
consent and joining added, and they leave every desideratum's baseline unchanged, so
one chance model serves the desiderata and the counts (ADR-0182,
`docs/topics/measuring_cvd/path_preference_chance.md`).

Read each vendor's desiderata values from where a case stands, and a step's expected
change, through `desiderata_values` and `expected_change`, never a whole-case walk:
they project the case onto each desideratum's own model, so a value from the start is
its baseline. Reason: a joint model's states multiply with each vendor added, so a
walk over a real case's vendors would not finish (#6449). The value depends on the
history as well as the state, because an ordering already met stays met, so pass a
`WalkPrefix`, not a bare `JointState`.

Score an option's advice on `expected_outcomes` and `outcome_change`, never on
`desiderata_values` alone or a hand-made mix of it with `scope_chances`: a desideratum
whose scope the case never enters counts as met (1), so the expected outcome is
P(not entered) × 1 + P(entered) × the conditional value. Reason: a case should not
lose points for not taking a worse path that had more points available, such as a
report never validated (user decision on #6457/#6490, recorded in #6488). The
conditional values stay as they are, `None` when the scope is unreachable, so a
value from the start is still the baseline.

A step that takes a desideratum's scope out of reach (the chance it is entered is
above 0 before the step and 0 after it) changes that desideratum by 0 in
`outcome_change`; the rule lives there and nowhere else, so every case-advice reader
gets it. Reason: counting the closed scope as met would credit the option for leaving
it, so closing a report from RM Received came out harm-free and top (user decision
on #6369; ADR-0200). Case scoring of a history is unchanged: a scope never entered
still counts as met there.

Read an in-play desideratum's likelihood from the chance walk alone, and do not add a
second likelihood that assumes every participant does its part. Show how much a
desideratum depends on others through its in-play state, the order that ranks it below
met, and the list of events still needed, by who controls them (ADR-0235 items 1, 4
and 6). Reason: those already say whether a good outcome is still possible and who
must act, and a cooperative likelihood needs one plan for the case, which a joint model
cannot hold past two or three vendors: its states grow about fifteenfold with each
vendor (maintainer and measurements, #7126). To ask whether one future can still meet
every in-play desideratum together, search each vendor's one-vendor model with the set
of broken orderings in each node: a vendor's whole scope fits in a few thousand nodes.

Let a vendor's fix into the walk only once its report has passed through Accepted,
and carry that as a fact of the vendor's path (`VendorPath.accepted`), never as a
special case in case advice. Reason: CSB-18-001's state check is sound but not
complete, since a Deferred or Closed report passes it either way; without the history
rule a closure from RM Received raised the twelve's fix orderings and came out
harm-free (maintainer, #7113).

Read a generated action rule's verdict from case advice's own shift, as the option's
band for one vendor: harm-free when that vendor's deciding part (its end part, or its
embargo part when the end part is zero) is positive, unhelpful otherwise. Never score
the option a second time. Compare the verdicts with the authored rules position by
position, never pattern by pattern; show each rule disagreement and leave both tables
as they are. Reason: the generated rules are the evidence an authored rule is checked
against, so a second scorer could drift from the advice, and a disagreement marks a
wrong rule or a chance-model blind spot only a person can tell apart (ADR-0216).

Read a one-vendor position's verdict once for each set of desiderata a history can
leave open there, and state a band that differs between those sets as a conditional
verdict, never one history's band. Reason: a desideratum already met or broken changes
by nothing, so accepting a report deferred straight away is harm-free and accepting one
accepted before is not, at the same states (user decision on #6676, D6; SHD-05-029).

Give an authored rule joined to a step the position forces next (`vfdP..` forces V,
`pX` forces P) an unscored result, "not measured: this step happens anyway", never a
band. Reason: a forced step's shift is zero, so every rule on it would read as a rule
disagreement that says nothing about the rule (user decision on #6676, D19;
SHD-05-030).

Rebuild the action rules' docs fragments with `uv run action-rules-docs --write`, and
let the docs build only include them. Reason: building them walks the one-vendor
model for seconds, and `test_pages.py` fails when a committed fragment is stale
(SHD-05-008, SHD-05-009).

Group desiderata by `Desideratum.theme`, and never tell the twelve original ones
apart in a measure, by `origin` or by model; rebuild the catalog fragments with
`uv run desiderata-docs --write` after changing one. Reason: every desideratum is
counted the same (#6990, ADR-0234), `origin` is a record for the docs catalog,
`test_themes.py` fails on any code that branches on it, and `test_pages.py` fails on
a stale fragment (ADR-0128).

## What the Recorded Corpus Does Not Cover

The committed canonical recordings under `ui/src/recordings/` are the test corpus:
each is the CASE_MANAGER's own copy of a real scenario run. Several requirements
rest on ledger data no recording holds, so each needs a hand-built fixture or it
passes with nothing exercising it (CEH-06-003, CEH-06-006):

| Not in any recording | Leaves untested |
|---|---|
| A ledger with no CASE_MANAGER copy | the merge path and its reported holes |
| An embargo ended `END_TIME_REACHED` — every recording ends early with a cause | the end-time exit, its label and its bounding deadline |
| A `DECLINED` or `TIMED_OUT` consent row — every row is agreed, invited or uninvited | two of the three distinct consent answers |
| A Deployer holding no Vendor role — the one deployer also holds Vendor | the unprojectable participant |
| An admitted case reference — no recording offers or lifts one | the five defensive facts (`test_defense.py`) |

This is why the prefix check over the recordings cannot stand alone as the derivation
test: the corpus is missing exactly the shapes that break a naive derivation.

## Reuse the One JSONL Walker

A dimension state sits at several depths and several spellings in a payload snapshot,
and a walker that misses one reports no state for every affected row — which a measure
cannot tell from a state the case never reached. That tolerance is the requirement
(CEH-02-002); the rules it implements are in
[case-ledger-parsing](case-ledger-parsing.md).

**Where the code goes** is a layout choice, so it lives here rather than in the spec,
which states only the boundary that nothing in the protocol path imports the layer
(CEH-01-001):

- The layer is `vultron/measure/`, outside the protocol path. Each stage is a
  subpackage that reads through the one below it: the event history is
  `vultron/measure/history/` (`case_event_history`, `read_case_event_histories`),
  a sibling of `ledger/`, never part of it. The per-vendor case-state sequences are
  `vultron/measure/sequences/` (`case_state_sequences`), reading only the history.
  The path-preference counts (`vultron/measure/preferences/`,
  `path_preferences`) read only the history, never the ledger (ADR-0182).
  The chance baselines (`vultron/measure/baselines/`) read only
  `vultron/core/states/`, never a ledger.
- `vultron/measure/ledger/` is the reader every measure shares: `fields.py` (the
  tolerant field accessors and the dimension-state walker), `names.py` (the
  display-name resolver), `jsonl.py` (the tolerant file reader), `copies.py`
  (per-case complete-copy selection, merge and holes) and `ends.py` (whether the
  entries confirm the ledger's end). Its public names are
  re-exported from `vultron.measure.ledger`; import from there.
- The walker came out of `vultron/demo/report/`, and the report tool imports it from
  `vultron.measure.ledger`. The demo layer sits above the measure package, so that
  import goes downward; nothing in `vultron/measure/` imports `vultron.demo`.
- The display-name resolver (`collect_actor_names`, `friendly_actor_name`) moved down
  with it. Left in the demo layer, it would make the two packages import each other.
  Its URI fallback is `vultron.core.display.friendly_name`, not a second copy.
  The object labels and the registry phrase render (`phrases.py`) moved with it, so
  `vultron-case-history` (`vultron/measure/history/cli.py`) words an event as the
  report does.
- `discover_replicas` stays in `vultron/demo/report/timeline.py` with its glob.
- Two architecture tests in `test/architecture/test_measure_layer_boundaries.py`
  hold the layer's boundaries: no protocol-path import (CEH-01-001) and no write
  (CEH-01-002). A command that writes its own output file is admitted by name in
  that test's `OUTPUT_FILE_WRITERS`.

`vultron-demo-report` keeps its own module, its per-entry grain and its
replica-presence matrix: it is a demo-CI forensic artifact, while the event history
is a research instrument at the event grain.

### One tolerant reader, one strict wrapper

The two tools want opposite things from a malformed row. DRPT-01-004 has
`vultron-demo-report` exit non-zero when a file cannot be parsed. The measure layer
must instead degrade one bad row to one unusable entry and finish the rest, reporting
the row (CEH-02-008) — a single corrupt line in an archived ledger is worth reporting,
not worth losing every other event to.

So the shared reader is the **tolerant** one, and the strictness is a thin wrapper the
report tool applies (`_load_jsonl` in `vultron/demo/report/timeline.py`): it raises
when `read_ledger_file` reports any unusable row. Put
the strictness in the shared reader instead and the measure layer cannot read a
damaged archive at all.
