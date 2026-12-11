---
status: proposed
date: 2026-12-11
created: 2026-12-11
updated: 2026-12-11
revision: 1
deciders: Allen D. Householder
consulted: >-
  Claude Opus 5.5; the plan-issue interview on #294 of 2026-12-11; the Zensical
  spikes on #294 (0.0.72, 2026-10-26; 0.1.6, 2026-12-11)
informed: Vultron contributors
stakeholder_type: [project-contributor]
---

# The Site Builds on Zensical, Using Only the Features Zensical Supports

## Context and Problem Statement

The documentation site builds with MkDocs 1.x and the Material for MkDocs theme.
Material for MkDocs reaches end of life on May 5, 2027, and MkDocs 2.0 is a rewrite that removes the plugin system the site depends on.
Zensical, from the Material for MkDocs team, reads `mkdocs.yml` and builds most MkDocs 1.x projects.

The site also depends on mechanisms that Zensical does not run or runs differently.
Zensical ignores MkDocs `hooks:` and ignores the include-markdown options `start`, `end` and `heading-offset`, and it gives no warning.
It does not rewrite relative links inside an included fragment, and it stops the build on an include tag in a table cell.
A spike against Zensical 0.1.6 found 246 fragments whose links break without that rewriting, and 904 dead links in exec-generated pages.

Which engine does the site build on after May 2027, and how does the site source change to fit it?

## Decision Drivers

- The site keeps building and publishing after Material for MkDocs reaches end of life.
- Every check on the built site keeps passing: links, anchors, withheld artifacts and URL continuity.
- The project maintains as little build machinery of its own as it can.
- An engine upgrade does not break the build through a private API.

## Considered Options

- Stay on MkDocs 1.x and Material for MkDocs after end of life
- Move to Zensical and keep the current source, with our own Markdown extensions for what Zensical does not run
- Move to Zensical and change the source to use only the features Zensical supports
- Move to a different site generator

## Decision Outcome

Chosen option: "Move to Zensical and change the source to use only the features Zensical supports", because it is the only option that keeps a maintained engine and adds no build machinery of our own.

The site source uses no MkDocs hook and no Markdown extension of our own that hooks into the engine.
Work that a hook does today happens when the page is generated instead.
Content that more than one page shows is included with a mechanism the engine supports.
An included fragment links to other pages by a link form that resolves from every page that includes it.
The engine version is pinned, and an upgrade is a reviewed change.

A conversion of many pages starts with a pilot on a small part of them.
The rest follows when the pilot shows the approach works.

### Consequences

- Good, because the site has a maintained engine after May 5, 2027.
- Good, because no build code of ours depends on a private Zensical API.
- Good, because most source changes also build on MkDocs, so they can merge before the engine changes.
- Bad, because hundreds of fragments and their links must be rewritten, which is more work than a compatibility extension.
- Bad, because the site loses its print edition: Zensical has no equivalent of the print-site plugin.
- Neutral, because Zensical is in beta until about February 2027, so the engine change waits for its stable release.

## Validation

The built-site checks run on the Zensical build in CI.
The configuration lists no `hooks:` and no Markdown extension from this repository.
During the transition, the Zensical output is compared with the last MkDocs output.

## Pros and Cons of the Options

### Stay on MkDocs 1.x and Material for MkDocs after end of life

- Good, because the site needs no change.
- Bad, because the theme and its plugins get no fixes or security updates after May 5, 2027.
- Bad, because a later Python or dependency upgrade can break the build with no upstream fix.

### Move to Zensical and keep the current source, with our own Markdown extensions

A spike showed that about 40 lines of our own extension code give the same headings and included content as MkDocs.

- Good, because the source and its authoring rules do not change.
- Bad, because the extension uses private Zensical APIs and private include-markdown functions, so any release can break it.
- Bad, because the project must compare the output again at each Zensical upgrade, for as long as the extension exists.

### Move to Zensical and change the source to use only the features Zensical supports

- Good, because the build has no code of ours inside the engine.
- Good, because the changes are ordinary source and generator changes that the existing checks verify.
- Bad, because the conversion is large: 1,251 include directives, 608 fragments and four hooks.

### Move to a different site generator

- Good, because a generator with a stable extension API removes the dependency on a beta engine.
- Bad, because the theme, the configuration, every template override and the authoring syntax change at once.
- Bad, because it gives up the Material for MkDocs look that Zensical keeps.

## More Information

The inventory, the link pattern and the order of the work are in `notes/zensical-migration.md`.
The spike results are in the comments on #294.
