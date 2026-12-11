#  Copyright (c) 2023 Carnegie Mellon University and Contributors.
#  - see Contributors.md for a full list of Contributors
#  - see ContributionInstructions.md for information on how you can Contribute to this project
#  Vultron Multiparty Coordinated Vulnerability Disclosure Protocol Prototype is
#  licensed under a MIT (SEI)-style license, please see LICENSE.md distributed
#  with this Software or contact permission@sei.cmu.edu for full terms.
#  Created, in part, with funding and support from the United States Government
#  (see Acknowledgments file). This program may include and/or can make use of
#  certain third party source code, object code, documentation and other files
#  (“Third Party Software”). See LICENSE.md for more details.
#  Carnegie Mellon®, CERT® and CERT Coordination Center® are registered in the
#  U.S. Patent and Trademark Office by Carnegie Mellon University


import random
import string
import unittest
from itertools import permutations, product

import pytest

import vultron.core.case_states.validations as v
import vultron.errors as err
from vultron.core.case_states.hypercube import CVDmodel

alpha = string.ascii_lowercase

ok_pfx = [
    "vfd",
    "Vfd",
    "VFd",
    "VFD",
]

bogus_pfx = [
    "vFd",
    "vfD",
    "vFD",
    "VfD",
]

ok_states = ["".join(parts) for parts in product(ok_pfx, "pP", "xX", "aA")]
# note these aren't all possible bad states, just the ones closest to the ok states
bad_states = ["".join(parts) for parts in product(bogus_pfx, "pP", "xX", "aA")]


class MyTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.sg = CVDmodel()

    def tearDown(self) -> None:
        pass

    def test_ok_states(self) -> None:
        assert len(ok_states) == 32
        for state in ok_states:
            assert state in self.sg.states

    def test_bad_states(self) -> None:
        for state in bad_states:
            assert state not in self.sg.states

        assert len(bad_states) == 32

    def test_is_valid_pattern_bad_length(self) -> None:
        """
        Fuzz the is_valid_pattern function with strings of various lengths
        :return:
        """
        # wrong length
        for length in range(1, 10):
            if length == 6:
                continue
            for _i in range(100):
                test_str = "".join(random.choice(alpha) for _ in range(length))
                assert length == len(test_str)
                with pytest.raises(err.PatternValidationError):
                    v.is_valid_pattern(test_str)

    def test_is_valid_pattern_bad_chars(self) -> None:
        """
        Fuzz the is_valid_pattern function with strings of invalid chars
        :return:
        """
        # wrong chars
        for _i in range(1000):
            ch = [a for a in alpha if a not in "vfdpxa"]
            test_str = "".join(random.choice(ch) for _ in range(6))
            assert len(test_str) == 6
            with pytest.raises(err.PatternValidationError):
                v.is_valid_pattern(test_str)

    def test_is_valid_pattern_bad_order(self) -> None:
        # exhaustive test
        # chars out of place
        for letters in permutations("vfdpxa"):
            test_str = "".join(letters)
            if test_str == "vfdpxa":
                continue
            with pytest.raises(err.PatternValidationError):
                v.is_valid_pattern(test_str)

    def test_is_valid_pattern_ok(self) -> None:
        # exhaustive test
        # ok patterns
        # dots or random case are ok
        for parts in product("vV.", "fF.", "dD.", "pP.", "xX.", "aA."):
            test_str = "".join(parts)
            assert v.is_valid_pattern(test_str) is None

    def test_is_valid_state_bad_length(self) -> None:
        """
        Fuzz the is_valid_state function with strings of various lengths
        :return:
        """
        # wrong length
        for length in range(1, 10):
            if length == 6:
                continue
            for _i in range(100):
                test_str = "".join(random.choice(alpha) for _ in range(length))
                assert length == len(test_str)
                with pytest.raises(err.StateValidationError):
                    v.is_valid_state(test_str)

    def test_is_valid_state_bad_chars(self) -> None:
        """
        Fuzz the is_valid_state function with strings of invalid chars
        :return:
        """
        # wrong chars
        for _i in range(1000):
            ch = [a for a in alpha if a not in "vfdpxa"]
            test_str = "".join(random.choice(ch) for _ in range(6))
            assert len(test_str) == 6
            with pytest.raises(err.StateValidationError):
                v.is_valid_state(test_str)

    def test_is_valid_state_bad_pattern(self) -> None:
        for parts in product(bogus_pfx, "pP", "xX", "aA"):
            state = "".join(parts)
            with pytest.raises(err.StateValidationError):
                v.is_valid_state(state)

    def test_is_valid_state_ok(self) -> None:
        for parts in product(ok_pfx, "pP", "xX", "aA"):
            state = "".join(parts)
            assert v.is_valid_state(state) is None

    def test_is_valid_transition_PV_causality(self) -> None:
        # validation semantics
        # none = ok
        # raises error = not ok

        # v -> V
        assert v.is_valid_transition("vfdpxa", "Vfdpxa") is None

        # vp -> vP
        assert v.is_valid_transition("vfdpxa", "vfdPxa") is None

        # vP -> VP
        assert v.is_valid_transition("vfdPxa", "VfdPxa") is None

        # vPx -> vPX
        with pytest.raises(err.TransitionValidationError):
            v.is_valid_transition("vfdPxa", "vfdPXa")

        # vPa -> vPA
        with pytest.raises(err.TransitionValidationError):
            v.is_valid_transition("vfdPxa", "vfdPxA")

    def test_is_valid_transition_XP_causality(self) -> None:
        # pX -> PX
        for pfx in ok_pfx:
            assert v.is_valid_transition(f"{pfx}pXa", f"{pfx}PXa") is None
            # pXa -> pXA
            with pytest.raises(err.TransitionValidationError):
                v.is_valid_transition(f"{pfx}pXa", f"{pfx}pXA")

    def test_is_valid_transition_bad_states(self) -> None:
        for a, b in product(ok_states, bad_states):
            with pytest.raises(err.TransitionValidationError):
                v.is_valid_transition(a, b)

            with pytest.raises(err.TransitionValidationError):
                v.is_valid_transition(b, a)

    def test_is_valid_transition_ok_states(self) -> None:
        # all single char changes from valid state to valid state are ok
        for a, b in product(ok_states, ok_states):
            diff = []
            for c1, c2 in zip(a, b, strict=False):
                if c1 != c2:
                    diff.append((c1, c2))
            if len(diff) == 1:
                x, y = diff[0]
                if not x.islower():
                    with pytest.raises(err.TransitionValidationError):
                        v.is_valid_transition(a, b)

                if not y.isupper():
                    with pytest.raises(err.TransitionValidationError):
                        v.is_valid_transition(a, b)

            elif len(diff) == 0:
                assert v.is_valid_transition(a, b, allow_null=True) is None

                with pytest.raises(err.TransitionValidationError):
                    v.is_valid_transition(a, b, allow_null=False)
            else:
                with pytest.raises(err.TransitionValidationError):
                    v.is_valid_transition(a, b)

    def test_is_valid_history_bad(self) -> None:
        invalid = [
            "vfdpxa",
            "FVDPXA",
            "AXVDFP",
            "aaa",
            "aaaaaaa",
            "VFFDPX",
            "XAPVFD",
        ]

        for h in invalid:
            with pytest.raises(err.HistoryValidationError):
                v.is_valid_history(h)

    def test_cs_event_letters_spell_vfdpxa(self) -> None:
        assert v.CS_EVENT_LETTERS == ("V", "F", "D", "P", "X", "A")

    def test_valid_states_are_the_32_lattice_states(self) -> None:
        states = v.valid_states()
        assert len(states) == 32
        assert sorted(ok_states) == sorted(states)
        for pfx, (p, x, a) in product(bogus_pfx, product("pP", "xX", "aA")):
            assert f"{pfx}{p}{x}{a}" not in states

    def test_valid_states_match_the_hypercube_graph(self) -> None:
        assert v.valid_states() == list(self.sg.states)

    def test_is_valid_history_ok(self) -> None:
        valid = self.sg.histories
        assert len(valid) == 70
        for h in valid:
            assert v.is_valid_history(h) is None


@pytest.mark.parametrize(
    ("src", "dst", "allowed"),
    [
        ("vfdpxa", "Vfdpxa", True),
        ("vfdpxa", "vfdpxA", True),
        ("vfdpxa", "VFdpxa", False),
        ("Vfdpxa", "vfdpxa", False),
        ("vfdpxa", "vfdpxa", False),
    ],
)
def test_transition_allowed_answers_is_valid_transition(
    src: str, dst: str, allowed: bool
) -> None:
    assert v.transition_allowed(src, dst) is allowed


if __name__ == "__main__":
    unittest.main()
