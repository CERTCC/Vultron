---
description: >
  The EU Cyber Resilience Act (CRA) as a benchmark profile over Vultron's
  desiderata and timing measures: each entry's legal force, what it judges,
  what it assumes and its verdict, and the CRA obligations a case cannot show.
stakeholder_type: [cvd-practitioner, process-researcher]
level: 400
page_type: reference
subject: neutral
---

# EU CRA Profile

{% include-markdown "../../includes/not_normative.md" %}

This page states the European Union (EU) Cyber Resilience Act (CRA) as a benchmark profile over Vultron's desiderata and timing measures.
It is for readers who want to read a Vultron case against the CRA: which of its events a CRA obligation orders or limits, and what the case shows about each obligation.
Each entry names a rule in words, and it gives the legal force of the text it rests on, what it judges in the case, what it assumes, and its verdict.
[What Makes a Case Go Well](../../topics/measuring_cvd/what_makes_a_case_go_well.md) explains desiderata, and [Margins and Intervals](../../topics/measuring_cvd/margins_and_intervals.md) explains timing measures and clocks.

{% include-markdown "./_cra_sources.md" %}

!!! warning "A verdict is not a finding of compliance"

    A verdict means that the evidence in a case is consistent with a CRA obligation, or is not.
    It does not mean that a manufacturer is compliant.
    A case records only what its participants report, and many CRA obligations are met outside any case.

---

## What a benchmark profile is

