---
stakeholder_type: [platform-developer]
level: 400
page_type: how-to
subject: protocol
---

# How to Advance a Case Through Report Management

Use this guide to move your own Report Management (RM) state through the case lifecycle: engage a case, defer it, re-engage it, and close it.
RM state is per participant, so every step here reports your own position and never anyone else's.
You finish at `RM.CLOSED`, with each transition recorded on the case ledger.

---

## Prerequisites

{% include-markdown "./_demo_prerequisites.md" %}

- A report you have received, or a case you are seated on.
- Your own participant record on the case.
  Engaging and deferring are decisions about your participation, not judgments about the report.

---

## The state ladder

The flowchart below places each activity in the RM state it produces.
Read it as the set of moves available from wherever you are now.

```mermaid
---
title: Report Management Moves and the States They Produce
---
flowchart TB
    subgraph RM:RECEIVED
        subgraph as:Offer
            RmSubmitReport["Report Submission (RS)<br/>Offer(VulnerabilityReport)"]
        end
    end
    subgraph RM:VALID
        subgraph as:Accept
            RmValidateReport["Report Valid (RV)<br/>Accept(Offer(VulnerabilityReport))"]
        end
        subgraph as:Create
            CreateCase["Create Case<br/>Create(VulnerabilityCase)"]
        end
    end
    subgraph RM:INVALID
        subgraph as:TentativeReject
            RmInvalidateReport["Report Invalid (RI)<br/>TentativeReject(Offer(VulnerabilityReport))"]
        end
    end
    subgraph RM:ACCEPTED
        subgraph as:Join
            RmEngageCase["Report/Case Accepted (RA)<br/>Join(VulnerabilityCase)"]
        end
    end
    subgraph RM:DEFERRED
        subgraph as:Ignore
            RmDeferCase["Report/Case Deferred (RD)<br/>Ignore(VulnerabilityCase)"]
        end
    end
    subgraph RM:CLOSED
        subgraph as:Leave
            RmCloseCase["Close Case<br/>Leave(VulnerabilityCase)"]
        end
        subgraph as:Reject
            RmCloseReport["Report Closed (RC)<br/>Reject(Offer(VulnerabilityReport))"]
        end
    end

    d{Done?}
    c{Close?}
    p{Priority?}
    v{Valid?}
    start([Start])
    start --> RmSubmitReport
    RmSubmitReport --> v
    v -->|y| RmValidateReport
    v -->|n| RmInvalidateReport
    RmInvalidateReport --> c
    c -->|y| RmCloseReport
    RmValidateReport --> CreateCase
    CreateCase --> p
    p -->|act| RmEngageCase
    d -->|n| p
    p -->|defer| RmDeferCase
    RmEngageCase --> d
    RmDeferCase --> d
    c -->|n| v
    d -->|y| RmCloseCase
```

---

## Engage or defer a valid report

Once the report is at `RM.VALID` and a case exists, prioritize it and take one of two moves.

- If you intend to work the case now, send Report/Case Accepted (RA), implemented in ActivityStreams as `Join(VulnerabilityCase)`.
  You are joining the case.
  Your RM state becomes `ACCEPTED` as a result of joining, not as a separate claim about the report.

    {% include-markdown "../../../reference/messages/_occasions/embeds/report-accepted.md" %}

- If you intend to work it later, send Report/Case Deferred (RD), `Ignore(VulnerabilityCase)`.
  Deferring is likewise a decision about the case, and your RM state becomes `DEFERRED` as a result (MSM-01-004, MSM-01-005).

    {% include-markdown "../../../reference/messages/_occasions/embeds/report-deferred.md" %}

Deferring is reversible.
To re-engage a deferred case, send the same `Join(VulnerabilityCase)` activity that you would have sent the first time.
There is no separate re-engagement activity, and the earlier deferral stays part of the case history.

---

## Close your participation

Pick the closure activity that matches what exists.

- If a case exists, send `Leave(VulnerabilityCase)`.
  The formal message set has no name for this closure, even though ADR-0050 makes it the canonical one.
  The `leave-case` trigger sends it for you, after running your pre-close integration step.

    {% include-markdown "../../../reference/messages/_occasions/embeds/close-case.md" %}

- If the report was invalidated before any case was created, send Report Closed (RC), `Reject(Offer(VulnerabilityReport))`.

    {% include-markdown "../../../reference/messages/_occasions/embeds/report-closed.md" %}

`RM.CLOSED` is terminal (ADR-0085).
There is no rejoin, so send the closure only when you are finished with the case.

