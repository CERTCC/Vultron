---
stakeholder_type: [process-researcher]
level: 400
page_type: explanation
subject: neutral
description: >
  The Awareness theme: the desiderata that put a vendor's knowledge of the vul, or its decision on the report, before public awareness, a public exploit, or attacks.
---

# Awareness Before Exposure

{% include-markdown "../../includes/not_normative.md" %}

This page describes the Awareness theme of the Coordinated Vulnerability Disclosure (CVD) desiderata.
Its desiderata put a vendor's knowledge of the vul, or the vendor's decision on the report, before an event that exposes the users of the vulnerable software.
The page is for people who study the CVD process, and no part of it is normative.
[What Makes a Case Go Well](what_makes_a_case_go_well.md) defines a desideratum and the five themes, and [What a Case Records](what_a_case_records.md) gives the events and their symbols.

---

## What this theme protects

A vendor that knows of the vul can start on a fix, and a vendor that does not cannot.
The theme protects the vendor's head start on the exposure events: public awareness ($\evP$), a public exploit ($\evX$), and observed attacks ($\evA$).

Knowledge alone is not engagement.
The Report Management (RM) model separates them: a vendor can know of a report and still not validate it, accept it, or work on it.
So the theme holds both vendor awareness and the vendor's decisions on the report.

---

## The desiderata

{% include-markdown "./_desiderata_awareness.md" %}

---

## Why each one is here

$\evV \prec \evP$, $\evV \prec \evX$, and $\evV \prec \evA$ put vendor awareness before each exposure.
Public awareness before vendor awareness raises the vendor's support costs at the same time as it raises the pressure to fix.
A public exploit before vendor awareness is at least as bad, and attacks before vendor awareness show that adversaries are far ahead of defenders.

$\evAc_i \prec \evP$, $\evAc_i \prec \evX$, and $\evAc_i \prec \evA$ put report acceptance before each exposure.
Acceptance is the vendor's commitment to work on the report, so these desiderata reward a vendor that acts, not one that only knows.
They measure the period between vendor awareness and fix readiness, where the 2021 report's desiderata have nothing to measure.
Each implies the matching vendor-awareness desideratum, because a vendor cannot accept a report that it has not received.

$\evVa_i \prec \evP$ puts the vendor's decision that the report is valid before public awareness.
Validation is the first RM decision.
It is a weaker form of $\evF_i \prec \evP$: a vendor usually validates the report before its fix is ready, so a fix before public awareness usually comes with a validation before it too.
The exception is a vendor that decides the report is invalid, closes it, and later reports a fix (CSB-18-001), which the protocol permits but which is rare.

