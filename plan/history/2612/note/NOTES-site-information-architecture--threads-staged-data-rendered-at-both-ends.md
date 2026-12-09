---
source: NOTES-site-information-architecture--threads-staged-data-rendered-at-both-ends
timestamp: '2026-12-08T18:57:32.578269+00:00'
title: 'Threads: staged data, rendered at both ends (mechanics bullets)'
type: note
---

**Archived:** 2026-12-08
**Reason:** redundant — the shape, box, fragment, check and order mechanics restate DF-11-013/014/015/016/022/023/024/034/035/043/044/045/053 (statements and rationales); the operating details (commands, `framing:` tip, hand placement, tile classes, order baseline) stay in the condensed section.
**Superseded by:** DF-11-013..DF-11-053; condensed `notes/site-information-architecture.md` § "Threads: staged data, rendered at both ends".

---

### Threads: staged data, rendered at both ends

A thread is a partial order, not a sequence: a progression where order matters
at some points and not at others (ADR-0150).

- **Shape.** One thread per start page: an ordered list of **stages**, each
  with a goal-named title and an optional stopping-point mark, and each an
  unordered set ("read any of these") or a short ordered chain of pages with a
  blurb apiece. Stages are the start page's sections; a chain is a numbered
  list, a set a bulleted one (DF-11-013). Add
  explicit page-to-page edges only when a real thread needs an order stages
  cannot express; nobody has yet.
- **One source.** The thread lives in its start page's frontmatter. The start
  page's listing is spliced between markers by `uv run docs-site --write` and
  gated by `docs-site-sync` (DF-11-014), so do not edit the listing by hand:
  edit the data.
- **Members are reader-facing pages.** `uv run docs-threads` refuses an
  external URL, a working-record page or an include fragment as a member,
  because a member page carries the thread's box (DF-11-016). Put such a link
  in its stage's `framing:`, which renders under the stage heading; that is
  how `contribute.md` keeps its decision-record and developer-docs links.
- **Member pages and start pages carry a box per thread.** A member page's
  box is titled by situation, never by `stakeholder_type`, names the page's
  stage, links back to the start page ("Path overview"), and holds a previous
  tile and a next tile, each a list of links. An empty set leaves its tile
  empty, a tile of several pages says "pick one", and the page itself is not
  repeated. The tiles are shaded like buttons because a table read as data, not
  as directions onward; their classes live in `docs/stylesheets/components.css`
  and only the generator writes them (SG-45). A start page's box is one "Begin"
  tile to the first stage's entry pages, with no title, and it replaces the
  page's hand-written buttons: those were picked by hand and drifted from their
  own paths, while the tile is generated from the thread (DF-11-053, SG-50). A
  reader who knows the basics skips ahead by the goal-named stage headings, and
  a returning reader has the lookup link. The sets are
  the adjacent ones: the neighbor in a chain, or else the whole neighboring set
  stage (or the near end of a neighboring chain). It is the same for every
  reader, so no query parameter or referrer is needed (DF-11-035).
- **A box is a committed fragment, placed by hand.** `docs-site --write`
  generates one per thread and member (a section's anchor in its name) under
  `docs/start/_paths/<thread>/`; the page's author adds the `include-markdown`
  line where directions onward belong, and `uv run docs-path-boxes`, run in CI
  after the build, fails when a box is missing, naming the line to add
  (DF-11-045). The build never adds one (DF-11-044), because no pass finds the
  right spot: the Markdown pass would have to copy the toc extension's ids and
  cannot see headings printed by exec blocks, and the HTML pass is past MkDocs'
  link rewriting and checks. A section member's box says "section" and goes at
  that section's end (DF-11-043). The built site has the section's anchor as an id,
  so the same check fails when the box is not between that heading and the next
  one of the same or a higher level. With no box at the page end, the theme's
  footer stays.
- **Not a level sort.** The level rule forbids depending upward; it does not
  require a thread to climb in level. Order a thread by what the reader needs
  first.
- **Order is checked by the same scan.** `uv run docs-thread-order` fails when
  a member, or a fragment it renders, uses a term that a later member
  `introduces:` without linking out for it first (DF-11-024). A later stage
  comes after every earlier member, and a chain is ordered, but a set's members
  are not. Fix a finding with a link or a reorder; the baseline
  (`vultron/metadata/docs/thread_order_baseline.txt`, keyed by thread, page and
  term) may only shrink.
- **More threads, not more tabs.** The practitioner start page already serves
  someone deciding whether to adopt and someone working cases; splitting them
  adds a start page with its own thread, and no page's `stakeholder_type`
  changes.

