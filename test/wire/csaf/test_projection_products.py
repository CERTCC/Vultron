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
"""A CSAF projection renders the vendors' products and product statuses.

A vendor's record holds its products and every author's statuses of them
(ADR-0220); the profile chooses whose statuses a projection shows, and the
renderer gives each product one status per vulnerability and every other
shown statement a note (CSAF-06-014 to CSAF-06-016).  The category is the
most specific profile the document meets (CSAF-06-004).
"""

import json
from collections.abc import Mapping
from datetime import timedelta
from typing import Any, Protocol, cast

import pytest

from test.support.case_projection import (
    COMMITTED_AT,
    COORDINATOR,
    JOINED_ONLY_VALUES,
    PROJECTOR,
    REPORTER,
    STATED_AT,
    VENDOR,
    contradicting_product_ids,
    product,
    product_case,
    product_status,
    projected_ledger,
    schema_errors,
    undefined_product_ids,
    vul_item,
)
from test.support.objects import make
from vultron.core.models.case.vulnerability_case import VulnerabilityCase
from vultron.core.models.case_projection import (
    Acknowledgment,
    ProjectingActor,
    ProjectionCut,
    ProjectionInputs,
    PublicationStatus,
)
from vultron.core.models.case_projection_profile import (
    JOINED_PROFILE,
    PUBLIC_PROFILE,
    ProjectionProfile,
)
from vultron.core.models.preview_object import PreviewObject
from vultron.core.models.product import Product
from vultron.core.models.product_status import ProductStatus
from vultron.core.models.redacted import Redacted
from vultron.core.models.reported_version_range import (
    RewrittenVersionRange,
    UnparsedVersionRange,
)
from vultron.enums.roles import CVDRole
from vultron.errors import VultronValidationError
from vultron.wire.csaf.projection import (
    csaf_category,
    render_csaf,
)

_PROFILES = [PUBLIC_PROFILE, JOINED_PROFILE]
_P = "https://vendor.example.org/products/"
W12, W13, GADGET, COMBO = (f"{_P}w12", f"{_P}w13", f"{_P}gadget", f"{_P}combo")
#: A credit, so the Vulnerability Report profile's acknowledgment rule holds.
_CREDITED = (Acknowledgment(names=("Pat Finder",)),)


def _widgets() -> list[Product]:
    return [
        product(
            W12,
            "Widget 1.2",
            ("product_name", "Widget"),
            ("product_version", "1.2"),
        ),
        product(
            W13,
            "Widget 1.3",
            ("product_name", "Widget"),
            ("product_version", "1.3"),
        ),
        product(GADGET, "Gadget"),
    ]


def _inputs(**fields: Any) -> ProjectionInputs:
    defaults: dict[str, Any] = {
        "status": PublicationStatus.FINAL,
        "projecting_actor": PROJECTOR,
        "position_committed_at": COMMITTED_AT,
        "caller_acknowledgments": _CREDITED,
    }
    return ProjectionInputs(**{**defaults, **fields})


def _cut(
    case: VulnerabilityCase,
    profile: ProjectionProfile,
    projector: str = COORDINATOR,
) -> ProjectionCut:
    return ProjectionCut.of(
        case, projected_ledger(), profile, projector=projector
    )


def _render(
    case: VulnerabilityCase,
    profile: ProjectionProfile = JOINED_PROFILE,
    inputs: ProjectionInputs | None = None,
) -> dict[str, Any]:
    inputs = inputs or _inputs()
    cut = _cut(case, profile, inputs.projecting_actor.id_)
    rendered: dict[str, Any] = render_csaf(
        cut, inputs, category=csaf_category(cut.preview, inputs)
    )
    return rendered


def _case(*statuses: ProductStatus, **fields: Any) -> VulnerabilityCase:
    return product_case(_widgets(), list(statuses), **fields)


def _vulnerability(rendered: dict[str, Any]) -> dict[str, Any]:
    (vulnerability,) = rendered["vulnerabilities"]
    assert isinstance(vulnerability, dict)
    return vulnerability


def _token(rendered: dict[str, Any], name: str) -> str:
    """The product id the document gives the product named *name*."""

    def walk(branches: list[dict[str, Any]]) -> list[str]:
        found: list[str] = []
        for branch in branches:
            if branch.get("product", {}).get("name") == name:
                found.append(branch["product"]["product_id"])
            found.extend(walk(branch.get("branches", [])))
        return found

    tree = rendered["product_tree"]
    tokens = walk(tree.get("branches", [])) + [
        path["full_product_name"]["product_id"]
        for path in tree.get("product_paths", [])
        if path["full_product_name"]["name"] == name
    ]
    (token,) = tokens
    return token


