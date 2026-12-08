#!/usr/bin/env python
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
"""
Provides a simulated Vultron behavior tree simulator bot.
"""

import argparse
import logging
import sys
from collections.abc import Iterable
from enum import Enum
from types import SimpleNamespace
from typing import Any, cast

import pandas as pd

from vultron.bt.behaviors import STATELOG, CvdProtocolBt, CvdProtocolRoot
from vultron.bt.common import show_graph
from vultron.bt.messaging.behaviors import incoming_message
from vultron.bt.messaging.inbound.fuzzer import generate_inbound_message
from vultron.bt.roles.enums import CVDRolesFlag

logger = logging.getLogger(__name__)

pd.set_option("display.max_rows", 500)
pd.set_option("display.max_columns", 500)
pd.set_option("display.width", 1000)


def main(args: argparse.Namespace | SimpleNamespace | None = None) -> None:
    """
    Instantiates a `CvdProtocolBt` object and runs it until either it closes or 1000
    ticks have passed.
    This demo is basically simulating a CVD agent coordinating a CVD case with itself.
    The agent's role is set to `FINDER_REPORTER_VENDOR_DEPLOYER_COORDINATOR`, which means it will
    perform all the roles in the CVD case.
    Messages emitted in one tick might be received later in the same tick, or in a future tick.

    !!! tip

         This demo leverages the ability to use leaf nodes as stochastic process fuzzers.
         Using this feature, we can simulate the behavior of a CVD agent without having to
         implement any actual communication mechanisms or simulate any complex real-world processes.

         One interesting effect of this design is that the places where the demo uses a
         fuzzer node are often
         indicative of places where an actual bot would either need to call out to
         either a data source or
         a human to decide what to do next. This is a good example of how the Vultron behavior tree
         can be used to model complex reactive processes in a way that is still easy to
         understand and reason about.

    !!! note

         There is no underlying communication mechanism in this demo, so messages are not actually
         sent anywhere. Instead, they are just added to the blackboard's incoming message queue.
         They also have no content, and are only represented as message types.

    !!! warning

         This demo is not intended to be a fully realistic simulation of a CVD case. It
         is only intended
         to demonstrate the behavior of the Vultron behavior tree.
    """
    if args is None:
        args = _parse_args()
    _setup_logger(args)

    if args.print_tree:
        logger.info("Printing tree and exiting")
        show_graph(CvdProtocolRoot)
        sys.exit()

    _run_simulation()
    _print_sim_result()


def _run_simulation() -> bool:
    """Run the CVD protocol behaviour-tree simulation for up to 1000 ticks.

    Returns True if the simulation reached closure within the tick limit,
    False if it exhausted the limit without closing (issue #1414).
    """
    tick = 0
    closed = False
    with CvdProtocolBt() as tree:
        protocol_tree = cast(CvdProtocolBt, tree)
        tree.bb.CVD_role = (
            CVDRolesFlag.FINDER_REPORTER_VENDOR_DEPLOYER_COORDINATOR
        )

        for tick in range(1, 1001):
            logger.debug("# tick %s #", tick)
            tree.tick()

            # maybe add a random message to the incoming queue
            msg = generate_inbound_message(tree.bb)
            if msg is not None:
                incoming_message(tree.bb, msg)

            if protocol_tree.closed:
                # do one last snapshot
                assert protocol_tree.root is not None
                protocol_tree.root.children[0].tick()
                closed = True
                break
    if closed:
        logger.info("Closed in %s ticks", tick)
    else:
        logger.warning("Did not close within %s ticks", tick)

    for k, v in tree.bb.model_dump().items():
        if "history" in k:
            logger.info("### %s ###", k)
            for i, row in enumerate(v, start=1):
                logger.info("  %s %s", i, row)

    return closed


def _shorten_names(y: Iterable[Enum]) -> tuple[Any, ...]:
    """Convert a sequence of enum members to a tuple of their ``.value`` strings."""
    return tuple([x.value for x in y])


def _print_sim_result() -> None:
    """Print a de-duplicated tabular summary of the simulation state log."""
    # object dtype keeps the enum members: with pyarrow installed, pandas 3
    # infers a string column for StrEnum values and drops the members.
    df = pd.DataFrame(STATELOG, dtype=object)
    df.index += 1

    df["q_rm"] = df["q_rm"].apply(lambda x: cast(Any, x).value)
    df["q_em"] = df["q_em"].apply(lambda x: cast(Any, x).value)
    df["msgs_received_this_tick"] = df["msgs_received_this_tick"].apply(
        _shorten_names
    )
    df["msgs_emitted_this_tick"] = df["msgs_emitted_this_tick"].apply(
        _shorten_names
    )
    df["CVD_role"] = df["CVD_role"].apply(lambda x: cast(Any, x).name)
    df["q_cs"] = df["q_cs"].apply(lambda x: cast(Any, x).name)
    df = df.drop_duplicates()
    print(df)


def _setup_logger(args: argparse.Namespace | SimpleNamespace) -> None:
    """Configure the root logger using the log level from parsed arguments.

    The module ``logger`` keeps its own name and level ``NOTSET``, so it takes
    the root logger's level and propagates its records to the root handler
    installed here.
    """
    root = logging.getLogger()
    root.setLevel(args.log_level)
    hdlr = logging.StreamHandler()
    root.addHandler(hdlr)


def _parse_args() -> argparse.Namespace:
    """Parse command-line arguments for the standalone vultrabot script."""
    parser = argparse.ArgumentParser(
        description="Run a Vultron behavior tree demo"
    )
    parser.add_argument(
        "-v",
        "--verbose",
        dest="log_level",
        action="store_const",
        const=logging.INFO,
        default=logging.WARNING,
        help="verbose output",
    )
    parser.add_argument(
        "-d",
        "--debug",
        dest="log_level",
        action="store_const",
        const=logging.DEBUG,
        default=logging.WARNING,
        help="debug output",
    )
    parser.add_argument(
        "-q",
        "--quiet",
        dest="log_level",
        action="store_const",
        const=logging.WARNING,
        default=logging.WARNING,
        help="quiet output",
    )
    parser.add_argument(
        "-t",
        "--print-tree",
        dest="print_tree",
        action="store_true",
        default=False,
        help="print the tree and exit",
    )

    return parser.parse_args()


if __name__ == "__main__":
    main(_parse_args())
