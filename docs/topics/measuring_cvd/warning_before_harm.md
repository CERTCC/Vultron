---
stakeholder_type: [process-researcher]
level: 400
page_type: explanation
subject: neutral
description: >
  The Warning theme: the desiderata that put public awareness before a public exploit and attacks, and a public exploit before attacks.
---

# Warning Before Harm

{% include-markdown "../../includes/not_normative.md" %}

This page describes the Warning theme of the Coordinated Vulnerability Disclosure (CVD) desiderata.
Its desiderata put a warning to defenders before the harm that adversaries can do with the vul.
The page is for people who study the CVD process, and no part of it is normative.
[What Makes a Case Go Well](what_makes_a_case_go_well.md) defines a desideratum and the five themes, and [What a Case Records](what_a_case_records.md) gives the events and their symbols.

---

## What this theme protects

Public awareness ($\evP$) exposes the vul, but it also warns defenders.
A public exploit ($\evX$) arms every adversary, and observed attacks ($\evA$) show the harm under way.
The theme protects the defenders' chance to act on a warning before the harm.
Its desiderata order the exposure events alone, so they can hold whether or not a fix is ready.

---

## The desiderata

{% include-markdown "./_desiderata_warning.md" %}

---

## Why each one is here

$\evP \prec \evX$ puts public awareness before a public exploit.
It is better for the public to learn of a vul through a CVD process than through an exploit that any adversary can use.

$\evP \prec \evA$ puts public awareness before observed attacks.
Public awareness through CVD is better than public awareness that comes from the analysis of an attack.

$\evX \prec \evA$ puts a public exploit before observed attacks.
It does not say whether exploits should be published.
It says that a history in which an exploit is public before attacks gives attackers fewer advantages than one in which it is public after.

[What Does *Success* Mean in CVD?](../background/cvd_success.md) explains each of these desiderata in plain words.

---

## Path preferences

This theme has no path preference.

---

## Timing

[Margins and Intervals](margins_and_intervals.md) defines a margin and the other shapes of a timing measure, and says which timing measures are built.
The timing measures of this theme are the time between the warning and the harm, and the time that users stay exposed.

| Measure | Definition |
|---|---|
| $m(\evP \prec \evX)$ | Time between the vul being public and an exploit being public |
| $m(\evX \prec \evA)$ | Time between a public exploit and observed attacks |
| Public exposure | Time during which $\evP$ holds and fix deployment ($\evD$) does not, per deployer |
| Exploit exposure | Time during which $\evX$ holds and $\evD$ does not, per deployer |
| Unfixed exposure | Time during which $\evP$ holds and fix readiness ($\evF$) does not, per vendor |

Some states are bad to be in.
For these states, the time spent in the state matters more than the order of entry.
The three exposure measures are dwell times in those states.
They measure how long a warning stayed without a defense, which is the case that this theme protects against.

[Open Questions](open_questions.md#what-timing-should-a-case-meet) proposes a test of the vulnerability management of a deployer.
The test compares two intervals that start at $\evF$.
The interval to $\evD$ should be shorter than the interval to $\evA$.
Exploit exposure measures a related race as a duration: the time during which an exploit is public and the deployer has not deployed the fix.

---

## In a two-party case

A two-party case has one reporter and one vendor.

| Measure | In a two-party case |
|---|---|
| The desiderata, $m(\evP \prec \evX)$, $m(\evX \prec \evA)$, unfixed exposure | No change |
| Public exposure, exploit exposure | Not available, unless the vendor also has the Deployer role |

The exposure measures of a deployer need a participant with a deployment state.
A vendor has a deployment state only when the vendor also has the Deployer role (SDO-03-002).

---

## Planned

No Epic plans a goal for this theme yet.

---

## Summary

| Kind of measure | In this theme |
|---|---|
| Ordering desiderata | Public awareness before a public exploit and before attacks, and a public exploit before attacks |
| Path preferences | None |
| Timing | The margins of $\evP \prec \evX$ and $\evX \prec \evA$, and public, exploit and unfixed exposure |
| Planned | None |

---

## Further reading

- [What Makes a Case Go Well](what_makes_a_case_go_well.md) — the definition of a desideratum, the five themes, and the catalog.
- [Judging a Case Against Chance](judging_against_chance.md) — the chance baseline and weight of each desideratum on this page.
- [Margins and Intervals](margins_and_intervals.md) — the margin of each desideratum, the clocks, and which timing measures are built.
- [Defense Ready Before Exposure](defense_before_exposure.md) — the theme for a fix that comes before the exposure.
