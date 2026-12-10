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
"""The generated layers of the Vultron ontology (ADR-0238).

Each generated layer is one Turtle file under ``ontology/``, built from a
code registry, with a write command and a check that fails when the
committed file differs from a fresh generation.  The package splits:

- :mod:`~vultron.metadata.ontology.turtle` — the one Turtle writer and the
  namespaces every layer uses;
- :mod:`~vultron.metadata.ontology.layer` — :class:`GeneratedLayer`, the
  record one layer registers, and :func:`declared_terms`;
- one module per layer, each listed in
  :data:`~vultron.metadata.ontology.sync.GENERATED_LAYERS`, such as
  :mod:`~vultron.metadata.ontology.wire_terms`;
- :mod:`~vultron.metadata.ontology.sync` — :data:`GENERATED_LAYERS`, the
  entry file ``ontology/vultron.ttl``, the Protégé catalog, and the write
  and in-sync check over all of them;
- :mod:`~vultron.metadata.ontology.drift` — the drift check: every file
  under ``ontology/`` parses, and no hand-written file or SSSOM mapping set
  names a Vultron term no generated layer declares;
- :mod:`~vultron.metadata.ontology.formal_report` — the report of what the
  layers declare with no formal-protocol counterpart;
- :mod:`~vultron.metadata.ontology.cli` — ``uv run --group ontology
  ontology --check|--write|--report``.

These modules are the only ones under ``vultron/`` that may import
``rdflib`` (IMPLTS-06-003).  It is in the ``ontology`` dependency group,
which a plain ``uv sync`` does not install, so this ``__init__`` imports no
submodule: a tool that only needs :data:`ONTOLOGY_GROUP` can read it
without ``rdflib``.
"""

#: The dependency group that holds ``rdflib`` (IMPLTS-06-003, ADR-0238).
#: Not a default group, so every deployed image's plain ``uv sync`` leaves
#: it out; the test and development environments install it by name.
ONTOLOGY_GROUP = "ontology"

__all__ = ["ONTOLOGY_GROUP"]
