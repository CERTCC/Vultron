---
title: "How an Embargo Ends: Public-State Basis and Embargo-Ending Measures"
status: draft
kind: plan
tracks:
  - "#6898"   # breach path preferences
  - "#6899"   # the embargo does not outlive P, X or A (24-hour default)
  - "#6900"   # demos publish only after a normal end
  - "#6901"   # the allowance is configurable
  - "#6721"   # epic: the measures judge how each embargo ended
  - "#5562"   # epic: demos show an embargo ending on schedule
  - "#6732"   # idea: a deliberate publication told from a leak (ADR-0236)
description: >
  The plan for ADR-0226: a status update that raises P, X or A states its
  basis (who made it public, with CVE-format evidence); the threat-signal
  teardown names the status that caused it; the Case Owner decides whether
  evidence becomes case references; the measures record embargo breaches and
  whether the embargo outlived a public signal, within a 24-hour protocol
  default; and the demos publish only after a normal end. A basis also states
  whether the information was made public on purpose, and the hindsight marks
  grade a publisher's own deliberate publication as its choice (ADR-0236).
  Holds each ruling
  with its reason, the order of the work, and the requirement text each part
  adds.
related_specs:
  - specs/status-dimension-objects.yaml
  - specs/received-status-handling.yaml
  - specs/em-behavior.yaml
  - specs/response-format.yaml
  - specs/case-management.yaml
  - specs/case-event-history.yaml
  - specs/case-shadow.yaml
  - specs/case-ledger-processing.yaml
  - specs/cs-behavior.yaml
  - specs/vultron-protocol-spec.yaml
related_notes:
  - notes/embargo-lifecycle.md
  - notes/case-event-history.md
  - notes/bt-integration.md
  - notes/case-event-intervals.md
related_adrs:
  - docs/adr/0226-how-an-embargo-ends-is-judged-by-what-made-it-end-and-a-public-state-claim-states-its-basis.md
  - docs/adr/0182-cvd-measures-take-chance-from-the-smallest-model-holding-each-desideratum.md
  - docs/adr/0235-case-advice-judges-each-option-goal-by-goal-by-what-it-meets-breaks-and-leaves-in-play.md
  - docs/adr/0236-a-public-state-basis-states-whether-it-was-made-public-on-purpose-and-a-publishers-own-deliberate-publication-is-graded-as-its-choice.md
relevant_packages:
  - vultron.core.models
  - vultron.core.behaviors
  - vultron.wire.as2
  - vultron.measure
  - vultron.demo
---

# How an Embargo Ends: Public-State Basis and Embargo-Ending Measures

The measures judge an embargo by what made it end (ADR-0226). A planned
disclosure follows a normal end; a P, X or A that arrives while the embargo is
active is a bad end, and the status that raised it says why. A teardown names
the status update that started it in its `Update`'s `inReplyTo` (EMB-13-018).
The status basis is built (SDO-03-011 to SDO-03-015, RSH-09-014 to
RSH-09-018), and so are the outlive goal (`EmbargoOutlive` in
`vultron.measure.preferences`, CEH-08-001 to CEH-08-006), the breach record
(`EmbargoBreach`, CEH-04-021 to CEH-04-023, CEH-08-007 to CEH-08-009) and the
lift of evidence into the case's references (CM-34-012 to CM-34-014); the rest
is not.

## Rulings and Their Reasons

- **A planned disclosure follows a normal end.** A publication counts as planned
  only at or after the end time, or after an early end on the embargo's own terms
  (fixes ready or deployed). Reason: the Case Owner tracks the case but does not
  dictate others' behavior, so its publication is not planned by fiat; and a
  participant can break an embargo of its own free will and still report that it
  published, so "any participant's publication" would score a breach as planned.
  The CASE_MANAGER runs its end-time check before it judges a received status
  (a clock decision, CLP-10-025), so a publication received at or after the end
  time follows the end on the ledger and needs no tie rule.
- **The cause of a teardown is on the ledger.** An automatic teardown is a
  cascade of CASE_MANAGER entries started by the status update that set P, X or
  A. Reason: the reason for the teardown therefore belongs on that status update,
  not on a new act.