def _statement_notes(vulnerability: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        n for n in vulnerability.get("notes", []) if n["category"] == "other"
    ]


# --- AC-1: whose statements each profile shows ------------------------------


@pytest.mark.spec("CSAF-06-014")
def test_the_public_projection_shows_only_the_vendors_and_projectors_statuses() -> (
    None
):
    case = _case(
        product_status(VENDOR, W12, "known_affected"),
        product_status(COORDINATOR, GADGET, "under_investigation"),
        product_status(REPORTER, W13, "known_not_affected"),
    )

    rendered = _render(case, PUBLIC_PROFILE)
    status = _vulnerability(rendered)["product_status"]
    text = json.dumps(rendered)

    assert status == {
        "known_affected": [_token(rendered, "Widget 1.2")],
        "under_investigation": [_token(rendered, "Gadget")],
    }
    assert REPORTER not in text
    assert JOINED_ONLY_VALUES["reporter_name"] not in text
    assert _statement_notes(_vulnerability(rendered)) == []


@pytest.mark.spec("CSAF-06-014")
def test_the_joined_projection_shows_every_authors_statuses() -> None:
    case = _case(
        product_status(VENDOR, W12, "known_affected"),
        product_status(REPORTER, W13, "known_not_affected"),
    )

    vulnerability = _vulnerability(_render(case, JOINED_PROFILE))

    assert "known_not_affected" in vulnerability["product_status"]


def test_a_public_projection_with_no_products_names_no_vendor() -> None:
    rendered = _render(product_case([], []), PUBLIC_PROFILE)

    assert "product_tree" not in rendered
    assert VENDOR not in json.dumps(rendered)


# --- AC-2: the product tree -------------------------------------------------


@pytest.mark.spec("CSAF-06-015")
@pytest.mark.parametrize("profile", _PROFILES, ids=lambda p: p.name)
def test_each_vendor_record_is_one_vendor_branch_with_its_product_paths(
    profile: ProjectionProfile,
) -> None:
    rendered = _render(_case(), profile)

    (vendor,) = rendered["product_tree"]["branches"]
    widget, gadget = vendor["branches"]
    assert (vendor["category"], vendor["name"]) == ("vendor", "Example Vendor")
    assert (widget["category"], widget["name"]) == ("product_name", "Widget")
    assert [
        (b["category"], b["name"], b["product"]["name"])
        for b in widget["branches"]
    ] == [
        ("product_version", "1.2", "Widget 1.2"),
        ("product_version", "1.3", "Widget 1.3"),
    ]
    assert (gadget["category"], gadget["name"]) == ("product_name", "Gadget")
    assert gadget["product"]["product_id"].startswith("CSAFPID-")


@pytest.mark.spec("CSAF-06-015")
def test_a_combined_product_is_a_product_path_of_its_parts_tokens() -> None:
    combo = product(
        COMBO,
        "Widget 1.2 on Gadget",
        beginning_product_reference=W12,
        subpaths=[
            {"category": "installed_on", "next_product_reference": GADGET}
        ],
    )
    case = product_case([*_widgets(), combo], [])

    rendered = _render(case)

    (path,) = rendered["product_tree"]["product_paths"]
    assert path == {
        "beginning_product_reference": _token(rendered, "Widget 1.2"),
        "full_product_name": {
            "name": "Widget 1.2 on Gadget",
            "product_id": _token(rendered, "Widget 1.2 on Gadget"),
        },
        "subpaths": [
            {
                "category": "installed_on",
                "next_product_reference": _token(rendered, "Gadget"),
            }
        ],
    }
    assert undefined_product_ids(rendered) == []


def test_a_combination_of_a_combination_waits_for_its_part() -> None:
    combo = product(
        COMBO,
        "Widget 1.2 on Gadget",
        beginning_product_reference=W12,
        subpaths=[
            {"category": "installed_on", "next_product_reference": GADGET}
        ],
    )
    outer = product(
        f"{_P}outer",
        "Widget 1.3 with the combination",
        beginning_product_reference=W13,
        subpaths=[
            {
                "category": "default_component_of",
                "next_product_reference": COMBO,
            }
        ],
    )
    # The outer combination comes first, before the part it names.
    case = product_case([*_widgets(), outer, combo], [])

    rendered = _render(case)

    names = [
        p["full_product_name"]["name"]
        for p in rendered["product_tree"]["product_paths"]
    ]
    assert names == ["Widget 1.2 on Gadget", "Widget 1.3 with the combination"]
    assert undefined_product_ids(rendered) == []


