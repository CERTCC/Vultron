---
title: Lifecycle-Staged Domain Types
status: active
kind: guidance
description: >
  How to use lifecycle-staged domain types (ADR-0033, LST-01 to LST-05): narrow
  with model_validate at the edge (works on dl.read() results), and advance a
  case through the write path that already owns the data.
related_specs:
  - specs/lifecycle-staged-types.yaml
  - specs/architecture.yaml
related_notes:
  - notes/domain-validation.md
  - notes/case-state-model.md
  - notes/status-dimension-objects.md
  - notes/consent-in-participant-status.md
relevant_packages:
  - vultron/core/models
  - vultron/core/states
---

# Lifecycle-Staged Domain Types

The milestone rule, the staged family and the stage-is-derived rule are LST-01 to
LST-05; decision and rejected alternatives: ADR-0033; types:
`vultron/core/models/staged_case.py`. This note holds how to narrow and how a case
advances.

## Narrow With `model_validate` at the Edge

Staged subtypes share `type_="VulnerabilityCase"`, so the DataLayer stores one
table and rehydrates the **base** type; register only the base type in
`CORE_VOCABULARY`. A function needing a narrowed type
validates at its entry boundary:

```python
embargoed = EmbargoedCase.model_validate(case)   # raises if no active embargo
```

The subtype's `model_validator` **is** the promotion logic; write no separate
promotion function. It raises at the boundary, never returns `None` into core
(ADR-0032). This works on a real `dl.read()` result, not only on a
core-constructed object (`test_staged_case.py`,
`TestDataLayerRoundTrip::test_promotion_works_on_a_real_datalayer_read`).
An upstream BT guard such as `HasActiveEmbargoNode` is an alternative placement
for the same precondition, not evidence that promotion fails.

## The Write Path Stays the Existing One

Advancing a case goes through the write path that already owns the data: an
embargo becomes active through an `EmbargoLifecycle` register step, and
`active_embargo` is a read-only view of the register's `ACTIVE` entry
(ADR-0212). Do not add transition constructors such as
`case.to_embargoed(embargo)`: a second write path would diverge from the
existing one (ADR-0033, CONCERN-1912). Reopen only on **two or more distinct
classes of write error** observed at promotion sites (for example, promoting to
`EmbargoedCase` from a case whose register has no `ACTIVE` entry).
