---
status: accepted-provisional
date: 2026-12-09
created: 2026-12-09
updated: 2026-12-09
revision: 1
deciders: Allen D. Householder
consulted: >-
  Claude Opus 5.5; Epic #7221; Task #7248; research Task #7225 and PR #7244
  (notes/cra-cvd-duties.md); crosswalk Task #7226; Idea #6967 (service-level
  expectations); ADR-0128; ADR-0176; ADR-0226
informed: Vultron implementers
stakeholder_type: [project-contributor]
---

# A Duty Profile Judges a Case by Its Recorded Events, Entry by Entry, and the CRA Is Its First Instance

## Context and Problem Statement

The EU Cyber Resilience Act (CRA) gives a maker of a product duties that touch Coordinated Vulnerability Disclosure (CVD).
Most of them are orderings of case events, such as "publish a fixed vulnerability once the update exists", or time limits on the interval between two events, such as "an early warning within 24 hours of becoming aware of active exploitation".
`notes/cra-cvd-duties.md` lists them as candidates over Vultron's desiderata and timing measures.

A maker wants to check a case's events against these duties and read which ones the case met or missed.
Vultron already scores desiderata and computes the interval between any two kinds of case event (CEH-07).
It does not judge an interval against a limit, and has no place to hold a list of duties and their sources.

The CRA is the first such list, but not the last.
A CVD program's own disclosure policy, the EU NIS2 Directive or ISO/IEC 29147 could each give another.
How should Vultron hold a list of duties, read a case against it, and say what each answer means?

## Decision Drivers

- A second list of duties is likely, so adding one should need data, not code (maintainer, #7248).
- A verdict must not claim more than the case evidence shows: a case records protocol events, not all that a maker did.
- Some duties need an event that no case records, such as a report to an authority. The list must still hold them, so the gap is visible.
- Vultron must not invent the numbers a case is judged by (CEH-07-010). A limit comes from the source that sets it.
- The docs that describe a list are projections of it (ADR-0128).

## Considered Options

- A general duty profile, with the CRA as its one instance
- A CRA-only checker, with its duties written as code
- No checker: the crosswalk describes the duties in prose only

## Decision Outcome

Chosen option: "A general duty profile, with the CRA as its one instance", because it meets the driver of a likely second list at little cost, and keeps the verdict rules in one place.

### A profile and its entries

A **duty profile** is a named list of entries, defined as data.
Each **entry** states:

- **Scope**: what it judges (an ordering desideratum or a limit on an interval between two kinds of case event), the role it applies to, and its conditions (events that must be recorded for it to apply).
- **Strength**: a **duty** from the source's enacted text (in the CRA, an article or an annex), or an **expectation** from its explanatory text (in the CRA, a recital).
- **Limit**: for a limit entry, a lower bound, an upper bound or both, on the signed interval from its start event to its end event.
  An upper bound can cap how long publication may trail a fix.
- **Clock**: which of an event's two times the limit reads: the CASE_MANAGER's commit stamp, or the sender's claimed time (CEH-03-008).
  An ordering reads the log order and needs no clock.
- **Citation**: where in the source the entry comes from.

An entry whose scope needs an event the case does not record names that event and gives no verdict.
It stays in the profile, so a reader can see which duties the case cannot show, and a proposal can ask for the missing event.

### How a profile reads a case

A profile reads one participant's view of one case event history at an as-of time the caller passes.
It reads no clock (ADR-0176).
Each entry gives one verdict:

- **Met**: the recorded events satisfy the entry, and nothing recorded later can change that.
- **Missed**: the recorded events break the entry.
- **Open**: the recorded events do not decide it yet. For a limit, the end event has not happened and the limit has not passed, or the start event has not happened and can still be recorded.
- **Does not apply**: the entry has no case to answer, because the participant does not hold its role, a condition is not recorded, a limit's start event never happened (a close stopped it from being recorded), or neither event of an ordering can still be recorded.
- **Unknown**: the case cannot say, because an event is one the source cannot observe, a time is missing on the chosen clock, or a close stopped the case recording before the limit could decide.

The ordering verdict and the limit check read the same signed margin as the desiderata margins do, from the interval query (CEH-07).
The interval query itself still judges nothing against a limit (CEH-07-010).
A verdict reads the recorded events only, as a margin does: an event that the desiderata scoring places where the ledger records none is not read.
The profile is a separate layer that reads it.

### What a verdict means

A verdict says whether the case's recorded events are consistent with an entry.
It does not say that a maker is compliant with the source.
A case records what its participants told the case, not everything a maker did outside it.
A recorded event can have a cause the entry does not name: for example, public awareness that another participant caused breaks a fix-before-public ordering with no breach by the vendor.

### Where the numbers come from

A limit comes from the profile's source.
Where the source sets no number, such as the CRA's "without delay", the profile has no limit entry for that duty.
A CVD program that sets a number writes its own profile.

### Consequences

- Good, because a new profile is a new data value: its entries reuse the verdict rules and the docs generator.
- Good, because a duty the case cannot judge is still listed, with the event it needs.
- Good, because the CRA profile's docs fragment is generated from the profile, so the page and the profile cannot drift apart.
- Bad, because the general model is a little ahead of need while the CRA is its only instance.
- Neutral, because the CRA's numbered deadlines (24 hours, 72 hours, 14 days) all end on reports to authorities, which no case records, so none of them gives a verdict yet.

## Validation

Tests in `test/measure/profiles/` cover each verdict for a lower bound, an upper bound and an ordering, prove that a test-only second profile needs no code change, and judge each CRA entry against at least one case history.
A generated docs fragment lists the CRA profile's entries, and a test fails when it differs from the profile.

## Pros and Cons of the Options

### A general duty profile, with the CRA as its one instance

- Good, because a second profile, such as a CVD program's own policy, needs no code.
- Good, because one set of verdict rules serves every profile.
- Bad, because it defines a general model before a second instance exists.

### A CRA-only checker, with its duties written as code

- Good, because it is the smallest change for the CRA alone.
- Bad, because a second source would copy the verdict logic or force the general model later.
- Bad, because duties written as code are harder to list in docs than data.

### No checker: the crosswalk describes the duties in prose only

- Good, because it needs no code.
- Bad, because a maker cannot check a case, which is the outcome Epic #7221 asks for.
- Bad, because prose can drift from what the measures compute.

## More Information

- `notes/cra-cvd-duties.md` holds the CRA findings the CRA profile's entries draw on (items I-21 to I-56).
- Idea #6967 asks for service-level expectations in general; the limit check here is the mechanism it needs.
- The case shadow tool and case scores do not read profiles yet.

Generated spec requirements: `case-event-history.yaml` CEH-10.
