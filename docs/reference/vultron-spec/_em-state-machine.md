## 7. Embargo Management (EM) State Machine [N]

An embargo is an agreement among the participants of a case not to disclose the vulnerability publicly before an agreed point.
Embargo Management tracks the progress of that agreement for the case as a whole.
It records whether an embargo has been proposed, is in force, is under renegotiation, or has ended.

There is exactly one embargo state per case.
It is shared case state, so only the CASE_MANAGER writes it ([§10.1 Single-Writer Authority](interactions.md#101-single-writer-authority)).
The CASE_MANAGER does not set the EM state directly either.
The CASE_MANAGER changes the case's **embargo register**, and the EM state is computed from the register ([§7.1.2 Deriving EM from the Register](tracking-models.md#712-deriving-em-from-the-register)).
Embargo consent tracks a separate question, per participant and per embargo: whether each participant has agreed to the current terms ([§9 Participant Embargo Consent (PEC) State Machine](tracking-models.md#9-participant-embargo-consent-pec-state-machine-n)).

### 7.1 States

The five states below describe the case's collective position, not any one participant's, and not any one embargo's.

{% include-markdown "./includes/_em-states-table.md" %}

*None* here means no embargo is in effect **for the case**.
A participant's consent row for an embargo has a separate start state, `UNINVITED`, meaning the participant has not been asked about that embargo ([§9.1 States](tracking-models.md#91-states)).
The case state and a consent row can legitimately disagree.
A case at Active can hold a participant whose row for the embargo in force is `INVITED` or `DECLINED`.
In that example, the row is `INVITED` because the participant has been invited to the case and has not yet accepted.

#### 7.1.1 The Embargo Register

A case keeps an ordered list of every embargo ever proposed on it, its **embargo register**.
Each embargo in the register is one **embargo register entry**.
The embargo stores its own status, and, for an activated revision, the embargo it replaced ([ADR-0202](../../adr/0202-an-embargo-stores-its-own-status-and-the-register-is-the-cases-ordered-list-of-embargoes.md)).
Entries are appended and never removed, so the register is the whole embargo history of the case, including rejected and canceled proposals.

| Status | Meaning |
|---|---|
| `PROPOSED` | An open proposal, awaiting the Case Owner's decision |
| `ACTIVE` | In force |
| `REJECTED` | The Case Owner declined the proposal |
| `SUPERSEDED` | Was in force, then a revision replaced it |
| `CANCELLED` | Closed with no owner decision, because the embargo question became moot |
| `TERMINATED` | Was in force when the case's embargo ended |

`REJECTED`, `SUPERSEDED`, `CANCELLED` and `TERMINATED` are final.
Six triggers move an entry:

| Trigger | Change |
|---|---|
| `PROPOSE` | new entry → `PROPOSED` |
| `ACTIVATE` | `PROPOSED` → `ACTIVE` |
| `REJECT` | `PROPOSED` → `REJECTED` |
| `SUPERSEDE` | `ACTIVE` → `SUPERSEDED`, in the step that activates another entry |
| `TERMINATE` | `ACTIVE` → `TERMINATED`, recording on the embargo why it ended |
| `CANCEL` | `PROPOSED` → `CANCELLED`, in the step that terminates the embargo in force, or on a threat signal while no entry is `ACTIVE` |

A **register step** is the whole change that one act causes.
A termination and the cancellation of every open proposal therefore happen in one step and are checked together.
Every step keeps these invariants:

1. At most one entry is `ACTIVE` and at most one is `TERMINATED`, and never one of each.
2. A `SUPERSEDED` entry exists only alongside exactly one `ACTIVE` or `TERMINATED` entry.
3. No entry is `PROPOSED` while an entry is `TERMINATED`.
4. Once a step has left an entry `TERMINATED`, no later step adds or changes an entry.

```python exec="true" idprefix=""
from vultron.metadata.specs.docs_render import requirement_callout; print(requirement_callout("EP-08-004"))
```

A termination records why the embargo ended, when known, as a structured cause.
The `kind` of the cause is one of these values:

- `END_TIME_REACHED`: the embargo reached its end time
- `THREAT_SIGNAL`, with the signals `P`, `X` or `A`
- `FIX_READY`, with the vendors whose readiness made the quorum
- `FIX_DEPLOYED`
- `OTHER`

Every cause except `END_TIME_REACHED` means that the embargo ended early.
The termination message, `Update(EmbargoEvent{status: TERMINATED, termination})`, carries the cause in the embargo's `termination`.
A termination message with no cause is refused.

```python exec="true" idprefix=""
from vultron.metadata.specs.docs_render import requirement_callout; print(requirement_callout("EMB-13-004", "EMB-13-009", "EMB-13-010", "EMB-13-011", "EMB-13-005", "EMB-13-012", "EMB-13-013", "EMB-13-014", "EMB-13-015", "EMB-13-016", "EMB-13-017"))
```

!!! note "Register status is not EM state"
    The register statuses and the EM states share the words *proposed* and *active*, but they name different things.
    Register status `ACTIVE` is one embargo in force.
    EM `ACTIVE` is the case with an embargo in force and **no** revision open.
    A case whose register holds one `ACTIVE` entry and one `PROPOSED` entry is at EM *Revised*, not EM *Active*.

#### 7.1.2 Deriving EM from the Register

The case's EM state is a read of its register's statuses, never set directly:

| `ACTIVE` entries | `PROPOSED` entries | `TERMINATED` entries | EM |
|---|---|---|---|
| 0 | 0 | 0 | None |
| 0 | ≥1 | 0 | Proposed |
| 1 | 0 | 0 | Active |
| 1 | ≥1 | 0 | Revised |
| 0 | 0 | 1 | Exited |

`REJECTED`, `SUPERSEDED` and `CANCELLED` entries do not move EM.
A register that breaks an invariant matches no row, and the derivation refuses it.
The case's status carries a copy of the derived EM, stamped from the register.
A received status can report EM, but only a register step moves it.

Because EM aggregates over every entry, the case moves from Proposed or Revised to None or Active only when no proposal remains open.
Rejecting one of several open proposals leaves the others open, so EM stays where it was.
Activating one of several open proposals leaves the rest open as revisions of the embargo now in force, so EM moves to Revised rather than Active.
An `ACTIVE` entry leaves that status only when another entry supersedes it or when it is terminated.
A case that has had an embargo in force therefore never returns to None or Proposed.

### 7.2 Transitions and Guards

Four triggers drive the machine: **propose**, **accept**, **reject** and **terminate**.
The register computes EM, and the table below constrains how EM moves.
Every register step names its EM trigger, and a step whose EM move is not in the table writes nothing.
Register steps map to EM triggers as follows:

- A proposal is propose.
  A proposal of terms the case already holds is not propose, and changes nothing (EP-09-032).
  Its end time repeats that of a pending proposal, or, with no revision pending, that of the embargo in force.
- An activation is accept.
- A rejection is reject.
  The cancellation of open proposals with no embargo in force is also reject.
- A termination is terminate.

Every transition is a change to shared case state, so the CASE_MANAGER applies it.
Every replica applies the same check when it copies the step from the case ledger.
A participant causes a transition by sending the corresponding message, not by writing the state itself.

{% include-markdown "../../topics/process_models/em/em_dfa_diagram.md" %}

| From | Trigger | To | Notes |
|---|---|---|---|
| None | propose | Proposed | |
| Proposed | propose | Proposed | A further proposal is added beside the open ones |
| Proposed | reject | None | The last open proposal is rejected, and no terms were ever in force |
| Proposed | reject | Proposed | Another proposal is still open |
| Proposed | accept | Active | No other proposal is open |
| Proposed | accept | Revised | The other open proposals become revisions of the embargo now in force |
| Active | propose | Revised | Proposing against an active embargo opens a revision |
| Revised | propose | Revised | |
| Revised | reject | Active | The last open revision is rejected, and the prior terms stand |
| Revised | reject | Revised | Another revision is still open |
| Revised | accept | Active | The revised terms replace the prior ones, and no other revision is open |
| Revised | accept | Revised | The revised terms replace the prior ones, and another revision is still open |
| Active | terminate | Exited | |
| Revised | terminate | Exited | Every open revision is canceled in the same step |

```python exec="true" idprefix=""
from vultron.metadata.specs.docs_render import requirement_callout; print(requirement_callout("EMB-18-005"))
```

Each participant's replica of the case moves along the same table when it copies a step from the case ledger.
The requirements below state each move from the side of a participant that receives the message, with the CASE_MANAGER's ledger commit as the acknowledgment.

```python exec="true" idprefix=""
from vultron.metadata.specs.docs_render import requirement_callout; print(requirement_callout("EMB-01-001", "EMB-01-003", "EMB-02-001", "EMB-06-001", "EMB-03-001", "EMB-03-002", "EMB-04-001", "EMB-04-003", "EMB-05-001", "EMB-05-003", "EMB-07-001", "EMB-07-002", "EMB-07-003"))
```

!!! warning "Rejecting a revision does not end the embargo"
    Reject behaves differently depending on where it arrives.
    The difference is easy to get backwards.

    From **Proposed**, rejecting the last open proposal returns the case to None.
    No terms were ever in force, so refusing them leaves the case with no embargo.

    From **Revised**, rejecting the last open revision returns the case to **Active**, not to None.
    The Case Owner is refusing the *proposed change*, not the embargo.
    The previously agreed terms remain in force.
    An implementation that returns to None here silently drops an embargo that everyone still expects to hold.

**Reaching Exited.**
Exited means that the embargo has ended at the case level.
A participant does not put the case into Exited by deciding to stop observing the embargo.
A participant can instead withdraw its own consent, report that it intends to exit, propose a shorter embargo, or propose an earlier end date.
The CASE_MANAGER then terminates the embargo and records the termination ([§11.2 Embargo Revision and Termination Cascades](interactions.md#112-embargo-revision-and-termination-cascades)).
An early termination takes Case Owner authorization by default, on the same terms as any other change to canonical case state ([§11.3 Status Adoption: One Authorization Gate](interactions.md#113-status-adoption-one-authorization-gate)).
The one exception is an embargo whose end time has passed: the CASE_MANAGER itself terminates it, with the cause `END_TIME_REACHED`.

```python exec="true" idprefix=""
from vultron.metadata.specs.docs_render import requirement_callout; print(requirement_callout("CM-02-005", "EMB-13-003", "EMB-13-006", "EMB-13-007", "EMB-13-008", "EMB-14-001", "EMB-14-005", "EMB-14-006"))
```

**Termination once P, X or A is canonical.**
For P and X, the Case Owner uses its authority over this termination when the reported value is adopted, not after.
Adopting a P, X or A value is the one authorization, and the CASE_MANAGER act that adopts a P or X value also ends the embargo ([§11.3 Status Adoption: One Authorization Gate](interactions.md#113-status-adoption-one-authorization-gate), ADR-0210).
So the Case Owner cannot keep an embargo once P or X is canonical, and there is no decision to keep the embargo to record.
A policy that must delay that termination decides at adoption, by not adopting the value yet.
Attacks Observed differs: attacks can be seen while the vul is not public, so an adopted A value does not make the embargo moot.
The CASE_MANAGER is recommended, not required, to end the embargo when it adopts an A value (ADR-0226).

```python exec="true" idprefix=""
from vultron.metadata.specs.docs_render import requirement_callout; print(requirement_callout("RSH-03-001", "VP-09-003", "CSB-12-001", "CSB-13-002", "CSB-14-001"))
```

**Embargo duration selection.**
Where several proposals are outstanding, the protocol recommends that participants accept the shortest and propose the remainder as revisions.
The rule is a recommendation, so other policies remain admissible.
An implementation can defer the choice to the Case Owner, or apply its own organizational policy.
This specification does not mandate shortest-wins.

```python exec="true" idprefix=""
from vultron.metadata.specs.docs_render import requirement_callout; print(requirement_callout("EP-08-001", "EP-08-005"))
```

**Tacit acceptance.**
A receiver can publish a default embargo policy, its actor default.
Where it has, a sender that submits a report without proposing terms accepts that default, and the case begins with that embargo active.

```python exec="true" idprefix=""
from vultron.metadata.specs.docs_render import requirement_callout; print(requirement_callout("EP-01-001", "EP-04-001"))
```

**A protocol default applies when nobody proposes anything.**
Where neither party proposes terms and the receiver has published no default, an embargo-eligible case still begins with an active embargo, at a short duration fixed by the protocol rather than by either party.
The duration is no less than 72 hours and no more than 5 days.
Where the case is not embargo-eligible (the vulnerability is public, an exploit is public, or attacks are observed), no embargo is established and the case remains in *None*.

The protocol default is not a proposal.
It takes no part in the shortest-wins comparison above.
If it did, a default short enough to be useful would win against every longer proposal and cap every embargo at its own length.
The protocol default is also not a minimum.
A party that proposes a shorter duration gets the duration it proposed.

```python exec="true" idprefix=""
from vultron.metadata.specs.docs_render import requirement_callout; print(requirement_callout("EP-04-005", "EP-04-018", "EP-04-019", "EP-04-006", "EP-04-007", "EP-04-008", "EP-04-020"))
```

Outside these two default paths, the protocol recommends that participants accept or reject embargo proposals explicitly, within the period their disclosure policy defines or 14 days, whichever is shorter.

```python exec="true" idprefix=""
from vultron.metadata.specs.docs_render import requirement_callout; print(requirement_callout("VP-06-004"))
```

### 7.3 Relationship to Embargo Consent

The two machines answer different questions.
Embargo Management says whether the *case* has an embargo.
Embargo consent ([§9 Participant Embargo Consent (PEC) State Machine](tracking-models.md#9-participant-embargo-consent-pec-state-machine-n)) says whether a given *participant* has agreed to a given embargo.
Neither machine determines the other, so both are needed.

Both read the same register.
A participant has one consent row per register entry.
Whether the participant is a signatory or has lapsed is read from its rows and the register, not stored ([§9.3 Signatory and Lapsed](tracking-models.md#93-signatory-and-lapsed)).
Two register steps change who is bound.
Only one of them writes rows:

- **Activating a revision that ends later than the terms it replaces** binds only participants that agreed to the revision.
  A signatory to the replaced terms that has not agreed to the revision has lapsed.
  Its agreement covered the previous, shorter terms.
  A revision that ends no later than the terms it replaces carries every signatory over.
  The step writes a `CARRY_OVER` on the row of each signatory for the revision.
  Proposing a revision changes no one's consent to the embargo in force.
- **Terminating the embargo** leaves no entry `ACTIVE`, so nobody is a signatory and nobody has lapsed.
  The termination writes no consent row, and every row for a final entry is frozen as it stood.

```python exec="true" idprefix=""
from vultron.metadata.specs.docs_render import requirement_callout; print(requirement_callout("EP-05-001", "EP-05-003", "EP-05-002", "MSM-07-006", "MSM-07-025"))
```

[§11.2 Embargo Revision and Termination Cascades](interactions.md#112-embargo-revision-and-termination-cascades) specifies both cascades.

!!! info "See also"
    - [Embargo Management Process Model](../../topics/process_models/em/index.md)
    - [Negotiating Embargoes](../../topics/process_models/em/negotiating.md)
    - [Early Termination](../../topics/process_models/em/early_termination.md)

---
