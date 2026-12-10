---
status: accepted-provisional
date: 2026-12-09
created: 2026-12-09
updated: 2026-12-09
revision: 1
deciders: Allen D. Householder
consulted: >-
  Claude Opus 5.5; the grill-me interview on Epic #6423 of 2026-12-09; #2945;
  #5260; #6351; #6431; ADR-0069; ADR-0083; ADR-0106; ADR-0162; ADR-0197; ADR-0207
informed: Vultron implementers
# The ontology's entry file, catalog and per-system directories do not exist yet.
lint_suppress: [phantom_path_ref]
stakeholder_type: [project-contributor]
---

# The Ontology Is the Map Between Vultron's Protocol and Outside Systems, Generated From the Code Where the Code Defines It

## Context and Problem Statement

The repository holds a set of Web Ontology Language (OWL) files under `ontology/`, written in 2023 and 2024 while the formal protocol was translated onto ActivityStreams 2.0 (AS2).
The same directory holds pinned copies of the W3C ActivityStreams vocabulary, `activitystreams2.owl` and `activitystreams.ttl`, which a test reads to check the wire classes' AS2 hierarchy.
Nothing reads the Vultron-authored files, they declare namespaces that do not resolve, and they model one class per formal message, which the implementation no longer does ([ADR-0083](0083-formal-message-set-and-as2-vocabulary-are-different-shapes.md)).
IMPLTS-06-003 removed the RDF libraries because nothing read the files.

Vultron now has to be mapped onto other systems.
The case shadow reads VINCE, the coordination platform CERT/CC runs, and the documentation maps Vultron onto CSAF, SSVC, three ISO/IEC disclosure standards and, later, the FIRST services frameworks.
Each mapping is a prose crosswalk page with its own table layout.
Only the VINCE page has code tied to it, and that code holds a hand-copied subset of the page's rows.

An implementer bridging another system needs one machine-readable description of what Vultron is, as the code defines it, and one way to state how the other system's terms relate to it.
What should the ontology be, what does it cover, and how does it stay in step with the code?

## Decision Drivers

- The ontology describes the protocol as implemented, not as it was in 2023, and cannot silently fall behind the code again.
- What the code defines is data the code generates, not metadata a person keeps beside the code, even when the metadata lives in the code.
- Every outside system joins the same way, so one check and one reader cover all of them.
- The files are compact enough for efficient use by language models and load in the Protégé editor.
- No RDF library enters a deployed image.
- The ontology shows where the implementation goes beyond the formal protocol, so that formality can be added later where the project chooses.

## Considered Options

Coverage of behavior:

- Handler only: each semantic type names the handler that runs on receipt.
- Effects: each semantic type names its handler, the state transitions it causes and the messages its handler may send.
- Full behavior trees: every node and condition of each handler's tree.

Source of the messages a handler sends:

- Hand-written: a person lists each handler's replies in the ontology.
- Declared: each emit node carries a label naming the semantic type it sends, checked by a test.
- Mined: a script follows each emit node's factory call to the wire class it builds.
- Built from: each emit node is constructed from the semantic type it sends, and a generator walks each handler's built tree.

Tooling:

- No RDF library: write every file as JSON-LD and check it with plain JSON code.
- `rdflib` as a development dependency only.

Outside-system mappings:

- One format per crosswalk page, as today.
- One Turtle model and one SSSOM mapping set per outside system.

## Decision Outcome

Chosen options: "Effects", "Built from", "`rdflib` as a development dependency only" and "One Turtle model and one SSSOM mapping set per outside system", because together they make the ontology the one map between Vultron and outside systems, generated from the code wherever the code defines the content.

### The ontology is a maintained product with three layers

1. A generated Vultron layer describes the protocol as the code defines it.
2. A hand-written Vultron layer holds only the relationships no code source holds, and declares no term the generated layer declares.
3. One model per outside system describes that system's terms as it defines them, with one mapping set relating those terms to the Vultron layers.

