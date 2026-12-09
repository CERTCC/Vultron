---
description: >
  The EU Cyber Resilience Act (CRA) as a profile over Vultron's desiderata
  and timing measures: each entry's scope, strength, time limit, clock and
  verdict, and the CRA duties a case cannot show.
stakeholder_type: [cvd-practitioner, process-researcher]
level: 400
page_type: reference
subject: neutral
---

# CRA Profile

{% include-markdown "../../includes/not_normative.md" %}

This page states the EU Cyber Resilience Act (CRA) as a profile over Vultron's desiderata and timing measures.
It is for readers who want to read a Vultron case against the CRA: which of its events a CRA duty orders or limits, and what the case shows about each duty.
Each entry names a desideratum or a measure in words, and it gives its scope, its strength, its time limit, the clock it reads and its verdict.
[What Makes a Case Go Well](../../topics/measuring_cvd/what_makes_a_case_go_well.md) explains desiderata, and [Margins and Intervals](../../topics/measuring_cvd/margins_and_intervals.md) explains timing measures and clocks.

{% include-markdown "./_cra_sources.md" %}

!!! warning "A verdict is not a finding of compliance"

    A verdict means that the evidence in a case is consistent with a CRA duty, or is not.
    It does not mean that a manufacturer is compliant.
    A case records only what its participants report, and many CRA duties are met outside any case.

---

## What a profile is

