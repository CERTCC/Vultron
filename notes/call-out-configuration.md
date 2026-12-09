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
  to (BT-18-027), and the one-target, safe-to-repeat Actuator call. Also the
  capability roster rules, how to classify a fuzzer node, the per-shape rules
  the docs page does not state, execution authority, and the
  participant-suggestion port's developer rules.
related_specs:
  - specs/behavior-tree-integration.yaml
  - specs/behavior-tree-node-design.yaml
  - specs/received-status-handling.yaml
  - specs/em-behavior.yaml
  - specs/case-proposal.yaml
  - specs/case-management.yaml
  - specs/prototype-shortcuts.yaml
  - specs/case-ledger-processing.yaml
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
  - notes/testing-pitfalls.md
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

The call-out is asked only for a claim that links its evidence and whose
evidence is verified. The presence rule ahead of it is tree structure, not a
backend, so no bundle drops it (RSH-07-010). The verification between them is
its own call-out, below.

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
stub that returns `FAILURE` unconditionally. RSH-07-004 (ADR-0080) requires a
conversation-state routing subtree in its place and forbids an
unconditional-`FAILURE` default (#2885).

### Look-alike gates that do NOT qualify (default stays permissive)

Do not "harden" these when auditing for `AlwaysSucceed` on an
authorization-flavored gate:

- **`VerifyPublicStateEvidence`** (`verify_public_state_evidence_factory`,
  RSH-07-009) — its *yes* adopts nothing alone: the adoption gate after it still
  decides, so a permissive answer here grants no party a unilateral change. It
  defaults to `always_succeed_as(VerifyPublicStateEvidenceCapability)` in every
  core bundle, the prototype's placeholder for a real check of the evidence.
  Reason: the maintainer on #7195, "I want our default in the prototype to be
  'verified returns true'", and on #7212, "make sure the verifier is an
  evaluator callout shape".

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

A call-out with no legacy simulator counterpart and no capability declaration
(e.g. `StatusAuthorizationCallOutBundle.status_adoption_gate_factory`, ADR-0210)
has no named fuzzer class. Its STOCHASTIC field uses the generic
`WeightedBehavior` subclass nearest the DETERMINISTIC ceiling:

- ceiling `AlwaysSucceed` → `AlmostAlwaysSucceed` (p = 0.90)
- ceiling `AlwaysFail` → `AlmostAlwaysFail`

p = 0.90 matches the other Evaluator call-outs and still occasionally exercises
the reject path during fuzz runs, which a literal `AlwaysSucceed` mirror would
not. A field that answers a declared capability wires its named simulator node
instead, as the same bundle's `verify_public_state_evidence_factory` does
(`test_defaults_write_declared_outputs.py`).

---

## Capability Declarations Are the Roster

Every named capability is declared once, in core, under
`vultron/core/behaviors/call_out/capabilities/`, as a subclass of a shape base in
`vultron/core/behaviors/call_out/capability.py` whose typed ports are its contract
(BT-18-012, BT-18-020, BT-18-021).

- Derive any per-capability list from `capability_declarations()`, never a hand-kept
  list: a bundle field's DETERMINISTIC default binds to its capability's
  declaration (`always_succeed_as` / `always_fail_as`) and writes its
  `OUTPUT_PORTS`, and the docs catalog renders from the same roster
  (`vultron/metadata/docs/capability_catalog.py`). Reason: a second list drifts,
  which is what ADR-0097#core-declared-typed-port-contract removed.
- A field answers what its simulation node binds, so a new capability's field binds
  both sides (`test/core/behaviors/call_out/test_defaults_write_declared_outputs.py`).
- A declaration in a new module needs a domain section on
  `docs/topics/capability_model/index.md` that names the module in a
  `render_capability_table` block; `test/metadata/docs/test_capability_catalog.py`
  fails until it does, because the page's headings and prose are hand-written.
- A new capability adds a declaration there, then a fuzzer node that
  subclasses it; the roster tests then require the docstring contract to match the
  ports and the node to write every output on *yes*
  (`test/core/behaviors/call_out/test_capability_declarations.py`).
- A port names a concrete `data_type`, never `object`: a mismatch on read or write
  fails the whole tree run (BTND-03-021), and `object` would let every value
  through.

Why a contract declared outside core fails: § "A Data-Producing Capability's
Default Must Write Its Outputs" below.

## Fuzzer Nodes Are Call-Out Point Candidates

Each fuzzer node in `vultron/demo/fuzzer/` stands in for logic not yet identified.
For each, ask what actually drives the choice:

1. Deterministic from data the case already holds → ProtocolInternal, no
   capability.
2. External data, including a binary query → **Retriever**.
3. Judgment → **Evaluator**.
4. A side effect in an external system → **Actuator**.
5. Drafted content → **Composer**.
6. A decision from another case actor → a **protocol ask** (ADR-0080).
7. A condition watched over time that should trigger an action → the **Sentinel
   pattern** on the call-in surface.

The docstring's `Input category` and `Automation potential` give a first guess:
`High` + `Environmental check` needs no capability; `Low` + `Human decision` is an
Evaluator (or human). Say **call-out point**, never "touchpoint" (ADR-0025).

## Per-Shape Integration

All four shapes share one convention: synchronous, in-process,
`name: str → Behaviour`; `SynchronousCallOut` raises `CallOutContractError` on a
`RUNNING` return (BT-18-011). Nothing suspends. What each shape receives and
returns is described for readers in `docs/topics/capability_model/index.md`
§ "The four shapes"; the rules below are the ones that page does not state.

- **Evaluator** — SSVC decision points (decision point + enumerated answers) are
  a natural input/output schema. A "should I admit this thing into the case?"
  decision subclasses `AdmitToCaseCapability` (`capabilities/case_management.py`),
  which fixes verdict-only, reason-only *no*; what *no* leads to and the default
  stay the subclass's (`AdmitCaseContentOffer` holds, `VerifyPublicStateEvidence`
  declines). Reason: the maintainer on #7212, "i want the implementation to be
  DRY, and this seems like it's a pretty common shape".
