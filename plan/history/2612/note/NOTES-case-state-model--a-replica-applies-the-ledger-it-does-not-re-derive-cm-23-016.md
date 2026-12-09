---
source: NOTES-case-state-model--a-replica-applies-the-ledger-it-does-not-re-derive-cm-23-016
timestamp: '2026-12-08T18:59:41.117731+00:00'
title: A Replica Applies the Ledger, It Does Not Re-Derive (CM-23-016)
type: note
---

**Archived:** 2026-12-08
**Reason:** redundant — CM-23-016's statement is the whole section
**Superseded by:** CM-23-016; notes/case-ledger-authority.md § Every Change Is an Entry; Replicas Copy

---

## A Replica Applies the Ledger, It Does Not Re-Derive (CM-23-016)

A participant's replica is `case(t0)` plus the ledger entries that followed.
It applies the transitions the ledger records and never re-derives one by
walking the RM table: the table governs what the CASE_MANAGER may commit, not
what a replica may infer.
