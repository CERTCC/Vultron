---
description: >
  How the EU Cyber Resilience Act (CRA) relates to a Vultron case, which
  obligations a case meets, holds evidence for, or leaves outside, and a summary
  of each area where the two meet.
stakeholder_type: [cvd-practitioner, process-researcher]
level: 300
page_type: explanation
subject: neutral
---

# EU Cyber Resilience Act and Vultron

{% include-markdown "../../includes/not_normative.md" %}

This page explains how the European Union (EU) Cyber Resilience Act (CRA) and the Vultron Protocol relate to each other.
It is for readers who take part in Coordinated Vulnerability Disclosure (CVD) under the CRA and want to know which of its obligations a Vultron [case](../glossary.md#core-cvd-concepts) helps with.
It describes three relations between a CRA obligation and a case, states how a report to an authority meets an embargo, and gives a summary of each area where the two meet.
The [provisions](provisions.md) page takes each CVD-related provision in turn, and the [concept mapping](concept_mapping.md), [coverage differences](coverage.md), [EU CRA Profile](profile.md) and [proposals](proposals.md) give the detail.
The [conclusions](conclusion.md) page gives the result and the follow-up work.

{% include-markdown "./_cra_sources.md" %}

---

## Why this comparison exists

The CRA puts cybersecurity obligations on the makers of products with digital elements that are sold in the EU.
It calls such a maker a *manufacturer* (CRA Art. 3(13)).
It applies from 11 December 2027, and its reporting obligations in Article 14 apply from 11 September 2026 (CRA Art. 71(2)).
A manufacturer must handle the vulnerabilities in its products for their support period, with a policy on coordinated vulnerability disclosure (CRA Art. 13(8); Annex I Part II).
It must also report each actively exploited vulnerability to a CSIRT and to ENISA within fixed deadlines (CRA Art. 14).

Vultron coordinates a vulnerability case among its [participants](../glossary.md#cvd-roles-and-participants).
Many CRA obligations are orderings and deadlines over events that a Vultron case already records: a vendor learns of a vulnerability, makes a fix ready, and the public learns of it.
Thus a case can show a vendor where its handling stands against the CRA, and it can show where Vultron would have to change to show more.

---

## Different subjects of an obligation

The CRA and Vultron describe the same events from different places.
The CRA puts each obligation on one party: the manufacturer, an importer, a CSIRT or ENISA.
Vultron describes a case that many parties share, and its rules say which change to the case each participant may make.

Most CRA reports go to authorities that are not in the case.
A manufacturer reports an actively exploited vulnerability through the SRP, which ENISA runs, to the CSIRT of its member state (CRA Art. 14(1), (7)).
That CSIRT passes the notification on to the CSIRTs of the other member states where the product is available (CRA Art. 16(2)).
None of these steps is a message in a Vultron case.

The two also judge differently.
The CRA asks whether an obligation was met.
Vultron's [measures](../../topics/measuring_cvd/what_makes_a_case_go_well.md) ask whether a case went well: whether events came in a good order, and how long the intervals between them were.
A case that meets every CRA deadline can still go badly, and the reverse.
For this reason, a verdict on these pages means that the evidence in a case is consistent with an obligation, not that a manufacturer is compliant.

---

## How a CRA obligation relates to a Vultron case

A CRA obligation can relate to a case in three ways:

| Relation | Example | In Vultron |
|---|---|---|
| A participant meets the obligation through the case | A manufacturer receives reports through a CVD policy, and fixes the vulnerability without delay (CRA Annex I Part II(2), (5)). | The vendor receives the report, validates it, accepts it and makes its fix ready, in the [Report Management (RM)](../../topics/process_models/rm/index.md) and [Case State (CS)](../../topics/process_models/cs/cs_model.md) models. |
| The case holds evidence for an obligation met outside it | The early warning to the CSIRT is due within 24 hours of the manufacturer becoming aware of exploitation (CRA Art. 14(2)(a)). | The vendor's report of [Attacks Observed (A)](../../topics/process_models/cs/cs_model.md#the-attacks-observed-substate-a-a) carries the time that it claims. The report to the CSIRT is not a case event, so the case cannot tell whether the deadline was met ([proposals](proposals.md#3-a-case-records-the-reports-a-vendor-sends-to-authorities)). |
| The obligation lies outside the case | Security updates stay available for at least 10 years (CRA Art. 13(9)). | Not addressed. The obligation outlives the case. |

The [provisions](provisions.md) page puts each CVD-related provision into one of these relations.

---

## A report to an authority during an embargo

An [embargo](../glossary.md#embargo-and-timing) is an agreement among the participants of a case not to disclose the vulnerability before an agreed time.
A CRA report to an authority can fall inside one.
Consider a reporter, a vendor and a coordinator under an active embargo.
The vendor learns that attackers are exploiting the vulnerability, and it reports the attacks to the case.
The protocol says that the embargo should then end at once (VP-09-003).
The CRA has the vendor send an early warning to its CSIRT and to ENISA within 24 hours of becoming aware (CRA Art. 14(2)(a)), and neither is a participant or a party to the embargo.
The warning can go out before the case has ended the embargo.
A voluntary report under CRA Article 15 can go out during an embargo with no attacks at all.

This crosswalk takes the position that a reporting obligation in law does not change the embargo of a case.
The report follows the rules of the regulation that requires it.
It is not a breach of the embargo, and it does not end the embargo.
The embargo rules of Vultron govern what a participant shares with other participants and what it publishes (VP-08-006, EMB-11-001, EMB-11-002), and a report to an authority is neither.
A CSIRT or ENISA that joins the case is a participant, and it is bound by the [embargo consent](../../topics/behavior_logic/use-cases/embargo-lifecycle.md) rules like any other participant.

Vultron can support such a report in two ways.
A participant can invite the CSIRT or ENISA to the case as an [Observer](../glossary.md#cvd-roles-and-participants), through the existing [invitation flow](../../topics/process_models/em/working_with_others.md), which already lists government agencies with regulatory oversight among the parties to invite.
A participant could also send an explicit notice to an authority outside the case, drawn from a [projection of the case into the Common Security Advisory Framework (CSAF)](../csaf_crosswalk/overview.md#a-case-can-produce-a-csaf-document).
The [proposals](proposals.md) page gives both.

---

## Summary by area

The table gives one row for each area where the two meet.
**Similarity** is *Close* (Vultron has the concept, with a different shape), *Partial* (Vultron covers part of the obligation), or *None* (Vultron has no counterpart).
**Proposed change** says what could change, or why nothing changes.

| Area | Similarity | Proposed change |
|---|---|---|
| [Parties and roles](concept_mapping.md#parties-and-roles) | Close | No new role. A CRA manufacturer is a [Vendor](../glossary.md#cvd-roles-and-participants), and a CSIRT that coordinates is a Coordinator. The facts that a CRA obligation turns on, such as the end of a support period, could go on the vendor's participant record ([proposal 4](proposals.md#4-a-participant-record-holds-the-facts-a-cra-obligation-turns-on)). |
| [Vulnerability handling](provisions.md#annex-i-part-ii-vulnerability-handling) | Close | No change proposed. The report management and fix path of a vendor carry the handling obligations of Annex I Part II. |
| [Disclosure after a fix](provisions.md#annex-i-part-ii-vulnerability-handling) | Close | No change proposed. An embargo that ends when the fixes are ready or deployed agrees with the obligation to publish once an update exists. |
| [Reports to authorities](provisions.md#article-14-reporting-by-the-manufacturer) | None | A case could record the reports that a vendor sends to authorities ([proposal 3](proposals.md#3-a-case-records-the-reports-a-vendor-sends-to-authorities)), and a participant could send a notice of the case to an authority ([proposal 2](proposals.md#2-a-participant-sends-a-notice-of-the-case-to-an-authority)). |
| [Embargo and onward sharing](concept_mapping.md#embargo-and-information-handling) | Partial | A reporting obligation in law leaves the embargo unchanged ([proposal 1](proposals.md#1-a-report-the-law-requires-leaves-the-embargo-unchanged)). |
| [Deadlines](profile.md) | Partial | The EU CRA Profile, built in code ([ADR-0239](../../adr/0239-a-benchmark-profile-judges-a-case-by-its-recorded-events-entry-by-entry-and-the-eu-cra-profile-is-its-first-instance.md)), lists each CRA deadline. No deadline can be judged until the case records the reports ([proposal 3](proposals.md#3-a-case-records-the-reports-a-vendor-sends-to-authorities)). |
| [Fixes and mitigations](concept_mapping.md#events-and-case-states) | Partial | No new proposal. The case already records mitigation available as a case fact under [ADR-0228](../../adr/0228-mitigations-detections-and-published-fixes-are-case-facts-read-from-tagged-case-references.md). |

---

## Further reading

- [How Vultron Addresses Each Provision](provisions.md) — each CVD-related provision of the CRA, and what a Vultron participant does about it.
- [Concept mapping](concept_mapping.md) — each CRA concept, its Vultron counterpart, and the granularity of the match.
- [Coverage differences](coverage.md) — concepts that only the CRA or only Vultron has.
- [EU CRA Profile](profile.md) — the CRA as a profile over Vultron's desiderata and timing measures.
- [Proposals](proposals.md) — the changes that Vultron could make, each with its reason and its cost if nothing changes.
- [Conclusions](conclusion.md) — what the comparison shows, and the issues that track the follow-up work.
- [Standards Crosswalks](../iso_crosswalks/index.md) — the other crosswalks of Vultron against related standards.