def test_a_product_identification_helper_renders_on_its_full_product_name() -> (
    None
):
    widget = product(
        W12,
        "Widget 1.2",
        ("product_name", "Widget"),
        product_identification_helper={
            "cpe": "cpe:2.3:a:example:widget:1.2:*:*:*:*:*:*:*"
        },
    )
    rendered = _render(product_case([widget], []))

    (vendor,) = rendered["product_tree"]["branches"]
    (branch,) = vendor["branches"]
    assert branch["product"]["product_identification_helper"] == {
        "cpe": "cpe:2.3:a:example:widget:1.2:*:*:*:*:*:*:*"
    }


def test_a_helper_field_a_mandatory_test_refuses_is_left_out() -> None:
    widget = product(
        W12,
        "Widget 1.2",
        ("product_name", "Widget"),
        product_identification_helper={
            "cpe": "cpe:2.3:a:example:widget:1.2:*:*:*:*:*:*:*",
            "model_numbers": ["W*1*"],
            "purls": [
                "pkg:maven/com.example/logging@1.2",
                "pkg:maven/com.example/audit@1.2",
            ],
        },
    )
    rendered = _render(product_case([widget], []))

    (vendor,) = rendered["product_tree"]["branches"]
    (branch,) = vendor["branches"]
    assert branch["product"]["product_identification_helper"] == {
        "cpe": "cpe:2.3:a:example:widget:1.2:*:*:*:*:*:*:*"
    }


def test_a_helper_every_field_of_which_is_refused_is_left_out() -> None:
    widget = product(
        W12,
        "Widget 1.2",
        ("product_name", "Widget"),
        product_identification_helper={"skus": ["W*1*"]},
    )
    rendered = _render(product_case([widget], []))

    (vendor,) = rendered["product_tree"]["branches"]
    (branch,) = vendor["branches"]
    assert "product_identification_helper" not in branch["product"]
    assert branch["product"]["name"] == "Widget 1.2"


# --- AC-3: one status per product per vulnerability -------------------------


@pytest.mark.spec("CSAF-06-016")
def test_the_vendors_own_statement_is_the_products_status() -> None:
    case = _case(
        product_status(
            REPORTER,
            W12,
            "known_not_affected",
            published=STATED_AT + timedelta(days=2),
        ),
        product_status(COORDINATOR, W12, "under_investigation"),
        product_status(VENDOR, W12, "known_affected"),
    )

    rendered = _render(case)
    vulnerability = _vulnerability(rendered)

    assert vulnerability["product_status"] == {
        "known_affected": [_token(rendered, "Widget 1.2")]
    }
    texts = [note["text"] for note in _statement_notes(vulnerability)]
    assert texts == [
        f"{JOINED_ONLY_VALUES['reporter_name']} states for Widget 1.2:"
        " product status known_not_affected.",
        "Example Coordinator states for Widget 1.2: product status"
        " under_investigation.",
    ]


@pytest.mark.spec("CSAF-06-016")
def test_without_the_vendors_statement_the_projectors_is_the_status() -> None:
    case = _case(
        product_status(
            REPORTER,
            W12,
            "known_not_affected",
            published=STATED_AT + timedelta(days=2),
        ),
        product_status(COORDINATOR, W12, "under_investigation"),
    )

    vulnerability = _vulnerability(_render(case))

    assert list(vulnerability["product_status"]) == ["under_investigation"]
    (note,) = _statement_notes(vulnerability)
    assert note["title"] == (
        f"Product status stated by {JOINED_ONLY_VALUES['reporter_name']}"
    )


@pytest.mark.spec("CSAF-06-016")
def test_else_the_most_recent_shown_statement_is_the_status() -> None:
    projector = ProjectingActor(
        id_="https://other.example.org/actors/other", name="Other"
    )
    case = _case(
        product_status(
            REPORTER,
            W12,
            "known_not_affected",
            published=STATED_AT + timedelta(days=2),
        ),
        product_status(COORDINATOR, W12, "under_investigation"),
    )

    vulnerability = _vulnerability(
        _render(case, inputs=_inputs(projecting_actor=projector))
    )

    assert list(vulnerability["product_status"]) == ["known_not_affected"]


@pytest.mark.spec("CSAF-06-016")
def test_an_authors_later_status_supersedes_its_earlier_one() -> None:
    case = _case(
        product_status(VENDOR, W12, "under_investigation"),
        product_status(
            VENDOR,
            W12,
            "known_affected",
            published=STATED_AT + timedelta(days=1),
        ),
    )

    vulnerability = _vulnerability(_render(case))

    assert list(vulnerability["product_status"]) == ["known_affected"]
    assert _statement_notes(vulnerability) == []