Your own RM state does not change when you send the closure.
The CASE_MANAGER records the `Leave`.
Then it records each step that moves you to `RM.CLOSED` as its own ledger entry.
Your replica applies those entries when they arrive (CM-23-023, CM-23-031).
Do not write `RM.CLOSED` to your own replica in their place.

Those entries are the last case content you receive.
After your closure, the CASE_MANAGER sends you no further ledger entries, case announcements, status broadcasts, or embargo announcements (CM-23-004).
If you are bound by an embargo that later ends early or gets shorter, the CASE_MANAGER still sends you an `Announce` of the act that made that change (CM-31-009, CM-31-030).

What your closure does to the case depends on whether you are the Case Owner.

- If you are **not** the Case Owner, only your own RM state advances to `RM.CLOSED`.
  The case stays open for everyone else (CM-23-030).
- If you **are** the Case Owner, your `Leave(VulnerabilityCase)` closes the case.
  The CASE_MANAGER first expires every embargo Invite that still waits for a reply.
  It records each expiry as its own change to that invitee's consent row, which is now `TIMED_OUT` (CM-23-014).
  It then advances you to `RM.CLOSED`, then itself, and records each step as a status entry (CM-23-002).
  The CASE_MANAGER's own status entry that reaches `RM.CLOSED` is the last entry of the closure: from then on the case is fully closed.
  Every other participant keeps the RM state it already held — closure does not advance bystanders (CM-23-012).
- If you want your departure recorded, leave **before** the Case Owner does (CM-23-015).
  Once the case is fully closed, the CASE_MANAGER records nothing more for it (CM-23-013).
  A `Leave(VulnerabilityCase)` you send after that is refused: nothing is recorded and your RM state on the case ledger stays where it was.
  By default the CASE_MANAGER sends no reply to it.
  A CASE_MANAGER configured with `post_close_reply: refuse` answers it with a `Refuse` of your `Leave` instead.
- The CASE_MANAGER drops any other activity that you send for the case after it is fully closed, such as `Add(Note)`.
  Nothing is recorded, and the CASE_MANAGER never replies, whatever its configuration (ADR-0131).
  Do not wait for a reply to an activity sent after the case has closed.

!!! warning "An owner closure is refused while an embargo is active"

    An active embargo is one whose Embargo Management (EM) state is `ACTIVE` or `REVISE`.
    If you are the Case Owner and the case still holds an active embargo, the CASE_MANAGER refuses your `Leave(VulnerabilityCase)` and answers with a `Refuse` of it.
    It runs no part of the closure sequence (CM-23-011).
    Terminate the embargo first: see [How to Revise or Terminate an Embargo](manage_embargo.md).

---

## Verify

| What you sent | What to confirm |
|---|---|
| `Join(VulnerabilityCase)` | Your participant record shows `rmState` = `ACCEPTED`. |
| `Ignore(VulnerabilityCase)` | Your participant record shows `rmState` = `DEFERRED`. |
| `Leave(VulnerabilityCase)` | Your participant record shows `rmState` = `CLOSED`. Your replica holds no ledger entry after the last entry that records your closure. A Case Owner does not receive the CASE_MANAGER's own closure entries, because it is already closed when the CASE_MANAGER writes them. Those entries are in the CASE_MANAGER's ledger. |
| `Reject(Offer(VulnerabilityReport))` | Your RM state is `CLOSED` and no case was created. |

The CASE_MANAGER commits each transition to the case ledger.
So the same `rmState` should be visible on the replica of every participant that has not closed, not only on your own.
A participant that has already closed does not receive later transitions (CM-23-004).

---

## See it end to end

!!! example "Try it: `vultron-demo manage-case`"

    {% include-markdown "./_demo_manage_case.md" %}

    Or with Docker Compose:

    ```bash
    DEMO=manage-case docker compose -f docker/docker-compose.yml run --rm demo
    ```

    The scenario runs the engage path, the defer-and-re-engage path, and the invalidate path.

---

## Further reading

- [Report Management (RM) Messages](../../../reference/messages/rm.md) — the wire format and a rendered example for each activity above
- [Case Management Messages](../../../reference/messages/case_management.md) — the wire format for `Leave(VulnerabilityCase)`
- [Activity Vocabulary Design](../../../topics/activity_vocabulary_design.md) — why re-engagement is not an `as:Undo`, and why the two closures use different verbs
- [Report Management](../../../topics/process_models/rm/index.md) — the state machine these activities drive
- [Trigger API Reference](../../../reference/trigger-api.md#case-management) — request schema and endpoint details for `create-case`, `engage-case`, `defer-case`, `add-report-to-case`, and `add-object-to-case`
