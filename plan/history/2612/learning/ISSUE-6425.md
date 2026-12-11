---
title: "The generated ontology layers rest on ADR-0238 alone, with no spec requirement for their tests to mark"
type: learning
timestamp: "2026-12-10T00:00:00Z"
source: ISSUE-6425
signal: spec-gap
---

**Trigger.** You add or check a generated ontology layer
(`vultron/metadata/ontology/`), or write the drift check (#6429), and look
for the requirement a test should carry in `@pytest.mark.spec`.

**Claim.** ADR-0238 generated one requirement, IMPLTS-06-003, which covers
only where `rdflib` may live. Nothing in `specs/` states what the layers
must hold: that the wire-term layer declares exactly the context's terms,
that a semantic type carries its pattern, that a Vultron term is declared
by one layer only, or that each generated file has a write command and a
check. The tests in `test/metadata/ontology/` enforce all four, citing the
issue's acceptance criteria, with no spec marker.

**Evidence.** PR #7297 (#6425): `spec-backstop` reports "no deterministic
signal" for every module under `vultron/metadata/ontology/`, and
`spec-dump --adr ADR-0238` lists only IMPLTS-06-003.

**Corroboration to look for.** #7249, #6426 and #6429 add layers and the
drift check on the same footing. If they also find no requirement to mark,
a VM or IMPLTS group for the generated ontology is due.

**Corroborated by #6426.** The state-machine layer
(`vultron/metadata/ontology/state_machines.py`) found no requirement either.
SM-11 governs the generated statecharts, not the ontology's projection of
the same tables, so `test/metadata/ontology/test_state_machines.py` cites
the issue's acceptance criteria with no spec marker. Three layers now rest on
ADR-0238 alone, so the VM or IMPLTS group this file asks for is due.

**Resolved by #7308.** The VM-11 group in `specs/vocabulary-model.yaml` states
what each generated layer declares and from which code, that one layer declares
each term, the write command and in-sync check, the drift check and the formal
report, and the tests in `test/metadata/ontology/` carry its markers.
