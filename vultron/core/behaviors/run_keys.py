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

"""The keys ``BTBridge`` places on every run, and the vocabulary lookup.

A :class:`~vultron.core.behaviors.act_keys.RunKey` is a key the bridge
supplies on every run: the store, the executing actor, the received
activity, the ports and the act's instant (BT-05-003, BT-17-012).  A tree
never declares one.  The per-act keys a tree declares are in
:mod:`vultron.core.behaviors.act_keys`.
"""

from collections.abc import Mapping
from types import MappingProxyType

from vultron.core.behaviors.act_keys import ACT_KEYS, ActKey, RunKey
from vultron.core.behaviors.bridge.act_instant import ACT_INSTANT_KEY
from vultron.core.behaviors.run_cause import RUN_CAUSE_KEY

__all__ = ["RUN_KEYS", "vocabulary_key"]

#: The keys ``BTBridge`` places on every run, by name (BT-05-003, BT-17-012).
RUN_KEYS: Mapping[str, RunKey] = MappingProxyType(
    {
        key.name: key
        for key in (
            RunKey(
                "datalayer",
                object,
                "The executing actor's store (BT-05-002, ADR-0073).",
            ),
            RunKey(
                "actor_id",
                str,
                "The id of the actor the tree runs as (BT-05-003).",
            ),
            RunKey(
                "activity",
                object,
                "The received event a received tree runs for (BT-05-003).",
            ),
            RunKey(
                "trigger_activity_factory",
                object,
                "The port that builds outbound activities (ARCH-01-004).",
            ),
            RunKey(
                "wire_render_port",
                object,
                "The port that renders a core object to wire shape"
                " (ARCH-20-001).",
            ),
            RunKey(
                "case_projection_port",
                object,
                "The port that renders a cut case as a document (ADR-0219).",
            ),
            RunKey(
                "sync_port",
                object,
                "The port that fans a ledger entry out (SYNC-02-003).",
            ),
            RunKey(
                "is_leader",
                object,
                "The leadership guard of the run (SYNC-09-003).",
            ),
            RunKey(
                RUN_CAUSE_KEY,
                object,
                "The act each actor's later nodes in the run follow, as the"
                " node that committed it declared it; a later act names it"
                " in ``inReplyTo`` (RF-08-005).",
            ),
            RunKey(
                ACT_INSTANT_KEY,
                object,
                "The act's instant (ADR-0176).",
            ),
        )
    }
)


def vocabulary_key(path_or_name: str) -> ActKey | RunKey | None:
    """The vocabulary key named by *path_or_name*, or ``None``.

    Accepts the bare name (``case_id``) or the absolute path (``/case_id``).
    """
    name = path_or_name.removeprefix("/")
    return ACT_KEYS.get(name) or RUN_KEYS.get(name)
