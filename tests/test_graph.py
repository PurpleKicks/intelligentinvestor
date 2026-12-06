"""Graph unit tests: scoring, dependency weights, traversal direction, seed loading.

These tests are database-free. They exercise the pure functions so a broken graph
computation is caught before any Postgres round-trip.
"""

from __future__ import annotations

import pytest

from ii.graph import RELATIONS, Edge, Evidence, Node, scoring, seed, store
from ii.graph import traversal as T


def _edge(edge_id: int, src: str, dst: str, relation: str, criticality: float = 1.0) -> dict:
    return {
        "edge_id": edge_id,
        "src_node_id": src,
        "dst_node_id": dst,
        "relation": relation,
        "criticality": criticality,
        "confidence": 0.9,
        "status": "published",
    }


def _traversal(nodes: dict[str, int], edges: list[tuple[dict, int]], dirs: dict[int, str]) -> dict:
    return {
        "anchor": next(n for n, d in nodes.items() if d == 0),
        "nodes": nodes,
        "edges": edges,
        "edge_dirs": dirs,
        "max_depth_seen": max(nodes.values()),
        "sccs": [],
        "cycle_edges": [],
    }


# ---------------------------------------------------------------- scoring


def test_chokepoint_score_applies_weights_and_confidence() -> None:
    perfect = {name: 1.0 for name in scoring.CHOKEPOINT_WEIGHTS}
    result = scoring.chokepoint_score(perfect, confidence=1.0)
    assert result["chokepoint_score"] == 100.0

    half = scoring.chokepoint_score(perfect, confidence=0.5)
    assert half["chokepoint_score"] == 50.0


def test_chokepoint_score_clamps_sub_scores_and_is_not_inflated_by_missing_data() -> None:
    result = scoring.chokepoint_score({"concentration": 3.0}, confidence=1.0)
    assert result["sub_scores"]["concentration"] == 1.0
    # Everything else is absent -> 0, so only the concentration weight contributes.
    assert result["chokepoint_score"] == round(100 * scoring.CHOKEPOINT_WEIGHTS["concentration"], 2)


def test_dependency_metrics_merges_betweenness() -> None:
    dep = {
        "material:x": {"dependency_max": 0.8, "dependency_sum": 0.6, "depth": 2},
    }
    merged = scoring.dependency_metrics(dep, {"material:x": 0.25, "other": 0.9})
    assert merged["material:x"] == {
        "dependency_max": 0.8,
        "dependency_sum": 0.6,
        "betweenness": 0.25,
    }


def test_chain_summary_coverage_and_single_points() -> None:
    nodes = {"anchor": 0, "a": 1, "b": 2}
    chokepoints = {
        "a": {"chokepoint_score": 80.0, "sub_scores": {"concentration": 1.0}},
        "b": {"chokepoint_score": 0.0, "sub_scores": {"concentration": 0.0}},
    }
    summary = scoring.chain_summary("anchor", "1.0.0", nodes, [], chokepoints, 2)
    assert summary["node_count"] == 3
    assert summary["coverage_pct"] == 50.0
    assert [sp["node"] for sp in summary["single_points"]] == ["a"]


# ---------------------------------------------------------------- traversal


def test_direction_and_hop_follow_relation_semantics() -> None:
    assert T._direction("uses_input") == "forward"
    assert T._direction("manufactures") == "backward"
    assert T._direction("competes_with") is None

    consumes = _edge(1, "component:api", "material:resin", "uses_input")
    assert T._hop(consumes, "forward") == ("component:api", "material:resin")

    supplies = _edge(2, "company:LLY", "product:semaglutide", "manufactures")
    # Walking upstream from the product reaches the manufacturer.
    assert T._hop(supplies, "backward") == ("product:semaglutide", "company:LLY")


def test_path_weights_follows_forward_and_backward_hops() -> None:
    edges = [
        (_edge(1, "anchor", "indication", "treats", 1.0), 1),
        (_edge(2, "indication", "material:api", "uses_input", 0.8), 2),
        (_edge(3, "company:LLY", "material:api", "manufactures", 0.9), 3),
    ]
    trav = _traversal(
        {"anchor": 0, "indication": 1, "material:api": 2, "company:LLY": 3},
        edges,
        {1: "forward", 2: "forward", 3: "backward"},
    )
    dep = T.path_weights(trav)

    assert dep["indication"]["dependency_max"] == 1.0
    assert dep["material:api"]["dependency_max"] == pytest.approx(0.8)
    # The manufacturer hangs off the material via a backward hop.
    assert dep["company:LLY"]["dependency_max"] == pytest.approx(0.72)
    assert dep["material:api"]["dependency_sum"] == pytest.approx(0.8 * 0.9**2)


def test_betweenness_counts_shared_shortest_paths() -> None:
    edges = [
        (_edge(1, "anchor", "a", "uses_input"), 1),
        (_edge(2, "anchor", "b", "uses_input"), 1),
        (_edge(3, "a", "c", "uses_input"), 2),
        (_edge(4, "b", "c", "uses_input"), 2),
    ]
    trav = _traversal(
        {"anchor": 0, "a": 1, "b": 1, "c": 2},
        edges,
        {1: "forward", 2: "forward", 3: "forward", 4: "forward"},
    )
    bet = T.betweenness(trav)
    # a and b each carry half of the two anchor->c paths; averaged over all three targets.
    assert bet["a"] == pytest.approx(0.5 / 3, abs=1e-6)
    assert bet["b"] == pytest.approx(0.5 / 3, abs=1e-6)
    assert bet["c"] == 0.0


# ---------------------------------------------------------------- seeds and store


def test_seed_templates_load_and_are_well_formed() -> None:
    names = seed.list_chains()
    assert names, "expected at least one config/graph/*.yaml chain"
    for name in names:
        doc = seed.load_seed(f"{name}.yaml")
        assert doc["chain"]["anchor"]
        node_ids = {n["id"] for n in doc["nodes"]}
        for edge in doc["edges"]:
            assert edge["src"] in node_ids, f"{name}: missing src {edge['src']}"
            assert edge["dst"] in node_ids, f"{name}: missing dst {edge['dst']}"
            assert edge["relation"] in RELATIONS


def test_store_validation_rejects_bad_nodes_and_edges() -> None:
    with pytest.raises(ValueError):
        store._validate_node(Node("x", "not_a_type", "X"))
    with pytest.raises(ValueError):
        store._validate_edge(
            Edge(None, "a", "b", "not_a_relation", 1.0, evidence_id="ev")
        )
    with pytest.raises(ValueError):
        store._validate_edge(Edge(None, "a", "b", "uses_input", 1.5, evidence_id="ev"))


def test_evidence_id_is_deterministic() -> None:
    ev = Evidence(
        evidence_id="a->b:uses_input",
        source_type="hand_authored",
        source_url="https://example.com",
        quote="A uses B.",
        locator="test",
    )
    assert ev.evidence_id == "a->b:uses_input"
