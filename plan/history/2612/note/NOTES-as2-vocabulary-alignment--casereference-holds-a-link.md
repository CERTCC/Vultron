---
source: NOTES-as2-vocabulary-alignment--casereference-holds-a-link
timestamp: '2026-12-08T18:56:20.049660+00:00'
title: CaseReference Holds a Link
type: note
---

**Archived:** 2026-12-08
**Reason:** delivered — #6249 closed; the rel-table upkeep is enforced by test_namespace_index_page_lists_exactly_the_reference_rel_values
**Superseded by:** CM-05-004, CM-05-005, CM-05-012, CM-34-003; vultron/core/models/case_reference.py; docs/ns/index.md § Link relation types

---

## CaseReference Holds a Link

Issue: #6249.

**Decision.** `CaseReference` stays an `as:Object`, with its own id and the
lifecycle proposed in PR #6262 (ADR-0187, CM-34): offered, admitted or declined,
ledgered. Its `url` holds an `as:Link`:

- `href` is the referenced resource; `name` and `mediaType` describe it;
- the CVE reference tags (`patch`, `vendor-advisory`, …) become the Link's `rel`
  values. Unregistered relation types are URIs, e.g. under
  `https://certcc.github.io/Vultron/ns/rel/`. The Vultron `tags` field goes away.
- The vocabulary check moves from `tags` to `rel`.

This replaces an earlier choice to make `CaseReference` a Link subtype: `as:Link` is
disjoint with `as:Object` in the AS2 ontology, and a Link is a hint about another
resource, not a resource with its own id and lifecycle.

**AS2 basis.** VOC `url`: "links to representations of the object", range
`xsd:anyURI | Link`. VOC `rel`: "The value MUST conform to both the [HTML5] and
[RFC5988] 'link relation' definitions"; not functional. RFC 8288: extension relation
types are URIs. CORE §4.2: Link properties are hints about the referenced resource.

**Today.** Built. `vultron/core/models/case_reference.py` holds `CaseReference`
(`url`, `name`) and the `CaseReferenceLink` in its `url` (`href`, `name`,
`mediaType`, `rel`); `CVE_REFERENCE_TAG_RELS` maps each CVE tag to its relation
type, and only `related` is IANA-registered, so it stays a bare name. The wire
`as_Link.rel` takes one value or a list, because `rel` is not functional.

**Touches.** CM-05-004, CM-05-005, CM-05-012, CM-34-003, CSAF-03-009, and
a future FIRST VRDX-SIG vxref Idea (`FIRSTdotorg/vrdx-sig-vxref-wip`), which may
supply more `rel` values. A new value joins `CVE_REFERENCE_TAG_RELS` (or the
vocabulary beside it) and the `docs/ns/` relation table together.
