---
status: accepted-provisional
date: 2026-12-04
created: 2026-12-04
updated: 2026-12-04
revision: 1
deciders: Allen D. Householder
consulted: >-
  Claude Opus 5.5; the planning interview of Concern #6796 (2026-12-04)
informed: []
stakeholder_type: [project-contributor]
---

# Each Model Compiles Its Validation Once, and a Field Typed as It Reuses That Code

## Context and Problem Statement

A fresh process that imports the Vultron FastAPI server held a peak of 785 MiB of resident memory on 2026-12-04, before it handled any request.
Building the message classes on first use (#6958) has since brought that import to 365 MiB, but each message class a process builds still compiles the copies described below.
Most of that is native memory the validation library allocates for compiled validators, not Python objects.
Every server container of a multi-party deployment pays it, and so does every test worker that loads the message classes.

A message class names whole domain objects in its fields: an Offer carries a case, the case carries participants and their statuses, and a product record carries a tree of CSAF product models.
The library normally compiles a model's validation code once and lets every field typed as that model call it.
It does not do so for a model with a model-level validator that runs after or around the field checks, because that validator wraps the model's own code.
About 330 of the project's models have such a validator, among them the case, participant, status, embargo, product and actor classes.
Each message class therefore compiles a private copy of every one of them it reaches, and the cost grows with the size of each message's object graph rather than with the number of classes.

The library's maintainers declined the upstream change that would have let these models be reused (pydantic#13522), so the fix has to be the project's own.

How does each process stop paying for a copy of a nested model's validation code per message class, without changing what any message accepts or refuses?

## Decision Drivers

- Memory per process stays small as message and object types are added.
- Strict validation at the parse edge is unchanged: every field accepts and refuses what it does today (ADR-0032).
- Each model-level validator keeps its behavior: it runs once per instance, nested or not, and it runs again when a field of a core object is assigned.
- About 139 after or around model-validator definitions, inherited by about 330 models, exist, so a remedy applied once beats one applied at each of them.
- The remedy does not commit the protocol to carrying whole objects in message fields, a choice the project expects to revisit before production (ARCH-25-009).

## Considered Options

- Compile each model's validation once, and have a field typed as that model call the model's own compiled validator and serializer
- Rewrite the after and around validators to run before the field checks
- Move the after validators to a post-initialization hook
- Type message fields as references (an id or typed reference) and validate the named object as its own step
- Build each class's validation code on first use instead of at import
- Wait for the validation library to reuse these models itself

## Decision Outcome

Chosen option: "Compile each model's validation once, and have a field typed as that model call the model's own compiled validator and serializer", because it is the only option that removes the copies while leaving every validator and every field's accepted input as they are.

The change is made once, on the project's two base classes: the core object model's record root and the AS2 wire vocabulary's root.
A field typed as a Vultron model then reaches that model's own validator and serializer, and no enclosing class compiles a copy.
A prototype on 2026-12-04, measured before the message classes were built on first use (#6958), took the server import to 234 MiB and 6.1 s, against 785 MiB and 9.2 s.

This decision is about how validation code is compiled, not about what a message field holds.
Whether a field carries a whole object, a typed reference or a URI stays the subject of ADR-0198 and ARCH-25-009.
A later decision to carry references in place of whole objects needs nothing from this one, and this one does not argue against it.

### Consequences

- Good, because the memory a process needs grows with the number of model classes, not with the size of every message's object graph.
- Good, because no validator is rewritten, so validators keep running once per instance and keep re-running on assignment.
- Good, because the change lives in two places, so a new model derived from either base gets the sharing without doing anything.
- Bad, because a field no longer exposes the nested model's validation code to the enclosing class, so features that look inside it need explicit handling: choosing among alternative types in a field, the published JSON schemas, and passing validation context through.
- Bad, because the hook relies on the library's schema-customization extension point, so a major library upgrade has to re-check it.

## Validation

- A test shows that a nested model's after validator runs exactly once when the model is validated as a field, as it does alone.
- The existing parse, pattern-matching and round-trip test suites pass unchanged.
- A test checks that a class with a field typed as a model holds no copy of that model's compiled schema, only a call to the model's own code, and runs the check over every message class, including those built on first use (ARCH-26-001).
- CI fails when a test worker's peak memory before its first test exceeds the ceiling the test-budget plugin names (TB-14-015), so a return of the copies in classes built at import shows as a red build.

## Pros and Cons of the Options

### Compile each model's validation once, and have a field typed as that model call it

- Good, because it removes the copies for every model at once.
- Good, because validators and accepted input are unchanged.
- Neutral, because it is compatible with building validation code on first use, and both can be applied.
- Bad, because union choice and JSON schema output need explicit handling (see Consequences).

### Rewrite the after and around validators to run before the field checks

A before validator leaves the model's own code reusable.

- Good, because it uses the library's ordinary reuse with no hook.
- Bad, because a before validator sees raw input: unparsed strings, either spelling of a field name, a nested object as a mapping or an instance.
  Each of about 139 checks would re-implement part of the parse, and a mistake in one admits bad data silently.
- Bad, because it changes each check's code, so each needs its own review and tests.

### Move the after validators to a post-initialization hook

- Good, because the check sees typed fields and the model stays reusable, and an error raised there still reports its field location.
- Bad, because the hook does not run again when a field is assigned, and core objects rely on assignment re-running their checks (ARCH-21).
- Bad, because subclasses then have to chain the hook by hand, where model validators compose by inheritance.

### Type message fields as references and validate the named object as its own step

- Good, because a message class would then reach little of the object graph.
- Bad, as a memory fix, because it changes the protocol's message shapes and pattern matching (SE-01-006) to solve a compilation problem the library can solve without them.
- Neutral, because carrying references remains open as a protocol decision in its own right (ARCH-25-009); this decision neither makes nor forecloses it.

### Build each class's validation code on first use instead of at import

- Good, because a process pays only for the classes it uses.
- Bad, as the remedy, because the first message of each type still compiles its private copies, so a server that receives many types pays most of the cost anyway.
- Neutral, because it complements the chosen option and is already in place for the message classes (#6958, 785 to 365 MiB).

### Wait for the validation library to reuse these models itself

- Good, because it would need no project code.
- Bad, because the maintainers declined that change (pydantic#13522) and chose a different fix for the related double-run defect (pydantic#13581).

## More Information

- Source: Concern #6796 and its Epic #6795.
- If the library later reuses models with after and around validators, the hook can be removed and ARCH-26 still holds.

Generated spec requirements: `architecture.yaml` ARCH-26-001 through ARCH-26-003; `testability.yaml` TB-14-015.
