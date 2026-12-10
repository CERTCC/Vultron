#  Copyright (c) 2026 Carnegie Mellon University and Contributors.
#  - see Contributors.md for a full list of Contributors
#  - see ContributionInstructions.md for information on how you can Contribute to this project
#  Vultron Multiparty Coordinated Vulnerability Disclosure Protocol Prototype is
#  licensed under a MIT (SEI)-style license, please see LICENSE.md distributed
#  with this Software or contact permission@sei.cmu.edu for full terms.
#  Created, in part, with funding and support from the United States Government
#  (see Acknowledgments file). This program may include and/or can make use of
#  certain third party source code, object code, documentation and other files
#  ("Third Party Software"). See LICENSE.md for more details.
#  Carnegie Mellon®, CERT® and CERT Coordination Center® are registered in the
#  U.S. Patent and Trademark Office by Carnegie Mellon University
"""The drift check: the ontology names only terms the code declares (ADR-0238).

The generated layers declare every Vultron term
(:data:`~vultron.metadata.ontology.sync.GENERATED_LAYERS`).  Every other file
under ``ontology/`` is checked against that set:

- :func:`parse_ontology` parses every RDF file, and reports each one that
  does not parse as ``path:line`` (MS-17-001);
- :func:`hand_written_drift` reports each Vultron-namespace IRI that a file
  no layer generates names and no layer declares, and each generated term
  such a file declares again;
- :func:`mapping_set_drift` reports each Vultron term that a row of an
  outside system's SSSOM mapping set (``ontology/<system>/*.tsv``) names and
  no layer declares.

A check reports every finding, not the first (EH-07-001).  The declared
terms come from :func:`declared_vultron_terms`.

The package splits by what is checked: :mod:`.terms` (the declared terms and
ontology IRIs, and :func:`term_problem`), :mod:`.rdf` (the RDF files) and
:mod:`.mapping_sets` (the SSSOM mapping sets).
"""

from vultron.metadata.ontology.drift.mapping_sets import (
    MAPPING_SET_SUFFIX,
    SSSOM_BUILT_IN_PREFIXES,
    TERM_COLUMNS,
    VULTRON_PREFIX,
    mapping_set_drift,
    mapping_set_files,
)
from vultron.metadata.ontology.drift.rdf import (
    OTHER_RDF_SUFFIXES,
    RDF_SUFFIXES,
    hand_written_drift,
    parse_ontology,
    parse_turtle,
    rdf_files,
)
from vultron.metadata.ontology.drift.terms import (
    DriftFinding,
    declared_ontology_iris,
    declared_vultron_terms,
    generated_ontology_iris,
    generated_paths,
    is_vultron_term,
    term_problem,
)

__all__ = [
    "DriftFinding",
    "MAPPING_SET_SUFFIX",
    "OTHER_RDF_SUFFIXES",
    "RDF_SUFFIXES",
    "SSSOM_BUILT_IN_PREFIXES",
    "TERM_COLUMNS",
    "VULTRON_PREFIX",
    "declared_ontology_iris",
    "declared_vultron_terms",
    "generated_ontology_iris",
    "generated_paths",
    "hand_written_drift",
    "is_vultron_term",
    "mapping_set_drift",
    "mapping_set_files",
    "parse_ontology",
    "parse_turtle",
    "rdf_files",
    "term_problem",
]
