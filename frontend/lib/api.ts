const API_BASE = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export type Meta = {
  version: string;
  counts: {
    companies: number;
    fundamental_rows: number;
    valuations: number;
    price_rows: number;
    price_symbols: number;
    latest_price: string | null;
    graph_nodes: number;
    graph_edges: number;
    review_edges: number;
    source_documents: number;
    valuation_as_of: string | null;
  };
  filings: { form: string; filings: number }[];
  sources: Record<string, string>;
};

export type RegimeRow = {
  entity: string;
  as_of: string;
  model_version: string;
  state: string;
  prob_growing: number | null;
  prob_flat: number | null;
  prob_crashing: number | null;
  crash_prob: number | null;
  drivers: Record<string, number> | null;
};

export type ChainRow = {
  anchor_node: string;
  chain_version: string;
  node_count: number;
  edge_count: number;
  max_depth: number;
  top_chokepoints: { node_id?: string; label?: string; score?: number }[] | null;
  single_points: string[] | null;
  countries: string[] | null;
  materials: string[] | null;
  coverage_pct: number | null;
  computed_at: string;
};

export type Valuation = {
  fair_low: number | null;
  fair_mid: number | null;
  fair_high: number | null;
  ev_sales: number | null;
  pe: number | null;
  fcf_yield: number | null;
  confidence: number | null;
  peer_count: number | null;
  upside: number | null;
  metrics: Record<string, unknown>;
};

export type CompanyRow = {
  company_id: string;
  ticker: string | null;
  name: string;
  archetype: string | null;
  market_cap_bucket: string | null;
  price: number | null;
  price_date: string | null;
  market_cap: number | null;
  revenue_ttm: number | null;
  revenue_quarter: number | null;
  revenue_growth_yoy: number | null;
  gross_margin: number | null;
  net_margin: number | null;
  fcf: number | null;
  valuation?: Valuation;
};

export type ReviewRow = {
  edge_id: string;
  src_node_id: string;
  dst_node_id: string;
  relation: string;
  criticality: number | null;
  confidence: number | null;
  extractor: string | null;
  created_at: string;
  quote: string | null;
  locator: string | null;
  source_url: string | null;
  source_type: string | null;
};

async function get<T>(path: string): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, { cache: "no-store" });
  if (!response.ok) {
    throw new Error(`${path}: ${response.status} ${response.statusText}`);
  }
  return (await response.json()) as T;
}

export async function loadDashboard() {
  const [meta, regime, chains, companies, review] = await Promise.all([
    get<Meta>("/api/meta"),
    get<RegimeRow[]>("/api/regime"),
    get<ChainRow[]>("/api/chains"),
    get<CompanyRow[]>("/api/companies"),
    get<ReviewRow[]>("/api/review?limit=12"),
  ]);
  return { meta, regime, chains, companies, review };
}

export type Dashboard = Awaited<ReturnType<typeof loadDashboard>>;

export function money(value: number | null | undefined, digits = 1): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return "—";
  const abs = Math.abs(value);
  if (abs >= 1e12) return `$${(value / 1e12).toFixed(digits)}T`;
  if (abs >= 1e9) return `$${(value / 1e9).toFixed(digits)}B`;
  if (abs >= 1e6) return `$${(value / 1e6).toFixed(digits)}M`;
  if (abs >= 1e3) return `$${(value / 1e3).toFixed(digits)}K`;
  return `$${value.toFixed(2)}`;
}

export function percent(value: number | null | undefined, digits = 1): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return "—";
  return `${(value * 100).toFixed(digits)}%`;
}

export function number(value: number | null | undefined, digits = 2): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return "—";
  return value.toFixed(digits);
}

export function shortDate(value: string | null | undefined): string {
  if (!value) return "—";
  return value.slice(0, 10);
}

export function title(value: string | null | undefined): string {
  if (!value) return "—";
  return value.replaceAll("_", " ");
}
