---
description: >
  Each concept of the EU Cyber Resilience Act (CRA) that touches
  coordinated vulnerability disclosure, with its Vultron counterpart among
  roles, case states and messages, and the granularity of the match.
stakeholder_type: [cvd-practitioner, process-researcher]
level: 400
page_type: reference
subject: neutral
---

# CRA Concept Mapping

{% include-markdown "../../includes/not_normative.md" %}

This page maps each concept of the European Union (EU) Cyber Resilience Act (CRA) that touches Coordinated Vulnerability Disclosure (CVD) to its counterpart in the Vultron Protocol.
It is for readers who need to know which Vultron role, case state or message stands for a CRA party or obligation, and how close the match is.
The [provisions](provisions.md) page gives the same ground provision by provision, and the [coverage differences](coverage.md) page lists the concepts with no counterpart.

{% include-markdown "./_cra_sources.md" %}

---

## How to read the tables

Each row has four columns.
**CRA concept** names the concept and its source.
**Vultron concept** names the role, the case state, the event or the message that matches it.
**Granularity** tells how many concepts on one side match how many on the other side.
**Note** says where the match is not exact, and what could change.

| Granularity | Meaning |
|---|---|
| One to one | One CRA concept matches one Vultron concept. |
| One to many | One CRA concept matches two or more Vultron concepts. |
| Many to one | Two or more CRA concepts match one Vultron concept. |
| Partial | The Vultron concept covers part of the CRA concept. |
| No match | The concept has no counterpart. The [coverage differences](coverage.md) page gives it in full. |

---

## Parties and roles

