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
from datetime import timedelta
from typing import Any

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
from vultron.core.models.product import Product
from vultron.core.models.product_status import ProductStatus
from vultron.core.models.redacted import Redacted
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


@pytest.mark.spec("CSAF-06-016")
def test_lists_remediations_and_flags_render_as_held_with_the_products_token() -> (
    None
):
    case = _case(
        product_status(
            VENDOR,
            W13,
            "fixed",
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
    w13, gadget = _token(rendered, "Widget 1.3"), _token(rendered, "Gadget")

    assert vulnerability["product_status"] == {
        "fixed": [w13],
        "known_not_affected": [gadget],
    }
    assert vulnerability["remediations"] == [
        {
            "category": "vendor_fix",
            "details": "Update to 1.3",
            "product_ids": [w13],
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
    (vendor,) = [
        record
        for record in cut.preview.case_participants or []
        if getattr(record, "products", None)
    ]
    widget = vendor.products[0]  # type: ignore[union-attr]
    widget.branches = [Redacted()]  # type: ignore[union-attr]

    rendered: dict[str, Any] = render_csaf(
        cut, _inputs(), category=csaf_category(cut.preview, _inputs())
    )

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
    (vendor,) = [
        record
        for record in cut.preview.case_participants or []
        if getattr(record, "products", None)
    ]
    status = vendor.product_statuses[0]  # type: ignore[union-attr]
    status.remediations[0].details = Redacted()  # type: ignore[union-attr]

    rendered: dict[str, Any] = render_csaf(
        cut, _inputs(), category="csaf_base"
    )

    assert "remediations" not in _vulnerability(rendered)
    assert list(_vulnerability(rendered)["product_status"]) == ["fixed"]
