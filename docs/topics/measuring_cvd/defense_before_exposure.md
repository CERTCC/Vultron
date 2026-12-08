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

### Attacks after deployment show a vulnerable system somewhere

An attack succeeds only on a system that does not have the fix deployed.
Thus observed attacks ($\evA$) after any fix deployment ($\evD$) show that some system was still vulnerable, inside the case or outside it.
Most deployers are not participants, so the case cannot see global deployment, and a close cannot wait for it.
For this reason, the case's $\evD$ is the deployment by its own deployers, and an $\evA$ that follows it measures no failure of the case.

Two path preferences read the attacks against deployment, and each one looks back over the history:

- **Attacks after a close.**
  For each participant that closes its report, the preference records whether attacks were first observed after the close.
  Attacks after the close show that deployment was not complete somewhere at the time of the close.
- **Attacks after every deployer deployed.**
  For the case, the preference records whether attacks were first observed after every deployer of the case had deployed.
  The case's own deployers all had the fix, so these attacks are direct evidence of vulnerable systems outside the case.
  This preference can show which large deployers a case should include before publication.

Neither preference is a fault of a participant, and neither is a desideratum.
A participant that closes after its own work is done closes well, and attacks that come later are a fact about deployment outside its control.
The closer cannot finish the deployment of other organizations.

The ledger records only the first observation of attacks.
That observation is the first status that reports attacks, or the CASE_MANAGER's adoption of them when no status reported them earlier.
Attacks in the same ledger entry as the close or the last deployment do not count as after it, because one entry does not order its records.

A deployer of the case is a participant that has joined and holds the Deployer role, or that has a fix-deployed event.
An invited deployer that has not joined is outside the case.
A case with no deployer records "no deployer", because no deployment by its deployers can be complete.
A case in which some deployer has not deployed records "not all deployed", and the preference does not read its attacks.

---

## Path preferences

This theme has two path preferences, described in [Attacks after deployment show a vulnerable system somewhere](#attacks-after-deployment-show-a-vulnerable-system-somewhere).

| Preference | Measure | Scope |
|---|---|---|
| Attacks are not observed after a close | Whether attacks were first observed after the participant's report closure | Each participant that closed its report |
| Attacks are not observed after every deployer deployed | Whether attacks were first observed after every deployer of the case had deployed; "no deployer" or "not all deployed" when no such moment came | The case |

---

## Timing

[Margins and Intervals](margins_and_intervals.md) defines a margin and the other shapes of a timing measure, and says which timing measures are built.
The timing measures of this theme are the times that a fix takes to become ready and to reach the deployers.

| Measure | Definition |
|---|---|
| Time to fix | Awareness of vendor $i$ ($\evV_i$) to its fix readiness ($\evF_i$), per vendor |
| Time to deploy | Fix readiness of the first vendor ($\evF$) to fix deployment by deployer $k$ ($\evD_k$), per deployer |
| Notification spread | Awareness of the first vendor ($\evV$) to awareness of the last vendor ($\evV$) |
| Fix spread | Fix readiness of the first vendor ($\evF$) to fix readiness of the last vendor ($\evF$) |
| Last-fix gap | Fix readiness of the last vendor ($\evF$) to the embargo exit ($\evEx$); negative when the embargo ended before every fix was ready |
| $m(\evF \prec \evP)$ | Lead time between a fix being ready and the vul being public |
| $m(\evD \prec \evP)$ | Lead time between deployment and the vul being public |

Time to deploy starts at the first $\evF$ of any vendor in the case.
The reason is the protocol rule for deployment (CSB-15-004).
A deployer that is not also a vendor can reach $\evD$ after any vendor has a fix ready.
The case does not record which vendor made the fix that a deployer deployed.
Thus the case cannot give a time to deploy for each vendor.

The spreads are MPCVD measures.
The 2021 model has one vendor, so it has no spreads.
[Benchmarking MPCVD](benchmarking_mpcvd.md) combines the outcomes of all vendors into one score, but does not decide how to combine them.
The fix spread and the last-fix gap show the cost of the slowest vendor directly.
The fix spread shows how long the slowest vendor holds the case, and the last-fix gap shows whether the embargo waited for the slowest vendor.

---

## In a two-party case

A two-party case has one reporter and one vendor.

| Measure | In a two-party case |
|---|---|
| $\evF_i \prec \evP$ | Becomes $\evF \prec \evP$ for the one vendor |
| Time to fix, $m(\evF \prec \evP)$ | No change |
| Notification spread, fix spread | Always zero, because the case has one vendor |
| Last-fix gap | The interval from the $\evF$ of the one vendor to $\evEx$ |
| $\evD \prec \evP$, $\evD \prec \evX$, $\evD \prec \evA$, time to deploy, $m(\evD \prec \evP)$ | Not available, unless the vendor also has the Deployer role |
| Attacks after a close | No change |
| Attacks after every deployer deployed | Records "no deployer", unless the vendor also has the Deployer role |

The deployment measures need a participant with a deployment state.
A vendor has a deployment state only when the vendor also has the Deployer role (SDO-03-002).

---

## Planned

- [#6968](https://github.com/CERTCC/Vultron/issues/6968): desiderata that grade a fix above a mitigation above no defense.

---

## Summary

| Kind of measure | In this theme |
|---|---|
| Ordering desiderata | A deployed fix, a ready fix, and every vendor's ready fix, each before the exposure |
| Path preferences | Attacks after a close, and attacks after every deployer of the case deployed |
| Timing | Time to fix, time to deploy, notification spread, fix spread, last-fix gap, and the margins of $\evF \prec \evP$ and $\evD \prec \evP$ |
| Planned | A fix above a mitigation above no defense |

---

## Further reading

- [What Makes a Case Go Well](what_makes_a_case_go_well.md) — the definition of a desideratum, the five themes, and the catalog.
- [Judging a Case Against Chance](judging_against_chance.md) — the chance baseline and weight of each desideratum on this page.
- [Margins and Intervals](margins_and_intervals.md) — the margin of each desideratum, the clocks, and which timing measures are built.
- [Warning Before Harm](warning_before_harm.md) — the theme for the case in which public awareness comes before a fix.
