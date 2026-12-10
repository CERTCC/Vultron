---
description: >
  The EU Cyber Resilience Act (CRA) as a profile over Vultron's desiderata
  and timing measures: each entry's scope, legal force, time limit, clock and
  verdict, and the CRA obligations a case cannot show.
stakeholder_type: [cvd-practitioner, process-researcher]
level: 400
page_type: reference
subject: neutral
---

# EU CRA Profile

{% include-markdown "../../includes/not_normative.md" %}

This page states the European Union (EU) Cyber Resilience Act (CRA) as a benchmark profile over Vultron's desiderata and timing measures.
It is for readers who want to read a Vultron case against the CRA: which of its events a CRA obligation orders or limits, and what the case shows about each obligation.
Each entry names a desideratum or a measure in words, and it gives its scope, the legal force of the text it rests on, its time limit, the clock it reads and its verdict.
[What Makes a Case Go Well](../../topics/measuring_cvd/what_makes_a_case_go_well.md) explains desiderata, and [Margins and Intervals](../../topics/measuring_cvd/margins_and_intervals.md) explains timing measures and clocks.

{% include-markdown "./_cra_sources.md" %}

!!! warning "A verdict is not a finding of compliance"

    A verdict means that the evidence in a case is consistent with a CRA obligation, or is not.
    It does not mean that a manufacturer is compliant.
    A case records only what its participants report, and many CRA obligations are met outside any case.

---

## What a benchmark profile is

