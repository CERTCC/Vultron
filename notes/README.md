# Notes Index

`notes/` informs **work not yet done** (NF-08-001). It is not a history of the
project: when the work a note informs lands, the note is archived or its lasting
content moves to `docs/` or a `guidance` note. Read
`.agents/skills/shared/notes-writing-guide.md` before adding to any note.

Every note declares one `kind` in its frontmatter:

- `guidance`: a lasting rule or recurring procedure. Trimmed, not retired.
- `plan`: a design for work the code does not do yet. It lists the open issues it
  serves under `tracks:` and is archived when they close.
- `generated`: written by a tool. Change the generator, never the file.

Archived notes and sections live in `plan/history/YYMM/note/`, written by
`uv run append-history note` with source ID `NOTES-<file-stem>--<section-slug>`.

## How to use this index

Each entry gives the note's `kind`, a one-line summary, and a **Load when** line.
Read the **Load when** lines and pull only the notes that match your task; most
tasks need one to three. The frontmatter `description` of each note is the longer
summary; `uv run notes-tracks` lists plan notes whose tracked issues have all
closed.

Update this index in the same change that adds, archives, or re-scopes a note
(PD-03-004, PD-03-010).

---

## Plan notes (temporary)

These describe unbuilt work. Each one ends when the issues it tracks close.

- **`affected-products.md`** · `plan`
  Fix readiness comes to agree with a vendor's own product statuses: the VF check
  at both ends and the deployer gate's product-level fix (ADR-0220, #6782).
  **Load when**: building the fix-readiness check or a decision point that reads it.
- **`as2-vocabulary-alignment.md`** · `plan`
  Unbuilt wire changes from the AS2 vocabulary review: splits, merge, consent as an
  agreed end date, descriptive properties, Update versus a new object, approvals.
  **Load when**: changing a wire shape, a message pattern, or a factory.
- **`call-out-simulation-plan.md`** · `plan`
  Personality bundles, a config surface for backends, and fuzzed multi-actor runs.
  **Load when**: designing a backend bundle, a backend config surface, or a fuzz demo.
- **`case-actor-cluster.md`** · `plan`
  A Raft-replicated CaseActor cluster for high-availability CASE_MANAGER writes.
  **Load when**: working on CASE_MANAGER availability or multi-node ledger writes.
- **`case-advice-goal-by-goal.md`** · `plan`
  Rulings ADR-0235 leaves to the build: the likelihood over futures that enter a
  desideratum's scope, exact zones and marks, failed expectations in CI, Task order.
  **Load when**: building case advice's per-desideratum states, comparison, page,
  hindsight marks or expectations.
- **`case-completion.md`** · `plan`
  When a close is good: each closer's completion events, no time limit, attacks
  after a close as no fault of the closer, and the "breaks no goal" rule claim
  (ADR-0229).
  **Load when**: building the completion goal or the close rules.
- **`case-ledger-genesis-hardening.md`** · `plan`
  Closing the targeted-DoS gap of a computable genesis hash: nonce or manager key.
  **Load when**: changing how the per-case genesis hash is computed or verified.
- **`coordination-agents.md`** · `plan`
  The unbuilt Sentinel call-in pattern: why it is not a fifth shape, its forms.
  **Load when**: designing a capability or call-out point, or routing a question to
  a capability, an ask, or a call-in monitor.
