---
source: NOTES-coordination-agents--participant-suggestion-one-port-two-callers
timestamp: '2026-12-08T18:58:17.235550+00:00'
title: 'Participant Suggestion: One Port, Two Callers (coordination-agents)'
type: note
---

**Archived:** 2026-12-08
**Reason:** moved, trimmed — the developer rules moved to call-out-configuration; the port's shape, inputs and answer fields are stated for readers in the docs page
**Superseded by:** notes/call-out-configuration.md § "Participant Suggestion: One Port, Two Callers"; docs/topics/capability_model/index.md § "Participant suggestion"; BT-24-001 to BT-24-009, ADR-0186

---

## Participant Suggestion: One Port, Two Callers

The port is `vultron/core/ports/participant_suggestion.py`; the service every
caller goes through is `suggest_case_participants` in
`vultron/core/services/participant_suggestion.py`; the context and suggestion
models are in `vultron/core/models/participant_suggestion.py`.

- **"Who else should be in this case?" is one driven port, not a call-out
  capability.** A thin Retriever call-out wraps it for a tree, and a Sentinel
  calls the same service from outside, so one adapter serves both (BT-24-001,
  ADR-0186). A slow adapter that cannot meet the call-out budget is reachable
  only through the Sentinel.
- **Core narrows the case before the port sees it.** The port takes a
  core-owned suggestion context built by one core projection, because which
  embargoed information leaves the actor is a disclosure decision made once
  (BT-24-002, BT-24-003, BT-24-008). An adapter that wants more input changes
  that type.
- **The context is a case profile, not a subclass of the case.** Its fields are
  a ratchet-checked subset of the case's, nested objects included, and it builds
  itself with `from_case`. A subclass would inherit every future case field and
  fail open (BT-24-009). It carries the reports' content as evidence, since a
  report may name a vendor not yet in the case, and the participants (id and
  roles) as who is already included; current vendors hold VENDOR.
- **A suggestion is an identity with a reason.** Actor id, suggested role,
  rationale; no timing, because the receiver schedules invites from the
  invitee's embargo policy (BT-24-004, BT-24-006). Prefer over-suggesting
  (BT-24-005).
- **Name it a suggestion, not a discovery.** The answer is not definitive, and
  "actor resolution" is the URI-to-profile seam (ActorResolution).
- **A CSAF suggester is an adapter, not a port type.** It turns the suggestion
  context into CSAF for an outside service; core never depends on CSAF.
- **The demo answers from a declared table** (BT-24-007): no directory or
  recommender service is built. Retriever-plus-Evaluator search and affinity
  memory are implementation choices behind the port, not part of its contract.
  Affinity memory is the adapter's own store, under the same rule as a
  Retriever cache (BT-18-029), and never enters the case ledger.
- **The demo's adapter runs in the demo runner, not in an actor container.**
  `ask_who_else_belongs` (`vultron/demo/helpers/participant_suggestion.py`)
  copies the asker's replica into a private store, asks the core service with
  `StaticParticipantSuggester`, then fires the asker's `suggest-actor-to-case`
  trigger, as an operator-side Sentinel would. Reason: a table configured per
  container is per-actor config, which runs green in-process and red under
  Docker (`notes/testing-pitfalls.md`); in the runner both harnesses ask the
  same adapter (#6152). A scenario names its rows by cast member, one row per
  role, since actor ids are known only once the cast is seated.
