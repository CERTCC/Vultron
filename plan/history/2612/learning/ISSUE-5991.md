---
title: "CM-14's \"flush the outbox\" cannot happen mid-creation when the creation is one act; tests read it as queue order"
type: learning
timestamp: "2026-12-07T18:30:00Z"
source: ISSUE-5991
signal: spec-ambiguity
---

**Trigger.** You test, or change, a CM-14 step that says to "queue a
`Create(VulnerabilityCase)` activity and flush the outbox" (CM-14-011) or to
have the `Create` "queued and the outbox flushed before the reporter is added"
(CM-14-004).

**Question for `learn`.** Does "flush" mean anything beyond "queued first"?
The CASE_MANAGER creates the case in one `ActTransaction` (ADR-0146,
CLP-07-015), and delivery hears of a queued activity only once that act
commits (DL-02-004). So nothing is flushed before a later step of the same
creation runs. Under one act, the only order a step can impose is outbox
order, which is FIFO (OX-01-002). If that is the intent, CM-14-004 and
CM-14-011 should say "queued ahead of" rather than "flushed before". If a real
flush is meant, it conflicts with the one-act creation.

**Evidence.** The CM-14-011 tests in
`test/core/behaviors/case/test_case_proposal_received_tree.py` already read
"flush" as queue order. In PR #7030, CM-14-004's strict xfail
(`test_cm14_case_initialization_sequence.py`, #6980) uses the same reading.
Either reading needs the same test, so the PR does not raise it as a question.

**How to apply.** Until the wording is settled, assert outbox order for these
steps, not delivery time. Don't add a mid-act flush to satisfy the word.

**Promoted**: 2026-12-07 — resolved in `specs/case-management.yaml`: CM-14-004 retired (replacement CM-14-001), and CM-14-011 no longer says "flush the outbox"; it says the Create is queued. The maintainer ruled the CM-14 order overspecified (#6980).
PR: https://github.com/CERTCC/Vultron/pull/7087.
