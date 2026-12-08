---
stakeholder_type: [process-researcher]
level: 400
page_type: explanation
subject: neutral
description: >
  The Handling theme: the desiderata about how a vendor handles its report, accepting it before its fix is ready, and learning of the vul before another vendor's fix is ready.
---

# Handling and Completion

{% include-markdown "../../includes/not_normative.md" %}

This page describes the Handling theme of the Coordinated Vulnerability Disclosure (CVD) desiderata.
Its desiderata are about how a vendor handles its report on the way to a fix, rather than about an exposure event.
The page is for people who study the CVD process, and no part of it is normative.
[What Makes a Case Go Well](what_makes_a_case_go_well.md) defines a desideratum and the five themes, and [What a Case Records](what_a_case_records.md) gives the events and their symbols.

---

## What this theme protects

A vendor's fix is the result of the vendor's work on the report.
The theme protects the order of that work: the vendor commits to the report before it releases a fix, and no vendor starts late because another vendor's fix came first.
Neither desideratum names an exposure event, so both order steps of the vendors' own work.

---

## The desiderata

{% include-markdown "./_desiderata_handling.md" %}

---

## Why each one is here

### Acceptance before a fix

$\evAc_i \prec \evF_i$ asks a vendor to accept its report before its fix is ready, rather than defer or close it first.
The protocol enforces it only in part.
A vendor can report fix readiness only when its Report Management (RM) state is Accepted, Deferred, or Closed (CSB-18-001).
But the RM state can go from Valid to Deferred, or from Received to Closed, without Accepted.
A vendor that defers a report and then releases a fix follows the protocol, but fails the desideratum, and the measure counts this failure.

### Every vendor aware before any fix is ready is contested

$\evV_i \prec \evF_j$ asks every vendor whose report reaches Valid to learn of the vul before any vendor's fix is ready.
It relates two vendors, so a history of one vendor cannot express it, and its chance baseline comes from a two-vendor model.
Its intent is to keep a later vendor's time to fix from starting late.

The desideratum is contested.
The planning interview for issue [#6450](https://github.com/CERTCC/Vultron/issues/6450) found three objections:

- It is a proxy for an interest the per-vendor desiderata already measure.
  For the vendor that learns later, its own $\evF_i \prec \evP$ and $\evD_i \prec \evP$ measure what matters to it.
  A fix that is ready but not released costs that vendor nothing in itself.
- It is backwards in supply-chain cases.
  A downstream vendor often cannot fix until the upstream fix exists, and often learns of the vul because of the upstream fix.
- Its chance baseline is near 1 ([Every baseline](judging_against_chance.md#every-baseline)), so it holds almost always by chance, and its weight tells little.

The desideratum remains in the catalog because the research may still use it.
It is outside every vendor's scope, so no score and no case advice uses it ([ADR-0200](../../adr/0200-move-advice-puts-moves-in-bands-by-outcome-shift-not-by-one-case-score.md)).
Issue [#6501](https://github.com/CERTCC/Vultron/issues/6501) proposes an optional dependency graph between participants, which could replace it.

---

## Further reading

- [What Makes a Case Go Well](what_makes_a_case_go_well.md) — the definition of a desideratum, the five themes, and the catalog.
- [Awareness Before Exposure](awareness_before_exposure.md) — the theme for a vendor's acceptance of its report before an exposure.
- [Judging a Case Against Chance](judging_against_chance.md) — the chance baseline and weight of each desideratum on this page, and the score parts they belong to.
