---
source: CONCERN-6862
timestamp: '2026-12-11T15:57:36.859882+00:00'
title: A rule change made in one spec requirement leaves the requirements that restate
  the old rule unamended
type: learning
---

Theme: theme:requirements-traceability — a rule change reaches every requirement that restates the old rule, so the corpus never contradicts itself after the change.

## Summary

When a requirement's rule changes, through an added exception or a reversal, the other requirements that restate or apply the old rule are not found by the issue that makes the change or by any check. They keep stating the old rule and contradict the new one.

## Surface Symptom vs. Underlying Problem

- **Surface symptom:** a reviewer or `spec-backstop` turns up one more requirement that still says the old thing, and it gets fixed in that PR.
- **Underlying problem:** nothing finds the restating requirements by design. `spec-backstop` reaches one only when a changed test carries its marker. A planner's corpus grep reaches one only when its wording matches the search. A restatement worded differently ("sending no answer" vs. "no refusal notice") is missed by both.
- **What is right and should stay:** the backstop and the pre-push review did catch the misses, before merge, in both witnesses.

## Category

Spec consistency.

## Severity

Medium. Each miss leaves a MUST or MUST_NOT contradicting another until someone happens on it, and code built to either one breaks the other.

## Evidence

- **2026-12-02, #6784 / PR #6859 (second witness).** The maintainer's decision changed CLP-05-006: the sender guard's refusal of a participant now gets a refusal notice (new CLP-05-010). The issue named CLP-05-006, CLP-02-005, HP-01-006 and CM-31-043. Three more requirements restated the old rule:
  - CM-34-009 said "sending no answer"; `spec-backstop` found it through a changed test's marker.
  - SYNC-21-023 said "refused there with no refusal notice"; only the pre-push review found it.
  - CM-23-051 cited the sender guard as its cause, though the refusal is the path stage's.
- **2026-11-30, #6762 / PR #6820 (first witness).** An exception added to RSH-09-010 left CLP-07-011 and SIG-04-001/002 forbidding the excepted behavior. Recorded in `plan/incoming/learnings/20261130-6762-a-spec-exception-added-at-one-requirement-leaves-the-requirements-it-overrides-unamended.md`.

## Impact if Ignored

Every rule change risks leaving a contradiction in the corpus. The code built to the new rule then breaks a requirement nobody re-read, and its tests pass because none exercises the old rule.

## Suggested Action

Examples only; re-survey before choosing:

- `plan-issue` enumerates the requirements that restate a rule it changes, by searching the rule's key phrases and the requirements that cite it, and lists each as an AC.
- A `spec-lint` check pairs a changed MUST or MUST_NOT with the requirements that cite it, and asks the PR to account for each.

**Resolved**: 2026-12-11 — captured in `notes/spec-authoring-rules.md` § "A Rule Change Amends Every Requirement That Restates the Old Rule" and the `plan-issue` skill (list and amend the restating requirements).
Docs PR: https://github.com/CERTCC/Vultron/pull/7336.
