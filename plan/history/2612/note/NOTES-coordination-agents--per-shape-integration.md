---
source: NOTES-coordination-agents--per-shape-integration
timestamp: '2026-12-08T18:58:16.774633+00:00'
title: Per-Shape Integration (coordination-agents)
type: note
---

**Archived:** 2026-12-08
**Reason:** moved, trimmed — the guidance moved to call-out-configuration; what each shape receives and returns, the Retriever read-before-ask rule and the Actuator idempotency rule are already stated elsewhere
**Superseded by:** notes/call-out-configuration.md § "Per-Shape Integration" and § "An Actuator Acts on One Target and Is Safe to Repeat"; docs/topics/capability_model/index.md § "The four shapes"

---

## Per-Shape Integration

All four shapes share one convention: synchronous, in-process,
`name: str → Behaviour`; `SynchronousCallOut` raises `CallOutContractError` on a
`RUNNING` return (BT-18-011). Nothing suspends.

- **Evaluator** — receives case context and the decision; returns a structured
  answer that routes the BT. SSVC decision points (decision point + enumerated
  answers) are a natural input/output schema.
- **Retriever** — returns external facts. Where the case or the actor's own
  store already holds the fact, the tree reads it there and does not call the
  Retriever: a repeat call costs budget and can contradict the case
  (BT-18-039). Any cache of external data belongs to the capability
  implementation, which alone knows how fast its source changes, so where the
  cache lives, how long an entry stays fresh and what clears it are its choice;
  the call-out seam provides none (BT-18-029). A stale answer is the
  implementation's wrong answer, like any other. Caching is also how a slow
  lookup meets the BT-18-015 budget.
- **Composer** — produces a content artifact (notification body, advisory draft)
  written to its output port; it does not steer control flow unless it fails.
  Auto-send versus human review is deployment policy. A tree that carries
  content its caller supplied consults no Composer: the note trees under
  `vultron/core/behaviors/note/` take `note_content` from the trigger, and an
  actor that wants a drafted note drafts it before it calls the trigger. A
  Composer sits only at a step where the tree itself produces the artifact, such
  as `DraftAdvisoryArtifact`, `ReviseAdvisoryDraft`, `CreateFix` and `AssignId`
  (BT-18-030). Reusing prior advisory text is that Composer's own choice, not a
  composite with a Retriever: a composite exists only when the protocol needs
  the parts as separate answers.
- **Actuator** — causes an external side effect (e.g. `OnEmbargoExit`,
  `InjectParticipant`, `RemoveRecipient` hooks) and answers yes, no or error
  like every backend (ADR-0183). It acts on one target per call, keyed on an id
  the tree derives, so a re-run from holding repeats no side effect; a side
  effect it cannot confirm, or a rejected credential, is *error*. Its
  credentials and the systems it may reach are a deployment matter. A hook that
  cannot confirm promptly is an ask or call-in monitor.
