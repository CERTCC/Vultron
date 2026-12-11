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

"""Tests for the core CaseReference domain model (step 6 of issue #699)."""

import pytest
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from test.support.objects import make, with_times
from vultron.core.models.base import CoreObject
from vultron.core.models.case_reference import (
    CASE_REFERENCE_REL_NAMESPACE,
    CASE_REFERENCE_REL_VOCABULARY,
    CVE_REFERENCE_TAG_RELS,
    CVE_REFERENCE_TAGS,
    CaseReference,
    CaseReferenceLink,
    CaseReferenceVisibility,
)
from vultron.core.models.registry import CORE_VOCABULARY

_HREF = "https://example.org/advisory"
_PATCH = f"{CASE_REFERENCE_REL_NAMESPACE}patch"
_VENDOR_ADVISORY = f"{CASE_REFERENCE_REL_NAMESPACE}vendor-advisory"


def _ref(**link: object) -> CaseReference:
    return make(
        CaseReference,
        url={"href": _HREF, **link},
        visibility="public_not_disclosing",
    )


def _errors(exc: ValidationError) -> list[tuple[tuple[int | str, ...], str]]:
    """Each refusal's location and error type, so a test pins its cause."""
    return [(error["loc"], error["type"]) for error in exc.errors()]


class TestCaseReferenceIsAnObject:
    """A reference keeps its own id and lifecycle (#6249, CM-34)."""

    def test_inherits_core_object(self) -> None:
        assert issubclass(CaseReference, CoreObject)

    def test_type_literal(self) -> None:
        assert _ref().type_ == "CaseReference"

    @pytest.mark.spec("CM-05-004")
    def test_id_auto_generated_as_urn(self) -> None:
        assert _ref().id_.startswith("urn:uuid:")

    def test_registered_in_core_vocabulary(self) -> None:
        assert CORE_VOCABULARY["CaseReference"] is CaseReference

    def test_name_optional(self) -> None:
        assert _ref().name is None
        named = make(
            CaseReference,
            url={"href": _HREF},
            name="Advisory",
            visibility="public_not_disclosing",
        )
        assert named.name == "Advisory"


class TestUrlIsALink:
    """``url`` holds an ``as:Link`` with href, name, mediaType and rel."""

    @pytest.mark.spec("CM-05-005")
    def test_url_required(self) -> None:
        with pytest.raises(ValidationError) as exc_info:
            make(CaseReference, visibility="public_not_disclosing")
        assert _errors(exc_info.value) == [(("url",), "missing")]

    @pytest.mark.spec("CM-05-005")
    def test_href_required(self) -> None:
        with pytest.raises(ValidationError) as exc_info:
            make(
                CaseReference,
                url={"name": "No target"},
                visibility="public_not_disclosing",
            )
        assert _errors(exc_info.value) == [(("url", "href"), "missing")]

    def test_href_must_be_non_empty(self) -> None:
        with pytest.raises(ValidationError) as exc_info:
            make(
                CaseReference,
                url={"href": ""},
                visibility="public_not_disclosing",
            )
        assert _errors(exc_info.value) == [(("url", "href"), "value_error")]

    def test_bare_string_url_refused(self) -> None:
        with pytest.raises(ValidationError) as exc_info:
            make(CaseReference, url=_HREF, visibility="public_not_disclosing")
        assert _errors(exc_info.value) == [(("url",), "model_type")]

    @pytest.mark.spec("CM-05-004")
    def test_link_holds_its_fields(self) -> None:
        ref = _ref(
            name="Vendor bulletin", media_type="text/html", rel=[_PATCH]
        )
        assert isinstance(ref.url, CaseReferenceLink)
        assert ref.url.type_ == "Link"
        assert ref.url.href == _HREF
        assert ref.url.name == "Vendor bulletin"
        assert ref.url.media_type == "text/html"
        assert ref.url.rel == [_PATCH]

    @pytest.mark.spec("CM-05-004")
    def test_link_has_no_id(self) -> None:
        with pytest.raises(ValidationError) as exc_info:
            CaseReferenceLink.model_validate(
                {"href": _HREF, "id": "urn:test:link:1"}
            )
        assert _errors(exc_info.value) == [(("id",), "extra_forbidden")]

    def test_link_serializes_in_wire_spelling(self) -> None:
        dumped = _ref(media_type="text/html", rel=[_PATCH]).model_dump(
            by_alias=True, mode="json"
        )
        assert dumped["url"] == {
            "type": "Link",
            "href": _HREF,
            "name": None,
            "mediaType": "text/html",
            "rel": [_PATCH],
        }

    def test_link_refuses_other_keys(self) -> None:
        with pytest.raises(ValidationError) as exc_info:
            make(
                CaseReference,
                url={"href": _HREF, "width": 3},
                visibility="public_not_disclosing",
            )
        assert _errors(exc_info.value) == [
            (("url", "width"), "extra_forbidden")
        ]

    def test_round_trip_through_json(self) -> None:
        ref = _ref(name="Advisory", rel=[_PATCH, "related"])
        again = CaseReference.model_validate_json(
            ref.model_dump_json(by_alias=True)
        )
        assert again == ref


