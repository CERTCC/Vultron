---
stakeholder_type: [process-researcher]
level: 400
page_type: explanation
subject: neutral
description: >
  The Defense theme: the desiderata that put a ready or deployed fix before public awareness, a public exploit, or attacks.
---

# Defense Ready Before Exposure

{% include-markdown "../../includes/not_normative.md" %}

This page describes the Defense theme of the Coordinated Vulnerability Disclosure (CVD) desiderata.
Its desiderata put a fix, ready or deployed, before an event that exposes the users of the vulnerable software.
The page is for people who study the CVD process, and no part of it is normative.
[What Makes a Case Go Well](what_makes_a_case_go_well.md) defines a desideratum and the five themes, and [What a Case Records](what_a_case_records.md) gives the events and their symbols.

---

## What this theme protects

A fix is the defense that ends a user's exposure.
A fix that is ready lets deployers act, and a fix that is deployed protects them.
The exposure events are public awareness ($\evP$), a public exploit ($\evX$), and observed attacks ($\evA$).
Each one tells adversaries of the vul, gives them the means to use it, or shows that they already do.
A case in this theme gets the defense in place first.

---

## The desiderata

{% include-markdown "./_desiderata_defense.md" %}

---

## Why each one is here

$\evD \prec \evP$, $\evD \prec \evX$, and $\evD \prec \evA$ put a deployed fix before each exposure.
A deployed fix is the strongest defense, because users are protected before adversaries learn of the vul.
It is also the hardest to reach: most fixes need deployers to act, and telling deployers usually makes the vul public.

$\evF \prec \evP$, $\evF \prec \evX$, and $\evF \prec \evA$ put a ready fix before each exposure.
Deployers can take no action until a fix is ready.
Public awareness also tells adversaries, so a fix that is ready first shortens the race between the vendor and the adversary.

$\evF_i \prec \evP$ asks every vendor's fix to be ready before public awareness.
It is $\evF \prec \evP$ stated for each vendor of a case with more than one vendor.
"Every vendor" is the strictest rule for combining the vendors, and [Multi-Party CVD (MPCVD) benchmarking](benchmarking_mpcvd.md) names a majority rule and a risk-weighted rule as other choices.
A vendor's score counts it once, as $\evF \prec \evP$ ([Judging a Case Against Chance](judging_against_chance.md#where-each-desideratums-chance-comes-from)).

[What Does *Success* Mean in CVD?](../background/cvd_success.md) explains the 2021 report's six fix desiderata in plain words, one section each.

### A desideratum this theme does not hold: deployers who join early

The theme has no desideratum about when deployers join the case.
Fix deployment can be a better measure of the vulnerability management that follows CVD than of CVD itself.

Some cases have deployers anyway.
For example, a vendor that runs a cloud service also deploys its own fix, and so does an organization that runs its own vulnerability disclosure program.
When a case has deployers, a case in which they join before public awareness ($\evJ_k \prec \evP$) is better than a case in which they join after.
A deployer that joins only after $\evP$ cannot achieve $\evD_k \prec \evP$, however quickly it acts.

But this order is often not achievable, for three reasons:

- It is difficult to tell deployers from the public.
- It is difficult to be fair: a case that includes some deployers must decide which deployers to exclude.
- When the group of deployers becomes large enough, telling the group is the same as telling the public.

Even so, a case can include a small number of large deployers, such as service providers, before publication.
In past cases, this action has protected critical infrastructure before the fix reached everyone else.

The protocol does not require a case to invite a deployer, and the case does not record which fix a deployer deployed.
Thus a measure sees only the deployers that join, and a case that invites no deployers cannot fail an order about deployers.
[ADR-0182](../../adr/0182-cvd-measures-take-chance-from-the-smallest-model-holding-each-desideratum.md) scores a multi-party case per vendor, and leaves a participant with no vendor path, such as a deployer, out of scope until it has measures of its own.

---

## Further reading

- [What Makes a Case Go Well](what_makes_a_case_go_well.md) — the definition of a desideratum, the five themes, and the catalog.
- [Judging a Case Against Chance](judging_against_chance.md) — the chance baseline and weight of each desideratum on this page.
- [Warning Before Harm](warning_before_harm.md) — the theme for the case in which public awareness comes before a fix.
