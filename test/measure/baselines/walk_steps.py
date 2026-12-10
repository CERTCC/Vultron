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

"""Steps of the joint models that the baseline tests share."""

from vultron.core.states.em import EM
from vultron.measure.baselines.events import Event, EventKind
from vultron.measure.baselines.joint import JointModel, JointState
from vultron.measure.baselines.walk import Step


def active_start(
    model: JointModel, state: JointState
) -> Step[JointState, Event]:
    """Accepting the pending proposal, the embargo starting as ``ACTIVE``."""
    (step,) = [
        s
        for s in model.steps(state)
        if s.event == Event(EventKind.EMBARGO_START)
        and s.state.em is EM.ACTIVE
    ]
    return step