def test_a_status_about_another_vul_item_is_not_on_this_one() -> None:
    other_item = "https://coordinator.example.org/items/other"
    case = _case(
        product_status(
            VENDOR, W12, "known_affected", vulnerability_item=other_item
        ),
    )

    vulnerability = _vulnerability(_render(case))

    assert "product_status" not in vulnerability


# --- AC-4: the chosen statement renders as held ------------------------------


@pytest.mark.spec("CSAF-06-018")
def test_lists_remediations_and_flags_render_as_held_with_the_products_token() -> (
    None
):
    case = _case(
        product_status(
            VENDOR,
            W12,
            "known_affected",
            remediations=[
                {
                    "category": "vendor_fix",
                    "details": "Update to 1.3",
                    "url": "https://vendor.example.org/fix",
                }
            ],
        ),
        product_status(
            VENDOR,
            GADGET,
            "known_not_affected",
            flags=[{"label": "component_not_present"}],
        ),
    )

    rendered = _render(case)
    vulnerability = _vulnerability(rendered)
    w12, gadget = _token(rendered, "Widget 1.2"), _token(rendered, "Gadget")

    assert vulnerability["product_status"] == {
        "known_affected": [w12],
        "known_not_affected": [gadget],
    }
    assert vulnerability["remediations"] == [
        {
            "category": "vendor_fix",
            "details": "Update to 1.3",
            "product_ids": [w12],
            "url": "https://vendor.example.org/fix",
        }
    ]
    assert vulnerability["flags"] == [
        {"label": "component_not_present", "product_ids": [gadget]}
    ]


def test_a_statement_note_names_its_remediations_and_flags() -> None:
    case = _case(
        product_status(VENDOR, W12, "known_affected"),
        product_status(
            REPORTER,
            W12,
            remediations=[
                {"category": "workaround", "details": "Disable the parser"}
            ],
            flags=[{"label": "vulnerable_code_not_in_execute_path"}],
        ),
    )

    (note,) = _statement_notes(_vulnerability(_render(case)))

    assert note["text"].endswith(
        "states for Widget 1.2: remediation workaround: Disable the parser;"
        " flag vulnerable_code_not_in_execute_path."
    )


# --- AC-6: schema-valid, and no product in two status groups ---------------


def _disagreeing() -> VulnerabilityCase:
    """Every author states another group for each product."""
    return _case(
        product_status(VENDOR, W12, "known_affected"),
        product_status(REPORTER, W12, "known_not_affected"),
        product_status(COORDINATOR, W12, "fixed"),
        product_status(COORDINATOR, W13, "known_affected"),
        product_status(VENDOR, W13, "first_fixed"),
        product_status(REPORTER, GADGET, "under_investigation"),
        product_status(COORDINATOR, GADGET, "unknown"),
    )


@pytest.mark.spec("CSAF-06-016")
@pytest.mark.parametrize("profile", _PROFILES, ids=lambda p: p.name)
def test_disagreeing_statements_pass_the_schema_and_test_6_1_6(
    profile: ProjectionProfile,
) -> None:
    rendered = _render(_disagreeing(), profile)

    assert schema_errors(rendered) == []
    assert contradicting_product_ids(rendered) == []
    assert undefined_product_ids(rendered) == []


def test_the_6_1_6_check_is_not_vacuous() -> None:
    rendered = _render(_disagreeing())
    status = _vulnerability(rendered)["product_status"]
    status["known_not_affected"] = list(status["known_affected"])

    assert contradicting_product_ids(rendered) == status["known_affected"]


# --- AC-5: the category the preview meets ------------------------------------


def _advisory_case() -> VulnerabilityCase:
    """A case whose projection meets the Security Advisory profile."""
    return _case(
        product_status(VENDOR, W12, "known_affected"),
        product_status(VENDOR, W13, "fixed"),
    )


@pytest.mark.spec("CSAF-06-004")
@pytest.mark.parametrize("profile", _PROFILES, ids=lambda p: p.name)
def test_a_projection_that_meets_the_security_advisory_profile_is_one(
    profile: ProjectionProfile,
) -> None:
    rendered = _render(_advisory_case(), profile)

    assert rendered["document"]["category"] == "csaf_security_advisory"
    assert schema_errors(rendered) == []


@pytest.mark.spec("CSAF-06-004")
def test_a_fixed_product_with_no_affected_version_is_no_advisory() -> None:
    case = _case(
        product_status(VENDOR, W12, "known_affected"),
        product_status(VENDOR, GADGET, "fixed"),
    )

    rendered = _render(case)

    assert rendered["document"]["category"] == "csaf_vulnerability_report"


