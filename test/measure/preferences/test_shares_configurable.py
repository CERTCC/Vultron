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
"""The shares of a reasonable extension are set by the caller, this
codebase's values when none is set (CEH-09-030).

One hand-built case extends its three-day default embargo by one day while
the vendor's fix is not ready: the Case Owner's acceptance gets no mark at
the default small-extension share of one-quarter, and is good at one-half,
through the case shadow tool's analysis and its
``VULTRON_SHADOW__SMALL_EXTENSION_SHARE`` setting.
"""

from datetime import timedelta
from fractions import Fraction
from pathlib import Path

import pytest
from pydantic import ValidationError
from streamlit.testing.v1 import AppTest

import vultron.shadow.dashboard.page.reading as reading_page
from test.measure.history.builders import EMBARGO_2
from test.measure.preferences._support import extended_ledger
from test.shadow.dashboard._support import TIMEOUT, texts
from vultron.config import clear_config_cache, config_override
from vultron.config.shadow import (
    SHADOW_EXTENSION_QUORUM_SHARE_ENV_VAR,
    SHADOW_SMALL_EXTENSION_SHARE_ENV_VAR,
    ShadowConfig,
)
from vultron.core.models.case_reading import CaseReading
from vultron.measure.preferences import (
    EMBARGO_OUTLIVE_ALLOWANCE,
    ExtensionShares,
    TermsDecision,
    TermsMark,
)
from vultron.measure.standing import StandingRecord
from vultron.shadow.analysis import CaseAnalysis, analyse, point_analysis
from vultron.shadow.dashboard.app import APP_PATH, extension_shares
from vultron.shadow.readers import VultronCaseReader

_HALF = ExtensionShares(small_extension_share=Fraction(1, 2))
_CASE_FILE = "extended.jsonl"


def _acceptance(standing: StandingRecord | None) -> TermsMark:
    assert standing is not None
    assert standing.path_preferences is not None
    (mark,) = [
        m
        for m in standing.path_preferences.case.terms_marks
        if (m.decision, m.embargo_id) == (TermsDecision.ACCEPT, EMBARGO_2)
    ]
    return mark.mark


@pytest.fixture
def ledger_dir(tmp_path: Path) -> Path:
    """A ledger directory holding the extended case as one file."""
    extended_ledger().write_reader_file(tmp_path / _CASE_FILE)
    return tmp_path


def _reading(ledger_dir: Path) -> CaseReading:
    return VultronCaseReader(root=ledger_dir).read_case(_CASE_FILE)


@pytest.mark.spec("CEH-09-030")
def test_the_shadow_analysis_judges_the_default_or_the_set_shares(
    ledger_dir: Path,
) -> None:
    reading = _reading(ledger_dir)
    default = analyse(reading)
    assert default.extension_shares == ExtensionShares()
    assert _acceptance(default.standing) is TermsMark.NO_MARK
    half = analyse(reading, extension_shares=_HALF)
    assert half.extension_shares == _HALF
    assert _acceptance(half.standing) is TermsMark.GOOD


@pytest.mark.spec("CEH-09-030")
def test_a_picked_point_keeps_the_analysis_shares(ledger_dir: Path) -> None:
    reading = _reading(ledger_dir)
    half = analyse(reading, extension_shares=_HALF)
    at_point = point_analysis(half, reading.ledger[-1].log_index)
    assert at_point.extension_shares == _HALF
    assert _acceptance(at_point.standing) is TermsMark.GOOD


@pytest.mark.spec("CEH-09-030")
def test_the_shadow_settings_are_the_defaults_when_unset() -> None:
    assert extension_shares(ShadowConfig()) == ExtensionShares()
    quorum = ShadowConfig(extension_quorum_share=Fraction(3, 5))
    assert extension_shares(quorum) == ExtensionShares(
        quorum_share=Fraction(3, 5)
    )
    small = ShadowConfig(small_extension_share=Fraction(0))
    assert extension_shares(small) == ExtensionShares(
        small_extension_share=Fraction(0)
    )


@pytest.mark.spec("CEH-09-030")
def test_a_shadow_share_written_as_a_decimal_is_read_exactly() -> None:
    """A YAML ``shadow:`` section gives a float; it is read as written."""
    config = ShadowConfig.model_validate({"extension_quorum_share": 0.1})
    assert config.extension_quorum_share == Fraction(1, 10)


