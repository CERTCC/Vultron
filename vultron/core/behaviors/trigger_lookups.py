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
"""The lookups a trigger tree runs first, in place of reads before the run.

A trigger use case reads no store before its tree runs (BT-25-009,
ADR-0207).  What its request names by id — the executing actor, the case, a
stored object — is found by a lookup node at the front of the tree, and a
lookup that finds nothing keeps the trigger's not-found or refused result:
it records the same :class:`~vultron.errors.VultronError` the use case used
to raise in ``result_out["error"]``, which ``SvcBTTriggerBase`` re-raises
when the run fails.

Each lookup declares the per-act keys it reads (BT-25-006), so the trigger
runner seeds them from the request before the first tick (BT-25-007); the
case lookups are the exception, seeded for their own tick (see
:class:`RequireTriggerCaseNode`).  The
executing actor is the ``actor_id`` run key the bridge places on every run;
the driving adapter has already promoted the request's actor reference to
the actor's full id (ADR-0032), as it does the case reference.

:func:`with_trigger_lookups` puts the lookups ahead of the trigger's own
tree, in one Sequence, so the tree runs only once every lookup found its
value.
"""

from collections.abc import Sequence
from typing import Any, ClassVar, cast

import py_trees
from py_trees.common import Status
from py_trees.ports import PortInformation

from vultron.core.behaviors.act_inputs import declare_inputs
from vultron.core.behaviors.act_key_ports import (
    act_key_ports,
    act_key_remappings,
    act_value,
)
from vultron.core.behaviors.act_keys import (
    CASE_ID,
    INVITE_ID,
    OBJECT_ID,
    REPORT_ID,
    ActKey,
)
from vultron.core.behaviors.helpers import DataLayerConditionWithPorts
from vultron.core.behaviors.helpers.messages import (
    TRIGGER_FACTORY_UNAVAILABLE,
)
from vultron.core.behaviors.helpers.ports_base import (
    TRIGGER_PORT,
    TRIGGER_PORT_INPUT,
    TRIGGER_PORT_REMAPPING,
)
from vultron.core.behaviors.node_logger import (
    fail_with_fault,
    fail_with_reason,
)
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.report import VulnerabilityReport
from vultron.core.participants.authority import resolve_case_manager_id
from vultron.core.participants.role_predicate import has_role
from vultron.core.ports.received_activity_loader import (
    ReceivedActivityLoader,
)
from vultron.core.ports.trigger_activity import TriggerActivityPort
from vultron.core.services.participant_rm_state import (
    current_participant_rm_state,
)
from vultron.core.services.received_activity import holds_received_activity
from vultron.enums.roles import CVDRole
from vultron.errors import (
    VultronError,
    VultronNotFoundError,
    VultronOwnStateError,
    VultronValidationError,
    VultronWiringError,
)

__all__ = [
    "ReceivedActivityLookupNode",
    "RecordExecutingActorRMStateNode",
    "RequireCaseManagerNode",
    "RequireExecutingActorNode",
    "RequireExecutingActorRoleNode",
    "RequireHeldCaseInviteNode",
    "RequireStoredObjectNode",
    "RequireStoredReportNode",
    "RequireTriggerCaseNode",
    "TriggerLookupNode",
    "with_trigger_lookups",
]