@pytest.mark.spec("CSAF-06-004")
def test_without_known_affected_the_projection_is_csaf_base() -> None:
    case = _case(product_status(VENDOR, W12, "under_investigation"))

    rendered = _render(case)

    assert rendered["document"]["category"] == "csaf_base"
    assert schema_errors(rendered) == []


@pytest.mark.spec("CSAF-06-004")
def test_a_vul_item_with_no_identifier_gives_csaf_base() -> None:
    case = product_case(
        _widgets(), [product_status(VENDOR, W12, "known_affected")]
    )
    case.vulnerability_items = [vul_item(ids=[])]

    assert _render(case)["document"]["category"] == "csaf_base"


@pytest.mark.spec("CSAF-06-004")
def test_a_report_without_its_summary_note_is_no_vulnerability_report() -> (
    None
):
    case = _case(
        product_status(VENDOR, W12, "known_affected"),
        product_status(VENDOR, GADGET, "fixed"),
    )
    case.vulnerability_items = [vul_item(vul_notes=[])]

    assert _render(case)["document"]["category"] == "csaf_base"


@pytest.mark.spec("CSAF-06-017")
@pytest.mark.parametrize(
    ("caller", "default", "category"),
    [
        (None, (), "csaf_base"),
        ((), (), "csaf_vulnerability_report"),
        (None, _CREDITED, "csaf_vulnerability_report"),
        (_CREDITED, (), "csaf_vulnerability_report"),
    ],
    ids=[
        "no-credit-unstated",
        "caller-credits-no-one",
        "default-credit",
        "caller-credit",
    ],
)
def test_a_vulnerability_report_has_no_unstated_absence_of_credit(
    caller: tuple[Acknowledgment, ...] | None,
    default: tuple[Acknowledgment, ...],
    category: str,
) -> None:
    """A Vulnerability Report with no acknowledgments says the discoverer
    wants no credit, so only the caller may leave them out (ADR-0218)."""
    case = _case(
        product_status(VENDOR, W12, "known_affected"),
        product_status(VENDOR, GADGET, "fixed"),
    )
    inputs = _inputs(
        caller_acknowledgments=caller, default_acknowledgments=default
    )

    assert _render(case, inputs=inputs)["document"]["category"] == category


@pytest.mark.spec("CSAF-06-004")
def test_a_category_the_projection_does_not_meet_is_refused() -> None:
    case = _case(product_status(VENDOR, W12, "under_investigation"))
    inputs = _inputs()

    with pytest.raises(VultronValidationError, match="known_affected"):
        render_csaf(
            _cut(case, JOINED_PROFILE),
            inputs,
            category="csaf_security_advisory",
        )


def test_a_less_specific_category_than_the_selection_is_rendered() -> None:
    rendered: dict[str, Any] = render_csaf(
        _cut(_advisory_case(), JOINED_PROFILE), _inputs(), category="csaf_base"
    )

    assert rendered["document"]["category"] == "csaf_base"
    assert schema_errors(rendered) == []


def test_a_projector_that_is_the_vendor_shows_its_own_statements() -> None:
    vendor = ProjectingActor(
        id_=VENDOR, name="Example Vendor", roles=(CVDRole.VENDOR,)
    )
    case = _case(product_status(VENDOR, W12, "known_affected"))

    rendered = _render(case, PUBLIC_PROFILE, _inputs(projecting_actor=vendor))

    assert _vulnerability(rendered)["product_status"] == {
        "known_affected": [_token(rendered, "Widget 1.2")]
    }


# --- AC-6a: the bumped profile versions -------------------------------------


@pytest.mark.spec("CSAF-06-005")
@pytest.mark.parametrize(
    ("profile", "before"),
    [(PUBLIC_PROFILE, "public-v1"), (JOINED_PROFILE, "joined-v2")],
    ids=["public", "joined"],
)
def test_the_bumped_profile_name_changes_the_tracking_id(
    profile: ProjectionProfile, before: str
) -> None:
    """Rendering products changed what both profiles' projections hold, so
    each profile's version moved, and with it the document's identity
    (ADR-0219)."""
    previous = ProjectionProfile(
        name=before,
        distribution=profile.distribution,
        fields=profile.fields,
        ledger_acts=profile.ledger_acts,
        statement_authors=profile.statement_authors,
    )
    case = _advisory_case()

    current_id = _render(case, profile)["document"]["tracking"]["id"]
    previous_id = _render(case, previous)["document"]["tracking"]["id"]

    assert profile.name != before
    assert current_id != previous_id
    assert profile.name in current_id


# --- what the renderer leaves out ------------------------------------------


class _LooseRemediation(Protocol):
    details: object


class _LooseProduct(Protocol):
    branches: object
    subpaths: object
    beginning_product_reference: object


