"""Upstream graph traversal: paths, depth, cycle handling, dependency weights.

Edges are authored in natural subject -> object order, so "walk upstream toward raw
materials" follows different relations in different directions (see
``FORWARD_RELATIONS`` / ``BACKWARD_RELATIONS`` in ``graph/__init__.py``):

* forward  (src -> dst): the subject consumes the object  (uses_input, requires_equipment)
* backward (dst -> src): the subject supplies the object   (manufactures, provides_service)

The BFS records every discovered edge with its discovery depth and traversal direction so
the chain is reproducible and path weights can be recomputed without re-deriving direction.

Cycles: strongly connected components are collapsed into super-nodes for DAG metrics; raw
edges are kept and labelled cycle=true.
"""

from __future__ import annotations

from collections import defaultdict, deque
from typing import Any

from .. import db
from . import (
    BACKWARD_RELATIONS,
    DEFAULT_MAX_DEPTH,
    DEPTH_DECAY,
    FORWARD_RELATIONS,
    MAX_DEPTH,
)


def _open_edges(conn) -> list[dict]:
    """All open edges (any relation). Direction is resolved per relation at traversal."""
    return db.fetch_all(
        conn,
        """
        select edge_id, src_node_id, dst_node_id, relation, criticality, confidence, status
          from graph_edges
         where valid_to is null
           and status = 'published'
        """,
    )


def _direction(relation: str) -> str | None:
    """Return 'forward', 'backward', or None if the relation is not a supply edge."""
    if relation in FORWARD_RELATIONS:
        return "forward"
    if relation in BACKWARD_RELATIONS:
        return "backward"
    return None


def _hop(edge: dict, direction: str) -> tuple[str, str]:
    """Return (from_node, to_node) for one upstream hop.

    ``from_node`` is closer to demand; ``to_node`` is closer to raw materials.
    forward  relations move src -> dst;  backward relations move dst -> src.
    """
    if direction == "forward":
        return edge["src_node_id"], edge["dst_node_id"]
    return edge["dst_node_id"], edge["src_node_id"]


def _sccs(nodes: set[str], adj: dict[str, list[str]]) -> list[set[str]]:
    """Tarjan's strongly connected components over the directed graph adj (src -> [dst])."""
    index_counter = [0]
    stack: list[str] = []
    on_stack: set[str] = set()
    indices: dict[str, int] = {}
    lowlink: dict[str, int] = {}
    result: list[set[str]] = []

    def strongconnect(v: str) -> None:
        indices[v] = index_counter[0]
        lowlink[v] = index_counter[0]
        index_counter[0] += 1
        stack.append(v)
        on_stack.add(v)
        for w in adj.get(v, []):
            if w not in indices:
                strongconnect(w)
                lowlink[v] = min(lowlink[v], lowlink[w])
            elif w in on_stack:
                lowlink[v] = min(lowlink[v], indices[w])
        if lowlink[v] == indices[v]:
            component: set[str] = set()
            while True:
                w = stack.pop()
                on_stack.discard(w)
                component.add(w)
                if w == v:
                    break
            result.append(component)

    for v in nodes:
        if v not in indices:
            strongconnect(v)
    return result


def traverse_upstream(
    conn,
    anchor_node: str,
    *,
    max_depth: int = DEFAULT_MAX_DEPTH,
    chain_id: str | None = None,
    chain_version: str | None = None,
    relation_filter: tuple[str, ...] | None = None,
) -> dict[str, Any]:
    """BFS upstream from anchor toward raw materials.

    ``max_depth`` is clamped to MAX_DEPTH (12). Returns a dict with:
      nodes        -> {node_id: minimum depth}
      edges        -> [(edge, depth)]
      edge_dirs    -> {edge_id: 'forward' | 'backward'}
      depth_edges  -> {depth: [edge_id]}
      sccs         -> list of node sets that form cycles
      max_depth_seen -> int
    """
    if max_depth > MAX_DEPTH:
        max_depth = MAX_DEPTH
    if max_depth < 1:
        max_depth = 1

    edges = _open_edges(conn)

    # Platform-root mode (Phase 3c two-view model): when the anchor is a
    # breakthrough platform, the BOM walk starts AT the platform and goes
    # down into what it unblocks; `unblocks` therefore flips to a forward
    # hop (platform -> product). All other relations keep their upstream
    # semantics (uses_input forward, manufactures/supplies backward).
    anchor_row = db.fetch_one(conn, "select node_type from graph_nodes where node_id = %s", (anchor_node,))
    platform_root = bool(anchor_row and anchor_row.get("node_type") == "platform")

    # moves[node] = [(edge, neighbor, direction)] in the upstream direction.
    moves: dict[str, list[tuple[dict, str, str]]] = defaultdict(list)
    for edge in edges:
        if relation_filter and edge["relation"] not in relation_filter:
            continue
        direction = _direction(edge["relation"])
        if direction is None:
            continue
        if platform_root and edge["relation"] == "unblocks":
            direction = "forward"
        from_node, to_node = _hop(edge, direction)
        moves[from_node].append((edge, to_node, direction))

    node_depth: dict[str, int] = {anchor_node: 0}
    discovered: list[tuple[dict, int]] = []
    edge_dirs: dict[int, str] = {}
    queue: deque[tuple[str, int]] = deque([(anchor_node, 0)])
    max_seen = 0

    while queue:
        node, depth = queue.popleft()
        max_seen = max(max_seen, depth)
        if depth >= max_depth:
            continue
        for edge, neighbor, direction in moves.get(node, []):
            new_depth = depth + 1
            if neighbor not in node_depth or new_depth < node_depth[neighbor]:
                node_depth[neighbor] = new_depth
                discovered.append((edge, new_depth))
                edge_dirs.setdefault(edge["edge_id"], direction)
                queue.append((neighbor, new_depth))

    # Cycle detection over the traversal-directed subgraph (downstream -> upstream).
    sub_adj: dict[str, list[str]] = defaultdict(list)
    sub_nodes: set[str] = set(node_depth.keys())
    for edge, _ in discovered:
        from_node, to_node = _hop(edge, edge_dirs[edge["edge_id"]])
        sub_adj[from_node].append(to_node)
        sub_nodes.add(from_node)
        sub_nodes.add(to_node)
    sccs = [c for c in _sccs(sub_nodes, sub_adj) if len(c) > 1]

    depth_edges: dict[int, list[int]] = defaultdict(list)
    cycle_edges: list[int] = []
    for edge, depth in discovered:
        eid = edge["edge_id"]
        depth_edges[depth].append(eid)
        from_node, to_node = _hop(edge, edge_dirs[eid])
        if any(from_node in c and to_node in c for c in sccs):
            cycle_edges.append(eid)

    return {
        "anchor": anchor_node,
        "max_depth": max_depth,
        "max_depth_seen": max_seen,
        "nodes": node_depth,
        "edges": discovered,
        "edge_dirs": edge_dirs,
        "depth_edges": dict(depth_edges),
        "sccs": [sorted(c) for c in sccs],
        "cycle_edges": cycle_edges,
    }


