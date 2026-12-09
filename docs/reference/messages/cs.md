---
stakeholder_type: [platform-developer]
level: 400
page_type: reference
subject: protocol
description: >
  Wire activities for the Case State message types CV, CF, CD, CP, CX, CA, CK, and CE.
---

# Case State (CS) Messages

The CS shorthands announce case-state events. Their wire vocabulary splits along
a scope boundary that the "case state" name obscures:

- **`V`, `F`, `D` are participant-scoped** — one per (actor × case). They ride
  `as_ParticipantStatus` (`vfState` and `dState`) on
  `Add(ParticipantStatus, target=<participant>/statuses)`.
- **`P`, `X`, `A` are case-scoped** — one per case, in the `pxaState` field of `as_CaseStatus`.
  A participant reports them in the case status its own `Add(ParticipantStatus, target=<participant>/statuses)` embeds.
  Only the CASE_MANAGER sends `Add(CaseStatus, target=<case>/statuses)`, to participants, as its record of the value it adopted, and a receiver refuses one from any other sender (RSH-04-001, RSH-04-005).

There are **no case-level `V`/`F`/`D` states**. A case-level status cannot
express *which* vendor became aware or ready, which is the purpose of the V/F/D
dimensions in multi-party CVD; those dimensions are always participant-specific
(ADR-0075). `vfState` and `dState` are absent for participants that are neither
Vendor nor Deployer.

The `Add` carries the new status object inline.
Its `target` is the status history the status joins, and its `context` is the case ([ADR-0204](../../adr/0204-the-case-ledger-and-status-histories-are-named-ordered-collections.md)).
Each participant's statuses are `<participant>/statuses`, and the case's are `<case>/statuses`.
Each history is an `OrderedCollection` that has an identity only: no route serves it.
A status is never updated, so the newest item in a history is the current status.
In the occasion tables, the history shows as `target=OrderedCollection` and the case as `context=VulnerabilityCase`.
The protocol names one form for each: `Add(CaseStatus)` brings a case status into the case, and `Add(ParticipantStatus)` brings a participant status into the case ([ADR-0137](../../adr/0137-case-records-are-attached-by-one-message-never-created-first.md)).
A received `Create(CaseStatus)` or `Create(ParticipantStatus)` is not a protocol message, and its receiver must not change the case file because of it (VAM-01-019).
This implementation's inbox refuses either one as an unrecognized activity and changes nothing (VAM-01-017).

## Public-state basis

A case status that raises `P`, `X` or `A` may say why, in its `publicStateBasis` (SDO-03-011, [ADR-0226](../../adr/0226-how-an-embargo-ends-is-judged-by-what-made-it-end-and-a-public-state-claim-states-its-basis.md)).
Each basis is its sender's observation, and any one of them supports its flag.
A status may carry several bases for one flag, such as "I posted it" and "I saw it posted", each with its link, and their `madePublicBy` values are kept side by side (SDO-03-014).
Each basis has these fields:

| Field | Meaning |
|---|---|
| `signal` | The flag it explains: `P`, `X` or `A`. |
| `madePublicBy` | Who made the information public: `SENDER`, `PARTICIPANT`, `OUTSIDE` or `UNKNOWN`. A sender should state it for `P` and `X` (SDO-03-012), and a basis for `P` or `X` that states none reads as `UNKNOWN`. A sender should not state it for `A`, because attacks are observed, not published (SDO-03-013). |
| `madePublicHow` | How the information was made public: `DELIBERATE`, `UNINTENTIONAL` or `UNKNOWN`. It is independent of `madePublicBy`: "who" says whose act it was, and "how" says whether that act meant to publish ([ADR-0236](../../adr/0236-a-public-state-basis-states-whether-it-was-made-public-on-purpose-and-a-publishers-own-deliberate-publication-is-graded-as-its-choice.md)). A sender may state it for `P` and `X` (SDO-03-016), and a basis for `P` or `X` that states none reads as `UNKNOWN` (RSH-09-019). A sender should not state it for `A` (SDO-03-017). |
| `participant` | The actor id of the participant that made it public. A `PARTICIPANT` basis has one, and no other basis does (SDO-03-015). |
| `summary` | Optional. A human account the protocol does not read. |
| `evidence` | Optional. Evidence links, each a `CaseReference` whose Link carries the CVE reference tags as its `rel`, and which states its resource's `visibility`. A sender marks evidence `public_not_disclosing` or `public_disclosing` when its resource is published, and the receiver records it as stated (RSH-09-017). |

