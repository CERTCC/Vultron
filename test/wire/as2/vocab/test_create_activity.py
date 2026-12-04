#  Copyright (c) 2023-2024 Carnegie Mellon University and Contributors.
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

import unittest

from test.support.objects import make
from vultron.wire.as2.vocab.base.objects.activities.transitive import as_Create


class MyTestCase(unittest.TestCase):
    def setUp(self) -> None:
        pass

    def tearDown(self) -> None:
        pass

    def test_something(self) -> None:
        data = {
            "@context": "https://www.w3.org/ns/activitystreams",
            "type": "Create",
            "actor": "https://example.com/actor",
            "object": {
                "type": "Note",
                "content": "Hello, World!",
                "published": None,
                "updated": None,
            },
        }
        del data["@context"]
        del data["type"]
        # data["type_"] = data.pop("type")
        data["object_"] = data.pop("object")
        make(as_Create, **data)


if __name__ == "__main__":
    unittest.main()
