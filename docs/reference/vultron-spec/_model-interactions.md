## 11. Model Interactions and Cascade Rules [N]

The five state machines are not independent. A transition in one produces
obligations in others, and this section specifies those couplings.

Each coupling is a **cascade**: a state change raises a domain event, and the
CASE_MANAGER handles that event by applying further changes. Every cascade step
is authorized separately, and where the order of steps matters this section says
so. The cascades below are the complete set that this specification requires.

!!! note "Recall: which machine owns which state"
    {% include-markdown "./includes/_state-ownership-table.md" %}

### 11.1 Admitting a Participant

When an actor accepts the stub Invite, the CASE_MANAGER admits it to the case and
delivers the case content. The CASE_MANAGER created the actor's inert participant
record, at RM state `Received`, when it sent the stub Invite
([§12.2 Invitation and Acceptance](interactions.md#122-invitation-and-acceptance-n)).
The steps are ordered because each one supplies a precondition for the next.

```mermaid
---
title: Admitting a participant
---
sequenceDiagram
    autonumber
    participant I as Invited actor
    participant CM as CASE_MANAGER
    participant P as Active participants

    I->>CM: Accept(Invite(VulnerabilityCase preview)[target=Actor])
    CM->>CM: Commit ledger entry for the acceptance
    CM->>P: Add(CaseLedgerEntry)
    CM->>CM: Record effect: RM stays Received, embargo consent AGREED
    CM->>I: Announce(VulnerabilityCase) — full case content
    CM->>I: Prior ledger entries, oldest first
    CM->>I: Invite(whole VulnerabilityCase)[target=Actor] — full-case Invite
```

On receiving `Accept(Invite)`, the CASE_MANAGER performs these four steps in
this order:

1. Commit a ledger entry recording the acceptance, and send that entry to every active participant.
2. Record the acceptance's effect on the participant.
   Its RM state stays `Received`.
   Its consent row for the active embargo, if any, becomes `AGREED`, unless the participant had declined that embargo.
3. When the participant is now active, send `Announce(VulnerabilityCase)` carrying the full case snapshot, then replay the ledger entries committed before this participant joined, oldest first.
4. Send the full-case Invite, which asks the participant to judge the case.

```python exec="true" idprefix=""
from vultron.metadata.specs.docs_render import requirement_callout; print(requirement_callout("CM-17-004", "CM-11-001", "CM-11-008", "CM-11-010", "CM-11-031", "CM-11-032", "CM-11-033"))
```

!!! note "Recall: report management states"
    {% include-markdown "./includes/_rm-states-table.md" %}

    Full definitions are in [§6.1 States](tracking-models.md#61-states).

Step 3 delivers the content that step 2 authorizes: the embargo consent recorded
in step 2 is what the delivery gate tests
([§9.7 Gating Full Case Delivery](tracking-models.md#97-gating-full-case-delivery)).
Step 4 follows the replay, so the participant judges a case it already holds.

### 11.2 Embargo Revision and Termination Cascades

A change to the embargo in force propagates to participants' consent, because consent is given to specific terms.
A change that is only proposed does not.
Each cascade below starts from a step on the case's embargo register ([§7.1.1 The Embargo Register](tracking-models.md#711-the-embargo-register)), and the EM state follows from the register.

!!! note "Recall: embargo management states"
    {% include-markdown "./includes/_em-states-table.md" %}

    Full definitions are in [§7.1 States](tracking-models.md#71-states).

**A revision is proposed** (EM enters, or stays at, `Revised`).
The register gains a `PROPOSED` entry for the revision, and every other participant gets an `UNINVITED` row for it.
No consent to the embargo in force changes: the prior embargo is still in force and every signatory to it remains one.
The CASE_MANAGER records the proposer's row for the revision as `AGREED`, because proposing terms is consenting to them.

```python exec="true" idprefix=""
from vultron.metadata.specs.docs_render import requirement_callout; print(requirement_callout("CM-18-001", "CM-18-019", "CM-18-020", "CM-18-021", "EP-05-002"))
```

**The Case Owner activates the revision.**
The register activates the revision's entry and supersedes the entry in force, in one step.
EM returns to `Active`, or stays at `Revised` while another revision is open.
The owner's row for the revision becomes `AGREED` unless it already is.
If the revision ends no later than the embargo it replaces, the CASE_MANAGER applies `CARRY_OVER`.
That transition goes to the revision's row of every participant whose row for the replaced embargo is `AGREED`, a `DECLINED` revision row included.
If the revision ends later, no row is written.
In that case, a signatory to the replaced terms whose row for the revision is not `AGREED` has lapsed.
That lapse is read from its rows and the register ([§9.3 Signatory and Lapsed](tracking-models.md#93-signatory-and-lapsed)).
A participant that has already agreed to the revision is its signatory by lookup.

```python exec="true" idprefix=""
from vultron.metadata.specs.docs_render import requirement_callout; print(requirement_callout("EMB-18-005", "EP-05-001", "EP-05-003", "MSM-07-005", "MSM-07-021", "MSM-07-022", "MSM-07-023", "MSM-07-024", "MSM-07-020"))
```

**The Case Owner rejects the revision.**
The register rejects the revision's entry.
EM returns to `Active` once no other revision is open.
No consent row changes, the owner's included, and the prior terms stand.
One case differs: when the rejected revision is the last open one and the case is already public or its exploit is public, the same act also terminates the embargo.
With only attacks observed, the general rule applies: the embargo is recommended to end (VP-09-003).

```python exec="true" idprefix=""
from vultron.metadata.specs.docs_render import requirement_callout; print(requirement_callout("MSM-07-009", "MSM-07-030", "MSM-07-033", "MSM-07-031", "MSM-07-032", "EMB-04-002"))
```

**The embargo is terminated** (EM enters `Exited`).
The register terminates the entry in force and cancels every open proposal in the same step.
No consent row is written.
With no `ACTIVE` entry, no participant is a signatory and none has lapsed.
Every row for the terminated and canceled entries is frozen as it stood, so an accept that arrives afterwards records nothing.

```python exec="true" idprefix=""
from vultron.metadata.specs.docs_render import requirement_callout; print(requirement_callout("EP-08-004", "MSM-07-006", "MSM-07-025", "EMB-17-004", "EMB-17-015", "EMB-17-016", "EMB-17-017"))
```

**After a teardown.**
The termination's own ledger entry, fanned out as `Add(CaseLedgerEntry)`, records the end.
The activity that tells the other participants depends on which actor started the teardown:

- **A received termination `Update(EmbargoEvent)`.** The Case Owner sends the CASE_MANAGER its own `Update(EmbargoEvent{status: TERMINATED, termination})` before the embargo's end time.
  The CASE_MANAGER admits that `Update` as the ledger entry, tears the embargo down, and then sends `Announce(EmbargoEvent)` to every other active participant.
- **A teardown the CASE_MANAGER starts.** The CASE_MANAGER ends the embargo itself, by its own decision, at the end time, or in the P/X/A cascade of [§11.3 Status Adoption: One Authorization Gate](interactions.md#113-status-adoption-one-authorization-gate).
  Its own `Update(EmbargoEvent{status: TERMINATED, termination})` is then the notice, and it sends that activity to every other active participant.
  No `Announce(EmbargoEvent)` follows it.

When the teardown comes before the embargo's end time, on either path, the CASE_MANAGER also sends a direct notice to each signatory the ledger fan-out does not reach.
The notice is the CASE_MANAGER's own `Update(EmbargoEvent{status: TERMINATED})`, which carries the recorded termination and names the ledgered termination in `inReplyTo`.
A teardown at the end time sends no such notice, because every signatory already knows the end time.
No message is sent for consent, because none is written.

```python exec="true" idprefix=""
from vultron.metadata.specs.docs_render import requirement_callout; print(requirement_callout("EP-09-009", "EMB-19-001", "CM-31-009", "CM-31-030", "CM-31-031", "EMB-19-004", "EMB-19-003"))
```

!!! note "Recall: participant embargo consent states"
    {% include-markdown "./includes/_pec-states-table.md" %}

    Full definitions are in [§9.1 States](tracking-models.md#91-states).

Every one of these changes reaches the case ledger, and every replica applies it by copying.
The act's own activity carries its whole register step: a termination's entry also cancels every open proposal, and an activation's entry also supersedes the embargo it replaces.
Where the act's activity states a row itself, as the owner's `Add` states the owner's agreement, the act's entry carries that row.

Each other consent row that the CASE_MANAGER writes as a consequence of the act is its own CASE_MANAGER entry after the act's entry.
Examples are an `UNINVITED` row, the proposer's `AGREED` row or a `CARRY_OVER`.
That entry is a `Create(EmbargoConsent)` for a new row or an `Update(EmbargoConsent)` for a changed one, and it carries the row in full.
A replica copies those rows and never decides a carry-over, an expiry or a lapse itself.

```python exec="true" idprefix=""
from vultron.metadata.specs.docs_render import requirement_callout; print(requirement_callout("CLP-07-013", "CLP-07-021", "CM-23-016", "CM-23-044"))
```

### 11.3 Status Adoption: One Authorization Gate

A participant's report does not become canonical case state on arrival.
It passes one authorization point, the **adoption gate**, where the CASE_MANAGER decides whether the claim becomes canonical case state.
That one decision also authorizes what the adopted state calls for, such as ending an embargo, so the CASE_MANAGER asks no second approval.

#### Adoption

A participant reports an observation by sending `Add(ParticipantStatus)` to the
CASE_MANAGER. A participant does not send `Add(CaseStatus)`: writing canonical
case status is reserved to the CASE_MANAGER
([§10.1 Single-Writer Authority](interactions.md#101-single-writer-authority)).

The CASE_MANAGER records the claim in the case ledger first, and then decides
whether to adopt it as canonical.

**Who authorizes adoption.**
The CASE_MANAGER adopts a Case Owner's report without seeking approval.
The Case Owner is the party whose authorization the other reports need, so asking it to approve its own report would be circular.
For every other sender, the protocol's default is that the CASE_MANAGER obtains Case Owner authorization before it adopts the report as canonical case state.
This default is deliberate: without it, any admitted participant could force a change to canonical case state.

```python exec="true" idprefix=""
from vultron.metadata.specs.docs_render import requirement_callout; print(requirement_callout("RSH-07-006", "RSH-07-001"))
```

A deployment where every admitted participant is trusted, and where the cost of Case Owner approval is too high, can configure a permissive policy instead.
That configuration is an explicit operator choice, not a default.
It is not a way to unblock a path that the gate is correctly blocking.

!!! note "Not yet in `main`: asking the Case Owner"
    The reference implementation does not yet ask the Case Owner to authorize a non-owner's report.
    The request it would send is an authorization ask (ASK-01-001), which [Known Gaps](known-gaps.md) lists as not yet met, tracked by [#2885](https://github.com/CERTCC/Vultron/issues/2885).
    Meanwhile, the core default records a non-owner's report but does not adopt it, and asks no one.
    The FastAPI server makes that explicit choice: it is configured with the permissive policy, so it adopts the report without asking.
    A Case Owner's own report is adopted without asking, as RSH-07-006 says.

**What is adopted.**
The CASE_MANAGER accepts a reported status as sent or refuses all of it, and the refusal names every refused value and why.
A valid `vfd` update is refused with an `rm` value in the same report that cannot be accepted, and the sender corrects and resends the status.

```python exec="true" idprefix=""
from vultron.metadata.specs.docs_render import requirement_callout; print(requirement_callout("RSH-09-001", "RSH-09-010", "RSH-09-002", "RSH-09-011"))
```

On adoption, the CASE_MANAGER commits the adopted status as its own `Add(CaseStatus)` case ledger entry, setting every public-state flag the report sets and clearing none.
It writes the entry directly, never by sending an `Add(CaseStatus)` to itself, and a receiver refuses an `Add(CaseStatus)` from any other sender.
Recording the claim executes no side-effect: side-effects follow the canonical write.

```python exec="true" idprefix=""
from vultron.metadata.specs.docs_render import requirement_callout; print(requirement_callout("RSH-01-003", "RSH-01-005", "RSH-04-004", "RSH-04-008", "RSH-04-009", "RSH-04-005", "RSH-04-012"))
```

!!! warning "The default is Case Owner authorization, not automatic adoption"
    With a permissive default, any admitted participant could force a canonical PXA change, and through it an embargo teardown, with no Case Owner confirmation.
    That includes a hostile or malfunctioning participant admitted as an external monitor.
    A conservative default makes that a protocol guarantee rather than a deployment posture.

#### Side-effects

After the canonical write, the CASE_MANAGER evaluates what the new canonical state requires.
When the adopted status sets Public Aware or Exploit Public ([§8.2 PXA — Public Aware, Exploit Public, Attacks Observed](tracking-models.md#82-pxa-public-aware-exploit-public-attacks-observed)), the CASE_MANAGER ends an active embargo in the same act.
When it sets Attacks Observed, the CASE_MANAGER is recommended, not required, to end an active embargo in the same act.

**The check follows the canonical write, never precedes it.**
What is written is the `CaseStatus` record that holds the case's shared EM and PXA values.
The check reads that written record, so the side-effect always follows from canonical state, not from an unadopted claim.

```python exec="true" idprefix=""
from vultron.metadata.specs.docs_render import requirement_callout; print(requirement_callout("RSH-03-001", "VP-09-003"))
```

!!! note "One authorization covers the teardown"
    The adoption gate is the only authorization point.
    The Case Owner's authorization of a non-owner's P, X or A value, or the Case Owner's own report of it, also authorizes the embargo teardown that the value calls for.
    No second approval is asked, so the case never settles with public awareness or a public exploit beside an active embargo, which the cross-machine invariants of [§8.3 Case State as a Compound Tuple](tracking-models.md#83-case-state-as-a-compound-tuple) forbid.
    Observed attacks beside an active embargo are allowed, but the embargo is recommended to end (VP-09-003).
    The invariants are judged when each CASE_MANAGER act commits: inside the adopting act, the adopted status is recorded just before the termination.
    A policy that must delay a teardown decides at adoption, by not adopting yet.
    If the teardown fails for another reason, the reference implementation records the contradiction as a diagnostic note on the case rather than leaving it silent.

!!! note "Where the gate model applies"
    The adoption gate governs any reported status. Its authorization question matters most
    for the participant-agnostic PXA values, which any participant may report
    ([§13.4.2 Participant-Agnostic CS Transitions (PXA)](conformance.md#1342-participant-agnostic-cs-transitions-pxa)) —
    including reports about other participants.

!!! info "See also"
    - [ADR-0210: How the Case Manager Accepts a Reported P, X or A Value](../../adr/0210-how-the-case-manager-accepts-a-reported-p-x-or-a-value.md)
    - [ADR-0076: Security-Significant Gates Default to Require Case Owner Approval](../../adr/0076-security-significant-gates-default-require-case-owner-approval.md)
    - [ADR-0080: Protocol Asks, Not Suspended Behaviors](../../adr/0080-protocol-asks-not-suspended-behaviors.md)

---
