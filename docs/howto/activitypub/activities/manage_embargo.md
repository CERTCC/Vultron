---
stakeholder_type: [platform-developer]
level: 400
page_type: how-to
subject: protocol
---

# How to Revise or Terminate an Embargo

Use this guide once a case already has an active embargo.
A revision runs the same propose, accept, or reject cycle that established the embargo.
A termination ends the embargo outright.
You finish with the case at Embargo Management (EM) state `EM.ACTIVE` under new terms, or at `EM.EXITED`.
A participant that no longer wants to be bound by the embargo can also withdraw from it.
A withdrawal does not change the EM state of the case.

---

## Prerequisites

{% include-markdown "./_demo_prerequisites.md" %}

- A case at `EM.ACTIVE`.
  See [How to Establish an Embargo](establish_embargo.md).
- The Case Owner role, for activating a revision or terminating the embargo.
  Any participant can propose a revision.

!!! note "Embargo Management is a model of its own"

    The Vultron protocol gives much detail about [Embargo Management](../../../topics/process_models/em/index.md) and about how the protocol expects participants to interact with embargoes.
    Read that section before designing embargo behavior.

---

## The exchange

The flowchart below extends the establishment flow with the moves available once an embargo is active.
The `Terminate?` branch is where an active embargo ends.
The `Propose?` branch is where an active embargo changes.

```mermaid
---
title: Revising or Terminating an Active Embargo
---
flowchart TB
    subgraph as:Invite
        EmProposeEmbargo["Embargo Proposal (EP) / Embargo Revision Proposal (EV)<br/>Invite(EmbargoEvent)"]
    end
    subgraph participant answers
        EmAcceptEmbargo["Agree to the revision<br/>Accept(Invite(EmbargoEvent))"]
        EmRejectEmbargo["Refuse the revision<br/>Reject(Invite(EmbargoEvent))"]
    end
    subgraph Case Owner decides
        ActivateEmbargo["Embargo Revision Acceptance (EC)<br/>Update(EmbargoEvent{status: ACTIVE})"]
        RejectEmbargoProposal["Embargo Revision Rejection (EJ)<br/>Update(EmbargoEvent{status: REJECTED})"]
    end
    subgraph as:Update
        TerminateEmbargoOnCase["Embargo Termination (ET)<br/>Update(EmbargoEvent{status: TERMINATED})"]
    end
    subgraph as:Announce
        AnnounceEmbargoTermination["The CASE_MANAGER announces the end<br/>Announce(Update(EmbargoEvent{status: TERMINATED}))"]
    end
    start([Start]) --> t{Terminate?}
    t -->|n| p{Propose?}
    p -->|y| EmProposeEmbargo
    p -->|n| t
    EmProposeEmbargo --> EmAcceptEmbargo
    EmProposeEmbargo --> EmRejectEmbargo
    EmAcceptEmbargo --> d{Owner activates?}
    EmRejectEmbargo --> d
    d -->|y| ActivateEmbargo
    d -->|n| RejectEmbargoProposal
    ActivateEmbargo --> t
    RejectEmbargoProposal --> t
    t -->|y| TerminateEmbargoOnCase
    TerminateEmbargoOnCase --> AnnounceEmbargoTermination
    AnnounceEmbargoTermination --> exited([EM.EXITED])
```

---

## Revise the terms

Embargo Revision Proposal (EV) is implemented in ActivityStreams as `Invite(EmbargoEvent)`.
An initial proposal, Embargo Proposal (EP), uses the same activity.

1. Send `Invite(EmbargoEvent)` to the CASE_MANAGER, with the revised `EmbargoEvent` as its `object` and the CASE_MANAGER as its `target`.
   The case moves to `EM.REVISE`.

    {% include-markdown "../../../reference/messages/_occasions/embeds/embargo-revision-proposal.md" %}

2. Each participant answers with Agree to an embargo revision, `Accept(Invite(EmbargoEvent))`, or Refuse an embargo revision, `Reject(Invite(EmbargoEvent))`.
   Either answer records only the consent of that participant to the revision, so it carries no protocol shorthand.
   This rule also applies to an answer from the Case Owner.
   The active embargo does not change.

    {% include-markdown "../../../reference/messages/_occasions/embeds/agree-to-embargo-revision.md" %}

    {% include-markdown "../../../reference/messages/_occasions/embeds/refuse-embargo-revision.md" %}

3. When you judge that the revision has carried, send Embargo Revision Acceptance (EC), `Update(EmbargoEvent{status: ACTIVE})`, as Case Owner, with the revised `EmbargoEvent` as its `object`, its `status` set to `ACTIVE`, and the case as its `context`.
   Keep the terms of the revision as proposed, because the CASE_MANAGER refuses an `Update` that changes a term.
   Name the proposer's own `Invite(EmbargoEvent)` for the revision in `inReplyTo`.
   The CASE_MANAGER refuses an `Update` whose `inReplyTo` is missing or names no Invite of the revision (MSM-07-040).
   The revision replaces the active embargo.
   Your own consent to the revision is recorded too.
   If the revision ends no later than the embargo it replaces, every participant that agreed to the old terms is bound by the new ones too.

    {% include-markdown "../../../reference/messages/_occasions/embeds/embargo-revision-acceptance.md" %}

   If the revision ends no later than the embargo it replaces, the CASE_MANAGER announces your `Update` to each signatory the ledger no longer reaches, such as a removed participant (CM-31-030).
   Such a signatory takes the change from that announcement.

    {% include-markdown "../../../reference/messages/_occasions/embeds/announce-embargo-revision.md" %}

