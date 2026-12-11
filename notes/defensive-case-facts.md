---
title: "Defensive Case Facts: Mitigations, Detections and Published Fixes"
status: active
kind: plan
tracks:
  - "#6905"   # A ≺ B reads ¬(B ≺ A); a group on the left orders its first member
  - "#6906"   # a case reference states its resource's visibility
  - "#6907"   # a reference implying a public state agrees with its sender's status
  - "#6908"   # the event history emits the five defensive facts
  - "#6909"   # the defensive desiderata and their optional events
  - "#6910"   # case advice and the defensive action rules
  - "#7328"   # the standing lists both publications; hindsight grades them
  - "#6932"   # a public-state claim comes with evidence; unsupported is declined
  - "#7281"   # the fix-first desiderata reward a case that ends sooner
  - "#7293"   # epic: a benchmark profile sets how strictly each rule reads events
  - "#6969"   # epic: the measures grade a fix above a mitigation above no defense
description: >
  The plan for ADR-0227 and ADR-0228: every desideratum A ≺ B reads as "B does
  not come before A"; a case reference states whether its resource is public;
  mitigation, detection and fix-published facts come from admitted tagged
  references; a reference that implies a public state agrees with its sender's
  own status, and the case becomes public only through an authorized claim; new
  desiderata grade a fix above a mitigation above no defense. Holds each ruling
  with its reason and the order of the work.
related_specs:
  - specs/case-event-history.yaml
  - specs/case-management.yaml
  - specs/case-shadow.yaml
  - specs/cs-behavior.yaml
  - specs/received-status-handling.yaml
related_notes:
  - notes/case-event-history.md
related_adrs:
  - docs/adr/0227-a-desideratum-a-before-b-holds-unless-b-comes-first.md
  - docs/adr/0228-mitigations-detections-and-published-fixes-are-case-facts-read-from-tagged-case-references.md
  - docs/adr/0182-cvd-measures-take-chance-from-the-smallest-model-holding-each-desideratum.md
  - docs/adr/0235-case-advice-judges-each-option-goal-by-goal-by-what-it-meets-breaks-and-leaves-in-play.md
relevant_packages:
  - vultron.core.models
  - vultron.core.behaviors
  - vultron.measure
---

# Defensive Case Facts: Mitigations, Detections and Published Fixes

