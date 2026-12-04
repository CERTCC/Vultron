"""Tests for vultron.metadata.adr.decision_audit_inventory (Concern #1800)."""

import pytest

from vultron.metadata.adr.decision_audit_inventory import (
    Candidate,
    _ids_near_problem_words,
    _signal_weight,
    build_inventory,
)


@pytest.fixture(scope="module")
def inventory() -> list[Candidate]:
    """Full real-repo inventory, built once and shared.

    The build loads the full spec registry (~3s); the tests that use this
    fixture are marked ``integration`` (deselected by default) so they never
    risk the fast-suite 5s per-test timeout under load. The pure-scoring tests
    below need no registry and stay in the default suite.
    """
    return build_inventory()


class TestScoring:
    def test_no_signals_scores_zero(self) -> None:
        c = Candidate(id="X-01", kind="spec-group", blast_radius=99)
        assert c.deficit == 0
        assert c.score == 0

    def test_high_value_signal_outranks_weak_mention(self) -> None:
        """A moved-premise signal on a low-blast group beats a bare mention
        on a high-blast group — the weighting is the whole point."""
        strong = Candidate(
            id="A-01",
            kind="spec-group",
            blast_radius=2,
            signals=["derives-from-non-accepted-adr:ADR-0033=proposed"],
        )
        weak = Candidate(
            id="B-01",
            kind="spec-group",
            blast_radius=6,
            signals=["named-in-learnings"],
        )
        assert strong.score > weak.score  # (2+1)*3=9 > (6+1)*1=7

    def test_blast_radius_floor(self) -> None:
        """A strong signal with zero dependents still scores above zero."""
        c = Candidate(
            id="A-01",
            kind="spec-group",
            blast_radius=0,
            signals=["provisional-prose:'formed in sand'"],
        )
        assert c.score == 3  # (0+1)*3

    def test_deficit_is_weighted_sum_not_count(self) -> None:
        c = Candidate(
            id="A-01",
            kind="adr",
            blast_radius=1,
            signals=["status=proposed", "named-in-learnings"],
        )
        assert c.deficit == 3  # 2 + 1, not 2

    def test_signal_weight_prefix_matching(self) -> None:
        assert _signal_weight("derives-from-non-accepted-adr:ADR-0015=x") == 3
        assert _signal_weight("status=proposed") == 2
        assert _signal_weight("cites-superseded:ADR-0015") == 2
        assert _signal_weight("named-in-learnings") == 1
        assert _signal_weight("some-unknown-signal") == 1  # default


class TestProblemWordScan:
    def test_captures_four_digit_adr_id(self) -> None:
        """A 4-digit ADR id near a problem word must be flagged. A 2-digit-only
        id pattern would never match ADR-NNNN, leaving the ADR
        named-in-learnings signal permanently dead (the fix's whole point)."""
        text = "ADR-0033 is stale and should be reworked."
        assert "ADR-0033" in _ids_near_problem_words(text)

    def test_captures_spec_id_and_group_prefix(self) -> None:
        text = "CM-15-001 contradicts the codebase."
        hits = _ids_near_problem_words(text)
        assert "CM-15-001" in hits
        assert "CM-15" in hits  # two-segment group prefix also recorded

    def test_no_problem_word_flags_nothing(self) -> None:
        assert (
            _ids_near_problem_words("ADR-0033 is fine; CM-15 works.") == set()
        )


# One worker for the class, so a run builds the inventory once: spread over
# three workers by `--dist loadgroup`, it was built three times (#6855).
@pytest.mark.integration
@pytest.mark.xdist_group("decision_audit_inventory")
class TestBuildInventory:
    def test_real_repo_produces_ranked_candidates(
        self, inventory: list[Candidate]
    ) -> None:
        assert inventory, "inventory should not be empty on the real repo"
        # sorted by score descending
        scores = [c.score for c in inventory]
        assert scores == sorted(scores, reverse=True)
        # every listed candidate has at least one signal
        assert all(c.signals for c in inventory)

    def test_both_artifact_types_present(
        self, inventory: list[Candidate]
    ) -> None:
        kinds = {c.kind for c in inventory}
        assert "adr" in kinds
        assert "spec-group" in kinds

    def test_kind_filter(self, inventory: list[Candidate]) -> None:
        # Derive per-kind views from the shared full inventory rather than
        # rebuilding (each rebuild is ~5s).
        assert {c.kind for c in inventory if c.kind == "adr"} == {"adr"}
        spec_only = build_inventory(kinds=("spec",))
        assert all(c.kind == "spec-group" for c in spec_only)

    def test_known_landmine_surfaces(self, inventory: list[Candidate]) -> None:
        """EMB-04's derivation reaches an ADR that is not accepted.

        The moved-premise signal has to fire for it — the ISSUE-1272 class of
        defect, a group resting on a decision the project has not settled
        (#1993).  This guard was first pinned on CM-22; when ADR-0132 became
        ``accepted``, CM-22's landmine was gone, so the guard moved here, as
        this docstring always said it should.

        Deliberately not pinned to one ADR: the invariant is that *some*
        unsettled decision in the chain is reported, not which.

        Today ``ADR-0130=proposed`` is the chain's only unsettled link, so
        promoting that ADR would turn this red — honestly, the landmine being
        gone rather than the detector broken.  Retarget the guard at another
        group with an unsettled ADR then, rather than weakening the assertion
        or restoring an ``xfail`` marker.  That the signal fires *at all* is
        the next method's subject, so a retarget cannot leave the detector
        itself unguarded in the meantime.
        """
        emb04 = next((c for c in inventory if c.id == "EMB-04"), None)
        assert emb04 is not None
        assert any(
            s.startswith("derives-from-non-accepted-adr")
            for s in emb04.signals
        )

    def test_derives_from_non_accepted_adr_signal_fires(
        self, inventory: list[Candidate]
    ) -> None:
        """The moved-premise signal is emitted by some candidate.

        The sibling above pins it on one group, which rests on one ADR's
        unsettled status.  This one asks only that the signal is live code
        rather than dead config, so retargeting or retiring that guard cannot
        silently leave the detector itself unchecked — the shape #3934 is
        about.
        """
        emitting = [
            c
            for c in inventory
            if any(
                s.startswith("derives-from-non-accepted-adr")
                for s in c.signals
            )
        ]
        assert emitting, (
            "derives-from-non-accepted-adr never fired for any candidate: the"
            " signal is declared and weighted but dead (the ISSUE-1272 class"
            " of defect is no longer detectable at all)"
        )

    def test_cites_superseded_signal_fires(
        self, inventory: list[Candidate]
    ) -> None:
        """The cites-superseded signal must actually be emitted by some
        candidate — it is a declared, weighted signal, not dead config. At
        least one group cites superseded ADR-0015 in its rationale prose."""
        emitting = [
            c
            for c in inventory
            if any(s.startswith("cites-superseded") for s in c.signals)
        ]
        assert emitting, "cites-superseded signal never fired"
