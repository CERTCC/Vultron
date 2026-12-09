---
source: NOTES-coordination-agents--which-surface-a-question-belongs-on
timestamp: '2026-12-08T18:58:15.867876+00:00'
title: Which Surface a Question Belongs On
type: note
---

**Archived:** 2026-12-08
**Reason:** redundant — every row is stated for readers in the capability-model docs page and by BT-18-014/BT-18-023
**Superseded by:** docs/topics/capability_model/index.md § "Why the protocol asks instead of deciding", § "The two integration surfaces", § "The Sentinel call-in pattern"; BT-18-013, BT-18-014, BT-18-023

---

## Which Surface a Question Belongs On

The discriminator is **who can answer, and when** (BT-18-014, BT-18-023):

| The question… | Surface | Mechanism |
|---|---|---|
| can be answered by a service *this actor operates*, within one tick | call-out | a capability, injected as a `CallOutBackendFactory` |
| needs a decision from *another actor in the case* | neither — it is an **ask** | `Offer` + terminate; route on conversation state (ADR-0080) |
| is "has the moment to act arrived yet?", asked by nobody | call-in | a monitor that decides for itself and calls a trigger endpoint (the Sentinel pattern) |

An ask modelled as a call-out point is a gate that can only ever answer no,
because no answer exists at the moment of asking (ADR-0080). If the answer must
come from a peer, see `notes/protocol-asks.md`. A synchronous boolean query of an
external system is a **Retriever**, never a Sentinel (BT-18-013).
