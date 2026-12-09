---
source: NOTES-affected-products--the-product
timestamp: '2026-12-08T18:57:51.682246+00:00'
title: The Product (affected-products)
type: note
---

**Archived:** 2026-12-08
**Reason:** delivered — #6780, #6788, #6936 closed; code in vultron/core/models/product.py, vultron/core/services/case_products.py
**Superseded by:** notes/case-products.md (lasting rules); CM-36-001..009, ADR-0225

---

## The Product

The product, its offers and its ledger entries are built (CM-36, ADR-0225).
What the later work needs from them:

- **Read a held product through `vultron/core/services/case_products.py`.** A
  product sits inline on its vendor's participant record, never as a stored
  object of its own, so `dl.read(product_id)` finds nothing; `held_product` and
  `product_holder` are the one read (CM-36-001). A status (#6781) names its
  product by id and checks it there.
- **A projection assigns CSAF's `product_id`.** A product has none of its own:
  the token names a product inside one document. The projection (#6785) maps each
  Vultron id to its token, a combined product's `beginning_product_reference` and
  `subpaths` included, which name Vultron ids (CM-36-003, CM-36-004).
- **Reuse the offer flow by adding rows, not a tree.** A new kind of offered
  content is a row in `CASE_CONTENT_OFFER_KINDS`, its declines are rows of
  `OFFER_CHECKS` (`vultron/core/services/content_offer_admission.py`), and its
  merge is an `UpdatePolicy` (`vultron/core/services/record_update.py`), so the
  offer tree and the list merge stay one copy (CS-22-001).
- **A held combined product never reaches itself through its parts.** The
  model refuses a path naming its own id, and admission declines an update that
  would name it through another combination, so a projection may expand parts
  without a visited set. A trigger asks `combination_refusal` for the same rules
  as admission, never a copy of them (CM-36-004, RSH-09).
- **A product's identifiers are valid by type.** `ProductHelper` and
  `ProductBranch` (`vultron/core/models/product.py`) refuse a PURL that fails
  ECMA-427 or its package type's rules and a VERS that is not in normalised
  canonical form (CSAF 2.1 tests 6.1.13, 6.1.50), with the checks in
  `vultron/core/models/package_identifiers.py`. Every model that holds a
  product's content uses them, so a new one does too; each edge decides what an
  invalid identifier does (CM-36-008, ADR-0032). A vendor's offer is refused
  naming the field. The CSAF reader keeps the product: it leaves out an invalid
  PURL (CSAF-02-014), and holds a non-canonical VERS range rewritten into
  canonical form beside the reporter's text, or as written and marked
  `parsed: false` when it cannot be read (CSAF-02-015, CSAF-02-016;
  `vultron/core/models/reported_version_range.py`). A range is never dropped,
  because the path would then claim every version. The marks are the reader's
  alone: the CASE_MANAGER declines an offer stating one (CM-36-009), and an
  update stating a plain range replaces one.
- **An `Update(Product)` restates the name.** CSAF requires a full product name's
  `name`, so the product class does too; an update carries the held name when it
  changes none, and an equal name changes nothing (CM-36-007).
