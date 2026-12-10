---
stakeholder_type: [process-researcher]
level: 400
page_type: explanation
subject: neutral
description: >
  The Defense theme: the desiderata that put a ready or deployed fix, a mitigation or a detection before public awareness, a public exploit, or attacks, and a fix before a lesser defense.
---

# Defense Ready Before Exposure

{% include-markdown "../../includes/not_normative.md" %}

This page describes the Defense theme of the Coordinated Vulnerability Disclosure (CVD) desiderata.
Its desiderata put a defense before an event that exposes the users of the vulnerable software: a fix, ready or deployed, or, where a fix is missing, a mitigation or a detection.
They also prefer a fix to a lesser defense.
The page is for people who study the CVD process, and no part of it is normative.
[What Makes a Case Go Well](what_makes_a_case_go_well.md) defines a desideratum and the five themes, and [What a Case Records](what_a_case_records.md) gives the events and their symbols.

---

## What this theme protects

A fix is the defense that ends a user's exposure.
A fix that is ready lets deployers act, and a fix that is deployed protects them.
A mitigation, such as a workaround or a configuration change, reduces the exposure when no fix is ready.
A detection, such as a signature for an exploit or for the attack behavior, lets defenders see attacks that they cannot yet prevent.
The exposure events are public awareness ($\evP$), a public exploit ($\evX$), and observed attacks ($\evA$).
Each one tells adversaries of the vul, gives them the means to use it, or shows that they already do.
A case in this theme gets the defense in place first.

---

## The defensive events

Five events of this theme are facts that a case reads from its admitted case references, each tagged with a CVE reference tag and a visibility ([ADR-0228](../../adr/0228-mitigations-detections-and-published-fixes-are-case-facts-read-from-tagged-case-references.md)).
[What a Case Records](what_a_case_records.md) tells how the event history derives each one.

| Event | Meaning | Requires |
|---|---|---|
| Mitigation available ($\evM$) | A mitigation is available to the participants, published or not | Nothing |
| Mitigation published ($\evMpub$) | A mitigation is public | $\evM$, at the same entry when none came before |
| Detection available ($\evDt$) | A detection is available to the participants, published or not | Nothing |
| Detection published ($\evDtpub$) | A detection is public | $\evDt$, at the same entry when none came before |
| Fix published ($\evFpub$) | The vul and a fix for it are both public | A fix ready ($\evF$) and public awareness ($\evP$) |

A published mitigation or detection does not make the case public, so it can come before $\evP$.
Each of the five events is optional: a complete case may never hold it, and the case that needs no mitigation is often the best case.
A desideratum reads an event that never occurs as later than every event that does ([How a history meets a desideratum](what_makes_a_case_go_well.md#how-a-history-meets-a-desideratum)).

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

### Fallbacks: a mitigation where a fix is missing

$(\evF \lor \evM) \prec \evP$, $(\evF \lor \evM) \prec \evX$, and $(\evF \lor \evM) \prec \evA$ put a fix or a mitigation before each exposure.
A mitigation held during an embargo protects the participants that apply it, even before it is public.
$(\evFpub \lor \evMpub) \prec \evX$ and $(\evFpub \lor \evMpub) \prec \evA$ put a published fix or a published mitigation before a public exploit and before attacks.
A published defense protects users beyond the case, and it is too late once adversaries hold an exploit or use one.
There is no published fallback before $\evP$: a fix published needs public awareness, so only a published mitigation could come first, and $(\evF \lor \evM) \prec \evP$ already rewards a mitigation in place before $\evP$.

Each fallback counts beside the fix desideratum that it falls back from, never in its place.
A group orders its first member, so a case that has only the mitigation still meets the fallback ([How a history meets a desideratum](what_makes_a_case_go_well.md#how-a-history-meets-a-desideratum)).
A case whose fix comes first earns both $\evF \prec \evP$ and $(\evF \lor \evM) \prec \evP$, a case with only a mitigation first earns the fallback alone, and a case with neither earns neither.
So the measures grade a fix above a mitigation, and a mitigation above no defense.

### A published detection before attacks

$\evDtpub \prec \evA$ puts a published detection before observed attacks.
A detection does not prevent an attack, but defenders who have it can see and answer the attack.
Attacks are the exposure that a detection serves, so the theme has no detection desideratum before $\evP$ or $\evX$.

### Fix first

$\evF \prec \evM$ and $\evF \prec \evDt$ put a fix before a mitigation and before a detection.
$\evFpub \prec \evMpub$ and $\evFpub \prec \evDtpub$ put a published fix before a published mitigation and before a published detection.
A fix that comes first can make a mitigation or a detection unnecessary, and a case that never needs one meets these desiderata.
A case meets them in that way only by luck when the fix is slow, which the chance baseline weighs: by chance, a mitigation usually comes before a fix.

The four are contested, so no vendor's scope holds them yet.
In the chance walk, a case can end before any mitigation or detection comes, and it does so more often the sooner it ends.
A move that ends the case sooner then raises the chance of these four, even a move that leaves no fix to come, such as closing a report that was never accepted.
Case advice would show such a closure as free of harm, so the measures do not score the four until this is settled ([#7281](https://github.com/CERTCC/Vultron/issues/7281)); the direction is set under [Epic #7293](https://github.com/CERTCC/Vultron/issues/7293).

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

## Path preferences

This theme has no path preference.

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
| The defensive desiderata | No change; $\evF$ is the one vendor's fix |
| Time to fix, $m(\evF \prec \evP)$ | No change |
| Notification spread, fix spread | Always zero, because the case has one vendor |
| Last-fix gap | The interval from the $\evF$ of the one vendor to $\evEx$ |
| $\evD \prec \evP$, $\evD \prec \evX$, $\evD \prec \evA$, time to deploy, $m(\evD \prec \evP)$ | Not available, unless the vendor also has the Deployer role |

The deployment measures need a participant with a deployment state.
A vendor has a deployment state only when the vendor also has the Deployer role (SDO-03-002).

---

## Summary

| Kind of measure | In this theme |
|---|---|
| Ordering desiderata | A deployed fix, a ready fix, and every vendor's ready fix, each before the exposure; a fix or a mitigation, and a published fix or a published mitigation, before the exposure; a published detection before attacks; and a fix, or a published fix, before a mitigation or a detection |
| Path preferences | None |
| Timing | Time to fix, time to deploy, notification spread, fix spread, last-fix gap, and the margins of $\evF \prec \evP$ and $\evD \prec \evP$ |

---

## Further reading

- [What Makes a Case Go Well](what_makes_a_case_go_well.md) — the definition of a desideratum, the five themes, and the catalog.
- [Judging a Case Against Chance](judging_against_chance.md) — the chance baseline and weight of each desideratum on this page.
- [Margins and Intervals](margins_and_intervals.md) — the margin of each desideratum, the clocks, and which timing measures are built.
- [Warning Before Harm](warning_before_harm.md) — the theme for the case in which public awareness comes before a fix.
