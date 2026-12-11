"use client";

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";

import {
  loadChain,
  loadNodeSuppliers,
  money,
  number,
  percent,
  sharePercent,
  shortDate,
  title,
  type ChainDetail,
  type ChainNode,
  type ChainRow,
  type GraphEdge,
  type SupplierLandscape,
} from "@/lib/api";

const NODE_W = 190;
const NODE_H = 58;
const GAP_X = 92;
const GAP_Y = 16;
const PAD = 28;

const COLORS: Record<string, { fill: string; stroke: string; ink: string }> = {
  anchor_demand: { fill: "#eef2ff", stroke: "#4f46e5", ink: "#312e81" },
  product: { fill: "#fdf2f8", stroke: "#be185d", ink: "#831843" },
  component: { fill: "#f0fdf4", stroke: "#15803d", ink: "#14532d" },
  material: { fill: "#fff7ed", stroke: "#c2410c", ink: "#7c2d12" },
  company: { fill: "#eff6ff", stroke: "#1d4ed8", ink: "#1e3a8a" },
  geography: { fill: "#fefce8", stroke: "#a16207", ink: "#713f12" },
  regulation: { fill: "#faf5ff", stroke: "#7e22ce", ink: "#581c87" },
  channel: { fill: "#f0f9ff", stroke: "#0369a1", ink: "#0c4a6e" },
  platform: { fill: "#fef3c7", stroke: "#b45309", ink: "#78350f" },
  equipment: { fill: "#ecfeff", stroke: "#0e7490", ink: "#155e75" },
  service: { fill: "#f5f3ff", stroke: "#6d28d9", ink: "#4c1d95" },
  indication: { fill: "#fff1f2", stroke: "#be123c", ink: "#881337" },
};

function colors(type: string) {
  return COLORS[type] ?? { fill: "#f8fafc", stroke: "#64748b", ink: "#334155" };
}

function shortId(value: string): string {
  return value.replace(/^[a-z_]+:/, "").replaceAll("_", " ");
}

function truncate(value: string, limit: number): string {
  return value.length > limit ? `${value.slice(0, limit - 1)}…` : value;
}

type Position = { x: number; y: number; node: ChainNode };

function layoutNodes(nodes: ChainNode[]): {
  positions: Map<string, Position>;
  width: number;
  height: number;
} {
  const groups = new Map<number, ChainNode[]>();
  for (const node of nodes) {
    const depth = node.depth ?? 0;
    const bucket = groups.get(depth) ?? [];
    bucket.push(node);
    groups.set(depth, bucket);
  }
  const depths = [...groups.keys()].sort((a, b) => a - b);
  for (const depth of depths) {
    groups.get(depth)?.sort((a, b) => {
      const score = (b.chokepoint_score ?? 0) - (a.chokepoint_score ?? 0);
      return score === 0 ? a.node_id.localeCompare(b.node_id) : score;
    });
  }
  const maxRows = Math.max(1, ...[...groups.values()].map((bucket) => bucket.length));
  const width = PAD * 2 + depths.length * NODE_W + Math.max(0, depths.length - 1) * GAP_X;
  const height = PAD * 2 + maxRows * NODE_H + Math.max(0, maxRows - 1) * GAP_Y;
  const positions = new Map<string, Position>();
  depths.forEach((depth, column) => {
    const bucket = groups.get(depth) ?? [];
    const x = PAD + column * (NODE_W + GAP_X);
    bucket.forEach((node, row) => {
      positions.set(node.node_id, {
        x,
        y: PAD + row * (NODE_H + GAP_Y),
        node,
      });
    });
  });
  return { positions, width, height };
}

function nodeTitle(node: ChainNode): string {
  return node.label || shortId(node.node_id);
}

function scoreTone(score: number | null): string {
  if (score === null) return "ii-graphNodeScore";
  if (score >= 70) return "ii-graphNodeScore ii-graphNodeScoreHigh";
  if (score >= 40) return "ii-graphNodeScore ii-graphNodeScoreMid";
  return "ii-graphNodeScore";
}

