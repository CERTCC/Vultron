---
title: "CM-06-005 excludes the note author from the note broadcast, but the author's replica gains its own note only from that broadcast's ledger entry"
type: learning
timestamp: "2026-12-08T23:30:00Z"
source: ISSUE-7055
signal: spec-ambiguity
---

**Trigger.** A change to who receives the CASE_MANAGER's `add_note_to_case`
ledger entry, or a test written from CM-06-005's text "excluding the note
author".

**Question for `learn`.** CM-06-005 says the CASE_MANAGER broadcasts a note
to every active participant "excluding the note author", because "the author
already has the note". Does the exclusion cover the `Add(CaseLedgerEntry)`
that records the note, or only a separate copy of the note? PCR-03-002 and
PCR-03-005 say the author's copy of the case changes only from the
CASE_MANAGER's entry. If the entry also skipped the author, the author's
copy would never list its own note, and its replica would differ from every
other replica.

**Evidence.** Since #7055's PR, the add-note trigger leaves the sender's copy
alone. The author still receives the entry today:
`test_add_note_trigger_makes_one_add_note_to_case_entry` in
`test/core/use_cases/received/test_ledger_replay_convergence.py` asserts that
it clears the author's pending assertion. CM-06-005's verification names only
"integration tests in `test/demo/`", and no test checks the exclusion.

**How to apply.** Until `learn` settles the wording, read the exclusion as
covering a separate note copy only, not the ledger entry. Do not narrow the
entry's recipients to leave out the author.

**Promoted**: 2026-12-11 — CM-06-005 now sends the note's ledger entry to every active participant, the author included (PCR-03-001).
Docs PR: https://github.com/CERTCC/Vultron/pull/7336.
