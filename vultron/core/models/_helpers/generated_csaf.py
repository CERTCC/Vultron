#!/usr/bin/env python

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
"""Which modules are the generated CSAF models (CSAF-05-002, ADR-0225).

The models generated from the pinned CSAF schema are the schema's own
structure and are never edited by hand (CSAF-05-003).  Code that treats
written core models one way and generated ones another, such as a preview's
loose forms or an architecture scan, asks here.
"""

#: The package the CSAF models are generated into.
GENERATED_CSAF_PACKAGE = "vultron.core.models.csaf"


def is_generated_csaf_module(module_name: str) -> bool:
    """Whether *module_name* is the generated CSAF models package or below it."""
    return module_name == GENERATED_CSAF_PACKAGE or module_name.startswith(
        f"{GENERATED_CSAF_PACKAGE}."
    )


__all__ = ["GENERATED_CSAF_PACKAGE", "is_generated_csaf_module"]
