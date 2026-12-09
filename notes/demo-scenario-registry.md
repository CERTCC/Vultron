---
title: Demo Scenario Registry — Self-Registration, Derived Paths, and the Generate-vs-Check Split
status: active
kind: guidance
description: >
  Implementation guidance for the self-registering demo scenario registry
  (ADR-0098): what the decorator carries and what is derived by convention, that
  a scenario is a module or a package of one name, how a fragment's docstring
  opens with the one domain sentence its generated story renders it as, why
  planned scenarios stay out of it, how the MS-13-003 marker selects the spec
  groups that specify a scenario, why discovery must walk the package, why
  `.github/demo-scenarios.json` stays committed, which consumers are generated
  versus checked in place, how the CLI builds its sub-commands from
  `ActorRole` declarations, how a scenario declares its path as the choices of
  its story and what discovery checks of the tree, and the registry's
  pitfalls.
related_specs:
  - specs/demo-ci.yaml
  - specs/multi-actor-demo.yaml
  - specs/meta-specifications.yaml
  - specs/diataxis-requirements.yaml
  - specs/case-proposal.yaml
  - specs/case-management.yaml
  - specs/code-style.yaml
related_notes:
  - notes/demo-interactive-ui.md
  - notes/demo-scenario-tree.md
  - notes/demo-scenario-tree-plan.md
  - notes/demo-ci-invariants.md
  - notes/demo-ci-diagnostics.md
  - notes/demo-ci-scenario-coverage.md
  - notes/demo-future-ideas.md
  - notes/demo-scenario-authoring.md
  - notes/vocabulary-registry.md
  - notes/documentation-sweeps.md
---

# Demo Scenario Registry — Self-Registration, Derived Paths, and the Generate-vs-Check Split

Each demo module declares itself with `@scenario`
(`vultron/demo/scenario/registry/`), and every scenario table, the CI matrix,
the plot manifest and the CLI derive from that one source (ADR-0098,
DEMOCI-11). The renderers,
checks and the `--check`/`--write` dumper live in
`vultron/metadata/demo_scenarios/` (`uv run demo-scenarios`); the
`demo-scenarios-sync` pre-commit hook runs `--check`. This note records what the
ADR alone does not make obvious.

---

## What the decorator carries, and what it must not

The decorator carries only facts the demo module is the authority for: `name`,
`label`, `participants`, `feature`, `in_pr_set` and `story`.

**Do not add path fields.** The demo module, the invariant harness and the
narrative page all derive from `name` (hyphens become underscores in file names;
see `registry/spec.py`). A stored path can be wrong about itself; a derived path
either resolves or fails a check (DEMOCI-11-003). If a scenario cannot satisfy a
convention, change the convention or rename the file: an override field re-opens
the drift channel for every scenario.

**A fragment's docstring opens with one domain sentence.** That sentence is
the line the step renders as in the scenario's generated story, so it says what
the step does in CVD domain terms and names no identifier, helper or container:
no backtick, no `snake_case` or `SCREAMING_SNAKE` name, no dotted `Name.Member`
notation, no leading `M<N>:` demo milestone marker, and no word naming a
container — a cast slug or the bare word itself (DEMOCI-11-065,
DEMOCI-11-066). `fragment_sentence` in
`vultron/demo/helpers/story/assembly.py` refuses the rest, reporting every
violation at once, and the rest of the docstring is the body, which no story
shows. A requirement or decision id in parentheses is a citation, not a code
identifier, so a sentence may carry one: the narrative pages cite requirements
in prose themselves, and the citation is how a reader checks the step against
the spec. A new scenario's narrative page therefore ends with a
`## The story as the code tells it` section holding one include of its
generated story, after the hand-written narrative — the narrative is written
without reading the code so that it can contradict it, and a rendering of the
code can only agree (DEMOCI-11-067).

