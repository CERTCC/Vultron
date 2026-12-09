---
source: NOTES-embargo-ending-basis--where-the-folded-step-stays
timestamp: '2026-12-08T18:59:28.489787+00:00'
title: Where the Folded Step Stays (embargo-ending-basis)
type: note
---

**Archived:** 2026-12-08
**Reason:** redundant — the docstring of vultron/measure/scoring/record.py states it, and CEH-08-003 is the rule
**Superseded by:** CEH-08-003; vultron/measure/scoring/record.py module docstring

---

## Where the Folded Step Stays

`vultron/measure/scoring/record.py` ends an embargo in force at a threat signal
"even before the ledger records the exit", to match the chance model's one step.
That stays for the walk's state; only the outlive goal reads the ledger's own
order and times.
