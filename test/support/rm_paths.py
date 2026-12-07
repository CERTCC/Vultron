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

"""The RM states a participant's record holds on the way to each RM state.

A test seats a participant at some RM state by appending each status on the
path in turn, oldest first, so the record's history holds only valid steps.
Deferred and Closed are reached without passing Accepted.
"""

from vultron.core.states.rm import RM

#: The RM path to each state a received report can reach, oldest first.
RM_PATH_TO: dict[RM, tuple[RM, ...]] = {
    RM.RECEIVED: (RM.RECEIVED,),
    RM.INVALID: (RM.RECEIVED, RM.INVALID),
    RM.VALID: (RM.RECEIVED, RM.VALID),
    RM.ACCEPTED: (RM.RECEIVED, RM.VALID, RM.ACCEPTED),
    RM.DEFERRED: (RM.RECEIVED, RM.VALID, RM.DEFERRED),
    RM.CLOSED: (RM.RECEIVED, RM.VALID, RM.DEFERRED, RM.CLOSED),
}