The desiderata of this theme about a report's validation or acceptance count every vendor, whether or not its report reaches Valid.
A report that the vendor closes as invalid breaks them, because public awareness, a public exploit and attacks each come in every complete history of the model.
This loss is intentional: an invalid report that enters the process uses effort that a valid case could have had ([Scope](what_makes_a_case_go_well.md#scope)).

[What Does *Success* Mean in CVD?](../background/cvd_success.md) gives the reasons for the three vendor-awareness desiderata of the 2021 report in plain words.

---

## Path preferences

### A report is judged correctly

A real vul should reach Valid, and a bogus report should reach Invalid.
The measure is, for each participant, the validation decisions known to be correct out of the decisions whose correctness is known.
It reads report validation ($\evVa_i$), the participant's status update to Invalid, and fix readiness ($\evF_i$).
The measure layer does not compute this ratio yet.

The case does not record which vendors the vul affects.
Thus the correctness of a validation decision is known only for some decisions.

The event history shows the correctness of some decisions by itself.
Usually a vendor decides that the report is Valid, accepts it, and later has a fix ready.
That fix readiness shows that the Valid decision was correct.
A vendor can also decide that the report is Invalid, later validate it again, accept it, and have a fix ready.
A fix is ready only after the vendor accepts the report (CSB-18-001).
The fix readiness shows that the vul was real for that vendor, so the earlier Invalid decision was wrong.
Fix readiness is a vendor event, so the ledger alone shows correctness only for vendors.

Other decisions need a judgment from outside the ledger, for example a quorum of participants that agree a vendor's products are affected, or a later public advisory.
A measure counts these decisions only when such a judgment is available, and names its source.

For participant $i$, the measure is:

$$
\frac{\text{decisions of } i \text{ known to be correct}}{\text{decisions of } i \text{ whose correctness is known}}
$$

A participant with no decision of known correctness has no ratio.
The preference comes from the 2022 criterion of validation accuracy ([Reward Criteria (2022)](origins/reward_criteria_2022.md)).

---

## Timing

[Margins and Intervals](margins_and_intervals.md) defines a margin and the other shapes of a timing measure, and says which timing measures are built.
The timing measures of this theme are the intake and triage intervals: how fast a report becomes a case and a commitment.
They are per participant, because RM is per participant.

!!! note "Invitees and their two Invites"

    An Invitee is a participant that the case invites to join.
    The case first sends the Invitee a Stub Invite, which asks the Invitee to join and carries a preview of the case: its summary, its Case Owner and the embargo in force, with the case's content withheld.
    After the Invitee joins, the case sends a Full-Case Invite, which carries the full case and asks the Invitee to judge the report (CM-11-011).
    The [Glossary](../../reference/glossary.md#messaging-and-protocol) defines both Invites.

| Measure | Definition |
|---|---|
| Time to validate | Report receipt by participant $i$ ($\evR_i$) to report validation by participant $i$ ($\evVa_i$) |
| Time to accept | $\evVa_i$ to report acceptance by participant $i$ ($\evAc_i$) |
| Time to join, for an Invitee | Its Stub Invite to joining by participant $i$ ($\evJ_i$) |
| Time to judge, for an Invitee | Its Full-Case Invite to its answer, which is $\evVa_i$ when it accepts (CM-11-011) |
| Report to case | The time on the report that created the case to case creation, when the report carries a time |

For an Invitee $i$, $\evR_i$ and $\evJ_i$ are the same event.
The reason is that acceptance of the Stub Invite puts the Invitee at RM Received (CM-11-001).
For an Invitee, then, time to validate is time to judge plus the wait between joining and receiving the Full-Case Invite.

The Case Owner's $\evR$ and the reporter's $\evAc$ are set when the case is created ([Statuses seated at case creation](what_a_case_records.md#statuses-seated-at-case-creation)).
A Case Owner with the Vendor role also has its $\evV$ set then.
The validation and acceptance by the Case Owner come later, each in its own ledger entry.
Thus time to validate is measurable for the Case Owner from case creation, and time to accept is measurable from the validation.
The reporter's $\evAc$ is not a decision, so the reporter has no time to accept.
The time that the Case Owner held the report before it created the case is not on the ledger.

Report to case is a bound on that time.
The ledger entry that adds the report to the case carries the report as received, with the time that the reporter put on the report (CLP-15-007, CLP-15-011).
The Case Owner received the report after that time and before it created the case.
Thus, when the reporter's clock agrees with the CASE_MANAGER's clock, report to case is an upper bound on how long the Case Owner held the report.
A reporter's clock that runs fast makes report to case too small, and it can make the value negative.
The interval uses two clocks, so it is a research measure.
A report that the Case Owner adds to the case later has no report to case.

---

## In a two-party case

A two-party case has one reporter and one vendor.
The desiderata, the path preference, and the intake and triage measures of the vendor do not change, and vendor $i$ is always the one vendor.

---

## Planned

No Epic plans a goal for this theme yet.

---

## Summary

| Kind of measure | In this theme |
|---|---|
| Ordering desiderata | Vendor awareness, report acceptance, and report validation, each before the exposure |
| Path preferences | A report is judged correctly |
| Timing | Time to validate, accept, join and judge, and report to case |
| Planned | None |

---

## Further reading

- [What Makes a Case Go Well](what_makes_a_case_go_well.md) — the definition of a desideratum, the five themes, and the catalog.
- [Judging a Case Against Chance](judging_against_chance.md) — the chance baseline and weight of each desideratum on this page, and the pairs that imply each other.
- [Margins and Intervals](margins_and_intervals.md) — the margin of each desideratum, the clocks, and which timing measures are built.
- [Handling and Completion](handling_and_completion.md) — the theme for the vendor's handling of its report after acceptance.
