"""Oversubscription scorecard: demand vs capacity, rule by rule.

Reads the registry in ``config/oversubscribed.yaml`` and scores each company in
a sector by assembling evidence from the graph, positions, valuation and regime
tables. Missing data yields ``null`` plus lower confidence — never a silent
zero.

The composite is 0-100:

```
score = 100 * Σ_driver (driver_weight * Σ_rule (rule_weight * rule_score))
```

where ``rule_score`` is 0-1 derived from the rule's threshold and direction.
Rule evidence is returned so the UI can show "why this fired".
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import yaml

from . import db
from .config import get_settings


@dataclass
class RuleResult:
    rule_id: str
    label: str
    driver: str
    weight: float
    value: Any | None          # raw evidence value
    score: float | None        # 0-1 rule score (None when evidence missing)
    active: bool               # rule fired (passes threshold)
    threshold: Any
    direction: str
    confidence: float
    note: str
    source: str


@dataclass
class DriverResult:
    driver_id: str
    label: str
    weight: float
    score: float | None        # 0-1 (None when no rules had evidence)
    coverage: float = 0.0      # evidenced rule weight / total rule weight
    rules: list[RuleResult] = field(default_factory=list)


@dataclass
class CompanyScore:
    company_id: str
    ticker: str | None
    name: str | None
    sector_key: str | None
    score: float | None        # 0-100 composite (coverage-adjusted)
    band: str | None           # oversubscribed / constrained / balanced / commodity
    confidence: float          # 0-1 overall evidence confidence
    coverage: float = 0.0      # 0-1 share of driver weight with evidence
    low_confidence: bool = False
    graph_evidence: bool = False  # demand/capacity drivers had graph evidence
    drivers: list[DriverResult] = field(default_factory=list)
    qualified: bool = False    # passed the Phase 4 graph gate
    best_chokepoint: float | None = None


def load_config() -> dict[str, Any]:
    path = get_settings().config_dir / "oversubscribed.yaml"
    return yaml.safe_load(path.read_text())


def _direction_score(
    value: Any,
    direction: str,
    threshold: Any = None,
    *,
    lo: float | None = None,
    hi: float | None = None,
) -> float | None:
    """Map a raw value to a 0-1 rule score; None when evidence is missing.

    Numeric rules use an explicit ``lo``/``hi`` calibration band from the
    registry (score 0 at ``lo``, 1 at ``hi``), falling back to a band derived
    from the threshold. Categorical rules compare strings and never touch the
    numeric path.
    """
    if value is None:
        return None
    if direction == "categorical":
        return 1.0 if str(value).strip().lower() == str(threshold).strip().lower() else 0.0
    if direction == "categorical_not":
        return 0.0 if str(value).strip().lower() == str(threshold).strip().lower() else 1.0
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    if lo is None or hi is None:
        thr = float(threshold) if threshold is not None else 0.0
        span = abs(thr) * 0.5 if thr != 0 else 1.0
        lo = thr - span if lo is None else lo
        hi = thr + span if hi is None else hi
    if hi == lo:
        return 1.0 if v >= hi else 0.0
    if direction == "higher":
        return round(max(0.0, min(1.0, (v - lo) / (hi - lo))), 4)
    if direction == "lower":
        return round(max(0.0, min(1.0, (hi - v) / (hi - lo))), 4)
    return None


def _is_active(value: Any, direction: str, threshold: Any, score: float | None) -> bool:
    """Whether a rule 'fired': the raw value meets its stated threshold."""
    if score is None or value is None:
        return False
    if direction == "categorical":
        return str(value).strip().lower() == str(threshold).strip().lower()
    if direction == "categorical_not":
        return str(value).strip().lower() != str(threshold).strip().lower()
    try:
        v = float(value)
        thr = float(threshold)
    except (TypeError, ValueError):
        return score >= 0.5
    if direction == "higher":
        return v >= thr
    if direction == "lower":
        return v <= thr
    return score >= 0.5


def _band(score: float | None, bands: dict[str, Any]) -> str | None:
    if score is None:
        return None
    if score >= float(bands.get("oversubscribed", 70)):
        return "oversubscribed"
    if score >= float(bands.get("constrained", 50)):
        return "constrained"
    if score >= float(bands.get("balanced", 30)):
        return "balanced"
    return "commodity"


def _node_graph_rows(conn, node_ids: list[str]) -> dict[str, dict[str, Any]]:
    """Latest graph_chokepoint row per node (any anchor/version)."""
    if not node_ids:
        return {}
    rows = db.fetch_all(
        conn,
        """
        select distinct on (node_id) node_id, chokepoint_score, concentration,
               substitutability, capacity_tightness, switching_cost, geographic,
               pricing_power, confidence, dependency_max, inputs
          from graph_chokepoint
         where node_id = any(%s)
         order by node_id, computed_at desc, chokepoint_score desc
        """,
        (node_ids,),
    )
    return {row["node_id"]: dict(row) for row in rows}


def _clamp01(value: float | None) -> float | None:
    if value is None:
        return None
    return max(0.0, min(1.0, float(value)))


def build_scores(
    conn,
    sector_key: str,
    *,
    limit: int | None = None,
) -> list[CompanyScore]:
    """Score every company in ``sector_key`` using the oversubscription registry."""
    config = load_config()
    drivers_cfg = config.get("drivers") or []
    rules_cfg = config.get("rules") or []
    bands = config.get("bands") or {}
    driver_order = [d["id"] for d in drivers_cfg]

    # Companies in the sector, joined to valuation + exposure.
    companies = db.fetch_all(
        conn,
        """
        select c.company_id, c.ticker, c.name, c.sector_key,
               c.archetype, c.market_cap_bucket,
               gce.qualified, gce.best_chokepoint, gce.best_dependency, gce.nodes,
               (cv.metrics->>'revenue_growth_yoy')::numeric as revenue_growth_yoy,
               (cv.metrics->>'gross_margin')::numeric as gross_margin,
               (cv.metrics->'trend'->>'growth_vs_peers')::numeric as growth_vs_peers,
               cv.fcf_yield,
               cv.fcf_ttm,
               cv.revenue_ttm
          from company c
          left join graph_company_exposure gce on gce.company_id = c.company_id
          left join company_valuation cv on cv.company_id = c.company_id
         where c.sector_key = %s
         order by c.ticker
        """,
        (sector_key,),
    )

    # Regime snapshots for market and sector.
    regime_rows = db.fetch_all(
        conn,
        """
        select entity, state, crash_prob, prob_growing, prob_flat, prob_crashing
          from regime_snapshot
         where entity in (%s, %s)
         order by created_at desc
        """,
        ("market", "healthcare" if sector_key == "health_care" else sector_key),
    )
    regime_by_entity: dict[str, dict[str, Any]] = {}
    for row in regime_rows:
        # keep the latest per entity
        if row["entity"] not in regime_by_entity:
            regime_by_entity[row["entity"]] = dict(row)

    # Collect all node ids referenced across companies for a batch graph lookup.
    all_node_ids: list[str] = []
    company_node_ids: dict[str, list[str]] = {}
    for company in companies:
        nodes = company.get("nodes") or []
        ids = [n["node_id"] for n in nodes if isinstance(n, dict) and n.get("node_id")]
        company_node_ids[company["company_id"]] = ids
        all_node_ids.extend(ids)
    graph_rows = _node_graph_rows(conn, all_node_ids)
    node_props: dict[str, dict[str, Any]] = {}
    if all_node_ids:
        for row in db.fetch_all(
            conn,
            "select node_id, properties from graph_nodes where node_id = any(%s)",
            (list(set(all_node_ids)),),
        ):
            node_props[row["node_id"]] = dict(row.get("properties") or {})

    # Product positions per company (market share, share change).
    positions = db.fetch_all(
        conn,
        """
        select company_id, max(market_share_pct) as max_market_share_pct,
               max(share_change_pct) as max_share_change_pct,
               count(*) as position_count
          from company_product_position
         where company_id = any(%s)
         group by company_id
        """,
        ([c["company_id"] for c in companies],),
    )
    positions_by_company: dict[str, dict[str, Any]] = {p["company_id"]: dict(p) for p in positions}

    results: list[CompanyScore] = []
    for company in companies:
        cid = company["company_id"]
        nodes = company.get("nodes") or []
        node_ids = company_node_ids.get(cid, [])

        # Aggregate node-level graph evidence (max across exposed nodes).
        node_graph = [graph_rows[nid] for nid in node_ids if nid in graph_rows]

        def max_col(col: str, _graph=node_graph) -> float | None:
            vals = [float(g[col]) for g in _graph if g.get(col) is not None]
            return max(vals) if vals else None

        def measured_max(col: str, _ids=node_ids, _rows=graph_rows, _props=node_props) -> float | None:
            """Max of a sub-score over nodes where it was actually measured.

            Chokepoint computation stores 0 for an unmeasured sub-score, so a
            raw max would treat missing evidence as a real zero. Concentration
            counts as measured when a top-supplier share exists or the analyst
            set the property; the other sub-scores need their node property.
            """
            vals: list[float] = []
            for nid in _ids:
                g = _rows.get(nid)
                if not g or g.get(col) is None:
                    continue
                props = _props.get(nid, {})
                if col == "concentration":
                    inputs = g.get("inputs") or {}
                    if "concentration" not in props and inputs.get("top_supplier_share_pct") is None:
                        continue
                elif col not in props:
                    continue
                vals.append(float(g[col]))
            return max(vals) if vals else None

        def max_input(key: str, _graph=node_graph) -> float | None:
            vals = []
            for g in _graph:
                inputs = g.get("inputs") or {}
                v = inputs.get(key)
                if v is not None:
                    vals.append(float(v))
            return max(vals) if vals else None

        # Resolve each rule's evidence value.
        evidence: dict[str, Any] = {}
        # graph_chokepoint.* (aggregate across exposed nodes)
        evidence["graph_chokepoint.chokepoint_score"] = max_col("chokepoint_score")
        evidence["graph_chokepoint.capacity_tightness"] = measured_max("capacity_tightness")
        evidence["graph_chokepoint.sub_scores.substitutability"] = measured_max("substitutability")
        evidence["graph_chokepoint.sub_scores.concentration"] = measured_max("concentration")
        evidence["graph_chokepoint.sub_scores.pricing_power"] = measured_max("pricing_power")
        evidence["graph_chokepoint.inputs.top_geography_share_pct"] = max_input("top_geography_share_pct")
        # graph_company_exposure
        evidence["graph_company_exposure.best_dependency"] = (
            float(company["best_dependency"]) if company.get("best_dependency") is not None else None
        )
        evidence["graph_company_exposure.best_chokepoint"] = (
            float(company["best_chokepoint"]) if company.get("best_chokepoint") is not None else None
        )
        # company_product_position
        pos = positions_by_company.get(cid, {})
        evidence["company_product_position.market_share_pct"] = (
            float(pos["max_market_share_pct"]) if pos.get("max_market_share_pct") is not None else None
        )
        evidence["company_product_position.share_change_pct"] = (
            float(pos["max_share_change_pct"]) if pos.get("max_share_change_pct") is not None else None
        )
        # company_valuation
        evidence["company_valuation.inputs.gross_margin"] = (
            float(company["gross_margin"]) if company.get("gross_margin") is not None else None
        )
        evidence["company_valuation.fcf_yield"] = (
            float(company["fcf_yield"]) if company.get("fcf_yield") is not None else None
        )
        evidence["valuation.trend.growth_vs_peers"] = (
            float(company["growth_vs_peers"]) if company.get("growth_vs_peers") is not None else None
        )
        # regime
        mkt = regime_by_entity.get("market", {})
        sec = regime_by_entity.get("healthcare" if sector_key == "health_care" else sector_key, {})
        evidence["regime_snapshot.market.state"] = mkt.get("state")
        evidence["regime_snapshot.sector.state"] = sec.get("state")

        # Apply rules.
        driver_results: dict[str, DriverResult] = {}
        for d in drivers_cfg:
            driver_results[d["id"]] = DriverResult(
                driver_id=d["id"], label=d["label"], weight=float(d["weight"]), score=None, rules=[]
            )

        total_rule_weight: dict[str, float] = {did: 0.0 for did in driver_order}
        total_rule_score: dict[str, float] = {did: 0.0 for did in driver_order}
        rule_confidences: list[float] = []

        for r in rules_cfg:
            rid = r["id"]
            did = r["driver"]
            raw_value = evidence.get(r["source"])
            score = _direction_score(
                raw_value,
                r.get("direction"),
                r.get("threshold"),
                lo=float(r["lo"]) if r.get("lo") is not None else None,
                hi=float(r["hi"]) if r.get("hi") is not None else None,
            )
            active = _is_active(raw_value, r.get("direction"), r.get("threshold"), score)
            rule = RuleResult(
                rule_id=rid,
                label=r["label"],
                driver=did,
                weight=float(r["weight"]),
                value=raw_value,
                score=score,
                active=active,
                threshold=r.get("threshold"),
                direction=r.get("direction"),
                confidence=float(r.get("confidence", 0.5)),
                note=r.get("note", ""),
                source=r["source"],
            )
            rule_confidences.append(rule.confidence)
            if score is not None:
                total_rule_weight[did] += rule.weight
                total_rule_score[did] += rule.weight * score
            driver_results[did].rules.append(rule)

        # Driver scores: renormalized within the driver over evidenced rules,
        # with coverage recording how much of the driver had evidence at all.
        driver_scores: dict[str, float | None] = {}
        total_driver_weight = sum(float(d["weight"]) for d in drivers_cfg) or 1.0
        coverage = 0.0
        for d in drivers_cfg:
            did = d["id"]
            dr = driver_results[did]
            full_weight = sum(rule.weight for rule in dr.rules) or 0.0
            evid_weight = sum(rule.weight for rule in dr.rules if rule.score is not None)
            dr.coverage = round(evid_weight / full_weight, 4) if full_weight else 0.0
            driver_scores[did] = (
                round(total_rule_score[did] / total_rule_weight[did], 4)
                if total_rule_weight[did] > 0
                else None
            )
            dr.score = driver_scores[did]
            coverage += float(d["weight"]) * dr.coverage
        coverage = round(coverage / total_driver_weight, 4)

        # Composite: missing drivers contribute 0 and lower coverage/confidence.
        # Never renormalize away missing evidence (that scored unmapped names 100).
        if coverage > 0:
            composite = sum(
                float(d["weight"]) * (driver_scores.get(d["id"]) or 0.0) for d in drivers_cfg
            )
            score = round(100.0 * composite / total_driver_weight, 1)
        else:
            score = None
        graph_evidence = bool(
            driver_scores.get("demand_supply_tension") is not None
            or driver_scores.get("capacity_constraint") is not None
        )
        # Phase 4G convergence rule: without graph evidence a name cannot be
        # labelled oversubscribed/constrained/balanced — its composite is a
        # quality proxy only (pricing/growth drivers), shown unscored.
        band = _band(score, bands) if graph_evidence else None

        active_confs = [
            rule.confidence
            for dr in driver_results.values()
            for rule in dr.rules
            if rule.score is not None
        ]
        mean_conf = sum(active_confs) / len(active_confs) if active_confs else 0.0
        confidence = round(coverage * mean_conf, 2)
        low_confidence = bool(
            not graph_evidence
            or score is None
            or coverage < float(config.get("min_coverage", 0.50))
            or confidence < float(config.get("min_confidence", 0.40))
        )

        results.append(
            CompanyScore(
                company_id=cid,
                ticker=company.get("ticker"),
                name=company.get("name"),
                sector_key=company.get("sector_key"),
                score=score,
                band=band,
                confidence=confidence,
                coverage=coverage,
                low_confidence=low_confidence,
                graph_evidence=graph_evidence,
                drivers=[driver_results[did] for did in driver_order],
                qualified=bool(company.get("qualified")),
                best_chokepoint=(
                    float(company["best_chokepoint"]) if company.get("best_chokepoint") is not None else None
                ),
            )
        )

    results.sort(key=lambda c: (c.score is None, -(c.score or 0)))
    if limit is not None:
        results = results[:limit]
    return results


def _ranked_entry(score: CompanyScore) -> dict[str, Any]:
    return {
        "ticker": score.ticker,
        "name": score.name,
        "company_id": score.company_id,
        "score": score.score,
        "band": score.band,
        "confidence": score.confidence,
        "coverage": score.coverage,
        "low_confidence": score.low_confidence,
        "graph_evidence": score.graph_evidence,
        "qualified": score.qualified,
        "best_chokepoint": score.best_chokepoint,
        "drivers": [
            {
                "driver_id": d.driver_id,
                "label": d.label,
                "weight": d.weight,
                "score": d.score,
                "coverage": d.coverage,
            }
            for d in score.drivers
        ],
    }


def summary(conn, sector_key: str) -> dict[str, Any]:
    scores = build_scores(conn, sector_key)
    counts = {"oversubscribed": 0, "constrained": 0, "balanced": 0, "commodity": 0, "unscored": 0}
    for s in scores:
        if s.band:
            counts[s.band] = counts.get(s.band, 0) + 1
        else:
            counts["unscored"] += 1
    ranked = [_ranked_entry(s) for s in scores]
    return {
        "sector": sector_key,
        "companies": len(scores),
        "counts": counts,
        "ranked": ranked[:25],
        "top": ranked[:10],
    }


def company_detail(conn, ticker: str) -> CompanyScore | None:
    """Full driver/rule breakdown for one ticker (any sector)."""
    row = db.fetch_one(
        conn,
        "select sector_key from company where ticker = %s",
        (ticker.upper(),),
    )
    if not row or not row.get("sector_key"):
        return None
    for score in build_scores(conn, row["sector_key"]):
        if (score.ticker or "").upper() == ticker.upper():
            return score
    return None
