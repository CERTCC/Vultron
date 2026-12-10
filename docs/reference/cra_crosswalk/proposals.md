---
description: >
  Changes that Vultron could make to fit the EU Cyber Resilience Act (CRA),
  each with its reason and its cost if nothing changes, and the roles that
  need no change.
stakeholder_type: [cvd-practitioner, process-researcher]
level: 300
page_type: explanation
subject: neutral
---

# CRA and Vultron: Proposals

{% include-markdown "../../includes/not_normative.md" %}

This page gives the changes that a comparison of the European Union (EU) Cyber Resilience Act (CRA) with the Vultron Protocol suggests.
It is for Vultron contributors, and for Coordinated Vulnerability Disclosure (CVD) practitioners who want to know what Vultron could do for them under the CRA.
Each proposal gives the problem, the evidence, the change, its benefit, and what occurs if nothing changes.
Each one is an Idea issue under Epic [#7268](https://github.com/CERTCC/Vultron/issues/7268){:target="_blank"}, and the Vultron project decides on it there.

{% include-markdown "./_cra_sources.md" %}

---

## Context

Vultron coordinates a vulnerability case among its participants, and it controls which change each participant may make.
The CRA puts obligations on the manufacturer of a product, and it has the manufacturer report to authorities that are not in the case.
The [overview](overview.md) explains how the two relate, and the [provisions](provisions.md) page takes each CRA provision in turn.

Most CRA obligations that touch CVD are already served by a case: the vendor receives a report, validates it, makes a fix ready, and publishes once the embargo ends.
The gaps are at the edge of the case: the reports to authorities, the facts about a party that an obligation turns on, and an embargo that meets a reporting obligation.
The proposals below come from those gaps.

---

## Proposals for Vultron

### 1. A report the law requires leaves the embargo unchanged

**Problem.**
A Vultron [embargo](../glossary.md#embargo-and-timing) binds the participants that agreed to it, and the CRA requires a manufacturer to report an actively exploited vulnerability within 24 hours of becoming aware (CRA Art. 14(2)(a)).
The report goes to the coordinating Computer Security Incident Response Team (CSIRT) and to ENISA, and neither is a party to the embargo.
The protocol says that an embargo should end at once on observed attacks (VP-09-003), but the report can go out before the case has ended the embargo.
A voluntary report under CRA Article 15 can go out during an embargo with no attacks at all.
No Vultron rule says whether such a report breaks the embargo.

**Evidence.**
VP-08-006 and EMB-11-001 say that a participant should not share the report with a newly invited participant until it accepts the embargo.
EMB-11-002 says that a participant maintains the embargo by not publishing.
Neither names a party outside the case.
[Adding Participants to an Embargoed Case](../../topics/process_models/em/working_with_others.md) lists "Government agencies with relevant regulatory oversight" among the parties to invite.
The same page names regulatory regimes that require sharing with such agencies as a reason a participant might seem untrustworthy.

**Proposed change.**
Vultron could state that a reporting obligation in law does not change the embargo of a case.
The report follows the rules of the regulation that requires it: it is not a breach of the embargo, and it does not end the embargo.
A CSIRT or ENISA that joins the case, for example as an [Observer](../glossary.md#cvd-roles-and-participants), is a participant, and the [embargo consent](../../topics/behavior_logic/use-cases/embargo-lifecycle.md) rules bind it like any other participant.
The embargo pages could then say how a participant invites an authority, and that an authority that joins agrees to the embargo before it receives the case content (CM-10-004).

**Benefit.**
A vendor under the CRA can join an embargo and meet its reporting obligation at the same time.
The other participants know in advance that a CRA report is not a leak, and they can plan for it.

**If nothing changes.**
Each participant decides for itself whether a CRA report breaks the embargo.
A vendor that reads it as a breach can refuse embargoes, or delay its report past the CRA deadline.
Tracked by [#7269](https://github.com/CERTCC/Vultron/issues/7269){:target="_blank"}.

### 2. A participant sends a notice of the case to an authority

**Problem.**
A participant that must report to an authority outside the case copies the case information into the authority's own system by hand.
For the CRA, that system is the Single Reporting Platform (SRP), which has no Application Programming Interface (API) (*(guidance)* ENISA FAQ 15).

**Evidence.**
A Vultron participant can already produce a [projection of the case into the Common Security Advisory Framework (CSAF)](../csaf_crosswalk/overview.md#a-case-can-produce-a-csaf-document).
An operator endpoint returns the joined projection as a bridge to a vendor, a national CSIRT, or a reporting authority that does not use Vultron.
The CRA notification asks for content that a case holds: the product, the nature of the exploit and of the vulnerability, the measures taken, and the measures users can take (CRA Art. 14(2)(b)).

**Proposed change.**
Vultron could let a participant send an explicit notice of the case to one or more outside entities, built from a CSAF projection of the case.
The send would be a call-out point: the participant's own integration delivers the notice to the authority, by its API where one exists, or as a file for an operator to submit.
The case could record that the notice was sent, as in proposal 3.

**Benefit.**
The content of a report to an authority comes from the case of record, so the report and the case agree.
When the SRP adds an API, an integration can submit through it without a change to the protocol.

**If nothing changes.**
An operator copies the projection into the SRP by hand, and the case does not show what was sent.
Tracked by [#7270](https://github.com/CERTCC/Vultron/issues/7270){:target="_blank"}.

### 3. A case records the reports a vendor sends to authorities

**Problem.**
The CRA deadlines run from the vendor's awareness of exploitation to three reports (CRA Art. 14(2)).
The early warning is due within 24 hours, the notification within 72 hours, and the final report within 14 days after a fix or mitigation is available.
A Vultron case records the start of each interval, but none of the reports.
So no measure can say whether a case's reports met their deadlines.

**Evidence.**
No requirement in the Vultron specification and no code in the reference implementation tracks a deadline for a report to an authority.
The [EU CRA Profile](profile.md#reporting-obligations) has an entry for each of the three reports, and none can be judged.
The profile already checks an interval against a limit ([ADR-0239](../../adr/0239-a-benchmark-profile-judges-a-case-by-its-recorded-events-entry-by-entry-and-the-eu-cra-profile-is-its-first-instance.md)), so only the end events are missing.

**Proposed change.**
Vultron could let a participant record, in the case, that it sent a report to an authority: which authority, which kind of report, and when it sent it.
The record is a claim of the participant, with its own claimed time, and the [CASE_MANAGER](../glossary.md#cvd-roles-and-participants) admits it to the ledger like any other claim.
Its content stays with the authority, so the case holds only the fact of the report.
The record could also hold an intermediate report that a CSIRT asks for (CRA Art. 14(6)).

**Benefit.**
The EU CRA Profile can judge every reporting entry, and a vendor can show from the case that it reported on time.
A participant that sees the record also knows that the authority has the information.

**If nothing changes.**
The vendor tracks the deadlines outside the case, and the profile leaves the reporting entries unjudged.
Tracked by [#7271](https://github.com/CERTCC/Vultron/issues/7271){:target="_blank"}.

### 4. A participant record holds the facts a CRA obligation turns on

**Problem.**
A CRA obligation depends on facts about a party that a case does not record.
The handling obligations last for the support period of the product (CRA Art. 13(8)).
The member state of the manufacturer's main establishment decides which CSIRT receives its reports (CRA Art. 14(7)).
The kind of party, such as a manufacturer, a steward or a CSIRT designated as coordinator, decides which obligations apply to it.

**Evidence.**
The [EU CRA Profile](profile.md) cannot tell when a handling entry does not apply, and it cannot tell which Coordinator is a designated CSIRT.
The SRP asks for an end-of-support indicator in each notification (*(guidance)* SRP Glossary field 11), and no case fact holds it.
The vendor's participant record already holds the products it states ([ADR-0220](../../adr/0220-affected-products-live-on-the-vendors-participant-record-as-authored-status-claims-and-fix-readiness-stays-binary.md)).

**Proposed change.**
Vultron could let a participant state these facts on its own participant record: its kind of party under the CRA, the member state of its main establishment, and, for each product it states, the end of the support period.
The participant authors the facts, and the other participants read them as its claims.

**Benefit.**
The profile can say "does not apply" for a product past its support period, and it can find the coordination obligations of a designated CSIRT.
A notice to an authority, as in proposal 2, can name the right CSIRT.

**If nothing changes.**
A reader of the profile works out these facts from outside the case, and the profile cannot exclude the entries that do not apply.
Tracked by [#7272](https://github.com/CERTCC/Vultron/issues/7272){:target="_blank"}.

---

## Roles that need no change

The comparison considered a new role for the CRA manufacturer and one for the coordinating CSIRT, and it dropped both.

A CRA manufacturer is a [Vendor](../glossary.md#cvd-roles-and-participants): the participant that makes the vulnerable product and is responsible for a fix.
Its CRA status is a fact about the party, the same in every case, while a role is a position that an actor holds in one case.
So the status belongs on the participant record (proposal 4), not in a new role.

A CSIRT designated as coordinator acts as a trusted intermediary between the reporter and the manufacturer, and it negotiates disclosure timelines (NIS2 Art. 12(1)).
That is the [Coordinator](../glossary.md#cvd-roles-and-participants) role.
A CSIRT that only receives a mandatory notification takes no part in the coordination, and when it joins the case, it fits the Observer role (proposal 1).

---

## Decided or tracked elsewhere

The comparison found these gaps too, and other work already covers them:

| Gap | Where it is decided or tracked |
|---|---|
| The CRA counts a mitigation as well as a fix (CRA Art. 14(2)(c); Delegated Regulation 2026/881 Art. 3(a)), and the case records only Fix Readiness. | [ADR-0228](../../adr/0228-mitigations-detections-and-published-fixes-are-case-facts-read-from-tagged-case-references.md) makes mitigation available and fix published into case facts, read from tagged case references, and the case event history records them ([#6908](https://github.com/CERTCC/Vultron/issues/6908){:target="_blank"}). Issue [#6909](https://github.com/CERTCC/Vultron/issues/6909){:target="_blank"} orders them in the desiderata. |
| The CRA has a vendor publish information about each fixed vulnerability once its update exists, and the desiderata do not record a vendor's own publication. | The [EU CRA Profile](profile.md#publication-after-a-fix) judges it from ADR-0228's "fix published" fact, which the case already records. A case with several vendors needs the fact to name the vendor that published (Idea [#7300](https://github.com/CERTCC/Vultron/issues/7300){:target="_blank"}). A CVD program that wants a time limit states it in a profile of its own. |
| CRA obligations look like action rules, but they are obligations, not possibilities. | The EU CRA Profile is its own set of entries beside case advice, not inside it ([ADR-0239](../../adr/0239-a-benchmark-profile-judges-a-case-by-its-recorded-events-entry-by-entry-and-the-eu-cra-profile-is-its-first-instance.md)). |
| The CRA allows a fix for the latest version only (CRA Art. 13(10)), and Fix Readiness is one event for each vendor. | Concern [#5140](https://github.com/CERTCC/Vultron/issues/5140){:target="_blank"} tracks fix tracking for each product. |
| The CRA names the Traffic Light Protocol (TLP) and the Permissible Actions Protocol (PAP) as handling restrictions (Delegated Regulation 2026/881 Art. 3). | Concern [#5133](https://github.com/CERTCC/Vultron/issues/5133){:target="_blank"} tracks whether and how TLP labels could appear in Vultron, and nothing tracks PAP. |

---

## Further reading

- [EU Cyber Resilience Act and Vultron](overview.md) — how a CRA obligation relates to a Vultron case.
- [Conclusions](conclusion.md) — what the comparison shows, and the issues that track the follow-up work.
- [EU CRA Profile](profile.md) — the entries that these proposals would let a case judge.
- [How Vultron Addresses Each Provision](provisions.md) — each CVD-related provision, and what a participant does about it.
- [CSAF 2.1 and Vultron: Proposals](../csaf_crosswalk/proposals.md) — the proposals of the CSAF crosswalk.
