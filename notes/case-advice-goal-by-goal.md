---
title: "Goal-by-Goal Case Advice: Implementation Plan"
status: draft
kind: plan
tracks:
  - "#7115"   # idea: case advice judges each option goal by goal
  - "#7154"   # the judgement and the pathology results
  - "#7155"   # the shadow page with the one picker for whose options
  - "#7156"   # hindsight marks: beaten or not beaten
  - "#7265"   # breaks / raises risk and meets / improves odds wording
  - "#7157"   # one list: options, good practices, expectations
  - "#7131"   # the shared desideratum states
  - "#7132"   # the reader pages
  - "#7125"   # remove the bands once the new comparison is checked
  - "#7114"   # epic: options beside the good outcomes they leave in reach
  - "#7204"   # every report held to the report-handling desiderata
  - "#7290"   # a rule asserts a goal whose premise the chance model leaves out
description: >
  How this codebase builds the case advice of ADR-0235: the rulings that the
  record leaves to the implementation (the likelihood of a desideratum whose
  scope some futures never enter, exact zone and mark arithmetic, how a failed
  expectation reaches CI, a desideratum asserted under a premise the chance
  model leaves out), the order the Tasks land in, and where each Task writes
  its requirements.
related_specs:
  - specs/case-shadow.yaml
related_notes:
  - notes/case-event-history.md
  - notes/case-completion.md
related_adrs:
  - docs/adr/0235-case-advice-judges-each-option-goal-by-goal-by-what-it-meets-breaks-and-leaves-in-play.md
  - docs/adr/0182-cvd-measures-take-chance-from-the-smallest-model-holding-each-desideratum.md
  - docs/adr/0190-shadow-mode-is-a-standalone-read-only-advisor-that-translates-a-case-on-request.md
  - docs/adr/0240-an-authored-rule-asserts-a-goal-whose-premise-the-chance-model-leaves-out-and-is-not-checked-on-it.md
---

# Goal-by-Goal Case Advice: Implementation Plan

ADR-0235 decides what case advice shows. This note holds the rulings it leaves
to the implementation, and the order the work lands in.

## Rulings

### The likelihood is taken over the futures where the desideratum applies

An in-play desideratum's likelihood is the chance it ends up met **among the
futures that enter its scope**: the `desiderata_values` reading of
`vultron/measure/baselines/values.py`, not `expected_outcomes`. Its chance
value, which the move mark compares against, is read the same way.

Reason: ADR-0235 says a desideratum that no longer applies is not a loss. An
option that only makes an embargo less likely to end on its own terms therefore
gets no mark on `F_i ≺ ExOwn`.
The `expected_outcomes` reading counts a never-entered scope as met, so the
same option reads as a gain. Decided by the maintainer on 2026-12-08 (#7115).

- A desideratum's state is **no longer applies** only when no reachable future enters
  its scope (`desiderata_values` gives `None`). A partial change in the chance
  of entering it moves neither the zone nor the mark.
- A case score still counts a never-entered scope as met (ADR-0182). The two
  readings answer different questions, so neither is changed to match the
  other.

### Zones and marks use exact fractions

The walk gives `Fraction` values. Zones and marks are computed from those values,
never from floats, so that 1/3 and 2/3 fall in toss-up and `=` means exactly
equal, as ADR-0235 decides for zones and marks. Tests hold each boundary at
its exact value.

### The state classifier is one function

The state after an option and the status of a case's history are the same
classification at different points (ADR-0235). Case advice calls the
`DesideratumStatus` classifier that #7131 reshapes, at the prefix extended by
the option. It does not write a second one.

### A failed expectation fails CI unless it cites a blind spot

An expectation that fails at a position its pattern matches fails the test
suite, unless the expectation cites an open issue for the chance model's blind
spot there (SHD-05-042). A rule cites only an issue in `OPEN_BLIND_SPOTS`
(`vultron/measure/action_rules/blind_spots.py`); closing the issue means removing it
there, which fails every rule that still cites it. An embargo's protection of
the fix desiderata is not one: the walk leaves its premise out by design, so the
rules assert it (see below). Every result,
cited or not, is listed on the generated page, and that page keeps the currency
check that SHD-05-009 gives the comparison page today.

Reason: ADR-0235 reports a failed expectation to a person. A test that fails
on an uncited failure makes a change that breaks a sound expectation visible
in its own PR, and the cited blind spots stay visible without turning CI red.

### An expectation checks each named desideratum still in play

An expectation passes at a position when its option meets every desideratum
it names that is in play before the option, or moves it to a higher zone
(SHD-05-041): a `+` inside a zone does not pass. A named
desideratum already met or broken there is shown as settled and not checked;
where every named one is settled, the result is "not checked".

Reason: an option cannot move a settled desideratum, so requiring it would fail
the expectation for the history, not for the option. The check reads zones as
*beats* ranks them and the no-harm test reads a fall (SHD-03-010, SHD-03-011).

### A forced step makes a rule an expectation that is not checked there

A rule whose action is the step the state model forces next, such as a public
exploit making the vul public, changes a state the chance model holds, so the
rule is an expectation (SHD-05-040). At that position no participant chooses
the step, so the result is not checked, and says the step happens anyway. A
rule that is an option at one position and causes no state change at another
names no kind and is split by its CS part.

Reason: the kind is a property of the rule, read from the states its pattern
matches; a forced step is a state change even though no one chose it.

### A hindsight step is compared with every open joint option

A hindsight mark's *beaten* or *not beaten* compares the step with every open
option of the case's joint model (`judge_options` at the point before the
entry), not only the steps the band advice's listed options make. A beating
option is named by the first listed option that makes the same joint step, and
by its joint event, such as `F_2`, when none does.

