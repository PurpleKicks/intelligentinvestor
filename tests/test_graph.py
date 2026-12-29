"""Graph unit tests: scoring, dependency weights, traversal direction, seed loading.

These tests are database-free. They exercise the pure functions so a broken graph
computation is caught before any Postgres round-trip.
"""

from __future__ import annotations

import pytest

from ii.graph import RELATIONS, Edge, Evidence, Node, scoring, seed, store
from ii.graph import traversal as T
from ii.graph.discover import promotable_clusters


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


# ---------------------------------------------------------------- breakthrough platforms (Phase 3b)


def test_unblocks_is_a_backward_upstream_hop() -> None:
    assert T._direction("unblocks") == "backward"
    unblocks = _edge(7, "platform:mrna_lnp", "product:mrna_vaccine", "unblocks")
    # Walking upstream from the enabled product reaches the platform.
    assert T._hop(unblocks, "backward") == ("product:mrna_vaccine", "platform:mrna_lnp")


def test_path_weights_flow_through_platform_to_its_inputs() -> None:
    edges = [
        (_edge(1, "anchor", "product:vaccine", "treats", 1.0), 1),
        (_edge(2, "platform:mrna_lnp", "product:vaccine", "unblocks", 1.0), 2),
        (_edge(3, "platform:mrna_lnp", "component:lipid", "uses_input", 0.9), 3),
    ]
    trav = _traversal(
        {"anchor": 0, "product:vaccine": 1, "platform:mrna_lnp": 2, "component:lipid": 3},
        edges,
        {1: "forward", 2: "backward", 3: "forward"},
    )
    dep = T.path_weights(trav)
    assert dep["platform:mrna_lnp"]["dependency_max"] == pytest.approx(1.0)
    assert dep["component:lipid"]["dependency_max"] == pytest.approx(0.9)


def test_deep_aggregate_sums_dependency_across_anchors() -> None:
    from ii.graph.deep import aggregate

    rows = [
        {"node_id": "material:film", "node_type": "material", "label": "Film",
         "anchor_node": "a1", "chokepoint_score": 30.0, "dependency_max": 0.7, "depth": 6},
        {"node_id": "material:film", "node_type": "material", "label": "Film",
         "anchor_node": "a2", "chokepoint_score": 35.0, "dependency_max": 0.6, "depth": 7},
        {"node_id": "material:helium", "node_type": "material", "label": "Helium",
         "anchor_node": "a1", "chokepoint_score": 42.0, "dependency_max": 0.9, "depth": 3},
    ]
    out = aggregate(rows)
    assert out[0]["node_id"] == "material:film"  # cross-anchor sum wins on depth sharing
    assert out[0]["anchor_count"] == 2
    assert out[0]["dependency_sum_x"] == pytest.approx(1.3)
    assert out[0]["best_chokepoint"] == 35.0
    assert out[0]["max_depth"] == 7


@pytest.mark.db
def test_deep_dependencies_surface_shared_packaging_nodes() -> None:
    from ii import db
    from ii.graph.deep import deep_dependencies

    try:
        conn = db.connect()
    except Exception as exc:  # pragma: no cover - environment dependent
        pytest.skip(f"postgres unavailable: {exc}")
    try:
        rows = deep_dependencies(conn, limit=25, min_depth=3)
    finally:
        conn.close()
    assert rows, "expected the unified graph to have deep shared dependencies"
    ids = {r["node_id"] for r in rows}
    # Packaging/single-use nodes are reached by many anchors at depth.
    assert ids & {"component:elastomer_closures", "material:single_use_bags", "material:borosilicate_glass"}
    assert all(r["max_depth"] >= 3 for r in rows)


# ---------------------------------------------------------------- two-view model (Phase 3c)