A CRA party has its obligations in law, for all its products.
A Vultron [role](../glossary.md#cvd-roles-and-participants) is a position that an actor holds in one case ([§2.2 Roles](../vultron-spec/introduction.md#22-roles)).
Thus one CRA party can hold different roles in different cases, and the CRA facts about it, such as its main establishment, are not part of any role.

| CRA concept | Vultron concept | Granularity | Note |
|---|---|---|---|
| Manufacturer (CRA Art. 3(13)) | [Vendor](../glossary.md#cvd-roles-and-participants) | One to one | No new role. The facts that a CRA obligation turns on, such as the support period and the member state of the main establishment, are not recorded ([proposal 4](proposals.md#4-a-participant-record-holds-the-facts-a-cra-obligation-turns-on)). |
| Party that substantially modifies a product (CRA Art. 22(1)) | Vendor | One to one | The CRA treats it as a manufacturer. |
| Open-source software steward (CRA Art. 3(14), Art. 24) | Vendor, or [Coordinator](../glossary.md#cvd-roles-and-participants) | One to many | A steward that develops the product is a Vendor. A steward that supports the project without developing it fits the Coordinator role. |
| Party that makes or maintains an integrated component (CRA Art. 13(6)) | A second Vendor in the same case | One to one | The manufacturer reports upstream through the [suggest-actor flow](../../howto/activitypub/activities/suggest_actor.md), which turns the case into a Multi-Party CVD (MPCVD) case. |
| Importer, distributor (CRA Art. 3(16), 3(17); Art. 19(5), 20(4)) | [Reporter](../glossary.md#cvd-roles-and-participants) | One to one | It informs the manufacturer, and so it reports the vulnerability. |
| Finder, and any person who reports voluntarily (CRA Art. 15(1)) | Reporter | One to one | Vultron records the reporter, not the finder ([ADR-0078](../../adr/0078-retire-finder-role.md)). |
| CSIRT designated as coordinator, acting as trusted intermediary (NIS2 Art. 12(1)) | Coordinator | One to one | Its tasks under NIS2, to identify and contact the parties and to negotiate disclosure timelines, are what a Vultron Coordinator does. No new role is proposed. |
| Coordinating CSIRT as the receiver of a mandatory notification (CRA Art. 14(1)) | No match, or [Observer](../glossary.md#cvd-roles-and-participants) when it joins | Partial | The notification goes through the Single Reporting Platform (SRP), outside the case. A CSIRT that joins as an Observer is bound by the embargo like any participant ([proposal 1](proposals.md#1-a-report-the-law-requires-leaves-the-embargo-unchanged)). |
| ENISA (CRA Art. 14(1), 17(5)) | No match, or Observer when it joins | Partial | ENISA receives every notification at the same time as the CSIRT, outside the case. |
| CSIRTs of the other member states (CRA Art. 16(2)) | No match | No match | They receive the notification from the first CSIRT, outside the case. |
| Market surveillance authority (CRA Art. 13(22), Art. 16(3)) | No match | No match | It receives information on request or from the CSIRTs, outside the case. |
| Users (CRA Art. 14(8); Annex I Part II(8)) | [Deployer](../glossary.md#cvd-roles-and-participants) | Partial | A Deployer is a user that takes part in the case. Most users do not take part. |
| Single point of contact (CRA Art. 13(17)) | The vendor's actor inbox | Partial | The inbox is one automated means, and the CRA does not allow only automated means. |

---

## Events and case states

The CRA counts its deadlines from what a manufacturer becomes aware of, and from what is available.
A Vultron case records events in its [case ledger](../../topics/case_lifecycle/case_manager_and_ledger.md), and [What a Case Records](../../topics/measuring_cvd/what_a_case_records.md) lists them.

| CRA concept | Vultron concept | Granularity | Note |
|---|---|---|---|
| Actively exploited vulnerability: reliable evidence that a malicious actor exploited it (CRA Art. 3(42)) | [Attacks Observed (A)](../../topics/process_models/cs/cs_model.md#the-attacks-observed-substate-a-a) | One to one | A is one event for the case. A vulnerability found in good-faith testing, with no evidence of malicious exploitation, is not actively exploited (CRA recital 68). |
| The manufacturer becomes aware of active exploitation (CRA Art. 14(2); *(guidance)* Guidance ¶213–214) | The claimed time on the vendor's own report of A | Partial | The CRA clock starts at the vendor's awareness, not at the report's receipt. When another participant reports A first, the vendor's own moment of awareness has no event. |
| A corrective or mitigating measure is available (CRA Art. 14(2)(c); Delegated Regulation 2026/881 Art. 3(a)) | [Fix Readiness (F)](../../topics/process_models/cs/cs_model.md#the-fix-readiness-substate-f-f), or mitigation available | One to many | F is a fix. Mitigation available is a case fact, read from the first admitted case reference with the `mitigation` tag ([ADR-0228](../../adr/0228-mitigations-detections-and-published-fixes-are-case-facts-read-from-tagged-case-references.md), CEH-04-029). A CRA deadline that counts either reads whichever came first. |
| A security update is available (Annex I Part II(4)) | Fix Readiness of the vendor | One to one | F is one event for each vendor, not for each version or product ([#5140](https://github.com/CERTCC/Vultron/issues/5140){:target="_blank"}). |
| Information about the fixed vulnerability is published (Annex I Part II(4)) | Fix published, or [Public Awareness (P)](../../topics/process_models/cs/cs_model.md#the-public-awareness-substate-p-p) | One to many | Fix published is a case fact: it occurs at the later of the first public case reference tagged `patch` and Public Awareness ([ADR-0228](../../adr/0228-mitigations-detections-and-published-fixes-are-case-facts-read-from-tagged-case-references.md), CEH-04-031). It is one event for the case, and it names no vendor. P is one event for the case, so a publication after an earlier P is not a new P. |
| Security updates reach users (Annex I Part II(7), (8)) | [Fix Deployed (D)](../../topics/process_models/cs/cs_model.md#the-fix-deployed-substate-d-d) | Partial | The case records D only for a deployer that is a participant. |
| The manufacturer learns of a vulnerability (CRA Art. 13(6), (7)) | [Vendor Awareness (V)](../../topics/process_models/cs/cs_model.md#the-vendor-awareness-substate-v-v) | One to one | V is one event for each vendor. |
| The manufacturer processes a reported vulnerability (CRA Art. 13(8)) | The vendor's Report Management states: received, valid, accepted or deferred ([RM](../../topics/process_models/rm/index.md)) | One to many | A fix can be ready only after the vendor accepted, deferred or closed its report (CSB-18-001). |
| End of the support period (CRA Art. 3(20), 13(8)) | No match | No match | The case does not record it ([proposal 4](proposals.md#4-a-participant-record-holds-the-facts-a-cra-obligation-turns-on)). |
| Severe incident having an impact on the security of the product (CRA Art. 14(3), (5)) | No match | No match | A security incident of the manufacturer is not an event of a vulnerability case. |

---

## Messages and reports

The CRA reports go from a party to an authority.
Vultron messages go between the participants of a case, through the [CASE_MANAGER](../glossary.md#cvd-roles-and-participants).

| CRA concept | Vultron concept | Granularity | Note |
|---|---|---|---|
| Early warning, notification and final report (CRA Art. 14(2)) | No match | No match | The vendor submits them through the SRP, which has no Application Programming Interface (API) (*(guidance)* ENISA FAQ 15). A case could record that they were sent ([proposal 3](proposals.md#3-a-case-records-the-reports-a-vendor-sends-to-authorities)), and a participant could send a notice to an authority from the case ([proposal 2](proposals.md#2-a-participant-sends-a-notice-of-the-case-to-an-authority)). |
| Content of a notification: product, nature of the exploit and of the vulnerability, measures taken, sensitivity (CRA Art. 14(2)(b)) | Case content: the report, the vendor's products, the case status, case references and notes | Partial | A case holds most of the content, and a [projection of the case into the Common Security Advisory Framework (CSAF)](../csaf_crosswalk/overview.md#a-case-can-produce-a-csaf-document) can carry it out of the case. The sensitivity that the manufacturer states has no Vultron counterpart. |
| Report upstream to the component's maker (CRA Art. 13(6)) | [Suggest an actor for the case](../../howto/activitypub/activities/suggest_actor.md), then [invite it](../../howto/activitypub/activities/invite_actor.md) | One to many | The [Case Owner](../glossary.md#cvd-roles-and-participants) decides on the suggestion, and the CASE_MANAGER sends the Invite. The report itself is the case content that the invited vendor receives once it joins. |
| The CSIRT informs the manufacturer of a third-party report (CRA Art. 15(4)) | A Coordinator [offers the report](../../howto/activitypub/activities/report_vulnerability.md) to the vendor, or invites the vendor to the case | One to many | — |
| The manufacturer informs users (CRA Art. 14(8)) | A CSAF projection, given to the users outside the case | Partial | The projection is machine-readable, as Article 14(8) asks where appropriate. |

---

## Embargo and information handling

A Vultron [embargo](../../topics/process_models/em/index.md) restricts what the participants share and publish until an agreed time.
The CRA restricts how a CSIRT passes a notification on to other CSIRTs, and it lets a manufacturer delay publication in duly justified cases.

| CRA concept | Vultron concept | Granularity | Note |
|---|---|---|---|
| Delay publication until users could apply the patch (Annex I Part II(4)) | An embargo that ends with the cause `FIX_DEPLOYED` ([Early Termination](../../topics/process_models/em/early_termination.md#recording-why-an-embargo-ended)) | One to one | The CRA allows the delay only in duly justified cases. |
| Diagnose and fix before details reach third parties or the public (CRA recital 76) | An embargo that starts before public awareness and ends on its own terms | One to one | The CRA neither requires nor forbids an embargo. A recital explains the provisions and binds no one. |
| The CSIRT delays passing a notification on until the CVD parties consent to disclosure (CRA Art. 16(6); Delegated Regulation 2026/881 Art. 3(d)) | The end of the case's embargo | Partial | The delay concerns other CSIRTs, not the public. The embargo ends after attacks are observed (VP-09-003), and the CRA delay can last longer. |
| The manufacturer's stated sensitivity of the information (CRA Art. 14(2)(b)), and handling restrictions such as the Traffic Light Protocol (TLP) and the Permissible Actions Protocol (PAP) (Delegated Regulation 2026/881 Art. 3) | The embargo, as a restriction on sharing among signatories | Partial | Vultron has no TLP or PAP labels. Concern [#5133](https://github.com/CERTCC/Vultron/issues/5133){:target="_blank"} tracks whether and how TLP labels could appear, and nothing tracks PAP. |
| A mandatory report during an embargo (CRA Art. 14(1)) | No match | No match | A reporting obligation in law does not change the embargo ([proposal 1](proposals.md#1-a-report-the-law-requires-leaves-the-embargo-unchanged)). |

---

## Summary

| Principle | Statement |
|---|---|
| Parties | A CRA party has obligations for all its products, and a Vultron role is a position in one case. No new role is needed. |
| Clocks | The CRA counts from the vendor's awareness and from availability, so a CRA interval reads the vendor's claimed time, not a commit stamp. |
| Fixes and mitigations | The CRA counts a fix or a mitigation, and Vultron records mitigation available as a case fact. |
| Reports | A CRA report goes to an authority outside the case, and no Vultron message carries it. |
| Embargo | A CRA delay restricts what CSIRTs pass on, and a Vultron embargo restricts what participants share and publish. |

## Further reading

- [EU Cyber Resilience Act and Vultron](overview.md) — how a CRA obligation relates to a Vultron case.
- [How Vultron Addresses Each Provision](provisions.md) — each CVD-related provision, and what a participant does about it.
- [Coverage differences](coverage.md) — concepts that only the CRA or only Vultron has.
- [CSAF 2.1 Concept Mapping](../csaf_crosswalk/concept_mapping.md) — the same kind of mapping for the Common Security Advisory Framework (CSAF).