class TriggerLookupNode(DataLayerConditionWithPorts):
    """Base of a trigger's lookups: find a stored value or refuse the request.

    A subclass names the per-act keys it reads in :attr:`READS`, those of
    them the runner seeds in :attr:`SEEDED`, and the keys it publishes in
    :attr:`PUBLISHED`.  The class gets one input port per read key and one
    output port per published key, each bound to its key's path; the
    constructor declares the seeded and published keys on the node
    (BT-25-006), so a tree that holds the lookup is seeded and checked for
    them (BT-25-007, BT-25-011).  A miss goes through :meth:`_refuse`, which
    records the error for the trigger to re-raise.  A lookup that reads
    through the trigger port, such as an offer as it was received, sets
    :attr:`READS_TRIGGER_PORT` and gets the port with :meth:`_trigger_port`.

    Args:
        result_out: The trigger's output dict; a refusal sets its
            ``"error"``.
        name: Node name; defaults to the class name.
    """

    #: The per-act keys this lookup reads.
    READS: ClassVar[tuple[ActKey, ...]] = ()
    #: The keys of :attr:`READS` the runner seeds from the trigger request.
    SEEDED: ClassVar[tuple[ActKey, ...]] = ()
    #: The per-act keys this lookup publishes for the rest of the tree.
    PUBLISHED: ClassVar[tuple[ActKey, ...]] = ()
    #: Whether this lookup reads through the trigger port.
    READS_TRIGGER_PORT: ClassVar[bool] = False

    def __init_subclass__(cls, **kwargs: Any) -> None:
        super().__init_subclass__(**kwargs)
        # The ports come from the keys alone, so a subclass that declares
        # its own would lose them here without a word (BTND-03-010).
        if own := {"INPUT_PORTS", "OUTPUT_PORTS"} & set(vars(cls)):
            raise TypeError(
                f"{cls.__name__} declares {sorted(own)}; a trigger lookup"
                " names its keys in READS, SEEDED and PUBLISHED instead"
            )
        if unread := set(cls.SEEDED) - set(cls.READS):
            raise TypeError(
                f"{cls.__name__} seeds {sorted(k.name for k in unread)},"
                " which it does not read; list them in READS too"
            )
        cls.INPUT_PORTS = {
            **DataLayerConditionWithPorts.INPUT_PORTS,
            **act_key_ports(*cls.READS),
            **(TRIGGER_PORT_INPUT if cls.READS_TRIGGER_PORT else {}),
        }
        cls.OUTPUT_PORTS = {
            key.name: PortInformation(
                data_type=(
                    key.value_type
                    if isinstance(key.value_type, type)
                    else object
                ),
                required=True,
            )
            for key in cls.PUBLISHED
        }

    def __init__(
        self, result_out: dict[str, object], name: str | None = None
    ) -> None:
        super().__init__(name=name or type(self).__name__)
        self._result_out = result_out
        declare_inputs(self, seeded=self.SEEDED, published=self.PUBLISHED)

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        remappings = act_key_remappings(*cls.READS, *cls.PUBLISHED)
        if cls.READS_TRIGGER_PORT:
            remappings.update(TRIGGER_PORT_REMAPPING)
        return remappings

    def _trigger_port(self) -> TriggerActivityPort:
        """The trigger port the run carries.

        Raises:
            VultronWiringError: The run carries none, or the lookup does not
                set :attr:`READS_TRIGGER_PORT`; a composition fault, which
                ``BTBridge`` reports as an internal error.
        """
        port = (
            self._try_get_input(TRIGGER_PORT)
            if self.READS_TRIGGER_PORT
            else None
        )
        if port is None:
            raise VultronWiringError(
                f"{self.name}: {TRIGGER_FACTORY_UNAVAILABLE}"
            )
        return cast(TriggerActivityPort, port)

    def _found_case(self) -> tuple[VulnerabilityCase, Status | None]:
        """The case ``/case_id`` names, or the failure to return.

        For a lookup behind :class:`RequireTriggerCaseNode`, which found the
        case: one gone since is a Regime 1 anomaly (ADR-0087), not the
        trigger's refusal.
        """
        return self._require_case(act_value(self, CASE_ID, str))

    @staticmethod
    def _stored_as[T](
        stored: object | None, object_id: str, kind: type[T], resource: str
    ) -> T:
        """*stored*, the store's value under *object_id*, as a *kind*.

        The one check a trigger lookup makes of a value it read.

        Args:
            stored: What the store returned for *object_id*.
            object_id: The id the request or a record named, for the errors.
            kind: The type the value must be.
            resource: The resource the not-found error names.

        Raises:
            VultronNotFoundError: The store holds nothing there (HTTP 404).
            VultronValidationError: It holds another type (HTTP 422).
        """
        if stored is None:
            raise VultronNotFoundError(resource, object_id)
        if not isinstance(stored, kind):
            raise VultronValidationError(
                f"'{object_id}' is not a {kind.__name__}"
                f" (got type '{getattr(stored, 'type_', type(stored).__name__)}')."
            )
        return stored

    def _refuse(self, error: VultronError, *, fault: bool = False) -> Status:
        """Record *error* for the trigger to re-raise, and fail.

        A lookup's miss is the client's request refused, so its facts log
        at DEBUG (SL-03-003); a *fault* — a store record that contradicts
        itself — logs at WARNING (SL-03-001).
        """
        self._result_out["error"] = error
        if fault:
            return fail_with_fault(self, str(error))
        return fail_with_reason(self, str(error))


class ReceivedActivityLookupNode(TriggerLookupNode):
    """Base of a trigger lookup that reads an activity this actor received.

    A receiver holds a received activity as the body that arrived, and core
    reads its facts only through the
    :class:`~vultron.core.ports.received_activity_loader.ReceivedActivityLoader`
    port (CLP-10-017, ADR-0149).  The trigger port is that loader, so this
    base sets :attr:`READS_TRIGGER_PORT`, and :meth:`_received_activities`
    reads the loader through :meth:`_trigger_port`.
    """

    READS_TRIGGER_PORT = True

    def _received_activities(self) -> ReceivedActivityLoader:
        """The loader of this actor's received activities.

        Raises:
            VultronWiringError: The run carries no trigger port, a
                composition fault (ARCH-20-001).
        """
        return self._trigger_port()


