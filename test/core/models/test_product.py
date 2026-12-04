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
"""A product is a CSAF full product name on its vendor's record (CM-36)."""

from collections.abc import Callable

import pytest
from pydantic import BaseModel, ValidationError

from test.support.objects import make
from test.support.products import (
    OTHER_PRODUCT_ID,
    PRODUCT_ID,
    combined_product,
    helpers,
    product,
    vendor_record,
)
from vultron.core.models.case_participant import (
    CaseParticipant,
    CoordinatorParticipant,
)
from vultron.core.models.case_proposal import ProposedProduct
from vultron.core.models.csaf import BranchesTItem, FullProductNameT
from vultron.core.models.preview_object import loose_form
from vultron.core.models.product import Product, holds_reported_range
from vultron.core.models.report_claims import ClaimedProduct
from vultron.core.models.reported_version_range import (
    RewrittenVersionRange,
    UnparsedVersionRange,
    reported_version_range,
)

_VENDOR = "https://vendor.example/actor"


@pytest.mark.spec("CM-36-001")
def test_a_vendor_record_holds_its_products_through_its_wire_form() -> None:
    record = vendor_record(_VENDOR, [product()])

    restored = CaseParticipant.model_validate(
        record.model_dump(mode="json", by_alias=True)
    )

    assert restored.products == record.products
    assert [p.id_ for p in restored.products] == [PRODUCT_ID]


@pytest.mark.spec("CM-36-001")
def test_a_record_holds_no_products_by_default() -> None:
    assert vendor_record(_VENDOR).products == []


@pytest.mark.spec("CM-36-002")
def test_a_record_without_the_vendor_role_refuses_a_product() -> None:
    with pytest.raises(ValidationError, match="CM-36-002"):
        make(
            CoordinatorParticipant,
            attributed_to=_VENDOR,
            context="https://example.org/cases/c1",
            products=[product()],
        )


def test_a_record_refuses_one_product_id_twice() -> None:
    with pytest.raises(ValidationError, match="twice"):
        vendor_record(_VENDOR, [product(), product(name="Widget")])


@pytest.mark.spec("CM-36-003")
def test_a_product_is_a_csaf_full_product_name_in_the_generated_models() -> (
    None
):
    held = product()
    content = held.model_dump(mode="json", exclude_none=True)

    full_name = FullProductNameT.model_validate(
        {
            "name": content["name"],
            "product_id": "CSAFPID-0001",
            "product_identification_helper": content[
                "product_identification_helper"
            ],
        }
    )
    branches = [BranchesTItem.model_validate(b) for b in content["branches"]]

    assert full_name.name == "Widget 2.1"
    assert [b.name for b in branches] == ["Widget", "2.1"]


@pytest.mark.spec("CM-36-003")
def test_a_product_has_no_field_of_its_own_beside_csafs() -> None:
    own = set(Product.model_fields) - set(
        Product.__mro__[1].model_fields  # CoreObject's AS2 fields
    )

    assert own == {
        "branches",
        "product_identification_helper",
        "beginning_product_reference",
        "subpaths",
    }


@pytest.mark.spec("CM-36-003")
@pytest.mark.parametrize(
    "branch",
    [
        {"category": "vendor", "name": "Vendor Inc."},
        {
            "category": "product_name",
            "name": "Widget",
            "branches": [{"category": "product_version", "name": "2.1"}],
        },
    ],
    ids=["vendor-branch", "branch-tree"],
)
def test_a_branch_path_refuses_a_vendor_branch_and_a_tree(
    branch: dict[str, list[dict] | str] | dict[str, str],
) -> None:
    with pytest.raises(ValidationError, match="branch path"):
        product(branches=[branch])


def test_a_product_needs_its_name() -> None:
    with pytest.raises(ValidationError):
        make(Product, id_=PRODUCT_ID)


@pytest.mark.spec("CM-36-004")
def test_a_combined_product_names_its_parts_in_order() -> None:
    combined = combined_product()

    assert combined.is_combined
    assert combined.part_ids() == [PRODUCT_ID, OTHER_PRODUCT_ID]


@pytest.mark.spec("CM-36-004")
def test_a_combined_product_needs_a_step_after_its_beginning() -> None:
    with pytest.raises(ValidationError, match="subpath"):
        make(
            Product,
            name="Widget alone",
            beginning_product_reference=PRODUCT_ID,
        )


