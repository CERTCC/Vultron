---
source: NOTES-architecture-ratchet-corpus--ratchets-and-pinned-exemption-sets-are-different-things
timestamp: '2026-12-08T18:57:57.646411+00:00'
title: Ratchets and Pinned Exemption Sets Are Different Things
type: note
---

**Archived:** 2026-12-08
**Reason:** redundant
**Superseded by:** ARCH-18-001, ARCH-18-005, ARCH-18-010, ARCH-18-011

---

## Ratchets and Pinned Exemption Sets Are Different Things

Both are exact sets checked with bidirectional equality (ARCH-18-001), so the
assertion cannot tell them apart. What differs is whether an end state exists
(ARCH-18-005):

- A **ratchet** has a terminal value — an empty set or a zero ceiling — and an
  `# owner: #N` issue that drives it there. Each entry is a defect awaiting a
  fix. Only ratchets are open debt.
- A **pinned exemption set** has no terminal value and no owner. Each entry is
  exempt by a recorded decision, so the set grows and shrinks with the code. It
  carries `# permanent: <reference>`, and its module says "pinned exemption
  set", not "ratchet" or "backlog".

An entry in a pinned set that *is* awaiting a fix moves to its own ratchet
constant with an owner; do not leave it in the pin. Calling a pin a ratchet
inflates the count of open debt (#3933).