class _ParsedModel(BaseModel):
    """Stands in for a model the parse edge built (the wire ``as_Link``)."""

    model_config = ConfigDict(populate_by_name=True)

    type_: str = Field(validation_alias="type", serialization_alias="type")
    href: str
    media_type: str | None = Field(default=None, alias="mediaType")
    width: int | None = None


class TestReadingAParsedModel:
    """A Link the parser already built is read through its given fields."""

    def test_given_fields_are_read(self) -> None:
        parsed = _ParsedModel(type_="Link", href=_HREF, mediaType="text/html")
        link = CaseReferenceLink.model_validate(parsed)
        assert link.href == _HREF
        assert link.media_type == "text/html"

    def test_a_refusal_names_the_wire_field(self) -> None:
        parsed = _ParsedModel(type_="Note", href=_HREF)
        with pytest.raises(ValidationError) as exc_info:
            CaseReferenceLink.model_validate(parsed)
        assert [error["loc"] for error in exc_info.value.errors()] == [
            ("type",)
        ]

    def test_a_field_the_link_does_not_hold_is_refused(self) -> None:
        parsed = _ParsedModel(type_="Link", href=_HREF, width=3)
        with pytest.raises(ValidationError, match=r"given \['width'\]"):
            CaseReferenceLink.model_validate(parsed)

    def test_an_extra_key_on_a_parsed_model_is_refused(self) -> None:
        class _OpenModel(_ParsedModel):
            model_config = ConfigDict(populate_by_name=True, extra="allow")

        parsed = _OpenModel(type_="Link", href=_HREF, foo="bar")  # pyright: ignore[reportCallIssue]
        with pytest.raises(ValidationError, match=r"given \['foo'\]"):
            CaseReferenceLink.model_validate(parsed)


class TestRelVocabulary:
    """CVE reference tags are ``rel`` values written per RFC 8288."""

    @pytest.mark.spec("CM-05-012")
    def test_rel_empty_by_default(self) -> None:
        assert _ref().url.rel == []

    @pytest.mark.spec("CM-05-012")
    def test_every_cve_tag_has_a_rel(self) -> None:
        assert set(CVE_REFERENCE_TAG_RELS) == CVE_REFERENCE_TAGS
        assert (
            set(CVE_REFERENCE_TAG_RELS.values())
            == CASE_REFERENCE_REL_VOCABULARY
        )

    @pytest.mark.spec("CM-05-012")
    def test_unregistered_tags_are_uris_in_the_vultron_namespace(self) -> None:
        for tag, rel in CVE_REFERENCE_TAG_RELS.items():
            if tag == "related":
                continue
            assert rel == f"{CASE_REFERENCE_REL_NAMESPACE}{tag}"

    @pytest.mark.spec("CM-05-012")
    def test_iana_registered_related_stays_a_bare_name(self) -> None:
        assert CVE_REFERENCE_TAG_RELS["related"] == "related"

    @pytest.mark.spec("CM-05-012")
    def test_every_vocabulary_rel_is_accepted(self) -> None:
        # `private`, because an `exploit` tag on a `public_not_disclosing`
        # reference is invalid (CM-34-015).
        for rel in CASE_REFERENCE_REL_VOCABULARY:
            reference = make(
                CaseReference,
                url={"href": _HREF, "rel": [rel]},
                visibility="private",
            )
            assert reference.url.rel == [rel]

    @pytest.mark.spec("CM-05-012")
    def test_several_rels_keep_their_order(self) -> None:
        assert _ref(rel=[_VENDOR_ADVISORY, _PATCH]).url.rel == [
            _VENDOR_ADVISORY,
            _PATCH,
        ]

    @pytest.mark.spec("CM-05-012")
    def test_a_single_rel_string_reads_as_a_list(self) -> None:
        assert _ref(rel=_PATCH).url.rel == [_PATCH]

    @pytest.mark.spec("CM-05-012")
    def test_a_bare_cve_tag_is_refused(self) -> None:
        with pytest.raises(ValidationError, match="Invalid rel"):
            _ref(rel=["patch"])

    @pytest.mark.spec("CM-05-012")
    def test_every_invalid_rel_is_named(self) -> None:
        with pytest.raises(ValidationError) as exc_info:
            _ref(rel=[_PATCH, "bogus-1", "bogus-2"])
        message = str(exc_info.value)
        assert "bogus-1" in message
        assert "bogus-2" in message

    @pytest.mark.spec("CM-05-012")
    def test_empty_rel_string_refused(self) -> None:
        with pytest.raises(ValidationError) as exc_info:
            _ref(rel=[""])
        assert _errors(exc_info.value) == [(("url", "rel", 0), "value_error")]

    @pytest.mark.spec("CM-05-012")
    def test_rel_checked_on_assignment(self) -> None:
        ref = _ref()
        with pytest.raises(ValidationError, match="Invalid rel"):
            ref.url.rel = ["bogus"]