@pytest.mark.db
def test_platform_root_traversal_walks_down_the_bom() -> None:
    from ii import db
    from ii.graph import traversal as T

    try:
        conn = db.connect()
    except Exception as exc:  # pragma: no cover - environment dependent
        pytest.skip(f"postgres unavailable: {exc}")
    try:
        trav = T.traverse_upstream(conn, "platform:mrna_lnp", max_depth=9)
    finally:
        conn.close()
    nodes = trav["nodes"]
    # Root is the breakthrough; products it unblocks are layer 1 and the
    # decomposition continues below them.
    assert nodes.get("platform:mrna_lnp") == 0
    assert nodes.get("product:mrna_vaccine") == 1
    assert nodes.get("component:ionizable_lipid", 99) >= 2
    assert nodes.get("material:pvdf_membrane", 99) >= 4
    # No demand-framing categories remain in the BOM view.
    assert not any(n.startswith(("anchor_demand:", "indication:")) for n in nodes)


@pytest.mark.db
def test_supplier_landscape_includes_graph_only_suppliers() -> None:
    from ii import db
    from ii.graph import landscape

    try:
        conn = db.connect()
    except Exception as exc:  # pragma: no cover - environment dependent
        pytest.skip(f"postgres unavailable: {exc}")
    try:
        result = landscape.suppliers(conn, "component:elastomer_closures")
    finally:
        conn.close()
    by_name = {c["name"]: c for c in result["companies"]}
    assert any("WEST" in name.upper() for name in by_name)
    datwyler = next((c for c in result["companies"] if "Datwyler" in c["name"]), None)
    assert datwyler is not None
    assert datwyler["listed"] is False
    assert datwyler["share_basis"] == "not_disclosed"


# ---------------------------------------------------------------- discovery (Phase 4H)


def test_discover_label_quality_and_boilerplate() -> None:
    from ii.graph.discover import (
        _label_is_concrete,
        has_supply_signal,
        is_boilerplate,
        normalize_label,
    )

    assert normalize_label("Single-Use Bags") == normalize_label("single use bag")
    assert _label_is_concrete("contract manufacturer") is True
    assert _label_is_concrete("drug substance") is True
    assert _label_is_concrete("factors") is False
    assert _label_is_concrete("development") is False
    assert has_supply_signal("We rely on a single contract manufacturer for supply") is True
    assert has_supply_signal("Our future funding will depend on many factors") is False
    assert is_boilerplate("forward looking statements", "Actual results could differ materially") is True
    assert is_boilerplate("drug substance", "We rely on third parties for drug substance supply") is False


def test_discover_clustering_groups_shared_candidates() -> None:
    from ii.graph.discover import cluster_candidates

    edges = [
        {"src_node_id": "company:AAA", "dst_label": "contract manufacturer", "quote": "rely on a contract manufacturer"},
        {"src_node_id": "company:BBB", "dst_label": "Contract Manufacturers", "quote": "rely on contract manufacturers"},
        {"src_node_id": "company:CCC", "dst_label": "glucose sensors", "quote": "sensors for glucose monitoring"},
    ]
    clusters = cluster_candidates(edges)
    by_candidate = {c["candidate"]: c for c in clusters}
    merged = next(c for c in clusters if c["company_count"] == 2)
    assert set(merged["companies"]) == {"AAA", "BBB"}
    assert any(c["candidate"] == "glucose sensors" for c in clusters)
    _ = by_candidate


def test_promotable_clusters_requires_attachable_and_shared() -> None:
    clusters = [
        {"classification": "attachable", "company_count": 3,
         "best_match": {"node_id": "component:api"}},
        {"classification": "attachable", "company_count": 1,
         "best_match": {"node_id": "component:api"}},
        {"classification": "new_chain_candidate", "company_count": 5,
         "best_match": {"node_id": "component:api"}},
        {"classification": "attachable", "company_count": 2, "best_match": None},
    ]
    picked = promotable_clusters(clusters)
    assert len(picked) == 1
    assert picked[0]["company_count"] == 3