A [**benchmark profile**](../glossary.md#formal-protocol-concepts) is a named list of rules from one source that a case is measured against.
The EU CRA Profile is the first benchmark profile.
A Coordinated Vulnerability Disclosure (CVD) program's own disclosure policy, or another regulation, could be another one.
[ADR-0239](../../adr/0239-a-benchmark-profile-judges-a-case-by-its-recorded-events-entry-by-entry-and-the-eu-cra-profile-is-its-first-instance.md) builds profiles in code, and [Service-level expectations](../../topics/measuring_cvd/margins_and_intervals.md#service-level-expectations) describes how a profile judges an interval.

Each entry is one of three kinds:

- an ordering: one case event before another, in ledger order;
- a limit: the interval between two case events against a time limit, on the clock that the entry names;
- a presence check: once one event is in the case, another is in it by the case's close, in either order.

An entry gives one verdict for a participant's case: **met**, **missed**, **open** (not decided yet), **does not apply** (a close stopped the start event from being recorded), or **unknown** (the case cannot say, for example because a time is missing).
An entry gives **no verdict** when it needs an event that no case records, or when its text sets no number for its limit.
An entry with no verdict names what it lacks, and it links to the proposal that would record a missing event.

---

## The entries

The table below is generated from the EU CRA Profile in code, so the page and the profile cannot drift apart.
Its columns are:

| Column | Meaning |
|---|---|
| Entry | The rule, in words. |
| Legal force | The legal force of the text the entry rests on: a **binding provision** (an article or an annex of the CRA or of Delegated Regulation 2026/881), a **recital** (it explains the provisions and binds no one), or **Commission guidance** (the Commission's reading, which does not bind). |
| Source | The provisions, recitals and paragraphs of guidance that the entry cites. |
| Judges | The ordering, interval or presence check that the entry reads, with its limit and its clock: the times the senders claim, or the commit stamps of the [CASE_MANAGER](../glossary.md#cvd-roles-and-participants). When the link between the cited text and the case events is the profile's own reading, the entry says so. |
| Assumes | The conditions under which the entry applies that no case records yet, each with the proposal that would record it. |
| What a case shows | A verdict, or why the entry gives none. |

{% include-markdown "./_profile_cra.md" %}

---

## Reporting obligations

The entries for the early warning, the notification and the final report apply to a [Vendor](../glossary.md#cvd-roles-and-participants) that is a CRA manufacturer, for an actively exploited vulnerability in its product.
They start at the vendor's awareness of [Attacks Observed (A)](../../topics/process_models/cs/cs_model.md#the-attacks-observed-substate-a-a).
The CRA clock runs from the vendor's awareness (CRA Art. 14(2); *(guidance)* Guidance ¶213–214), not from the first report of attacks by any participant.
The case ledger holds the vendor's own report of A with the time it claims, but the case event history records attacks once for the whole case, so no event marks the vendor's own awareness.
No case records the reports themselves either, so none of these entries gives a verdict ([proposal 3](proposals.md#3-a-case-records-the-reports-a-vendor-sends-to-authorities)).

The entry for informing users gives no verdict either.
A warning to some users only is not a case event, because the case records [Public Awareness (P)](../../topics/process_models/cs/cs_model.md#the-public-awareness-substate-p-p) once for every user.
No proposal records it, because the vendor informs its users outside any case.
*(guidance)* Informing users need not mean public disclosure (Guidance ¶220–221).

The final report raises a question of reading.
A fix can be ready more than 14 days before the vendor learns of attacks.
A literal reading then puts the deadline before the vendor's obligation to report existed.
No source read for this crosswalk addresses the case.
The profile starts the 14 days at the later of the first fix or mitigation and the vendor's awareness of attacks, so the final report is due 14 days after the vendor becomes aware.
Any earlier start would set a deadline that a vendor who learned of the attacks more than 14 days after the fix could never meet.
Mitigation available is a case fact ([ADR-0228](../../adr/0228-mitigations-detections-and-published-fixes-are-case-facts-read-from-tagged-case-references.md), CEH-04-029).

---

## Publication after a fix

Annex I Part II(4) has the manufacturer "share and publicly disclose information about fixed vulnerabilities" once a security update is available.
That asks for the vendor's own publication, with a description, the affected product, the impact, the severity and remediation help.
[Public Awareness (P)](../../topics/process_models/cs/cs_model.md#the-public-awareness-substate-p-p) does not show it, because the public can learn from any source.
The order of the fix and Public Awareness does not matter either: a leak before the fix breaks no obligation of the vendor.

The profile reads the provision as "fix published" ([ADR-0228](../../adr/0228-mitigations-detections-and-published-fixes-are-case-facts-read-from-tagged-case-references.md), CEH-04-031): once the vendor's fix is ready, fix published is in the case by its close.
This entry is judged differently from an ordering.
An ordering whose second event never happened counts as met at close, because nothing came out of order.
Here, a publication missing at close counts as missed.
The CRA allows a delay in duly justified cases until users could apply the patch, and the case does not record the justification.
A publication after close is outside the record.

"Fix published" is a fact about the whole case: it occurs once, at the later of the first public case reference tagged `patch` and Public Awareness.
In a case with one vendor, it judges this entry.
In a case with several vendors, the first vendor's advisory makes it true for all of them, and a later vendor's advisory adds no event, so the entry is unknown for each vendor.
Idea [#7300](https://github.com/CERTCC/Vultron/issues/7300){:target="_blank"} proposes that the fact name the vendor that published.

The profile also has an entry for the time from the fix to its publication, with no number, so it gives no verdict.
Vultron's desiderata reward any time between a fix and public awareness: the longer the warning, the better.
A CVD program that wants a time limit on publication after the fix states it in a profile of its own.

---

## Orderings

The ordering entries read a desideratum of the case, in ledger order, with no time limit.
The [Measuring CVD](../../topics/measuring_cvd/what_makes_a_case_go_well.md) pages define each one: [acceptance before a fix](../../topics/measuring_cvd/handling_and_completion.md#acceptance-before-a-fix), the [Defense](../../topics/measuring_cvd/defense_before_exposure.md) and [Awareness](../../topics/measuring_cvd/awareness_before_exposure.md) themes, and the [Embargo](../../topics/measuring_cvd/embargo_desiderata.md) theme.

CRA recital 76 expects a CVD policy to let the manufacturer "diagnose and remedy" a vulnerability "before detailed vulnerability information is disclosed to third parties or to the public".
That is what an embargo does.
The CRA does not require an embargo, and a recital binds no one, so a miss on an entry that rests on recital 76 breaks no CRA obligation.

The entry "the vendor's fix is ready before the public learns" rests on the profile's reading.
Annex I Part II(4), a binding provision, asks for the vendor's publication once its update exists ([above](#publication-after-a-fix)), not for the fix before public awareness.
Recital 76 states the ordering, so the entry cites the recital.
The case records Public Awareness once, so a disclosure by any party misses it.

The entry "the vendor accepts the report before its fix is ready" reads CRA Art. 13(8), procedures to process and fix reported vulnerabilities.
A vendor that deferred or closed the report before its fix was ready misses it, which the protocol allows (CSB-18-001).

An embargo ends on its own terms at its end time, or early because fixes are ready or deployed.
An early end at a quorum of vendors misses "the vendor's fix is ready before an embargo ends on its own terms" once for each vendor without a fix.

---

## Obligations with no number

Several CRA obligations limit an interval that a case records, but they state the limit only as "without delay" or "without undue delay".
The EU CRA Profile does not invent numbers.
It lists each one as an entry with no bound, and the entry gives no verdict because the cited text sets no time limit:

- fix vulnerabilities without delay (Annex I Part II(2)): from the vendor's [Vendor Awareness (V)](../../topics/process_models/cs/cs_model.md#the-vendor-awareness-substate-v-v) to its [Fix Readiness (F)](../../topics/process_models/cs/cs_model.md#the-fix-readiness-substate-f-f) ([Defense timing](../../topics/measuring_cvd/defense_before_exposure.md#timing));
- disseminate updates without delay (Annex I Part II(8)): from Fix Readiness to [Fix Deployed (D)](../../topics/process_models/cs/cs_model.md#the-fix-deployed-substate-d-d). The case does not record which vendor's fix a deployer deployed.

A CVD program that sets its own number can state it in a profile of its own.

One obligation with no number has no entry.
A CSIRT informs the manufacturer of a third-party report without undue delay (CRA Art. 15(4)).
The interval would run from the Coordinator's receipt of the report to the vendor's Vendor Awareness, on commit stamps, because the two ends come from different participants.
When the Coordinator is the [Case Owner](../glossary.md#cvd-roles-and-participants), its receipt is stamped at case creation ([What a Case Records](../../topics/measuring_cvd/what_a_case_records.md#statuses-seated-at-case-creation)).
The profile has no entry for it, because the CRA sets no number and the case does not record whether a Coordinator is a CSIRT designated as coordinator ([proposal 4](proposals.md#4-a-participant-record-holds-the-facts-a-cra-obligation-turns-on)).

---

## Conditions the case does not record

Several CRA obligations apply only under conditions that no case records, and the Assumes column names them:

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
The profile is its own set of entries ([ADR-0239](../../adr/0239-a-benchmark-profile-judges-a-case-by-its-recorded-events-entry-by-entry-and-the-eu-cra-profile-is-its-first-instance.md)), so the obligations do not become advice.

---

## Further reading

- [What Makes a Case Go Well](../../topics/measuring_cvd/what_makes_a_case_go_well.md) — the desiderata and the kinds of measure.
- [Margins and Intervals](../../topics/measuring_cvd/margins_and_intervals.md) — timing measures, clocks and service-level expectations.
- [Proposals](proposals.md) — the case events and facts that would let more entries be judged.
- [How Vultron Addresses Each Provision](provisions.md) — each CVD-related provision, and what a participant does about it.
