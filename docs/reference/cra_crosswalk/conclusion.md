---
description: >
  What the comparison of the EU Cyber Resilience Act (CRA) with Vultron
  shows, and the issues that track each change Vultron could make.
stakeholder_type: [cvd-practitioner, process-researcher]
level: 300
page_type: explanation
subject: neutral
---

# CRA Crosswalk: Conclusions

{% include-markdown "../../includes/not_normative.md" %}

This page gives the conclusions of the comparison between the European Union (EU) Cyber Resilience Act (CRA) and the Vultron Protocol.
It is for readers who want the result of the crosswalk without its detail, and for readers who want to follow the work that comes next.
Each follow-up item links to the issue that tracks it.
The [overview](overview.md), the [provisions](provisions.md), the [concept mapping](concept_mapping.md), the [coverage differences](coverage.md), the [EU CRA Profile](profile.md) and the [proposals](proposals.md) give the detail.

{% include-markdown "./_cra_sources.md" %}

---

## What the comparison shows

The CRA and Vultron describe the same events from different places.
The CRA puts each obligation on one party, most often the manufacturer, and it has that party report to authorities outside the case.
Vultron coordinates a case that many parties share.
For this reason, most CRA obligations that touch Coordinated Vulnerability Disclosure (CVD) meet a case in one of three ways: a participant meets the obligation through the case, the case holds evidence for an obligation met outside it, or the obligation lies outside the case.

The handling obligations fit the case well.
A vendor receives a report, validates it, accepts it, makes a fix ready, and publishes once the embargo ends, and each step is a Vultron behavior ([provisions](provisions.md#annex-i-part-ii-vulnerability-handling)).
No new role is needed: a CRA manufacturer is a Vendor, and a CSIRT designated as coordinator is a Coordinator ([proposals](proposals.md#roles-that-need-no-change)).

The reporting obligations do not fit the case.
The early warning, the notification and the final report go to the coordinating CSIRT and ENISA, outside the case, and the case records none of them.
The case holds the start of each CRA deadline but not its end, so the [EU CRA Profile](profile.md#reporting-obligations) cannot judge them.

A report to an authority does not change the embargo of a case.
It follows the rules of the regulation that requires it, and an authority that joins the case is bound by the embargo like any other participant ([overview](overview.md#a-report-to-an-authority-during-an-embargo)).

A profile verdict means that the evidence in a case is consistent with an obligation.
It does not mean that a manufacturer is compliant, and it does not measure skill.

---

## Follow-up work

The Vultron changes are Idea issues under Epic [#7268](https://github.com/CERTCC/Vultron/issues/7268){:target="_blank"}.

| Issue | Change | Source |
|---|---|---|
| [#7269](https://github.com/CERTCC/Vultron/issues/7269){:target="_blank"} | A report the law requires leaves the embargo unchanged, and an authority that joins the case is bound by it. | [Proposal 1](proposals.md#1-a-report-the-law-requires-leaves-the-embargo-unchanged) |
| [#7270](https://github.com/CERTCC/Vultron/issues/7270){:target="_blank"} | A participant sends a notice of the case to an outside authority, built from a projection of the case into the Common Security Advisory Framework (CSAF), through a call-out point. | [Proposal 2](proposals.md#2-a-participant-sends-a-notice-of-the-case-to-an-authority) |
| [#7271](https://github.com/CERTCC/Vultron/issues/7271){:target="_blank"} | A case records each report that a participant sends to an authority, so the CRA reporting deadlines can be judged. | [Proposal 3](proposals.md#3-a-case-records-the-reports-a-vendor-sends-to-authorities) |
| [#7272](https://github.com/CERTCC/Vultron/issues/7272){:target="_blank"} | A participant record states the facts that a CRA obligation turns on: the kind of party, the main establishment, and the end of support of each product. | [Proposal 4](proposals.md#4-a-participant-record-holds-the-facts-a-cra-obligation-turns-on) |
| [#7300](https://github.com/CERTCC/Vultron/issues/7300){:target="_blank"} | "Fix published" names the vendor whose publication it records, so the EU CRA Profile can judge each vendor's publication in a case with several vendors. | [Publication after a fix](profile.md#publication-after-a-fix) |

Other work already covers the rest:

| Issue | Change |
|---|---|
| [#7248](https://github.com/CERTCC/Vultron/issues/7248){:target="_blank"} | Done: the EU CRA Profile is built in code, as the first instance of a general benchmark profile, and this crosswalk's profile page includes the table generated from it. |
| [#6967](https://github.com/CERTCC/Vultron/issues/6967){:target="_blank"} | An idea: the case shadow tool marks an interval that is outside its limit. |
| [#6909](https://github.com/CERTCC/Vultron/issues/6909){:target="_blank"} | The desiderata order mitigations, detections and published fixes. The case already records mitigation available and fix published, so a CRA deadline can count a mitigation ([ADR-0228](../../adr/0228-mitigations-detections-and-published-fixes-are-case-facts-read-from-tagged-case-references.md), built under [#6908](https://github.com/CERTCC/Vultron/issues/6908){:target="_blank"}). |
| [#5140](https://github.com/CERTCC/Vultron/issues/5140){:target="_blank"} | A concern: fix readiness could be tracked for each product. A case needs that to show a fix for the latest version only (CRA Art. 13(10)). |
| [#5133](https://github.com/CERTCC/Vultron/issues/5133){:target="_blank"} | A concern: whether and how Traffic Light Protocol (TLP) labels could appear in Vultron. |

---

## Summary

| Principle | Statement |
|---|---|
| Subjects | The CRA puts obligations on one party, and Vultron coordinates a case that many parties share. |
| Handling | The handling obligations of Annex I Part II are Vultron behaviors. |
| Roles | No new role: a manufacturer is a Vendor, and a coordinating CSIRT is a Coordinator. |
| Reporting | The reports to authorities go outside the case, and the case does not yet record them. |
| Embargo | A report that the law requires leaves the embargo unchanged. |
| Verdicts | A profile verdict means that the case evidence is consistent with an obligation, not that a manufacturer is compliant. |

## Further reading

- [EU Cyber Resilience Act and Vultron](overview.md) — how a CRA obligation relates to a Vultron case.
- [Proposals](proposals.md) — the changes that Vultron could make, each with its reason and its cost if nothing changes.
- [EU CRA Profile](profile.md) — the CRA as a profile over Vultron's desiderata and measures.
- [Epic #7268](https://github.com/CERTCC/Vultron/issues/7268){:target="_blank"} — the follow-up work on the Vultron side.
