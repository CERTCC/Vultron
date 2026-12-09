---
source: NOTES-site-information-architecture--validation
timestamp: '2026-12-08T18:57:33.039750+00:00'
title: Validation (site information architecture)
type: note
---

**Archived:** 2026-12-08
**Reason:** redundant — the stage descriptions, suite rules, evaluator rule, caveat, rerun policy and cost controls are in `notes/nav-usability-test.md` (§ The suite is fixed, § Running it, § Cost controls, § Rerun policy, § What it cannot show) and ADR-0136 § Validation; the task-sourcing sentence moved to nav-usability-test.md.
**Superseded by:** `notes/nav-usability-test.md`; ADR-0136 § Validation; trimmed § Validation.

---

## Validation

There is no analytics, search-log data, or observed newcomer for this site, so
every audience claim here rests on indirect signals — the questions the team
answers repeatedly. A cold read of the entry path by someone who has never seen
Vultron is the test that would falsify it; it is a person, not a check, so it
cannot gate a change. It remains an open goal; nobody is available to do it.

What can gate a change is an **agent usability test**, which ADR-0136 uses to
gate the nav change. ADR-0136 § "Validation" fixes its essentials: `main`'s nav
is the baseline; the proposed nav passes when it is no worse on task success and
no task stalls at the front desk; personas and tasks are committed before the
proposed nav is evaluated; each pairing is repeated; the evaluator is
independent of the design. How to run it:

1. **Tree test.** Agents see only nav labels, baseline and proposed, and say
   where they would look for each task.
2. **Walkthrough.** Agents get the built site as HTML only: no repository, no
   site search, a click budget, and an explicit option to give up.

The commands, scoring, and the current verdict are in
[nav-usability-test.md](nav-usability-test.md); the personas and tasks are in
`notes/nav-usability/suite.yaml`.

Brief about five personas, each with explicit "you don't know X" constraints;
an agent that knows the repo will find anything. Draw tasks from the user
stories, the FAQ and a few real questions from the maintainer, include at least
one "follow your thread" task per persona, and **fix the task list before anyone
sees the proposed tree**, or the tasks get written to fit it. The evaluator is a
different model, or a fresh context without access to the proof of concept. An
agent catches a nav that cannot work; it cannot show that a person finds one
natural.

**Rerun policy (guidance, not CI).** Rerun only on a structural nav change:
tabs or second-level groups added, removed, renamed or reordered, or a page
moving between tabs. A single rename or move needs only the tree test. To keep
cost down, run the cheap tree test on every pairing, escalate to walkthroughs
only where the navs differ or a task fails, reuse baseline results keyed on a
hash of the nav, and repeat runs only for pairings with mixed results.
