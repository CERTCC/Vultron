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


import unittest

import networkx as nx
import pytest

import vultron.core.case_states.hypercube as sg
import vultron.core.case_states.validations as val
import vultron.errors as err
from vultron.core.case_states.hypercube import graph


class TestStategraph(unittest.TestCase):
    def setUp(self) -> None:
        self.model = sg.CVDmodel()

    def tearDown(self) -> None:
        pass

    def test__create_graph(self) -> None:
        G = graph._create_graph()

        # G should have all the states as nodes
        for n in val.valid_states():
            assert n in G

        # the valid graph should have 58 edges
        assert len(G.edges) == 58

        # G should have valid edges with labels
        for a, b, t in G.edges(data="label"):
            assert val.is_valid_transition(a, b) is None
            assert graph._diffstate(a, b) == t
            assert t in "VFDPXA"

        assert nx.is_directed_acyclic_graph(G)

        n_paths = len(list(nx.all_simple_paths(G, "vfdpxa", "VFDPXA")))
        assert n_paths == 70

    def test_valid_states(self) -> None:
        states = val.valid_states()
        # enforce causality rules
        for x in states:
            assert "vF" not in x, x
            assert "fD" not in x, x

        # should be 32 states
        assert len(states) == 32

    def test_H(self) -> None:
        m = self.model

        H = m.H
        assert len(H) == 70
        for h in H:
            assert val.is_valid_history(h) is None, h

    def test_paths_from(self) -> None:
        m = self.model

        H = m.sequences_from("VFDpxa")
        assert len(H) == 5, H

        H = m.sequences_from("Vfdpxa")
        assert len(H) == 42, H

        H = m.sequences_from("vfdPxa")
        assert len(H) == 12

        H = m.sequences_from("vfdpXa")
        assert len(H) == 3, H

        H = m.sequences_from("vfdpxA")
        assert len(H) == 13, H

    def test_paths_to(self) -> None:
        m = self.model

        H = m.sequences_to("VFDPXa")
        assert len(H) == 13, H

        H = m.sequences_to("VFDPxA")
        assert len(H) == 19, H

        H = m.sequences_to("VFDpXA")
        assert len(H) == 4

        H = m.sequences_to("VFdPXA")
        assert len(H) == 34, H

        H = m.sequences_to("VfdPXA")
        assert len(H) == 12, H

        H = m.sequences_to("vfdPXA")
        assert len(H) == 1, H

    def test_walk_from(self) -> None:
        m = self.model
        start = "vfdpxa"

        path, probabilities = m.walk_from(start)
        assert len(path) >= 0
        assert len(path) <= 6
        assert len(path) == len(probabilities)

        # check each hop probability is 0 < p <= 1
        for _p in probabilities:
            assert _p > 0
            assert _p <= 1

        import math

        # check combined path probability is 0 < p <= 1
        p = math.prod(probabilities)
        assert p > 0
        assert p <= 1

    def test_compute_h_probabilities(self) -> None:
        m = self.model
        H_prob = m.H_prob

        # make sure the keys match up
        assert len(m.H) == len(H_prob)
        assert set(m.H) == set(H_prob.keys())

        # make sure the probabilities are sane
        for v in H_prob.values():
            assert v > 0
            assert v <= 1

    def test_compute_tfidf(self) -> None:
        m = self.model
        df = m._compute_tfidf()

        assert "tfidf" in df.columns
        assert "rank" in df.columns
        tfidf = df["tfidf"]
        assert tfidf.min() >= 0, tfidf.min()
        assert tfidf.max() <= 20, tfidf.max()

    def test_compute_s_scores(self) -> None:
        m = self.model

        score = m._compute_s_scores()
        for k, v in score.items():
            assert k in m.states
            assert v >= -10
            assert v <= 10

    def test_init_df(self) -> None:
        m = self.model
        df = m._init_H_df()

        for c in ["h", "p", "D<A"]:
            assert c in df.columns

        # probabilities sum to 1
        assert df["p"].sum() == pytest.approx(1, abs=1e-7)

        # all histories are present
        for h in m.H:
            assert h in df["h"].values

        # nothing extra
        assert len(df) == len(m.H)

        # d columns are all 0 or 1
        for c in m.d_cols:
            assert {0, 1} == set(df[c].values)

        # w columns are all 0<=x<=1
        for c in m.w_cols:
            for x in df[c].values:
                assert x >= 0
                assert x <= 1

    def test_compute_f_d(self) -> None:
        m = self.model
        f_d = m._compute_f_d()
        assert isinstance(f_d, dict)

        for k, v in f_d.items():
            # keys are d
            assert k in m._D

            # values are 0 < v <= 1
            assert v > 0
            assert v <= 1

    def test_compute_f_d_orig(self) -> None:
        m = self.model
        f_d = m._compute_f_d_orig()

        for v in f_d.values:
            assert v > 0
            assert v <= 1

    def test_build_good(self) -> None:
        m = self.model
        good = m._build_good()

        assert isinstance(good, dict)

        for k, v in good.items():
            # k is a compiled re
            assert hasattr(k, "pattern")
            assert len(k.pattern) == 6

            # patterns have letters in the right positions
            for i, c in enumerate(k.pattern):
                if c == ".":
                    continue
                assert i == m.idx[c]

            # values are 0 < v <= 1
            assert v > 0
            assert v <= 1

    def test_build_bad(self) -> None:
        m = self.model
        bad = m._build_bad()

        assert isinstance(bad, dict)

        for k, v in bad.items():
            # k is a compiled re
            assert hasattr(k, "pattern")
            assert len(k.pattern) == 6

            # patterns have letters in the right positions
            for i, c in enumerate(k.pattern):
                if c == ".":
                    continue
                assert i == m.idx[c]

            # values are 0 < v <= 1
            assert v > 0
            assert v <= 1

    def test_build_index(self) -> None:
        m = self.model

        idx = m._construct_index()

        # returns a dict
        assert isinstance(idx, dict)

        for k in list("vfdpxa"):
            u = k.upper()

            # each of vfdpxa is in index
            assert k in idx
            # each of VFDPXA is in index
            assert u in idx

            # position of each letter is the same regardless of case
            assert idx[k] == idx[u]

    def test_build_good_patterns(self) -> None:
        m = self.model

        g = m._construct_good_patterns()

        assert isinstance(g, dict)

        for k, pattern in g.items():
            # k is a tuple from _D of length 2
            assert isinstance(k, tuple)
            assert k in m._D
            assert len(k) == 2

            # both elements in k should be uppercase
            first, second = k
            assert first.isupper()
            assert second.isupper()

            # but in the pattern, only first is uppercase
            assert first in pattern
            assert second.lower() in pattern

            # the rest of the chars in pattern should be wildcards
            wildcards = [c for c in pattern if c == "."]
            assert len(wildcards) == 4

    def test_build_bad_patterns(self) -> None:
        m = self.model

        b = m._construct_bad_patterns()

        assert isinstance(b, dict)

        for k, pattern in b.items():
            # k is a reversed tuple from _D of length 2
            assert isinstance(k, tuple)
            assert k[::-1] in m._D
            assert len(k) == 2

            # both elements in k should be uppercase
            first, second = k
            assert first.isupper()
            assert second.isupper()

            # but in the pattern, only first is uppercase
            assert first in pattern
            assert second.lower() in pattern

            # the rest of the chars in pattern should be wildcards
            wildcards = [c for c in pattern if c == "."]
            assert len(wildcards) == 4

    def test_state_adjacency(self) -> None:
        m = self.model
        df = m.state_adjacency_matrix()

        # every node has indegree >0 except first
        total = df.sum()
        for row in total[1:]:
            assert row > 0
        assert total.iloc[0] == 0

        # every node has outdegree >0 except last
        total = df.sum(axis=1)
        for row in total[:-1]:
            assert row > 0
        assert total.iloc[-1] == 0

    def test_state_transition(self) -> None:
        m = self.model
        df = m.state_transition_matrix()

        total = df.sum(axis=1)
        # all rows add to 1 except the last
        for row in total[:-1]:
            assert row == 1
        assert total.iloc[-1] == 0

    def test_init_sdf(self) -> None:
        m = self.model
        df = m._init_sdf()

        assert len(df) == len(m.states)
        for s in m.states:
            assert s in df.index

        assert "rank" in df.columns
        assert "pagerank" in df.columns
        assert not any(df["rank"].isnull())
        assert not any(df["pagerank"].isnull())

    def test_find_states(self) -> None:
        m = self.model
        pat = ".f.PxA"
        matches = m.find_states(pat)
        assert len(matches) == 2
        assert "vfdPxA" in matches
        assert "VfdPxA" in matches

        with pytest.raises(err.CVDmodelError):
            m.find_states("abcdefg")

    def test_next_state(self) -> None:
        m = self.model

        from itertools import product

        for s1, s2 in product(m.states, m.states):
            t = graph._diffstate(s1, s2)
            # diffstate returns none on invalid transitions
            if t is not None:
                assert m.next_state(s1, t) == s2, (s1, s2, t)

        for state in m.states:
            if state == "VFDPXA":
                continue
            next_states = m.next_state(state)
            assert isinstance(next_states, list)
            assert len(next_states) > 0

    def test_compute_pagerank(self) -> None:
        m = self.model

        pr = m.compute_pagerank()

        # expect VFDPXA to be max element of pr
        import operator

        max_key = max(pr.items(), key=operator.itemgetter(1))[0]
        assert max_key == "VFDPXA"

        # self.assertFalse(True,m.compute_pagerank())


if __name__ == "__main__":
    unittest.main()