The receiver refuses only a basis it cannot read: an unknown `signal`, `madePublicBy` or `madePublicHow` value, or a `participant` named or missing against `madePublicBy` (RSH-09-014).
It records every other basis as stated, and refuses no status for what its bases observe, its "how" included (RSH-09-017, RSH-09-020).
A raised flag with no basis reads as made public by an unknown party, in a way not known (RSH-09-015, RSH-09-019).
What the observations mean is left to the Case Manager or Case Owner.
The measures attribute no breach to a participant: they keep every basis beside the others, as perspectives on one breach (CEH-08-009).
The CASE_MANAGER records the participant status with its bases as received.
The case status it adopts from that report carries the same basis, except that `SENDER` becomes `PARTICIPANT` with the reporter's actor id, so the case status does not read as the CASE_MANAGER's own publication (RSH-09-016, RSH-09-018).
The `madePublicHow` stays as the reporter stated it (RSH-09-021).
Whether the `evidence` becomes the case's own references is the Case Owner's choice (CM-34-012).
The reference implementation adds each one the case does not hold yet, as described in [Add a case reference](case_management.md#add-case-reference-to-case) (CM-34-013, CM-34-014).

```json
"caseStatus": {
  "type": "CaseStatus",
  "pxaState": "PXa",
  "publicStateBasis": [
    {"signal": "P", "madePublicBy": "UNKNOWN", "evidence": []},
    {
      "signal": "X",
      "madePublicBy": "SENDER",
      "madePublicHow": "DELIBERATE",
      "summary": "We published a proof-of-concept exploit.",
      "evidence": [
        {
          "id": "https://vultron.example/cases/1/evidence/2",
          "type": "CaseReference",
          "url": {
            "type": "Link",
            "href": "https://finder.example.org/poc/widget",
            "rel": ["https://certcc.github.io/Vultron/ns/rel/exploit"]
          },
          "visibility": "public_disclosing"
        }
      ]
    }
  ]
}
```

The occasions below show a full status carrying a basis in each example activity.

## Occasions

{% include-markdown "./_occasions/lookup-cs.md" %}

{% include-markdown "./_occasions/sections/public-awareness.md" %}

- **Triggering transition:** p → P (case-scoped).

{% include-markdown "./_occasions/sections/exploit-public.md" %}

- **Triggering transition:** x → X (case-scoped).

{% include-markdown "./_occasions/sections/attacks-observed.md" %}

- **Triggering transition:** a → A (case-scoped).

{% include-markdown "./_occasions/sections/vendor-awareness.md" %}

- **Triggering transition:** vfd → Vfd (participant-scoped).
- **Sender:** a Participant with direct knowledge of the notification.

{% include-markdown "./_occasions/sections/fix-readiness.md" %}

- **Triggering transition:** Vfd → VFd (participant-scoped).

{% include-markdown "./_occasions/sections/fix-deployed.md" %}

- **Triggering transition:** VFd → VFD (participant-scoped, deployer path).

{% include-markdown "./_occasions/sections/participant-public-awareness.md" %}

- **Triggering transition:** p → P (case-scoped, reported in the sender's participant status).

{% include-markdown "./_occasions/sections/participant-exploit-public.md" %}

- **Triggering transition:** x → X (case-scoped, reported in the sender's participant status).

{% include-markdown "./_occasions/sections/participant-attacks-observed.md" %}

- **Triggering transition:** a → A (case-scoped, reported in the sender's participant status).

## Formal messages with no dedicated wire activity

### CK — CS Acknowledgment

- **Protocol role:** Acknowledges receipt of a CS message.
- **Triggering transition:** any valid CS message.
- **Wire activity:** none dedicated. Case-status changes are ledger-replicated,
  so acknowledgment is cumulative and implicit through hash-chain continuity
  ([ADR-0083](../../adr/0083-formal-message-set-and-as2-vocabulary-are-different-shapes.md)).
- **Formal definition:** [Message Types](../formal_protocol/messages.md#cs-message-types).

### CE — CS Error

- **Protocol role:** Indicates a Participant received an unexpected CS message.
- **Triggering transition:** any unexpected CS message.
- **Wire activity:** none dedicated. Faults are conveyed by
  `Create(ProcessingFault)`, `as:Reject`, or `Add(Note)`, partitioned by
  failure mode
  ([ADR-0083](../../adr/0083-formal-message-set-and-as2-vocabulary-are-different-shapes.md)).
- **Formal definition:** [Message Types](../formal_protocol/messages.md#cs-message-types).
