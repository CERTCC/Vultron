#!/usr/bin/env python
"""
Wire-layer alias for ProductStatus.

Per ARCH-25-003 (ADR-0099): the core class is the canonical form.
The as_-prefixed names follow the paired-name convention (ARCH-14-001).
"""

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

from typing import TypeAlias

from vultron.core.models.product_status import ProductStatus
from vultron.wire.as2.vocab.base.links import ActivityStreamRef
from vultron.wire.as2.vocab.base.registry import WIRE_TYPE_MAP

# Paired-name alias (ARCH-25-003, ADR-0099)
as_ProductStatus = ProductStatus

# Register core class in WIRE_TYPE_MAP so the parser admits it inline
WIRE_TYPE_MAP["ProductStatus"] = ProductStatus

as_ProductStatusRef: TypeAlias = ActivityStreamRef[ProductStatus]