- **Retriever** — the call-out seam provides no cache: where it lives, how long
  an entry stays fresh and what clears it are the implementation's choice
  (BT-18-029). A stale answer is the implementation's wrong answer, like any
  other. Caching is also how a slow lookup meets the BT-18-015 budget.
- **Composer** — auto-send versus human review is deployment policy. A tree that
  carries content its caller supplied consults no Composer: the note trees under
  `vultron/core/behaviors/note/` take `note_content` from the trigger. A
  Composer sits only at a step where the tree itself produces the artifact, such
  as `DraftAdvisoryArtifact`, `ReviseAdvisoryDraft`, `CreateFix` and `AssignId`
  (BT-18-030). A composite with a Retriever exists only when the protocol needs
  the parts as separate answers.
- **Actuator** — its credentials and the systems it may reach are a deployment
  matter; a hook that cannot confirm promptly is an ask or a call-in monitor. The
  one-target, safe-to-repeat rule is § "An Actuator Acts on One Target and Is
  Safe to Repeat" below.

## Trust / Execution Authority

Auto-execute versus advisory (human confirms) is orthogonal to shape: one
Evaluator can run in either mode by deployment configuration, so a call-out point
must handle both. Recording each recommendation with its outcome (accepted as-is
or overridden) is what lets an Evaluator earn promotion to auto-execute.

A capability's output never enters the case ledger as itself. The ledger holds
acts and case-file changes, not an actor's own observability content or a
decision that changes nothing (CLP-07-001, CLP-07-004, CLP-07-013), so a verdict
reaches it only through the act or change it leads to. The recommendation
records above, and the rationale behind a verdict, stay in the actor's own
store; otherwise one actor's private triage would replicate to every
participant. An actor that wants others to see its reasoning sends it, for
example as a Note.

## Participant Suggestion: One Port, Two Callers

The port is `vultron/core/ports/participant_suggestion.py`; the service every
caller goes through is `suggest_case_participants` in
`vultron/core/services/participant_suggestion.py`; the context and suggestion
models are in `vultron/core/models/participant_suggestion.py`. What the port
takes and returns is described for readers in
`docs/topics/capability_model/index.md` § "Participant suggestion" (BT-24,
ADR-0186).

- **An adapter that wants more input changes the core context type.** Which
  embargoed information leaves the actor is a disclosure decision made once, in
  core (BT-24-003).
- **The context is a case profile, not a subclass of the case.** Its fields are
  a ratchet-checked subset of the case's, nested objects included, and it builds
  itself with `from_case`. A subclass would inherit every future case field and
  fail open (BT-24-009).
- **Name it a suggestion, not a discovery.** The answer is not definitive, and
  "actor resolution" is the URI-to-profile seam (ActorResolution).
- **A CSAF suggester is an adapter, not a port type.** It turns the suggestion
  context into CSAF for an outside service; core never depends on CSAF.
- **The demo answers from a declared table** (BT-24-007): no directory or
  recommender service is built. Retriever-plus-Evaluator search and affinity
  memory are implementation choices behind the port, not part of its contract.
  Affinity memory is the adapter's own store, under the same rule as a
  Retriever cache (BT-18-029), and never enters the case ledger.
- **The demo's adapter runs in the demo runner, not in an actor container.**
  `ask_who_else_belongs` (`vultron/demo/helpers/participant_suggestion.py`)
  copies the asker's replica into a private store, asks the core service with
  `StaticParticipantSuggester`, then fires the asker's `suggest-actor-to-case`
  trigger, as an operator-side Sentinel would. Reason: a table configured per
  container is per-actor config, which runs green in-process and red under
  Docker (`notes/testing-pitfalls.md`); in the runner both harnesses ask the
  same adapter (#6152). A scenario names its rows by cast member, one row per
  role, since actor ids are known only once the cast is seated.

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
message stays in holding. Work that cannot answer within one tick (BT-18-011) and
within the budget (BT-18-015) is an ask or a call-in monitor, not a capability.
The seam detects the overrun only after the backend returns and never
interrupts it. A test that needs an exact overrun injects a fake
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
