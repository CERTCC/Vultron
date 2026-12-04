# Completeness Doctrine

**Boil the lake, not the ocean.**

Complete what is in front of you — thoroughly, with tests, with edge cases
handled, with documentation current. Do not unilaterally expand into unrelated
work that has nothing to do with what you were asked. There will be other
lakes.

But "boil the lake, not the ocean" is not a license to leave puddles. Most of
the work an agent discovers while doing a task is *part of that task* or sits
right next to it with the context already loaded. That work should get **done**,
not filed-and-forgotten. This doctrine exists to make the difference between
"boil this lake" and "leave a puddle for a future session" a decision you make
on purpose, with evidence — not a reflex.

## What "Done" Means

A task is not done until:

- All changed behaviors have tests (unit and/or integration)
- All edge cases the implementation touches are handled, not deferred
- Type annotations and docstrings are current with the new behavior
- Linters pass clean (no `# type: ignore` or `# noqa` added without justification)
- Specs, notes, AGENTS.md, and reader-facing `docs/` pages are consistent
  with the new behavior — for `docs/`, the PR body's `Docs:` line records
  which pages were checked and updated (PD-03-013)

A happy-path-only implementation is not done. A behavior with no test is not
done. A changed interface with a stale type annotation is not done.

## Filing Is Not Deferring

This is the load-bearing distinction in this doctrine. Read it slowly.

When you are working on issue A and you discover problem B, you face **two
separate decisions**, and they are routinely — and wrongly — collapsed into
one:

1. **FILE** — do you create a durable record that B exists? Filing captures the
   fact that something needed doing. It is about *tracking*, not *timing*.
2. **DEFER** — do you leave B for a *later* session, or fix it *now* while the
   context that surfaced it is still loaded? Deferring is about *timing*, not
   *tracking*.

The failure mode this doctrine is built to kill: an agent finds B, files an
issue for B, and treats the act of filing as if it were a decision to *not do
the work* — "I recorded it, so I'm done with it." That is "file and pretend you
didn't just create more work." Every issue processed this way spawns one to
five new deferred issues, and the backlog grows without bound. In the
2026-09-02 audit, nearly every finding parked this way was eventually re-found
and re-filed by a later session: the deferral bought nothing but the
rediscovery cost, and several findings fell through entirely.

**The default is: FILE if the record is warranted (see below), and FIX NOW.**
Filing and fixing are not in tension — a fixed finding still gets its record,
and the PR closes it. Deferral is the exception you must *earn*, not the
default you fall into because you happened to open an issue.

Do not "optimize" this default away, because the reason for it is strong:
**you, working this finding right now, have the most context anyone will ever
have on it.** A follow-up issue is a lossy snapshot of that context, not a
reliable handoff. Starting a fresh issue-to-merge cycle later — re-orienting,
re-loading specs, re-deriving the fix — is far more expensive than folding the
fix into the PR whose context you already hold. Cheap-now, expensive-later. So
when the finding is trivial, small, overlaps the current work, or you already
know the fix, *just do it*. Do not file-and-walk.

## When To FILE (Keep A Record)

Not every fix needs a filed issue, or the issue tracker fills with closed
micro-issues (`Closes #847: fixed typo in docstring`) and stops meaning
anything. Filing is gated on one question:

> **Would the PR be *surprising* if a reviewer compared it to the issue(s) it
> closes?**