- **The basis is structured, with text and evidence beside it.** Reason: a
  measure reads only a value from a fixed list (EMB-13-004 sets the same rule for
  a termination's `summary`), and a status update has room to share evidence for
  whatever state it asserts.
- **Evidence uses the case's reference format** (`CaseReference`, whose link
  carries the CVE data model's reference tags), written by the status's sender.
  Reason: it already matches the needed shape and the case already holds it.
- **Who made it public:** the sender, another participant it names, someone
  outside the case, or unknown. A carries evidence, because attacks are
  observed, not published. Reason: a breach's record keeps what each status
  said made the information public, beside its evidence.
- **A basis is an observation, recorded as received.** Each basis supports its
  flag on its own; several for one flag, even from one sender, are kept side by
  side, and their "who" values are implications about cause, not a
  contradiction. The receiver refuses only a basis it cannot read (RSH-09-014,
  RSH-09-017). Reason: "I posted to reddit" and "I saw this on reddit", with
  links, are both true, and either shows the information is public (maintainer,
  PR #7082, 2026-12-08).
- **The Case Manager or Case Owner decides what the observations mean.** The
  measures choose no "who" between observations. Reason: "it's still up to the
  Case Manager/Case Owner to decide what to do with those observations"
  (maintainer, PR #7082, 2026-12-08).
- **A breach is one fact of the case, with perspectives.** An embargo that P
  or X reached while in force is one breach, holding its evidence and what each
  status said about it; no breach is counted against a participant (CEH-08-007
  to CEH-08-009). Reason: "I don't want this to turn into a blame game ...
  Those aren't distinct breaches, it's just one breach with different
  perspectives on the story of what happened" (maintainer, 2026-12-08).
- **A breach is a path preference, not a desideratum.** Reason: case advice
  already penalizes publishing during an embargo through "the embargo ends on its
  own terms before P", so the new fact adds the breach's record, which needs no
  chance model.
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
- **Lifting evidence into the case's references is the Case Owner's choice.** It
  may delegate the choice to the CASE_MANAGER and set "add automatically" as a
  default policy; this codebase implements that default as a project choice. The
  protocol says only that the choice is the Case Owner's. The other path is not
  built: the maintainer on PR #7141, "YAGNI says we already have the default
  prototype decision that we just automatically lift anything that arrives".
- **Demos publish only after a normal end.** Reason: a demo that publishes during
  its embargo looks like a rogue publication, which none of them intends.

## Means Decided Without a Ruling

- **A basis is optional.** A raised flag with none reads as unknown, so a peer
  that sends none is not refused (receive liberally, as RSH-09-003 does for an
  omitted dimension).
- **Only the adopting case status carries a basis.** Later snapshots (an EM
  change, a teardown) carry none, and a report that only adds a basis for a flag
  the case already holds commits no case status (RSH-04-009). Reason: a case
  status is not changed after it is appended. An adoption carries every basis
  its report states, so a flag can gain a basis on a later adoption. A measure
  reads a flag's basis from the adopting case statuses in the history, or from
  the received participant statuses, never from the current case status (#6898).
- **The CASE_MANAGER carries the basis as received** on the status it records
  (RSH-09-010). On the case status it adopts from it, "the sender" becomes the
  sender's actor id, so the case status does not read as the CASE_MANAGER's own
  publication.
- **The allowance starts at the first status reporting the signal**, by its
  commit stamp, and ends at the embargo's exit, on the CASE_MANAGER's clock, which
  does not decrease (CLP-14-003). Reason: a true record that a message arrived
  ("I received this status") is ledgered on receipt and not held back; any delay
  sits in its consequences (adoption into the case, then the teardown), which is
  what the allowance measures.
- **The outlive goal measures its own interval.** It runs from the entry above
  to the embargo's exit, so it does not call the case event interval query,
  whose ends are events of the history: the case-level P, X or A is stamped at
  adoption (CEH-03-012). It shares that query's clock rule and its open and
  cut-off forms, and the 24-hour allowance stays a limit of this goal, not of
  the query (`notes/case-event-intervals.md`).

## Order

- **Basis first** (#6895). The status basis and the teardown's `inReplyTo`
  link to its status update are the facts the measures read; the breach record
  (#6898) and the demos wait for the basis.
- **The outlive goal needs only the ledger** (#6899). It reads the commit stamps
  of the first status reporting the signal and of the exit, so it can land beside
  the basis; its configurability (#6901) follows it.
- **Demos last** (#6900). They send a basis, so they follow #6895.

## Requirement Text the Work Adds

IDs are proposals; each Task takes the next free ID in the named group.

### The basis (status-dimension-objects, received-status-handling)

- Now SDO-03-011 to SDO-03-015 and RSH-09-014 to RSH-09-018; the model is
  `vultron/core/models/public_state_basis.py`. The parts below build on it.

### Lifting evidence (case-management, beside CM-34)

- Landed as CM-34-012 to CM-34-014 in `specs/case-management.yaml`; the spec
  is the requirement text. The lift reads the received status, so it does not
  wait on adoption, and a reference counts as held by its id or its link's
  `href`.

### The teardown's cause (em-behavior, EMB-13)

Now EMB-13-018: a `THREAT_SIGNAL` termination's `Update` names the status
update that started the teardown in `inReplyTo` (RF-08-005). The termination
itself names no act, so a measure reads the cause from that `inReplyTo`.

### The measures (case-event-history)

- Landed as CEH-04-021 to CEH-04-023 (the event's bases and the observations)
  and CEH-08-007 to CEH-08-009 (one breach per embargo, with its perspectives)
  in `specs/case-event-history.yaml`; the spec is the requirement text.
- The outlive goal landed as CEH-04-019, CEH-04-020 and group CEH-08 in
  `specs/case-event-history.yaml`; the spec is the requirement text.

### The action rules (case-shadow, SHD-05)

- Landed as SHD-05-031 and SHD-05-032 in `specs/case-shadow.yaml`.

## Deliberate Publication and Leaks (ADR-0236)

The hindsight marks grade the step that makes the public aware (P) by a fact
the basis adds: whether the information was made public on purpose. Nothing
below is built yet.

### Rulings and Their Reasons

- **"How" is a second field beside "who".** Values: deliberate, unintentional,
  not known; none stated reads as not known. Reason: whose act it was and
  whether it meant to publish are independent, and a joined list needs a value
  for each pair.
- **Only the publisher's own statement grades its step.** Read it from the
  status the publisher sent, where its basis still says "the sender". Never
  read it from the adopted case status, whose author is the CASE_MANAGER and
  whose basis names the sender as another participant (RSH-09-018). Reason: one
  participant's account of another must not mark the other's step (maintainer,
  #6732 planning, 2026-12-08; the no-blame rule of CEH-08-009).
- **A bound publisher's deliberate publication is bad.** Bound: a signatory of
  the embargo in force, or lapsed from it after agreeing to an earlier version
  it revises (CEH-08-007). Reason: "deliberate participant choice to publish
  while an embargo is in force (and that they were consenting to) is a bad
  choice" (maintainer, #6732 planning, 2026-12-08).
- **An unbound publisher's deliberate publication is chance.** The line says
  the publisher had not agreed to the embargo in force. Reason: "if they had
  not consented to it it's neutral or chance" (maintainer); neutral would
  claim the step changed nothing. This widens chance to "an event no
  participant of the case chose under an embargo it agreed to" (maintainer,
  PR #7168, 2026-12-08: "yes"); every statement of chance's meaning in code,
  docs and specs takes the widened text.
- **With no embargo in force, or after an own-terms end, a deliberate
  publication is graded by the case advice** like any other step. Reason: it
  is a participant's choice and no agreement bears on it.
- **Everything else keeps today's rule.** An unintentional or unknown "how",
  another participant's or an outsider's "who", or no basis at all leaves the
  order rule (SHD-09-014, SHD-09-015); a P a public exploit forced stays
  chance (SHD-09-013). Reason: a case whose participants send no "how" grades
  as it does today.
- **A stated "how" is not judged.** A publisher that breaks an embargo and
  states its publication was unintentional gets chance. Reason: a basis is an
  observation recorded as stated (RSH-09-016), and what it means is the Case
  Manager's or Case Owner's call.

### Order

- **The field first.** The model, wire form and receiver carry "how"; the
  measures read nothing new yet.
- **The grading second**, after the field: the hindsight marks read the
  publisher's own status and its consent at that step.

### Requirement Text the Work Adds

IDs are proposals; each Task takes the next free ID in the named group.

- SDO-03: A public-state basis for P or X MAY state how the information was
  made public: deliberately, unintentionally, or not known. A basis for A
  SHOULD NOT state how.
- RSH-09: A receiver MUST read a basis for P or X that states no "how" as made
  public in a way not known, and MUST NOT refuse a status for the "how" a basis
  states.
- SHD-09: The step that makes the public aware MUST be graded as a
  participant's publication when that participant's own status states that it
  made the information public, deliberately. SHD-09-013 takes precedence.
- SHD-09: Such a step MUST be marked bad while an embargo is in force that the
  publisher is a signatory of, or has lapsed from.
- SHD-09: Such a step MUST be marked chance while an embargo is in force that
  the publisher is neither a signatory of nor lapsed from, and its line MUST
  say that the publisher had not agreed to the embargo in force.
- SHD-09: With no embargo in force, or at or after an embargo's end on its own
  terms, such a step MUST be graded by the rules for any other step.
- SHD-09-014 and SHD-09-015 keep the order rule for every other P.

## Where the Folded Step Stays

`vultron/measure/scoring/record.py` ends an embargo in force at a threat signal
"even before the ledger records the exit", to match the chance model's one step.
That stays for the walk's state; only the outlive goal reads the ledger's own
order and times.
