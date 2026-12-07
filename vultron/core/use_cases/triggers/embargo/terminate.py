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

"""Embargo termination trigger use case.

An early cause (``OTHER`` when none is named, the default) ends the embargo
in force on the actor's own decision.  An ``END_TIME_REACHED`` cause is an
outside request to end it at its end time, such as a Sentinel monitoring
embargo timers sends: it takes the idempotent end-time path inside the
trigger's own tree, shaped as the CASE_MANAGER's lazy check
(:func:`~vultron.core.behaviors.embargo.end_time_tree.end_embargo_at_end_time_bt`)
is, is refused before the end time, and is answered as already done — no
activity — once the embargo has ended (ADR-0122).  An early request made
once the end time has passed takes that path too, so the embargo is recorded
as ending at its end time (EMB-13-003).

The trigger reads no store before its tree runs (BT-25-009).  The tree's
lookup (``ChooseTriggerTerminationNode``) chooses the termination at the
act's instant, and the tree takes the end-time path or the early one on it
when it ticks (``unless_already_ended_at_end_time``).
"""

import logging
from typing import Any, ClassVar

import py_trees.behaviour

from vultron.core.behaviors.embargo.end_time_tree import (
    EMBARGO_ALREADY_ENDED_KEY,
    unless_already_ended_at_end_time,
)
from vultron.core.behaviors.embargo.trigger_lookups import (
    ChooseTriggerTerminationNode,
    FoundEmbargoTermination,
    found_embargo_target,
)
from vultron.core.behaviors.embargo.trigger_tree import terminate_embargo_bt
from vultron.core.models.events.base import MessageSemantics
from vultron.core.use_cases.triggers._base import SvcFoundEmbargoTriggerBase
from vultron.errors import VultronWiringError

logger = logging.getLogger(__name__)


class SvcTerminateEmbargoUseCase(SvcFoundEmbargoTriggerBase):
    _assertion_semantic_type: ClassVar[str] = (
        MessageSemantics.TERMINATE_EMBARGO_ON_CASE.value
    )
    # Its own tree takes the end-time path once the end time has passed,
    # and answers for it, so the case-wide end-time check must not pre-empt
    # the request it would answer (ADR-0122, ADR-0135).
    _takes_case_clock_decisions: ClassVar[bool] = False

    def _target_lookup(self) -> py_trees.behaviour.Behaviour:
        # The termination this request asks for, or END_TIME_REACHED once
        # the end time has passed (EMB-13-003); an end-time request before
        # the end time is refused on every actor (ADR-0122).
        return ChooseTriggerTerminationNode(self._result_out)

    @property
    def _termination(self) -> FoundEmbargoTermination:
        """How the act ends the embargo, as the lookup chose it."""
        return found_embargo_target(self._result_out, FoundEmbargoTermination)

    def _termination_activity(self, to: list[str] | None) -> tuple[str, str]:
        """The termination ``Update`` the tree commits, as ``(id, body)``.

        Built from what the lookup recorded, when the commit node calls it.

        Raises:
            VultronWiringError: The lookup recorded no embargo in force; the
                tree's guards should have refused the request first.
        """
        found = self._termination
        if found.embargo_id is None:
            raise VultronWiringError(
                f"{type(self).__name__}: the Update was built for a case"
                " the lookup found no embargo in force on"
            )
        return self._captured_activity(
            self._factory.terminate_embargo(
                embargo_id=found.embargo_id,
                case_id=self._case_id,
                actor=self._actor_id,
                termination=found.termination,
                to=to,
                # The actor's own act, by trigger: nothing it answers.
                in_reply_to=None,
                at=self._at,
            )
        )

    def _build_tree(self) -> py_trees.behaviour.Behaviour:
        # The end-time path answers an embargo already ended as done; any
        # other request ends it with the termination the lookup chose.
        return unless_already_ended_at_end_time(
            terminate_embargo_bt(
                case_id=self._case_id,
                result_out=self._result_out,
                termination=None,
                activity_builder=self._termination_activity,
                actor_config=self._actor_config,
            ),
            self._result_out,
        )

    def _extra_execute_kwargs(self) -> dict[str, Any]:
        # The end-time path's nodes read the case from the run (BTND-01-008).
        return {"case_id": self._case_id}

    def _handle_result(self) -> None:
        if self._result_out.get(EMBARGO_ALREADY_ENDED_KEY):
            # The other end-time request ended it first: nothing committed.
            logger.info(
                "Actor '%s': embargo on case '%s' had already ended —"
                " end-time request answered as already done",
                self._actor_id,
                self._case_id,
            )
            return
        super()._handle_result()

    def _log_lifecycle_result(self) -> None:
        lr = self._lifecycle_result
        found = self._termination
        logger.info(
            "Actor '%s' terminated embargo '%s' on case '%s' (%s; EM %s → %s)",
            self._actor_id,
            found.embargo_id,
            self._case_id,
            found.termination.cause.kind,
            lr.em_before,
            lr.em_after,
        )
