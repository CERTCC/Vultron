---
source: NOTES-architecture-ratchet-corpus--every-non-empty-baseline-names-an-owner-marker-rules
timestamp: '2026-12-08T18:57:58.118593+00:00'
title: Every Non-Empty Baseline Names an Owner (marker rules; the section is trimmed,
  its checker rules kept)
type: note
---

**Archived:** 2026-12-08
**Reason:** redundant: the marker rules are ARCH-18 and the offline check enforces their detail
**Superseded by:** ARCH-18-003, ARCH-18-005, ARCH-18-007; test/architecture/test_ratchet_baselines_name_an_owner.py; vultron/metadata/ratchet_markers.py

---

## Every Non-Empty Baseline Names an Owner

A ratchet baseline records *what* is exempt, not *who* retires it, so when the
issue behind it closes with entries left, the debt goes unseen. Each non-empty
baseline carries a comment (ARCH-18-003):

- `# owner: #N` — the open issue that drives it to its terminal value (empty
  set, or the ceiling's floor).
- `# permanent: <reference>` — the issue, ADR, or spec requirement that made it
  permanent by design. A permanent marker that cites nothing fails.

What the offline check
(`test/architecture/test_ratchet_baselines_name_an_owner.py`) enforces, through
the one marker parser `vultron/metadata/ratchet_markers.py`:

- **Which constants.** Module-level constant-case names matching `KNOWN_*`,
  `*_BASELINE`, `MAX_*` or `*_EXEMPTIONS` (leading underscores ignored)
  anywhere under `test/`, including inside import-time `if`/`for`/`while`/
  `try`/`with`/`match` blocks and (nested) tuple or list unpacking. A constant
  with a ratchet name that is not a baseline (a search depth, a fixture host
  list) is renamed out of the pattern rather than given an invented marker.
  The check finds baselines only by name, so a real baseline named otherwise
  (a `*_BACKLOG`) is renamed into the pattern, or the rule cannot see it.
- **Terminal needs no marker.** An empty literal, a zero, or an empty
  `frozenset()` / `MappingProxyType({})` call. A computed value, or one grown
  in place at module level (`|=`, `.add()`, item assignment), counts as
  non-empty.
- **Where the marker sits.** A real comment (`#` or `#:`, never text in a
  string) in the comment block touching the assignment's first line, or
  trailing that line; a blank line in between detaches it.
- **What fails.** No marker on a non-empty baseline; `# owner:` without `#N`
  (even on a terminal baseline); `# permanent:` whose line cites no `#N`,
  `ADR-NNNN` or spec ID; both markers on one constant (ARCH-18-005).

Read the markers through `ratchet_markers` (`baselines_in` for a held parse,
`baselines_in_source` or `scan_paths` without one). The marker check runs offline
in the unit suite, so it gives the same answer every run.