- **`cra-cvd-duties.md`** · `plan`
  What the EU Cyber Resilience Act and its delegated act require of makers and
  coordinating CSIRTs around CVD, cited, with candidate Vultron intersections (#7226).
  **Load when**: writing the CRA crosswalk pages or a CRA-driven Vultron proposal.
- **`csaf-case-inputs-on-proposal.md`** · `plan`
  The receiver converts a CSAF report into its proposal's `caseInputs`; the
  CASE_MANAGER applies them, judges embargo dates at creation (ADR-0184).
  **Load when**: building `caseInputs`, the receiver's conversion, the
  CASE_MANAGER's fallback, or the handling of a passed proposed embargo end.
- **`csaf-projection.md`** · `plan`
  Producing a CSAF 2.1 document from a case replica: a call site's profile cuts
  the case and its ledger into a preview, and a renderer translates it (ADR-0219).
  **Load when**: building the CSAF projection profiles, the renderer, the
  publication draft-step backend or the operator CSAF endpoint.
- **`cvd-recipe-injects.md`** · `plan`
  CERT Guide to CVD recipes classified as demo injects, by implementability tier.
  **Load when**: designing a failure-path demo or checking whether a recipe is tracked.
- **`defensive-case-facts.md`** · `plan`
  Mitigation, detection and fix-published facts from tagged case references, and
  every desideratum read as "B does not come first" (ADR-0227, ADR-0228).
  **Load when**: building the defensive facts, their desiderata, or the ordering reading.
- **`demo-future-ideas.md`** · `plan`
  The planned-scenario register (DEMOCI-11-010) and unspecified scenario ideas.
  **Load when**: adding or retiring a planned demo scenario, or designing a new one.
- **`demo-scenario-tree-plan.md`** · `plan`
  The scenario tree's unbuilt work: test starting points and branches to design.
  **Load when**: building tree-point integration tests or designing a new branch.
- **`demo-interactive-ui.md`** · `plan`
  The React dashboard that watches live case ledgers over a prototype SSE stream.
  **Load when**: working on `ui/`, the ledger stream endpoint, or presentation demos.
- **`embargo-ending-basis.md`** · `plan`
  A public-state claim states who made it public, and how; measures of breaches,
  of an embargo outliving P, X or A, and deliberate publication (ADR-0226, 0236).
  **Load when**: building the status basis, the embargo-ending measures, or a
  demo's publish step.
- **`embargo-terms.md`** · `plan`
  Marking the Case Owner's decision on an embargo proposal, and each proposal,
  by its terms when it is made: the marks table, `VF` as "every fix ready", the
  one-year limit and the 30-day extension threshold (ADR-0230). Not a
  participant's consent answer.
  **Load when**: building the terms check, the proposal events it reads, or the
  Case Owner's reject rules' reason.
- **`consent-in-participant-status.md`** · `plan`
  ADR-0215's build: consent moves into each participant status, status claims
  carry only changes, and replicas copy only the CASE_MANAGER's entries.
  **Load when**: building #6615's implementation issues, or changing consent
  or status-claim handling.
- **`encryption.md`** · `plan`
  Open options for message encryption with keys from actor profiles.
  **Load when**: designing encryption or per-case key separation.
- **`property-based-testing-plan.md`** · `plan`
  Forward-looking input for #6846: a Hypothesis stateful ledger-replication machine
  first, harness design, fit with the test rules, and constraints to measure.
  **Load when**: planning or building #6846, or adding any Hypothesis or
  property-based test. Re-verify its claims first.
- **`protocol-asks.md`** · `plan`
  The ask primitive: ask and terminate, conversation-state routing, ask registers.
  **Load when**: building a gate that needs another actor's answer, or an ask/reply
  exchange, ask expiry, or processing-fault notification.
- **`roadmap-2026q4.md`** · `plan`
  The year goal and the 2026Q4 objectives, their finish lines and their Epics.
  **Load when**: choosing or scheduling an Epic, assigning a milestone, or judging
  whether work serves this quarter.
- **`role-taxonomy-split.md`** · `plan`
  Splitting roles by scope into case position, case authority and actor standing,
  and making both case-creation doors claim a position.
  **Load when**: touching `CVDRole`, a participant's role fields, or where a case
  owner's roles come from.
- **`selective-disclosure.md`** · `plan`
  Referencing objects without inlining them, and previews beyond the case's, which
  reuse the preview-only `Redacted` marker and the field-by-field profile (ADR-0217).
  **Load when**: scoping privacy, redaction, by-reference payloads, or a new kind of
  preview.
- **`tla-model-checking-plan.md`** · `plan`
  Forward-looking input for #7339: first decide whether TLA+/TLC can check
  anything the Hypothesis machines cannot, then a focused translation path.
  **Load when**: planning #7339, or weighing model checking, liveness checks or
  trace validation. Re-verify its claims first.
- **`zensical-migration.md`** · `plan`
  Moving the site to Zensical with no hooks or engine extensions; pilot rule.
  **Load when**: changing `mkdocs.yml`, a hook, include fragments, exec links,
  or the docs CI build, or working an issue under Epic #5546.

---

## Guidance notes

### Architecture and layer boundaries

- **`architecture-hexagonal.md`** · `guidance`
  Adapter categories and the architecture review checklist; the layer model is in
  `docs/reference/code/hexagonal_architecture.md`, the rules are ARCH-01 to ARCH-08.
  **Load when**: classifying an adapter or reviewing a layering violation.
- **`architecture-adapters.md`** · `guidance`
  Driven-port activity construction, stub rules, store scope, uniform HTTP delivery.
  **Load when**: implementing an adapter or auditing the adapter/core boundary.
- **`wire-core-boundary.md`** · `guidance`
  Import direction, union-safe validators, `extra="forbid"`, and unknown inbound keys.
  **Load when**: touching core↔wire imports or validators, or deciding what happens to
  an unknown inbound key (MV-11).
- **`core-wire-rendering-port.md`** · `guidance`
  Why core needs wire-shaped JSON and the `WireRenderPort` seam that supplies it.
  **Load when**: touching `by_alias` or `alias_generator`, or building payload
  snapshots.
- **`domain-validation.md`** · `guidance`
  Loose-to-strict object boundaries, fail-fast helpers, and masked-invalid-state traps.
  **Load when**: writing error handling in a use case, BT node, or domain helper.
- **`lifecycle-staged-types.md`** · `guidance`
  When a lifecycle milestone earns its own type, and how to narrow to it (ADR-0033).
  **Load when**: deciding between a staged type and a predicate for a milestone.
- **`predicates-rule-layer.md`** · `guidance`
  What belongs in `vultron/core/predicates/`, its imports, and one-path invariants.
  **Load when**: placing a domain rule, or auditing a rule enforced on one path only.
- **`datalayer-design.md`** · `guidance`
  The DataLayer port contract, store scope, write/read shapes, and snapshots.
  **Load when**: working on a DataLayer adapter or deciding which store a write uses.
- **`actor-knowledge-model.md`** · `guidance`
  No cross-actor store access, the inline-object shortcut, and the actor-resolution seam.
  **Load when**: an actor needs data another actor holds, or reviewing AKM work.
- **`configuration.md`** · `guidance`
  YAML-backed Pydantic config: layering, key-presence checks, cache-safe tests.
  **Load when**: changing `vultron/config/` or a test that sets configuration.
- **`id-source.md`** · `guidance`
  The one id minter draws from an id-source port; a run installs its source (ADR-0185).
  **Load when**: minting object ids, or changing how a recording or example gets ids.
- **`codebase-structure.md`** · `guidance`
  Module layout rules, module splits, and small recurring coding pitfalls.
  **Load when**: adding, moving, or splitting a module.
- **`structured-logging.md`** · `guidance`
  Log-call shape, correlation fields, the narrative template, and demotion rules.
  **Load when**: writing or reviewing any log call or log level.

### Wire format and messages

- **`activitystreams-semantics.md`** · `guidance`
  Activities as state-change statements, Accept/Reject object rules, rehydration.
  **Load when**: writing any inbound or outbound message handler.
- **`activitystreams-state-update.md`** · `guidance`
  Case state update paths, outbound naming and addressing, parsing traps.
  **Load when**: tracing a case-state divergence or an AS2 state-update path.
- **`activity-factories.md`** · `guidance`
  Design rules for the outbound activity factory layer.
  **Load when**: adding or changing an outbound activity factory.
- **`csaf-report-content.md`** · `guidance`
  Carrying, checking and reading a CSAF 2.1 attachment on a report (ADR-0184).
  **Load when**: building the CSAF reader, its models, a reader of a report's
  claims or signals, or the draft-watch job.
- **`vocabulary-registry.md`** · `guidance`
  Auto-registration, the generated JSON-LD context, and disjoint registry keys.
  **Load when**: adding a vocabulary class or debugging a type-resolution failure.
- **`wire-artifact-immutability.md`** · `guidance`
  Received and emitted wire bodies are sealed evidence; delivery is a dumb relay.
  **Load when**: touching the inbox freeze point, a delivery port, or a sealed body.
- **`stub-objects.md`** · `guidance`
  The VulnerabilityCase stub, the only stub type the protocol permits: the profile
  that cuts it from the case, its loose forms and the receiver's envelope check.
  **Load when**: deciding whether an outbound object may be sent as a stub, or
  changing what a case preview shows.
- **`message-occasion-table.md`** · `guidance`
  Occasion-table rules: derived "Sent by"/"Send to", "When…" grammar, distinguishers.
  **Load when**: adding or changing a message occasion or its generated fragments.
- **`message-type-reference.md`** · `guidance`
  Formal message shorthands versus AS2 wire forms, and the reference-page gates.
  **Load when**: claiming a shorthand maps to a wire form, or editing
  `docs/reference/messages/`.

### Behavior trees and use cases

- **`bt-integration.md`** · `guidance`
  Binding design decisions for BT-backed use cases, the lock, and received stages.
  **Load when**: building a BT-backed use case or deciding where a tree write belongs.
- **`bt-pitfalls.md`** · `guidance`
  Blackboard keys, failure reasons, idempotency, and refusal-arm rules.
  **Load when**: a tree returns an unexpected status, or writing a new node pattern.
- **`bt-canonical-reference.md`** · `guidance`
  Using the canonical CVD protocol tree: subtree map, legend, anti-patterns.
  **Load when**: locating where a new behavior fits in the canonical tree.
- **`act-instant.md`** · `guidance`
  One clock read per act: tree-run instant, no clock in core, recordings via the
  port (ADR-0176).
  **Load when**: adding or changing code that reads the clock or stamps a time.
- **`bt-design-patterns.md`** · `guidance`
  Idiomatic BT construction patterns from Colledanchise and Ögren.
  **Load when**: writing new nodes or subtrees, or reviewing them for idiom.
- **`use-case-behavior-trees.md`** · `guidance`
  Domain logic lives in the tree, never in a use case's `execute()`.
  **Load when**: deciding whether logic goes in a use case or its tree.
- **`use-case-protocol.md`** · `guidance`
  Use-case results, handler dispositions, request paths, and the trigger contract.
  **Load when**: writing a use case or a trigger verb, or mapping a verdict to
  `InboxOutcome`.
- **`triggerable-behaviors.md`** · `guidance`
  Classifying trigger-tree nodes, capturing omitted side effects, placeholder seams.
  **Load when**: designing or changing a trigger behavior.
- **`triggers-test-coverage.md`** · `guidance`
  Test coverage and PR scope for trigger use cases.
  **Load when**: adding a trigger use case or scoping a PR across trigger modules.
- **`event-driven-control-flow.md`** · `guidance`
  Gate on cause, not order; external decisions ask and terminate; a missing
  cascade versus a harness race.
  **Load when**: a demo or use case seems to need a manual intermediate step, or a
  downstream effect did not happen.
- **`call-out-configuration.md`** · `guidance`
  Selecting call-out backends: the three modes, bundles, and gate defaults.
  **Load when**: wiring call-out backends in a tree builder, demo, or test.
- **`do-work-behaviors.md`** · `guidance`
  Which "do work" behaviors Vultron models and which it only records.
  **Load when**: scoping a new do-work behavior or its policy injection.
- **`peer-broadcast-failure-semantics.md`** · `guidance`
  Peer fan-out failure surfaces as FAILURE, with two narrow exceptions (BT-14-001,
  BT-14-003).
  **Load when**: changing a broadcast path or its error behavior.

### Case model, ledger, and replication

- **`case-state-model.md`** · `guidance`
  Where the CS rules live, per-participant versus per-case dimensions, VF/D writes.
  **Load when**: working with case state machines or participant status transitions.
- **`status-dimension-objects.md`** · `guidance`
  The per-machine dimension objects on CaseStatus and ParticipantStatus (ADR-0036).
  **Load when**: changing a dimension object or SDO requirements.
- **`case-communication-model.md`** · `guidance`
  All participant messages route through the CASE_MANAGER; resolvers and relays.
  **Load when**: a participant sends a case-scoped message, or auditing addressing.
- **`case-joining.md`** · `guidance`
  Stub Invite, inert participant, full-case Invite, removal and reinstatement.
  **Load when**: touching invitations, participant creation, or recipient selection.
- **`case-proposal.md`** · `guidance`
  Who may answer a CaseProposal, admission invariants, native case initialization.
  **Load when**: changing the CaseProposal flow or the case-actor container.
- **`case-bootstrap-trust.md`** · `guidance`
  Establishing trust in a case and its CASE_MANAGER at a non-owner site.
  **Load when**: changing case bootstrap, trust anchors, or early-message queueing.
- **`case-ledger-authority.md`** · `guidance`
  Assertions versus admitted entries, what is ledgered, timestamps, genesis hash.
  **Load when**: adding a ledger entry kind or deciding whether a change is ledgered.
- **`case-ledger-parsing.md`** · `guidance`
  Reading case-ledger JSONL: every nesting layer, tolerant rows, per-case partition.
  **Load when**: writing any consumer of case-ledger JSONL.
- **`case-event-history.md`** · `guidance`
  Deriving CVD events from a ledger: state comparison, two clocks, four gap labels.
  **Load when**: building or consuming the case event history for measurement.
- **`sync-ledger-replication.md`** · `guidance`
  Replicating the ledger: hash-chain sync, commit and replica invariants, buffers.
  **Load when**: changing ledger fan-out, replica ingest, or SYNC requirements.
- **`participant-case-replica.md`** · `guidance`
  One inbox per actor, the CASE_MANAGER as sole replica writer, late joiners.
  **Load when**: changing replica handling or PCR requirements.
- **`participant-role-management.md`** · `guidance`
  The CaseParticipant role API, participant lookup, and the RM terminal guard.
  **Load when**: changing participant roles or RM mutation on a participant.
- **`received-status-authorization.md`** · `guidance`
  How a CASE_MANAGER turns an inbound status claim into case state: one gate.
  **Load when**: changing received-side status handling or its gate.
- **`case-products.md`** · `guidance`
  A vendor's products and product statuses: the one read of each, offered kinds,
  report statements, and what the CSAF projection takes (ADR-0220).
  **Load when**: changing products, product statuses, report statements, or the
  projection's product tree.
- **`ownership-transfer.md`** · `guidance`
  Transfer Offer and Accept route through the CASE_MANAGER and the ledger (ADR-0053).
  **Load when**: changing ownership-transfer routing or its demo.

### Embargo

- **`embargo-lifecycle.md`** · `guidance`
  The embargo register, EmbargoLifecycle steps, guards, expiry, and the relay.
  **Load when**: any embargo state change, or reading EM state.
- **`embargo-default-semantics.md`** · `guidance`
  The creation-time default embargo: actor versus protocol default, once per case.
  **Load when**: changing default embargo initialization (EP-04).
- **`participant-embargo-consent.md`** · `guidance`
  Per-embargo consent rows: which writes move them and what is derived.
  **Load when**: writing any consent change, or reading signatory or lapsed state.

### Inbox, outbox, and delivery

- **`inbox-orchestration.md`** · `guidance`
  The core BT-backed inbox module, its adapter seam, and verdict mapping.
  **Load when**: changing `process_payload` or adding an inbound entry point.
- **`inbox-pipeline.md`** · `guidance`
  The dispatcher exception boundary, the `InboxPipeline` test seam, and the
  one-transaction queue replay attempt.
  **Load when**: adding a raise under the inbox retry loop, bounding re-queues, or
  changing the inbox queue drain.
- **`outbox.md`** · `guidance`
  Outbox addressing enforcement, `handle_outbox_item`, and required test coverage.
  **Load when**: changing outbox delivery or adding an outbound activity type.
- **`signing.md`** · `guidance`
  Building and testing object-level proofs: signed at the outbox seal, verified at
  ingress, seeded prototype keys (ADR-0164, SIG-01 to SIG-05).
  **Load when**: changing signing, verification, or a test that signs a message.
- **`outbox-delivery-reliability.md`** · `guidance`
  Per-pass caps, per-recipient lanes, finite retry budgets, and dead-lettering.
  **Load when**: changing delivery retries, locks, or dead-letter handling (OX-13).

### Demos and CI

- **`demo-scenario-authoring.md`** · `guidance`
  Writing a demo without faking the protocol: puppeteer via triggers, shared helpers.
  **Load when**: writing or reviewing a demo scenario or scenario helper.
- **`demo-scenario-registry.md`** · `guidance`
  The self-registering scenario registry, derived paths, the branch-point table
  and path declarations, generate-versus-check.
  **Load when**: adding a scenario, declaring its path, or editing a scenario table
  or its generator.
- **`demo-scenario-tree.md`** · `guidance`
  The built scenario tree: names, tree index, shared-prefix check, composition.
  **Load when**: renaming a scenario, changing the tree index or the prefix check,
  or writing a scenario as composition.
- **`demo-ci-invariants.md`** · `guidance`
  The demo CI case-ledger invariant harness and its expected semantic types.
  **Load when**: changing the demo CI workflow or a scenario's expected events.
- **`demo-ci-diagnostics.md`** · `guidance`
  Runbook for a red Demo Integration run: log layers, invariant map, local repro.
  **Load when**: triaging a red Demo Integration or Invariant Harness job.
- **`demo-ci-scenario-coverage.md`** · `guidance`
  Which scenarios exercise which events, and the minimum PR validation set.
  **Load when**: choosing which scenarios run on PRs.
- **`ci-workflow-authoring.md`** · `guidance`
  GitHub Actions YAML traps, mandatory `notify-failure`, reading a red job.
  **Load when**: editing a `.github/workflows/` file or reading a CI failure.
- **`docker-build.md`** · `guidance`
  Which `.dockerignore` applies, runtime-stage paths, and slow-build triage.
  **Load when**: changing `docker/` files or the compose setup.

### Testing and developer tooling

- **`testing-pitfalls.md`** · `guidance`
  Pytest pitfalls here: killed runs, timeouts, markers, isolation, assertion traps.
  **Load when**: writing or debugging tests, or designing a ratchet baseline.
- **`flaky-tests.md`** · `guidance`
  Catalog of known flaky tests mapped to open issues, plus flakiness triage rules.
  **Load when**: triaging a test failure that may be pre-existing.
- **`architecture-ratchet-corpus.md`** · `guidance`
  The shared corpus behind `test/architecture/` ratchets, how a ratchet selects
  its subjects, and baseline rules.
  **Load when**: adding or changing an architecture ratchet test, or
  refactoring away a name one selects on.
- **`devcontainer-tooling.md`** · `guidance`
  `uv run`, no image `PYTHONPATH`, bare `ruff`, hanging hooks, pushing to origin.
  **Load when**: a tool fails to start, `git push` fails, or editing a skill file.
- **`lint-tooling.md`** · `guidance`
  Ruff policy: bare-invocation gates, annotated `ignore` entries, `RUF100` baselines.
  **Load when**: changing ruff config, adding a `noqa` or ignore, or breaking an
  import cycle.
- **`git-workflow-pitfalls.md`** · `guidance`
  False rebase errors, catch-up merges, ADR number races, AC checks, red CI.
  **Load when**: syncing or merging a branch, claiming an issue, or opening a PR.
- **`parallel-development.md`** · `guidance`
  Multi-agent coordination: claiming, bundles, recovery, worktrees, Project #24.
  **Load when**: changing how work is claimed, bundled, or sized, or using
  Project #24 or worktree slots.
- **`planning-rules.md`** · `guidance`
  Objectives as milestones, tier/milestone rules, relevance test, budget, Focus order.
  **Load when**: moving an Epic between tiers, creating a milestone, or picking the
  next Focus Epic.
- **`epic-themes.md`** · `guidance`
  The `theme:` label catalog (a YAML block tools load) and how to classify an Issue.
  **Load when**: creating or relabeling an Issue, routing one to an Epic,
  titling, fusing or splitting an Epic, or editing the theme set.

### Agent workflow and project history

- **`agentic-workflow.md`** · `guidance`
  The learnings queue, large fork migrations, affected sets, spec/code conflicts.
  **Load when**: writing a learning file, dispatching a large refactor, or finding a
  spec/code mismatch.
- **`agents-md-structure.md`** · `guidance`
  Where new agent guidance goes (root, per-directory AGENTS.md, notes) and budgets.
  **Load when**: adding a pitfall or rule to any AGENTS.md file.
- **`history-management.md`** · `guidance`
  Writing and reading `plan/history/` through `append-history` and `show-history`.
  **Load when**: archiving work, a learning, or a notes section, or reading history.

### Specs and decision records

- **`spec-authoring-rules.md`** · `guidance`
  Spec YAML mechanics: kinds and the MS-12 tree, enums, coverage guards, debt.
  **Load when**: writing or relabeling a spec item, or a spec-lint or coverage guard
  fails.
- **`specs-vs-adrs.md`** · `guidance`
  Spec, ADR, or both; ADRs as historical records (ADR-0127); ADR status rules.
  **Load when**: deciding where a decision goes, setting ADR status, or editing an ADR.
- **`user-story-catalog.md`** · `guidance`
  Story speakers, identity, generated coverage, citing a story, splitting a catch-all.
  **Load when**: writing or citing a user story, or mapping a spec's `stories:` field.
- **`behavioral-conformance-specs.md`** · `guidance`
  Authoring items in the behavioral conformance spec layer (RMB, EMB, CSB).
  **Load when**: editing `specs/rm-behavior.yaml`, `em-behavior.yaml`, or
  `cs-behavior.yaml`.
- **`rfc-spec-authoring.md`** · `guidance`
  Protocol Specification structure: page map, fragments, `full.md`, citations,
  normative text rendered from the YAML (callouts, Requirements Catalog).
  **Load when**: adding, moving, or splitting a section, annex, or open question in
  the specification, or writing a normative statement in it.
- **`rfc-review-rubric.md`** · `guidance`
  Ordered mechanical and judgment checks for reviewing the Protocol Specification.
  **Load when**: reviewing or revising a page or fragment under
  `docs/reference/vultron-spec/`.

### Documentation

- **`documentation-strategy.md`** · `guidance`
  Trust in doc generations, which behavior view to edit, MkDocs withholding rules.
  **Load when**: docs disagree with code, editing behavior docs, or changing
  `mkdocs.yml` or a docs gate.
- **`documentation-sweeps.md`** · `guidance`
  Moving a docs claim is not verifying it; share content by include fragment.
  **Load when**: moving, extracting, or republishing `docs/` content, or syncing a
  mirrored table.
- **`diataxis-framework.md`** · `guidance`
  The Diátaxis compass for classifying a page, and the docs authoring tooling.
  **Load when**: writing a `docs/` page or deciding which quadrant it belongs to.
- **`site-information-architecture.md`** · `guidance`
  Stakeholder types versus CVD roles, page levels, routing, landing pages, and
  reading-path threads.
  **Load when**: changing `docs/` structure, nav, page frontmatter, landing pages,
  or threads.
- **`nav-usability-test.md`** · `guidance`
  How to run the agent usability test that gates a nav change and the rerun
  policy; its personas and tasks are in `nav-usability/`.
  **Load when**: changing the nav's tabs or second-level groups, or rerunning the
  test.

---

## Generated notes

- **`site-coverage-matrix.md`** · `generated`
  Count of reader-facing pages per stakeholder type and level (DF-11-008).
  **Load when**: deciding which audience or depth the docs underserve. Regenerate
  with `uv run docs-site --write`.
