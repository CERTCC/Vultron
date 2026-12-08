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
"""``validation_problems`` names each failing field, never its value."""

import pytest
from pydantic import BaseModel, ValidationError, model_validator

from vultron.primitives import validation_problems


class _Inner(BaseModel):
    count: int


class _Record(BaseModel):
    inner: _Inner
    name: str

    @model_validator(mode="after")
    def _whole(self) -> _Record:
        if self.name == "whole":
            raise ValueError("the record is wrong")
        return self


def _failure(data: object) -> ValidationError:
    with pytest.raises(ValidationError) as caught:
        _Record.model_validate(data)
    return caught.value


def test_each_failing_field_is_named_with_its_message() -> None:
    text = validation_problems(
        _failure({"inner": {"count": "secret"}}), root="record"
    )
    assert text.startswith("inner.count: ")
    assert "; name: Field required" in text
    assert "secret" not in text


@pytest.mark.parametrize(
    ("root", "expected"),
    [
        ("record", "record: Value error, the record is wrong"),
        (None, "Value error, the record is wrong"),
    ],
)
def test_an_error_about_the_whole_record_takes_the_root(
    root: str | None, expected: str
) -> None:
    failure = _failure({"inner": {"count": 1}, "name": "whole"})
    assert validation_problems(failure, root=root) == expected
