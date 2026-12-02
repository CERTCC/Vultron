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
Unit tests for CVDRole StrEnum.

Spec coverage:
- BTND-05-001: CVDRoles MUST include a CASE_OWNER flag value.
"""

from enum import StrEnum

import pytest

from vultron.enums.roles import (
    AUTHORITY_ROLES,
    CVDRole,
    authority_roles_named,
    describe_authority_roles,
    parse_role,
    serialize_roles,
    validate_roles,
)


def test_cvdrole_is_str_enum() -> None:
    """CVDRole must be a StrEnum."""
    assert issubclass(CVDRole, StrEnum)


def test_atomic_roles_exist() -> None:
    """All expected atomic roles must exist."""
    expected = {
        "REPORTER",
        "VENDOR",
        "DEPLOYER",
        "COORDINATOR",
        "OBSERVER",
        "CASE_OWNER",
        "CASE_MANAGER",
        "CVE_NUMBERING_AUTHORITY",
    }
    actual = {m.name for m in CVDRole}
    assert expected == actual


def test_case_owner_exists() -> None:
    """CVDRole.CASE_OWNER must exist (BTND-05-001)."""
    assert hasattr(CVDRole, "CASE_OWNER")
    assert CVDRole.CASE_OWNER in CVDRole


def test_cve_numbering_authority_exists() -> None:
    """CVDRole.CVE_NUMBERING_AUTHORITY must exist."""
    assert hasattr(CVDRole, "CVE_NUMBERING_AUTHORITY")
    assert CVDRole.CVE_NUMBERING_AUTHORITY in CVDRole


def test_cve_numbering_authority_value() -> None:
    """CVE_NUMBERING_AUTHORITY value is the expected lowercase string."""
    assert CVDRole.CVE_NUMBERING_AUTHORITY == "cve_numbering_authority"


def test_cve_numbering_authority_lookup() -> None:
    """CVE_NUMBERING_AUTHORITY can be looked up by value and name."""
    assert (
        CVDRole("cve_numbering_authority") is CVDRole.CVE_NUMBERING_AUTHORITY
    )
    assert (
        CVDRole["CVE_NUMBERING_AUTHORITY"] is CVDRole.CVE_NUMBERING_AUTHORITY
    )


def test_cna_role_is_orthogonal_to_vendor() -> None:
    """A participant may hold both CVE_NUMBERING_AUTHORITY and VENDOR simultaneously."""
    roles = [CVDRole.VENDOR, CVDRole.CVE_NUMBERING_AUTHORITY]
    assert CVDRole.VENDOR in roles
    assert CVDRole.CVE_NUMBERING_AUTHORITY in roles


def test_cna_role_is_orthogonal_to_coordinator() -> None:
    """A participant may hold both CVE_NUMBERING_AUTHORITY and COORDINATOR simultaneously."""
    roles = [CVDRole.COORDINATOR, CVDRole.CVE_NUMBERING_AUTHORITY]
    assert CVDRole.COORDINATOR in roles
    assert CVDRole.CVE_NUMBERING_AUTHORITY in roles


def test_values_are_lowercase() -> None:
    """All CVDRole values must be lowercase strings."""
    for role in CVDRole:
        assert role.value == role.value.lower(), (
            f"{role.name}.value should be lowercase, got {role.value!r}"
        )


def test_name_value_relationship() -> None:
    """Each member's name is the uppercase version of its value."""
    for role in CVDRole:
        assert role.name == role.value.upper(), (
            f"{role.name}: name={role.name!r} value={role.value!r}"
        )


def test_string_equality() -> None:
    """CVDRole members compare equal to their string values."""
    assert CVDRole.REPORTER == "reporter"
    assert CVDRole.VENDOR == "vendor"
    assert CVDRole.CASE_OWNER == "case_owner"


def test_lookup_by_value() -> None:
    """CVDRole can be looked up by lowercase string value."""
    assert CVDRole("reporter") is CVDRole.REPORTER
    assert CVDRole("vendor") is CVDRole.VENDOR
    assert CVDRole("case_owner") is CVDRole.CASE_OWNER


def test_lookup_by_name() -> None:
    """CVDRole can be looked up by name."""
    assert CVDRole["REPORTER"] is CVDRole.REPORTER
    assert CVDRole["VENDOR"] is CVDRole.VENDOR


def test_no_combination_aliases() -> None:
    """CVDRole must not have combination aliases like FINDER_REPORTER.

    The names are those of the legacy ``CVDRolesFlag`` bitmask combinations.
    """
    assert not hasattr(CVDRole, "FINDER_REPORTER")
    assert not hasattr(CVDRole, "FINDER_REPORTER_VENDOR_DEPLOYER_COORDINATOR")


def test_no_no_role() -> None:
    """CVDRole must not have a NO_ROLE member (empty list represents no role)."""
    assert not hasattr(CVDRole, "NO_ROLE")


def test_list_membership() -> None:
    """list[CVDRole] membership check works correctly."""
    roles = [CVDRole.REPORTER, CVDRole.VENDOR]
    assert CVDRole.REPORTER in roles
    assert CVDRole.VENDOR in roles
    assert CVDRole.COORDINATOR not in roles


# --- serialize_roles ---


def test_serialize_roles_empty() -> None:
    """serialize_roles([]) returns an empty list."""
    assert serialize_roles([]) == []


def test_serialize_roles_single() -> None:
    """serialize_roles emits lowercase string values."""
    assert serialize_roles([CVDRole.VENDOR]) == ["vendor"]


