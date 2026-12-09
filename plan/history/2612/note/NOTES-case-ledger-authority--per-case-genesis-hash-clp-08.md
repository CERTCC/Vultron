---
source: NOTES-case-ledger-authority--per-case-genesis-hash-clp-08
timestamp: '2026-12-08T19:01:20.551249+00:00'
title: Per-Case Genesis Hash (CLP-08)
type: note
---

**Archived:** 2026-12-08
**Reason:** redundant — CLP-08-002 holds the formula and every creation path, CS-13-007 the time form, and the compute_genesis_hash docstring the one-call-site and replica rules (ADR-0103)
**Superseded by:** CLP-08-001, CLP-08-002, CS-13-007; ADR-0117, ADR-0103; compute_genesis_hash in vultron/core/models/case_ledger/hashing.py; notes/case-ledger-genesis-hardening.md

---

## Per-Case Genesis Hash (CLP-08)

The genesis hash is
`SHA-256(case_id + "|" + format_timestamp(created_at) + "|" + owner_actor_id)`,
the time in the fixed six-digit form (CS-13-007), with `owner_actor_id` the case
owner (`attributed_to` at creation), on every creation
path (ADR-0117). There is one formula, `compute_genesis_hash`, called by the
`VulnerabilityCase` validator when no hash is supplied:

- A creator sets `attributed_to` and passes no hash.
- A replica keeps the `genesisHash` it received. A received case with none
  derives it from its carried `attributedTo` and `published` (ADR-0103).

A computable hash still leaves a targeted-DoS gap; the planned fix is in
[case-ledger-genesis-hardening.md](case-ledger-genesis-hardening.md).