class _LooseProductStatus(Protocol):
    attributed_to: object
    published: object
    product_status: object
    remediations: list[_LooseRemediation]


class _LooseVendorRecord(Protocol):
    """The fields these tests read or withhold on a vendor record's loose
    form, which a type checker sees only as a ``PreviewObject``."""

    name: object
    attributed_to: object
    products: list[_LooseProduct]
    product_statuses: list[_LooseProductStatus]

    def model_copy(
        self, *, update: Mapping[str, object] | None = None, deep: bool = False
    ) -> PreviewObject: ...


def _vendor_record(cut: ProjectionCut) -> _LooseVendorRecord:
    """The vendor record *cut*'s preview shows, its loose form."""
    (record,) = [
        r
        for r in cut.preview.case_participants or []
        if getattr(r, "products", None)
    ]
    return cast(_LooseVendorRecord, record)


def _render_cut(cut: ProjectionCut) -> dict[str, Any]:
    inputs = _inputs()
    rendered: dict[str, Any] = render_csaf(
        cut, inputs, category=csaf_category(cut.preview, inputs)
    )
    return rendered


def test_a_combination_naming_a_product_the_document_lacks_is_left_out() -> (
    None
):
    combo = product(
        COMBO,
        "Widget 1.2 on an unknown product",
        beginning_product_reference=W12,
        subpaths=[
            {
                "category": "installed_on",
                "next_product_reference": f"{_P}unknown",
            }
        ],
    )
    case = product_case(
        [*_widgets(), combo],
        [
            product_status(VENDOR, W12, "known_affected"),
            product_status(VENDOR, COMBO, "known_affected"),
        ],
    )

    rendered = _render(case)

    assert "product_paths" not in rendered["product_tree"]
    assert _vulnerability(rendered)["product_status"] == {
        "known_affected": [_token(rendered, "Widget 1.2")]
    }
    assert undefined_product_ids(rendered) == []


def test_a_product_whose_path_is_withheld_is_left_out() -> None:
    case = _case(
        product_status(VENDOR, W12, "known_affected"),
        product_status(VENDOR, GADGET, "known_affected"),
    )
    cut = _cut(case, JOINED_PROFILE)
    _vendor_record(cut).products[0].branches = [Redacted()]

    rendered = _render_cut(cut)

    assert "Widget 1.2" not in json.dumps(rendered)
    assert _vulnerability(rendered)["product_status"] == {
        "known_affected": [_token(rendered, "Gadget")]
    }
    assert undefined_product_ids(rendered) == []


def test_a_withheld_remediation_is_left_out() -> None:
    case = _case(
        product_status(
            VENDOR,
            W13,
            "fixed",
            remediations=[{"category": "vendor_fix", "details": "Update"}],
        )
    )
    cut = _cut(case, JOINED_PROFILE)
    status = _vendor_record(cut).product_statuses[0]
    status.remediations[0].details = Redacted()

    rendered: dict[str, Any] = render_csaf(
        cut, _inputs(), category="csaf_base"
    )

    assert "remediations" not in _vulnerability(rendered)
    assert list(_vulnerability(rendered)["product_status"]) == ["fixed"]


def test_a_wholly_withheld_path_leaves_its_product_out() -> None:
    cut = _cut(
        _case(product_status(VENDOR, W12, "known_affected")), JOINED_PROFILE
    )
    _vendor_record(cut).products[0].branches = Redacted()

    rendered = _render_cut(cut)

    assert "Widget 1.2" not in json.dumps(rendered)
    assert "product_status" not in _vulnerability(rendered)


@pytest.mark.parametrize(
    "path",
    [
        (("product_name", "Widget"), ("product_name", "Widget Pro")),
        (("product_version", "1.2"), ("product_version_range", "vers:x/<2")),
        tuple(("product_family", f"F{n}") for n in range(30)),
        (("product_name", "Widget"), ("product_version", "prior to 1.3")),
        (("product_name", "Widget"), ("product_version_range", "1.x to 2")),
        (("product_name", "Widget"), ("product_version_range", "vers:x/1.2")),
    ],
    ids=[
        "6.1.57-stacked",
        "6.1.58-version-and-range",
        "6.1.34-depth",
        "6.1.31-range-as-version",
        "6.1.50-no-vers-or-vls",
        "6.1.59-single-version-range",
    ],
)
def test_a_path_that_fails_a_branch_test_leaves_its_product_out(
    path: tuple[tuple[str, str], ...],
) -> None:
    case = product_case(
        [product(W12, "Widget 1.2", *path), product(GADGET, "Gadget")],
        [product_status(VENDOR, W12, "known_affected")],
    )

    rendered = _render(case)

    assert "Widget 1.2" not in json.dumps(rendered["product_tree"])
    assert "product_status" not in _vulnerability(rendered)
    assert undefined_product_ids(rendered) == []