function MethodLine({ edge }: { edge: GraphEdge }) {
  return (
    <tr>
      <td className="ii-mono">{edge.relation}</td>
      <td className="ii-mono">
        {shortId(edge.src_node_id)} → {shortId(edge.dst_node_id)}
      </td>
      <td className="ii-num">{percent(edge.criticality, 0)}</td>
      <td className="ii-num">{percent(edge.confidence, 0)}</td>
      <td>
        <span className={`ii-tag ${edge.status === "hypothesis" ? "ii-tagWarn" : ""}`}>
          {edge.status ?? "—"}
        </span>
      </td>
      <td className="ii-mono">{edge.extractor ?? "—"}</td>
      <td className="ii-quote">{edge.quote ?? "No quote recorded."}</td>
      <td className="ii-mono ii-faint">{edge.locator ?? "—"}</td>
    </tr>
  );
}

function SuppliersPanel({ landscape }: { landscape: SupplierLandscape }) {
  const { companies, geographies, positions, concentration } = landscape;
  return (
    <div className="ii-card">
      <div className="ii-cardHead">
        <div>
          <h3>Supplier landscape · {landscape.node.label}</h3>
          <span className="ii-mono ii-faint">
            secondary view: who produces this node, how concentrated they are, and where
          </span>
        </div>
        <span className="ii-tag">
          top share {sharePercent(concentration.top_supplier_share_pct)}
        </span>
      </div>

      <div className="ii-kpiGrid" style={{ padding: "0 18px" }}>
        <div className="ii-kpi">
          <span>top supplier</span>
          <strong>{sharePercent(concentration.top_supplier_share_pct)}</strong>
        </div>
        <div className="ii-kpi">
          <span>geography HHI</span>
          <strong>{number(concentration.geography_hhi, 3)}</strong>
        </div>
        <div className="ii-kpi">
          <span>companies mapped</span>
          <strong>{concentration.company_count}</strong>
        </div>
        <div className="ii-kpi">
          <span>countries</span>
          <strong>{concentration.geography_count}</strong>
        </div>
      </div>

      <div className="ii-graphSplit">
        <div className="ii-tableWrap" style={{ border: 0 }}>
          <div className="ii-subhead">Producers and market position</div>
          <table className="ii-table">
            <thead>
              <tr>
                <th>Ticker</th>
                <th>Company</th>
                <th>Role</th>
                <th className="ii-num">Market share</th>
                <th className="ii-num">Revenue share proxy</th>
                <th className="ii-num">Growth YoY</th>
                <th>Basis</th>
              </tr>
            </thead>
            <tbody>
              {companies.map((company) => (
                <tr key={company.company_id}>
                  <td className="ii-ticker">
                    {company.ticker && company.listed !== false ? (
                      <a
                        className="ii-link"
                        href={`https://finance.yahoo.com/quote/${company.ticker}`}
                        target="_blank"
                        rel="noreferrer"
                      >
                        {company.ticker} ↗
                      </a>
                    ) : (
                      company.ticker ?? "—"
                    )}
                  </td>
                  <td className="ii-companyName">
                    {company.ticker && company.listed !== false ? (
                      <Link className="ii-linkMuted" href={`/company/${company.ticker}`}>
                        {company.name}
                      </Link>
                    ) : (
                      company.name
                    )}
                  </td>
                  <td className="ii-mono">{company.relation}</td>
                  <td className="ii-num">{sharePercent(company.market_share_pct)}</td>
                  <td className="ii-num">{sharePercent(company.revenue_share_proxy_pct)}</td>
                  <td className="ii-num">{percent(company.revenue_growth_yoy)}</td>
                  <td className="ii-mono ii-small ii-faint">{title(company.share_basis)}</td>
                </tr>
              ))}
              {companies.length === 0 &&
                positions.map((position) => (
                  <tr key={position.position_id}>
                    <td className="ii-ticker">
                      <a
                        className="ii-link"
                        href={`https://finance.yahoo.com/quote/${position.ticker}`}
                        target="_blank"
                        rel="noreferrer"
                      >
                        {position.ticker ?? "—"} ↗
                      </a>
                    </td>
                    <td className="ii-companyName">{position.name}</td>
                    <td className="ii-mono">{position.role}</td>
                    <td className="ii-num">{sharePercent(position.market_share_pct)}</td>
                    <td className="ii-num">—</td>
                    <td className="ii-num">{percent(position.growth_yoy)}</td>
                    <td className="ii-mono ii-small ii-faint">{title(position.share_basis)}</td>
                  </tr>
                ))}
            </tbody>
          </table>
          {companies.length === 0 && positions.length === 0 && (
            <div className="ii-empty">
              No company producer is mapped to this node yet. The geography shares can still be
              real, cited evidence.
            </div>
          )}
        </div>

        <div className="ii-tableWrap" style={{ border: 0 }}>
          <div className="ii-subhead">Geography of supply</div>
          <table className="ii-table">
            <thead>
              <tr>
                <th>Country</th>
                <th className="ii-num">Share</th>
                <th className="ii-num">Confidence</th>
              </tr>
            </thead>
            <tbody>
              {geographies.map((item) => (
                <tr key={item.node_id}>
                  <td>{item.label}</td>
                  <td className="ii-num">{sharePercent(item.share_pct)}</td>
                  <td className="ii-num">{percent(item.confidence, 0)}</td>
                </tr>
              ))}
              {geographies.length === 0 && (
                <tr>
                  <td colSpan={3} className="ii-empty">
                    No cited country shares for this node.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>

      <p className="ii-note" style={{ padding: "0 18px 18px" }}>
        {concentration.note} {money(companies[0]?.revenue_ttm ?? null, 1)} is the largest mapped
        producer revenue in this view, not a market-size estimate.
      </p>
    </div>
  );
}

export default function GraphExplorer({
  chains,
  initialAnchor,
}: {
  chains: ChainRow[];
  initialAnchor?: string;
}) {
  const firstAnchor = chains[0]?.anchor_node ?? "";
  const [anchor, setAnchor] = useState(
    initialAnchor && chains.some((chain) => chain.anchor_node === initialAnchor)
      ? initialAnchor
      : firstAnchor,
  );
  const [data, setData] = useState<ChainDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [selected, setSelected] = useState<string | null>(null);
  const [view, setView] = useState<"dependency" | "full">("dependency");
  const [suppliers, setSuppliers] = useState<SupplierLandscape | null>(null);
  const [supplierError, setSupplierError] = useState<string | null>(null);

  useEffect(() => {
    if (!anchor) return;
    let cancelled = false;
    loadChain(anchor, view)
      .then((result) => {
        if (!cancelled) {
          setData(result);
          setLoading(false);
        }
      })
      .catch((cause: unknown) => {
        if (!cancelled) {
          setError(cause instanceof Error ? cause.message : "unknown error");
          setLoading(false);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [anchor, view]);

  useEffect(() => {
    if (!selected) {
      setSuppliers(null);
      return;
    }
    const node = data?.nodes.find((item) => item.node_id === selected);
    if (!node || node.node_type === "company" || node.node_type === "geography") {
      setSuppliers(null);
      return;
    }
    let cancelled = false;
    setSupplierError(null);
    loadNodeSuppliers(selected)
      .then((result) => {
        if (!cancelled) setSuppliers(result);
      })
      .catch((cause: unknown) => {
        if (!cancelled) {
          setSuppliers(null);
          setSupplierError(cause instanceof Error ? cause.message : "unknown error");
        }
      });
    return () => {
      cancelled = true;
    };
  }, [selected, data]);

  function chooseAnchor(next: string) {
    if (next === anchor) return;
    setAnchor(next);
    setData(null);
    setError(null);
    setSelected(null);
    setLoading(true);
  }

  const layout = useMemo(
    () => (data ? layoutNodes(data.nodes) : { positions: new Map(), width: 0, height: 0 }),
    [data],
  );
  const selectedNode = data?.nodes.find((node) => node.node_id === selected) ?? null;
  const selectedEdges =
    data?.edges.filter(
      (edge) => edge.src_node_id === selected || edge.dst_node_id === selected,
    ) ?? [];

  return (
    <div className="ii-graphExplorer">
      <div className="ii-chainTabs" role="tablist" aria-label="Supply chains">
        {chains.map((chain) => (
          <button
            key={chain.anchor_node}
            type="button"
            role="tab"
            aria-selected={chain.anchor_node === anchor}
            className={`ii-chainTab ${chain.anchor_node === anchor ? "ii-chainTabActive" : ""}`}
            onClick={() => chooseAnchor(chain.anchor_node)}
          >
            {shortId(chain.anchor_node)}
            <span>{chain.node_count} nodes</span>
          </button>
        ))}
      </div>

      {error && (
        <div className="ii-card ii-empty">
          Could not load the chain. Start the API on port 8000. <code>{error}</code>
        </div>
      )}

      {loading && <div className="ii-card ii-empty">Loading chain…</div>}

      {data && !loading && (
        <>
          <div className="ii-graphMeta">
            <div>
              <div className="ii-sectionEyebrow">{data.summary.chain_version}</div>
              <h2 className="ii-sectionTitle">{shortId(data.summary.anchor_node)}</h2>
            </div>
            <div className="ii-graphStats">
              <span>
                nodes <strong>{data.summary.node_count}</strong>
              </span>
              <span>
                edges <strong>{data.summary.edge_count}</strong>
              </span>
              <span>
                depth <strong>{data.summary.max_depth}</strong>
              </span>
              <span>
                coverage <strong>{data.summary.coverage_pct ?? "—"}%</strong>
              </span>
              <span>computed {shortDate(data.summary.computed_at)}</span>
            </div>
          </div>

          <div className="ii-graphLegend" style={{ justifyContent: "space-between" }}>
            <span className="ii-graphLegendItem">
              <span className="ii-mono ii-faint">view</span>
              <button
                type="button"
                className={`ii-chainTab ${view === "dependency" ? "ii-chainTabActive" : ""}`}
                onClick={() => {
                  setView("dependency");
                  setSelected(null);
                }}
              >
                Bill of materials
              </button>
              <button
                type="button"
                className={`ii-chainTab ${view === "full" ? "ii-chainTabActive" : ""}`}
                onClick={() => setView("full")}
              >
                With suppliers
              </button>
            </span>
            <span className="ii-graphLegendItem">
              {[
                "platform",
                "product",
                "component",
                "material",
                "equipment",
                "service",
                ...(view === "full" ? ["company", "geography"] : []),
              ].map((type) => (
                <span key={type} className="ii-graphLegendItem">
                  <i style={{ background: colors(type).stroke }} />
                  {title(type)}
                </span>
              ))}
              <span className="ii-graphLegendItem">
                <i className="ii-graphLegendHigh" />
                chokepoint ≥ 70
              </span>
            </span>
          </div>

          <div className="ii-graphCanvas">
            <svg
              className="ii-graphSvg"
              viewBox={`0 0 ${Math.max(layout.width, 320)} ${Math.max(layout.height, 220)}`}
              role="img"
              aria-label={`Supply-chain graph for ${shortId(data.summary.anchor_node)}`}
            >
              <defs>
                <marker
                  id="ii-arrow"
                  viewBox="0 0 10 10"
                  refX="8"
                  refY="5"
                  markerWidth="6"
                  markerHeight="6"
                  orient="auto-start-reverse"
                >
                  <path d="M 0 0 L 10 5 L 0 10 z" fill="#94a3b8" />
                </marker>
              </defs>

              {data.edges.map((edge) => {
                const source = layout.positions.get(edge.src_node_id);
                const target = layout.positions.get(edge.dst_node_id);
                if (!source || !target) return null;
                const x1 = source.x + NODE_W;
                const y1 = source.y + NODE_H / 2;
                const x2 = target.x;
                const y2 = target.y + NODE_H / 2;
                const mid = (x1 + x2) / 2;
                const path =
                  x2 > x1
                    ? `M ${x1} ${y1} C ${mid} ${y1}, ${mid} ${y2}, ${x2} ${y2}`
                    : `M ${x1} ${y1} C ${x1 + 60} ${y1}, ${x2 - 60} ${y2}, ${x2} ${y2}`;
                return (
                  <g key={edge.edge_id}>
                    <path
                      d={path}
                      fill="none"
                      stroke={edge.status === "hypothesis" ? "#f59e0b" : "#94a3b8"}
                      strokeWidth={edge.status === "hypothesis" ? 1.2 : 1.6}
                      strokeDasharray={edge.status === "hypothesis" ? "5 4" : undefined}
                      markerEnd="url(#ii-arrow)"
                    />
                    <title>
                      {`${edge.src_node_id} ${edge.relation} ${edge.dst_node_id}`}
                    </title>
                  </g>
                );
              })}

              {[...layout.positions.values()].map(({ x, y, node }) => {
                const scheme = colors(node.node_type);
                const score = node.chokepoint_score ?? 0;
                const active = selected === node.node_id;
                return (
                  <g
                    key={node.node_id}
                    transform={`translate(${x}, ${y})`}
                    className="ii-graphNode"
                    onClick={() => setSelected(node.node_id)}
                    role="button"
                    tabIndex={0}
                    onKeyDown={(event) => {
                      if (event.key === "Enter" || event.key === " ") {
                        setSelected(node.node_id);
                      }
                    }}
                  >
                    <rect
                      width={NODE_W}
                      height={NODE_H}
                      rx={8}
                      fill={scheme.fill}
                      stroke={active ? "#111827" : scheme.stroke}
                      strokeWidth={active ? 2.4 : score >= 70 ? 2.2 : 1.1}
                    />
                    <text x={10} y={19} className="ii-graphNodeLabel" fill={scheme.ink}>
                      {truncate(nodeTitle(node), 26)}
                    </text>
                    <text x={10} y={36} className="ii-graphNodeType" fill={scheme.ink}>
                      {node.node_type}
                    </text>
                    {node.chokepoint_score !== null && (
                      <text x={NODE_W - 10} y={48} textAnchor="end" className={scoreTone(score)}>
                        {score.toFixed(0)}
                      </text>
                    )}
                  </g>
                );
              })}
            </svg>
          </div>

          <div className="ii-graphSplit">
            <div className="ii-card">
              <div className="ii-cardHead">
                <h3>Selected node</h3>
                <span className="ii-mono ii-faint">click a node in the graph</span>
              </div>
              {selectedNode ? (
                <div className="ii-nodeDetail">
                  <div className="ii-nodeDetailHead">
                    <span className={`ii-tag ii-nodeType-${selectedNode.node_type}`}>
                      {selectedNode.node_type}
                    </span>
                    <strong>{nodeTitle(selectedNode)}</strong>
                  </div>
                  <div className="ii-mono ii-faint">{selectedNode.node_id}</div>
                  {selectedNode.node_type === "company" && (
                    <div className="ii-nodeLinks">
                      <a
                        className="ii-link"
                        href={`https://finance.yahoo.com/quote/${selectedNode.node_id
                          .replace(/^company:/, "")
                          .toUpperCase()}`}
                        target="_blank"
                        rel="noreferrer"
                      >
                        Yahoo Finance ↗
                      </a>
                      <Link
                        className="ii-link"
                        href={`/company/${selectedNode.node_id.replace(/^company:/, "")}`}
                      >
                        Open company valuation →
                      </Link>
                    </div>
                  )}
                  {selectedNode.chokepoint_score !== null && (
                    <div className="ii-scoreGrid">
                      {[
                        ["chokepoint", selectedNode.chokepoint_score],
                        ["concentration", selectedNode.concentration],
                        ["substitution", selectedNode.substitutability],
                        ["capacity", selectedNode.capacity_tightness],
                        ["switching", selectedNode.switching_cost],
                        ["geographic", selectedNode.geographic],
                        ["pricing", selectedNode.pricing_power],
                        ["confidence", selectedNode.confidence],
                      ].map(([label, value]) => (
                        <div key={String(label)} className="ii-scoreCell">
                          <span>{label}</span>
                          <strong>
                            {label === "chokepoint"
                              ? sharePercent(value as number | null, 0)
                              : percent(value as number | null, 0)}
                          </strong>
                        </div>
                      ))}
                    </div>
                  )}
                  <pre className="ii-json">
                    {JSON.stringify(selectedNode.properties, null, 2)}
                  </pre>
                  <div className="ii-subhead">Edges touching this node</div>
                  <div className="ii-edgeList">
                    {selectedEdges.map((edge) => (
                      <div key={edge.edge_id} className="ii-edgeItem">
                        <span className="ii-mono">
                          {shortId(edge.src_node_id)} <b>{edge.relation}</b>{" "}
                          {shortId(edge.dst_node_id)}
                        </span>
                        <span className="ii-mono ii-faint">
                          {percent(edge.confidence, 0)} · {edge.status}
                        </span>
                      </div>
                    ))}
                    {selectedEdges.length === 0 && (
                      <span className="ii-faint">No visible edges.</span>
                    )}
                  </div>
                </div>
              ) : (
                <div className="ii-empty">Select a node to inspect its properties and scores.</div>
              )}
            </div>

            <div className="ii-card">
              <div className="ii-cardHead">
                <h3>Chain summary</h3>
                <span className="ii-mono ii-faint">{data.summary.edge_count} edges</span>
              </div>
              <div className="ii-summaryList">
                <div>
                  <span>Top chokepoints</span>
                  <p>
                    {(data.summary.top_chokepoints ?? [])
                      .filter((item) => (item.score ?? 0) > 0)
                      .slice(0, 6)
                      .map((item) => `${item.node ?? item.node_id} (${item.score})`)
                      .join(", ") || "none computed"}
                  </p>
                </div>
                <div>
                  <span>Materials</span>
                  <p>{(data.summary.materials ?? []).map(shortId).join(", ") || "—"}</p>
                </div>
                <div>
                  <span>Countries</span>
                  <p>{(data.summary.countries ?? []).map(shortId).join(", ") || "—"}</p>
                </div>
                <div>
                  <span>Single points</span>
                  <p>{(data.summary.single_points ?? []).map(shortId).join(", ") || "none"}</p>
                </div>
              </div>
            </div>
          </div>

          {suppliers && <SuppliersPanel landscape={suppliers} />}
          {supplierError && (
            <div className="ii-card ii-empty">
              Could not load the supplier landscape: <code>{supplierError}</code>
            </div>
          )}

          <div className="ii-card ii-tableWrap">
            <div className="ii-cardHead">
              <h3>Edge evidence</h3>
              <span className="ii-mono ii-faint">
                hypothesis edges are excluded from scores
              </span>
            </div>
            <table className="ii-table ii-tableWide">
              <thead>
                <tr>
                  <th>Relation</th>
                  <th>Edge</th>
                  <th className="ii-num">Criticality</th>
                  <th className="ii-num">Confidence</th>
                  <th>Status</th>
                  <th>Extractor</th>
                  <th>Quote</th>
                  <th>Locator</th>
                </tr>
              </thead>
              <tbody>
                {data.edges.map((edge) => (
                  <MethodLine key={edge.edge_id} edge={edge} />
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}

      {!error && !loading && !data && (
        <div className="ii-card ii-empty">No chain data yet.</div>
      )}
    </div>
  );
}
