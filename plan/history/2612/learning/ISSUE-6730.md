---
title: "A size guard that counts lines lets a file grow in bytes, and a size rule verified by hand never triggers a split"
type: learning
timestamp: "2026-12-07T20:00:00Z"
source: ISSUE-6730
signal: theme-candidate
---

**Trigger.** You add or rely on a guard whose purpose is to keep a file or
module small enough to read or change.

**Claim.** Measure the unit the rule's reason depends on, and automate the check.
A line limit on AGENTS.md exists because agents stop reading a long file
reliably, which depends on bytes; writers then pack content into wider lines.
A module-size rule checked only by a reviewer's `wc -l` scan never fails, so
splits happen late, as large rename PRs.

**Evidence.** Root AGENTS.md held at about 399 lines from 2026-09-07 to
2026-12-07 while it grew from 23,956 to 34,749 bytes and its longest line from
773 to 2,002 characters; 150 of 171 PRs that edited it added as many lines as
they removed. CS-18-005 (split a mixed-responsibility module over 500 lines) has
a manual verification only; the automated BTND-07-004 check covers `nodes/`
leaves and has zero offenders, while 55 other production files exceed 500
lines, 11 of them among the most-changed files of the quarter.

**Corroboration to look for.** After #6730 merges, the baseline should shrink as
modules are split, and a stale entry (a listed module no longer over 500 lines)
should fail the ratchet.

**Already closed**: 2026-12-11 — #6730 is closed: the size guards fail a module that grows past 500 lines and an AGENTS.md that grows in bytes.
Docs PR: https://github.com/CERTCC/Vultron/pull/7336.