class RequireExecutingActorNode(TriggerLookupNode):
    """Refuse a trigger whose executing actor this store does not hold.

    Reads the ``actor_id`` run key, the actor the tree runs as, and refuses
    with ``VultronNotFoundError("Actor", …)`` (HTTP 404) when the store holds
    no record under it.
    """

    def update(self) -> Status:
        if (f := self._require_datalayer_and_actor()) is not None:
            return f
        assert self.datalayer is not None
        assert self.actor_id is not None
        if self.datalayer.read(self.actor_id) is None:
            return self._refuse(VultronNotFoundError("Actor", self.actor_id))
        return Status.SUCCESS


class RequireTriggerCaseNode(TriggerLookupNode):
    """Refuse a trigger whose case this store does not hold.

    Reads ``/case_id`` and refuses with
    ``VultronNotFoundError("VulnerabilityCase", …)`` (HTTP 404) when the
    store holds no case under it.  The trigger seeds the key for this node's
    tick from its request (``with_act_keys``): its tree's factories still
    seed ``/case_id`` for their own nodes the same way, so a runner seed
    would be a second source (BT-25-011) until those factories lose their
    case parameter.
    """

    READS = (CASE_ID,)

    def update(self) -> Status:
        if (f := self._require_datalayer()) is not None:
            return f
        assert self.datalayer is not None
        case_id = act_value(self, CASE_ID, str)
        # Lenient read (ADR-0087): a case this store does not hold is the
        # trigger's not-found refusal, not a Regime 1 anomaly.
        if self.datalayer.read_case(case_id) is None:
            return self._refuse(
                VultronNotFoundError("VulnerabilityCase", case_id)
            )
        return Status.SUCCESS


class RequireCaseManagerNode(TriggerLookupNode):
    """Fail a trigger whose held case names no CASE_MANAGER to address.

    A case always has a CASE_MANAGER (CM-02-014), so a held case that names
    none is this actor's own corrupt state, not the client's request: the
    node raises :class:`~vultron.errors.VultronOwnStateError`, which leaves
    the tree as an internal error (#6922).  A trigger whose act goes to the
    CASE_MANAGER or nowhere (PCR-08-011) thus never sends the act to anyone
    else (CM-24-014).  Reads ``/case_id``, seeded as
    :class:`RequireTriggerCaseNode`'s is; a missing case is that node's to
    refuse, ahead of this one.
    """

    READS = (CASE_ID,)

    def update(self) -> Status:
        if (f := self._require_datalayer()) is not None:
            return f
        assert self.datalayer is not None
        case, failure = self._found_case()
        if failure is not None:
            return failure
        if resolve_case_manager_id(case, self.datalayer) is None:
            raise VultronOwnStateError(
                f"Held case '{case.id_}' names no CASE_MANAGER"
                " (CM-02-014): the act has no one to go to (CM-24-014)."
            )
        return Status.SUCCESS


class RequireExecutingActorRoleNode(TriggerLookupNode):
    """Refuse a trigger whose executing actor does not hold *role* in the case.

    Reads ``/case_id``, seeded as :class:`RequireTriggerCaseNode`'s is, and
    the ``actor_id`` run key, and asks :func:`has_role` once (ARCH-24-009).
    An actor without the role is refused with ``VultronValidationError``
    (HTTP 422), whose message names the actor, the role and the case,
    followed by *reason*.

    Args:
        role: The role the executing actor must hold.
        reason: Why the act needs it, with the requirement it cites.
        result_out: As :class:`TriggerLookupNode`.
        name: As :class:`TriggerLookupNode`.
    """

    READS = (CASE_ID,)

    def __init__(
        self,
        role: CVDRole,
        reason: str,
        result_out: dict[str, object],
        name: str | None = None,
    ) -> None:
        super().__init__(result_out, name=name)
        self._role = role
        self._reason = reason

    def update(self) -> Status:
        if (f := self._require_datalayer_and_actor()) is not None:
            return f
        assert self.datalayer is not None
        assert self.actor_id is not None
        case_id = act_value(self, CASE_ID, str)
        if has_role(self.actor_id, case_id, self._role, self.datalayer):
            return Status.SUCCESS
        return self._refuse(
            VultronValidationError(
                f"'{self.actor_id}' is not the {self._role.name} of case"
                f" '{case_id}': {self._reason}"
            )
        )


