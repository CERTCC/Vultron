---
status: accepted-provisional
date: 2026-12-09
created: 2026-12-09
updated: 2026-12-10
revision: 1
deciders: Allen D. Householder
consulted: >-
  Claude Opus 5.5; Epic #7221; Task #7248; research Task #7225 and PR #7244
  (notes/cra-cvd-duties.md); crosswalk Task #7226 and its maintainer rulings; Idea #6967 (service-level
  expectations); ADR-0128; ADR-0176; ADR-0226
informed: Vultron implementers
stakeholder_type: [project-contributor]
---

# A Benchmark Profile Judges a Case by Its Recorded Events, Entry by Entry, and the EU CRA Profile Is Its First Instance

## Context and Problem Statement

The EU Cyber Resilience Act (CRA) gives a maker of a product obligations that touch Coordinated Vulnerability Disclosure (CVD).
Many of them can be read as orderings of case events, such as "publish a fixed vulnerability once the update exists", or as time limits on the interval between two events, such as "an early warning within 24 hours of becoming aware of active exploitation".
`notes/cra-cvd-duties.md` lists them as candidates over Vultron's desiderata and timing measures.

A maker wants to check a case's events against these rules and read which ones the case met or missed.
Vultron already scores desiderata and computes the interval between any two kinds of case event (CEH-07).
It does not judge an interval against a limit, and has no place to hold a list of rules and their sources.

The CRA is the first such list, but not the last.
A CVD program's own disclosure policy, the EU NIS2 Directive or ISO/IEC 29147 could each give another, and not every source is a law.
How should Vultron hold a list of rules, read a case against it, and say what each answer means?

## Decision Drivers