class TestTagsFieldIsGone:
    """The Vultron ``tags`` field is removed with no alias (ADR-0175)."""

    def test_tags_key_refused(self) -> None:
        with pytest.raises(ValidationError) as exc_info:
            CaseReference.model_validate(
                with_times(
                    CaseReference,
                    {
                        "url": {"href": _HREF},
                        "tags": ["patch"],
                        "visibility": "public_not_disclosing",
                    },
                )
            )
        assert _errors(exc_info.value) == [(("tags",), "extra_forbidden")]


class TestVisibility:
    """A reference states its resource's visibility in one field (ADR-0228)."""

    @pytest.mark.spec("CM-05-022")
    @pytest.mark.parametrize("visibility", list(CaseReferenceVisibility))
    def test_visibility_is_kept_as_stated(
        self, visibility: CaseReferenceVisibility
    ) -> None:
        ref = make(CaseReference, url={"href": _HREF}, visibility=visibility)
        dumped = ref.model_dump(by_alias=True, mode="json")
        assert dumped["visibility"] == visibility.value
        assert CaseReference.model_validate(dumped).visibility is visibility

    @pytest.mark.spec("CM-05-022")
    def test_the_three_values_are_spelled_as_the_wire_states_them(
        self,
    ) -> None:
        assert [e.value for e in CaseReferenceVisibility] == [
            "private",
            "public_not_disclosing",
            "public_disclosing",
        ]

    @pytest.mark.spec("CM-05-022")
    @pytest.mark.parametrize(
        ("visibility", "public"),
        [
            (CaseReferenceVisibility.PRIVATE, False),
            (CaseReferenceVisibility.PUBLIC_NOT_DISCLOSING, True),
            (CaseReferenceVisibility.PUBLIC_DISCLOSING, True),
        ],
    )
    def test_only_private_is_not_public(
        self, visibility: CaseReferenceVisibility, public: bool
    ) -> None:
        assert visibility.is_public is public

    @pytest.mark.spec("CM-05-023")
    def test_a_reference_without_visibility_is_refused(self) -> None:
        with pytest.raises(ValidationError) as exc_info:
            make(CaseReference, url={"href": _HREF})
        assert _errors(exc_info.value) == [(("visibility",), "missing")]

    @pytest.mark.spec("CM-05-023")
    @pytest.mark.parametrize("value", ["public", "maybe", True, ""])
    def test_a_value_outside_the_three_is_refused(self, value: object) -> None:
        with pytest.raises(ValidationError) as exc_info:
            make(CaseReference, url={"href": _HREF}, visibility=value)
        assert _errors(exc_info.value) == [(("visibility",), "enum")]

    @pytest.mark.spec("CM-05-022")
    def test_the_old_two_markers_are_refused(self) -> None:
        with pytest.raises(ValidationError) as exc_info:
            CaseReference.model_validate(
                with_times(
                    CaseReference,
                    {
                        "url": {"href": _HREF},
                        "visibility": "private",
                        "public": True,
                        "disclosesVul": False,
                    },
                )
            )
        assert sorted(_errors(exc_info.value)) == [
            (("disclosesVul",), "extra_forbidden"),
            (("public",), "extra_forbidden"),
        ]


