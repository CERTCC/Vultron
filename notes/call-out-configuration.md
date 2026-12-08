---
title: "Call-Out Point Configuration System — Backend Selection Design"
status: active
kind: guidance
description: >
  How running code selects backend factories for call-out point nodes in BT
  tree builders: the three-mode model and its ceiling/floor default rule, domain
  bundles and singletons, the security-significant gate verdicts, STOCHASTIC
  bundles for production-only domains, why a data-producing capability's
  default must write its declared outputs, the yes/no/error answer the seam
  turns into tree behaviour (ADR-0183), the time budget it holds a backend
  to (BT-18-027), and the one-target, safe-to-repeat Actuator call.
related_specs:
  - specs/behavior-tree-integration.yaml
  - specs/behavior-tree-node-design.yaml
  - specs/received-status-handling.yaml
  - specs/em-behavior.yaml
  - specs/case-proposal.yaml
  - specs/case-management.yaml
  - specs/prototype-shortcuts.yaml
related_notes:
  - notes/as2-vocabulary-alignment.md
  - notes/bt-pitfalls.md
  - notes/bt-integration.md
  - notes/bt-canonical-reference.md
  - notes/coordination-agents.md
  - notes/call-out-simulation-plan.md
  - notes/configuration.md
  - notes/received-status-authorization.md
  - notes/embargo-lifecycle.md
  - notes/protocol-asks.md
  - notes/cvd-recipe-injects.md
  - notes/case-proposal.md
relevant_packages:
  - vultron/core/behaviors/call_out
  - vultron/demo/fuzzer
  - vultron/demo/exchange
---

# Call-Out Point Configuration System — Backend Selection Design

ADR-0025 makes tree builders accept `CallOutBackendFactory` backends (BT-18-004).
This note covers how running code (a demo, a test fixture, a deployment) picks
which backend each call-out point gets. Normative requirements: BT-23. The
fuzzer node catalog is `docs/developer/reference/bt-fuzzer/index.md`.

---

## Three-Mode Model

| Mode | Backends used | When used |
|---|---|---|
| `DETERMINISTIC` | `AlwaysSucceed` / `AlwaysFail` (ceiling/floor of stochastic p) | Default for every tree builder, demo, and test |
| `STOCHASTIC` | Probabilistic fuzzer classes (`UsuallySucceed`, `ProbablyFail`, …) | Opt-in simulation; entry point `python -m vultron.demo.fuzzer.stochastic_demo` |
| `REAL` | Production implementations (data lookups, policy engines, agents) | Injected by a deployment |

Test vs. demo is a call-context distinction, not a mode: `DETERMINISTIC`
backends are identical in a pytest fixture and a demo script.

### Default direction rule

The default for any tree builder is `DETERMINISTIC`; `STOCHASTIC` is always
opt-in. Within `DETERMINISTIC`, each backend follows the **ceiling/floor rule**
on its stochastic counterpart's success probability `p`:

- `p > 0.5` → `AlwaysSucceed`
- `p < 0.5` → `AlwaysFail`
- `p == 0.5` → `AlwaysSucceed`, because the deterministic bundle is a happy-path
  demonstration in which the protocol makes forward progress. A scenario that
  needs a failure path injects an explicit `AlwaysFail` factory.