The measures order defensive facts beside the original six events (ADR-0228),
under one reading of every ordering desideratum (ADR-0227). The reading is built
(#6905, CEH-10): `Ordering` takes a `FirstOf` group on its left, and the walk
breaks an ordering only when its right side comes first. Case advice asks for any
one member of a group. A margin or a standing reads a group too: a standing names
each member, and a margin counts from the member recorded first. A case
reference's three-valued `visibility` and its link to a case Note are built
(CM-05-022, CM-05-023, CM-05-027, CM-05-028), as are the five facts in the event
history (CEH-04-029 to CEH-04-034) and the check that a reference agrees with its
sender's status (CM-34-015 to CM-34-018). The ten desiderata and their optional
events are built (#6909, CEH-12); four of them are contested (#7281). Case advice
offers publishing a mitigation or a detection as an option, and the defensive
action rules name the desiderata its fact serves (#6910, SHD-05-024). The
standing lists both publications for the coordinator, and the hindsight marks
grade the first of each kind (#7328, SHD-06-012, SHD-09-032). A public
mitigation or detection reference states its publisher, which the facts name and
the measures credit (CM-05-030, CM-05-031, CEH-04-035).

## Rulings and Their Reasons

- **`A ≺ B` means `¬(B ≺ A)`, for the whole catalog.** It is met on a tie, when A
  occurs and B never does, and when neither occurs; broken only when B comes while
  A has not. Reason: the goal fails at the moment B comes first, and an optional
  event such as a mitigation may never occur in the history the desideratum
  prefers (ADR-0227).
- **A tie in a recorded history is one ledger entry, never a time window.**
  Reason: the ledger does not group one act's entries, and closeness in time is
  ADR-0226's allowance goal (ADR-0227).
- **A group on the left orders its first member.** `(F or M) ≺ P` is met when either
  does not follow P. Reason: the conjunction `¬(P ≺ F) ∧ ¬(P ≺ M)` breaks the
  mitigation-only history and punishes a mitigation that follows a fix (ADR-0227).
- **A fallback is added beside its original, never in place of it.** `F ≺ P` and
  `(F or M) ≺ P` both count, giving a fix first 2 credits, a mitigation only 1 and
  neither 0. Reason: the user prefers a fix to a mitigation to nothing, and the
  original twelve stay comparable with the original research (ADR-0228).
- **A case reference states whether its resource is public and whether it
  discloses the vul; a Note's content becomes a fact through a reference to the
  Note.** Reason: a link alone cannot tell a private workaround from a published
  one, nor a hardening advisory or silent patch from a disclosure, and one
  structured source keeps one fact (ADR-0228).
- **Disclosure means an adversary could reproduce the vul in short order.** Knowing
  only that a product has a problem does not, by itself, disclose it. Reason: an
  embargo torn down on a rumor is a cost of its own (ADR-0228).
- **A reference states its claim explicitly; a combination with no single meaning
  is invalid at creation, never interpreted.** A `public_not_disclosing` reference
  tagged `exploit` fails to construct, so the trigger refuses it and the inbox
  answers 422; the reason tells the sender to mark it `public_disclosing` or drop
  the tag. `mitigation`, `signature` and `patch` mean one thing at every
  visibility. Reason: two receivers can read an ambiguous claim two ways, and the
  maintainer wanted the error at object creation (PR #7275, ADR-0228).
- **A reference that implies a public state agrees with its sender's own status.**
  A disclosing reference implies P, and a disclosing `exploit` reference X too;
  the sender's trigger refuses one its status does not assert, and the
  CASE_MANAGER refuses such an offer whole with a refusal notice. Reason: a
  participant's claims do not contradict each other, and the receiver never
  guesses which half is true (ADR-0228).
- **A reference never adopts a case state.** The case becomes public only through
  a status claim the Case Owner authorizes (RSH-07-001), with the publication as
  the claim's evidence; a Case Owner that judges an unmarked reference disclosing
  may claim P itself. Reason: adopting a reported state waits for the Case Owner,
  and an embargo does not end on a rumor (ADR-0226, ADR-0228).
- **A public-state claim comes with evidence; an unsupported or unverified one
  is declined.** Receipt stays liberal, and the Case Owner's authorization judges
  the evidence (#6932, RSH-07-009). Reason: the Case Owner can only evaluate what
  the claim shows.
- **Mitigation and detection published do not imply P; fix published does.** Fix
  published occurs at the later of the first public patch reference and P. Reason:
  a fix published is the vul and its fix both public, so a silent patch counts
  once the vul is public (ADR-0228).
- **A public exploit makes the case public for fix published.** The history emits
  fix published at the adoption of X when no P came first. Reason: `pX` is
  ephemeral and its next event must be P (CSB-17-012), and the history already
  places the event a transient state forces (CEH-05-009).
- **An optional defensive event is offered only beside one of the case's own
  steps, never in a state that needs one event.** Reason: a defensive fact may
  never occur, so it never keeps a walk going, and every baseline over the case's
  own events stays as it was (CEH-12-002, CEH-12-011).
- **The four fix-first desiderata are contested, outside every scope.** Reason:
  they are met when the lesser defense never comes, and the walk holds it less
  often the sooner it ends, so closing a report never accepted gains on all four
  and case advice shows it harm-free (CEH-12-013, #7281).
- **Publishing a mitigation or a detection is an open option; the other three
  facts are not.** Each causes its published fact, and its available fact in the
  same step, never P, and is offered until that fact is published. Reason: it is
  one participant's act whose effect the facts state; a fact available only to
  the participants and a fix published follow from other acts (ADR-0228,
  SHD-05-024).
- **A defensive fact names the publisher its reference states** (`published_by`,
  CEH-04-035), read from the reference's `attributedTo` (CM-05-030), which a
  public `mitigation` or `signature` reference must state (CM-05-031). Reason:
  the completion goal and the hindsight marks credit the publisher, and the
  participant that offers a link is often not its publisher; a reference is
  declarative, so no reader infers one (ADR-0228).
- **Fix published is a fact, not a state.** Reason: a state changes the core states,
  invariants, oracle and every chance model together; #6911 weighs it later.

## Order of the Work

1. #6905 (the reading) and #6906 (the reference visibility) start in parallel.
2. #6908 (the event history) and #6907 (the consistency check) follow #6906;
   #6932 (evidence with a claim) follows the public-state basis of ADR-0226 (#6895).
3. #6909 (the desiderata) follows #6905 and #6908.
4. #6910 (case advice and the action rules) follows #6907 and #6909.

## Open Follow-ups

- #7281: score the fix-first desiderata without rewarding a case that ends sooner.
  Epic #7293 sets the direction: a benchmark profile states how strictly each rule
  reads the case's events.
- #6911: a published vul and a published fix as separate case states.
- #6912: a publication as an activity of its own, on an existing AS2 verb.
- #1955: a deployer's status records mitigation deployed, apart from fix deployed,
  as another kind of participant status update, not a new message.
