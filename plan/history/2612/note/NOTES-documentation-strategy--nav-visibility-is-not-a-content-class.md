---
source: NOTES-documentation-strategy--nav-visibility-is-not-a-content-class
timestamp: '2026-12-08T18:58:10.621810+00:00'
title: 'Nav Visibility Is Not a Content Class: five subsections'
type: note
---

**Archived:** 2026-12-08
**Reason:** redundant — `.agents/skills/lint-docs/SKILL.md` § "Fragments and assembly units" (rule scopes, assembly units, host-derived quadrant), § "Auto-fix guard: edit kind, not file count", and Phase 1 empty-target failure; DF-09-007/008/009/011; ADR-0092 (rejected "exempt by content shape" option).
**Superseded by:** `.agents/skills/lint-docs/SKILL.md`; DF-09-007..009; ADR-0092.

---

### The two kinds of file

A page assembled from `{% include-markdown %}` directives is an **assembly
unit**; the files it pulls in are **fragments**.

| Rule scope | Evaluate against | Examples |
|---|---|---|
| Sentence or block | the fragment, with its own line numbers | spelling, filler, sentence shape, list and table discipline, Mermaid title and type, reference voice |
| Page | the assembly unit | acronym first use (DF-09-003), concept order (DF-09-005), page furniture and anything naming the H1 or nav label |

A page-scoped rule applied to a fragment reports an artifact of the split —
one acronym expansion per fragment on a single published page. Extracting a
fragment keeps its prose in `lint-docs`' targets (`_*.md` and
`docs/includes/**` are targets), so deduplicating by extraction (DF-10-002)
costs no coverage; the claims are still verified at the move
([documentation-sweeps.md](documentation-sweeps.md), DF-10-001). Every assembly
unit is already a target (no page is `_`-prefixed), and evaluating page-scoped
rules means reading its include directives in order, not building a resolver.

### The include graph is not a tree

A fragment can have several hosts in different Diátaxis quadrants (every
Protocol Specification section also renders on `full.md`; some `_oq-*.md`
files render on an Explanation page too). Quadrant selects the voice rules, so
a fragment's quadrant comes from its hosts, never from its own path
(DF-09-008).

### Content shape is not a usable exemption criterion

"Skip fragments with no prose" exempts the wrong files: pure admonitions and
table-looking fragments often carry substantive prose, and classifying by
shape means reading every file, which is what linting is.

### A gate that resolves zero targets must fail

A gate that checks nothing and passes is worse than no gate: its false clean
signal suppresses the review it replaced (DF-09-009).

### Auto-fix scale is about edit kind, not file count

A deterministic substitution (`markdownlint --fix`, `ruff format`) is safe
tree-wide; a model rewriting prose carries per-edit risk that does not shrink
with volume. A file-count guard blocks the safe fixes above its threshold and
permits the risky ones below it.