@pytest.mark.spec("CM-36-004")
@pytest.mark.parametrize("names_itself", ["beginning", "step"])
def test_a_combined_product_never_names_itself(names_itself: str) -> None:
    own_id = "https://vendor.example/products/widget-on-os"
    with pytest.raises(ValidationError, match="never itself"):
        combined_product(
            beginning=own_id if names_itself == "beginning" else PRODUCT_ID,
            next_product=own_id
            if names_itself == "step"
            else OTHER_PRODUCT_ID,
            product_id=own_id,
        )


def test_a_combined_product_has_no_branch_path() -> None:
    with pytest.raises(ValidationError, match="branch path"):
        combined_product().model_validate(
            {
                **combined_product().model_dump(),
                "branches": [{"category": "product_name", "name": "W"}],
            }
        )


@pytest.mark.spec("MV-12-001", "MV-12-006")
def test_a_preview_reads_a_marker_inside_a_products_csaf_content() -> None:
    """A marker in a branch or a helper list is read as withheld, and the
    CSAF fields keep CSAF's spelling in the preview (ADR-0225)."""
    record = vendor_record(
        _VENDOR,
        [product(product_identification_helper=helpers(model_numbers=["M1"]))],
    )
    shown = record.model_dump(mode="json", by_alias=True, exclude_none=True)
    first = shown["products"][0]
    first["branches"][0]["name"] = {"type": "Redacted"}
    first["productIdentificationHelper"]["model_numbers"] = [
        {"type": "Redacted"}
    ]
    del first["published"]

    preview = loose_form(CaseParticipant).model_validate(shown)
    out = preview.model_dump(mode="json", by_alias=True, exclude_none=True)

    product_out = out["products"][0]
    assert product_out["branches"][0] == {
        "category": "product_name",
        "name": {"type": "Redacted"},
    }
    assert product_out["productIdentificationHelper"] == {
        "model_numbers": [{"type": "Redacted"}]
    }


# ---------------------------------------------------------------------------
# Identifiers: a valid PURL and a canonical VERS (CM-36-008)
# ---------------------------------------------------------------------------

_INVALID_PURL = "pkg:maven/@1.3.4"
_UNSORTED_VERS = "vers:npm/<2.0.0|>=1.0.0"


def _proposed(**fields: object) -> ProposedProduct:
    return ProposedProduct.model_validate(
        {"product_key": "W", "name": "Widget", **fields}
    )


def _claimed(**fields: object) -> ClaimedProduct:
    return ClaimedProduct.model_validate(
        {"product_id": "W", "vendor": "Vendor", "name": "Widget", **fields}
    )


_HOLDERS = pytest.mark.parametrize(
    "build",
    [product, _proposed, _claimed],
    ids=["product", "proposed-product", "claimed-product"],
)


@pytest.mark.spec("CM-36-008")
@_HOLDERS
def test_a_product_refuses_an_invalid_purl_naming_the_field(
    build: Callable[..., BaseModel],
) -> None:
    """Every model that holds a product's content shares one definition of
    a valid PURL (CSAF 2.1 test 6.1.13)."""
    with pytest.raises(ValidationError) as raised:
        build(
            product_identification_helper={
                "purls": ["pkg:pypi/widget@2.1", _INVALID_PURL]
            }
        )

    [error] = raised.value.errors()
    assert error["loc"] == ("product_identification_helper",)
    assert "purls[1]" in error["msg"]
    assert "6.1.13" in error["msg"]


@pytest.mark.spec("CM-36-008")
@_HOLDERS
@pytest.mark.parametrize(
    "vers",
    # nuget's unreadable version raises an error that is not a ValueError.
    [_UNSORTED_VERS, "vers:nuget/abc"],
    ids=["unsorted", "unreadable-nuget-version"],
)
def test_a_product_refuses_a_non_canonical_vers_naming_the_field(
    build: Callable[..., BaseModel], vers: str
) -> None:
    """Every model that holds a product's content shares one definition of
    a canonical VERS (CSAF 2.1 test 6.1.50)."""
    with pytest.raises(ValidationError) as raised:
        build(
            branches=[
                {"category": "product_name", "name": "Widget"},
                {"category": "product_version_range", "name": vers},
            ]
        )

    [error] = raised.value.errors()
    assert error["loc"][:2] == ("branches", 1)
    assert "6.1.50" in error["msg"]


