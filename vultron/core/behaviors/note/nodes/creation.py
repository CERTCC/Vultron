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

"""Creation-oriented note BT nodes."""

import json

from py_trees.common import Status

from vultron.core.behaviors.helpers import DataLayerActionWithPorts
from vultron.core.behaviors.node_logger import fail_with_error
from vultron.errors import VultronRefusalError


class CreateNoteNode(DataLayerActionWithPorts):
    """Create and persist a Note via the TriggerActivityPort."""

    def __init__(
        self,
        note_name: str,
        note_content: str,
        case_id: str,
        result_out: dict,
        in_reply_to: str | None = None,
        name: str | None = None,
    ) -> None:
        super().__init__(name=name or self.__class__.__name__)
        self.note_name = note_name
        self.note_content = note_content
        self.case_id = case_id
        self.result_out = result_out
        self.in_reply_to = in_reply_to

    def update(self) -> Status:
        if (f := self._require_datalayer_and_actor()) is not None:
            return f
        assert self.datalayer is not None
        assert self.actor_id is not None
        if (f := self._require_factory()) is not None:
            return f
        assert self.trigger_activity_factory is not None

        try:
            note_id, note_blob = self.trigger_activity_factory.create_note(
                name=self.note_name,
                content=self.note_content,
                context_id=self.case_id,
                attributed_to=self.actor_id,
                in_reply_to=self.in_reply_to,
                at=self._require_act_instant(),
            )
        except VultronRefusalError as e:
            # The note cannot be built as asked: the request's fault, so the
            # trigger answers it as one.  Any other error escapes to BTBridge
            # as an internal error (BTND-09-004, ADR-0223).
            return fail_with_error(self, e)
        self.result_out["note_id"] = note_id
        self.result_out["note_dict"] = json.loads(note_blob)
        self.feedback_message = f"Created note '{note_id}'"
        self.logger.info("%s: %s", self.name, self.feedback_message)
        return Status.SUCCESS
