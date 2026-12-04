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

"""The one definition of a valid PURL and a canonical VERS (CM-36-008).

CSAF 2.1 CS01 mandatory tests 6.1.13 (a PURL valid by ECMA-427 and its
package type's rules) and 6.1.50 (a VERS range in normalised canonical
form), each with a passing and a failing case.
"""

import logging

import pytest

from vultron.core.models.package_identifiers import (
    VERS_ALL,
    canonical_vers,
    is_vers,
    purl_refusal,
    require_purl,
    require_vers_range,
    vers_refusal,
)


@pytest.mark.spec("CM-36-008")
@pytest.mark.parametrize(
    "purl",
    [
        "pkg:pypi/widget@2.1",
        "pkg:maven/com.example/logging@1.3.4?type=jar",
        "pkg:npm/%40angular/core@1.0.0",
        "pkg:deb/debian/curl@7.50.3-1?arch=i386&distro=jessie",
        "pkg:generic/example/widget@2.4.1#src/lib",
        # A type packageurl-python does not know has only ECMA-427's rules.
        "pkg:newtype/widget@1.0",
    ],
)
def test_a_valid_purl_passes(purl: str) -> None:
    assert purl_refusal(purl) is None
    assert require_purl(purl) == purl


@pytest.mark.spec("CM-36-008")
@pytest.mark.parametrize(
    ("purl", "reason"),
    [
        # CS01 6.1.13's failing example: every PURL has a name.
        ("pkg:maven/@1.3.4", "name component"),
        # CSAF uses only the canonical form: no ``//`` after the scheme.
        ("pkg://npm/foo", "pkg:<type>/<name>"),
        ("pkg:NPM/foo", "pkg:<type>/<name>"),
        ("https://example.org/widget", "pkg:<type>/<name>"),
        ("pkg:a/", "pkg:<type>/<name>"),
        # The package type's own rules.
        ("pkg:maven/logging@1.3.4", "Namespace is required"),
        ("pkg:golang/widget@1.0", "Namespace is required"),
    ],
)
def test_an_invalid_purl_is_refused_with_its_reason(
    purl: str, reason: str
) -> None:
    refusal = purl_refusal(purl)
    assert refusal is not None
    assert reason in refusal
    with pytest.raises(ValueError, match=r"6\.1\.13") as raised:
        require_purl(purl)
    assert repr(purl) in str(raised.value)


@pytest.mark.spec("CM-36-008")
@pytest.mark.parametrize(
    "vers",
    [
        VERS_ALL,
        # CS01's examples of a VERS under product_version_range.
        "vers:gem/>=2.2.0|!=2.2.1|<2.3.0",
        "vers:npm/1.2.3|>=2.0.0|<5.0.0",
        "vers:pypi/0.0.0|0.0.1|0.0.2|0.0.3|1.0|2.0pre1",
        "vers:tomee/>=8.0.0-M1|<=8.0.1",
        "vers:intdot/4.2.0|>=5.0.0",
        "vers:npm/!=1.0.0",
    ],
)
def test_a_canonical_vers_passes(vers: str) -> None:
    assert vers_refusal(vers) is None
    assert require_vers_range(vers) == vers


@pytest.mark.spec("CM-36-008")
@pytest.mark.parametrize(
    ("vers", "reason"),
    [
        ("vers:npm/<5.0.0|>=2.0.0", "'>=2.0.0|<5.0.0'"),
        ("vers:npm/>=1.0.0|>=2.0.0", "do not alternate"),
        ("vers:npm/1.0.0|1.0.0", "twice"),
        ("vers:npm/>=1.0.0|<=1.0.0", "twice"),
        ("vers:intdot/=4.2.0", "'='"),
        ("vers:npm/ >=1.0.0", "space"),
        ("VERS:npm/>=1.0.0", "lowercase"),
        ("vers:NPM/>=1.0.0", "lowercase"),
        ("vers:npm", "lowercase"),
        ("vers:npm/", "no version"),
        ("vers:npm/>=1.0.0|", "no version"),
        ("vers:npm/*", VERS_ALL),
        ("vers:all/>=1.0.0", VERS_ALL),
        ("vers:npm/>=abc", "not a valid npm version"),
        ("vers:pypi/1.0|1.0.0", "twice"),
        ("vers:foo/a<b", "comparator or separator"),
        ("vers:npm/<<2.0.0", "unknown comparator"),
        ("vers:tomee/8.0.1|8.0.1", "twice"),
        # nuget's version error is not a ValueError; it is still a refusal.
        ("vers:nuget/abc", "not a valid nuget version"),
        ("vers:nuget/>=1.0|<abc", "not a valid nuget version"),
    ],
)
def test_a_vers_not_in_canonical_form_is_refused_with_its_reason(
    vers: str, reason: str
) -> None:
    refusal = vers_refusal(vers)
    assert refusal is not None
    assert reason in refusal
    assert "VersionConstraint" not in refusal  # our words, not the parser's
    with pytest.raises(ValueError, match=r"6\.1\.50") as raised:
        require_vers_range(vers)
    assert repr(vers) in str(raised.value)


