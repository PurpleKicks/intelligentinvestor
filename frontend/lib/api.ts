export const API_BASE = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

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

export type Sector = {
  sector_key: string;
  label: string;
  short_label: string;
  etf_symbol: string | null;
  display_order: number;
  is_active: boolean;
  vertical: string | null;
  companies: number;
  vertical_companies: number;
  classified: number;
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
  metrics?: Record<string, unknown>;
  level?: string;
  level_label?: string | null;
  parent?: string | null;
  sector_key?: string | null;
  label?: string;
  transition_matrix?: Record<string, Record<string, number>> | null;
  empirical_transitions?: {
    counts: Record<string, Record<string, number>>;
    probabilities: Record<string, Record<string, number>>;
  } | null;
  expected_duration_weeks?: Record<string, number | null> | null;
  state_definitions?: Record<string, string> | null;
  drivers_detail?: {
    feature: string;
    z: number;
    favours: string;
    contribution: number;
    value?: number | null;
    purpose?: string | null;
    source?: string | null;
  }[] | null;
  crash_model_note?: string | null;
};

export type Chokepoint = {
  node_id?: string;
  node?: string;
  label?: string;
  depth?: number;
  score?: number;
};

export type ChainRow = {
  anchor_node: string;
  chain_version: string;
  node_count: number;
  edge_count: number;
  max_depth: number;
  top_chokepoints: Chokepoint[] | null;
  single_points: string[] | null;
  countries: string[] | null;
  materials: string[] | null;
  coverage_pct: number | null;
  computed_at: string;
};

export type MethodDetail = {
  label?: string;
  accepted?: boolean;
  median?: number | null;
  peer_count?: number;
  company_input?: number | null;
  input_label?: string;
  value?: number | null;
  formula?: string;
  calculation?: string | null;
  reason?: string | null;
  debt?: number | null;
  cash?: number | null;
  shares?: number | null;
  equity_value?: number | null;
  implied_equity?: number | null;
};

export type PeerObservation = {
  ticker: string | null;
  name: string | null;
  market_cap: number | null;
  enterprise_value: number | null;
  revenue: number | null;
  net_income: number | null;
  fcf: number | null;
  ev_sales: number | null;
  pe: number | null;
  fcf_yield: number | null;
  included: Record<string, boolean>;
};

export type ValuationMetrics = {
  valuation_status?: string;
  valuation_note?: string;
  allowed_methods?: string[];
  methods?: Record<string, number>;
  fair_value_by_method?: Record<string, number>;
  method_details?: Record<string, MethodDetail>;
  peer_medians?: Record<string, number | null>;
  peer_counts?: Record<string, number>;
  peer_members?: PeerObservation[];
  peer_set_method?: string;
  peer_set_count?: number;
  peer_set_note?: string;
  inputs?: Record<string, number | string | null>;
  clinical?: {
    cash: number | null;
    annual_burn: number | null;
    cash_runway_years: number | null;
    revenue_ttm: number | null;
    net_income_ttm: number | null;
    fcf_ttm: number | null;
    enterprise_value: number | null;
    ev_sales: number | null;
    note: string;
  } | null;
  confidence_detail?: {
    value?: number;
    formula?: string;
    accepted_methods?: number;
    peer_count?: number;
  };
  company_ev_sales?: number | null;
  company_pe?: number | null;
  revenue_growth_yoy?: number | null;
  gross_margin?: number | null;
  operating_margin?: number | null;
  cash_runway_years?: number | null;
  [key: string]: unknown;
};

export type GraphExposureNode = {
  node_id: string;
  relation: string;
  chokepoint_score: number;
  dependency_max: number;
  share_pct: number | null;
};

export type GraphExposure = {
  company_id: string;
  ticker: string | null;
  qualified: boolean;
  qualification: string;
  best_chokepoint: number | null;
  best_dependency: number | null;
  nodes: GraphExposureNode[];
  chains: string[];
  computed_at: string;
};

export type QualityFlag = {
  key: string;
  label: string;
  active: boolean;
  detail: string;
  threshold: string;
};

export type CompositeScore = {
  score: number;
  components: Record<string, number>;
  weights: Record<string, number>;
  qualified: boolean;
  note: string;
};

