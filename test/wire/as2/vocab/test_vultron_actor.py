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
Tests for as_VultronPerson, as_VultronOrganization, as_VultronService, and
as_VultronActorMixin (EP-01-001).
"""

import unittest
from datetime import timedelta

import pytest
from pydantic import ValidationError

from test.support.objects import make, with_times
from vultron.core.models.actor import (
    CoreActor,
    VultronApplication as CoreVultronApplication,
    VultronGroup as CoreVultronGroup,
    VultronOrganization as CoreVultronOrganization,
    VultronPerson as CoreVultronPerson,
    VultronService as CoreVultronService,
)
from vultron.core.models.registry import CORE_TYPE_MAP
from vultron.wire.as2.enums import as_ActorType
from vultron.wire.as2.vocab.base.objects.actors import as_Actor
from vultron.wire.as2.vocab.base.registry import WIRE_TYPE_MAP
from vultron.wire.as2.vocab.objects.embargo_policy import as_EmbargoPolicy
from vultron.wire.as2.vocab.objects.vultron_actor import (
    as_VultronApplication,
    as_VultronGroup,
    as_VultronOrganization,
    as_VultronPerson,
    as_VultronService,
)

ACTOR_ID = "https://example.org/actors/vendor"
INBOX = "https://example.org/actors/vendor/inbox"


def _make_policy(actor_id: str = ACTOR_ID) -> as_EmbargoPolicy:
    """A policy for *actor_id* — the profile that carries it (EP-01-001)."""
    return make(
        as_EmbargoPolicy,
        attributed_to=actor_id,
        preferred_duration=timedelta(days=90),
        minimum_duration=timedelta(days=45),
        maximum_duration=timedelta(days=180),
        content="Prefer 90 days.",
    )


class TestVultronPersonBasics(unittest.TestCase):
    """as_VultronPerson retains Person type and supports embargo_policy."""

    def test_as_type_is_person(self) -> None:
        p = make(as_VultronPerson, id_="https://example.org/users/alice")
        assert p.type_ == as_ActorType.PERSON

    def test_embargo_policy_defaults_to_none(self) -> None:
        p = make(as_VultronPerson, id_="https://example.org/users/alice")
        assert p.embargo_policy is None

    def test_embargo_policy_inline_object(self) -> None:
        policy = _make_policy()
        p = make(
            as_VultronPerson,
            id_=ACTOR_ID,
            embargo_policy=policy,
        )
        assert isinstance(p.embargo_policy, as_EmbargoPolicy)
        assert policy.id_ == p.embargo_policy.id_
        assert timedelta(days=90) == p.embargo_policy.preferred_duration

    def test_embargo_policy_reference_string_is_refused(self) -> None:
        """The policy is carried inline as part of the profile, never as a
        reference to fetch (EP-01-001, CP-01-010)."""
        with pytest.raises(ValidationError) as ctx:
            as_VultronPerson.model_validate(
                with_times(
                    as_VultronPerson,
                    {
                        "id": "https://example.org/users/alice",
                        "embargoPolicy": "https://example.org/policies/alice-ep",
                    },
                )
            )
        # The refusal names the legacy shape and the operator remedy.
        assert "must be carried inline" in str(ctx.value)
        assert "must be reset" in str(ctx.value)

    def test_another_actors_policy_is_refused(self) -> None:
        """A profile carries only its own policy (EP-01-001, CP-01-010)."""
        with pytest.raises(ValidationError):
            make(
                as_VultronPerson,
                id_="https://example.org/users/alice",
                embargo_policy=_make_policy(),
            )

    def test_is_instance_of_core_actor(self) -> None:
        p = make(as_VultronPerson)
        assert isinstance(p, CoreActor)

    def test_json_round_trip_no_policy(self) -> None:
        p = make(
            as_VultronPerson,
            name="Alice",
            id_="https://example.org/users/alice",
        )
        j = p.model_dump_json(by_alias=True, exclude_none=True)
        assert "Person" in j
        assert "embargoPolicy" not in j

    def test_json_round_trip_with_inline_policy(self) -> None:
        policy = _make_policy()
        p = make(
            as_VultronPerson,
            name="Alice",
            id_=ACTOR_ID,
            embargo_policy=policy,
        )
        j = p.model_dump_json(by_alias=True, exclude_none=True)
        assert "Person" in j
        assert "embargoPolicy" in j
        assert "EmbargoPolicy" in j


class TestVultronOrganizationBasics(unittest.TestCase):
    """as_VultronOrganization retains Organization type and supports
    embargo_policy."""

    def test_as_type_is_organization(self) -> None:
        org = make(
            as_VultronOrganization, id_="https://example.org/orgs/vendor"
        )
        assert org.type_ == as_ActorType.ORGANIZATION

    def test_embargo_policy_defaults_to_none(self) -> None:
        org = make(
            as_VultronOrganization, id_="https://example.org/orgs/vendor"
        )
        assert org.embargo_policy is None

    def test_embargo_policy_inline_object(self) -> None:
        policy = _make_policy()
        org = make(
            as_VultronOrganization,
            id_=ACTOR_ID,
            embargo_policy=policy,
        )
        assert isinstance(org.embargo_policy, as_EmbargoPolicy)
        assert timedelta(days=90) == org.embargo_policy.preferred_duration

    def test_is_instance_of_core_actor(self) -> None:
        org = make(as_VultronOrganization)
        assert isinstance(org, CoreActor)


class TestVultronServiceBasics(unittest.TestCase):
    """as_VultronService retains Service type and supports embargo_policy."""

    def test_as_type_is_service(self) -> None:
        svc = make(as_VultronService, id_="https://example.org/services/bot")
        assert svc.type_ == as_ActorType.SERVICE

    def test_embargo_policy_defaults_to_none(self) -> None:
        svc = make(as_VultronService, id_="https://example.org/services/bot")
        assert svc.embargo_policy is None

    def test_is_instance_of_core_actor(self) -> None:
        svc = make(as_VultronService)
        assert isinstance(svc, CoreActor)


class TestVultronActorTypePreservation(unittest.TestCase):
    """Subclass types remain distinct and don't override each other."""

    def test_person_and_org_have_different_types(self) -> None:
        p = make(as_VultronPerson)
        org = make(as_VultronOrganization)
        assert p.type_ != org.type_

    def test_person_type_is_not_service(self) -> None:
        p = make(as_VultronPerson)
        svc = make(as_VultronService)
        assert p.type_ != svc.type_