def test_a_repeated_product_family_is_a_conformant_path() -> None:
    path = (("product_family", "Suite"), ("product_family", "Widgets"))
    case = product_case([product(W12, "Widget 1.2", *path)], [])

    assert _token(_render(case), "Widget 1.2").startswith("CSAFPID-")


@pytest.mark.parametrize(
    ("withheld", "value"),
    [
        ("subpaths", Redacted()),
        ("subpaths", [Redacted()]),
        ("both", Redacted()),
    ],
    ids=["subpaths", "a-subpath", "the-combination"],
)
def test_a_withheld_combination_is_left_out(
    withheld: str, value: Redacted | list[Redacted]
) -> None:
    combo = product(
        COMBO,
        "Widget 1.2 on Gadget",
        beginning_product_reference=W12,
        subpaths=[
            {"category": "installed_on", "next_product_reference": GADGET}
        ],
    )
    cut = _cut(product_case([*_widgets(), combo], []), JOINED_PROFILE)
    held = _vendor_record(cut).products[3]
    held.subpaths = value
    if withheld == "both":
        held.beginning_product_reference = Redacted()

    rendered = _render_cut(cut)

    assert "Widget 1.2 on Gadget" not in json.dumps(rendered)


def test_a_combined_product_two_records_hold_is_defined_once() -> None:
    combo = product(
        COMBO,
        "Widget 1.2 on Gadget",
        beginning_product_reference=W12,
        subpaths=[
            {"category": "installed_on", "next_product_reference": GADGET}
        ],
    )
    cut = _cut(product_case([*_widgets(), combo], []), JOINED_PROFILE)
    record = _vendor_record(cut)
    participants = cut.preview.case_participants
    assert isinstance(participants, list)
    participants.append(
        record.model_copy(update={"attributed_to": COORDINATOR})
    )

    rendered = _render_cut(cut)

    assert len(rendered["product_tree"]["product_paths"]) == 1
    assert undefined_product_ids(rendered) == []


def test_a_vendor_record_naming_no_vendor_is_left_out() -> None:
    cut = _cut(_case(), JOINED_PROFILE)
    record = _vendor_record(cut)
    record.name = Redacted()
    record.attributed_to = Redacted()

    assert "product_tree" not in _render_cut(cut)


def test_a_status_with_a_withheld_author_is_left_out() -> None:
    cut = _cut(
        _case(product_status(VENDOR, W12, "known_affected")), JOINED_PROFILE
    )
    _vendor_record(cut).product_statuses[0].attributed_to = Redacted()

    assert "product_status" not in _vulnerability(_render_cut(cut))


def test_a_status_with_no_shown_time_is_the_oldest() -> None:
    projector = ProjectingActor(
        id_="https://other.example.org/actors/other", name="Other"
    )
    case = _case(
        product_status(REPORTER, W12, "known_not_affected"),
        product_status(COORDINATOR, W12, "under_investigation"),
    )
    cut = _cut(case, JOINED_PROFILE, projector.id_)
    _vendor_record(cut).product_statuses[1].published = Redacted()
    inputs = _inputs(projecting_actor=projector)

    rendered: dict[str, Any] = render_csaf(cut, inputs, category="csaf_base")

    assert list(_vulnerability(rendered)["product_status"]) == [
        "known_not_affected"
    ]


def test_an_authors_withheld_later_status_still_supersedes_its_earlier() -> (
    None
):
    case = _case(
        product_status(VENDOR, W12, "known_affected"),
        product_status(
            VENDOR,
            W12,
            "known_not_affected",
            published=STATED_AT + timedelta(days=1),
        ),
    )
    cut = _cut(case, JOINED_PROFILE)
    _vendor_record(cut).product_statuses[1].product_status = Redacted()

    vulnerability = _vulnerability(_render_cut(cut))

    assert "product_status" not in vulnerability
    assert _statement_notes(vulnerability) == []


def test_one_author_spelled_two_ways_states_one_current_status() -> None:
    case = _case(
        product_status(f"{VENDOR}/", W12, "under_investigation"),
        product_status(
            VENDOR,
            W12,
            "known_affected",
            published=STATED_AT + timedelta(days=1),
        ),
    )

    vulnerability = _vulnerability(_render(case))

    assert list(vulnerability["product_status"]) == ["known_affected"]
    assert _statement_notes(vulnerability) == []


