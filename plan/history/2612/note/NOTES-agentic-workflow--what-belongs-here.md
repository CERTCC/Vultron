---
source: NOTES-agentic-workflow--what-belongs-here
timestamp: '2026-12-08T18:55:55.083292+00:00'
title: What belongs here (Incoming Learnings Queue)
type: note
---

**Archived:** 2026-12-08
**Reason:** redundant — every rule is stated in `.agents/skills/shared/upward-reflection.md` (signal values, routing table, BW-07-005/006/007/008/009/010, no completion summaries BW-01-002) and the `learn` skill Phase 2 Part A (signal priority BW-07-003, spec-gap vs AGENTS.md routing).
**Superseded by:** `.agents/skills/shared/upward-reflection.md`; `.agents/skills/learn/SKILL.md` Phase 2; BW-07.

---

### What belongs here

A finding gets a learning file **only** when it carries one of these `signal:`
values (BW-07-002):

- `spec-gap` — protocol-visible behaviour implemented with no spec entry. File
  locations, naming conventions and agent guidance go to `AGENTS.md` instead.
- `spec-ambiguity` — a requirement was unclear; record the interpretation made.
- `spec-contradiction` — two requirements conflicted; record which and how the
  conflict was resolved.
- `theme-candidate` — a general claim you cannot verify from one instance. It
  waits for a second independent witness (BW-07-005) and is archived unpromoted
  after 30 days (BW-07-007).

`learn` processes the `spec-*` signals first (BW-07-003).

Everything else is **routed at discovery, not queued** (BW-07-004). Run the
upward-reflection checklist before finishing a `build` or `bugfix` session
(BW-07-001; [`upward-reflection.md`](../.agents/skills/shared/upward-reflection.md))
and send each triggered item to exactly one destination:

- Something that exists but is wrong → a GitHub `type:Bug`, `type:Task` or
  `type:Concern` issue, chosen by the shape of the work
  (`.agents/skills/shared/issue-creation-requirements.md` § "Determining the
  right values").
- Something that should exist but does not → a GitHub `type:Idea` issue.
- A broken tool, skill or tracking artefact → a fix in the same session.
- A narrow, true fact about the code → an assertion at the site (test, type
  annotation or comment) in the same session.
- A code-review finding in a file the change did not touch → an issue typed
  the same way, never a learning file or a PR-comment advisory (BW-07-009, BW-07-010).

A decision made, applied and shipped in the session is not a learning; its
record is the commit and the PR body (BW-07-008). Completion summaries go
through `uv run append-history implementation`, not the queue.
