---
stakeholder_type: [project-contributor]
---

# Ontology

The Vultron repository carries a set of [Web Ontology Language (OWL)](https://www.w3.org/TR/owl2-overview/){:target="_blank"} files under `ontology/`.
[ADR-0238](../../adr/0238-the-ontology-is-the-map-between-vultrons-protocol-and-outside-systems-generated-from-the-code-where-the-code-defines-it.md) makes the ontology a maintained product: the map between Vultron's protocol and outside systems, generated from the code where the code defines it.
The first generated layers exist, and the other layers follow.
The files written in 2023 and 2024 translated the formal message types onto the ActivityStreams 2.0 (AS2) vocabulary.
They are reference input for the rewrite, and the generated layers replace them.
No part of the prototype reads either set at runtime.
Until every generated layer exists, the ontology is not published on this site.

{% include-markdown "../../includes/not_normative.md" %}

## The generated files

| File | Subject |
|---|---|
| `vultron.ttl` | The entry file: imports every generated layer, so opening it in the [Protégé](https://protege.stanford.edu/){:target="_blank"} ontology editor loads the whole ontology |
| `vultron-wire-terms.ttl` | Every Vultron type and property term the JavaScript Object Notation for Linked Data (JSON-LD) context declares, and nothing else |
| `vultron-semantic-types.ttl` | Each semantic type the semantic registry recognizes, with the AS2 activity pattern that carries it |
| `vultron-occasions.ttl` | Each occasion the semantic registry declares, with the semantic type whose activity it conveys |
| `vultron-state-machines.ttl` | The states, triggers and allowed transitions of the six protocol state machines: Report Management (RM), Embargo Management (EM), Participant Embargo Consent (PEC), and the case state's vendor fix path (VF), deployer fix path (D) and public state (PXA), from the core transition tables |
| `vultron-objects.ttl` | Each core domain object, with the property and the range of each field it adds to the AS2 object, and the range of each Vultron property that an actor adds to its AS2 class |
| `vultron-case-state-events.ttl` | Each case-state event, with its name and the letter the case-state model writes it with |
| `vultron-formal-protocol.ttl` | The formal protocol's messages and its RM, EM and case-state (CS) states and transitions, and the link from each occasion, semantic type, state and transition to its formal counterparts |
| `catalog-v001.xml` | The Protégé catalog: resolves each import to its file in this directory |

`uv run --group ontology ontology --write` regenerates them, and `uv run --group ontology ontology --check` fails when a committed file differs from a fresh generation.
A hand edit fails that check.

`uv run --group ontology ontology --report [PATH]` writes a list of each occasion, semantic type, state and transition that has no formal counterpart, grouped by kind.
The list shows where the implementation goes beyond the formal protocol.
An item in it is not a defect, so the command never fails on what it lists.
The formal RM and EM models name no trigger, so an RM or EM transition counts as formal when a formal move has the same source and destination.
The list therefore leaves out an EM transition that has a formal move's source and destination but another trigger.

## The drift check

A test in the unit suite checks the other files in the directory against the generated layers.
It parses every Turtle file under `ontology/`, and names each file that does not parse, with the line and column of the fault when the parser gives them.
A file in another RDF format, such as `.rdf` or `.jsonld`, fails, because the check reads only Turtle.
It fails when a file that the write command does not generate names a term in `https://certcc.github.io/Vultron/ns#` that no generated layer declares.
It also fails when such a file declares a term again that a generated layer declares.
It also fails on an IRI that is close to that namespace but not in it, such as one with `http`, a `/` in place of the `#`, or other letter case, unless the IRI names the ontology or one of its layers.
The same rule applies to each mapping set of an outside system: a tab-separated file under `ontology/<system>/` in the Simple Standard for Sharing Ontological Mappings (SSSOM).
A mapping onto a term that was renamed or removed then fails.
A mapping set also fails when it cannot be read, when a row has an empty `subject_id` or `object_id`, or when a row uses a prefix that its `curie_map` does not declare.
No outside system has a mapping set yet.

## The 2024 files

| File | Subject |
|---|---|
| `vultron_activitystreams.ttl` | Vultron message types as an extension of the AS2 vocabulary |
| `vultron_protocol.ttl` | Vultron protocol concepts |
| `vultron_process.ttl` | The individual Vultron process models |
| `deterministicfiniteautomata.ttl` | A generic deterministic finite automaton (DFA) vocabulary the process models build on |
| `rfc2119.ttl` | The requirement keywords of RFC 2119 |

The last two model generic concepts rather than Vultron ones.
The directory also holds the W3C ActivityStreams vocabulary that the 2024 files import and `vulspolicy.ttl`, an unnamed draft that nothing imports.

## Declared namespaces

The 2024 files declare namespaces under `http://www.cert.org/ns/`, such as `http://www.cert.org/ns/vultron_protocol#`.
That prefix does not resolve.
It also differs from the namespace the JSON-LD vocabulary declares, `https://certcc.github.io/Vultron/ns#`.
ADR-0238 retires the `http://www.cert.org/ns/` namespaces: the generated layers use `https://certcc.github.io/Vultron/ns#`.

## What carries the mapping

[Message Types](../messages/index.md) is the maintained mapping between the formal message set and the AS2 wire vocabulary.
[ADR-0083](../../adr/0083-formal-message-set-and-as2-vocabulary-are-different-shapes.md) records why the two vocabularies are deliberately different shapes.
