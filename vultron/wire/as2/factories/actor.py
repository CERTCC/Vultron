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
"""
Factory functions for outbound Vultron actor-recommendation activities.

These are the sole public construction API for activities involving
actor recommendations. Internal activity subclasses are
imported here and MUST NOT be imported by callers.

Spec: ``specs/activity-factories.yaml`` AF-01-001 through AF-04-003.
"""

from datetime import datetime
from typing import Any

from vultron.core.models._helpers import authored_times
from vultron.core.models.actor import CoreActor
from vultron.enums.roles import CVDRole
from vultron.wire.as2.factories._actor import carried_actor
from vultron.wire.as2.factories._construct import build_activity
from vultron.wire.as2.factories._context import (
    case_target_ref,
    with_case_context,
)
from vultron.wire.as2.factories._held import (
    as_answered,
    embedded_as_received,
    validated_as,
)
from vultron.wire.as2.vocab.activities.actor import (
    _AcceptActorRecommendationActivity,
    _AcceptCaseParticipantOfferActivity,
    _OfferCaseParticipantActivity,
    _RecommendActorActivity,
    _RejectActorRecommendationActivity,
    _RejectCaseParticipantOfferActivity,
)
from vultron.wire.as2.vocab.base.objects.activities.transitive import (
    as_Accept,
    as_Offer,
    as_Reject,
)
from vultron.wire.as2.vocab.base.objects.actors import as_Actor
from vultron.wire.as2.vocab.objects.case_participant import as_CaseParticipant
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCaseRef,
)


def recommend_actor_activity(
    recommended: as_Actor | CoreActor | str,
    target: as_VulnerabilityCaseRef | None = None,
    roles: list[str] | None = None,
    *,
    at: datetime,
    **kwargs: Any,
) -> as_Offer:
    """Build an Offer(Actor)[target=VulnerabilityCase] — actor recommendation.

    Recommends another actor for participation in a case. The case
    owner may then accept or reject the recommendation via
    :func:`accept_actor_recommendation_activity` or
    :func:`reject_actor_recommendation_activity`.

    Args:
        recommended: The actor being recommended: its profile as the sender
            holds it, or its URI, which travels as an actor reference
            (AKM-05-017).
        target: The ``VulnerabilityCase`` (or its URI) for which the
            actor is being recommended.
        roles: The CVD roles the recommender proposes the actor hold in the
            case, carried as ``roles`` (CM-16-003).
        **kwargs: Optional AS2 fields forwarded to the constructor
            (e.g. ``actor`` for the recommending party).

    Returns:
        An ``as_Offer`` whose ``object_`` is the recommended actor.

    Raises:
        VultronActivityConstructionError: If Pydantic validation fails.
    """
    return build_activity(
        "recommend_actor_activity",
        _RecommendActorActivity,
        at,
        lambda: {
            "object_": carried_actor(recommended),
            "target": case_target_ref(target),
            "roles": roles,
            **with_case_context(kwargs, target),
        },
    )


def accept_actor_recommendation_activity(
    offer: as_Offer,
    target: as_VulnerabilityCaseRef | None = None,
    *,
    at: datetime,
    **kwargs: Any,
) -> as_Accept:
    """Build an Accept(_RecommendActorActivity).

    Accepts a recommendation to add an actor to the case.  The
    ``offer`` is the recommendation as the sender holds it: one it received
    is validated as a recommendation and embedded as received
    (:func:`as_answered`), with its ``published`` and every other field as
    sent; anything else must already be the value
    :func:`recommend_actor_activity` returns.  This MUST be followed by an
    :func:`vultron.wire.as2.factories.case.rm_invite_to_case_activity`
    targeted at the recommended actor.

    Args:
        offer: The ``_RecommendActorActivity`` being accepted.
        target: The ``VulnerabilityCase`` (or its URI) for which the
            recommendation was made.
        **kwargs: Optional AS2 fields forwarded to the constructor
            (e.g. ``actor``).

    Returns:
        An ``as_Accept`` whose ``object_`` is the recommendation offer.

    Raises:
        VultronActivityConstructionError: If Pydantic validation fails.
    """
    return build_activity(
        "accept_actor_recommendation_activity",
        _AcceptActorRecommendationActivity,
        at,
        lambda: {
            "object_": as_answered(_RecommendActorActivity, offer),
            "target": case_target_ref(target),
            **with_case_context(kwargs, target),
        },
    )


def reject_actor_recommendation_activity(
    offer: as_Offer,
    target: as_VulnerabilityCaseRef | None = None,
    *,
    at: datetime,
    **kwargs: Any,
) -> as_Reject:
    """Build a Reject(_RecommendActorActivity).

    Rejects a recommendation to add an actor to the case.  The ``offer``
    is the recommendation as the sender holds it, embedded as for
    :func:`accept_actor_recommendation_activity`.

    Args:
        offer: The ``_RecommendActorActivity`` being rejected.
        target: The ``VulnerabilityCase`` (or its URI) for which the
            recommendation was made.
        **kwargs: Optional AS2 fields forwarded to the constructor
            (e.g. ``actor``).

    Returns:
        An ``as_Reject`` whose ``object_`` is the recommendation offer.

    Raises:
        VultronActivityConstructionError: If Pydantic validation fails.
    """
    return build_activity(
        "reject_actor_recommendation_activity",
        _RejectActorRecommendationActivity,
        at,
        lambda: {
            "object_": as_answered(_RecommendActorActivity, offer),
            "target": case_target_ref(target),
            **with_case_context(kwargs, target),
        },
    )


