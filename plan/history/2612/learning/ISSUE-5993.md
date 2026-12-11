---
title: "AKM-01-002 forbids writing a co-located peer's state, but is silent on provisioning the peer's own record on a shared host"
type: learning
timestamp: "2026-12-07T20:40:00Z"
source: ISSUE-5993
signal: spec-ambiguity
---

**Trigger.** You test or change how a co-located CASE_MANAGER (CaseActor) is
set up on a host it shares with another actor. Or you write a check that no
actor touches another actor's store (AKM-01-002).

**Question for `learn`.** Does AKM-01-002 ("co-located actors MUST NOT
communicate by reading or writing each other's local state") cover the
provisioning write in which one actor's tree creates a peer's own actor
record in the peer's store? `EnsureCaseActorHostedNode`
(`vultron/core/behaviors/case/nodes/case_setup.py`) writes the CaseActor's
record into the CaseActor's store when the two share a host. That write
carries no case traffic, so it is not "communication". But it is a write to a
peer's local state. The rule's rationale (skipping the inbox, its gates and
the ledger) does not reach it.

**Evidence.** The AKM-01-002 test in PR #7076
(`test/core/use_cases/received/test_co_located_actors_share_no_state.py`)
records which store each `SqliteDataLayer` call touches. It covers case
traffic only, and reads the provisioning write as outside the rule.

**How to apply.** If provisioning is outside the rule, say so in AKM-01-002's
statement or note: "communicate" means exchanging case traffic. Then the
store-touch test can exempt that node explicitly. If provisioning is inside
the rule, the CaseActor's record has to be created by its own process or by a
deployment step, and the node is a defect to file.

**Resolved**: 2026-12-11 — maintainer ruling: provisioning a co-located peer's own record is inside AKM-01-002 and not allowed ("everyone dials into the conference call from their own phone"). Already tracked, with the spec edits, by Bug #7203.
Docs PR: https://github.com/CERTCC/Vultron/pull/7336.
