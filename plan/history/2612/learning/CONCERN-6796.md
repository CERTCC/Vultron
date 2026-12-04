---
source: CONCERN-6796
timestamp: '2026-12-04T20:44:36.191726+00:00'
title: Every wire vocabulary model carries its own copy of the nested model graph
type: learning
---

Theme: theme:deployable-in-production — find out how to stop the wire vocabulary's compiled validators from duplicating the nested model graph, which is the largest part of every Vultron process's memory.

## Summary

Importing the FastAPI app takes a process to about 540 MB RSS before it does any work. About 414 MB of that is native heap, allocated by pydantic-core for the 617 compiled model validators. Most of it is wire AS2 activity classes, each of which compiles its own private copy of much of the vocabulary graph.

## Surface Symptom vs. Underlying Problem

- **Surface reading:** test workers and loaded gates run out of memory, so shrink the pytest worker count, or the leak fixed in #6793 was the problem.
- **Underlying problem:** wire activity fields are typed with full nested classes, for example `object_: _OfferCaseParticipantActivity`, which reaches a case and its participants, reports and so on. Pydantic does not share definitions across top-level models, so each of about 250 wire models carries its own copy of the nested graph. The cost grows with the vocabulary and is paid by every process: production actor servers, every xdist worker and every demo container.
- **Keep:** strict validation at the parse edge (ADR-0032), so core receives fully validated objects; `object_` matching strict by default (SE-01-006); core never importing wire (ARCH-01-001).

## Category

Performance and resource footprint.

## Severity

High.

## Evidence

Measured 2026-11-20 on `main`, single process (`-I`, `PYTHONPATH=` cleared):

| Import stage | RSS |
|---|---|
| pydantic, FastAPI, SQLAlchemy, SQLModel, py_trees | ~71 MB |
| `vultron.wire.as2.vocab.objects` | 110 MB |
| `vultron.wire.as2.vocab.activities` (first submodule pulls the rest) | 368 MB |
| `vultron.adapters.driving.fastapi.main` | 539 MB |

- `/proc/self/smaps`: 414 MB `[heap]`, 100 MB anonymous mappings, and every shared library under 6 MB. `tracemalloc` sees only 115 MB of Python allocations, so the rest is native (pydantic-core, Rust).
- 617 complete pydantic models; their `__pydantic_core_schema__` reprs total about 104M characters.
- The largest are wire activities at about 2.1–2.3M characters each: `_RejectCaseParticipantOfferActivity`, `_AcceptCaseParticipantOfferActivity`, `_UndoCaseOwnershipTransferActivity`, `_EmAcceptEmbargoActivity`, `_EmRejectEmbargoActivity`, `_ProposeCaseOwnershipTransferActivity` and others.
- `_RejectCaseParticipantOfferActivity`'s schema holds 91 nested model nodes and 2,970 definition-refs. One `SchemaValidator` built from it costs about 6.1 MB; `VulnerabilityCase` (0.79M characters) costs about 1.5 MB.
- pydantic 2.14.3, FastAPI 0.162.2, Python 3.14.
- Unverified: the app's routes add about 170 MB on top of the vocabulary, possibly FastAPI building per-route validators that repeat the wire schemas.

## Impact if Ignored

- Each actor node pays about 400 MB of fixed memory, more with every vocabulary type added. A multi-actor deployment or demo pays it per container.
- Each xdist worker starts at about 540 MB and reaches about 750 MB after its first in-process demo test, so a 16-worker local gate needs about 12 GB. That is the dominant reason loaded gates are killed by the out-of-memory killer (#6727, PR #6793).
- Import time grows the same way.

## Suggested Action

Decide on a remedy after measuring the options; the structural ones probably need an ADR.

1. **Measure `defer_build=True`** on the wire vocabulary models, so a validator is built on first use. It only helps if parsing an inbound payload doesn't build every class's validator; measure RSS after a representative inbox run.
2. **Type nested activity fields more loosely**, as a reference or id union, with the nested object validated as its own step or looked up. This changes how strict pattern matching is (SE-01-006), so it needs an ADR.
3. **Share one vocabulary validator or TypeAdapter** for the nested types, instead of a copy per top-level model.
4. **Attribute the routes' ~170 MB share** and stop FastAPI from rebuilding the wire models per route, for example by parsing the raw body once.

The decision should state a memory budget per process that a guard can check.

---

**Resolved**: 2026-12-04 — implementation tracked in #6972 and #6973; #6958 (build the message classes on first use) merged meanwhile in PR #6962, taking the server import from 786 to 365 MiB.

Root cause found in planning: pydantic reuses a nested model's compiled validator except for a model with an `after`/`wrap` `model_validator`, and about 330 Vultron models have one. A prototype hook on the two base classes took the server import from 785 MiB to 234 MiB. ADR-0233 records the remedy and the rejected options (before validators, post-init hooks, reference-typed fields as a memory fix, waiting on pydantic), and leaves carrying references in place of whole objects open as a separate protocol decision. The guard is one failing check in the existing test-budget plugin, not a separate test.

Docs PR: https://github.com/CERTCC/Vultron/pull/6971.
Spec: `specs/architecture.yaml` ARCH-26, `specs/testability.yaml` TB-14-015.
