---
source: NOTES-affected-products--the-projection
timestamp: '2026-12-08T18:57:53.096347+00:00'
title: The Projection (affected-products)
type: note
---

**Archived:** 2026-12-08
**Reason:** delivered — #6785, #5130, #6936 closed; code in vultron/wire/csaf/projection_products.py, conformance.py, profiles.py
**Superseded by:** notes/case-products.md (lasting rules); CSAF-06-004, CSAF-06-014..019

---

## The Projection

The CSAF projection renders products and statuses (CSAF-06-004, CSAF-06-014 to
CSAF-06-018; `vultron/wire/csaf/projection_products.py`). What later work needs
from it:

- **Whose statements is a profile attribute.** `ProjectionProfile.statement_authors`
  says whether a cut shows the vendor's and the projecting actor's own statuses or
  every author's, so a new profile states it, as it states its TLP label. The cut
  takes the projecting actor's id (`ProjectionCut.of(..., projector=)`).
- **A projection never copies a reporter's product tree.** It renders the products
  on the vendors' records; a reporter's claim reaches a record only as a status the
  reporter authored (#6783).
- **The models admit what CSAF's mandatory tests refuse.** A product's path may
  stack branch categories or name a version or a vls range badly, its helper may
  repeat a hash algorithm, and a status may hold two VEX flags or contradicting
  remediations; `vultron/wire/csaf/conformance.py` holds those tests, and the
  renderer leaves such a product or helper field out and makes such a statement
  a note. The PURL (6.1.13) and VERS (6.1.50) checks are not among them: they
  live in the product's shared validated types, at the edge, not in the
  renderer, which never receives an invalid value (CM-36-008). A reporter's
  range rewritten into canonical form renders as its canonical name, and a
  product whose path holds one marked unparsed is left out with its statuses,
  so no invalid VERS is rendered and no status is widened (CSAF-06-019).
  Moving a test into the model is a CM-36 or CM-37 change.
- **The category is chosen over the rendered content.** `csaf_category` asks
  `vultron/wire/csaf/profiles.py` which profile the content meets, and the renderer
  refuses a category the content does not meet. A requirement the check cannot show,
  such as a fixed combined product's affected version, counts as unmet.
