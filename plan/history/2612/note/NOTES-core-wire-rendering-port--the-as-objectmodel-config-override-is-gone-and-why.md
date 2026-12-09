---
source: NOTES-core-wire-rendering-port--the-as-objectmodel-config-override-is-gone-and-why
timestamp: '2026-12-08T18:57:25.379177+00:00'
title: The `as_Object.model_config` override is gone, and why
type: note
---

**Archived:** 2026-12-08
**Reason:** redundant — the rule and its ratchets are ARCH-12-001, ARCH-12-002 and ARCH-21-002, whose verification fields name the same four tests
**Superseded by:** ARCH-12-001, ARCH-12-002, ARCH-21-002

---

## The `as_Object.model_config` override is gone, and why

**Rule:** never make a wire class subclass `CoreRecord` or `CoreObject` to reuse a
field or hook. `as_Base` stands on `pydantic.BaseModel` directly (ARCH-12-001)
and core has exactly two roots (ARCH-12-002); with no cross-branch inheritance,
`validate_assignment` from `CoreRecord` has no MRO path to leak into the wire
branch (ARCH-21-002), so `as_Object` needs no override to cancel it.

Ratchets: `test_wire_vocabulary_inherits_nothing_from_core` and `TestCoreRoots`
in `test/architecture/test_hierarchy_invariants.py`,
`test_core_roots_are_not_shared_with_the_wire_branch` in
`test/architecture/test_validate_assignment_ratchet.py`, and
`test_as_base_stands_directly_on_base_model` in
`test/wire/as2/vocab/base/test_wire_base_hierarchy.py`.