class _RequireStoredNode(TriggerLookupNode):
    """Refuse a trigger whose named object this store does not hold.

    Reads the object's id from :attr:`KEY` and refuses with
    ``VultronNotFoundError(RESOURCE, …)`` (HTTP 404) when the store holds
    nothing under it, and with ``VultronValidationError`` (HTTP 422) when
    what it holds is not a :attr:`KIND` (:meth:`TriggerLookupNode._stored_as`).
    """

    #: The key the object's id is read from; a subclass names it, and it
    #: becomes the node's one read and seeded key.
    KEY: ClassVar[ActKey | None] = None
    #: The resource the not-found error names.
    RESOURCE: ClassVar[str]
    #: The type the object must be; ``object`` accepts any.
    KIND: ClassVar[type] = object

    def __init_subclass__(cls, **kwargs: Any) -> None:
        if cls.KEY is not None:
            cls.READS = cls.SEEDED = (cls.KEY,)
        super().__init_subclass__(**kwargs)

    def update(self) -> Status:
        if (f := self._require_datalayer()) is not None:
            return f
        assert self.datalayer is not None
        assert self.KEY is not None
        object_id = act_value(self, self.KEY, str)
        try:
            self._stored_as(
                self.datalayer.read(object_id),
                object_id,
                self.KIND,
                self.RESOURCE,
            )
        except (VultronNotFoundError, VultronValidationError) as exc:
            return self._refuse(exc)
        return Status.SUCCESS


class RequireStoredObjectNode(_RequireStoredNode):
    """Refuse a trigger whose ``/object_id`` names nothing this store holds."""

    KEY = OBJECT_ID
    RESOURCE = "AS2Object"


class RequireStoredReportNode(_RequireStoredNode):
    """Refuse a trigger whose ``/report_id`` names no stored report."""

    KEY = REPORT_ID
    RESOURCE = "VulnerabilityReport"
    KIND = VulnerabilityReport


class RequireHeldCaseInviteNode(TriggerLookupNode):
    """Refuse a trigger whose ``/invite_id`` names no Invite this actor holds.

    The case Invite an invitee answers is held as the body intake recorded
    (CLP-10-017): a stub Invite precedes its case, so the inbox processes it
    on arrival (PCR-06-005).  Refuses with
    ``VultronNotFoundError("RmInviteToCaseActivity", …)`` (HTTP 404) when
    this actor received no activity under that id.
    """

    READS = SEEDED = (INVITE_ID,)

    def update(self) -> Status:
        if (f := self._require_datalayer()) is not None:
            return f
        assert self.datalayer is not None
        invite_id = act_value(self, INVITE_ID, str)
        if not holds_received_activity(self.datalayer, invite_id):
            return self._refuse(
                VultronNotFoundError("RmInviteToCaseActivity", invite_id)
            )
        return Status.SUCCESS


class RecordExecutingActorRMStateNode(TriggerLookupNode):
    """Record the executing actor's RM state in the case, before the act.

    The narrative log reports the RM transition an act makes, not only its
    target state (SL-04-006), so a trigger that moves the actor's RM state
    reads the state it starts from here and finds it in
    ``result_out["rm_before"]`` once the run succeeds.  ``RM.START`` when the
    actor has no participant record or no status yet.  Refuses only a case
    whose participant index diverges from its participant list
    (``VultronValidationError``); a missing case is
    :class:`RequireTriggerCaseNode`'s to refuse, ahead of this node.  Its
    ``/case_id`` is seeded as :class:`RequireTriggerCaseNode`'s is.
    """

    READS = (CASE_ID,)

    #: The ``result_out`` key the state is recorded under.
    RESULT_KEY: ClassVar[str] = "rm_before"

    def update(self) -> Status:
        if (f := self._require_datalayer_and_actor()) is not None:
            return f
        assert self.datalayer is not None
        assert self.actor_id is not None
        case, failure = self._found_case()
        if failure is not None:
            return failure
        try:
            state = current_participant_rm_state(
                case, self.actor_id, self.datalayer
            )
        except VultronValidationError as exc:
            return self._refuse(exc, fault=True)
        self._result_out[self.RESULT_KEY] = state
        return Status.SUCCESS


def with_trigger_lookups(
    tree: py_trees.behaviour.Behaviour,
    lookups: Sequence[py_trees.behaviour.Behaviour],
) -> py_trees.behaviour.Behaviour:
    """*tree*, preceded by *lookups*, or *tree* itself when there are none.

    The lookups run first, in order, and the tree runs only when every one
    found its value; the first miss fails the run with the trigger's own
    refusal (BT-25-009).
    """
    if not lookups:
        return tree
    return py_trees.composites.Sequence(
        name=f"LookupsThen{tree.name}",
        memory=True,
        children=[*lookups, tree],
    )