export type Valuation = {
  price?: number | null;
  fair_low: number | null;
  fair_mid: number | null;
  fair_high: number | null;
  ev_sales: number | null;
  pe: number | null;
  fcf_yield: number | null;
  confidence: number | null;
  peer_count: number | null;
  upside: number | null;
  metrics: ValuationMetrics;
  status?: string;
  note?: string;
  method_count?: number;
  methods?: Record<string, number>;
  allowed_methods?: string[];
  peer_set_method?: string;
  peer_set_weak?: boolean;
  trend?: Record<string, number | null> | null;
  reverse_dcf?: {
    implied_growth?: number | null;
    wacc?: number;
    note?: string;
  } | null;
  risk_flags?: QualityFlag[];
  composite?: CompositeScore | null;
  confidence_detail?: {
    value?: number;
    formula?: string;
    accepted_methods?: number;
    peer_count?: number;
    method_agreement?: number | null;
  };
};

export type CompanyRow = {
  company_id: string;
  ticker: string | null;
  name: string;
  archetype: string | null;
  sector_key: string | null;
  market_cap_bucket: string | null;
  price: number | null;
  price_date: string | null;
  market_cap: number | null;
  enterprise_value: number | null;
  total_debt: number | null;
  cash: number | null;
  operating_cash_flow: number | null;
  cash_runway_years: number | null;
  revenue_ttm: number | null;
  revenue_quarter: number | null;
  revenue_growth_yoy: number | null;
  gross_margin: number | null;
  net_margin: number | null;
  fcf: number | null;
  yahoo_url?: string | null;
  graph?: GraphExposure | null;
  valuation?: Valuation;
};