A revision uses the same activities as an initial proposal.
The receiver uses the EM state of the case to distinguish a revision from an initial proposal.
A proposal that arrives while the embargo is active is a revision (MSM-02).

To keep the current terms, send Embargo Revision Rejection (EJ), `Update(EmbargoEvent{status: REJECTED})`, with the same `context` and `inReplyTo` as Case Owner instead.
The case returns to `EM.ACTIVE` under the original terms.
The consent of every participant stays the same.
The embargo does not lapse because a revision failed.
One exception applies: if the case is public, an exploit is public, or attacks are observed when you reject the last open revision, the CASE_MANAGER also ends the embargo in the same act (EMB-04-002; for observed attacks, RSH-03-007).

{% include-markdown "../../../reference/messages/_occasions/embeds/embargo-revision-rejection.md" %}

---

## Terminate the embargo

Embargo Termination (ET) is implemented in ActivityStreams as `Update(EmbargoEvent{status: TERMINATED, termination})[context=VulnerabilityCase]`.

Send an `Update` whose `object` is the embargo in force, inline, with its terms unchanged and its `status` set to `TERMINATED`.
Name the case in `context`.
The case moves to `EM.EXITED`, with immediate effect.

Set the embargo's `termination` to say why the embargo ends.
The `termination` must have a `cause`.
Set the `cause`'s `kind` to one of these:

- `END_TIME_REACHED`, with no detail, after its end time has passed.
  A receiver refuses an `END_TIME_REACHED` that is sent before the end time.
- `FIX_READY`, with `vendors` listing the actor IDs of the Vendors whose readiness made the quorum, each once.
- `FIX_DEPLOYED`, with no detail.
- `OTHER`, with no detail.
  Give the account in `summary`.

Every cause except `END_TIME_REACHED` ends the embargo before its end time.
A receiver refuses an `Update` whose `termination` has no `cause`.
Do not put a reason in the activity's `content` or `summary`: the protocol does not read them.
If you want a human-readable account, put it in the `termination`'s `summary`.
The protocol does not read that `summary` either.
The `termination` names no act: your `Update` is what ends the embargo.
If another act caused your `Update`, name that act in the `Update`'s `inReplyTo`.

The CASE_MANAGER records the cause as you give it.
If you end the embargo with the `terminate-embargo` trigger, give the cause as `cause` in the request body.
Use the same `kind` and detail.
A request with no `cause` is sent with an `OTHER` cause.
The trigger refuses a `THREAT_SIGNAL` cause.
A receiver refuses an `Update` with an unknown `kind` or a missing or malformed detail.

Do not use `THREAT_SIGNAL`.
The CASE_MANAGER refuses `THREAT_SIGNAL` on every termination `Update` except its own.
To end the embargo because the vulnerability is public, an exploit is public or attacks are observed, send a case status update setting `P`, `X` or `A` instead.
The CASE_MANAGER then ends the embargo itself, with a `THREAT_SIGNAL` cause naming the signals the case carries.

{% include-markdown "../../../reference/messages/_occasions/embeds/embargo-termination.md" %}

Only the CASE_MANAGER changes the case's EM state (EP-09-008).
If you are the Case Owner and not the CASE_MANAGER, address the `Update` to the CASE_MANAGER.
The CASE_MANAGER admits your `Update` as the ledger entry, or refuses it with a refusal notice.
It sends no `Accept` and no `Update` of its own (ADR-0199).
If you are the CASE_MANAGER, address the `Update` to nobody: you commit it to the case ledger yourself.

The CASE_MANAGER commits the termination to the case ledger and sends the entry to every participant.
Your own copy of the case moves to `EM.EXITED` when the CASE_MANAGER's ledger entry for the termination reaches you.
Your copy does not move when you send.

After the termination commits, the CASE_MANAGER sends `Announce(Update(EmbargoEvent{status: TERMINATED}))`, with the ledgered `Update` inline (EMB-19-001, ADR-0212).
It sends this announcement to every active participant and to every signatory the ledger no longer reaches, such as a removed participant or a Closed Participant (EMB-19-003, CM-31-009).
It never sends the announcement to itself.
It sends the announcement on every termination, the end time included.
A participant that the ledger still reaches takes the end from the ledger entry and changes nothing when the announcement arrives.
A signatory that the ledger no longer reaches applies the end from the announcement (CM-31-010).

{% include-markdown "../../../reference/messages/_occasions/embeds/announce-embargo-termination.md" %}