@pytest.mark.spec("CM-36-008")
@pytest.mark.parametrize(
    ("category", "name"),
    [
        ("product_version_range", "vers:npm/>=1.0.0|<2.0.0"),
        ("product_version_range", "vers:all/*"),
        # A vls is no VERS; the projection's branch name tests check it.
        ("product_version_range", ">=1.0|<2.0"),
        # Only a version range step names a VERS.
        ("product_name", _UNSORTED_VERS),
    ],
)
def test_a_product_holds_a_canonical_vers_a_vls_and_other_names(
    category: str, name: str
) -> None:
    held = product(branches=[{"category": category, "name": name}])

    assert [b.name for b in held.branches] == [name]


@pytest.mark.spec("CM-36-008")
def test_a_product_holds_valid_purls_as_written() -> None:
    purls = ["pkg:pypi/widget@2.1", "pkg:pypi/widget@2.1?arch=x86_64"]

    held = product(product_identification_helper=helpers(purls=purls))

    helper = held.product_identification_helper
    assert helper is not None
    assert [str(p.root) for p in helper.purls or []] == purls


# ---------------------------------------------------------------------------
# A reporter's version range that was not canonical (CSAF-02-015, -016)
# ---------------------------------------------------------------------------

_REWRITTEN = RewrittenVersionRange(
    name="vers:npm/>=1.0.0|<2.0.0", as_written="vers:npm/<2.0.0|>=1.0.0"
)
_UNPARSED = UnparsedVersionRange(name="vers:npm/>=1.0.0|<=1.0.0")


@pytest.mark.spec("CSAF-02-015", "CSAF-02-016")
@_HOLDERS
def test_every_product_model_holds_a_reported_range_through_its_wire_form(
    build: Callable[..., Product | ProposedProduct | ClaimedProduct],
) -> None:
    """The ``parsed`` mark tells a reported range from a CSAF branch, so
    each kind comes back as itself."""
    held = build(
        branches=[
            {"category": "product_name", "name": "Widget"},
            _REWRITTEN,
            _UNPARSED,
        ]
    )

    again = type(held).model_validate(held.model_dump(mode="json"))

    branches = again.branches
    assert isinstance(branches[0], BranchesTItem)
    assert branches[1:] == [_REWRITTEN, _UNPARSED]
    assert holds_reported_range(branches)
    assert not holds_reported_range(branches[:1])


@pytest.mark.spec("CSAF-02-015")
def test_a_rewritten_range_keeps_what_the_reporter_wrote() -> None:
    assert reported_version_range("vers:npm/<2.0.0|>=1.0.0") == _REWRITTEN
    assert reported_version_range("VERS:npm/=2.0.0") == RewrittenVersionRange(
        name="vers:npm/2.0.0", as_written="VERS:npm/=2.0.0"
    )


@pytest.mark.spec("CSAF-02-015")
@pytest.mark.parametrize(
    ("name", "as_written"),
    [
        # Not the canonical form of what was written.
        ("vers:npm/>=1.0.0|<3.0.0", "vers:npm/<2.0.0|>=1.0.0"),
        # What was written is already canonical: no rewrite to record.
        ("vers:npm/>=1.0.0|<2.0.0", "vers:npm/>=1.0.0|<2.0.0"),
        # What was written cannot be read.
        ("vers:npm/>=1.0.0", "vers:npm/>=one"),
    ],
    ids=["not-its-canonical-form", "nothing-rewritten", "unreadable"],
)
def test_a_rewritten_range_is_the_canonical_form_of_what_was_written(
    name: str, as_written: str
) -> None:
    with pytest.raises(ValidationError, match="rewritten version range"):
        RewrittenVersionRange(name=name, as_written=as_written)


@pytest.mark.spec("CSAF-02-016")
def test_an_unreadable_range_is_kept_unparsed() -> None:
    assert reported_version_range("vers:npm/>=one") == UnparsedVersionRange(
        name="vers:npm/>=one"
    )


@pytest.mark.spec("CSAF-02-016")
@pytest.mark.parametrize(
    "name",
    ["vers:npm/>=1.0.0|<2.0.0", ">=1.0|<2.0", "   "],
    ids=["canonical-vers", "vls", "blank"],
)
def test_an_unparsed_range_is_a_vers_not_in_canonical_form(name: str) -> None:
    with pytest.raises(ValidationError):
        UnparsedVersionRange(name=name)


def test_a_canonical_range_has_no_reported_form() -> None:
    with pytest.raises(ValueError, match="rewritten version range"):
        reported_version_range("vers:npm/>=1.0.0|<2.0.0")