export type ReviewRow = {
  edge_id: number;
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

export type Snapshot = {
  company_id: string;
  cik: string;
  ticker: string | null;
  company: string;
  archetype: string | null;
  market_cap_bucket: string | null;
  as_of: string | null;
  price: number | null;
  price_date: string | null;
  shares: number | null;
  market_cap: number | null;
  cash: number | null;
  debt_current: number | null;
  debt_noncurrent: number | null;
  total_debt: number | null;
  enterprise_value: number | null;
  revenue: number | null;
  revenue_ttm: number | null;
  revenue_annual: number | null;
  revenue_quarter: number | null;
  revenue_growth_yoy: number | null;
  gross_profit: number | null;
  gross_margin: number | null;
  operating_income: number | null;
  operating_margin: number | null;
  net_income: number | null;
  net_income_ttm: number | null;
  net_margin: number | null;
  rnd: number | null;
  rnd_intensity: number | null;
  operating_cash_flow: number | null;
  capex: number | null;
  fcf: number | null;
  eps_diluted: number | null;
  inventory: number | null;
  equity: number | null;
  assets: number | null;
  latest_quarter: { period_end: string; period_type: string; form: string; filed_at: string; value: number } | null;
  latest_annual: { period_end: string; period_type: string; form: string; filed_at: string; value: number } | null;
  forms: string[];
  facts: number;
};

export type FactRow = {
  metric: string;
  value: number | null;
  unit: string;
  period_start: string | null;
  period_end: string;
  period_type: string;
  fiscal_year: number | null;
  fiscal_period: string | null;
  form: string | null;
  filed_at: string;
  source_tag: string;
};

export type PeerMember = {
  company_id: string;
  ticker: string | null;
  name: string;
  archetype: string | null;
  market_cap_usd: number | null;
  rank: number;
};

export type PeerSet = {
  company_id: string;
  as_of: string;
  method: string;
  member_count: number;
  members: PeerMember[];
};

export type GraphNode = {
  node_id: string;
  node_type: string;
  label: string;
  properties: Record<string, unknown>;
  active: boolean;
};

export type GraphEdge = {
  edge_id: number;
  src_node_id: string;
  dst_node_id: string;
  relation: string;
  criticality: number | null;
  share_pct?: number | null;
  confidence: number | null;
  status: string | null;
  extractor: string | null;
  quote: string | null;
  locator: string | null;
  source_url: string | null;
  source_type?: string | null;
  depth?: number | null;
};

export type GraphScore = {
  anchor_node: string;
  chain_version: string;
  chokepoint_score: number | null;
  concentration: number | null;
  substitutability: number | null;
  capacity_tightness: number | null;
  switching_cost: number | null;
  geographic: number | null;
  pricing_power: number | null;
  confidence: number | null;
  dependency_max: number | null;
  dependency_sum: number | null;
  betweenness: number | null;
};

export type RiskObservation = {
  key: string;
  label: string;
  active: boolean;
  detail: string;
  threshold: string;
};

export type SupplierPosition = {
  position_id: number;
  company_id: string;
  node_id: string;
  role: string;
  market_share_pct: number | null;
  share_change_pct: number | null;
  revenue_usd: number | null;
  revenue_period: string | null;
  growth_yoy: number | null;
  share_basis: string;
  as_of: string;
  source_type: string | null;
  source_url: string | null;
  quote: string | null;
  locator: string | null;
  ticker: string | null;
  name: string;
};

export type SupplierCompany = {
  company_id: string;
  ticker: string | null;
  name: string;
  archetype: string | null;
  relation: string;
  share_pct: number | null;
  confidence: number | null;
  source_url: string | null;
  quote: string | null;
  locator: string | null;
  revenue_ttm: number | null;
  revenue_growth_yoy: number | null;
  revenue_share_proxy_pct: number | null;
  listed?: boolean;
  market_share_pct: number | null;
  share_basis: string;
};

export type SupplierGeography = {
  node_id: string;
  label: string;
  share_pct: number;
  criticality: number | null;
  confidence: number | null;
  source_url: string | null;
  quote: string | null;
  locator: string | null;
};

export type SupplierLandscape = {
  node: GraphNode;
  geographies: SupplierGeography[];
  companies: SupplierCompany[];
  positions: SupplierPosition[];
  concentration: {
    top_supplier_share_pct: number | null;
    geography_hhi: number | null;
    company_count: number;
    geography_count: number;
    note: string;
  };
};


export type OversubRule = {
  rule_id: string;
  label: string;
  driver: string;
  weight: number;
  value: number | string | null;
  score: number | null;
  active: boolean;
  threshold: number | string | null;
  direction: string;
  confidence: number;
  note: string;
  source: string;
};

export type OversubDriver = {
  driver_id: string;
  label: string;
  weight: number;
  score: number | null;
  coverage: number;
  rules?: OversubRule[];
};

export type OversubRanked = {
  ticker: string | null;
  name: string | null;
  company_id: string;
  score: number | null;
  band: string | null;
  confidence: number;
  coverage: number;
  low_confidence: boolean;
  qualified: boolean;
  best_chokepoint: number | null;
  drivers: OversubDriver[];
};

export type OversubSummary = {
  sector: string;
  companies: number;
  counts: Record<string, number>;
  ranked: OversubRanked[];
  top: OversubRanked[];
};

export type OversubDetail = OversubRanked & {
  sector_key: string | null;
  drivers: OversubDriver[];
};

export type CompanyDetail = {
  company: {
    company_id: string;
    cik: string;
    ticker: string;
    name: string;
    sector: string | null;
    sector_key?: string | null;
    archetype: string | null;
    market_cap_bucket: string | null;
    sic_description: string | null;
  };
  snapshot: Snapshot | null;
  valuation: (Valuation & Record<string, unknown>) | null;
  facts: FactRow[];
  peers: PeerSet | null;
  peer_members: PeerObservation[] | PeerMember[];
  regime: RegimeRow[];
  risk: {
    observations: RiskObservation[];
    active_count: number;
    note: string;
  };
  graph_node: GraphNode | null;
  graph_edges: GraphEdge[];
  graph_scores: GraphScore[];
  graph_exposure: GraphExposure | null;
  positions: SupplierPosition[];
  chains: { anchor_node: string }[];
  oversubscription: OversubDetail | null;
  pipeline?: PipelineProgram[];
  sec_url: string;
  yahoo_url?: string | null;
};

export type ChainNode = {
  node_id: string;
  node_type: string;
  label: string;
  properties: Record<string, unknown>;
  depth: number | null;
  chokepoint_score: number | null;
  concentration: number | null;
  substitutability: number | null;
  capacity_tightness: number | null;
  switching_cost: number | null;
  geographic: number | null;
  pricing_power: number | null;
  confidence: number | null;
  dependency_max: number | null;
  dependency_sum: number | null;
  betweenness: number | null;
  inputs?: Record<string, unknown> | null;
};

export type ChainDetail = {
  summary: ChainRow & Record<string, unknown>;
  nodes: ChainNode[];
  edges: GraphEdge[];
  view?: string;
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

export type OpportunityResponse = {
  sector: string;
  qualified: CompanyRow[];
  qualified_without_value: CompanyRow[];
  unmapped: CompanyRow[];
  counts: {
    companies: number;
    gated: number;
    qualified: number;
    qualified_without_value: number;
    unmapped: number;
  };
  gate: { rule: string; note: string };
};

export async function loadSectors(): Promise<Sector[]> {
  return get<Sector[]>("/api/sectors");
}

export async function loadOpportunities(sector: string): Promise<OpportunityResponse> {
  return get<OpportunityResponse>(
    `/api/opportunities?sector=${encodeURIComponent(sector)}`,
  );
}

export async function loadSectorDashboard(sector: string) {
  const key = sector === "healthcare" ? "health_care" : sector;
  const [meta, sectors, regime, opportunities] = await Promise.all([
    get<Meta>("/api/meta"),
    get<Sector[]>("/api/sectors"),
    get<RegimeRow[]>(`/api/regime?sector=${encodeURIComponent(key)}`),
    get<OpportunityResponse>(`/api/opportunities?sector=${encodeURIComponent(key)}`),
  ]);
  const current = sectors.find((item) => item.sector_key === key) ?? null;
  const chains = await get<ChainRow[]>(`/api/chains?sector=${encodeURIComponent(key)}`);
  const review =
    current?.vertical === "healthcare"
      ? await get<ReviewRow[]>("/api/review?limit=12")
      : [];
  const oversubscription = await get<OversubSummary>(
    `/api/oversubscription?sector=${encodeURIComponent(key)}`,
  ).catch(() => null);
  const deep =
    current?.vertical === "healthcare"
      ? await get<DeepResponse>("/api/graph/deep?limit=12&min_depth=3")
      : null;
  return { meta, sectors, current, regime, opportunities, chains, review, oversubscription, deep };
}

export type SectorDashboard = Awaited<ReturnType<typeof loadSectorDashboard>>;


export type DeepNode = {
  node_id: string;
  node_type: string | null;
  label: string | null;
  anchor_count: number;
  anchors: string[];
  dependency_sum_x: number;
  dependency_max_x: number;
  best_chokepoint: number;
  max_depth: number;
};

export type DeepResponse = { min_depth: number; nodes: DeepNode[] };

export async function loadGraphDeep(limit = 12, minDepth = 3): Promise<DeepResponse> {
  return get<DeepResponse>(`/api/graph/deep?limit=${limit}&min_depth=${minDepth}`);
}

export async function loadOversubscription(sector: string): Promise<OversubSummary> {
  return get<OversubSummary>(`/api/oversubscription?sector=${encodeURIComponent(sector)}`);
}

export async function loadOversubscriptionDetail(ticker: string): Promise<OversubDetail> {
  return get<OversubDetail>(`/api/oversubscription/${encodeURIComponent(ticker)}`);
}

export async function loadChainsForSector(sector: string): Promise<ChainRow[]> {
  return get<ChainRow[]>(`/api/chains?sector=${encodeURIComponent(sector)}`);
}

export async function loadChains(): Promise<ChainRow[]> {
  return get<ChainRow[]>("/api/chains");
}

export async function loadChain(
  anchor: string,
  view: "dependency" | "full" = "dependency",
): Promise<ChainDetail> {
  return get<ChainDetail>(
    `/api/chains/${encodeURIComponent(anchor)}?view=${view}`,
  );
}

export async function loadNodeSuppliers(nodeId: string): Promise<SupplierLandscape> {
  return get<SupplierLandscape>(
    `/api/nodes/${encodeURIComponent(nodeId)}/suppliers`,
  );
}


export type PortfolioScenario = {
  name: string;
  probability: number;
  target: number;
};

export type PortfolioHolding = {
  ticker: string;
  company_id: string | null;
  name: string | null;
  archetype: string | null;
  sector_key: string | null;
  weight: number;
  composite: number | null;
  components: { v: number | null; o: number | null; c: number | null; r: number | null };
  confidence: number | null;
  price: number | null;
  fair_low: number | null;
  fair_mid: number | null;
  fair_high: number | null;
  ev: {
    scenarios: PortfolioScenario[];
    ev_return: number;
    ev_return_net: number;
    cost_bps: number;
  } | null;
  oversubscription: { score: number | null; band: string | null; coverage: number | null };
  best_chokepoint: number | null;
  best_dependency: number | null;
  thesis_break: string[];
  rationale: string;
};

export type PortfolioPayload = {
  as_of: string;
  registry_version: string;
  cash_weight: number;
  cash_switch_weight: number;
  p_crash_market: number;
  invested_target: number;
  holdings: PortfolioHolding[];
  shadow_holdings?: {
    ticker: string;
    name: string | null;
    weight_at_full_investment: number;
    composite: number | null;
    price: number | null;
    fair_mid: number | null;
  }[];
  excluded: { ticker: string | null; reasons: string[] }[];
  counts: Record<string, number>;
  regime?: Record<string, { growing: number; flat: number; crashing: number }>;
};

export type PortfolioSnapshot = {
  snapshot_id: number;
  as_of: string;
  registry_version: string;
  cash_weight: number;
  payload: PortfolioPayload;
  created_at: string;
};




export type PipelineProgram = {
  ticker: string | null;
  name: string | null;
  nct_id: string;
  intervention_name: string;
  other_names: string[] | null;
  phases: string[] | null;
  overall_status: string | null;
  primary_completion_date: string | null;
  completion_date: string | null;
  enrollment: number | null;
  conditions: string[] | null;
};

export async function loadPipeline(sector = "health_care", limit = 200): Promise<PipelineProgram[]> {
  return get<PipelineProgram[]>(`/api/pipeline?sector=${encodeURIComponent(sector)}&limit=${limit}`);
}


export type RankingEntry = {
  rank: number;
  ticker: string;
  name: string | null;
  archetype: string | null;
  catch_score: number;
  value_ref: number;
  value_source: string;
  price: number;
  value_ratio: number;
  regime_tag: string | null;
  fair_low: number | null;
  fair_mid: number | null;
  confidence: number | null;
  oversub_score: number | null;
  oversub_band: string | null;
  best_chokepoint: number | null;
  graph_qualified: boolean;
  graph_qualification: string | null;
  signal: string | null;
  signal_score: number;
  next_catalyst: { intervention: string; date: string } | null;
};

export type RankingSnapshot = {
  snapshot_id: number;
  as_of: string;
  registry_version: string;
  sector_key: string;
  payload: {
    as_of: string;
    registry_version: string;
    sector_key: string;
    note: string;
    ranked: RankingEntry[];
    unranked: { ticker: string; reason: string }[];
    counts: Record<string, number>;
  };
  created_at: string;
};

export async function loadRanking(sector = "health_care"): Promise<RankingSnapshot> {
  return get<RankingSnapshot>(`/api/ranking?sector=${encodeURIComponent(sector)}`);
}


export type SectorHolding = {
  ticker: string;
  name: string | null;
  archetype: string | null;
  weight: number;
  catch_score: number;
  rank: number;
  value_ratio: number;
  price_at_inception: number;
  value_ref: number;
  value_source: string;
  regime_tag: string | null;
  oversub_score: number | null;
  next_catalyst: { intervention: string; date: string } | null;
};

export type SectorPortfolio = {
  snapshot_id: number;
  as_of: string;
  registry_version: string;
  sector_key: string;
  payload: {
    as_of: string;
    registry_version: string;
    sector_key: string;
    fully_invested: number;
    cash_weight: number;
    holdings: SectorHolding[];
    counts: Record<string, number>;
    note: string;
  };
  performance: {
    inception_date: string;
    latest_price_date: string | null;
    indexed_value_100: number;
    total_return: number;
    annualized_return: number | null;
    days_held: number;
    best_holding: string | null;
    worst_holding: string | null;
    series: { date: string; sleeve_indexed: number; spy_indexed: number | null }[];
    holdings: {
      ticker: string;
      weight: number;
      growth_multiple: number;
      contribution: number;
    }[];
    note: string;
  };
  created_at: string;
};


export type MasterHolding = {
  ticker: string;
  name: string | null;
  sector_key: string;
  weight: number;
  sector_weight: number;
  sleeve_weight: number;
  catch_score: number | null;
  price_at_inception: number | null;
};

export type MasterPortfolio = {
  snapshot_id: number;
  as_of: string;
  registry_version: string;
  cash_weight: number;
  payload: {
    as_of: string;
    registry_version: string;
    type: string;
    cash_weight: number;
    cash_switch_weight: number;
    p_crash_market: number;
    sector_weights: Record<string, number>;
    sector_fits: Record<string, number>;
    holdings: MasterHolding[];
    counts: Record<string, number>;
    note: string;
  };
  performance: SectorPortfolio["performance"];
  created_at: string;
};

export async function loadMasterPortfolio(): Promise<MasterPortfolio> {
  return get<MasterPortfolio>("/api/master-portfolio");
}

export async function loadSectorPortfolio(sector = "health_care"): Promise<SectorPortfolio> {
  return get<SectorPortfolio>(`/api/sector-portfolio?sector=${encodeURIComponent(sector)}`);
}

export async function loadPortfolio(): Promise<PortfolioSnapshot> {
  return get<PortfolioSnapshot>("/api/portfolio");
}

export async function loadCompany(ticker: string): Promise<CompanyDetail> {
  return get<CompanyDetail>(`/api/companies/${encodeURIComponent(ticker)}`);
}

export async function reviewEdge(
  edgeId: number,
  action: "accept" | "reject",
): Promise<{ edge_id: number; status: string; changed: number; next: string }> {
  const response = await fetch(`${API_BASE}/api/review/${edgeId}/${action}`, {
    method: "POST",
  });
  if (!response.ok) {
    const detail = await response.text();
    throw new Error(`${action} ${edgeId}: ${response.status} ${detail}`);
  }
  return (await response.json()) as {
    edge_id: number;
    status: string;
    changed: number;
    next: string;
  };
}

export function money(value: number | null | undefined, digits = 1): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return "—";
  const sign = value < 0 ? "-" : "";
  const abs = Math.abs(value);
  if (abs >= 1e12) return `${sign}$${(abs / 1e12).toFixed(digits)}T`;
  if (abs >= 1e9) return `${sign}$${(abs / 1e9).toFixed(digits)}B`;
  if (abs >= 1e6) return `${sign}$${(abs / 1e6).toFixed(digits)}M`;
  if (abs >= 1e3) return `${sign}$${(abs / 1e3).toFixed(digits)}K`;
  return `${sign}$${abs.toFixed(2)}`;
}

export function price(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return "—";
  const sign = value < 0 ? "-" : "";
  return `${sign}$${Math.abs(value).toLocaleString("en-US", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;
}

export function percent(value: number | null | undefined, digits = 1): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return "—";
  return `${(value * 100).toFixed(digits)}%`;
}

/** For values already expressed as 0–100 (market shares, geography shares). */
export function signedPercent(value: number | null | undefined, digits = 1): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return "\u2014";
  return `${value >= 0 ? "+" : ""}${(value * 100).toFixed(digits)}%`;
}

export function sharePercent(value: number | null | undefined, digits = 1): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return "—";
  return `${value.toFixed(digits)}%`;
}

export function number(value: number | null | undefined, digits = 2): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return "—";
  return value.toFixed(digits);
}

export function years(value: number | null | undefined, digits = 2): string {
  const text = number(value, digits);
  return text === "—" ? text : `${text}y`;
}

export function multiple(value: number | null | undefined, digits = 2): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return "—";
  return `${value.toFixed(digits)}x`;
}

export function shortDate(value: string | null | undefined): string {
  if (!value) return "—";
  return value.slice(0, 10);
}

export function title(value: string | null | undefined): string {
  if (!value) return "—";
  return value.replaceAll("_", " ");
}