class TestWireAlias:
    """as_CaseReference IS CaseReference (ARCH-25-003, ADR-0099)."""

    def test_wire_alias_is_core_class(self) -> None:
        from vultron.wire.as2.vocab.objects.case_reference import (
            as_CaseReference,
        )

        assert as_CaseReference is CaseReference


_PUBLISHER = "https://vendor.example/actors/vendor"
_PUBLIC = [
    CaseReferenceVisibility.PUBLIC_NOT_DISCLOSING,
    CaseReferenceVisibility.PUBLIC_DISCLOSING,
]


def _tagged(
    visibility: CaseReferenceVisibility, *tags: str, **fields: object
) -> CaseReference:
    return make(
        CaseReference,
        url={"href": _HREF, "rel": [CVE_REFERENCE_TAG_RELS[t] for t in tags]},
        visibility=visibility,
        **fields,
    )


class TestAPublicDefenseStatesItsPublisher:
    """A public mitigation or detection states, in ``attributedTo``, the
    actor that published it (CM-05-030, CM-05-031, ADR-0228)."""

    @pytest.mark.spec("CM-05-031")
    @pytest.mark.parametrize("visibility", _PUBLIC, ids=str)
    @pytest.mark.parametrize("tag", ["mitigation", "signature"])
    def test_one_stating_no_publisher_fails_to_construct(
        self, visibility: CaseReferenceVisibility, tag: str
    ) -> None:
        with pytest.raises(ValidationError) as exc_info:
            _tagged(visibility, tag)

        message = str(exc_info.value)
        assert "states no publisher" in message, message
        assert "'attributedTo'" in message, message
        assert f"'{tag}'" in message, message

    @pytest.mark.spec("CM-05-031")
    @pytest.mark.parametrize("visibility", _PUBLIC, ids=str)
    @pytest.mark.parametrize("tag", ["mitigation", "signature"])
    def test_one_stating_its_publisher_constructs(
        self, visibility: CaseReferenceVisibility, tag: str
    ) -> None:
        reference = _tagged(visibility, tag, attributed_to=_PUBLISHER)

        assert reference.attributed_to == _PUBLISHER

    @pytest.mark.spec("CM-05-031")
    @pytest.mark.parametrize("tag", ["mitigation", "signature", "patch"])
    def test_a_private_reference_needs_no_publisher(self, tag: str) -> None:
        """A private resource is not published (CM-05-029)."""
        reference = _tagged(CaseReferenceVisibility.PRIVATE, tag)

        assert reference.attributed_to is None

    @pytest.mark.spec("CM-05-031")
    @pytest.mark.parametrize("visibility", _PUBLIC, ids=str)
    def test_a_public_patch_needs_no_publisher(
        self, visibility: CaseReferenceVisibility
    ) -> None:
        """A fix published counts for every vendor (CEH-13-002), so its
        reference credits no publisher."""
        assert _tagged(visibility, "patch").attributed_to is None

    @pytest.mark.spec("CM-05-031")
    def test_dropping_the_publisher_by_assignment_is_refused(self) -> None:
        """Assignment re-validates (CM-27-001)."""
        reference = _tagged(
            CaseReferenceVisibility.PUBLIC_NOT_DISCLOSING,
            "mitigation",
            attributed_to=_PUBLISHER,
        )

        with pytest.raises(ValidationError, match="states no publisher"):
            reference.attributed_to = None

    @pytest.mark.spec("CM-05-031")
    def test_a_reference_breaking_both_rules_names_both(self) -> None:
        """Every violation is reported at once (EH-07-001)."""
        with pytest.raises(ValidationError) as exc_info:
            _tagged(
                CaseReferenceVisibility.PUBLIC_NOT_DISCLOSING,
                "exploit",
                "signature",
            )

        message = str(exc_info.value)
        assert "no single claim" in message, message
        assert "states no publisher" in message, message

    @pytest.mark.spec("CM-05-031")
    def test_the_wire_alias_carries_the_publisher(self) -> None:
        """A received reference states it as ``attributedTo``."""
        reference = CaseReference.model_validate(
            with_times(
                CaseReference,
                {
                    "type": "CaseReference",
                    "url": {
                        "href": _HREF,
                        "rel": [CVE_REFERENCE_TAG_RELS["mitigation"]],
                    },
                    "visibility": "public_disclosing",
                    "attributedTo": _PUBLISHER,
                },
            )
        )

        assert reference.attributed_to == _PUBLISHER
        dumped = reference.model_dump(by_alias=True, exclude_none=True)
        assert dumped["attributedTo"] == _PUBLISHER
