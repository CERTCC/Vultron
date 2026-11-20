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

"""A participant's offer of case content, and the CASE_MANAGER's decision.

See :mod:`.trees` for the received tree and the admit and decline subtrees,
:mod:`.nodes` for their nodes (CM-34, ADR-0187).  The offer as the ledger
records it is :mod:`vultron.core.services.case_content_offer`.
"""

from vultron.core.behaviors.case.content_offer.trees import (
    INACTIVE_SENDER_REASON,
    admit_case_content_offer_bt,
    create_case_content_offer_received_tree,
    decline_case_content_offer_bt,
)

__all__ = [
    "INACTIVE_SENDER_REASON",
    "admit_case_content_offer_bt",
    "create_case_content_offer_received_tree",
    "decline_case_content_offer_bt",
]