class TestWireActorVocabularyAndRoundTrip(unittest.TestCase):
    def test_vocabulary_points_to_wire_actor_types(self) -> None:
        # ARCH-12-014: WIRE_TYPE_MAP["Actor"] must be the wire as_Actor, not CoreActor.
        # CoreActor was removed from VOCABULARY in issue #1992.
        # ARCH-23-002: actor type_ value keys live in WIRE_TYPE_MAP, not VOCABULARY.
        assert WIRE_TYPE_MAP["Actor"] is as_Actor
        assert WIRE_TYPE_MAP["Person"] is as_VultronPerson
        assert WIRE_TYPE_MAP["Organization"] is as_VultronOrganization
        assert WIRE_TYPE_MAP["Service"] is as_VultronService
        assert WIRE_TYPE_MAP["Application"] is as_VultronApplication
        assert WIRE_TYPE_MAP["Group"] is as_VultronGroup

    def test_service_type_resolves_to_vultron_service_in_both_maps(
        self,
    ) -> None:
        """Core and wire agree on what a ``Service`` row is (#4612).

        The deleted ``CaseActor`` declared ``type: "Service"`` too, and by
        import order it took ``CORE_TYPE_MAP["Service"]`` while
        ``WIRE_TYPE_MAP["Service"]`` stayed ``VultronService``.
        """
        assert CORE_TYPE_MAP["Service"] is CoreVultronService
        assert WIRE_TYPE_MAP["Service"] is CoreVultronService

    def test_actor_class_names_are_not_wire_type_map_keys(self) -> None:
        """VM-01-012: the wire ``type`` value is the only key (issue #2982).

        ``as_VultronPerson`` used to register under ``VultronPerson`` too — a
        key no AS2 payload ever carries, which let a caller holding the *core*
        class name resolve a wire class by name coincidence (ARCH-23-002).
        """
        for class_stem in (
            "VultronPerson",
            "VultronOrganization",
            "VultronService",
            "VultronApplication",
            "VultronGroup",
        ):
            assert class_stem not in WIRE_TYPE_MAP

    def test_core_person_to_wire_person_model_validate_round_trip(
        self,
    ) -> None:
        core_actor = make(
            CoreVultronPerson,
            id_="https://example.org/actors/alice",
            name="Alice",
            inbox="https://example.org/actors/alice/inbox",
            outbox="https://example.org/actors/alice/outbox",
            preferred_username="alice",
            endpoints={"sharedInbox": "https://example.org/inbox"},
            embargo_policy=_make_policy("https://example.org/actors/alice"),
        )

        wire_actor = as_VultronPerson.model_validate(
            with_times(as_VultronPerson, core_actor.model_dump(mode="json"))
        )

        assert core_actor.id_ == wire_actor.id_
        assert core_actor.name == wire_actor.name
        assert core_actor.type_ == wire_actor.type_
        assert core_actor.inbox == wire_actor.inbox
        assert core_actor.outbox == wire_actor.outbox
        assert core_actor.preferred_username == wire_actor.preferred_username
        assert core_actor.endpoints == wire_actor.endpoints
        assert core_actor.embargo_policy == wire_actor.embargo_policy


class TestVultronActorAliasesAreCore(unittest.TestCase):
    """After ARCH-25-003 (ADR-0099), as_* names are direct aliases for core classes."""

    def test_person_alias_is_core(self) -> None:
        assert as_VultronPerson is CoreVultronPerson

    def test_organization_alias_is_core(self) -> None:
        assert as_VultronOrganization is CoreVultronOrganization

    def test_service_alias_is_core(self) -> None:
        assert as_VultronService is CoreVultronService

    def test_application_alias_is_core(self) -> None:
        assert as_VultronApplication is CoreVultronApplication

    def test_group_alias_is_core(self) -> None:
        assert as_VultronGroup is CoreVultronGroup

    def test_instances_are_core_actors(self) -> None:
        for wire_cls in (
            as_VultronPerson,
            as_VultronOrganization,
            as_VultronService,
            as_VultronApplication,
            as_VultronGroup,
        ):
            with self.subTest(wire_cls=wire_cls.__name__):
                assert isinstance(make(wire_cls), CoreActor)

    def test_inbox_is_string(self) -> None:
        p = make(
            as_VultronPerson,
            id_="https://example.org/actors/alice",
            inbox="https://example.org/actors/alice/inbox",
        )
        assert isinstance(p.inbox, str)

    def test_embargo_policy_preserved(self) -> None:
        policy = _make_policy()
        p = make(
            as_VultronPerson,
            id_=ACTOR_ID,
            embargo_policy=policy,
        )
        assert p.embargo_policy is not None


if __name__ == "__main__":
    unittest.main()