Reason: the case advice of ADR-0235 judges the joint model's open options, so
the mark and the advice page compare the same set (SHD-09-024, #7156).

### Gained and lost are the step's four moves; a trade has both

A hindsight mark lists as **gained** the desiderata the step meets or improves
the odds of, and as **lost** those it breaks or raises the risk to, each named
by its move (`GoalJudgment.move`). The advice's `gains` and `gives_up` read the
same move, so one zone test serves the row, the lists and the no-harm group. A
step with both is a **trade**, and its mark says what it traded for what. A
desideratum that no longer applies, or moves inside its zone, is in neither
list: an in-zone move shows only as its mark.

Reason: meets and breaks are for good, while improved odds and raised risk are
zone moves a later step can undo, and a reader must tell them apart; the
maintainer's framing of harm as "makes broken" and raised risk as a zone move
toward broken (SHD-03-011, SHD-09-026, #7265).

### A desideratum whose premise the chance model leaves out is asserted

A rule names each desideratum as checked or as asserted under a premise from one
fixed list (ADR-0240). An asserted desideratum is not checked at any position;
the page and the option list show it as taken as given, with its premise in full
words, never a short label. The list starts with two premises: an embargo makes
publication less likely than no embargo would, and more time lets a vendor deploy
a fix before the embargo ends. The four embargo rules that name `D≺P` assert it;
the proposal and acceptance of an embargo stay checked on `E≺P`.

Reason: the walk gives public awareness one weight with or without an embargo and
has no clock, so no check of these claims can pass, and a check that cannot pass
says nothing about the rule. The first premise needs no value: publication has
a participant source and an outside source, an embargo lowers only the first, so
the total falls (ADR-0240). A blind-spot citation is kept for a gap that work
could close (spike #6492, maintainer 2026-12-10).

## Order of Work

1. #7131 gives the desideratum status its six states. The judgement uses that
   classifier, so it lands first.
2. #7154, the judgement: each option's per-desideratum state, zone, mark, the
   *beats* relation, the no-harm options and what has to go right, in
   `vultron/measure/advice/`. The same Task restates the pathology cases P1 to
   P8 (`test/measure/advice/pathologies.py`) for the new comparison and records
   their results on a page beside the spike record,
   `docs/research/option_bands.md` (ADR-0235 § Validation).
3. The shadow page (#7155), the hindsight marks (#7156), and the one list of
   options, good practices and expectations (#7157). These read the judgement
   and do not depend on one another.
4. #7125 removes the bands, layers and generated action rules, and repoints
   the specs, notes, pages and glossary. It keeps
   `vultron/measure/action_rules/grouping.py`, which the expectations page
   reads to state its positions as patterns. #7132 writes the reader pages and
   keeps the band comparison on
   `docs/topics/measuring_cvd/action_rules_against_option_bands.md`, which
   #7125 removes with the bands.

ADR-0235 keeps the band code in place, passing its tests, until #7125 removes
it. A Task in steps 2 and 3 adds the new advice beside the
bands and does not edit them.

## Requirements

Each Task adds the `specs/case-shadow.yaml` items for the rules it builds in
the same PR as the code. Each item has `adr: [ADR-0235]` and a `verification:`
that names the test it adds. Spec items written ahead of the code would need
`verification_debt` markers, and the growth guard refuses new ones
(MS-10-016). The SHD-03, SHD-05 and SHD-06 items that describe bands stay
until #7125 retires them.
