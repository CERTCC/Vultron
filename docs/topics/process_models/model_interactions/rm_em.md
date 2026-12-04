---
stakeholder_type: [cvd-practitioner, platform-developer]
level: 300
page_type: explanation
subject: protocol
description: >
  When embargoes are negotiated relative to report validation and prioritization, and what report closure means while an embargo is active.
---

# Interactions Between the RM and EM Models

{% include-markdown "../../../includes/specification_governs.md" %}

This page lists the constraints on how the [Report Management (RM)](../rm/index.md) and [Embargo Management (EM)](../em/index.md) processes interact.
The RM process is specific to each Participant.
The EM process is global to the case.
For this reason, most constraints describe which RM states a Participant should be in when it takes part in an EM transition.

Formulas on this page use $q^{rm}$ for the RM state of a Participant and $q^{em}$ for the EM state of the case.
The formulas use the single-letter state abbreviations from each model.
The [RM process model](../rm/index.md#rm-states) introduces the RM abbreviations.
The [EM formal model](../em/formal_model.md#em-states) defines the EM abbreviations.
You do not need the rest of the EM formal model to read this page.

For how an embargo runs from start to finish, see the [Embargo Lifecycle](../../behavior_logic/use-cases/embargo-lifecycle.md) explanation.

## Start Embargo Negotiations As Early as Possible

A Sender often wants to know the embargo terms *before* it sends a report.
The protocol serves that need, but not by running the EM process ahead of the report.
The EM process is *per case*, so before a case exists there is no EM state machine for a transition to occur in.

Two mechanisms give the Sender what they need instead:

1. **Read the Recipient's published default.**
   A Report Recipient's published default embargo is a [standing proposal](../em/defaults.md#embargoes-are-active-at-case-creation).
   A Sender that reads this default knows the terms in advance, with no exchange at all.
   If the Recipient has published nothing, the short [protocol default](../em/defaults.md#no-defaults-no-proposals-the-protocol-default) applies.
   The Sender then still knows the floor.

2. **State terms with the report.**
   A Sender proposes its own terms by including a proposed embargo with the report submission.
   If the two sets of terms differ, the [shortest proposal wins](../em/defaults.md#rationale-for-accepting-the-shortest-proposed-embargo) and the longer one becomes a proposed revision.
   Agreement thus occurs at case creation, not in a negotiation before it.

!!! note ""

    The [EM](../em/index.md) process SHALL NOT begin before a case exists.
    A Sender that wishes to fix terms before sharing a report SHALL either rely on the Recipient's published default embargo or include a proposed embargo with the report submission.

!!! info "This Guidance Changed"

    Earlier versions of this page let the EM process begin before the Sender sent the report to a potential Participant ($q^{rm} \in S$).
    The first step was the _propose_ transition $q^{em} \in N \xrightarrow{p} P$.
    [ADR-0096: A Protocol Default Embargo Replaces the Pre-Case Phase](../../../adr/0096-protocol-default-embargo.md) withdrew that.

    The **motivation** was sound, and the sections above keep it.
    A Participant may want to ensure acceptable embargo terms before it shares a report with a potential recipient.

    The **mechanism** was not.
    EM is a global per-case state machine.
    A $N \xrightarrow{p} P$ transition before any case exists therefore names a machine instance that cannot exist.
    The two mechanisms above deliver the same assurance without a pre-case phase.

!!! note ""

    The [EM](../em/index.md) process SHALL begin when a recipient reaches RM _Received_ ($q^{rm} \in R$), because that is when the case exists.
    For an embargo-eligible case, this requirement is not merely a SHOULD.
    An embargo is established at case creation, from the Recipient's published default, the Sender's proposal, or the [protocol default](../em/defaults.md#no-defaults-no-proposals-the-protocol-default).

The diagram below shows the EM process beginning when the case is created.

```mermaid
---
title: EM Begins at Case Creation
---
stateDiagram-v2
    direction LR
    state RM {
        Received
    }
    state EM {
        None --> Proposed : propose
        Proposed --> Active : accept
    }
    RM --> EM : begin at<br/>case creation
```

The protocol applies the *propose* and *accept* transitions above atomically at case creation.
The intermediate *Proposed* state is never externally observable ([EP-04-002](../em/defaults.md#why-active-and-not-proposed)).

## Negotiate Embargoes for Active Reports

Because an embargo-eligible case already starts with an *Active* embargo, later proposals are revisions ($q^{em} \in A \xrightarrow{p} R$).
A case still at EM *None* after creation was not embargo-eligible.
No embargo may be proposed for that case while it is still not embargo-eligible (VP-06-001).
A proposal from *None* ($q^{em} \in N \xrightarrow{p} P$) would need a case at *None* to become embargo-eligible after creation.
Nothing in the protocol does that today ([ADR-0096](../../../adr/0096-protocol-default-embargo.md)).

The constraints below apply to either kind of proposal.
The diagrams show the *None* to *Proposed* step.
Every rule on this page that mentions EM *Proposed* governs only that later step.
The case-creation traversal never rests in *Proposed*, so no Participant can observe the case in that state or act on it there (EP-04-002).

!!! note ""

    A Participant MAY propose embargo terms in any of the active RM states ($q^{rm} \in \{ R,V,A \}$).

The first diagram shows the active RM states, from which proposing is allowed.

```mermaid
---
title: Proposing From an Active RM State
---
stateDiagram-v2
    direction LR
    state RM {
        Received
        Valid
        Accepted
    }
    state EM {
        None --> Proposed : propose
    }
    RM --> EM : ok to<br/>proceed
```

!!! note ""

    A Participant SHOULD NOT propose embargo terms from an inactive RM state ($q^{rm} \in \{ I,D,C \}$).

The second diagram shows the inactive RM states, from which proposing should be avoided.

```mermaid
---
title: Proposing From an Inactive RM State
---
stateDiagram-v2
    direction LR
    state RM {
        Invalid
        Deferred
        Closed
    }
    state EM {
        None --> Proposed : propose
    }
    RM --> EM : avoid
```

The [RM state subsets](../rm/formal_model.md#rm-state-subsets) define the active and inactive sets.

## Negotiate Embargoes Through Validation and Prioritization

!!! note ""

    Embargo Management MAY run in parallel to validation ($q^{rm} \in \{R,I\} \xrightarrow{\{v,i\}} \{V,I\}$) and prioritization ($q^{rm} \in V \xrightarrow{\{a,d\}} \{A,D\}$) activities.

## Renegotiate Embargoes While Reports Are Valid Yet Unclosed

!!! note ""

    EM revision proposals ($q^{em} \in A \xrightarrow{p} R$) and acceptance or rejection of those proposals (${q^{em} \in R \xrightarrow{\{a,r\}} A}$) MAY occur during any of the [valid yet unclosed](../rm/formal_model.md#rm-state-subsets) RM states (${q^{rm} \in \{ V,A,D \} }$).

The diagram below shows the revision cycle running while the report is valid yet unclosed.
Accepting a revision returns the case to *Active* under the new terms.
Rejecting a revision normally keeps the prior terms in force and returns to *Active*.

Sometimes the CS is already public, or its exploit public, when the Case Owner rejects the last open revision.
In that condition, the CASE_MANAGER follows the rejection with a termination in the same act.
EM then ends in *eXited*, not in *Active* (MSM-07-032, EMB-04-002).
With only attacks observed, the general rule applies: the embargo should end (VP-09-003), and the reference implementation ends it.

```mermaid
---
title: Revising an Embargo While the Report Is Valid Yet Unclosed
---
stateDiagram-v2
    direction LR
    state RM {
        Valid
        Accepted
        Deferred
    }
    state EM {
        Revise --> Active : accept
        Revise --> Active : reject
        Active --> Revise : propose
    }
    RM --> EM : ok to<br/>proceed
```

## Avoid Embargoes for Invalid Reports

!!! note ""

    A Participant in RM _Invalid_ ($q^{rm} \in I$) SHOULD NOT propose embargo terms.

The diagram below shows the proposal to avoid.

```mermaid
---
title: Avoid Proposing From RM Invalid
---
stateDiagram-v2
    direction LR
    state RM {
        Invalid
    }
    state EM {
        None --> Proposed : propose
    }
    RM --> EM : avoid
```

## ...but Don't Lose Momentum if Validation Is Pending

!!! note ""

    Outstanding embargo negotiations ($q^{em} \in P \xrightarrow{\{r,p\}} \{N,P\}$) MAY continue in RM _Invalid_ ($q^{rm} \in I$), for example if additional information is expected that may promote the report from _Invalid_ to _Valid_ ($q^{rm} \in I \xrightarrow{v} V$).

As noted [above](#negotiate-embargoes-for-active-reports), nothing produces an outstanding proposal in *Proposed* at present.
This rule would therefore govern only a case at *None* that later became embargo-eligible.
The diagram below shows an outstanding proposal that can still be superseded or rejected while the report waits in *Invalid*.

```mermaid
---
title: Continuing an Outstanding Negotiation From RM Invalid
---
stateDiagram-v2
    direction LR
    state RM {
        Invalid --> Valid: (anticipated)
    }
    state EM {
        Proposed --> Proposed : propose
        Proposed --> None : reject
    }
    RM --> EM : ok to<br/>proceed
```

## Only Accept Embargoes for Possibly Valid Yet Unclosed Reports

!!! note ""

    Embargo Management MAY proceed from EM _Proposed_ to EM _Active_ ($q^{em} \in P \xrightarrow{a} A$) when RM is neither _Invalid_ nor _Closed_ ($q^{rm} \in \{R,V,A,D\}$).

As above, this rule covers the acceptance of a proposal made after case creation.
The case-creation acceptance is atomic.
At that point the Case Owner is in RM *Received*, which this rule allows anyway.
The diagram below shows the RM states from which accepting a proposal is allowed.

```mermaid
---
title: Accepting a Proposal From a Potentially Valid Yet Unclosed RM State
---
stateDiagram-v2
    direction LR
    state RM {
        Received
        Valid
        Accepted
        Deferred
    }
    state EM {
        Proposed --> Active : accept
    }
    RM --> EM : ok to<br/>proceed
```

!!! note ""

    Embargo Management SHOULD NOT proceed from EM _Proposed_ to EM _Active_ when RM is _Invalid_ or _Closed_ ($q^{rm} \in \{I,C\}$).

The diagram below shows the RM states from which accepting a proposal should be avoided.

```mermaid
---
title: Avoid Accepting a Proposal From RM Invalid or Closed
---
stateDiagram-v2
    direction LR
    state RM {
        Invalid
        Closed
    }
    state EM {
        Proposed --> Active : accept
    }
    RM --> EM : avoid
```

!!! note ""

    Embargo Management MAY proceed from EM _Proposed_ to EM _None_ ($q^{em} \in P \xrightarrow{r} N$) when RM is _Invalid_ or _Closed_.

The diagram below shows rejection as the allowed outcome from those states.

```mermaid
---
title: Rejecting a Proposal From RM Invalid or Closed
---
stateDiagram-v2
    direction LR
    state RM {
        Invalid
        Closed
    }
    state EM {
        Proposed --> None : reject
    }
    RM --> EM : ok to<br/>proceed
```

## Report Closure, Deferral, and Active Embargoes

The RM process of each Participant can interact with the case-level EM process in several ways.
The sections below describe them.

!!! note ""

    Participants SHOULD NOT close reports ($q^{rm} \in \{R,I,D,A\} \xrightarrow{c} C$) while an embargo is active ($q^{em} \in \{ A,R \}$).

The diagram below shows the closures to avoid while the embargo is *Active* or being revised.

```mermaid
---
title: Avoid Closing a Report During an Active Embargo
---
stateDiagram-v2
    direction LR
    state RM {
        Received --> Closed: close
        Invalid --> Closed: close
        Deferred --> Closed: close
        Accepted --> Closed: close
    }
    state EM {
        Active
        Revise
    }
    EM --> RM : avoid
```

Instead,

!!! note ""

    Reports with no further tasks SHOULD be held in either _Deferred_ or _Invalid_ (${q^{rm} \in \{ D,I\}}$), depending on the report validity status, until the embargo has terminated (${q^{em} \in X}$).

This hold lets Participants stop work on a report but still maintain their participation in an extant embargo.
Even so,

!!! note ""

    Participants who choose to close a report ($q^{rm} \in \{R,I,D,A\} \xrightarrow{c} C$) while an embargo remains in force ($q^{em} \in \{A,R\}$) SHOULD communicate their intent to either continue to adhere to the embargo or terminate their compliance with it.

Report closure or deferral alone does not terminate an embargo.

!!! note ""

    A Participant's closure or deferral ($q^{rm} \in \{C,D\}$) of a report while an embargo remains active ($q^{em} \in \{A,R\}$) and while other Participants remain engaged ($q^{rm} \in \{R,V,A\}$) SHALL NOT automatically terminate the embargo.

The diagram below shows that the RM closures do not imply the EM *terminate* transition.

```mermaid
---
title: Report Closure Does Not Terminate the Embargo
---
stateDiagram-v2
    direction LR
    state RM {
        Received --> Closed: close
        Invalid --> Closed: close
        Deferred --> Closed: close
        Accepted --> Closed: close
    }
    state EM {
        Active --> eXited: terminate
        Revise --> eXited: terminate
    }
    RM --> EM : does not imply
```

The protocol expects Participants to continue to adhere to the embargo until the embargo is explicitly terminated.
However,

!!! note ""

    Participants MAY choose to terminate their compliance with an embargo at any time.

This choice is usually an undesirable development.
The Participant must still tell the other Participants about this choice.
The other Participants can then decide whether the extant embargo is still viable.

!!! note ""

    Any changes to a Participant's intention to adhere to an active embargo SHOULD be communicated in addition to any necessary notifications regarding RM or EM state changes.

!!! note ""

    Upon receipt of a Participant's notification of intent to end their compliance with an embargo, other Participants MAY choose to terminate the embargo.

### Closing a Case While an Embargo Is Active

The RM process is specific to each Participant, but the EM process is global to the case.
One Participant's closure therefore leaves the shared embargo in force for everyone else ([VP-13](../../../reference/vultron-spec/requirements/vultron-protocol.md#protocol-vp-13)).

The [Case Owner](../../../reference/glossary.md#cvd-roles-and-participants) is different, because the Case Owner's departure closes the case for every Participant.
While the embargo is *Active* or being revised, the [CASE_MANAGER](../../../reference/glossary.md#cvd-roles-and-participants) refuses the Case Owner's request to leave.
The case then stays open with the embargo in force ([CM-23](../../../reference/vultron-spec/requirements/case-management.md#protocol-cm-23)).
The Case Owner terminates the embargo first, for example once the vulnerability is public, and then leaves.
[Close your participation](../../../howto/activitypub/activities/manage_case.md#close-your-participation) in the case-management how-to shows the messages involved.