A **benchmark profile** is a list of entries over the desiderata and measures of a case, all from one source.
The EU CRA Profile is the first benchmark profile.
A Coordinated Vulnerability Disclosure (CVD) program's own disclosure policy, or another regulation, could be another one.
Issue [#7248](https://github.com/CERTCC/Vultron/issues/7248){:target="_blank"} builds profiles in code, and the EU CRA Profile as their first instance.
Until it lands, the entries on this page are written by hand.
Once it lands, they come from the fragment that it generates.

Each entry has six parts:

| Part | Meaning |
|---|---|
| Entry | The desideratum or the measure, in words. |
| Scope | The interval or ordering it reads, the role it applies to, and the conditions under which it applies. |
| Legal force | The legal force of the text the entry rests on: a **binding provision** (an article or an annex of the CRA or of Delegated Regulation 2026/881), a **recital** (it explains the provisions and binds no one), or **Commission guidance** (the Commission's reading, which does not bind). When the link between that text and the Vultron measure is this crosswalk's own reading, the entry says so. |
| Limit | The time limit on the interval, or none for an ordering. |
| Clock | The time the entry reads: the claimed time that a participant puts on its own report, the commit stamp of the [CASE_MANAGER](../glossary.md#cvd-roles-and-participants), or the order of the case ledger ([Which clock to use](../../topics/measuring_cvd/margins_and_intervals.md#which-clock-to-use)). |
| Verdict | **Met**, **missed**, **open** (not decided yet), **does not apply** (the entry's start never happened), or **unknown** (the case cannot say, for example because a time is missing). An entry that needs an event the case does not record gives **no verdict**. |

An entry with no verdict names the event it needs, and it links to the proposal that would record it.

---

## Reporting obligations

These entries apply to a [Vendor](../glossary.md#cvd-roles-and-participants) that is a CRA manufacturer, for an actively exploited vulnerability in its product.
They start at the vendor's awareness of [Attacks Observed (A)](../../topics/process_models/cs/cs_model.md#the-attacks-observed-substate-a-a).
The CRA clock runs from the vendor's awareness (CRA Art. 14(2); *(guidance)* Guidance ¶213–214), not from the first report of attacks by any participant.
The case ledger holds the vendor's own report of A with the time it claims, but the case event history records attacks once for the whole case, so no event marks the vendor's own awareness.
No case records the reports themselves either, so none of these entries gives a verdict ([proposal 3](proposals.md#3-a-case-records-the-reports-a-vendor-sends-to-authorities)).

| Entry | Scope | Legal force | Limit | Clock | Verdict |
|---|---|---|---|---|---|
| The vendor sends an early warning soon after it learns that attackers exploit the vulnerability | From the vendor's awareness of attacks to its early warning to the coordinating Computer Security Incident Response Team (CSIRT) and ENISA. Applies when the vendor reports attacks on its product and became aware on or after 11 September 2026 (CRA Art. 71(2); *(guidance)* Guidance ¶217). | Binding provision, CRA Art. 14(2)(a). When the vendor becomes aware: Commission guidance ¶213–214 | 24 hours | Claimed times of the vendor | No verdict: the early warning is not a case event ([proposal 3](proposals.md#3-a-case-records-the-reports-a-vendor-sends-to-authorities)). |
| The vendor sends a notification soon after it learns that attackers exploit the vulnerability | From the vendor's awareness of attacks to its notification. Same conditions. | Binding provision, CRA Art. 14(2)(b). When the vendor becomes aware: Commission guidance ¶213–214 | 72 hours | Claimed times of the vendor | No verdict: the notification is not a case event ([proposal 3](proposals.md#3-a-case-records-the-reports-a-vendor-sends-to-authorities)). |
| The vendor sends a final report soon after a fix or a mitigation is available | From the first of the vendor's [Fix Readiness (F)](../../topics/process_models/cs/cs_model.md#the-fix-readiness-substate-f-f) and mitigation available to its final report. The start is never earlier than the vendor's awareness of attacks. Same conditions. | Binding provision, CRA Art. 14(2)(c). The start when the fix came before the vendor's awareness is this crosswalk's reading (below) | 14 days | Claimed times of the vendor | No verdict: the final report is not a case event ([proposal 3](proposals.md#3-a-case-records-the-reports-a-vendor-sends-to-authorities)). Mitigation available is a case fact ([ADR-0228](../../adr/0228-mitigations-detections-and-published-fixes-are-case-facts-read-from-tagged-case-references.md), CEH-04-029). |
| The vendor informs the impacted users of the vulnerability and of the mitigations they can apply | No ordering or limit over case events states it. Applies once the case records attacks. | Binding provision, CRA Art. 14(8). Commission guidance ¶220–221: informing users need not mean public disclosure | None | — | No verdict: a warning to some users only is not a case event, because the case records [Public Awareness (P)](../../topics/process_models/cs/cs_model.md#the-public-awareness-substate-p-p) once for every user. No proposal records it, because the vendor informs its users outside any case. |

The final report raises a question of reading.
A fix can be ready more than 14 days before the vendor learns of attacks.
A literal reading then puts the deadline before the vendor's obligation to report existed.
No source read for this crosswalk addresses the case.
This profile starts the 14 days at the later of the fix and the vendor's awareness of attacks, so the final report is due 14 days after the vendor becomes aware.
Any earlier start would set a deadline that a vendor who learned of the attacks more than 14 days after the fix could never meet.

---

## Publication after a fix

Annex I Part II(4) has the manufacturer "share and publicly disclose information about fixed vulnerabilities" once a security update is available.
That asks for the vendor's own publication, with a description, the affected product, the impact, the severity and remediation help.
[Public Awareness (P)](../../topics/process_models/cs/cs_model.md#the-public-awareness-substate-p-p) does not show it, because the public can learn from any source.
The order of the fix and Public Awareness does not matter either: a leak before the fix breaks no obligation of the vendor.

| Entry | Scope | Legal force | Limit | Clock | Verdict |
|---|---|---|---|---|---|
| A vendor whose fix is ready publishes information about the fixed vulnerability | For each vendor with Fix Readiness in the history, "fix published" ([ADR-0228](../../adr/0228-mitigations-detections-and-published-fixes-are-case-facts-read-from-tagged-case-references.md), CEH-04-031) is in the history by the case's close. The order of the fix and Public Awareness does not matter. | Binding provision, Annex I Part II(4). Reading it as "fix published" is this crosswalk's reading | None | Ledger order | Met when the publication is on the record by close. Missed when the case closes with the fix ready and no publication. Open while the case runs. Unknown for a vendor in a case with several vendors, because the fact names no vendor (below). A publication after close is outside the record. |

This entry is judged differently from an ordering.
An ordering whose second event never happened counts as met at close, because nothing came out of order.
Here, a publication missing at close counts as missed.
The CRA allows a delay in duly justified cases until users could apply the patch, and the case does not record the justification.

"Fix published" is a fact about the whole case: it occurs once, at the later of the first public case reference tagged `patch` and Public Awareness.
In a case with one vendor, it judges this entry.
In a case with several vendors, the first vendor's advisory makes it true for all of them, and a later vendor's advisory adds no event.
Until the fact names the vendor that offered the reference ([#6909](https://github.com/CERTCC/Vultron/issues/6909){:target="_blank"}), the entry cannot tell one vendor's publication from another's.

Vultron's desiderata reward any time between a fix and public awareness: the longer the warning, the better.
A CVD program that wants a time limit on publication after the fix states it in a profile of its own.

---

## Orderings

These entries read an ordering desideratum of the case, in ledger order, with no time limit.
They apply to a Vendor that is a CRA manufacturer.

CRA recital 76 expects a CVD policy to let the manufacturer "diagnose and remedy" a vulnerability "before detailed vulnerability information is disclosed to third parties or to the public".
That is what an embargo does.
The CRA does not require an embargo, and a recital binds no one, so a miss on an entry that rests on recital 76 breaks no CRA obligation.

| Entry | Scope | Legal force | Limit | Clock | Verdict |
|---|---|---|---|---|---|
| The vendor accepts the report before its fix is ready | The desideratum "acceptance before a fix" for this vendor ([Handling and Completion](../../topics/measuring_cvd/handling_and_completion.md#acceptance-before-a-fix)). | Binding provision, CRA Art. 13(8): procedures to process and fix reported vulnerabilities. That the procedures accept a report before fixing it is this crosswalk's reading | None | Ledger order | Met when the vendor accepts the report before its fix is ready. Missed when it deferred or closed the report first, which the protocol allows (CSB-18-001). |
| The vendor's fix is ready before the public learns of the vulnerability | The desideratum of the Defense theme for this vendor ([Defense Ready Before Exposure](../../topics/measuring_cvd/defense_before_exposure.md)). | Recital, CRA recital 76. This crosswalk's reading, below | None | Ledger order | Met when the vendor's fix is ready before Public Awareness. Missed when the public learns first. The case records Public Awareness once, so a disclosure by any party misses it. |
| The vendor learns of the vulnerability before the public does | The desideratum of the Awareness theme for this vendor ([Awareness Before Exposure](../../topics/measuring_cvd/awareness_before_exposure.md)). | Recital, CRA recital 76. This crosswalk's reading | None | Ledger order | Met when the vendor's Vendor Awareness comes before Public Awareness. Missed when the public learns first. |
| The fix is deployed before the public learns of the vulnerability | The desideratum of the Defense theme ([Defense Ready Before Exposure](../../topics/measuring_cvd/defense_before_exposure.md)). Annex I Part II(4) allows publication to wait until users could apply the patch. | Recital, CRA recital 76. This crosswalk's reading | None | Ledger order | Met when a deployment comes before Public Awareness. Missed when the public learns first. |
| An embargo starts before the public learns of the vulnerability | The desideratum of the Embargo theme ([An embargo before public awareness](../../topics/measuring_cvd/embargo_desiderata.md#an-embargo-before-public-awareness)). | Recital, CRA recital 76 | None | Ledger order | Met when an embargo starts before Public Awareness. Missed when the public learns first. |
| An embargo ends on its own terms before the public learns of the vulnerability | The desideratum of the Embargo theme ([An embargo that ends on its own terms](../../topics/measuring_cvd/embargo_desiderata.md#an-embargo-that-ends-on-its-own-terms)). An end on its own terms is an end at the end time, or an early end because fixes are ready or deployed. | Recital, CRA recital 76 | None | Ledger order | Met when the embargo ends on its own terms before Public Awareness. Missed when a threat signal ends it, or when it ends early for another reason. |
| The vendor's fix is ready before an embargo ends on its own terms | The desideratum of the Embargo theme ([Every vendor's fix before the embargo ends on its own terms](../../topics/measuring_cvd/embargo_desiderata.md#every-vendors-fix-before-the-embargo-ends-on-its-own-terms)). Applies once the case records an end on its own terms. | Recital, CRA recital 76 | None | Ledger order | Met when the vendor's fix is ready first. Missed when it is not, so an early end at a quorum of vendors misses once for each vendor without a fix. |

The entry "the vendor's fix is ready before the public learns" rests on this crosswalk's reading.
Annex I Part II(4), a binding provision, asks for the vendor's publication once its update exists ([above](#publication-after-a-fix)), not for the fix before public awareness.
Recital 76 states the ordering, so the entry cites the recital.

---

## Obligations with no number

Several CRA obligations limit an interval that a case records, but they state the limit only as "without delay" or "without undue delay".
The EU CRA Profile does not invent numbers, so it has no entry for them.
A CVD program that sets its own number can state it in a profile of its own.

| Obligation | Measure that a program's limit would read | Clock |
|---|---|---|
| Fix vulnerabilities without delay (Annex I Part II(2)) | The time to fix: from the vendor's [Vendor Awareness (V)](../../topics/process_models/cs/cs_model.md#the-vendor-awareness-substate-v-v) to its Fix Readiness ([Defense timing](../../topics/measuring_cvd/defense_before_exposure.md#timing)). | Claimed times of the vendor, because both ends are its own |
| Disseminate updates without delay (Annex I Part II(8)) | The time to deploy: from the first Fix Readiness of any vendor to the [Fix Deployed (D)](../../topics/process_models/cs/cs_model.md#the-fix-deployed-substate-d-d) of each deployer that is a participant. The case does not record which vendor's fix a deployer deployed. | Commit stamps |
| A CSIRT informs the manufacturer of a third-party report without undue delay (CRA Art. 15(4)) | From the Coordinator's receipt of the report to the vendor's Vendor Awareness. When the Coordinator is the [Case Owner](../glossary.md#cvd-roles-and-participants), its receipt is stamped at case creation ([What a Case Records](../../topics/measuring_cvd/what_a_case_records.md#statuses-seated-at-case-creation)). The case does not record whether a Coordinator is a CSIRT designated as coordinator ([proposal 4](proposals.md#4-a-participant-record-holds-the-facts-a-cra-obligation-turns-on)). | Commit stamps, because the two ends come from different participants The EU CRA Profile reads one participant's events, and this interval runs between two participants', so it has no entry even with a limit set. |

---

## Conditions the case does not record

Several CRA obligations apply only under conditions that no case records:

- the vendor is a CRA manufacturer, or an open-source software steward involved in development (CRA Art. 24(3));
- for Annex I Part II, the product was placed on the market from 11 December 2027, or was substantially modified since (CRA Art. 69(2));
- for Annex I Part II, the product is in its support period (CRA Art. 13(8)).

Each entry applies to every vendor until the case can record these facts ([proposal 4](proposals.md#4-a-participant-record-holds-the-facts-a-cra-obligation-turns-on)).
A reader who knows that a condition does not hold sets the entry aside by hand.

---

## What the profile does not hold

Some CRA obligations need events that no case records, and no proposal would record them in a case:

- A severe incident, and the reports about it (CRA Art. 14(3)–(5)).
- A report upstream to the maker of an integrated component (CRA Art. 13(6)), because the case does not record which vendor's product integrates another's.
- An importer's or distributor's report to the manufacturer (CRA Art. 19(5), 20(4)), because its own awareness is not a case event.

Some measures of the case have no CRA counterpart:

- Every ordering against observed attacks, such as "a fix is ready before attacks start". By the time a vendor must report, attacks have happened, so these orderings are already decided.
- Every ordering against a public exploit. A public exploit with no attacks starts no CRA obligation, because reporting turns on "reliable evidence that a malicious actor has exploited it" (CRA Art. 3(42)).
- The embargo measures: Invites answered before their deadline, few revisions, terms marks, decision latency, and the 24-hour allowance after which an embargo outlives a threat signal ([Embargo path preferences](../../topics/measuring_cvd/embargo_desiderata.md#path-preferences)).
  A report to an authority does not change the embargo ([proposal 1](proposals.md#1-a-report-the-law-requires-leaves-the-embargo-unchanged)).
- Case duration, and the time a case stays open after disclosure. CRA obligations outlive the case.

---

## The profile beside other measures

A profile verdict and a [chance baseline](../../topics/measuring_cvd/judging_against_chance.md) answer different questions.
A chance baseline asks how much skill a case shows.
A profile asks whether the evidence is consistent with an obligation.
A case can meet every CRA obligation and show little skill, and a case can show much skill and miss a deadline.

A profile also sits beside [case advice](../../topics/other_uses/action_rules.md), not inside it.
An action rule names a possibility for a participant: an action it may take from a position in the case.
A CRA obligation names an obligation.
Issue [#7248](https://github.com/CERTCC/Vultron/issues/7248){:target="_blank"} builds the profile as its own set of entries, so the obligations do not become advice.

---

## Further reading

- [What Makes a Case Go Well](../../topics/measuring_cvd/what_makes_a_case_go_well.md) — the desiderata and the kinds of measure.
- [Margins and Intervals](../../topics/measuring_cvd/margins_and_intervals.md) — timing measures, clocks and service-level expectations.
- [Proposals](proposals.md) — the case events and facts that would let more entries be judged.
- [How Vultron Addresses Each Provision](provisions.md) — each CVD-related provision, and what a participant does about it.
