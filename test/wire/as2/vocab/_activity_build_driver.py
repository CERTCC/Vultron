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

"""Report which wire activity classes a fresh process has built (#6958).

Run as a script by ``test_activities_defer_build.py``, in an interpreter that
has loaded nothing under ``vultron``.  It imports the FastAPI app, records
which classes in ``vultron/wire/as2/vocab/activities/`` are built, then builds
one example activity and records again.  It prints one JSON object.
"""

import importlib
import json
import pkgutil

from pydantic import BaseModel

ACTIVITIES_PACKAGE = "vultron.wire.as2.vocab.activities"

#: The example the driver builds, and the activity class it uses.
FIRST_USE_EXAMPLE = ("vultron.wire.as2.vocab.examples.case", "create_case")
FIRST_USE_CLASS = f"{ACTIVITIES_PACKAGE}.case.content._CreateCaseActivity"


def activity_classes() -> dict[str, type[BaseModel]]:
    """Every pydantic model defined in a module of the activities package.

    Keyed by dotted name.  Each module is imported, so a module that no
    other import reaches is still covered.
    """
    package = importlib.import_module(ACTIVITIES_PACKAGE)
    names = [ACTIVITIES_PACKAGE] + [
        info.name
        for info in pkgutil.walk_packages(
            package.__path__, prefix=f"{ACTIVITIES_PACKAGE}."
        )
    ]
    classes: dict[str, type[BaseModel]] = {}
    for name in names:
        module = importlib.import_module(name)
        for value in vars(module).values():
            if (
                isinstance(value, type)
                and issubclass(value, BaseModel)
                and value.__module__ == name
            ):
                classes[f"{name}.{value.__qualname__}"] = value
    return classes


def _built(classes: dict[str, type[BaseModel]]) -> list[str]:
    return sorted(
        name for name, cls in classes.items() if cls.__pydantic_complete__
    )


def main() -> None:
    importlib.import_module("vultron.adapters.driving.fastapi.main")
    classes = activity_classes()
    built_at_import = _built(classes)
    module, builder = FIRST_USE_EXAMPLE
    getattr(importlib.import_module(module), builder)()
    print(
        json.dumps(
            {
                "classes": sorted(classes),
                "built_at_import": built_at_import,
                "built_after_first_use": _built(classes),
            }
        )
    )


if __name__ == "__main__":
    main()