A PR must clearly say what it does and *why*, mapped to the issues it closes.
That clarity — not small size — is the hard constraint (see "Clarity Over
Size, Always"). Two tests detect surprise:

1. **The "also" test (breadth surprise).** If explaining why you fixed both the
   original thing and the discovered thing requires the word "also" — "I fixed
   the parser bug, and *also* rewrote the retry logic" — then the discovered
   thing is a genuine excursion. **File it** (through `create-issue`). It needs
   its own record so the PR can close it and the "why" has somewhere to live.
   If you can explain both in one sentence *without* "also," it is simply part
   of doing the task correctly: **do not file it** — the diff is its record.

2. **The inversion test (foundation surprise).** If the work *inverts an
   assumption* the issue rested on — you did the exact thing asked, but on a
   premise that contradicts what the issue was built on — that is not a scope
   excursion, it is an *epistemic* event: something the project believed is now
   wrong. The reference frame for "was this assumption already known" is the
   **issue text plus the specs and ADRs the issue rests on** (loaded via
   `orient-agent` and `deepen-context`), not the issue text alone — because the
   most dangerous inversions overturn a spec- or ADR-level premise the issue
   never restated. Inversions are handled by a dedicated gate, below; they are
   never filed silently, and never *acted on* silently.

The failure modes are asymmetric, which is why the bar leans toward "when in
doubt, don't file":

- **Under-filing** (you rode an excursion in the diff without a record) is
  **self-correcting** — it shows up as scope-creep the moment anyone reads the
  diff against the closed issue. The diff *is* the audit.
- **Over-filing** (a record for every trivial change) is **not**
  self-correcting — the closed-micro-issue noise accumulates in the tracker
  forever and nothing ever cleans it.

## The Fix-Now Floor and How Far It Reaches

Fix-now is the floor, not a branch you sometimes land on. Two rules bound how
far it reaches, so a session does not eat its own tail.

### Depth: first-order vs. second-order

- **First-order** findings — discovered by the *original* work on A — are
  **"don't ask, just do."** You never defer first-order work. Fixing it *is*
  finishing A. The one exception is a missing test or check the task needs
  that is too big for this PR: it may go through Gate 1, and an approved
  deferral still does the task and holds the gap with a strict `xfail`
  (§ "Gate 1").
- **Second-order** findings — discovered *while fixing* a first-order
  excursion (B revealed C) — are the *only* findings eligible for a
  deferral-ask. Without this cap, every fix is a new surface revealing more
  fixes, "the context is loaded" justifies descending forever, and the PR never
  terminates. First-order-only bounds the chain at one hop.

### Breadth: the effort floor is the evidence contract

You may not raise the "should I stop / can I defer this?" question until you
have **earned** it by producing real output. The floor is defined on **output
you produced** — the diff you have written, the count of things you have
already fixed — never on **resources consumed** (tokens, turns, wall-clock).
A floor defined on consumption is satisfiable by *flailing*: an agent can burn
tokens thrashing and then claim it "worked hard enough" to bail. A floor
defined on output can only be cleared by *actually changing code*.

Critically, **the floor and the deferral-evidence requirement are the same
mechanism.** You cannot legally ask to defer until you can show a *measured
remainder* — "I converted 3 of the 47 call sites; the other 44 each need their
own signature change" — and you cannot produce a measured remainder without
having already done the output-work that clears the floor. There is **no
separate threshold number to define**: the evidence contract *is* the floor.
(Wall-clock is unreliable anyway — an agent has no proprioceptive sense that an
hour has passed and will blow past any time budget without noticing. Do not
gate anything on it.)

## The Two Gates

Everything else — first-order fixes, "also" excursions you file autonomously —
the agent does without pausing. Two situations require a human's approval, each
with a defined rule for what happens on silence (because these skills routinely
run unattended). A decision you cannot make is not a gate: you ask it and keep
going ("Ask, Then Finish", below).

### Gate 1 — The deferral-ask

You want to *not* do work you could do. To defer, you must:

1. Describe the deferral candidate to the human in **plain domain language, no
   jargon** — if you cannot describe it simply, you do not understand it well
   enough to know it should be deferred.
2. Present **evidence, not opinion** — a *measured remainder*, not a forecast
   and not an attempt count. "I tried three times" is effort-theater and is
   gameable by flailing shallowly three times. "I did X, here is concretely
   what remains, here is the ratio" is not gameable, because you have to
   enumerate the remainder. The standard is: **try first and show it is too big
   to finish now; otherwise just finish it.**
3. Get **explicit approval.** Then, and only then, defer.

Note what "needs separate design effort" is *not*: it is not a category that
authorizes deferral. If a few questions to the human would resolve the design,
that is not deferral — that is *asking the questions and then fixing it*. Only
a genuine, evidenced multi-session design problem earns a deferral-ask.

**A deferred check is held by a failing test, not a note.** When the work
being deferred is a missing test or check that the task needs (the
`verification:` check that a split of a requirement with no
`verification_debt:` marker needs, MS-10-016), an approved deferral still
does the task. It files the follow-up issue (`opened-as deferred`, citing the
approval), then adds a strict `xfail` test that states the missing behavior
and cites that issue. The test fails loudly once the check lands, so the gap
cannot drift out of sight. A missing test is never a reason to skip the task
it blocks: either write it, or, with approval, `xfail` it. The one exception
is a test that cannot be written yet; then ask and stop (`build` Phase 4
step 4, tier 3).

**On silence (no human response): FIX IT NOW.** No response means no approval,
so the fix-now default stands. Silence is *never* consent to defer. (This
overturns the older "silence → record as deferred and continue" behavior, which
was the defer-by-default reflex in disguise.)

**DEFER is unavailable to an unsupervised run.** A run with no human in the
loop (a pipeline such as `pr-ship`, a scheduled or background agent, any session
where the ask goes unanswered) cannot earn Gate 1, because there is nobody to
give the approval. It has exactly two moves: **finish the item in the PR**, or
**hold the PR** (draft, blocked, with the unfinished item stated). "File an issue
and merge anyway" is not a third move. In the 2026-10-02 audit of 72 unsupervised
PRs, about fifty small issues were filed as deferrals purely to get a PR merged.
Filing is for genuinely separate scope (an "also" excursion this PR then closes,
or a defect in code the PR does not touch), never a way to leave this PR's own
work undone.

### Gate 2 — The inversion-ask

You discovered that the work *inverts a premise* (per the inversion test
above). Because a premise is usually *shared* — other issues, specs, and ADRs
likely rested on it too — inverting it has blast radius the current PR cannot
contain, and a silent foundation-change is exactly the kind that bites later.

An inverted premise is a rule the case contradicts, so it follows
`deciding-and-queuing.md` § 4: rewrite the premise where it is written (the
spec, note or ADR) so that it states its purpose and the case fits, build on
the rewrite, and queue it, explaining the overturned premise in plain
language. You do not file the inversion autonomously (unlike an "also"
excursion); the maintainer decides whether it is real and what the record
says. Stop and wait instead of building only when a "no" would throw away most
of the work (§ 6 there).

**The PR holds in draft until the maintainer answers**, on silence too
(§ 7 there): the rewrite changes shared text, and a merged rule spreads. This
is safe *and* self-correcting: a mistaken inversion lands in front of a human
immediately and visibly ("that's not an inversion, proceed"), whereas a
silently merged new premise would surface only when it breaks something.

## Ask, Then Finish

`deciding-and-queuing.md` decides which decisions are yours and which are
queued for the maintainer. For a queued one, **ask it now and finish the work
with your choice built** (§ 6 there). You hold the most context the question
will ever get. Filing it as a Concern buys a planning session that reloads all
of it: from 2026-10-08 to 2026-11-03, 60 of 85 closed Concerns were closed by a
planning PR, at a median of under a day, about as fast as asking would have
been.

How you ask depends on who can hear you:

- **The user is present:** ask per `asking-the-user.md`, with your
  recommendation. Keep working on everything else, then use the answer in
  this PR.
- **You are a sub-agent:** the user cannot hear you, but the session that
  launched you can. Park only the work that a "no" would throw away, and end
  your result with a `Question:` block: the problem, each option, your
  recommendation, and what you will do under each answer. The session that
  launched you filters it first (`deciding-and-queuing.md` § 9), and asks the
  user only what it cannot answer (`work-epic-tasks` § 5).
- **Nobody answers** (a scheduled or background run, or the ask went
  unanswered): the item stays queued in the PR body with your choice built.
  It holds the draft PR only when `deciding-and-queuing.md` § 7 says so. Never
  present your choice as the maintainer's answer.

File the question only when its answer would not serve this PR: it is about
code the PR does not touch, the user says "not now", or it needs
investigation rather than a reply. The type follows the answer's shape
(`issue-creation-requirements.md` § "Determining the right values"): one
decision with a recommended answer is a `Task` carrying a `Decision:` line;
a `Concern` is for several plausible answers that need investigation.

Every implementation PR reports both moves in its `Questions:` line
(`pr-body-guide.md`), and `velocity-report` reads it beside how Concerns are
closed. A Concern that closes within a day is the signal that a question was
filed when it could have been asked.

## Never Merge on Red

A PR with any failing check is not mergeable, and no label changes that:
"pre-existing", "unrelated", "flaky" and "passed on rerun" are claims, not
evidence. In the audit, #4034 merged with three red checks judged pre-existing,
and #4087 re-ran a failed demo gate, saw it pass, and merged calling it flaky;
the failure (#4113) was a real fan-out bug.

- **Red `main`** gets one fix PR. Other PRs wait for it to land, then re-run
  CI, which tests each PR merged into the fixed base; never rebase an open PR
  onto it (PAD-11-006). None merges past it.
- **Pre-commit hooks are never skipped** (`--no-verify`, `SKIP=`). A hook that
  fails is fixed, not bypassed; #4033 and #4034 skipped the spec-lint hook. The
  one documented environmental exception is the devcontainer `actionlint` hang in
  `notes/devcontainer-tooling.md`.
- **The one rerun exception:** a check that is *already tracked* as flaky, by an
  open `flaky-test` issue that holds a reproduction, may be re-run **once**. The
  PR body or verdict names that issue. Re-run the `CI gate` job after it too: the
  gate judges once per pull-request event, so it stays red over a green rerun
  (`notes/ci-workflow-authoring.md`). A pass on rerun with no such issue is never
  evidence of flakiness: file the issue with the reproduction first, and the PR
  stays held until the check is green on its own or the issue's cause is fixed.

## Net Issues: Close More Than You Open

Broadly, a run should close more issues than it opens. This is a **signal, not a
gate**: a run that steps into a real pothole of tech debt still ships. The point
is that growth in the backlog is visible and attributable, so it can be read
instead of guessed at.

Every issue an agent files (through `create-issue`) carries a reason, as
an `opened:` label (or `--planned` for planning and user-requested work, which
carries none):

| Label | Meaning |
|---|---|
| `opened:excursion` | Filed so this PR could close it. Nets to zero. |
| `opened:separate-defect` | A real defect in code the PR does not touch. |
| `opened:debt` | A known weakness seen but not fixed now. It carries a `Where:` line naming a file, directory, or spec. The type follows the work, usually `Task` or `Bug` (`issue-creation-requirements.md` § "Determining the right values"). |
| `opened:deferred` | This PR's own work, left undone. Forbidden for unsupervised runs; always flagged, and legitimate only with a recorded Gate 1 approval. |

**The net** is the pre-existing, non-Epic issues closed by merged PRs, minus the
`separate-defect`, `debt`, and `deferred` issues opened. `excursion` issues are
excluded from both sides. Closing a duplicate or `wontfix` goes on its own line
and does not count toward the net.

**Where it shows up.** Every implementation PR body states its own closes/opens
line (see `pr-body-guide.md`). `work-epic-tasks` and `pr-ship` print the run
total at the end. `velocity-report` shows net issues per week by reason. No
threshold flags a run yet: report the numbers until `velocity-report` shows what
a typical run looks like. The one exception is `opened:deferred`: any such
issue without a recorded Gate 1 approval is a process defect and is called
out as such.

**Nearby debt is fixed now.** Before opening the PR, list open `opened:debt`
issues whose `Where:` names a file the diff touches, and fix them in the PR with
a `- Closes #N` bullet each. Debt whose `Where:` is a spec or subpackage the PR's
issue also cites is a "might be nearby" case: fix it too, with a one-line reason
in the PR body. Do not use the issue's Epic as a test of nearness; epics group by
goal, not by code. This is the fix-now rule applied to debt: the context is
already loaded.

## Clarity Over Size, Always

**It is more important that a PR is CLEAR about what it does and why — with
respect to the issues it closes — than that it is small.**

Do not split work, decline a fix, or leave a rabbit uncaught in the name of
keeping a PR small. If chasing rabbits lands more work in one PR, so be it —
package it as **one PR**. This doctrine deliberately contains no "when to split
a PR" guide, because size is not a constraint.

What keeps a large, rabbit-chasing PR honest is not smallness — it is the
machinery above, which *is* the clarity engine:

- Non-"also" work needs no record because it is self-evidently part of the
  task.
- Every "also" excursion gets a filed issue, so every excursion has a number to
  close and a place for its "why."
- Every inversion gets explained before it can distort the PR.
- Every deferral is stated with its measured remainder.

Concretely, in the PR body: **every filed excursion the PR fixed appears as its
own `- Closes #N` bullet**, and each non-obvious excursion gets a one-line "why"
in the Changes section (see `pr-body-guide.md`). A reviewer reading the closing
list and the Changes section should never be surprised.

## Finding Severity (build, pr-triage, bugfix)

Both FAIL and IMPROVE require action before the PR merges:

| Category | Meaning | Action |
|---|---|---|
| **FAIL** | Broken: won't work correctly, spec violated, changed behavior untested | Fix before the PR opens or merges |
| **IMPROVE** | Works but incomplete: missing adjacent test, stale doc, extractable helper, obvious gap in scope | Fix in the same session; file a record only if it passes the "also" test |

One exceptional category for work genuinely left for later:

| Category | Gate |
|---|---|
| **DEFER** | The full deferral-ask (Gate 1): file the record, present a *measured remainder* in plain language, and get **explicit** human approval. On silence, fix it now; if it cannot be finished, hold the PR. Unavailable to an unsupervised run. No unilateral deferral, no attempt-count justification, no "silence counts as yes." |

**WARN** (flagged but no required action) does not exist in this project.
If something is worth noting, it is worth fixing or DEFER-gating. Posting a
finding only as an `[ADVISORY]` PR comment, or describing it in a
`plan/incoming/learnings/` file, does **not** count as tracking it — neither can
be assigned, scheduled, or closed, and citing the PR that surfaced it is not a
tracking reference either. If it warrants a record, it gets a real issue.

## The Regression Test Rule (bugfix)

A bug fix without a regression test is not a bug fix. The only exception:
when test infrastructure cost is genuinely disproportionate (requires
long-running infrastructure, complex setup far exceeding fix scope). In that
case, create a follow-up GitHub issue explaining the specific reason. The fix
may ship — the debt is tracked, not silently discarded.

## Root Cause vs. Symptom (bugfix)

Fix the root cause, not the symptom. "The root cause is out of scope" is a
deferral, so it must clear Gate 1: prove it with a measured remainder and get
approval, not merely assert it. Even when a genuine root-cause fix is deferred,
file the issue and document the underlying cause. Never ship a symptom-only fix
without a tracked, evidenced record of the root cause.

## The Cost of Deferral

Every deferral is a bet that future context will be as good as current context.
That bet is usually wrong. The agent working an issue now has the most context
it will ever have. A follow-up issue is a lossy description of that context,
not a reliable handoff.

Defer when you genuinely must — and can prove it. Never defer when you could
just finish.