def offer_case_participant_activity(
    recommended: as_Actor | str,
    target: as_VulnerabilityCaseRef | None = None,
    roles: list[CVDRole] | None = None,
    *,
    at: datetime,
    **kwargs: Any,
) -> as_Offer:
    """Build an Offer(CaseParticipant)[target=VulnerabilityCase] for the Case Owner.

    Transforms the original ``Offer(Actor)[target=VulnerabilityCase]``
    recommendation into a typed
    ``Offer(CaseParticipant)[target=VulnerabilityCase]``, its participant
    carrying ``roles=[VENDOR]``, addressed to the Case Owner.  ``in_reply_to``
    in ``kwargs`` names the original ``Offer(Actor)[target=VulnerabilityCase]``,
    the suggestion the forward answers, and the forward sets no ``origin``
    (CM-16-004).

    Args:
        recommended: The actor being recommended as a participant.
        target: The ``VulnerabilityCase`` (or its URI).
        roles: Roles to assign; defaults to ``[CVDRole.VENDOR]`` (CM-16-003).
        **kwargs: Optional AS2 fields forwarded to the constructor
            (e.g. ``actor``, ``to``, ``in_reply_to``).

    Returns:
        An ``as_Offer`` whose ``object_`` is a ``as_CaseParticipant``.

    Raises:
        VultronActivityConstructionError: If Pydantic validation fails.
    """
    effective_roles = roles if roles is not None else [CVDRole.VENDOR]
    actor_id = getattr(recommended, "id_", None) or str(recommended)
    return build_activity(
        "offer_case_participant_activity",
        _OfferCaseParticipantActivity,
        at,
        lambda: {
            "object_": as_CaseParticipant(
                id_=f"{actor_id}#participant",
                attributed_to=actor_id,
                case_roles=effective_roles,
                **authored_times(at),
            ),
            "target": case_target_ref(target),
            **with_case_context(kwargs, target),
        },
    )


def accept_case_participant_offer_activity(
    offer: as_Offer,
    target: as_VulnerabilityCaseRef | None = None,
    *,
    at: datetime,
    **kwargs: Any,
) -> as_Accept:
    """Build an Accept(_OfferCaseParticipantActivity) from the Case Owner.

    Args:
        offer: The ``_OfferCaseParticipantActivity`` being accepted.
        target: The ``VulnerabilityCase`` (or its URI).
        **kwargs: Optional AS2 fields forwarded to the constructor.

    Returns:
        An ``as_Accept`` whose ``object_`` is the as_CaseParticipant offer.

    Raises:
        VultronActivityConstructionError: If Pydantic validation fails.
    """
    # Always re-validate to ensure inner objects (e.g. the object_ CaseParticipant
    # rehydrated from the DataLayer as a core type) are coerced to wire types.
    # serialize_as_any=True prevents PydanticSerializationUnexpectedValue when the
    # inner object_ is a core model; json round-trip normalises field aliases.
    return build_activity(
        "accept_case_participant_offer_activity",
        _AcceptCaseParticipantOfferActivity,
        at,
        lambda: {
            # Embedded as the Case Owner received it (DL-06-004).
            "object_": embedded_as_received(
                validated_as(_OfferCaseParticipantActivity, offer), offer
            ),
            "target": case_target_ref(target),
            **with_case_context(kwargs, target),
        },
    )


def reject_case_participant_offer_activity(
    offer: as_Offer,
    target: as_VulnerabilityCaseRef | None = None,
    *,
    at: datetime,
    **kwargs: Any,
) -> as_Reject:
    """Build a Reject(_OfferCaseParticipantActivity) from the Case Owner.

    Args:
        offer: The ``_OfferCaseParticipantActivity`` being rejected.
        target: The ``VulnerabilityCase`` (or its URI).
        **kwargs: Optional AS2 fields forwarded to the constructor.

    Returns:
        An ``as_Reject`` whose ``object_`` is the as_CaseParticipant offer.

    Raises:
        VultronActivityConstructionError: If Pydantic validation fails.
    """
    # Re-validated and embedded as received, as the Accept does
    # (accept_case_participant_offer_activity, DL-06-004).
    return build_activity(
        "reject_case_participant_offer_activity",
        _RejectCaseParticipantOfferActivity,
        at,
        lambda: {
            "object_": embedded_as_received(
                validated_as(_OfferCaseParticipantActivity, offer), offer
            ),
            "target": case_target_ref(target),
            **with_case_context(kwargs, target),
        },
    )