def _parents(traversal: dict[str, Any]) -> dict[str, list[tuple[str, float, int]]]:
    """child_node -> [(parent_node, criticality, depth)] following traversal direction."""
    edge_dirs = traversal["edge_dirs"]
    parents: dict[str, list[tuple[str, float, int]]] = defaultdict(list)
    for edge, depth in traversal["edges"]:
        direction = edge_dirs[edge["edge_id"]]
        from_node, to_node = _hop(edge, direction)
        parents[to_node].append((from_node, float(edge["criticality"]), depth))
    return parents


def path_weights(
    traversal: dict[str, Any],
    anchor_demand_weight: float = 1.0,
) -> dict[str, dict[str, float]]:
    """dependency_max / dependency_sum per node.

    dependency_max(n) = max over paths of product(criticality) * demand_weight
    dependency_sum(n) = sum over paths of product(criticality) * demand_weight * decay^depth
    """
    node_depth = traversal["nodes"]
    parents = _parents(traversal)
    anchor = traversal["anchor"]

    max_path: dict[str, float] = {anchor: anchor_demand_weight}
    sum_path: dict[str, float] = {anchor: anchor_demand_weight}

    # Process nodes in increasing depth so parents are resolved before children.
    for node, _ in sorted(node_depth.items(), key=lambda kv: kv[1]):
        if node == anchor:
            continue
        best = 0.0
        total = 0.0
        for parent, criticality, depth in parents.get(node, []):
            if parent not in max_path:
                continue
            path = max_path[parent] * criticality
            best = max(best, path)
            total += path * (DEPTH_DECAY**depth) * anchor_demand_weight
        max_path[node] = best
        sum_path[node] = total

    return {
        node: {
            "dependency_max": round(max_path.get(node, 0.0), 6),
            "dependency_sum": round(sum_path.get(node, 0.0), 6),
            "depth": node_depth[node],
        }
        for node in node_depth
    }


def betweenness(
    traversal: dict[str, Any],
    targets: list[str] | None = None,
) -> dict[str, float]:
    """Node betweenness: fraction of anchor->target shortest paths passing through the node.

    Unweighted BFS over the traversal-directed graph.
    """
    anchor = traversal["anchor"]
    edge_dirs = traversal["edge_dirs"]
    if targets is None:
        targets = [n for n in traversal["nodes"] if n != anchor]

    # downstream -> upstream adjacency
    adj: dict[str, list[str]] = defaultdict(list)
    for edge, _ in traversal["edges"]:
        from_node, to_node = _hop(edge, edge_dirs[edge["edge_id"]])
        adj[from_node].append(to_node)

    scores: dict[str, float] = {n: 0.0 for n in traversal["nodes"]}

    for target in targets:
        if target == anchor:
            continue
        dist: dict[str, int] = {anchor: 0}
        num_paths: dict[str, float] = {anchor: 1.0}
        parents: dict[str, list[str]] = defaultdict(list)
        queue: deque[str] = deque([anchor])
        while queue:
            v = queue.popleft()
            for w in adj.get(v, []):
                if w not in dist:
                    dist[w] = dist[v] + 1
                    num_paths[w] = num_paths[v]
                    parents[w].append(v)
                    queue.append(w)
                elif dist[w] == dist[v] + 1:
                    num_paths[w] += num_paths[v]
                    parents[w].append(v)
        if target not in dist:
            continue
        target_dist = dist[target]
        in_scope = {n for n, d in dist.items() if d <= target_dist}
        dependency: dict[str, float] = {n: 1.0 for n in in_scope}
        for v in sorted(in_scope, key=lambda n: dist[n], reverse=True):
            for p in parents[v]:
                if p not in in_scope:
                    continue
                dependency[p] += (num_paths[p] / num_paths[v]) * dependency[v]
        for v in in_scope:
            if v not in (anchor, target):
                scores[v] += dependency[v] - 1.0

    total = len(targets)
    return {n: round(s / total, 6) if total else 0.0 for n, s in scores.items()}
