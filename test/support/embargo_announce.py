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

"""The CASE_MANAGER's ``Announce`` of an embargo's activating ``Update``.

Tests that send a replica the CM-31-030 notice of a shorter revision build it
here, as the CASE_MANAGER builds it: the shared ``Announce(<the act>)``
factory around the Case Owner's ``Update(EmbargoEvent{status: ACTIVE})``,
its id derived from the act (ADR-0203, ID-04-004).
"""

from datetime import datetime

from vultron.core.behaviors.case.nodes.announce_admitted_act import (
    EmitAnnounceAdmittedActNode,
)
from vultron.wire.as2.factories import (
    activate_embargo_activity,
    announce_admitted_act_activity,
)
from vultron.wire.as2.vocab.base.objects.activities.transitive import (
    as_Announce,
)
from vultron.wire.as2.vocab.objects.embargo_event import as_EmbargoEvent


def announced_activation(
    embargo: as_EmbargoEvent,
    *,
    context: str,
    actor: str,
    to: list[str],
    at: datetime,
    owner: str | None = None,
    **addressing: object,
) -> as_Announce:
    """*actor*'s ``Announce`` to *to* of *owner*'s activation of *embargo*.

    *owner* defaults to *actor*.  The activation names a stand-in proposal
    in ``inReplyTo``.  Any other *addressing* (``cc``) goes on the
    ``Announce``.
    """
    activation = activate_embargo_activity(
        embargo,
        in_reply_to=f"{embargo.id_}/proposal",
        context=context,
        actor=owner or actor,
        at=at,
    )
    return announce_admitted_act_activity(
        activation,
        context,
        actor=actor,
        to=to,
        id_=EmitAnnounceAdmittedActNode.announce_id(activation.id_, to[0]),
        at=at,
        **addressing,
    )