@pytest.mark.spec("CM-36-008")
def test_an_unsupported_vers_type_is_a_warning_naming_the_type(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """CS01 6.1.50: a VERS type the implementation does not support gives a
    warning that names it, once, and every other rule is still checked."""
    # A type no other test names: the warning is logged once per type.
    vers = "vers:warnedtype/>=8.0.0-M1|<=8.0.1"
    with caplog.at_level(logging.WARNING):
        assert vers_refusal(vers) is None
        assert vers_refusal(vers) is None

    [warning] = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert "'warnedtype'" in warning.getMessage()


def test_supported_vers_types_give_no_warning(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.WARNING):
        assert vers_refusal("vers:npm/>=2.0.0|<5.0.0") is None

    assert caplog.records == []


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("vers:npm/>=1.0.0", True),
        ("VERS:npm/>=1.0.0", True),
        (">=1.0.0|<2.0.0", False),
        ("versions 1 to 2", False),
    ],
)
def test_a_range_is_a_vers_by_its_scheme_in_any_case(
    name: str, expected: bool
) -> None:
    assert is_vers(name) is expected


@pytest.mark.spec("CSAF-02-015")
@pytest.mark.parametrize(
    ("written", "canonical"),
    [
        ("vers:npm/<5.0.0|>=2.0.0", "vers:npm/>=2.0.0|<5.0.0"),
        ("VERS:NPM/ >=2.0.0 | <5.0.0", "vers:npm/>=2.0.0|<5.0.0"),
        ("vers:npm/=1.0.0", "vers:npm/1.0.0"),
        ("vers:npm/*", VERS_ALL),
        ("vers:npm/1.0.0|1.0.0", "vers:npm/1.0.0"),
        ("vers:npm/>=1.0.0|>=2.0.0|<3.0.0", "vers:npm/>=1.0.0|<3.0.0"),
        ("vers:npm/>=1.0.0|", "vers:npm/>=1.0.0"),
        # Each version stays as written, never as the parser renders it.
        ("vers:pypi/2.0pre1|1.0", "vers:pypi/1.0|2.0pre1"),
        # Types whose versions are not hashable are simplified too.
        ("vers:apk/ 1.0", "vers:apk/1.0"),
        ("vers:intdot/<2.0|>=1.0", "vers:intdot/>=1.0|<2.0"),
        ("vers:intdot/>=1.0|>=1.5|<2.0|<3.0", "vers:intdot/>=1.0|<3.0"),
        ("vers:EBUILD/<2.0|>=1.0", "vers:ebuild/>=1.0|<2.0"),
        # An unsupported type keeps its order.
        ("vers:tomee/=8.0.1", "vers:tomee/8.0.1"),
        # Already canonical: unchanged.
        ("vers:gem/>=2.2.0|!=2.2.1|<2.3.0", "vers:gem/>=2.2.0|!=2.2.1|<2.3.0"),
    ],
)
def test_a_readable_vers_is_rewritten_into_canonical_form(
    written: str, canonical: str
) -> None:
    assert canonical_vers(written) == canonical
    assert vers_refusal(canonical) is None


@pytest.mark.spec("CSAF-02-016")
@pytest.mark.parametrize(
    "written",
    [
        "vers:npm/>=abc",
        "vers:NUGET/abc",
        "vers:npm/>=1.0.0|<=1.0.0",
        "vers:npm/<<2.0.0",
        "vers:npm/a<b",
        "vers:npm/",
        "all versions < 2",
    ],
)
def test_an_unreadable_vers_has_no_canonical_form(written: str) -> None:
    with pytest.raises(ValueError, match=r".") as raised:
        canonical_vers(written)
    assert "VersionConstraint" not in str(raised.value)