@pytest.mark.spec("CEH-09-030")
@pytest.mark.parametrize(
    "setting",
    [
        {"small_extension_share": Fraction(-1, 4)},
        {"extension_quorum_share": Fraction(0)},
        {"extension_quorum_share": Fraction(3, 2)},
    ],
    ids=["negative_small_share", "zero_quorum", "quorum_past_one"],
)
def test_a_shadow_share_out_of_range_is_refused(
    setting: dict[str, Fraction],
) -> None:
    with pytest.raises(ValidationError):
        ShadowConfig.model_validate(setting)


@pytest.mark.spec("CEH-09-022")
@pytest.mark.spec("CEH-09-027")
@pytest.mark.parametrize("field", ["small_extension_share", "quorum_share"])
@pytest.mark.parametrize(
    "value",
    [float("inf"), float("nan"), True, -0.1, "abc"],
    ids=["inf", "nan", "boolean", "negative", "not_a_number"],
)
def test_a_value_that_is_no_share_is_refused(
    field: str, value: object
) -> None:
    """A YAML ``true`` is no share, nor is an endless or undefined float,
    a negative one or text that is not a number."""
    with pytest.raises(ValidationError):
        ExtensionShares.model_validate({field: value})


@pytest.mark.spec("CEH-09-030")
def test_the_settings_are_named_for_the_shadow_section() -> None:
    assert SHADOW_SMALL_EXTENSION_SHARE_ENV_VAR == (
        "VULTRON_SHADOW__SMALL_EXTENSION_SHARE"
    )
    assert SHADOW_EXTENSION_QUORUM_SHARE_ENV_VAR == (
        "VULTRON_SHADOW__EXTENSION_QUORUM_SHARE"
    )


@pytest.fixture
def analyses(monkeypatch: pytest.MonkeyPatch) -> list[CaseAnalysis]:
    """Each analysis the page draws, as it draws it."""
    drawn: list[CaseAnalysis] = []

    def spy(
        reading: CaseReading,
        *,
        outlive_allowance: timedelta = EMBARGO_OUTLIVE_ALLOWANCE,
        extension_shares: ExtensionShares | None = None,
    ) -> CaseAnalysis:
        result = analyse(
            reading,
            outlive_allowance=outlive_allowance,
            extension_shares=extension_shares,
        )
        drawn.append(result)
        return result

    monkeypatch.setattr(reading_page, "analyse", spy)
    return drawn


def _page_over(ledger_dir: Path, **env: str) -> None:
    with config_override(VULTRON_SHADOW__LEDGER_DIR=str(ledger_dir), **env):
        at = AppTest.from_file(str(APP_PATH), default_timeout=TIMEOUT).run()
        at.selectbox[0].select(_CASE_FILE).run()
    assert not at.exception


@pytest.mark.spec("CEH-09-030")
def test_the_shadow_page_judges_the_defaults_when_nothing_is_set(
    ledger_dir: Path, analyses: list[CaseAnalysis]
) -> None:
    _page_over(ledger_dir)
    assert analyses
    assert all(a.extension_shares == ExtensionShares() for a in analyses)
    assert _acceptance(analyses[-1].standing) is TermsMark.NO_MARK


@pytest.mark.spec("CEH-09-030")
def test_the_shadow_page_judges_the_shares_its_settings_name(
    ledger_dir: Path, analyses: list[CaseAnalysis]
) -> None:
    _page_over(
        ledger_dir,
        VULTRON_SHADOW__SMALL_EXTENSION_SHARE="1/2",
        VULTRON_SHADOW__EXTENSION_QUORUM_SHARE="0.6",
    )
    expected = ExtensionShares(
        small_extension_share=Fraction(1, 2), quorum_share=Fraction(3, 5)
    )
    assert analyses
    assert all(a.extension_shares == expected for a in analyses)
    assert _acceptance(analyses[-1].standing) is TermsMark.GOOD


@pytest.mark.spec("CEH-09-030")
def test_a_shadow_share_out_of_range_stops_the_page_with_why(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The refused setting fails the config load itself, inside the page."""
    monkeypatch.setenv(SHADOW_EXTENSION_QUORUM_SHARE_ENV_VAR, "3/2")
    clear_config_cache()
    try:
        at = AppTest.from_file(str(APP_PATH), default_timeout=TIMEOUT).run()
    finally:
        monkeypatch.delenv(SHADOW_EXTENSION_QUORUM_SHARE_ENV_VAR)
        clear_config_cache()
    assert not at.exception
    (error,) = texts(at.error)
    assert "extension_quorum_share" in error
    assert not at.selectbox
