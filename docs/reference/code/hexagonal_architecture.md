---
stakeholder_type: [project-contributor]
---

# Hexagonal Architecture

Our reference implementation of the Vultron Protocol is structured according to the principles of a port and adapter architecture, also known as hexagonal architecture.
This design allows us to separate the core domain logic from the infrastructure and external interfaces, making the system more modular, testable, and adaptable to different use cases and environments.

```mermaid
---
title: Hexagonal Architecture Overview
---
flowchart LR
    
adapters1[Driving Adapters]
adapters2[Driven Adapters]
ports1[Driving Ports]
ports2[Driven Ports]
core{{Core Domain Logic}}
adapters1 --o ports1
ports1 --o core
core --o ports2
ports2 --o adapters2
```

In this architecture:

- The **Driving Adapters** implement the driving ports using specific
  technologies (e.g., FastAPI endpoints, CLI commands, etc.) and translate  
  external inputs into calls to the core domain logic.
- The **Driving Ports** define the interfaces through which external actors
  (e.g., finders, vendors, coordinators) can interact with the core domain logic. These are the entry points for commands and queries that drive the system's behavior.
- The **Core Domain Logic** contains the business rules, policies, and behavior trees that govern how the system operates. It is completely agnostic to how it is accessed or what technologies are used to implement the interfaces.
- The **Driven Ports** define the interfaces through which the core domain
  logic can interact with external systems (e.g., databases, message queues,
  external APIs). These are the exit points for the core to perform actions  
  that have side effects or require external resources.
- The **Driven Adapters** implement the driven ports using specific technologies
  (e.g., MongoDB for database access, Celery for task queues, etc.)
  and
  translate calls from the core domain logic into interactions with external
  systems.

```mermaid
---
title: Hexagonal Architecture Details
---
flowchart LR
    
subgraph driving_adapters [Driving Adapters]
    direction LR
    api[API Endpoints]
    cli[CLI Commands]
    mcp[MCP Tools]
end
subgraph driving_ports [Driving Ports]
    direction LR
    use_cases[Use Cases]
    commands[Commands]
end
subgraph core [Core Domain Logic]
    direction LR
    domain_models[Domain Models]
    services[Domain Services]
    behavior_trees[Behavior Trees]
end
subgraph driven_ports [Driven Ports]
    direction LR
    database[Database Access]
    message_queue[Message Queue]
    external_apis[External APIs]
end
subgraph driven_adapters [Driven Adapters]
    direction LR
    mongo[MongoDB Adapter]
    celery[Celery Adapter]
    vince[VINCE Adapter]
end

driving_adapters --> driving_ports
driving_ports --> core
core --> driven_ports
driven_ports --> driven_adapters
```

## The wire format

The core holds one object model, and ActivityStreams Vocabulary 2.0 (AS2) is how that model is written out for delivery between actors (ARCH-25-001, ARCH-25-011, ADR-0211).
AS2 was chosen because its vocabulary maps closely to Vultron's semantics (ADR-0005).
The core still does not depend on it.
The wire layer is replaceable as a unit without touching the core or the adapters (ARCH-06-001).

An inbound message passes through the wire layer before it reaches the core:

1. The AS2 parser checks that the JSON is structurally valid.
2. The semantic extractor matches the activity's shape to one domain meaning, a `MessageSemantics` value (ARCH-03-001).
3. The dispatcher hands the message to the use case registered for that meaning.
4. The use case runs with no knowledge of AS2.

`MessageSemantics` is defined in the core (ARCH-02-001).
The semantic extractor is the only place where AS2 vocabulary is mapped to domain concepts.

An outbound activity leaves through a driven port.
The port's adapter builds the activity with a factory from `vultron/wire/as2/factories/` (ARCH-04-003), and the outbox delivers it by HTTP POST to the recipient's inbox (OX-12-001).

| Package | What it holds |
|---|---|
| `vultron/core/` | Domain models, use cases, behavior trees and ports. |
| `vultron/wire/as2/` | The AS2 vocabulary, parser, semantic extractor and activity factories. |
| `vultron/adapters/` | Driving, driven and connector adapters. |

The core imports nothing from `vultron/wire/`, `vultron/adapters/` or any external framework (ARCH-01-001).
Architecture tests under `test/architecture/` enforce the boundary.

## Use cases and behavior trees

Inside the core, every request takes the same path.

| Layer | Where it lives | What it does |
|---|---|---|
| Driving adapter | `vultron/adapters/driving/` | Accepts an inbox POST or a trigger request and hands it to core. |
| Dispatcher | `vultron/core/dispatcher.py`, `vultron/core/trigger_dispatcher.py` | Looks up the use case for the message semantics or the trigger verb. |
| Use case | `vultron/core/use_cases/` | Sets up the blackboard, runs one behavior tree, and turns the outcome into a result. |
| Behavior tree | `vultron/core/behaviors/` | Checks preconditions, decides what to do, changes state, and emits activities. |
| Domain model | `vultron/core/models/`, `vultron/core/states/` | Holds the case state and validates it. |

A use case stands for one actor goal, such as validating a report or inviting a participant.
It is thin glue: it builds the tree and runs it through the received-tree runner, which reads the verdict from what the tree's nodes recorded (ADR-0195), and returns that verdict.
It does not write to the DataLayer itself; every write happens in a tree node (CLP-10-020).

The decisions that follow from the goal belong in the tree.
Is the case open, is the sender entitled to ask, is this a duplicate, who must be told: each of these is a node.
Keeping them in the tree means the tree shows the whole process, and analysis tools can read it without reading the code (BT-06-001).
