---
source: NOTES-bt-canonical-reference--anti-pattern-reference
timestamp: '2026-12-08T18:55:36.507251+00:00'
title: Anti-Pattern Reference
type: note
---

**Archived:** 2026-12-08
**Reason:** redundant — every rule is a spec requirement: the post-BT cascade is BT-06-006
(with BT-22-006); BT-IDM-01 is BT-22-001/006; BT-IDM-02 is BT-22-002/004/005 (and its
suggested `use_cases/_helpers` home contradicted BT-22-005 and BTND-04-003); BT-IDM-03 is
BT-22-003, which carries the same smell signals, with BTND-02-001.
**Superseded by:** BT-06-006, BT-22-001..006, BTND-02-001, BTND-04-003

---

### Anti-Pattern Reference

#### DO NOT: post-BT procedural cascade

Calling a use case from `execute()` after the tree succeeds (e.g. running
`SvcEngageCaseUseCase` once validation returns SUCCESS) violates BT-06-006.
Compose the cascade as a child subtree (validate subtree, then
`create_prioritize_subtree`, under one Sequence) so the whole behavior is
visible by reading the tree.

#### BT-IDM-01: BT node calling a use case

A BT node's `update()` MUST NOT instantiate or call a use case. Use cases
*create* BTs; a node calling one builds a BT→UseCase→BT chain that cannot be
audited or preempted. Model the multi-step workflow as a child subtree of the
current tree (BT-06-001, BT-06-006).

#### BT-IDM-02: BT node importing from use-case modules

BT nodes in `vultron/core/behaviors/` MUST NOT import from
`vultron/core/use_cases/`; the dependency runs `use_cases/ → behaviors/` only.
A helper needed by both layers moves to a shared module (e.g.
`vultron/core/use_cases/_helpers` or a domain-model method).

#### BT-IDM-03: God BT nodes

A leaf node's `update()` SHOULD NOT exceed ~20–30 lines of logic; complexity
belongs in tree *structure*. Smell signals:

- more than 3–4 responsibilities (read, validate, create, persist, broadcast)
- multiple `dl.save()` calls in one `update()`
- boolean constructor parameters (`advance_to_accepted=True`) that silently
  activate optional branches
- internal `if/else` chains that should be `Sequence`/`Selector` children

Fix: decompose into a named subtree of single-responsibility leaves; the
subtree factory becomes the visible documentation of the workflow (BTND-02-001;
`notes/bt-design-patterns.md`).
