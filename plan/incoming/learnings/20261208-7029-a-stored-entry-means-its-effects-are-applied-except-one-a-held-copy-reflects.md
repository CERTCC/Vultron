---
title: "A stored entry means its effects are applied, except an entry a held case copy reflects"
type: learning
timestamp: "2026-12-08T18:00:00Z"
source: ISSUE-7029
signal: spec-ambiguity
---

**Trigger.** You rely on SYNC-13-001 ("presence of a CaseLedgerEntry means this
actor's core has committed the entry and applied its effects") for a replica
that holds a case copy ahead of its chain.

**Claim.** Since #7029 a replica stores the entries a held copy reflects before
it adopts the copy (SYNC-16-023), so for that window a stored entry's effects
are in the held copy, not yet in the case. SYNC-12-001 and SYNC-13-001 do not
name the exception; SYNC-16-023 does. A reader of SYNC-13-001 alone would
expect the case to show the entry's effects.

**Evidence.** `store_ledger_entry()` stores a reflected entry without moving the
case (`vultron/core/sync_helpers/ledger_position.py`), and
`test_a_chain_stored_for_a_held_copy_has_no_case_to_move` in
`test/core/services/test_held_case_copies.py` pins it. The maintainer's ruling
on issue 7029 allows the state: a case may lag its chain "only when it's in the
process of updating from ledger entries it has received but not yet applied".

**Corroboration to look for.** A guard or reader that treats a stored entry as
proof the case reflects it (the already-stored door, SYNC-12-003) acting on a
replica while a copy waits.
