"""The outlive allowance is configurable (CEH-08, #6901)."""

#  Copyright (c) 2026 Carnegie Mellon University and Contributors.

from datetime import timedelta

import pytest

from vultron.measure.preferences import EMBARGO_OUTLIVE_ALLOWANCE


@pytest.mark.spec("CEH-08-002")
@pytest.mark.spec("CEH-08-006")
def test_default_allowance_is_24_hours() -> None:
    """The protocol default allowance is 24 hours."""
    assert timedelta(hours=24) == EMBARGO_OUTLIVE_ALLOWANCE


@pytest.mark.spec("CEH-08-006")
def test_path_preferences_accepts_outlive_allowance() -> None:
    """path_preferences() accepts outlive_allowance parameter (CEH-08-006).

    The actual outlive logic is tested in test_outlive.py; this test verifies
    only that the parameter signature exists.
    """
    from inspect import signature

    from vultron.measure.preferences import path_preferences

    sig = signature(path_preferences)
    assert "outlive_allowance" in sig.parameters
    param = sig.parameters["outlive_allowance"]
    assert param.default == EMBARGO_OUTLIVE_ALLOWANCE


@pytest.mark.spec("CEH-08-006")
def test_case_standing_accepts_outlive_allowance() -> None:
    """case_standing() accepts outlive_allowance parameter (CEH-08-006)."""
    from inspect import signature

    from vultron.measure.standing import case_standing

    sig = signature(case_standing)
    assert "outlive_allowance" in sig.parameters
    param = sig.parameters["outlive_allowance"]
    assert param.default == EMBARGO_OUTLIVE_ALLOWANCE


@pytest.mark.spec("CEH-08-006")
def test_shadow_analyse_accepts_outlive_allowance() -> None:
    """Shadow tool's analyse() accepts outlive_allowance parameter."""
    from inspect import signature

    from vultron.shadow.analysis import analyse

    sig = signature(analyse)
    assert "outlive_allowance" in sig.parameters
    param = sig.parameters["outlive_allowance"]
    assert param.default == EMBARGO_OUTLIVE_ALLOWANCE
