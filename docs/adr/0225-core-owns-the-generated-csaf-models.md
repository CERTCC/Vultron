---
status: proposed
date: 2026-12-02
created: 2026-12-02
updated: 2026-12-02
revision: 1
deciders: Allen D. Householder
consulted: >-
  Claude Opus 5.5; the Epic #6788 run of Issue #6780; ADR-0208; ADR-0220;
  specs/architecture.yaml ARCH-01, ARCH-22; specs/csaf-report-content.yaml CSAF-05
informed: []
stakeholder_type: [project-contributor]
---

# Core Owns the Generated CSAF Models

## Context and Problem Statement

The CSAF 2.1 models are generated from the pinned local copy of the schema, and a test fails when a fresh generation differs from the committed models (CSAF-05-002, CSAF-05-003).
They were generated into the wire layer, because only the reader and the projection of CSAF documents used them.

A case now holds CSAF-shaped records of its own.
A vendor's participant record holds its products in CSAF's full product name format, and their statuses in CSAF's product status format, adopted rather than mirrored ([ADR-0220](0220-affected-products-live-on-the-vendors-participant-record-as-authored-status-claims-and-fix-readiness-stays-binary.md)).
Those records are domain objects, and the domain does not import the wire.
So the domain cannot use the generated types where they are.

## Decision Drivers

- One definition of each CSAF type, with no hand-written copy of its fields or values kept elsewhere.
- One generation path from the pinned copy, held by one freshness check.
- The layer rule stays one-directional: the domain never imports the wire, and the wire may import the domain's models.

## Considered Options

- The domain owns the generated CSAF models.
- Hand-write the domain's CSAF types in CSAF's structure, held to the generated models by a drift test.
- Generate a second copy of the CSAF types into the domain from the same pin.

## Decision Outcome

Chosen option: "The domain owns the generated CSAF models", because it gives each CSAF type one definition that both layers can use, and keeps one generation path and the import rule one-directional, as [ADR-0208](0208-core-owns-the-as2-base-vocabulary.md) did for the AS2 base vocabulary.

The generated models are a package of the domain's models.
The generator writes them there, and the freshness check compares them there.
The wire's CSAF reader and projection import them from the domain, and no second home or re-export of them is kept.

The generated models stay the schema's own structure.
They are never edited by hand, so the conventions written domain models follow, such as a docstring and validated assignment, do not reach them; the freshness check holds them to the schema instead.
A domain record that adopts a CSAF structure composes the generated types and adds only what Vultron needs beside them, such as its own id.

### Consequences

- Good, because a domain record in CSAF's format uses CSAF's own types, so a CSAF document maps in and out with no translation table.
- Good, because a change to the pinned draft is one regeneration, for both layers.
- Neutral, because the domain's models include the whole generated CSAF document model, most of which only the wire reads.
- Bad, because a generated model does not validate an assignment, so domain code must build a new value rather than change a generated one in place.

## Validation

The freshness check regenerates the models from the pinned copy and compares them with the committed package in the domain's models.
The layer-import ratchets keep the domain from importing the wire, and the architecture scans of written domain models leave out the generated package by name.

## Pros and Cons of the Options

### The domain owns the generated CSAF models

- Good, because both layers share one definition of each CSAF type.
- Bad, because generated code that is not written to the domain's conventions sits among the domain's models.

### Hand-write the domain's CSAF types, held by a drift test

- Good, because the domain holds only the types it uses.
- Bad, because every adopted field and value is copied by hand, which is the mirror ADR-0220 rejects.

### Generate a second copy into the domain

- Good, because the wire's models stay where they are.
- Bad, because two generation paths and two freshness checks must be kept in step for one schema.

## More Information

Generated spec requirements: `csaf-report-content.yaml` CSAF-05-003 names the domain's package as the committed models.