def test_a_vul_item_shown_with_no_id_has_no_product_status() -> None:
    cut = _cut(
        _case(product_status(VENDOR, W12, "known_affected")), JOINED_PROFILE
    )
    assert cut.preview.vulnerability_items is not None
    cut.preview.vulnerability_items[0].id_ = Redacted()  # type: ignore[union-attr]

    assert "product_status" not in _vulnerability(_render_cut(cut))


# --- statements CSAF cannot hold as a product's status ---------------------


@pytest.mark.spec("CSAF-06-016")
@pytest.mark.parametrize(
    "fields",
    [
        {
            "flags": [
                {"label": "component_not_present"},
                {"label": "vulnerable_code_not_present"},
            ]
        },
        {
            "remediations": [
                {"category": "vendor_fix", "details": "Update"},
                {"category": "no_fix_planned", "details": "End of life"},
            ]
        },
    ],
    ids=["6.1.33-two-flags", "6.1.35-contradicting-remediations"],
)
def test_a_vendor_statement_csaf_cannot_hold_is_a_note(
    fields: dict[str, Any],
) -> None:
    lists = (
        ("known_not_affected",) if "flags" in fields else ("known_affected",)
    )
    case = _case(
        product_status(VENDOR, W12, *lists, **fields),
        product_status(COORDINATOR, W12, "under_investigation"),
    )

    rendered = _render(case)
    vulnerability = _vulnerability(rendered)

    assert vulnerability["product_status"] == {
        "under_investigation": [_token(rendered, "Widget 1.2")]
    }
    assert "flags" not in vulnerability
    assert "remediations" not in vulnerability
    (note,) = _statement_notes(vulnerability)
    assert note["title"] == "Product status stated by Example Vendor"
    assert schema_errors(rendered) == []


@pytest.mark.spec("CSAF-06-016")
def test_a_product_with_no_statement_csaf_can_hold_has_only_notes() -> None:
    """``vendor_fix`` for a product not affected fails test 6.1.36."""
    case = _case(
        product_status(
            VENDOR,
            W12,
            "known_not_affected",
            remediations=[{"category": "vendor_fix", "details": "Update"}],
        )
    )

    vulnerability = _vulnerability(_render(case))

    assert "product_status" not in vulnerability
    assert "remediations" not in vulnerability
    assert len(_statement_notes(vulnerability)) == 1


def _ranged_product(step: object) -> Product:
    """Widget 1.2 below ``Widget``, then the reported range *step*."""
    return make(
        Product,
        id_=W12,
        name="Widget 1.2",
        branches=[{"category": "product_name", "name": "Widget"}, step],
    )


def _branch_names(rendered: dict[str, Any]) -> list[str]:
    names: list[str] = []
    stack: list[Any] = list(rendered["product_tree"].get("branches", []))
    while stack:
        branch = stack.pop()
        names.append(branch["name"])
        stack.extend(branch.get("branches", []))
    return names


@pytest.mark.spec("CSAF-02-015")
def test_a_rewritten_reporter_range_renders_its_canonical_form() -> None:
    """The branch is the canonical VERS; the reporter's text, which fails
    6.1.50, never reaches the document."""
    rewritten = RewrittenVersionRange(
        name="vers:npm/>=1.0.0|<2.0.0", as_written="vers:npm/<2.0.0|>=1.0.0"
    )
    case = product_case(
        [_ranged_product(rewritten), product(GADGET, "Gadget")],
        [product_status(VENDOR, W12, "known_affected")],
    )

    rendered = _render(case)

    assert "vers:npm/>=1.0.0|<2.0.0" in _branch_names(rendered)
    assert "vers:npm/<2.0.0|>=1.0.0" not in json.dumps(rendered)
    assert "as_written" not in json.dumps(rendered)
    assert "product_status" in _vulnerability(rendered)
    assert schema_errors(rendered) == []


@pytest.mark.spec("CSAF-02-016")
def test_an_unparsed_reporter_range_leaves_its_product_out() -> None:
    """No CSAF branch can name the range, and leaving the branch out would
    read the product's status as about every version, so the product and
    its status are left out; the other product stays."""
    unparsed = UnparsedVersionRange(name="vers:npm/>=1.0.0|<=1.0.0")
    case = product_case(
        [_ranged_product(unparsed), product(GADGET, "Gadget")],
        [
            product_status(VENDOR, W12, "known_affected"),
            product_status(VENDOR, GADGET, "known_affected"),
        ],
    )

    rendered = _render(case)

    text = json.dumps(rendered)
    assert "Widget 1.2" not in text
    assert "vers:npm/>=1.0.0|<=1.0.0" not in text
    assert "Gadget" in _branch_names(rendered)
    assert undefined_product_ids(rendered) == []
