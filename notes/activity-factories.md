---
title: "Activity Factories — Design Rules"
status: active
kind: guidance
tags: [factories, wire, outbound-activities, as2]
description: >
  Where the activity-factory rules live (AF-01 to AF-09 and
  vultron/wire/as2/factories/AGENTS.md), and why a core object is rendered
  through the port rather than dumped and revalidated.
related_specs:
  - specs/activity-factories.yaml
related_notes:
  - notes/activitystreams-semantics.md
  - notes/architecture-hexagonal.md
  - notes/wire-core-boundary.md
  - notes/wire-artifact-immutability.md
  - notes/core-wire-rendering-port.md
relevant_packages:
  - vultron/wire/as2/factories
  - vultron/wire/as2/vocab/activities
---

# Activity Factories — Design Rules

Operating rules: `vultron/wire/as2/factories/AGENTS.md`. Spec:
`specs/activity-factories.yaml` (AF-01 through AF-09). The factory inventory is
`vultron/wire/as2/factories/__init__.py` (`__all__`); one module per domain
(`report.py`, `case/`, `embargo/`, `case_participant.py`, `actor.py`,
`sync.py`, `fault.py`) mirrors `vocab/activities/`.

## Render Core Objects Through the Port, Never Dump-and-Revalidate

Do not convert a core object to a wire class with
`wire_cls.model_validate(core_obj.model_dump(...))`. A dump/revalidate round trip
has nowhere to record that a field differs in type or name between the two
sides, so it fails with a `ValidationError` that does not name the wrong
conversion path. A paired domain type needs no conversion at all: its wire shape
is the core object's own aliased dump, produced by `WireRenderPort` (ARCH-20-001,
ARCH-20-002). `from_core()` and `_field_map` on the wire base classes are this
same round trip; do not add new overrides or callers. See
[core-wire-rendering-port](core-wire-rendering-port.md).
