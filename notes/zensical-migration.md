---
title: "Zensical Migration: Implementation Plan"
status: active
kind: plan
tracks:
  - "#7385"   # engine-neutral templates, nav-omission check, warning parser
  - "#7386"   # user-story table without table-cell includes
  - "#7387"   # build footer and publish date without a hook
  - "#7388"   # pilot: fragments and exec links on autorefs
  - "#7389"   # the rest of the fragments and exec links
  - "#7390"   # the engine switch
  - "#7384"   # keep or drop the project and process requirement pages
  - "#5546"   # epic: the docs site builds on Zensical
description: >
  How the docs site moves from MkDocs 1.x and Material for MkDocs to Zensical
  before Material's end of life on 2027-05-05 (ADR-0241, #294): what each
  build mechanism becomes, the link pattern for included fragments, the pilot
  rule, the order of the work, and the traps a Zensical build hides.
related_notes:
  - notes/documentation-strategy.md
related_specs:
  - specs/docs-build-workflow.yaml
  - specs/diataxis-requirements.yaml
  - specs/project-documentation.yaml
  - specs/tech-stack.yaml
relevant_packages:
  - vultron/metadata/docs
---

# Zensical Migration: Implementation Plan

ADR-0241 decides the target: the site builds on a pinned Zensical release and
uses only the features Zensical supports. No MkDocs hook and no Markdown
extension of ours runs inside the engine. Spike evidence (Zensical 0.0.72 and
0.1.6) is in the comments on #294.

## Rules for the Work

- **Pilot first.** A conversion of many items runs on about 10% of them in one
  task, then on the rest in a task blocked by the pilot. The rest runs unless
  the pilot changes the approach.
- **A page that is hard to convert is first a keep-or-drop question.** Ask
  whether the site needs it, or whether a simpler organization avoids the
  problem, before writing its conversion.
- **Prefer engine-neutral changes.** A change that builds on both MkDocs and
  Zensical merges before the engine switch. Only the switch task changes the
  engine.
- **A green Zensical build proves nothing by itself.** Zensical ignores unknown
  plugins, `hooks:` and many plugin options, and gives no warning. Compare the
  output with the MkDocs build, and run the built-site checks (`docs-links`,
  `docs-legacy-urls`, `docs-withheld`) on it.

## What Each Mechanism Becomes

| Mechanism today | On Zensical | Plan |
|---|---|---|
| `exec_page` hook | Not run; 429 callout blocks fail | Autorefs links, so a block needs no page; proved in the pilot |
| `full_page_links` hook | Not run | Autorefs resolves to the closest anchor, in-page on `full.md`; proved in the pilot |
| `build_version` hook | Not run | Footer and publish-date slots read the CI environment variables without a hook |
| `anchor_ids` hook | Not needed: Zensical counts ids in raw HTML | Removed at the switch |
| include-markdown | Shim ignores `start`, `end`, `heading-offset`; no link rewriting | Snippets syntax and autorefs links |
| Table-cell includes (`user_stories/table.md`, 220) | Fatal | The generator writes the story text into the cell |
| Exec-generated links (904 dead) | One `../` too many | Autorefs links |
| print-site | No equivalent | Dropped; `full.md` stays the one-page specification |
| `validation.nav.omitted_files` | Ignored | A repository check compares `docs/` with nav and `not_in_nav` |
| `dict.get` in `overrides/` | MiniJinja has no `dict.get` | Attribute access, which works on both engines |
| `^WARNING -` parsing in CI | Zensical prints `Warning:` | The parser reads both forms |

Config changes at the switch: `theme.variant: classic`, `pymdownx.snippets`
`base_path: ['.']` (Zensical's default is `docs/`), no `hooks:`, no print-site.
There is no `--site-dir` flag; `site_dir` in the config works inside the
project.

## Link Pattern for Fragments and Exec Output

A fragment links to another page by an autorefs identifier, such as
`[ADR-0088][adr-0088]`, not by a relative path. The link resolves from every
page that includes the fragment, at any depth, on both engines. Exec-generated
pages use the same form. A page that fragments link to needs a stable anchor
id. A fragment rendered on more than one page, such as a body page and
`full.md`, runs the same exec code on each, so a block cannot be told its page;
autorefs' closest-anchor resolution (`resolve_closest`) keeps the link in-page
where the target is on the same page. The pilot confirms Zensical honors it.
Do not emit `.md` links from exec blocks: under MkDocs they return 404 (see
the `source_href` docstring in `vultron/metadata/docs/requirement_catalog/`
`links.py`). Do not use site-absolute paths: they break local builds.

Measured on 2026-12-11: 1,251 include directives, 608 fragments, 300 fragments
with relative links, 246 whose links break without rewriting, 61 included from
more than one directory. Options in use: `start`/`end` 443 each,
`heading-offset` 35, `trailing-newlines=false` 481. Re-measure before the
pilot; the counts drift with the docs.

A fragment that used `heading-offset` is written at the heading level it
renders at. A `start`/`end` pair becomes a Snippets section marker.

## Order of the Work

1. Engine-neutral fixes: templates, nav-omission check, warning parser.
2. User-story table writes its text inline.
3. The build footer and publish-date slots work without the `build_version`
   hook.
4. Fragment and exec-link pilot (about 10%), including one spec fragment
   shared with `full.md`, to prove autorefs replaces `exec_page` and
   `full_page_links`. It first checks whether Zensical
   now supports include-markdown options or a public Module API
   (zensical/backlog#74); if so, re-plan before converting.
5. The rest of the fragments and exec links.
6. The switch: after the Zensical stable release (about 2027-02) and before
   2027-05-05. It pins the version, changes CI, and amends every requirement
   that names MkDocs, `mkdocs build --strict` or include-markdown.

An open question waits for the conversion (#7384): whether `reference/specs/project.md`
and `process.md` (about 1.8 MB each, 582 of the dead links together with
`architecture.md`) stay on the published site.