### What the Vultron layers cover

- Each semantic type, and the AS2 activity pattern that carries it.
- Each domain object and its fields.
- The states and transitions of the six state machines: Report Management (RM), Embargo Management (EM), Participant Embargo Consent (PEC), and the three parts of the case state (the vendor fix path VF, the deployer path D, and the public state PXA).
- The case-state events.
- For each semantic type, the handler that runs on receipt, the transitions it causes and the semantic types its handler may send.

The steps inside a handler's behavior tree are not part of the ontology.

### Where each part comes from

- Wire terms come from the declarations `docs/ns/context.jsonld` is generated from: the wire classes' vocabulary namespaces, the core classes' wire type map and the declared Vultron properties (`vultron/metadata/wire_context/sync.py`).
- States and transitions come from the core transition tables.
- The transitions a semantic type causes come from the transition each occasion declares (MSM-08-012), checked against the core transition tables, never against a generated statechart.
  Occasions do not declare their transitions yet: #5260 adds the declarations and checks them against the core transition tables.
- The messages a handler may send come from its built tree.
  Each emit node is constructed from the semantic type it sends and builds its message from that type, so what the node is said to send and what it sends are one value.
  Because a tree has one fixed shape (BT-25-001, [ADR-0207](0207-a-tree-has-a-fixed-shape-and-every-act-runs-one.md)), a generator can build each handler's tree without running it and collect the semantic types of its emit nodes.
  A branch that sends one of several messages contributes each of them as a message the handler may send.
  A separate decision record governs the change to how emit nodes are built.
- A cascade, in which receiving one message makes the receiver send the next, is the chain of "this message runs this handler, which may send that message" and is not recorded separately.
- The request each reply answers, read from the semantic registry's nested patterns and its `answers` field, and the `as:inReplyTo` restrictions of the 2024 files are cross-checks on the generated replies, not sources.

A generated file has a write command and a check that fails when the committed file differs from a fresh generation, in the same way as `docs/ns/context.jsonld`.

### Namespace and files

- Vultron terms use the namespace `https://certcc.github.io/Vultron/ns#` that [ADR-0069](0069-vultron-namespace-uri.md) chose, unversioned as [ADR-0106](0106-versioning-machine-facing-interfaces.md) keeps it, with a version only in file paths.
- The `http://www.cert.org/ns/` namespaces of the 2024 files are retired.
- Every ontology file the project writes or generates is Turtle; the pinned W3C ActivityStreams files keep their published formats.
- One entry file, `ontology/vultron.ttl`, imports every layer, and a Protégé catalog file, `ontology/catalog-v001.xml`, resolves each import to its local file, so opening the entry file in Protégé loads the whole ontology.
- The Vultron-authored 2024 files are reference input for the rewrite and are removed once the layers that replace them exist.
  The pinned W3C ActivityStreams files stay.

### Outside systems

- Each outside system has one directory, `ontology/<system>/`, holding a Turtle model of its terms under its own namespace and one mapping set in the Simple Standard for Sharing Ontological Mappings (SSSOM).
- A mapping set is a TSV file whose rows relate an outside term to a Vultron term with a Simple Knowledge Organization System (SKOS) match relation and a justification.
  Its Turtle rendering is generated, so Protégé loads it too.
- A drift check fails when a mapping set or a hand-written file names a Vultron term that no generated layer declares.
- A mapping rule with a condition, such as "a VINCE case marked Inactive means CERT/CC closed the report", is not a term match and is outside this decision.
  Such rules stay in the connector that applies them ([ADR-0197](0197-a-case-reading-reports-its-inferences-and-what-its-source-cannot-observe.md)).

### Tooling

- `rdflib` is a development dependency only: tests and the generators under `vultron/metadata/ontology/` use it, and no runtime dependency or other module under `vultron/` does.
- Every deployed image is built with a plain `uv sync`, which installs uv's default dependency groups, so `rdflib` goes in a group that only the test and development environments install by name, not in the default `dev` group.
- `owlready2` stays out.

