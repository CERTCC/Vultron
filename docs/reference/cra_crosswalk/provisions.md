---
description: >
  Each provision of the EU Cyber Resilience Act (CRA) that touches
  coordinated vulnerability disclosure, and what a Vultron participant does
  about it, or that Vultron does not address it.
stakeholder_type: [cvd-practitioner]
level: 300
page_type: reference
subject: neutral
---

# How Vultron Addresses Each CRA Provision

{% include-markdown "../../includes/not_normative.md" %}

This page takes each provision of the European Union (EU) Cyber Resilience Act (CRA) that touches Coordinated Vulnerability Disclosure (CVD), and it says what a Vultron participant does about it.
It is for readers who know a CRA obligation and want to find the part of a Vultron case that serves it.
Each row names the behavior, the use case or the message flow, and it links to the page that explains it.
A provision that Vultron does not address says so, and it links to its proposal when one exists.
The [overview](overview.md) explains how a CRA obligation relates to a case.

{% include-markdown "./_cra_sources.md" %}

---

## How to read the tables

The CRA calls the maker of a product a *manufacturer* (CRA Art. 3(13)).
In a Vultron case, a manufacturer takes part as a [Vendor](../glossary.md#cvd-roles-and-participants) ([concept mapping](concept_mapping.md#parties-and-roles)).
Each table has three columns: the provision, what it asks, and how Vultron addresses it.
**Not addressed** means that no part of a case serves the provision.
Most such provisions concern the internal work of a manufacturer, which a case between parties does not see.

---

## Article 13: obligations of the manufacturer

| Provision | What it asks | How Vultron addresses it |
|---|---|---|
| Art. 13(3) | The cybersecurity risk assessment says how the manufacturer applies the handling requirements of Annex I Part II. | Not addressed. The risk assessment is an internal document. |
| Art. 13(6) | On finding a vulnerability in a component it integrates, the manufacturer reports it to the party that makes or maintains the component, and it shares any fix it develops. *(guidance)* The report goes through that party's own CVD process where one exists, and it is not needed when that party is known to be aware (Guidance ¶223–225). | The vendor [suggests the component's vendor for the case](../../howto/activitypub/activities/suggest_actor.md), and once the [Case Owner](../glossary.md#cvd-roles-and-participants) agrees, the [CASE_MANAGER](../glossary.md#cvd-roles-and-participants) [invites it](../../howto/activitypub/activities/invite_actor.md) as a second vendor, so the case becomes a Multi-Party CVD (MPCVD) case. The vendor shares its fix as a case reference with the `patch` tag ([What a Case Records](../../topics/measuring_cvd/what_a_case_records.md)). When the component's vendor does not use Vultron, the report goes outside the case. |
| Art. 13(7) | The manufacturer documents the vulnerabilities it learns of and the relevant information from third parties. | The [case ledger](../../topics/case_lifecycle/case_manager_and_ledger.md) records every admitted change to the case, with its sender and time, and each participant keeps a copy. A vendor can keep that copy as part of its record. Vultron does not update the risk assessment. |
| Art. 13(8) | The manufacturer handles vulnerabilities effectively for the support period, with policies and procedures, including CVD policies, to process and fix reported vulnerabilities. | The vendor receives the report, [validates it](../../topics/behavior_logic/use-cases/validate-report.md), [accepts or defers it](../../topics/behavior_logic/use-cases/prioritize-report.md), and makes its fix ready ([Report Management](../../topics/process_models/rm/index.md)). Its published [embargo policy](../../topics/process_models/em/defaults.md) states one part of a CVD policy, the default embargo. The case does not record the support period ([proposal 4](proposals.md#4-a-participant-record-holds-the-facts-a-cra-obligation-turns-on)). |
| Art. 13(9) | Each security update stays available for at least 10 years, or for the rest of the support period if that is longer. | Not addressed. The obligation outlives the case. |
| Art. 13(10) | For software with later substantially modified versions, the manufacturer may fix the latest version only, if users of earlier versions get it free of charge. | A vendor has one [Fix Readiness (F)](../../topics/process_models/cs/cs_model.md#the-fix-readiness-substate-f-f) event, not one for each version, so a fix for the latest version looks the same as a fix for all versions. Concern [#5140](https://github.com/CERTCC/Vultron/issues/5140){:target="_blank"} tracks fix tracking for each product. |
| Art. 13(17) | The manufacturer designates a single point of contact for vulnerability reports. Users choose their means of communication, and the means are not limited to automated tools. | A Vultron actor has one inbox, which receives reports from any actor ([How to Report a Vulnerability](../../howto/activitypub/activities/report_vulnerability.md)). Vultron is one automated means, so the vendor keeps other channels as well. |
| Art. 13(18), 13(19); Annex II points 2 and 7 | The product comes with the single point of contact, the place where the CVD policy can be found, and the end date of the support period. | Not addressed. The information is part of the product documentation. |
| Art. 13(22) | On a reasoned request, the manufacturer gives the market surveillance authority the information that shows conformity, including of its handling processes. | Not addressed in the case. The vendor's copy of the ledger, or a [projection of the case into the Common Security Advisory Framework (CSAF)](../csaf_crosswalk/overview.md#a-case-can-produce-a-csaf-document), can supply part of the evidence. |

---

## Annex I Part II: vulnerability handling

| Provision | What it asks | How Vultron addresses it |
|---|---|---|
| Point 1 | Identify and document the vulnerabilities and components of the product, including a software bill of materials (SBOM) of at least the top-level dependencies. | Partly. The report and the vendor's participant record name the affected products ([ADR-0220](../../adr/0220-affected-products-live-on-the-vendors-participant-record-as-authored-status-claims-and-fix-readiness-stays-binary.md)). A case does not carry an SBOM. |
| Point 2 | Address and fix vulnerabilities without delay, including through security updates. | The vendor accepts the report and then reaches Fix Readiness. A fix can be ready only after the vendor accepted, deferred or closed its report (CSB-18-001). The time to fix measures the delay. The CRA sets no number, so the [EU CRA Profile](profile.md#obligations-with-no-number) lists it with no verdict and reports the time the case measured. |
| Point 3 | Apply effective and regular security tests and reviews. | Not addressed. The tests are internal work. |
| Point 4 | Once a security update is available, publish information about the fixed vulnerability. In duly justified cases, the manufacturer may delay until users could apply the patch. | The Case Owner ends the embargo with the cause `FIX_READY` when a quorum of vendors has a fix ready, or `FIX_DEPLOYED` when the fix is deployed ([Early Termination](../../topics/process_models/em/early_termination.md#recording-why-an-embargo-ended)). The second cause matches the allowed delay. The vendor then publishes, and the [publication pipeline](../../adr/0030-publish-leaf-draft-review-submit-pipeline.md) drafts a public CSAF projection as the advisory. The [EU CRA Profile](profile.md#publication-after-a-fix) checks that each vendor with a fix ready published. |
| Point 5 | Put in place and enforce a CVD policy. Recital 76 expects the policy to let reports reach the manufacturer directly or through a coordinating CSIRT, anonymously where requested. | A reporter [offers its report](../../howto/activitypub/activities/report_vulnerability.md) to the vendor, or to a Coordinator, which [proposes a case](../../topics/behavior_logic/use-cases/propose-case.md) and invites the vendor. Each participant is a named actor. A finder that wants to stay anonymous stays outside the case, and the coordinator reports for it. |
| Point 6 | Help share information on potential vulnerabilities in the product and in third-party components, including through a contact address. | The vendor's inbox is the contact address. The [suggest-actor flow](../../howto/activitypub/activities/suggest_actor.md) brings the vendors of third-party components into the case. |
| Point 7 | Distribute updates securely, and automatically where applicable for security updates. | Not addressed. Vultron does not distribute updates. |
| Point 8 | Disseminate security updates without delay and free of charge, with advisory messages. | The vendor's public CSAF projection is a machine-readable advisory. The case records Fix Deployed (D) only for a deployer that is a participant ([status updates](../../howto/activitypub/activities/status_updates.md#report-that-a-fix-is-deployed)), and the time to deploy measures the delay. The CRA sets no number, so the [EU CRA Profile](profile.md#obligations-with-no-number) lists it with no verdict and reports the time the case measured. |

---

## Article 14: reporting by the manufacturer

| Provision | What it asks | How Vultron addresses it |
|---|---|---|
| Art. 14(1), 14(2) | On becoming aware of an actively exploited vulnerability, the manufacturer notifies the coordinating CSIRT and ENISA at the same time, through the SRP: an early warning within 24 hours, a notification within 72 hours, and a final report no later than 14 days after a corrective or mitigating measure is available. | The vendor [reports Attacks Observed](../../howto/activitypub/activities/status_updates.md#report-that-attacks-are-happening) to the case. Once the case status adopts the attacks, the embargo should end (VP-09-003, CSB-14-001), and no participant may seek a new embargo (CSB-14-003). The report to the CSIRT and ENISA goes outside the case. The case holds part of the evidence: the claimed time of the vendor's report of attacks, and the time its fix became ready. A case could record the reports ([proposal 3](proposals.md#3-a-case-records-the-reports-a-vendor-sends-to-authorities)), and a participant could send a notice to an authority ([proposal 2](proposals.md#2-a-participant-sends-a-notice-of-the-case-to-an-authority)). A report sent during an embargo does not change the embargo ([proposal 1](proposals.md#1-a-report-the-law-requires-leaves-the-embargo-unchanged)). |
| Art. 14(3), 14(4), 14(5) | The manufacturer reports each severe incident that affects the security of its product, on the same deadlines, with a final report within one month of the notification. | Not addressed. A security incident of the manufacturer is not an event of a vulnerability case. |
| Art. 14(6) | On request of the CSIRT, the manufacturer sends an intermediate report on status updates. | Not addressed. The request comes from outside the case ([proposal 3](proposals.md#3-a-case-records-the-reports-a-vendor-sends-to-authorities)). |
| Art. 14(7) | The manufacturer notifies the CSIRT of the member state of its main establishment in the EU, with a fallback order when it has none. | Not addressed. The case does not record the member state of a vendor ([proposal 4](proposals.md#4-a-participant-record-holds-the-facts-a-cra-obligation-turns-on)). |
| Art. 14(8) | The manufacturer informs the impacted users, and where appropriate all users, of the vulnerability and of the mitigations they can apply, where appropriate in a machine-readable format. If it does not do so in time, the CSIRT may. *(guidance)* The information can be limited to the impacted users until the vulnerability is mitigated (Guidance ¶220–221). | The vendor's CSAF projection is machine-readable. The case records only [Public Awareness (P)](../../topics/process_models/cs/cs_model.md#the-public-awareness-substate-p-p), one event for the case, so a warning to some users only is not an event. |

---

## Article 15: voluntary reporting

| Provision | What it asks | How Vultron addresses it |
|---|---|---|
| Art. 15(1), 15(2), 15(3), 15(5) | Manufacturers and any other person may report a vulnerability, a cyber threat, an incident or a near miss to a CSIRT or to ENISA. The voluntary report adds no obligations to the reporter. | The report goes outside the case. A participant may send it during an embargo, and the embargo does not change ([proposal 1](proposals.md#1-a-report-the-law-requires-leaves-the-embargo-unchanged)). |
| Art. 15(4) | When someone other than the manufacturer reports an actively exploited vulnerability or a severe incident, the CSIRT informs the manufacturer without undue delay. | A CSIRT that is a Coordinator offers the report to the vendor, or invites the vendor to the case ([proposal of a case](../../topics/behavior_logic/use-cases/propose-case.md)). The [EU CRA Profile](profile.md#obligations-with-no-number) has no entry for it, because the CRA sets no number and the case does not record which Coordinator is a CSIRT designated as coordinator. |

---

## Article 16: passing a notification on

| Provision | What it asks | How Vultron addresses it |
|---|---|---|
| Art. 16(2), first subparagraph | The CSIRT that receives a notification passes it on without delay to the CSIRTs of each member state where the product is available. | Not addressed. The SRP carries the notification between CSIRTs, outside the case. |
| Art. 16(2), second subparagraph; Delegated Regulation 2026/881 Art. 3 | In exceptional circumstances, the CSIRT may delay passing the notification on for the time strictly necessary, including while the vulnerability is in a CVD procedure. One ground is a mitigation that the manufacturer expects within 72 hours. | Not addressed. The decision is the CSIRT's. A CSIRT that is a participant sees the case's [embargo](../../topics/process_models/em/index.md) and its expected fixes. |
| Art. 16(6); Delegated Regulation 2026/881 Art. 3(d) | A CSIRT that learned of the vulnerability through a CVD procedure may delay until the CVD parties consent to disclosure. | The end of the case's embargo is the nearest Vultron fact to that consent. A CSIRT that is a participant sees when the embargo ends ([Embargo Lifecycle](../../topics/behavior_logic/use-cases/embargo-lifecycle.md)). |
| Art. 16(2), third subparagraph | In particularly exceptional circumstances that the manufacturer states, ENISA receives only general information about the notification. | Not addressed. |

---

## Article 17: other obligations of CSIRTs and ENISA

| Provision | What it asks | How Vultron addresses it |
|---|---|---|
| Art. 17(2) | After it consults the manufacturer, the CSIRT may inform the public about a severe incident, or require the manufacturer to do so. | Not addressed. A severe incident is not a case event. |
| Art. 17(4) | A notification does not by itself make the notifier more liable. | Not addressed. The provision concerns liability, not process. |
| Art. 17(5) | Once a fix or mitigation is available, ENISA adds the publicly known vulnerability to the European vulnerability database (EUVD), in agreement with the manufacturer. | A participant can offer the EUVD entry to the case as a case reference. A reference does not set Public Awareness: the case records it only when the CASE_MANAGER adopts a status that reports it ([ADR-0228](../../adr/0228-mitigations-detections-and-published-fixes-are-case-facts-read-from-tagged-case-references.md)). |
| Art. 17(6) | The CSIRTs give help-desk support on the reporting obligations. | Not addressed. |

---

## Importers, distributors, modifiers and stewards

| Provision | What it asks | How Vultron addresses it |
|---|---|---|
| Art. 19(5), 20(4) | An importer or distributor that learns of a vulnerability informs the manufacturer without undue delay. For a significant cybersecurity risk, it also informs the market surveillance authorities at once. | The importer or distributor [reports the vulnerability](../../howto/activitypub/activities/report_vulnerability.md) to the vendor, and it is the case's Reporter. The report to the market surveillance authority goes outside the case. The CRA sets no number for the delay, and the importer's own awareness is not a case event. |
| Art. 22(1) | A party that substantially modifies a product and makes it available is a manufacturer. | It takes part as a Vendor. |
| Art. 24(1), 24(3) | An open-source software steward keeps a cybersecurity policy that fosters vulnerability handling and voluntary reporting, and it promotes the sharing of vulnerability information in the open-source community. Article 14(1) applies to it to the extent that it develops the product. | A steward that develops the product takes part as a Vendor. A steward that supports the project without developing it fits the Coordinator role, which coordinates without making a fix. *(guidance)* A steward is likely to learn of exploitation from a manufacturer that integrates its component, or from a user (Guidance ¶216). In Vultron, that manufacturer [suggests the steward for the case](../../howto/activitypub/activities/suggest_actor.md). |

---

## Further reading

- [EU Cyber Resilience Act and Vultron](overview.md) — how a CRA obligation relates to a Vultron case.
- [EU CRA Profile](profile.md) — the deadlines and orderings of the CRA, judged against a case.
- [Proposals](proposals.md) — the changes that Vultron could make for the provisions it does not address.
- [A Case Under Vultron](../../topics/case_lifecycle/a_case_under_vultron.md) — what a participant does in a case, from its own seat.
- [Use Cases](../../topics/behavior_logic/use-cases/index.md) — the decisions a participant makes as a case moves.