!!! warning "Termination is not a revision"

    `Update(EmbargoEvent{status: TERMINATED})` ends the embargo now.
    It does not propose a shorter embargo.
    If you want the embargo to end sooner but still exist, propose a revision with an earlier end time.

An embargo also terminates when the case reaches public awareness.
See [Early Termination](../../../topics/process_models/em/early_termination.md).

### End the embargo at its end time

You do not need to send anything when the end time passes.
The CASE_MANAGER ends the embargo with the cause `END_TIME_REACHED` the next time it handles the case.
To end the embargo on time without that wait, have the CASE_MANAGER call the `terminate-embargo` trigger with `cause` set to `{"kind": "END_TIME_REACHED"}`, for example from a [Sentinel](../../../reference/glossary.md) that watches embargo timers.
If the embargo has already ended, the trigger answers with no activity and commits nothing.

---

## Withdraw from the embargo

A participant bound by the active embargo can stop complying with it at any time (VP-13-017).
Withdrawal is implemented in ActivityStreams as `Leave(EmbargoEvent)`, with the embargo in force as its `object` and the case as its `context` (MSM-07-010).
A withdrawal is not an answer to an Invite, so you do not need an `Invite(EmbargoEvent)` to withdraw.
A Reporter whose consent was recorded when the case was created can withdraw too.

1. Call `withdraw-embargo` with the case's ID.
   The trigger reads the embargo in force from your copy of the case.
2. The trigger sends `Leave(EmbargoEvent)` to the CASE_MANAGER.
   The CASE_MANAGER marks your consent row for the embargo in force `DECLINED`.
   It also marks `DECLINED` every row that you had marked `AGREED` for an open revision.
   The reason is that each open revision replaces the embargo that you left.
   The CASE_MANAGER commits the withdrawal to the case ledger.
   Then it commits each consent row that it declines as a separate entry.
   Your own copy of the case changes when those entries reach you.

{% include-markdown "../../../reference/messages/_occasions/embeds/embargo-withdrawal.md" %}

The embargo stays in force for every other participant, and the case's EM state does not move.
You are no longer bound by the embargo.
The CASE_MANAGER therefore stops sending you case content until the embargo ends, or until you are invited to it again and agree (CM-10-005).

The trigger refuses the withdrawal in three cases:

- No embargo is in force.
- Your consent row for the embargo in force is not `AGREED`.
  To refuse terms that you never agreed to, reject the Invite instead (see [How to Establish an Embargo](establish_embargo.md#answer-an-embargo-already-in-force)).
- You are the Case Owner.
  A Case Owner ends an embargo by terminating it, as the previous section shows.

!!! warning "A Reject never withdraws"

    `Reject(Invite(EmbargoEvent))` refuses terms.
    It is not a way to leave an embargo that you agreed to.
    A `Reject` of the embargo in force from an `AGREED` row is refused.
    A `reject-embargo` with no `proposal_id` rejects an open revision, and your consent to the embargo in force stays `AGREED` (MSM-07-015).

---

## Verify

| What you sent | What to confirm |
|---|---|
| `Invite(EmbargoEvent)` on an active embargo | The case `em_state` is `REVISE`. |
| `Update(EmbargoEvent{status: ACTIVE})`, as Case Owner | The case `em_state` is `ACTIVE` and the active embargo carries the new terms. |
| `Update(EmbargoEvent{status: REJECTED})`, as Case Owner | The case `em_state` is `ACTIVE` and the terms are unchanged. |
| `Reject(Invite(EmbargoEvent))` on a revision | Your consent row for the revision is `DECLINED`. The case `em_state` is still `REVISE`. |
| `Update(EmbargoEvent{status: TERMINATED})` | Once the CASE_MANAGER's ledger entry arrives, the case `em_state` is `EXITED` and no embargo is active. |
| `Leave(EmbargoEvent)` | Once the CASE_MANAGER's ledger entry arrives, your consent row for the embargo in force is `DECLINED`. The case `em_state` does not change. |

---

## See it end to end

!!! example "Try it: `vultron-demo manage-embargo`"

    {% include-markdown "./_demo_manage_embargo.md" %}

    Or with Docker Compose:

    ```bash
    DEMO=manage-embargo docker compose -f docker/docker-compose.yml run --rm demo
    ```

    The scenario runs an activate-then-terminate path and a reject-then-repropose path.

---

## Further reading

- [Embargo Management (EM) Messages](../../../reference/messages/em.md) — the wire format and a rendered example for each activity above, and the state-context rule that distinguishes a revision from a proposal
- [Embargo Management](../../../topics/process_models/em/index.md) — the state machine these activities drive
- [Participant Embargo Consent](../../../topics/behavior_logic/use-cases/embargo-lifecycle.md#which-messages-move-consent) ([§9 Participant Embargo Consent (PEC) State Machine in the specification](../../../reference/vultron-spec/tracking-models.md#9-participant-embargo-consent-pec-state-machine-n)) — how each participant's own commitment is tracked alongside the case EM state
- [Trigger API Reference](../../../reference/trigger-api.md#embargo-management) — request schema and endpoint details for `propose-embargo-revision`, `terminate-embargo` and `withdraw-embargo`