> **The ceiling/floor rule fixes the status direction only.** For a capability
> that declares output ports, the ceiling is a *contract-honouring* backend — one
> that writes type-conformant values to every declared port — not a bare
> `AlwaysSucceed` (BT-23-013). See
> [A data-producing capability's default must write its outputs](#a-data-producing-capabilitys-default-must-write-its-outputs).

**Security-significant gate exception (BT-23-012, ADR-0076):** a call-out
point whose permissive default would enable unilateral state change or embargo
consequences defaults to the conservative backend regardless of `p`. See the
next section.

---

## Security-Significant Gate Audit

> A gate qualifies as **security-significant** when its permissive backend
> would let a party **other than the Case Owner** *unilaterally* cause
> **canonical case-state adoption** or **embargo teardown** on the **received
> side** — not merely operational inconvenience. (BT-23-012)

Every new gate owes this section a written verdict.
`test/core/behaviors/call_out/test_security_significant_defaults.py` discovers
bundle singletons reflectively, so it proves a verdict was applied, not that it
was reasoned.

### Qualifying gates (default conservative)

| Gate | Bundle field | Default |
|---|---|---|
| `StatusAdoptionGate` (`CaseOwnerApprovesStatusUpdate`) | `status_adoption_gate_factory` | `RequireCaseOwnerApprovalNode` (RSH-07-001) |

There is no teardown gate. Adopting a P, X or A value also authorizes the
embargo teardown it calls for, which runs in the same act (ADR-0210). Do not add
a second gate between adoption and teardown: its refusal would leave P, X or A
beside an active embargo, which CSB-18-002 to CSB-18-004 forbid.

`STATUS_AUTHORIZATION_PERMISSIVE` is the explicit opt-in override; the FastAPI
inbox adapter wires it for the inbound participant-status semantic
(`vultron/adapters/driving/fastapi/inbox_port_factories.py`), so the
trusted-deployment posture is visible in code (RSH-07-003).

**Posture vs. mechanism.** The table fixes the *posture* (the gate defaults
to the floor). The *mechanism*, `RequireCaseOwnerApprovalNode`, is an interim
stub that returns `FAILURE` unconditionally; RSH-07-004 (ADR-0080) replaces it
with a conversation-state routing subtree and forbids an unconditional-`FAILURE`
default. When that lands, keep the row and rewrite
`test_status_adoption_gate_conservative_default_blocks` to assert the security property
rather than the `FAILURE` tick.

### Look-alike gates that do NOT qualify (default stays permissive)

Do not "harden" these when auditing for `AlwaysSucceed` on an
authorization-flavored gate:

- **`EmbargoExitPolicyGuard`** (`embargo_exit_policy_guard_factory`,
  `embargo/terminate_active_embargo_tree.py`) — authorizes exit, but it is a
  trigger-side seam for the actor's own voluntary exit, behind a fail-closed
  reason Selector (every `exit_embargo_*` reason factory defaults `AlwaysFail`),
  and EMB-14-008 frames it as an optional veto. A blocking default would kill
  EMB-14's voluntary-exit path. The received-side teardown path is covered by
  the adoption gate, whose authorization also covers the teardown (ADR-0210).
- **`CaseProposalCallOutBundle.evaluate_proposal_factory`**
  (`EvaluateCaseProposal`, CP-05-002) — admitting a proposal creates a *new* case
  owned by the proposer; no existing case's state or embargo is touched. The
  permissive default also keeps an unconfigured deployment admitting
  unconditionally, as it did before the seam existed (BT-23-001, BT-23-011).
  The seam exists for admission policy a deployment injects (#3399).

### Remaining gates

Every other bundle field (validation, prioritization, ID assignment, exploit
acquisition, fix/mitigation deployment and monitoring, closure, publication,
actor resolution, the remaining embargo evaluators) is a local operational
decision with no way to impose case state or an embargo consequence on another
party. The ceiling/floor rule governs them (BT-23-002/006/007).

`CaseContentOfferCallOutBundle.admit_offer_factory` (`AdmitCaseContentOffer`,
CM-34-010, product offers too per CM-36-005) does not qualify either: it admits
case content, never a case state or an embargo consequence, and the admission it
opens still refuses an offer that is not admissible. It defaults to the floor
(hold) for another reason: CM-34-010 makes asking the default, so
`CASE_CONTENT_OFFER_AUTO_ADMIT` is an explicit opt-in.

`PublicStateEvidenceCallOutBundle.lift_evidence_factory`
(`LiftPublicStateEvidence`, CM-34-012) does not qualify either: it adds case
references, never a case state. Its stochastic `p` is 0.90, so it takes the
ceiling, which is also this codebase's default policy (CM-34-013).

---

## Domain Bundles

Call-out factories are grouped into one frozen dataclass per domain area,
holding exactly the `CallOutBackendFactory` fields that domain's tree builders
consume. Each domain has two pre-built singletons, `<DOMAIN>_DETERMINISTIC` and
`<DOMAIN>_STOCHASTIC`, and a tree builder takes one typed `call_out:` bundle
parameter defaulting to the deterministic singleton. The bundle list lives in
`vultron/core/behaviors/call_out/bundles/__init__.py`.

**Layering rule (BT-16-001):** the bundle dataclasses, the
`CallOutBackendFactory` Protocol (`call_out/protocol.py`), the deterministic
`AlwaysSucceed`/`AlwaysFail` nodes, and the `<DOMAIN>_DETERMINISTIC` singletons
are core-owned under `vultron/core/behaviors/call_out/`. Only the probabilistic
`WeightedBehavior` nodes and the `<DOMAIN>_STOCHASTIC` singletons live under
`vultron/demo/fuzzer/`. Core never imports from `vultron/demo/`
(`test/architecture/test_core_no_demo_imports.py`). New code imports the
Protocol from `vultron.core.behaviors.call_out`, not the
`call_out_point` re-export shim.

### Adding a backend

A backend for a named capability subclasses its core declaration in
`vultron/core/behaviors/call_out/capabilities/` and implements `answer()`; it
takes the declaration's ports and may not set `contract` or restate them
(BT-18-021). A bare `CallOutBackend` that sets `contract` is only for a
call-out point with no declaration. Any callable that takes `name: str` and
returns one is a `CallOutBackendFactory` (BT-18-004). No registry or decorator is needed.
Instantiate the domain bundle with the new factory in its field (unspecified
fields keep the bundle defaults) and pass the bundle to the tree builder.
A tree builder that also takes raw factory parameters guards them with
`guard_call_out_factory` itself (`publish_artifact_tree.py`), because the seam
check runs only on what passes through a bundle or that guard.

`PrioritizationCallOutBundle.evaluate_priority_factory` is the production SSVC
seam (PROTO-05-001): a real SSVC evaluator is passed there with no other code
change.

---

## Production-Only Domains: STOCHASTIC Bundle Without Fuzzer Nodes

A domain with no legacy simulator counterpart (e.g.
`StatusAuthorizationCallOutBundle`, ADR-0210) has no named fuzzer classes. Its
STOCHASTIC singleton uses the generic `WeightedBehavior` subclass nearest the
DETERMINISTIC ceiling:

- ceiling `AlwaysSucceed` → `AlmostAlwaysSucceed` (p = 0.90)
- ceiling `AlwaysFail` → `AlmostAlwaysFail`

p = 0.90 matches the other Evaluator call-outs and still occasionally exercises
the reject path during fuzz runs, which a literal `AlwaysSucceed` mirror would
not. Domains with named simulator nodes wire those classes directly.

---

## Two Integration Surfaces: Call-In and Call-Out

External capabilities meet the protocol on one of two surfaces; know which one
you are designing for before choosing a shape.

- **Call-in**: trigger endpoints (`vultron/core/use_cases/triggers/`). The
  external party has already decided; the use case executes the decision.
- **Call-out**: call-out points inside BT nodes. The protocol needs a decision,
  a fact, or content, and asks a capability for it.

All four capability shapes sit on the call-out surface. The Sentinel pattern is
call-in only (it watches, then calls a trigger), so it has no BT node: a
synchronous external query reached by the tick is a Retriever (BT-18-013).

## Capabilities Grounded in External Versioned Standards Are One Call-Out Unit

When a capability is grounded in an external, independently-versioned
specification (e.g. CNA Operational Rules), model the whole capability as one
Evaluator call-out point, not one per criterion. The substitution unit is the
rules edition; N call-outs would make adopting a new edition N factory changes.
See BTND-05-007.

## Automation Potential and Call-Out Point Shape Are Orthogonal

Assign shape using the ADR-0024 seam-structure decision tree only — not by how
automatable the step looks. See BT-18-005, BT-18-006.

---

## A Data-Producing Capability's Default Must Write Its Outputs

A backend that answers *yes* without its declared output keys violates
BT-18-002, and the seam refuses that answer with `CallOutContractError`. For a
capability whose declaration names output ports, a bare `AlwaysSucceed` answers
*yes* with none: it declares no contract, so the seam cannot see the omission, and
it is not a legal DETERMINISTIC default whatever the ceiling rule says about
direction (BT-23-013). Unbound, `AlwaysSucceed` cannot enumerate the outputs,
which is why BT-18-012 puts the declaration in core.

**Bind the default to the declaration**: a field that answers a declared
capability defaults to `always_succeed_as(<Declaration>)` or
`always_fail_as(<Declaration>)` (`vultron/core/behaviors/call_out/nodes.py`), never a
bare `AlwaysSucceed`/`AlwaysFail`. Reason: the bound class takes the declaration's
ports as its contract, so its *yes* carries `constant_yes()` values for every
output with nothing written per capability; a hand-built default is only for a
value that means something (`DeterministicEvaluateCveEligibility`). A field answers
the declaration its simulation node binds, and
`test_defaults_write_declared_outputs.py` fails when the two disagree or a *yes*
omits a port (BT-23-013).

The gap is silent: a downstream gate declares the key
`PortInformation(..., required=False)` and returns `FAILURE` when it is absent,
so the arm becomes a no-op and the tree still goes green.

**Diagnostic**: if a data-gated arm never fires in DETERMINISTIC mode, check
whether the capability's default writes its declared ports before looking at the
gate. Distrust a test that hand-writes a capability's output key before ticking
a **whole tree** — it usually compensates for a non-conforming default. Hand-writing
the key is fine in a unit test of the *gate* alone. `test_publication_tree.py`
shows both.

The STOCHASTIC side has the same obligation (BT-18-003). `WeightedBehavior`
answers *yes* with the same `constant_yes()` values for the ports its `contract`
declares, so a fuzzer node meets it by subclassing its capability's core
declaration; the generic `AlmostAlwaysSucceed`/`AlmostAlwaysFail` used for
production-only domains declares none and so stays binary.

## A Backend Answers Yes, No or Error

A call-out backend gives one answer: a fixed verdict (*yes*, *no*, *error*) and the
data its capability declares for that verdict. The seam turns it into tree
behaviour: *yes* writes the outputs and succeeds, *no* writes the refusal payload
and fails, *error* raises so the message stays in holding (ADR-0183). Reason: a
tree that maps every failure to "declined" makes an outage a permanent decision.
Answer *no* only for a decision; an
unreachable service, a rejected credential or an unconfirmed side effect is
*error*. Never make a tree read the answer or parse a reason to choose a branch.

**How the answer reaches the seam: a returned value, held in a slot.**
`CallOutBackend.update()` stores what `answer()` returns, and `SynchronousCallOut`
takes it in its own `update()` right after ticking the backend. Reason: the
backend stays a `py_trees` node, so factories, bundles, tree builders and node
names stay as they were, while the seam alone writes the blackboard. A backend
ticked anywhere but under the seam raises, so no tree can read an answer
(BT-18-033). Default refusal reasons go to `call_out_refusal_reason`, which any
refusal overwrites; a capability whose reason a tree or record reads names its
own `refusal_reason_key` (`answer.py`). Everything a seam writes lasts for one
run: the bridge restores every key of every seam in the tree it runs, so the
node that acts on an answer is a later node of the same tree
(`StoreResolvedPeerNode`; BT-17-020). Tests inject backends from
`test/support/call_out.py`, never a raw `py_trees.behaviours.Success`.

**A late answer is an error answer.** `TimeBoundedCallOut`, the seam every bundle
hands out, times each backend on the `StopwatchPort` and, past
`ActorConfig.call_out_time_budget`, discards the answer and raises
`CallOutBudgetExceededError`, a `CallOutBackendError` (BT-18-027). Reason: an
answer that arrives too late is, like *error*, not one the tree may use, so the
message stays in holding. The seam detects the overrun only after the backend
returns and never interrupts it. A test that needs an exact overrun injects a fake
stopwatch the backend advances (`test_time_budget.py`).

## An Actuator Acts on One Target and Is Safe to Repeat

Place every Actuator with `actuator_call(factory, name, target=...)`, one call
per target, and implement it as an `ActuatorBackend` whose `act(request)` keys
its side effect on `request.idempotency_id`. Reason: an *error* leaves a message
in holding, and the re-run asks every call-out point again, so a call that acted
before the error must see the id of its first run (BT-18-041 to BT-18-044,
`call_out/actuator.py`). The act's id is the received activity's `activity_id`;
a trigger run has none, and each call mints one once, as a received note does
(ID-04-004). An unconfirmed side effect or a rejected credential is *error*
(BT-18-040). A test that ticks an Actuator outside a tree binds a target first
(`bind_test_target` in `test/support/call_out.py`); `acting(...)` gives an
Actuator test backend that records each request.

Two Actuators placed in one tree need distinct node names or targets. Reason: the
idempotency id derives from the node name, actor, act and target, so two calls
with the same name and target in one act share an id and the second is a no-op
(the deploy tree runs both arms' `MonitorDeployment`, hence `deployment_target`;
`test_no_two_actuators_in_a_tree_share_an_idempotency_id`). Renaming an Actuator
node or its target changes the ids of messages already in holding, so a re-run
after the rename repeats their side effects; pre-1.0 this is accepted, with no
alias for the old name (`actuation_id`).
