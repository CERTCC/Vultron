---
description: >
  Concepts that the EU Cyber Resilience Act (CRA) has and Vultron does not,
  and concepts that Vultron has and the CRA does not.
stakeholder_type: [cvd-practitioner, process-researcher]
level: 400
page_type: reference
subject: neutral
---

# CRA Coverage Differences

{% include-markdown "../../includes/not_normative.md" %}

This page lists the concepts that only one of the two has: the European Union (EU) Cyber Resilience Act (CRA), or the Vultron Protocol.
It is for readers who need to know which CRA obligation a Vultron case cannot show, and which Vultron measure has no CRA counterpart.
The [concept mapping](concept_mapping.md) gives the concepts that both have, and the [overview](overview.md) explains why the two differ.

{% include-markdown "./_cra_sources.md" %}

Most items on this page need no change.
They come from the different subjects of the two: the CRA puts obligations on one party, and Vultron coordinates a case that many parties share.
An item that is also a proposal has a **Proposal** mark, and the [proposals](proposals.md) page gives it in full.

---

## Concepts that the CRA has and Vultron does not

### Reports to authorities

| CRA concept | What it does | Note |
|---|---|---|
| Early warning, notification and final report (CRA Art. 14(2), (4)) | The manufacturer reports to the coordinating CSIRT and to ENISA on fixed deadlines. | **Proposal.** A case could record each report ([proposal 3](proposals.md#3-a-case-records-the-reports-a-vendor-sends-to-authorities)), and a participant could send a notice of the case to an authority ([proposal 2](proposals.md#2-a-participant-sends-a-notice-of-the-case-to-an-authority)). |
| Intermediate report on request (CRA Art. 14(6)) | The CSIRT asks for a status update. | **Proposal.** Part of proposal 3. |
| Choice of the CSIRT by main establishment (CRA Art. 14(7)) | The member state of the manufacturer's main establishment decides which CSIRT receives its reports. | **Proposal.** The vendor's participant record could hold the member state ([proposal 4](proposals.md#4-a-participant-record-holds-the-facts-a-cra-obligation-turns-on)). |
| Passing a notification on, and its delays (CRA Art. 16(2), 16(6); Delegated Regulation 2026/881) | The CSIRT passes the notification to other CSIRTs, or it delays on stated grounds. | No change proposed. The CSIRTs act outside the case. |
| Particularly exceptional circumstances (CRA Art. 16(2), third subparagraph) | The manufacturer limits what ENISA receives. | No change proposed. |
| European vulnerability database (EUVD) (CRA Art. 17(5)) | ENISA lists the publicly known vulnerability once a fix or mitigation is available. | No change proposed. A participant can offer the entry to the case as a case reference. |
| Severe incident (CRA Art. 14(3)–(5), 17(2)) | The manufacturer reports an incident that affects the security of its product. | No change proposed. An incident of the manufacturer is not an event of a vulnerability case. |

### Facts about the manufacturer and its product

| CRA concept | What it does | Note |
|---|---|---|
| Support period (CRA Art. 3(20), 13(8)) | Handling obligations last for the support period, and reporting obligations continue after it (*(guidance)* Guidance ¶210). | **Proposal.** Part of proposal 4. |
| Whether a party is a CRA manufacturer, steward, importer or distributor (CRA Art. 3(13)–(17)) | The CRA gives each kind of party its own obligations. | **Proposal.** Part of proposal 4. |
| Date of placing on the market (CRA Art. 69(2), 69(3)) | Annex I Part II handling does not apply to a product placed on the market before 11 December 2027 unless it is substantially modified, and Article 14 applies to every product. | No change proposed. It is a fact about a product, which the [EU CRA Profile](profile.md) reads as a condition. |
| Software Bill of Materials (SBOM) (Annex I Part II(1)) | The manufacturer documents the components of its product. | No change proposed. A case does not carry an SBOM. |
| Security updates kept available, and their secure distribution (CRA Art. 13(9); Annex I Part II(7)) | The manufacturer keeps updates available for at least 10 years, and distributes them securely. | No change proposed. The obligations outlive the case, and Vultron does not distribute updates. |
| Fix for the latest version only (CRA Art. 13(10)) | The manufacturer may fix only the latest substantially modified version. | No change proposed. Concern [#5140](https://github.com/CERTCC/Vultron/issues/5140){:target="_blank"} tracks fix tracking for each product. |
| Single point of contact not limited to automated tools (CRA Art. 13(17)) | Users choose their means of communication. | No change proposed. The vendor keeps other channels beside its Vultron inbox. |

### Information handling

| CRA concept | What it does | Note |
|---|---|---|
| Stated sensitivity, the Traffic Light Protocol (TLP) and the Permissible Actions Protocol (PAP) (CRA Art. 14(2)(b); Delegated Regulation 2026/881 Art. 3) | The manufacturer states how sensitive a notification is, and a CSIRT can mark what it shares. | No change proposed. Concern [#5133](https://github.com/CERTCC/Vultron/issues/5133){:target="_blank"} tracks whether and how TLP labels could appear in Vultron, and nothing tracks PAP. |
| A warning to some users only (CRA Art. 14(8); *(guidance)* Guidance ¶220–221) | The manufacturer informs the impacted users, possibly before any public disclosure. | No change proposed. Vultron records [Public Awareness (P)](../../topics/measuring_cvd/what_a_case_records.md#public-awareness-is-one-event) as one event for the case, so a targeted warning is not an event. |
| A suspected exploitation not yet certain (*(guidance)* Guidance ¶213–214) | The manufacturer assesses at once, and it is aware once it has a reasonable degree of certainty. | No change proposed. The vendor reports Attacks Observed when it is certain, and the claimed time on that report is its moment of awareness. |

---

## Concepts that Vultron has and the CRA does not

| Vultron concept | What it does | Note |
|---|---|---|
| The case and its [CASE_MANAGER](../glossary.md#cvd-roles-and-participants) | Many parties share one case, and one writer keeps its record. | The CRA puts each obligation on one party and has no shared record. |
| [Embargo](../../topics/process_models/em/index.md) negotiation and [embargo consent](../../topics/behavior_logic/use-cases/embargo-lifecycle.md) | The participants agree on an end time, revise it, and each agrees or refuses. | The CRA does not require or forbid an embargo, and it sets no rule on its length, its revisions or answer deadlines. |
| Early termination with a cause ([Early Termination](../../topics/process_models/em/early_termination.md)) | An embargo ends early on public awareness, a public exploit, observed attacks, ready fixes, deployed fixes, or another stated reason (`OTHER`). | The CRA has no embargo to end. A public exploit with no attacks starts no CRA obligation. |
| Ordering desiderata ([What Makes a Case Go Well](../../topics/measuring_cvd/what_makes_a_case_go_well.md)) | A case is judged by whether events came in a good order. | Some orderings match a CRA obligation or a recital, and the [EU CRA Profile](profile.md) names them. The others, such as a public exploit before attacks, have no CRA counterpart. |
| Chance baselines ([Judging Against Chance](../../topics/measuring_cvd/judging_against_chance.md)) | A desideratum is judged against the chance of meeting it with no skill. | The CRA judges obligations met, not skill. A case can meet every CRA obligation and still show little skill, and the reverse. |
| Embargo path preferences and timing measures ([Embargo](../../topics/measuring_cvd/embargo_desiderata.md#path-preferences)) | Invites answered before their deadline, few revisions, terms marks, decision latency, pocket-veto rate, lapse count. | The CRA has no counterpart. Its only time limits near an embargo are "strictly necessary" (CRA Art. 16(2)) and the 72-hour mitigation window (Delegated Regulation 2026/881 Art. 3(a)). |
| Process-health measures ([Handling and Completion](../../topics/measuring_cvd/handling_and_completion.md#process-health)) | Gap rate, regression and refusal counts, clock skew. | The CRA has no counterpart. A large clock skew tells a reader how far to trust a vendor's claimed time as evidence of its awareness. |
| Case closure and case duration | A case ends when the [Case Owner](../glossary.md#cvd-roles-and-participants) closes it. | CRA obligations outlive the case: updates stay available, and reporting continues after the support period. |

---

## Further reading

- [Concept mapping](concept_mapping.md) — each CRA concept with its Vultron counterpart.
- [Proposals](proposals.md) — the changes that Vultron could make for the marked items.
- [EU CRA Profile](profile.md) — the CRA obligations that a case can be judged against.
- [EU Cyber Resilience Act and Vultron](overview.md) — how a CRA obligation relates to a Vultron case.
