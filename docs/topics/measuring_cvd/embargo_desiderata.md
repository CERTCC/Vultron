---
stakeholder_type: [process-researcher]
level: 400
page_type: explanation
subject: neutral
description: >
  The Embargo theme: the desiderata that put an embargo's start, and its end on its own terms, before public awareness, a public exploit, or attacks, and every fix before that end.
---

# Embargo

{% include-markdown "../../includes/not_normative.md" %}

This page describes the Embargo theme of the Coordinated Vulnerability Disclosure (CVD) desiderata.
Its desiderata put an embargo, and its end on its own terms, before an event that exposes the users of the vulnerable software.
The page is for people who study the CVD process, and no part of it is normative.
[What Makes a Case Go Well](what_makes_a_case_go_well.md) defines a desideratum and the five themes, and [What a Case Records](what_a_case_records.md) gives the events and their symbols and the three ways an embargo ends.

---

## What this theme protects

An embargo is a means, not an end.
It exists to give vendors time for fix readiness ($\evF$) and fix deployment ($\evD$) before public awareness ($\evP$), a public exploit ($\evX$), and observed attacks ($\evA$).
The theme protects that time: an embargo in place before the exposure, an end that the participants planned, and every fix ready by then.
A case that achieves $\evF \prec \evP$ without an embargo is not a worse case.

A score keeps this theme in a part of its own, the embargo part ([Judging a Case Against Chance](judging_against_chance.md#the-end-part-and-the-embargo-part)).
Case advice bands an option by its end parts first, and by its embargo parts only when every end part is zero ([Option Bands Against Pathology Cases](option_bands.md#bands-layers-and-marks)).

---

## The desiderata

{% include-markdown "./_desiderata_embargo.md" %}

---

## Why each one is here

### An embargo before public awareness

$\evE \prec \evP$, $\evE \prec \evX$, and $\evE \prec \evA$ put an active embargo before each exposure.
They are one desideratum, because an embargo can start only before all three events ([Equivalence and implication](judging_against_chance.md#equivalence-and-implication)).

The prototype assumes that every case starts with an embargo.
The embargo is a default that the participants publish, or the protocol default ([Default Embargoes](../process_models/em/defaults.md)).
Under this assumption, a new case starts in Embargo Management (EM) Active, unless $\evP$, $\evX$, or $\evA$ already occurred.
In that condition, the case stays in EM None (EP-04-008, EP-04-020).
Thus $\evE \prec \evP$ fails only when the report arrives, or the case is created, after $\evP$, $\evX$, or $\evA$ already occurred.

An implementation that does not start every case with an embargo can fail this desideratum in more ways.
For example, the participants can be slow to agree to an embargo, and the vul can become public before they agree.
Thus the desideratum is itself an argument for default embargoes.
A default embargo is a mechanism that makes the case achieve the desideratum more often.

### An embargo that ends on its own terms

$\evExOwn \prec \evP$, $\evExOwn \prec \evX$, and $\evExOwn \prec \evA$ put the end of the embargo on its own terms before each exposure.
They are one desideratum too, and the most useful of the theme.
Public awareness and a public exploit each end an active embargo (VP-09-001).
Thus any embargo exit after $\evP$ or $\evX$ is an exit on a threat signal ($\evExThreat$).
Observed attacks SHOULD also end an active embargo (VP-09-003), and in this codebase the CASE_MANAGER does not commit an active embargo beside observed attacks (CSB-18-004).
Thus, in this codebase, an exit after $\evA$ is also $\evExThreat$.

The desideratum $\evExOwn \prec \evP$ shows that the embargo ended as planned.
Disclosure did not force the end of the embargo.
An embargo that ends early for another reason ($\evExOther$) fails the desideratum, because it did not end as planned.
But $\evExOther$ is not a threat signal, so the measure does not count it as $\evExThreat$.

This desideratum also covers two preferences that the measure cannot observe directly.
Participants SHOULD NOT publish while an embargo is active (VP-05-006, VP-05-014), and exploit publishers SHOULD NOT release exploit code while an embargo is active (VP-14-012).
The case cannot tell who made the vul public or who published the exploit.
But a participant that publishes during the embargo sets $\evP$ or $\evX$, and the embargo ends on a threat signal.
Thus the case fails $\evExOwn \prec \evP$ or $\evExOwn \prec \evX$.

### Every vendor's fix before the embargo ends on its own terms

$\evF_i \prec \evExOwn$ asks every vendor's fix to be ready before the embargo ends on its own terms.
It is stronger than the protocol requires.
VP-09-007 lets an embargo end when a quorum of vendors has a fix ready, and VP-14-009 asks participants to extend for a vendor whose fix is not ready yet.
A case that ends its embargo at a quorum fails the desideratum once for each vendor whose fix is not ready yet, and the measure counts each of these failures.

A lesser outcome is also worth observing.
The Case Owner can end the embargo early because a quorum of vendors has a fix ready.
The terminated embargo then records the cause `FIX_READY`, with the vendors whose readiness made the quorum (EMB-13-010).
But the protocol does not define a quorum.
The `FIX_READY` cause is a claim of the Case Owner, and the CASE_MANAGER records it as given (EMB-13-005).
Thus a measure can count the cases that ended at a claimed quorum, but it cannot judge whether the quorum was sufficient.

In the chance model, $\evExOwn \prec \evP$ holds whenever $\evExOwn$ occurs, so $\evF_i \prec \evExOwn$ alone implies $\evF_i \prec \evP$.

### A rule that this theme does not hold

A participant SHOULD NOT close its report while an embargo is active, unless it first tells the others that it is closing and whether its Embargo Consent continues (RMB-14-003).
The theme does not make $\evEx \prec \evC_i$ a desideratum.
The desideratum would reward a bad pattern: a participant publishes early, the embargo ends, and then the participant closes its report.

The other desiderata already cover the purpose of the rule.
A participant that publishes early makes the case fail $\evExOwn \prec \evP$.
A vendor that closes its report without a fix fails $\evF_i \prec \evExOwn$.
Also, a closed participant that agreed to the embargo is still bound by the embargo.

The Case Owner cannot close the case while an embargo is active, because the CASE_MANAGER refuses the close (CM-23-011).
Thus the rule that the Case Owner does not close the case while an embargo is active is a [conformance ordering](what_makes_a_case_go_well.md#conformance-orderings), not a desideratum.

---

## Further reading

- [What Makes a Case Go Well](what_makes_a_case_go_well.md) — the definition of a desideratum, the five themes, the path preferences about embargoes, and the catalog.
- [What a Case Records](what_a_case_records.md#splitting-embargo-exit-by-cause) — how the record splits an embargo's end by its cause.
- [Judging a Case Against Chance](judging_against_chance.md) — the chance baseline and weight of each desideratum on this page, and the equivalent groups.
- [EM Principles](../process_models/em/principles.md) — why an embargo exists and what cooperating with one means.