def test_serialize_roles_multiple() -> None:
    """serialize_roles emits all role values in order."""
    roles = [CVDRole.REPORTER, CVDRole.COORDINATOR]
    assert serialize_roles(roles) == ["reporter", "coordinator"]


# --- validate_roles ---


def test_validate_roles_from_enum_members() -> None:
    """validate_roles passes CVDRole members through unchanged."""
    roles = [CVDRole.REPORTER, CVDRole.VENDOR]
    assert validate_roles(roles) == [CVDRole.REPORTER, CVDRole.VENDOR]


def test_validate_roles_from_strings() -> None:
    """validate_roles coerces lowercase string values to CVDRole."""
    result = validate_roles(["reporter", "vendor"])
    assert result == [CVDRole.REPORTER, CVDRole.VENDOR]


def test_validate_roles_empty() -> None:
    """validate_roles([]) returns an empty list."""
    assert validate_roles([]) == []


def test_validate_roles_none_returns_empty() -> None:
    """validate_roles returns [] for None (field omitted)."""
    assert validate_roles(None) == []  # type: ignore[arg-type]


def test_validate_roles_non_list_raises() -> None:
    """validate_roles raises ValueError for non-list, non-None input."""
    with pytest.raises(ValueError, match="must be a list"):
        validate_roles("reporter")  # type: ignore[arg-type]


def test_validate_roles_invalid_value() -> None:
    """validate_roles raises ValueError for unknown string values."""
    with pytest.raises(ValueError, match="'no_role' is not a valid CVDRole"):
        validate_roles(["no_role"])


def test_roundtrip() -> None:
    """serialize_roles -> validate_roles roundtrip preserves roles."""
    original = [CVDRole.REPORTER, CVDRole.COORDINATOR, CVDRole.CASE_OWNER]
    serialized = serialize_roles(original)
    assert validate_roles(serialized) == original


def test_validate_roles_refuses_a_non_string_item() -> None:
    """A list item that is neither a string nor a CVDRole is refused, not dropped."""
    with pytest.raises(ValueError, match="items must be CVDRole strings"):
        validate_roles([1, "vendor"])


def test_validate_roles_error_names_the_field() -> None:
    """The error names the field the caller validates, not a fixed config key."""
    with pytest.raises(ValueError, match=r"^proposerCaseRoles must be a list"):
        validate_roles("vendor", field_name="proposerCaseRoles")


# --- the former "finder" role (ADR-0078, ADR-0175) ---


def test_finder_is_not_a_role() -> None:
    """There is no FINDER (ADR-0078): a finder who reports holds REPORTER."""
    assert not hasattr(CVDRole, "FINDER")
    assert "finder" not in {role.value for role in CVDRole}


@pytest.mark.parametrize("value", ["finder", "FINDER", "Finder"])
def test_parse_role_refuses_finder_as_an_invalid_value(value: str) -> None:
    """A stored or inbound "finder" is refused as invalid, never aliased."""
    with pytest.raises(ValueError, match=r"^'finder' is not a valid CVDRole$"):
        parse_role(value)


def test_validate_roles_refuses_finder() -> None:
    """validate_roles refuses a role list carrying the former "finder" value."""
    with pytest.raises(ValueError, match=r"^'finder' is not a valid CVDRole$"):
        validate_roles(["finder", "reporter"])


def test_parse_role_is_case_insensitive_for_live_roles() -> None:
    """parse_role lowercases before lookup, as validate_roles always has."""
    assert parse_role("Reporter") is CVDRole.REPORTER


def test_parse_role_refuses_unknown_value() -> None:
    """An unknown role string is refused."""
    with pytest.raises(ValueError, match="'no_role' is not a valid CVDRole"):
        parse_role("no_role")


def test_authority_roles_are_case_owner_and_case_manager() -> None:
    assert {CVDRole.CASE_OWNER, CVDRole.CASE_MANAGER} == AUTHORITY_ROLES


@pytest.mark.spec("CM-20-008")
@pytest.mark.parametrize(
    ("roles", "expected"),
    [
        pytest.param([], [], id="empty"),
        pytest.param(["vendor", CVDRole.COORDINATOR], [], id="none-named"),
        pytest.param(
            ["CASE_OWNER", CVDRole.CASE_MANAGER, "case_owner"],
            [CVDRole.CASE_OWNER, CVDRole.CASE_MANAGER],
            id="each-once-in-order-any-case",
        ),
        pytest.param(
            ["no_role", 7, None, "case_manager"],
            [CVDRole.CASE_MANAGER],
            id="non-roles-skipped",
        ),
    ],
)
def test_authority_roles_named(
    roles: list[CVDRole | str] | list[int | str | None],
    expected: list[CVDRole],
) -> None:
    """Only the authority roles are returned; a non-role is skipped."""
    assert authority_roles_named(roles) == expected


@pytest.mark.spec("CM-20-008")
def test_describe_authority_roles_names_each_role_and_the_reason() -> None:
    """The shared refusal text lists the roles named and why none is offered."""
    text = describe_authority_roles(["vendor", "case_owner", "CASE_MANAGER"])
    assert text is not None
    assert text.startswith("case_owner, case_manager")
    assert "transfer" in text
    assert "delegation" in text


def test_describe_authority_roles_is_none_without_an_authority_role() -> None:
    assert describe_authority_roles(["vendor", CVDRole.COORDINATOR]) is None
