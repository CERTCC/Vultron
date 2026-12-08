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

## Further reading

- [What Makes a Case Go Well](what_makes_a_case_go_well.md) — the definition of a desideratum, the five themes, and the catalog.
- [Judging a Case Against Chance](judging_against_chance.md) — the chance baseline and weight of each desideratum on this page.
- [Defense Ready Before Exposure](defense_before_exposure.md) — the theme for a fix that comes before the exposure.
