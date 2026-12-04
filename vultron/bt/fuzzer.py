#!/usr/bin/env python
"""This module provides behavior tree fuzzers"""

#  Copyright (c) 2023-2025 Carnegie Mellon University and Contributors.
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
from typing import Any

from vultron.core.states.cs import all_states
from vultron.core.states.em import EM
from vultron.core.states.rm import RM_UNCLOSED


def random_state() -> dict[str, Any]:
    state = {
        "q_rm": random.choice(RM_UNCLOSED),
        "q_em": random.choice(list(EM)),
        "q_cs": random.choice(all_states),
    }
    return state


def main() -> None:
    pass


if __name__ == "__main__":
    main()
