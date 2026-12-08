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

The desiderata of this theme about a report's validation or acceptance count only the vendors whose report reaches Valid.
The case does not record which vendors the vul affects, so these desiderata measure the timing of the decisions, not whether a decision of Invalid was correct ([Scope](what_makes_a_case_go_well.md#scope)).

[What Does *Success* Mean in CVD?](../background/cvd_success.md) gives the reasons for the three vendor-awareness desiderata of the 2021 report in plain words.

---

## Further reading

- [What Makes a Case Go Well](what_makes_a_case_go_well.md) — the definition of a desideratum, the five themes, and the catalog.
- [Judging a Case Against Chance](judging_against_chance.md) — the chance baseline and weight of each desideratum on this page, and the pairs that imply each other.
- [Handling and Completion](handling_and_completion.md) — the theme for the vendor's handling of its report after acceptance.