**A scenario is a module or a package of one name.** A scenario over the
module-size threshold (CS-18-001) becomes a `<name_>_demo/` package: its
`__init__` re-exports `main`, `ROLES`, `CLI_HELP` and `STORY` (CS-18-003), so
importing the package registers it and the story checks read it, and a
`__main__.py` calls `main()`, so `python -m` still runs it. A `*_demo`
directory with no `__init__.py` is refused, because `pkgutil` would not list
it; one holding only `__pycache__` leftovers is ignored.
`ScenarioSpec.demo_path` follows whichever form the name resolves to. A ratchet
that reads a scenario's own code scans `ScenarioSpec.source_files`, never
`module_name` spelled as one `.py` file, or it skips every submodule. Both
forms of one name are refused.

## The path and the branch-point table

Each scenario declares its full path from the root of the scenario tree as the
ordered `(branch point, choice)` pairs its story chooses (DEMOCI-11-014,
DEMOCI-11-019). The pairs name
entries of `BRANCH_POINTS` (`vultron/demo/scenario/branch_points.py`), which
defines each decision once: the deciding `CVDRole`, the prompt, and the choices,
each a label and one trigger verb (DEMOCI-11-013, DEMOCI-11-047). The rest of
the tree's design is in [demo-scenario-tree.md](demo-scenario-tree.md) §
"Composition".

- **`story` is the only way a scenario places itself on the tree.** It is a
  required argument and there is no path parameter beside it, so the path
  cannot be written twice and no check has to catch a disagreement
  (DEMOCI-11-024). A scenario that gives no story fails with a `TypeError` at
  import.
