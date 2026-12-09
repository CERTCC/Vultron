---
source: NOTES-role-taxonomy-split--why-the-demo-needed-none-of-this-stated-as-a-cast-rule
timestamp: '2026-12-08T19:01:41.115072+00:00'
title: Why the demo needed none of this stated as a cast rule (role-taxonomy-split)
type: note
---

**Archived:** 2026-12-08
**Reason:** not plan work — rationale for closed Concern #5586; the demo rule it draws is DEMOCI-11-026
**Superseded by:** DEMOCI-11-026; the leftover weaker check (wrong actor decides) proposed as a new issue

---

## Why the demo needed none of this stated as a cast rule

The concern #5586 read the symptom as a seating rule: a decision point's actor
must run in one of the three containers that carry a role setting. It is not. A decision
point's actor holds the role it needs because an act gave it — submitting the
report, claiming a position when proposing the case, or being assigned one
through the suggest-actor flow (CM-16-003, CM-17-003). Once every door hands
over a position, no container setting can be the reason a decision is refused,
and the static check #5586 asked for has nothing left to catch.

One consequence does belong in the demo's own rules: a container that carries no
configured position cannot be the actor that receives the original report,
because it has nothing to claim. The character-actor slots carry none by
DEMOCI-11-026, so the original report goes to a fixed-role slot.

The leftover want — catching a scenario that lets the *wrong* actor decide, a
Vendor answering a Coordinator decision — is a different and weaker check. Its
precondition is met: every scenario is written as composition, so each decision
names its deciding cast member in a `choose(..., by=...)` item and the
decider-to-container mapping it needs exists.