A **profile** is a list of entries over the desiderata and measures of a case, each with its own source.
The CRA is the first profile.
A Coordinated Vulnerability Disclosure (CVD) program's own disclosure policy, or another regulation, could be another one.
Issue [#7248](https://github.com/CERTCC/Vultron/issues/7248){:target="_blank"} builds profiles in code, and issue [#6967](https://github.com/CERTCC/Vultron/issues/6967){:target="_blank"} builds the check of an interval against a limit.
Until they land, the entries on this page are written by hand.
Once #7248 lands, they come from the fragment that it generates.

Each entry has six parts:

| Part | Meaning |
|---|---|
| Entry | The desideratum or the measure, in words. |
| Scope | The interval or ordering it reads, the role it applies to, and the conditions under which it applies. |
| Strength | A **duty**, from an article or an annex of the CRA, or an **expectation**, from a recital. |
| Limit | The time limit on the interval, or none. When the CRA sets no number, a CVD program sets its own limit as a Service Level Expectation (SLE). |
| Clock | The time the entry reads: the claimed time that a participant puts on its own report, or the commit stamp of the CASE_MANAGER ([Which clock to use](../../topics/measuring_cvd/margins_and_intervals.md#which-clock-to-use)). |
| Verdict | When the entry is met, missed, or does not apply. An entry whose end event has not happened, and whose limit has not passed, is open. |

An entry that needs an event the case does not record says so, and it links to the proposal that would record it.

---

## Reporting duties

These entries apply to a [Vendor](../glossary.md#cvd-roles-and-participants) that is a CRA manufacturer, for an actively exploited vulnerability in its product.
They start at the vendor's awareness of [Attacks Observed (A)](../../topics/process_models/cs/cs_model.md#the-attacks-observed-substate-a-a).
The case reads that awareness from the claimed time on the vendor's own report of A, because the CRA clock runs from the vendor's awareness (CRA Art. 14(2); *(guidance)* Guidance ¶213–214), not from when the CASE_MANAGER learned of it.
None of the reports has a case event yet, so none of these entries can be judged ([proposal 3](proposals.md#3-a-case-records-the-reports-a-vendor-sends-to-authorities)).

| Entry | Scope | Strength | Limit | Clock | Verdict |
|---|---|---|---|---|---|
| The vendor sends an early warning soon after it learns that attackers exploit the vulnerability | From the vendor's awareness of attacks to its early warning. Applies when the vendor reports attacks on its product and became aware on or after 11 September 2026 (CRA Art. 71(2); *(guidance)* Guidance ¶217). | Duty, CRA Art. 14(2)(a) | 24 hours | Claimed times of the vendor | Not judged: the early warning is not a case event ([proposal 3](proposals.md#3-a-case-records-the-reports-a-vendor-sends-to-authorities)). Once recorded, met when the warning is within the limit, missed when it is later or absent at the limit, and does not apply when the vendor reported no attacks or is not a CRA manufacturer. |
| The vendor sends a notification soon after it learns that attackers exploit the vulnerability | From the vendor's awareness of attacks to its notification. Same conditions. | Duty, CRA Art. 14(2)(b) | 72 hours | Claimed times of the vendor | Not judged, as above ([proposal 3](proposals.md#3-a-case-records-the-reports-a-vendor-sends-to-authorities)). |
| The vendor sends a final report soon after a fix or a mitigation is available | From the first of the vendor's [Fix Readiness (F)](../../topics/process_models/cs/cs_model.md#the-fix-readiness-substate-f-f) and mitigation available, to its final report. The start is never earlier than the vendor's awareness of attacks. Same conditions. | Duty, CRA Art. 14(2)(c) | 14 days | Claimed times of the vendor, and the commit stamp for mitigation available | Not judged, as above ([proposal 3](proposals.md#3-a-case-records-the-reports-a-vendor-sends-to-authorities)). Mitigation available is a planned case fact ([ADR-0228](../../adr/0228-mitigations-detections-and-published-fixes-are-case-facts-read-from-tagged-case-references.md)). |

The final report raises a question of reading.
A fix can be ready more than 14 days before the vendor learns of attacks.
A literal reading then puts the deadline before the vendor's duty to report existed.
No source read for this crosswalk addresses the case.
This profile starts the 14 days at the later of the fix and the vendor's awareness of attacks, so the final report is due 14 days after the vendor becomes aware.
A CVD program that reads the text otherwise can set another start.

---

## Handling duties

These entries apply to a Vendor that is a CRA manufacturer, for a product in its support period.
Annex I Part II applies to a product placed on the market from 11 December 2027, or to an earlier product that is substantially modified (CRA Art. 69(2)).
The case records neither the support period nor the date of placing on the market, so it cannot tell when an entry does not apply for these reasons ([proposal 4](proposals.md#4-a-participant-record-holds-the-facts-a-cra-duty-turns-on)).

| Entry | Scope | Strength | Limit | Clock | Verdict |
|---|---|---|---|---|---|
| The vendor makes a fix ready without delay | The time to fix: from the vendor's [Vendor Awareness (V)](../../topics/process_models/cs/cs_model.md#the-vendor-awareness-substate-v-v) to its Fix Readiness ([Defense timing](../../topics/measuring_cvd/defense_before_exposure.md#timing)). Applies when the vendor's report reaches Valid. | Duty, Annex I Part II(2) | None in the CRA. The CVD program sets one. | Claimed times of the vendor, because both ends are its own | Met when the fix is ready within the program's limit. Missed when it is ready later, or not ready at the limit. Does not apply when the report is Invalid, or outside the support period ([proposal 4](proposals.md#4-a-participant-record-holds-the-facts-a-cra-duty-turns-on)). |
| The vendor makes its fix ready only after it accepts the report | The ordering: the vendor accepts the report before its fix is ready ([Handling and Completion](../../topics/measuring_cvd/handling_and_completion.md#acceptance-before-a-fix)). | Duty, CRA Art. 13(8): procedures to process and fix reported vulnerabilities | None | Ledger order | Met in every conforming case, because the protocol allows a fix only after the vendor accepted, deferred or closed its report (CSB-18-001). A miss shows a defect in an implementation. |
| The vendor publishes information about the fixed vulnerability once its update is available | From the vendor's Fix Readiness to the publication of the fix: fix published, a planned case fact ([ADR-0228](../../adr/0228-mitigations-detections-and-published-fixes-are-case-facts-read-from-tagged-case-references.md)), and until it is built, [Public Awareness (P)](../../topics/process_models/cs/cs_model.md#the-public-awareness-substate-p-p). | Duty, Annex I Part II(4) | None in the CRA. The CVD program sets an upper limit. | Commit stamps, because the two ends come from different senders | Met when the publication comes within the program's limit. Missed when it does not. The CRA allows a delay until users could apply the patch in duly justified cases, and the case does not record whether a delay is justified. |
| The vendor disseminates its update without delay | The time to deploy: from the vendor's Fix Readiness to the first [Fix Deployed (D)](../../topics/process_models/cs/cs_model.md#the-fix-deployed-substate-d-d) of a deployer. Applies when a [Deployer](../glossary.md#cvd-roles-and-participants) takes part in the case. | Duty, Annex I Part II(8) | None in the CRA. The CVD program sets one. | Commit stamps | Met when the first deployment is within the program's limit. Missed when it is later, or absent at the limit. Does not apply when no deployer takes part, because the case records D only for a participant. |

Vultron's desiderata reward any time between a fix and public awareness: the longer the warning, the better.
The publication entry adds what the desiderata do not hold, an upper limit.
A publication long after the fix meets the desideratum "a fix is ready before the public learns of the vulnerability", and it can miss the publication entry.

---

## Coordination duties

| Entry | Scope | Strength | Limit | Clock | Verdict |
|---|---|---|---|---|---|
| A coordinating CSIRT tells the vendor of a report it received | From the Coordinator's receipt of the report to the vendor's Vendor Awareness. Applies when the Coordinator is a CSIRT designated as coordinator, and the report is of an actively exploited vulnerability. | Duty, CRA Art. 15(4) | None in the CRA: "without undue delay". The CVD program sets one. | Commit stamps, because the two ends come from different participants | Met when the vendor is aware within the program's limit. Missed when it is later. The case does not record whether a Coordinator is a designated CSIRT ([proposal 4](proposals.md#4-a-participant-record-holds-the-facts-a-cra-duty-turns-on)). |

---

## Expectations about disclosure

CRA recital 76 expects a CVD policy to let the manufacturer "diagnose and remedy" a vulnerability "before detailed vulnerability information is disclosed to third parties or to the public".
That is what an embargo does.
The CRA does not require an embargo, so the entries below are expectations, not duties.
Each one reads a desideratum of the case in ledger order, with no time limit.
They apply to a Vendor that is a CRA manufacturer.

| Entry | Scope | Strength | Limit | Clock | Verdict |
|---|---|---|---|---|---|
| The vendor knows of the vulnerability before the public does | The desideratum of the Awareness theme ([Awareness Before Exposure](../../topics/measuring_cvd/awareness_before_exposure.md)). The vendor's CVD policy and contact address make it possible (Annex I Part II(5), (6)). | Expectation, CRA recital 76 | None | Ledger order | Met when Vendor Awareness comes before Public Awareness. Missed when the public learns first. |
| A fix is ready before the public learns of the vulnerability | The desideratum of the Defense theme for this vendor ([Defense Ready Before Exposure](../../topics/measuring_cvd/defense_before_exposure.md)). | Expectation, CRA recital 76 | None | Ledger order | Met when the vendor's fix is ready before Public Awareness. Missed when the public learns first. Public Awareness is one event for the case, so a publication by another party can miss it with no CRA duty broken by the vendor. |
| A fix is deployed before the public learns of the vulnerability | The desideratum of the Defense theme. Annex I Part II(4) allows publication to wait until users could apply the patch. | Expectation, Annex I Part II(4) | None | Ledger order | Met when a deployment comes before Public Awareness. Missed when the public learns first. |
| An embargo starts before the public learns of the vulnerability | The desideratum of the Embargo theme ([An embargo before public awareness](../../topics/measuring_cvd/embargo_desiderata.md#an-embargo-before-public-awareness)). | Expectation, CRA recital 76 | None | Ledger order | Met when an embargo starts before Public Awareness. Missed when it does not. |
| The embargo ends on its own terms before the public learns of the vulnerability | The desideratum of the Embargo theme ([An embargo that ends on its own terms](../../topics/measuring_cvd/embargo_desiderata.md#an-embargo-that-ends-on-its-own-terms)). | Expectation, CRA recital 76 | None | Ledger order | Met when the embargo ends on its own terms first. Missed when the public learns while the embargo is in force. Does not apply when the case had no embargo. |
| Every vendor's fix is ready before the embargo ends on its own terms | The desideratum of the Embargo theme ([Every vendor's fix before the embargo ends on its own terms](../../topics/measuring_cvd/embargo_desiderata.md#every-vendors-fix-before-the-embargo-ends-on-its-own-terms)). | Expectation, CRA recital 76 | None | Ledger order | Met for each vendor whose fix is ready first. Missed for each vendor whose fix is not. Does not apply when the embargo ended early. |

---

## What the profile does not hold

Some CRA duties need events that no case records, and no proposal would record them in a case:

- A severe incident, and the reports about it (CRA Art. 14(3)–(5)).
- A report upstream to the maker of an integrated component (CRA Art. 13(6)), because the case does not record which vendor's product integrates another's.
- A warning to the impacted users only (CRA Art. 14(8)), because Public Awareness is one event for the case.
- An importer's or distributor's report to the manufacturer (CRA Art. 19(5), 20(4)), because its own awareness is not a case event.

Some measures of the case have no CRA counterpart:

- Every ordering against observed attacks, such as "a fix is ready before attacks start". By the time a vendor must report, attacks have happened, so these orderings are already decided.
- Every ordering against a public exploit. A public exploit with no attacks starts no CRA duty, because reporting turns on "reliable evidence that a malicious actor has exploited it" (CRA Art. 3(42)).
- The embargo measures: Invites answered before their deadline, few revisions, terms marks, decision latency, and the 24-hour allowance after which an embargo outlives a threat signal ([Embargo path preferences](../../topics/measuring_cvd/embargo_desiderata.md#path-preferences)).
  A report to an authority does not change the embargo ([proposal 1](proposals.md#1-a-report-the-law-requires-leaves-the-embargo-unchanged)).
- Case duration, and the time a case stays open after disclosure. CRA duties outlive the case.

---

## The profile beside other measures

A profile verdict and a [chance baseline](../../topics/measuring_cvd/judging_against_chance.md) answer different questions.
A chance baseline asks how much skill a case shows.
A profile asks whether the evidence is consistent with a duty.
A case can meet every CRA duty and show little skill, and a case can show much skill and miss a deadline.

A profile also sits beside [case advice](../../topics/other_uses/action_rules.md), not inside it.
An action rule names a possibility for a participant: an action it may take from a position in the case.
A CRA duty names an obligation.
Issue [#7248](https://github.com/CERTCC/Vultron/issues/7248){:target="_blank"} builds the profile as its own set of entries, so the duties do not become advice.

---

## Further reading

- [What Makes a Case Go Well](../../topics/measuring_cvd/what_makes_a_case_go_well.md) — the desiderata and the kinds of measure.
- [Margins and Intervals](../../topics/measuring_cvd/margins_and_intervals.md) — timing measures, clocks and service-level expectations.
- [Proposals](proposals.md) — the case events that would let more entries be judged.
- [How Vultron Addresses Each Provision](provisions.md) — each CVD-related provision, and what a participant does about it.