### Where the implementation goes beyond the formal protocol

- A generated report lists what the Vultron layers declare that the formal protocol does not, such as a semantic type or occasion with no protocol shorthand, as the shorthand bridge (MSM) records it.
- The report informs a choice to add formality later and does not fail a build.

### Docs

The ontology pages under `docs/reference/ontology/` return to the published site once the generated layers exist.

### Consequences

- Good, because an implementer bridging a system states the mapping once, as data, against terms the code guarantees exist.
- Good, because the generated layers and the drift check stop the ontology from falling behind the code again.
- Good, because the messages a handler sends become data the code generates, with nothing beside the code to keep in step.
- Good, because the formal-coverage report shows where formality could be added, without blocking work that goes beyond it.
- Bad, because building emit nodes from their semantic type is a refactor of every emit node, governed by its own decision record.
- Bad, because a development dependency returns, the RDF ban narrows to the deployed images, and the test and development environments must install its group by name.
- Neutral, because conditional mapping rules stay in connector code until a second system shows what a rule format needs.

## Validation

- IMPLTS-06-003 refuses `rdflib` in runtime dependencies, in default dependency groups and in modules under `vultron/` other than the generators, refuses `owlready2` everywhere, and `test/architecture/test_no_rdf_dependencies.py` checks it.
- Each generated file's check fails when the committed file differs from a fresh generation.
- The drift check fails on a Vultron term that a mapping set or hand-written file names and no generated layer declares.

## Pros and Cons of the Options

### Handler only

- Good, because `use_case_map()` gives it with no new code.
- Bad, because a mapping cannot say what a message changes, so nobody can check whether a mapping onto it is right.

### Effects

- Good, because it gives a mapping the message and what the message causes.
- Bad, because the replies need a new source in the code.

### Full behavior trees

- Good, because it is complete.
- Bad, because it is large, and its format overlaps the open question of publishing behavior trees (#2027).

### Hand-written replies

- Bad, because they drift from the code with nothing to catch it.

### Declared replies

- Good, because a test catches a label that disagrees with the factory call.
- Bad, because the label is metadata beside the code that a person keeps in step.

### Mined replies

- Good, because no code changes.
- Bad, because the trace depends on how each node is written and loses a node without an error.

### Replies built from the semantic type

- Good, because what a node is said to send and what it sends are one value.
- Bad, because every emit node changes.

### No RDF library

- Good, because no dependency returns.
- Bad, because the drift check has to understand RDF structure in project code, and hand-written mappings in JSON-LD are clumsy to write and review.

### `rdflib` as a development dependency only

- Good, because tests parse and check every file with a maintained library.
- Neutral, because the deployed images stay free of RDF libraries.

### One format per crosswalk page

- Bad, because every reader and check needs code for each format.

### One Turtle model and one SSSOM mapping set per outside system

- Good, because SSSOM is a community standard for term mappings that people can read and review as text.
- Bad, because SSSOM states term matches only, so conditional rules need another home.

## More Information

The decision came from the grill-me interview on Epic #6423 of 2026-12-09, which reshaped #6424.
Task #5260 moved into Epic #6423 and checks occasions' triggers against the core transition tables, so nothing here waits on the statechart format question (#6351).

These issues build the parts this decision describes:

- #6425 generates the wire terms and semantic types.
- #6426 generates the six state machines from the core transition tables.
- #7249 generates the core objects and case-state events.
- #5260 makes each occasion declare the transition it carries.
- #7250 builds each emit node from the semantic type it sends, under its own decision record.
- #7251 walks the built trees for the messages each handler may send and the cascades they form.
- #6427 writes the hand-written relationship layer.
- #6429 adds the drift check.
- #7252 generates the formal-coverage report.
- Epic #7256 plans the outside-system models and mapping sets.

Generated spec requirements: `tech-stack.yaml` IMPLTS-06-003; `vocabulary-model.yaml` VM-11.
