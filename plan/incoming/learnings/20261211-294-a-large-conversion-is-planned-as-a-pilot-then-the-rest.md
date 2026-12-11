---
title: "A large conversion is planned as a pilot of about 10% then the rest, and a page that is hard to convert is first asked whether it is needed"
type: learning
timestamp: "2026-12-11T18:00:00Z"
source: ISSUE-294
signal: theme-candidate
---

**Trigger.** A plan converts many similar things the same way: hundreds of
include fragments, every exec-generated link, every page of one kind. Or one
page or page family costs far more to convert than the rest.

**Claim.** The plan has two tasks: a pilot on about 10% of the items, then the
rest, blocked by the pilot. The rest runs unless the pilot teaches something
that changes the approach. A page that is hard to convert is a reason to ask
whether the site needs it, or whether a simpler organization avoids the
problem, before converting it. Prefer the supported mechanism over a custom
shim that saves work now and adds upkeep later.

**Evidence.** The maintainer set these rules while planning the Zensical
migration (#294). The spike found 246 fragments whose links break without
include-markdown's link rewriting. Instead of a 40-line extension built on
internal Zensical APIs, the plan converts them to autorefs links and Snippets
syntax, pilot first. The two requirement pages that are hardest to convert
(`reference/specs/project.md`, `process.md`, about 1.8 MB each) got a
keep-or-drop Concern instead of a conversion task.

**What would confirm it.** A pilot that changes the approach before the rest
runs, or a second plan where a hard-to-convert page is dropped or restructured
instead of converted.

**How to apply.** In `plan-issue` Phase 8 and `epic.md` decomposition, split a
conversion of many items into a pilot Task and a rest Task blocked by it. When
the inventory shows a page or family far costlier than the rest, raise
keep, restructure or drop as a question before writing its conversion task.