- A second list of rules is likely, so adding one should need data, not code (maintainer, #7248).
- A verdict must not claim more than the case evidence shows: a case holds protocol events, not all that a maker did.
- Some rules need an event that no case holds, such as a report to an authority. The list must still hold them, so the gap is visible.
- Some rules turn on facts no case holds, such as whether the vendor is a party the law binds. A verdict must show what it assumes.
- Vultron must not invent the numbers a case is judged by (CEH-07-010). A limit comes from the source that sets it.
- The words for a rule's legal force must be the source's own, so a reader who knows the source can read them (maintainer, #7226).
- The docs that describe a list are projections of it (ADR-0128).

## Considered Options

- A general benchmark profile, with the EU CRA Profile as its one instance
- A CRA-only checker, with its rules written as code
- No checker: the crosswalk describes the rules in prose only

## Decision Outcome

Chosen option: "A general benchmark profile, with the EU CRA Profile as its one instance", because it meets the driver of a likely second list at little cost, and keeps the verdict rules in one place.

### A profile and its entries

A **benchmark profile** is a named list of entries from one source, defined as data: the standard a case is measured against.
Each **entry** states:

- **Scope**: what it judges (an ordering desideratum or a limit on an interval between two kinds of case event), the role it applies to, and its conditions (events that must be in the case for it to apply).
- **Sources**: each text it rests on, with that text's **legal force** in the source's own terms.
  For the CRA, the legal force is a **binding provision** (an article or an annex), a **recital** (which explains the provisions and binds no one), or **Commission guidance** (the Commission's reading, which binds no one).
- **Reading**: whether linking the cited text to the check is the profile's own reading, because the text states no such ordering or limit.
  The CRA states no ordering of case events, so every CRA ordering entry is a reading.
- **Limit**: for a limit entry, a lower bound, an upper bound or both, on the signed interval from its start event to its end event.
  An upper bound can cap how long publication may trail a fix.
  A limit with neither bound names an interval whose source sets no number, such as the CRA's "without delay".
- **Clock**: which of an event's two times the limit reads: the CASE_MANAGER's commit stamp, or the sender's claimed time (CEH-03-008).
  An ordering reads the log order and needs no clock.
- **Assumptions**: the facts the entry turns on that no case holds, such as the vendor being a manufacturer under the CRA, each with the proposal that would have the case hold it.

An entry whose scope needs an event the case does not hold names that event and gives no verdict.
It stays in the profile, so a reader can see which rules the case cannot show, and a proposal can ask for the missing event.

### How a profile reads a case

A profile reads one participant's view of one case event history at an as-of time the caller passes.
It reads no clock (ADR-0176).
Each entry gives one verdict, or no verdict:

- **Met**: the case's events satisfy the entry, and nothing later can change that.
- **Missed**: the case's events break the entry.
- **Open**: the case's events do not decide it yet. For a limit, the end event has not happened and the limit has not passed, or the start event has not happened and can still be recorded. For an ordering, neither event has happened and the second can still be recorded.
- **Does not apply**: the entry has no case to answer, because the participant does not hold its role, a condition is not in the case, or a limit's start event never happened (a close stopped it from being recorded).
- **Unknown**: the case cannot say, because an event is one the source cannot observe, a time is missing on the chosen clock, or a close stopped the case recording before the limit could decide.
- **No verdict**: the entry needs an event no case holds, or its sources set no number for its limit. The entry says which.

An ordering reads its desideratum as every measure does: broken only when the second event comes before the first (CEH-10-001).
A tie in one entry, or the first event without the second, meets it, and so does a close that stops the second event from being recorded.
The ordering verdict and the limit check read the same signed margin as the desiderata margins do, from the interval query (CEH-07).
The interval query itself still judges nothing against a limit (CEH-07-010).
A verdict reads the case's events only, as a margin does: an event that the desiderata scoring places where the ledger holds none is not read.
The profile is a separate layer that reads it.

A verdict is read as if each of the entry's assumptions were true.
The assumptions do not withhold the verdict, because then no entry could give one until every fact is recorded; they are printed beside it instead.

### What a verdict means

A verdict says whether the case's events are consistent with an entry.
It does not say that a maker is compliant with the source.
A case holds what its participants told the case, not everything a maker did outside it.
A case event can have a cause the entry does not name: for example, public awareness that another participant caused breaks a fix-before-public ordering with no failing by the vendor.

### Where the numbers come from

A limit comes from the profile's source.
Where the source sets no number, such as the CRA's "without delay", the entry names the interval with no bound and gives no verdict.
A CVD program that sets a number writes its own profile.

### Consequences

- Good, because a new profile is a new data value: its entries reuse the verdict rules and the docs generator.
- Good, because a rule the case cannot judge is still listed, with the event it needs or the number its source omits.
- Good, because each verdict shows the facts it assumes, so a reader can set aside one for a vendor the source does not bind.
- Good, because the EU CRA Profile's docs fragment is generated from the profile, so the page and the profile cannot drift apart.
- Bad, because the general model is a little ahead of need while the CRA is its only instance.
- Bad, because the legal-force values are the CRA's; a source with other categories needs a new value, which is a code change.
- Neutral, because the CRA's numbered deadlines (24 hours, 72 hours, 14 days) all run from the vendor's own awareness and end on reports to authorities, which no case holds, so none of them gives a verdict yet.

## Validation

Tests in `test/measure/profiles/` cover each verdict for a lower bound, an upper bound and an ordering, prove that a test-only second profile needs no code change, and judge each CRA entry against at least one case history.
A generated docs fragment lists the EU CRA Profile's entries, and a test fails when it differs from the profile.

## Pros and Cons of the Options

### A general benchmark profile, with the EU CRA Profile as its one instance

- Good, because a second profile, such as a CVD program's own policy, needs no code.
- Good, because one set of verdict rules serves every profile.
- Bad, because it defines a general model before a second instance exists.

### A CRA-only checker, with its rules written as code

- Good, because it is the smallest change for the CRA alone.
- Bad, because a second source would copy the verdict logic or force the general model later.
- Bad, because rules written as code are harder to list in docs than data.

### No checker: the crosswalk describes the rules in prose only

- Good, because it needs no code.
- Bad, because a maker cannot check a case, which is the outcome Epic #7221 asks for.
- Bad, because prose can drift from what the measures compute.

## More Information

- `notes/cra-cvd-duties.md` holds the CRA findings the EU CRA Profile's entries draw on (items I-21 to I-56).
- Idea #6967 asks for service-level expectations in general; the limit check here is the mechanism it needs.
- Ideas #7271 (each report to an authority as a case event) and #7272 (the facts a CRA obligation turns on) would let the profile judge entries that give no verdict today.
- The case shadow tool and case scores do not read profiles yet.

Generated spec requirements: `case-event-history.yaml` CEH-11.

## Clarification (2026-12-10)

An entry may also judge **presence by close**: whether, once one event is in the case, another is in it by the case's close, in either order (CEH-11-011).
It is met when the second event is in the case by the close, missed when the case closes with the first event and without the second, and open while the case runs.
At the close it is the opposite of an ordering, which a close that stops its second event meets.
A case-level second event names no participant, so in a case with several participants of the entry's role the verdict is unknown.
The EU CRA Profile reads Annex I, Part II, point (4) this way: once the vendor's fix is ready, the fix published is in the case by its close (maintainer, #7226).
That text sets no number for how soon, but the case can show whether the publication happened at all.