- **Prompts and choice labels live only in the table.** `@scenario` takes no
  prompt or choice label (its `label` is the scenario's display casing), and
  `ui/` reads them from the generated index (#4727), so offline and live mode
  cannot disagree. A test pins the decorator's whole parameter set, as
  equality, so a re-added path parameter under any name fails it.
- **A choice is the deciding role's next trigger on that path.** Other roles'
  steps may run between the decision and that trigger, but the role's own
  earlier triggers may not: if the Vendor answers a note first, the decision
  comes after the answer. So when a reorder puts a role's step before its
  choice, move the decision with it.
- **"Carry on" is a trigger, never a skip.** Write the label as what happens
  ("Report the fix ready", not "invite nobody"); a silent party shows as what
  the other party does next.
- **A branch point is a decision, not a node.** A node is its path prefix, so
  one entry labels every node where that decision is made: a decision may
  recur on one path, and `owner-keep-case` serves both the `rvcv` and `rccv`
  families. Add a branch point only for a new decision.
- **Discovery fails closed on a malformed tree.** `ScenarioSpec` refuses an
  unknown branch point or choice; `discover_scenarios()` merges the paths with
  `build_scenario_tree()` (`vultron/demo/scenario/tree.py`) and refuses a path
  another scenario already declares, a path that is a strict prefix of another,
  and paths that decide different branch points at one node. Each has a test on a
  mutated registry in `test/demo_unit/test_scenario_tree.py`.
- **The deciding actor must hold the branch point's role.** A story names it
  in `choose(..., by=<cast name>)`, which `run_story` resolves to that actor's
  id, and the harness reads its role from its participant in the canonical case
  (DEMOCI-11-047,
  `vultron/demo/helpers/deciding_role.py`). Before an actor is a participant,
  its role comes from the act that brings it in: the root step's actor must
  be the report's author, and an invitee holds the role its Invite offers,
  which the CASE_MANAGER seats on an inert participant (CM-17-003). So report
  the root step after seeding, just before the report is submitted. A case
  owner holds only `case_owner` unless its container states default case
  roles (CP-01-013), which is why the first-Coordinator slot (`actor2`) states
  `["coordinator"]` and the first-Vendor slot (`actor1`) states `["vendor"]`.
- **Every choice is a mounted trigger and is taken.** The same file checks each
  choice's verb against the routes the prototype app mounts, and that some
  registered scenario takes every choice; an untaken choice is a dead end in
  the UI.

## Registration means built; planned scenarios live in the other register

A scenario gets a spec group before its demo exists. **Do not register it.** A
registered scenario is one whose module exists, and every derived-path check
depends on that; a `status="planned"` field would need per-entry exemptions.

Planned scenarios go in the planned scenario register in
[demo-future-ideas.md](demo-future-ideas.md) § "Planned scenario register": one
row per specified-but-unbuilt scenario, with the name in its own column in the
registry's name grammar, its tracking issue and its spec IDs.
`partition_problems()` (`scenario_groups.py`) fails a row that omits either, and
DEMOCI-11-010 requires every specified scenario to sit in exactly one register.

## Which spec groups specify a scenario: the MS-13-003 marker

The partition selects scenario groups by the marker MS-13-003 requires:
`trigger: {type: scenario_start, value: <name>}`, with `value` the scenario's
name (SR-02-018). `scenario_spec_groups()` reads it. The marker is the group
author's declaration, so a group without it silently belongs to neither register.

- **MS-13-004 follows:** a `scenario_start` group MUST hold at least one
  `BehavioralSpec` with non-empty `steps`; `spec-lint` fails it otherwise.
- **A `steps` block may not carry a new requirement.** It is a projection of the
  group's own statements. A state asserted only in its `expected` or
  `postconditions` is a MUST with no authority (MS-16-002); where a block must
  name a state its group does not state, cite the check that owns it (as
  DEMOMA-19-014 cites the universal Invariant 7).
- **Do not select by title or by DEMOMA-16 refiners.** A "Scenario" substring
  also matches DEMOMA-04, -18, -22 and -23, none of which specifies a scenario. "A
  group some DEMOMA-16 requirement refines" drops groups no DEMOMA-16 item
  refines, and the partition check then passes vacuously over them.
- **Check both directions.** `test_every_registered_scenario_is_named_by_a_spec_group`
  catches a built scenario with no group; its exception set is empty, and a new
  exception is argued in that constant's comment. A planned-register row with no
  group is never allowed.
- **Select the per-scenario DEMOMA-16 requirements by content, not ID range**
  (DEMOCI-11-007). One is per-scenario when it names an expected-semantic-types list
  **and** exactly one scenario as "the `<name>` scenario"; IDs inside the apparent
  range are not per-scenario and some outside it are.

## Discovery must walk the package, never an import list

Import-time registration sees only imported modules, so a hand-written import
list recreates the silent omission the registry removes. `discover_scenarios()`
walks `vultron.demo.scenario` with `pkgutil` and imports every `*_demo` module
and package; use it, not `registered_scenarios()`, wherever completeness matters
(DEMOCI-11-002). A test asserts the registered set equals the `*_demo.py`
modules and `*_demo/` packages on disk, because broken discovery otherwise looks
like a removed scenario. The same hazard applies to the AS2 vocabulary registry
([vocabulary-registry.md](vocabulary-registry.md)).

## Why `.github/demo-scenarios.json` stays committed

The `scenarios` job in `.github/workflows/demo-integration.yml` resolves its
matrix with `jq` right after checkout, with no Python environment. So the JSON is
a generated, committed artifact, never hand-edited, kept honest by `--check`.

- **Keep the projection narrow** (`demo`, `test_file`, `full_suite_only`):
  entries are splatted into `matrix: include:`, so every key becomes a variable
  in every step.
- **Emit explicit booleans** for `full_suite_only`: the filter is
  `select(.full_suite_only == false)`, so an omitted field drops a PR-set
  scenario from the matrix instead of erroring.

## The generate-vs-check split

Route each consumer by what it is:

| Consumer | Treatment | Why |
|---|---|---|
| `docs/` pages (`docs/topics/scenarios/index.md`, `docs/tutorials/container_demos.md`) | build-time render (DEMOCI-11-009) | Inside the mkdocs tree, so `markdown-exec` calls the renderer and nothing is committed; mind the link form (below) |
| `.github/demo-scenarios.json` | generate + `--check` | CI needs it before Python exists |
| `vultron/demo/scenario/plots.json` | generate + `--check` | Built by importing the stories, so a reordered fragment fails a PR check instead of the next recordings run (DEMOCI-11-034) |
| `test/ci/README-case-log-ratchet.md`, `vultron/demo/scenario/README.md` | generate + `--check` | Outside the mkdocs tree, read raw, so an include directive would render literally |
| `notes/` scenario tables | check in place (DEMOCI-11-042/007) | Rows interleave hand-written columns; a generator would have to write cells nobody wrote |
| `vultron/demo/cli/` sub-commands | built at import time (DEMOCI-11-011) | No committed copy at all |
| `ui/src/data/scenario_tree.json` | generate (`uv run export-demo-tree`) + `--check` (`demo-tree-sync`) | The UI reads the tree, not a copy; its case keys come from the committed recordings, so it follows them |
| `ui/src/recordings/` (`case-actor.jsonl` and `steps.json` per scenario) | generate (`uv run export-demo-recordings`); `--check` hook on the recorded set and its two files; content checked daily on `main`, which files a refresh Task; every pair checked byte for byte by the shared-prefix test | A run of every scenario takes minutes, and a stale recording is work to schedule, not a reason to block a PR: a few days of lag is accepted, so no PR has to regenerate |
| `specs/` DEMOCI-06-002/003 and per-scenario DEMOMA-16 | check only | A requirement keeps its prose so it stays citable |
| `mkdocs.yml` nav | check completeness | Hand-written labels |
| `docs/topics/scenarios/*.md` narrative pages | check page set, frontmatter and the closing story section (DEMOCI-11-012, DEMOCI-11-046, DEMOCI-11-067) | Hand-written prose that ends with one generated include |
| `docs/topics/scenarios/_<name>-story.md` | generate + `--check` | The same plot in domain terms, one file per scenario so a page can include it; the set's membership is the registry, not a declaration (DEMOCI-11-067, DEMOCI-11-069) |
| Any consumer's prose count | check absence (DEMOCI-11-008) | A count is another copy; the table is the count |

**Name each column's authority.** In the checked `notes/` tables, `Scenario`
comes from the registry, `Spec` from the spec corpus, `Covered by minimum set`
membership from `in_pr_set`, and the semantic-type ticks from each harness's
`_XXX_EXPECTED_SEMANTIC_TYPES` constant (read by AST, so the hook never imports a
test module). A column with no named authority goes unratcheted and drifts.

**A recording is generated, never hand-edited.** Run
`uv run export-demo-recordings --scenario <name>` (`vultron/demo/recordings/`)
to rewrite `ui/src/recordings/<name>/case-actor.jsonl` and its `steps.json`,
the ledger tail at each declared step, which `run_story` marks as it passes the
story's choices. The shared-prefix test compares every pair of committed
recordings byte for byte up to where their paths part (DEMOCI-11-017,
DEMOCI-11-018), so regenerate a scenario's siblings with it: one fresh
recording beside stale siblings can fail that test. A PR need not regenerate:
the daily `demo-recordings` workflow regenerates the tree index alongside the
recordings and files a refresh Task when recordings lag `main` (#5462). Its
artifact is rooted at `ui/src/` (`recordings/` and `data/scenario_tree.json`),
so unpack it there, not at the repository root.
Regenerate in the PR only when the change needs current recordings (a UI change,
or a new scenario, which the `--check` hook requires). Then run
`uv run export-demo-tree`: the tree index lists each recording's case ids, so a
new or refreshed recording leaves it stale. Then run `npm test -- -u` in `ui/`
and commit `ui/src/utils/replay-golden/`: the UI job fails on a recording whose
Log Replay golden file differs or is missing (#4729). The `demo-runner` service in
`docker/docker-compose-multi-actor.yml` must set every cast slot's base-URL
env var: the recorder reads the container layout from there and refuses a role
it cannot place (#3901).

**The mkdocs-tree boundary is load-bearing.** `include-markdown` expands only at
build time and only under `docs/`; in `notes/` or `test/ci/` it renders as
literal text.

**Narrative pages carry no status claim.** `narrative_pages.py` refuses a page
whose stem names no registered scenario (no CI run exercises it) and refuses
`status:` or `maturity:` frontmatter: a page cannot know whether its scenario
passes, and the live answer is the demo-integration workflow (MS-16-002). A
missing page is `missing_derived_paths`'s finding, not this check's. A
`_`-prefixed file in the directory is an include fragment the narratives share,
not a page, so the check skips it (DEMOCI-11-046, DF-09-011).

## The CLI is a registry consumer, and `ActorRole` is what lets it be one

`vultron/demo/cli/` builds one sub-command per discovered scenario
(DEMOCI-11-011). The options are not derivable from the scenario name: each
actor's flag stem is the part it plays while its container is a cast slot (see
[demo-scenario-authoring.md](demo-scenario-authoring.md) § "Every Scenario Runs
on the Fixed Cast"), and which actors take an id varies by scenario.

**Do not move option metadata onto `@scenario`.** DEMOCI-11-001 confines the
decorator to facts every derived artifact uses. Each scenario module declares
instead:

- `ROLES: list[ActorRole]` (`vultron/demo/helpers/actor_roles.py`), in `main()`
  parameter order, each actor seated in a cast slot. Its `role_map()` is what
  the family's shared client factory reads each address from, so a scenario
  module declares no `*_BASE_URL` constant of its own.
- `CLI_HELP: str`, the sub-command's `--help` body.

Load-bearing details:

- **Order is stated once, in `role_kwarg_names()`.** The factory and
  `test/architecture/test_scenario_roles_match_main_kwargs.py` both read it; do
  not re-derive it in either.
- **The signature ratchet checks both directions.** A `main()` keyword no role
  declares gets no option, so the scenario silently runs against its fallback
  constant — a working-looking demo pointed at the wrong container.
- **No hand-declared sub-command.** A stray `@main.command(name="rv")` would
  shadow the generated one with every runtime check green;
  `test_no_scenario_subcommand_is_hand_declared` checks the AST, and a sibling
  test asserts `cli.py` imports no `*_demo` module by name.
- **Nothing about a container is per-scenario.** Every option's env var is its
  slot's, and `test/demo_unit/test_scenario_cli_factory.py` §
  `TestOptionsComeFromTheCast` fails a scenario that derives one from a role
  name instead.

## Name order is the canonical order, everywhere

`registered_scenarios()` sorts by `name`, which matches `pkgutil` discovery
order, and every consumer uses that order. PR-set membership reads off the
`Covered by minimum set` column, not position. Do not reintroduce a grouped order
to make the PR set contiguous: the grouping would be a second, unratcheted fact
about the same rows.

## A rendered link is not a MkDocs link

A `[rv](rv.md)` link printed from a `markdown-exec` block is **not** rewritten:
the block renders on a child `Markdown` instance without MkDocs's link
treeprocessor, so the `.md` href 404s on the built site and
`mkdocs build --strict` stays green. The renderer emits built-site URLs (`rv/`),
which assumes `use_directory_urls`; a test pins that assumption.

## Pitfalls

- **A count restated in prose is another copy.** Say "the scenarios" and let the
  table be the count (MS-16-001, DEMOCI-11-008).
- **Do not widen the CI invariant command to the directory.** The
  `_AllSkipGuard` in `test/ci/invariants/conftest.py` (DEMOCI-10-005,
  DEMOCI-10-017) judges the whole session, so it catches a vacuous green only
  because CI runs one harness file at a time.
- **Do not make imports lazy.** Importing one demo module costs about the same as
  importing all of them (the shared `vultron` import dominates); lazy
  per-scenario imports would lose whole-package discovery.
- **Discovery fails closed.** `discover_scenarios()` raises when a `*_demo`
  module registers nothing, because a short table looks complete.
- **A copy-pasted decorator is caught by module name.** The registry refuses a
  declared `name` whose derived module is neither the declaring `__module__` nor
  a package containing it (skipped for `__main__`, so script runs still work);
  the derived paths alone would still resolve to the copied-from module.
- **Splicing refuses a file with no markers.** Appending would leave two tables
  on one subject, so `--write` also refuses to create a consumer from nothing.
