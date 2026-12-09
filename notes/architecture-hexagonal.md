---
title: Hexagonal Architecture Overview
status: active
kind: guidance
description: >
  Adapter categories, connector rules and the architecture review checklist.
  The layer model and wire pipeline are in docs/reference/code/
  hexagonal_architecture.md; the layer rules are ARCH-01 to ARCH-08.
related_notes:
  - vultron/core/ports/AGENTS.md
  - notes/architecture-adapters.md
  - notes/domain-validation.md
  - notes/use-case-protocol.md
  - notes/activity-factories.md
  - notes/datalayer-design.md
  - notes/inbox-orchestration.md
  - notes/inbox-pipeline.md
  - notes/predicates-rule-layer.md
related_specs:
  - specs/architecture.yaml
  - specs/case-event-history.yaml
relevant_packages:
  - vultron/core
  - vultron/wire/as2
  - vultron/adapters
  - vultron/shadow
---

# Hexagonal Architecture Overview

The layer model, the wire-format pipeline and the package layout are described for
readers in `docs/reference/code/hexagonal_architecture.md`; the layer rules are
ARCH-01 to ARCH-08. This note holds the adapter categories, the connector rules and
the review checklist.

---

## Adapter Categories

This note holds the canonical list; `notes/architecture-adapters.md` covers
adapter patterns and boundary invariants.

- **Driving adapters** (`adapters/driving/`): receive external input and trigger
  core execution (HTTP inbox, CLI, MCP).
- **Driven adapters** (`adapters/driven/`): implement outbound dependencies core
  calls through ports (persistence, delivery).
- **Connector adapters** (`adapters/connectors/`): translate to and from
  third-party trackers and systems at the boundary.
- **Wire adapters** (`wire/as2/`): the parser/extractor stage of the inbound
  pipeline.

Do not mix driving and driven concerns in one module: a feature that needs both
directions gets one module in `adapters/driving/` and one in `adapters/driven/`.

### Connector Directions

- A connector's directions are the core ports it implements for outside systems.
  Today there is one, `CaseReader`: read one case by its outside-system id and
  return it as a case reading: a translated case ledger plus its citations,
  inferences, untranslated facts and unobservable facts (ADR-0191, ADR-0197,
  ARCH-05-004, CRD-02-001). A read-write
  port arrives with the gateway decision; add a port only when a caller needs it.
- A one-port connector is complete, because the shadow reads with no write path.
  Declare the port in `vultron/core/ports/`, never in `adapters/connectors/`, so
  core states what it needs and never imports a connector (CRD-01-001,
  ARCH-05-001).
- A connector keeps all its ports in one plugin under `adapters/connectors/`.
  The driving/driven split above is about adapter categories, not connector
  directions: never split a two-port connector across modules (ARCH-05-004).
- A case reader that reads through `vultron/measure/` lives in the case shadow tool's
  package, `vultron/shadow/readers/`, never under `adapters/`: nothing under
  `adapters/` may import the measure layer (CEH-01-001). This is the one
  exception to "a case reader is a connector plugin" (ARCH-05-004), and it fits
  only a reader with nothing to translate, such as the Vultron case reader over
  a ledger file (#6441). A reader that translates an outside system stays a
  connector plugin.
- Never stub a port a connector lacks: a raising write method is still a
  write path a later change can fill in (ARCH-05-005).
- A connector is plumbing, not a capability shape. Whoever calls it names its
  user: the shadow calls a `CaseReader`; a Sentinel or Retriever may too
  (BT-18-013, `CONTEXT.md` § Outside Systems).
- A connector plugs in by being installed: its package declares an entry point
  in the `vultron.connectors` group naming a class with a no-argument
  constructor, and `load_connectors()` in `adapters/connectors/loader.py` finds
  it (ARCH-05-003). Never import a connector by name, so a site adds one with
  no Vultron change.
- The loader refuses the whole load when any entry point fails, naming each:
  one that cannot be loaded or built, has no non-empty `name`, implements no
  core port, or shares its name (ARCH-05-006). A partly loaded set hides a
  packaging mistake until a case needs the missing connector.
- Vultron's own connector, the VINCE case reader, is installed the same way:
  `pyproject.toml` declares it as the `vince` entry point. Never add a stub or
  example plugin to that group: the loader builds every entry point it finds.
- A connector reads its own settings when a request needs them, never in its
  constructor: the loader builds every plugin with no arguments, and a node
  without that connector's settings must still load (#5963).

---

## Review Checklist

**Core (`core/`)**

- [ ] No imports from wire/adapters/frameworks.
- [ ] Domain types only at boundaries.
- [ ] No direct DB/HTTP/queue client construction.

**Wire (`wire/as2/`)**

- [ ] Structural AS2 modeling only.
- [ ] Extractor is sole semantic mapping point.
- [ ] No case/business logic.

**Adapters (`adapters/`)**

- [ ] Driving adapters parse/extract before core calls.
- [ ] Driven adapters stay thin and transport-focused.

**Connectors (`adapters/connectors/`)**

- [ ] Plugins translate at boundaries only.
- [ ] No case/business logic in connector modules: from `vultron`, a connector
  imports only its package, its core ports, core models other than the case
  ledger, errors and primitives (ARCH-05-002, an allow-list in
  `test/architecture/test_connector_boundaries.py`).
- [ ] No method, not even a raising stub, for a core port the connector lacks
  (ARCH-05-005).

### Tests

- [ ] Core tests avoid AS2/HTTP.
- [ ] Wire tests isolate parsing/extraction.
- [ ] Adapter tests mock ports.
