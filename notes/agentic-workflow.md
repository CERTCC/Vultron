---
title: Agentic Development Workflow
status: active
kind: guidance
description: >
  Rules for the skill-based agent pipeline: what goes in the incoming-learnings
  queue and what is routed elsewhere, how to size large mechanical migrations
  for a fork, how to find the full set a finding belongs to, when a passing
  check is not evidence, and how to handle a spec that disagrees with the code
  (an obligation change is a queued item that holds its PR, PAD-21).
related_notes:
  - notes/agents-md-structure.md
  - notes/git-workflow-pitfalls.md
  - notes/history-management.md
  - notes/parallel-development.md
  - notes/bt-pitfalls.md
  - notes/specs-vs-adrs.md
  - notes/spec-authoring-rules.md
  - notes/coordination-agents.md
  - notes/site-information-architecture.md
related_specs:
  - specs/build-workflow.yaml
  - specs/history-management.yaml
  - specs/parallel-development.yaml
  - specs/meta-specifications.yaml
---

# Agentic Development Workflow

Work flows through skills: `work-issue` routes an issue by type to `build`,
`bugfix` or `plan-issue`; `learn`, `update-plan`, `decision-audit` and
`review-priorities` (run in order by `reflect-cycle`) fold what the builds
learned back into specs, notes and priorities. Keep `build` and `bugfix` as two
skills: `bugfix` investigates and writes the failing test first, `build` selects
from the priority queue.

---

## Incoming Learnings Queue

`plan/incoming/learnings/` is the only channel from `build` and `bugfix` to
`learn`. Each observation is its own file, so concurrent PRs never conflict on
it. `learn` promotes each file, then moves it to `plan/history/YYMM/learning/`
with `uv run append-history --from-file <path>`.

**The filename slug describes the observation; it is not the `source`.** Name
files `YYYYMMDD-<issue>-<descriptive-phrase>.md` and put the work-item id in the
`source` frontmatter (`ISSUE-3399`). One issue often yields several learnings,
so a filename derived from `source` alone collides (BW-01-008, BW-01-010, BW-02-002).

Which findings get a file, and where every other finding goes, is the
upward-reflection checklist
([`upward-reflection.md`](../.agents/skills/shared/upward-reflection.md), BW-07).

---

## Large Migrations: Partition by Node Shape, Then Domain

Classify the nodes a migration touches by structural shape first (trivial
reparent, read-only extra inputs, complex output ports), then split by domain
only to balance PR size, so each PR is a lot of the same thing (ISSUE-1809).

A fork runs under a hard 200-turn cap, and a mechanical edit spread across
enough files exhausts it; a turn-capped stop looks like a finish. Before
dispatching, batch by subsystem (`behaviors/`, then `use_cases/`, …) and script
the mechanical substitution (`sed`, a codemod), keeping the agent for edge cases
and type-checker fallout. Afterwards, verify the end state yourself:
uncommitted files, remaining occurrences, and the type checker (ISSUE-2490).
`run-linters` type-checks the changed files and the tests importing them
(`pyright-changed`, PAD-18-026); a caller the migration broke in an unchanged
`vultron/` file shows up in CI's `lint-pyright` job, the only whole-project run
(PAD-18-027). This note does not spell a
whole-project command: an agent-facing file that writes it out is a file an
agent copies from (`test_no_local_gate_runs_pyright`).

---

## Enumerate the Affected Set From Its Consumers

A finding names one site, but the defect belongs to the set that site is a
member of. Derive the set from whoever *uses* the thing, by a corpus query,
before the number or the fix goes in (ISSUE-3870):

- *At planning*, take N in "the N handlers that …" from the consumer side
  ("every module under `use_cases/received/` that calls a tree factory"), never
  from the pattern you had open.
- *At fix time*, ask of every member (every node on the path, every workflow
  that builds the artifact) what its failure does, and test each answer.
- *In a ratchet*, define membership by use, not by a `KNOWN_*` set or a name
  regex.

---

## A Passing Check Is Not Evidence It Examined What You Think

A guard, predicate or test can pass without examining its subject: it
short-circuits on an empty answer, an exemption copy survives its retirement,
or production never reaches it (ISSUE-3192).

- When a resolver, lookup or predicate starts returning a value where it used to
  return `None`/`False`/empty, read every guard that branches on the empty
  answer and ask which branch ran before.
- When an ADR removes an exemption, grep the *shape* of the exemption
  (`CVDRole.CASE_MANAGER in`, `continue`, `skip`), not the ADR number. A
  docstring stating the exemption is a suspect, not settled design.
- Before trusting a passing check, ask whether it could fail if its subject
  were wrong.

---

## Spec Text Conflicts With Code

When an implementation PR finds the spec and the code disagree, do not quietly
edit the spec to match. Ask: *would something built on the old text now be
wrong?* (ISSUE-4189)

- **No** — a clarification, corrected reference, typo or renamed symbol. Edit
  the statement in the PR.
- **Yes** — the change alters what the requirement obliges (a priority moves, a
  condition is added or dropped, a forbidden behavior is permitted). It changes
  shared text, so it is a queued item that holds the PR in draft until the
  maintainer answers (`.agents/skills/shared/deciding-and-queuing.md` §§ 4
  and 7); record the answer in the PR.

Every PR that changes or removes a `statement:` or `priority:` in `specs/`
carries a `## Spec amended` section with, per ID, the before text, the after
text and the reason (`.agents/skills/shared/pr-body-guide.md`).
`bash .agents/skills/shared/spec-amendments.sh origin/main` lists the IDs.
`pr-triage` fails a diff without the section. A removed requirement ID is never
reused (MS-09-004; see [spec-authoring-rules](spec-authoring-rules.md)).
