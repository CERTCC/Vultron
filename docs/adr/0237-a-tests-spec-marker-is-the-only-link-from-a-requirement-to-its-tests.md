---
status: proposed
date: 2026-12-09
created: 2026-12-09
updated: 2026-12-09
revision: 1
deciders: Allen D. Householder
consulted: >-
  Claude Opus 5.5; the planning interview of Issue #6159;
  specs/meta-specifications.yaml MS-10; specs/spec-registry.yaml SR-05, SR-07;
  notes/spec-authoring-rules.md
informed: []
stakeholder_type: [project-contributor]
---

# A Test's Spec Marker Is the Only Link from a Requirement to Its Tests

## Context and Problem Statement

A requirement in `specs/*.yaml` links to its tests in two places.
The test carries `@pytest.mark.spec("<ID>")`, and the requirement's `verification:` clause often writes out the test's path as well, as a file, a directory or a pytest node such as `file.py::test_name`.
About 2,900 clauses name a test this way.

The two records state the same fact, so lint rules exist only to keep them in agreement: a named test must exist (MS-10-010), and a named file must carry the marker (MS-10-011).
A path in a clause breaks when someone renames or moves the test, and someone must then edit the spec.
A marker moves with its test.

Which record should say *which tests* check a requirement, and what does a requirement owe when no test checks it?

## Decision Drivers

- A link that must be written twice drifts, and every drift costs a spec edit.
- A requirement whose check nobody can find is an unbacked claim.
- A `MUST` gap must not survive the pull request that makes it; a `SHOULD` gap may wait, but only by a decision someone can see.
- Some requirements govern conduct that no test can observe, and those must say so rather than pass in silence.
- No guard may compare against a committed count, because concurrent pull requests race on it.

## Considered Options

- The marker is the only link, and no clause names a test.
- The marker is the main link, and clauses drop only pytest node IDs but keep test file names.
- Keep both links, and add only a view of the marked tests.
- A separate test-ID marker, `@pytest.mark.tid("T-…")`, that clauses cite.

## Decision Outcome

Chosen option: "The marker is the only link, and no clause names a test", because it is the only option that removes both the duplication and the rename breakage.

A `verification:` clause states the property its check inspects, since a marker says which requirement a test is for but not which part of it the test proves.
It names no test.
When the check is not a marked test, the clause names that check, such as a `spec-lint` rule, a CI workflow or a script.
A requirement that no test can check has no marked test, and its clause begins with `Untestable:` and explains why.
Tooling sees only that an explanation is there; the reviewer judges whether the reason is sound, and an absent or weak reason fails review.

Each `MUST`-tier or `SHOULD`-tier requirement has a marked test, a clause naming another check, an `Untestable:` clause, or a `verification_debt:` marker.
The tier decides how a gap may be deferred:

- A `MUST` gap is fixed in the pull request that makes it, because a new `MUST`-tier debt marker is refused.
- A `SHOULD` gap may be deferred with a debt marker that names its owner issue, and the review of the pull request that adds it is the permission.

`spec-dump --tests` lists a requirement's marked tests on request; it does not list them by default, because the marker links are several times the size of the paths that clauses lose.

The existing backlog is migrated spec file by spec file.
A migration owner table maps each file that still breaks a rule to the issue that migrates it.
A pull-request guard stops the backlog from growing in any file, and a file that leaves the table is held to the rules as hard errors from then on.
When the table is empty, the rules that exist only for named test paths retire with their code.

### Consequences

- Good, because renaming or moving a test never forces a spec edit.
- Good, because one record has nothing to keep in agreement, so the agreement rules retire.
- Good, because every requirement's gap is visible, and the tier decides who may defer it.
- Bad, because a reader can no longer see the tests in the clause and must ask `spec-dump --tests`.
- Bad, because the migration edits about 3,100 requirements and adds the missing markers first, which is a multi-PR effort.

## Validation

The rules this decision generates carry marked tests that the migration adds: spec-lint fails a clause that names a test and a requirement with none of the four items in a file outside the owner table, and the pull-request guards fail any growth.
Review judges each `Untestable:` explanation and each `SHOULD` deferral.

## Pros and Cons of the Options

### The marker is the only link, and no clause names a test

- Good, because the link is written once and moves with the test.
- Good, because clauses shrink to the property they check.
- Bad, because the largest migration, about 2,900 clauses, plus the markers that named tests lack.

### Drop only pytest node IDs, keep test file names

- Good, because the migration is about a quarter of the size.
- Bad, because a file rename still breaks the spec, and the link is still written twice.
- Bad, because the rest of the paths would need a second migration later.

### Keep both links, and add a view of the marked tests

- Good, because nothing is migrated.
- Bad, because the duplication and the rename breakage both remain.

### A separate test-ID marker

- Good, because a clause could cite a short, stable token.
- Bad, because it adds a third set of IDs to issue, keep unique and look up, while the spec ID is already the stable key and a test's node ID is already unique.

## More Information

Planned in Issue #6159.
The migration, the guards and the `spec-dump` flag are tracked by the Epic that #6159 belongs to.

The same change amends the debt-marker rules so that a `SHOULD`-tier marker records a deferral, and widens the marker obligation to a test of every kind.

Generated spec requirements: `meta-specifications.yaml` MS-10-030 through MS-10-042; `spec-registry.yaml` SR-07-029 and SR-07-030.
