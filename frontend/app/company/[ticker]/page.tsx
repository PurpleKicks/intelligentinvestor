import Link from "next/link";

import SiteNav from "@/components/SiteNav";

import GlossaryTerm from "@/components/GlossaryTerm";

import GlobalSearch from "@/components/GlobalSearch";

import {
  loadCompany,
  money,
  multiple,
  number,
  percent,
  price,
  shortDate,
  title,
  type CompanyDetail,
  type FactRow,
  type MethodDetail,
  type PeerObservation,
  type RegimeRow,
  type RiskObservation,
  years,
} from "@/lib/api";
import "../../dashboard.css";

export const instant = false;

function shortId(value: string): string {
  return value.replace(/^[a-z_]+:/, "").replaceAll("_", " ");
}

function yahooUrl(ticker: string | null | undefined): string {
  return `https://finance.yahoo.com/quote/${(ticker ?? "").toUpperCase()}`;
}

function signed(value: number | null | undefined): { text: string; className: string } {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return { text: "—", className: "" };
  }
  return {
    text: `${value >= 0 ? "+" : ""}${percent(value)}`,
    className: value >= 0 ? "ii-pos" : "ii-neg",
  };
}

function stateClass(state: string): string {
  if (state === "growing") return "ii-state ii-stateGrowing";
  if (state === "crashing") return "ii-state ii-stateCrashing";
  return "ii-state ii-stateFlat";
}

function RegimeCard({ row }: { row: RegimeRow }) {
  const growing = row.prob_growing ?? 0;
  const flat = row.prob_flat ?? 0;
  const crashing = row.prob_crashing ?? 0;
  const total = growing + flat + crashing || 1;
  return (
    <div className="ii-card ii-regimeCard">
      <div className="ii-regimeTop">
        <span className="ii-entity">{row.entity}</span>
        <span className={stateClass(row.state)}>{row.state}</span>
      </div>
      <div className="ii-probBar" aria-hidden="true">
        <span className="ii-probGrowing" style={{ width: `${(growing / total) * 100}%` }} />
        <span className="ii-probFlat" style={{ width: `${(flat / total) * 100}%` }} />
        <span className="ii-probCrashing" style={{ width: `${(crashing / total) * 100}%` }} />
      </div>
      <div className="ii-probLabels">
        <span>grow {percent(growing, 0)}</span>
        <span>flat {percent(flat, 0)}</span>
        <span>crash {percent(crashing, 0)}</span>
      </div>
      <div className="ii-regimeFoot">
        <span>as of {shortDate(row.as_of)}</span>
        <span>crash overlay {percent(row.crash_prob, 0)}</span>
      </div>
    </div>
  );
}

function factValue(fact: FactRow): string {
  if (fact.value === null) return "—";
  if (fact.metric.includes("share")) return number(fact.value, 0);
  if (fact.metric.startsWith("eps")) return number(fact.value, 2);
  return money(fact.value, 2);
}

function MethodRow({ name, detail }: { name: string; detail: MethodDetail }) {
  const accepted = detail.accepted === true;
  return (
    <tr>
      <td>
        <strong>{detail.label ?? name}</strong>
        <div className="ii-faint ii-mono ii-small">{name}</div>
      </td>
      <td>
        <span className={`ii-statusBadge ${accepted ? "ii-statusAccepted" : "ii-statusSkipped"}`}>
          {accepted ? "accepted" : "skipped"}
        </span>
      </td>
      <td className="ii-num">{multiple(detail.median)}</td>
      <td className="ii-num">{detail.peer_count ?? 0}</td>
      <td className="ii-num">{detail.input_label ?? "—"}</td>
      <td className="ii-num">{money(detail.company_input, 1)}</td>
      <td className="ii-num">{price(detail.value)}</td>
      <td className="ii-mono ii-small">
        {detail.calculation ?? detail.reason ?? "No arithmetic recorded."}
        {detail.formula && <div className="ii-faint">{detail.formula}</div>}
      </td>
    </tr>
  );
}

function PeerRow({ peer }: { peer: PeerObservation }) {
  const excluded = Object.entries(peer.included ?? {})
    .filter(([, included]) => !included)
    .map(([method]) => method);
  return (
    <tr>
      <td className="ii-ticker">
        {peer.ticker ? (
          <a className="ii-link" href={yahooUrl(peer.ticker)} target="_blank" rel="noreferrer">
            {peer.ticker} ↗
          </a>
        ) : (
          "—"
        )}
      </td>
      <td className="ii-companyName">{peer.name ?? "—"}</td>
      <td className="ii-num">{money(peer.market_cap, 1)}</td>
      <td className="ii-num">{multiple(peer.ev_sales)}</td>
      <td className="ii-num">{multiple(peer.pe)}</td>
      <td className="ii-num">{percent(peer.fcf_yield, 2)}</td>
      <td className="ii-mono ii-small">
        {excluded.length === 0 ? (
          <span className="ii-pos">all methods</span>
        ) : (
          <span className="ii-faint">excluded: {excluded.join(", ")}</span>
        )}
      </td>
    </tr>
  );
}

function RiskRow({ item }: { item: RiskObservation }) {
  return (
    <div className={`ii-observation ${item.active ? "ii-observationActive" : ""}`}>
      <span className={`ii-observationDot ${item.active ? "ii-observationDotActive" : ""}`} />
      <div>
        <div className="ii-observationHead">
          <strong>{item.label}</strong>
          <span className={item.active ? "ii-neg ii-mono ii-small" : "ii-faint ii-mono ii-small"}>
            {item.active ? "active" : "quiet"}
          </span>
        </div>
        <div className="ii-observationDetail">{item.detail}</div>
        <div className="ii-faint ii-mono ii-small">trigger: {item.threshold}</div>
      </div>
    </div>
  );
}

function ValuationPanel({ data }: { data: CompanyDetail }) {
  const value = data.valuation;
  const metrics = value?.metrics ?? {};
  const methods = Object.entries(metrics.method_details ?? {});
  const clinical = metrics.clinical;
  const confidence = metrics.confidence_detail;
  const upside = signed(value?.upside);

  if (!value) {
    return (
      <div className="ii-card ii-empty">
        No valuation row. Run <code>ii fundamentals build</code>.
      </div>
    );
  }

  return (
    <div className="ii-valuationGrid">
      <div className="ii-card ii-valuationMain">
        <div className="ii-cardHead">
          <div>
            <h3>Peer-multiple valuation</h3>
            <span className="ii-mono ii-faint">{metrics.valuation_note}</span>
          </div>
          <span
            className={`ii-statusBadge ${
              metrics.valuation_status === "clinical_stage"
                ? "ii-statusClinical"
                : metrics.valuation_status === "multiple_range"
                  ? "ii-statusAccepted"
                  : "ii-statusSkipped"
            }`}
          >
            {title(metrics.valuation_status)}
          </span>
        </div>

        <div className="ii-fairGrid">
          <div className="ii-fairCell">
            <span>fair low</span>
            <strong>{money(value.fair_low, 2)}</strong>
          </div>
          <div className="ii-fairCell ii-fairCellMid">
            <span>fair mid</span>
            <strong>{money(value.fair_mid, 2)}</strong>
          </div>
          <div className="ii-fairCell">
            <span>fair high</span>
            <strong>{money(value.fair_high, 2)}</strong>
          </div>
          <div className="ii-fairCell">
            <span>upside</span>
            <strong className={upside.className}>{upside.text}</strong>
          </div>
          <div className="ii-fairCell">
            <span>price</span>
            <strong>{price(value.price)}</strong>
            <small>{shortDate(metrics.inputs?.price_date as string | null)}</small>
          </div>
        </div>

        {(() => {
          const entries = Object.entries(metrics.methods ?? {}).filter(
            (entry): entry is [string, number] => typeof entry[1] === "number" && entry[1] > 0,
          );
          if (metrics.valuation_status !== "multiple_range" || entries.length < 2) return null;
          const low = entries.reduce((a, b) => (a[1] <= b[1] ? a : b));
          const high = entries.reduce((a, b) => (a[1] >= b[1] ? a : b));
          const labelOf = (key: string) =>
            (metrics.method_details?.[key]?.label as string | undefined) ?? key;
          return (
            <p className="ii-note">
              Range = most pessimistic accepted method ({labelOf(low[0])}) to most optimistic (
              {labelOf(high[0])}); mid = median method. A wide range means the methods disagree —
              read the method table below, not just the endpoints.
            </p>
          );
        })()}

        {clinical ? (
          <div className="ii-clinical">
            <div className="ii-sectionEyebrow">clinical stage</div>
            <div className="ii-kpiGrid">
              <div className="ii-kpi">
                <span>cash</span>
                <strong>{money(clinical.cash, 2)}</strong>
              </div>
              <div className="ii-kpi">
                <span>annual burn</span>
                <strong>{money(clinical.annual_burn, 2)}</strong>
              </div>
              <div className="ii-kpi">
                <span>runway</span>
                <strong>{years(clinical.cash_runway_years)}</strong>
              </div>
              <div className="ii-kpi">
                <span>EV / Sales</span>
                <strong>{multiple(clinical.ev_sales, 1)}</strong>
              </div>
            </div>
            <p className="ii-note">{clinical.note}</p>
          </div>
        ) : (
          <div className="ii-tableWrap">
            <table className="ii-table ii-tableWide">
              <thead>
                <tr>
                  <th>Method</th>
                  <th>Status</th>
                  <th className="ii-num">Peer median</th>
                  <th className="ii-num">Peers</th>
                  <th>Input</th>
                  <th className="ii-num">Company input</th>
                  <th className="ii-num">Per share</th>
                  <th>Arithmetic</th>
                </tr>
              </thead>
              <tbody>
                {methods.map(([name, detail]) => (
                  <MethodRow key={name} name={name} detail={detail} />
                ))}
              </tbody>
            </table>
            {methods.length === 0 && (
              <div className="ii-empty">
                No method was evaluated. The allowed methods for this archetype are{" "}
                <code>{metrics.allowed_methods?.join(", ") || "none"}</code>.
              </div>
            )}
          </div>
        )}

        <div className="ii-confidenceBox">
          <div>
            <span className="ii-sectionEyebrow">confidence (not a probability)</span>
            <strong>{percent(value.confidence, 0)}</strong>
          </div>
          <p>
            {confidence?.formula ?? "No confidence formula recorded."} This is a data-coverage
            score, not a probability that the price converges. Accepted methods:{" "}
            {confidence?.accepted_methods ?? 0}; peers: {confidence?.peer_count ?? value.peer_count}.
          </p>
        </div>
      </div>

      <div className="ii-card ii-valuationSide">
        <div className="ii-cardHead">
          <h3>Inputs</h3>
          <span className="ii-mono ii-faint">as of {shortDate(metrics.inputs?.price_date as string | null)}</span>
        </div>
        <div className="ii-detailList">
          {[
            ["price", price(metrics.inputs?.price as number | null)],
            ["shares", number(metrics.inputs?.shares as number | null, 0)],
            ["market cap", money(metrics.inputs?.market_cap as number | null, 2)],
            ["enterprise value", money(metrics.inputs?.enterprise_value as number | null, 2)],
            ["debt", money(metrics.inputs?.total_debt as number | null, 2)],
            ["cash", money(metrics.inputs?.cash as number | null, 2)],
            ["revenue TTM", money(metrics.inputs?.revenue_ttm as number | null, 2)],
            ["net income TTM", money(metrics.inputs?.net_income_ttm as number | null, 2)],
            ["free cash flow TTM", money(metrics.inputs?.fcf_ttm as number | null, 2)],
            ["gross margin", percent(metrics.inputs?.gross_margin as number | null, 2)],
            ["operating margin", percent(metrics.inputs?.operating_margin as number | null, 2)],
            ["revenue growth", percent(metrics.inputs?.revenue_growth_yoy as number | null, 2)],
          ].map(([label, item]) => (
            <div key={label} className="ii-detailRow">
              <span>{label}</span>
              <strong>{item}</strong>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

function PeerPanel({ data }: { data: CompanyDetail }) {
  const metrics = data.valuation?.metrics ?? {};
  const peers = (metrics.peer_members ?? []) as PeerObservation[];
  const set = data.peers;
  return (
    <div className="ii-card ii-tableWrap">
      <div className="ii-cardHead">
        <div>
          <h3>Peer set</h3>
          <span className="ii-mono ii-faint">
            {set?.method ?? metrics.peer_set_method ?? "—"} · {set?.member_count ?? peers.length}{" "}
            members
          </span>
        </div>
        <span className="ii-tag">{metrics.peer_set_note ?? "same archetype"}</span>
      </div>
      <table className="ii-table ii-tableWide">
        <thead>
          <tr>
            <th>Ticker</th>
            <th>Peer</th>
            <th className="ii-num">Market cap</th>
            <th className="ii-num">EV / Sales</th>
            <th className="ii-num">P / E</th>
            <th className="ii-num">FCF yield</th>
            <th>Included in median</th>
          </tr>
        </thead>
        <tbody>
          {peers.map((peer) => (
            <PeerRow key={peer.ticker ?? peer.name} peer={peer} />
          ))}
        </tbody>
      </table>
      {peers.length === 0 && (
        <div className="ii-empty">No peer observations stored. Rebuild valuations.</div>
      )}
    </div>
  );
}

function RiskPanel({ data }: { data: CompanyDetail }) {
  return (
    <div className="ii-riskGrid">
      <div className="ii-grid3">
        {data.regime.map((row) => (
          <RegimeCard key={row.entity} row={row} />
        ))}
      </div>
      <div className="ii-card ii-riskObservations">
        <div className="ii-cardHead">
          <div>
            <h3>Risk stack</h3>
            <span className="ii-mono ii-faint">{data.risk.note}</span>
          </div>
          <span className="ii-tag">{data.risk.active_count} active</span>
        </div>
        {data.risk.observations.map((item) => (
          <RiskRow key={item.key} item={item} />
        ))}
      </div>
    </div>
  );
}


function OversubscriptionPanel({ data }: { data: CompanyDetail }) {
  const detail = data.oversubscription;
  if (!detail) {
    return (
      <div className="ii-card ii-empty">
        No oversubscription score for this company yet. Run the scorecard build
        (<code>ii oversubscription</code>).
      </div>
    );
  }
  const formatValue = (value: number | string | null): string => {
    if (value === null || value === undefined) return "— no evidence";
    return typeof value === "number" ? number(value, 3) : String(value);
  };
  const formatThreshold = (value: number | string | null): string => {
    if (value === null || value === undefined) return "—";
    return typeof value === "number" ? number(value, 3) : String(value);
  };
  return (
    <div className="ii-stack">
      <div className="ii-card">
        <div className="ii-cardHead">
          <div>
            <h3>Oversubscription score</h3>
            <span className="ii-mono ii-faint">
              demand vs capacity · coverage-adjusted composite
            </span>
          </div>
          <span className={detail.low_confidence ? "ii-tagWarn" : "ii-tag"}>
            {detail.score === null ? "unscored" : `${number(detail.score, 1)} · ${title(detail.band)}`}
            {detail.low_confidence ? " · low confidence" : ""}
          </span>
        </div>
        <div className="ii-kpiGrid" style={{ padding: "0 18px" }}>
          <div className="ii-kpi">
            <span>confidence</span>
            <strong>{percent(detail.confidence, 0)}</strong>
          </div>
          <div className="ii-kpi">
            <span>evidence coverage</span>
            <strong>{percent(detail.coverage, 0)}</strong>
          </div>
          <div className="ii-kpi">
            <span>graph gate</span>
            <strong>{detail.qualified ? "qualified" : "not gated"}</strong>
          </div>
          <div className="ii-kpi">
            <span>best chokepoint</span>
            <strong>{number(detail.best_chokepoint, 1)}</strong>
          </div>
        </div>
        <p className="ii-note" style={{ padding: "0 18px 18px" }}>
          Drivers without evidence stay null and contribute 0 to the composite — they are never
          renormalized away. Confidence is coverage × mean rule confidence.
        </p>
      </div>
      {detail.drivers.map((driver) => (
        <div key={driver.driver_id} className="ii-card ii-tableWrap">
          <div className="ii-cardHead">
            <h3>{driver.label}</h3>
            <span className="ii-mono ii-faint">
              score {driver.score === null ? "—" : number(driver.score, 2)} · coverage{" "}
              {percent(driver.coverage, 0)} · weight {percent(driver.weight, 0)}
            </span>
          </div>
          <table className="ii-table">
            <thead>
              <tr>
                <th>Rule</th>
                <th>Evidence</th>
                <th className="ii-num">Value</th>
                <th className="ii-num">Score</th>
                <th className="ii-num">Threshold</th>
                <th>Source</th>
              </tr>
            </thead>
            <tbody>
              {(driver.rules ?? []).map((rule) => (
                <tr key={rule.rule_id}>
                  <td>
                    <span className={rule.active ? "ii-tagWarn" : "ii-tag"}>
                      {rule.active ? "fired" : title(rule.direction)}
                    </span>{" "}
                    {rule.label}
                    <div className="ii-mono ii-faint">{rule.note}</div>
                  </td>
                  <td className="ii-mono">{rule.source}</td>
                  <td className="ii-num">{formatValue(rule.value)}</td>
                  <td className="ii-num">{rule.score === null ? "—" : number(rule.score, 2)}</td>
                  <td className="ii-num">{formatThreshold(rule.threshold)}</td>
                  <td className="ii-mono ii-faint">conf {percent(rule.confidence, 0)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ))}
    </div>
  );
}


type PromiseSummary = {
  signal_stale?: boolean;
  signal_conflict?: boolean;
  signal_checked_as_of?: string | null;
  regime: string;
  promise_low_per_share: number;
  promise_base_per_share: number;
  promise_high_per_share: number;
  acquisition_lens_per_share: number;
  lead_ptrs_base: number | null;
  lead_ptrs_conditional: number | null;
  implied_global_peak_scale: number | null;
  financing_haircut: number;
};

type RnpvProgram = {
  nct_id: string | null;
  intervention: string | null;
  phase: number;
  ptrs: number;
  peak_sales_usd: number;
  unrisked_npv_usd: number;
  rnpv_usd: number;
  launch_year: number;
};

type RnpvSummary = {
  programs: RnpvProgram[];
  per_share: number;
  success_per_share: number;
  failure_per_share: number;
  implied_pos: number | null;
  implied_pos_raw: number | null;
  price_to_success_multiple: number | null;
  lead_ptrs: number;
  lead_intervention: string;
  discount_rate: number;
  corporate_cost_pv_usd: number;
};

type BiotechMcProgram = {
  intervention: string | null;
  area: string | null;
  ptrs_input: number;
  approval_rate_sim: number;
  approved?: boolean;
  cure: boolean;
};

type BiotechMcSummary = {
  anchor: string | null;
  n_paths: number;
  per_share_p10: number;
  per_share_p50: number;
  per_share_p90: number;
  per_share_mean: number;
  prob_price_above_value: number | null;
  financing_failure_rate: number;
  expected_dilution_fraction: number;
  cash_runway_years_used: number | null;
  correlation_rho: number;
  programs: BiotechMcProgram[];
};

function PipelinePanel({ data }: { data: CompanyDetail }) {
  const metrics = (data.valuation?.metrics ?? {}) as {
    rnpv?: RnpvSummary;
    promise?: PromiseSummary;
    biotech_mc?: BiotechMcSummary;
  };
  const rnpv = metrics.rnpv ?? null;
  const promise = metrics.promise ?? null;
  const mc = metrics.biotech_mc ?? null;
  const pipeline = data.pipeline ?? [];
  if (!rnpv && pipeline.length === 0) {
    return (
      <div className="ii-card ii-empty">
        No pipeline programs ingested for this company yet. Run{" "}
        <code>ii ingest trials {data.company.ticker}</code> (ClinicalTrials.gov).
      </div>
    );
  }
  const moneyM = (v: number | null | undefined) =>
    v === null || v === undefined ? "—" : `$${(v / 1e6).toFixed(0)}M`;
  return (
    <div className="ii-stack">
      {promise && (
        <div className="ii-card">
          <div className="ii-cardHead">
            <div>
              <h3><GlossaryTerm term="promise regime">Promise regime</GlossaryTerm> (VC / acquirer lens)</h3>
              <span className="ii-mono ii-faint">
                conditional PoS after data · global multi-indication peaks · acquisition ceiling
              </span>
            </div>
            <span className={promise.regime === "overvalued" ? "ii-tagWarn" : "ii-tag"}>
              {title(promise.regime)}
            </span>
          </div>
          <div className="ii-kpiGrid" style={{ padding: "0 18px" }}>
            <div className="ii-kpi">
              <span>promise low (conservative)</span>
              <strong>{money(promise.promise_low_per_share, 2)}</strong>
            </div>
            <div className="ii-kpi">
              <span>promise base (conditional)</span>
              <strong>{money(promise.promise_base_per_share, 2)}</strong>
            </div>
            <div className="ii-kpi">
              <span>promise high (acquisition lens)</span>
              <strong>{money(promise.promise_high_per_share, 2)}</strong>
            </div>
            <div className="ii-kpi">
              <span>price vs promise</span>
              <strong>
                {data.valuation?.price
                  ? `${(data.valuation.price / Math.max(promise.promise_base_per_share, 0.01)).toFixed(1)}x base`
                  : "—"}
              </strong>
            </div>
          </div>
          <p className="ii-note" style={{ padding: "0 18px 18px" }}>
            Base PoS {percent(promise.lead_ptrs_base, 0)} → conditional{" "}
            {percent(promise.lead_ptrs_conditional, 0)} after documented data signals.
            Implied global-peak scale embedded in price:{" "}
            {promise.implied_global_peak_scale === null || promise.implied_global_peak_scale === undefined
              ? "—"
              : `${promise.implied_global_peak_scale.toFixed(1)}x registry base peaks`}
            . Financing haircut {percent(promise.financing_haircut, 0)} (runway &lt; 1y).
            {promise.signal_stale && (
              <>
                {" "}
                <strong>Signal evidence is stale</strong>
                {promise.signal_checked_as_of
                  ? ` (checked ${promise.signal_checked_as_of}; >6 months old or undated)`
                  : " (undated)"}
                {" — refresh before acting."}
              </>
            )}
            {promise.signal_conflict && (
              <>
                {" "}
                <strong>Automated evidence disagrees with the manual signal</strong>
                {" — review run ii signals refresh output, then set signal_override if needed."}
              </>
            )}
          </p>
        </div>
      )}
      {mc && (
        <div className="ii-card">
          <div className="ii-cardHead">
            <div>
              <h3><GlossaryTerm term="monte carlo">Monte Carlo</GlossaryTerm> value distribution (Phase 4F)</h3>
              <span className="ii-mono ii-faint">
                {mc.anchor === "promise_base_conditional"
                  ? "anchored to promise base · conditional PoS · global peaks"
                  : "anchored to conservative SOTP floor · US registry peaks"}
                {" · correlated approvals · peak-sales draws · financing/dilution state"}
              </span>
            </div>
            <span className="ii-tag">{mc.n_paths.toLocaleString()} seeded paths</span>
          </div>
          <div className="ii-kpiGrid" style={{ padding: "0 18px" }}>
            <div className="ii-kpi">
              <span>p10 downside / share</span>
              <strong>{money(mc.per_share_p10, 2)}</strong>
            </div>
            <div className="ii-kpi">
              <span>p50 median / share</span>
              <strong>{money(mc.per_share_p50, 2)}</strong>
            </div>
            <div className="ii-kpi">
              <span>p90 upside / share</span>
              <strong>{money(mc.per_share_p90, 2)}</strong>
            </div>
            <div className="ii-kpi">
              <span>mean / share</span>
              <strong>{money(mc.per_share_mean, 2)}</strong>
            </div>
          </div>
          <p className="ii-note" style={{ padding: "0 18px" }}>
            Price above simulated value in{" "}
            {mc.prob_price_above_value === null ? "—" : percent(mc.prob_price_above_value, 0)}{" "}
            of paths · financing-failure paths {percent(mc.financing_failure_rate, 0)} ·
            expected dilution {percent(mc.expected_dilution_fraction, 0)} · approval
            correlation ρ={mc.correlation_rho.toFixed(2)}
            {mc.cash_runway_years_used !== null
              ? ` · cash runway ${mc.cash_runway_years_used.toFixed(1)}y used`
              : ""}
            .
          </p>
          {mc.programs.length > 0 && (
            <div className="ii-tableWrap" style={{ border: 0 }}>
              <table className="ii-table">
                <thead>
                  <tr>
                    <th>Program</th>
                    <th>Therapeutic area</th>
                    <th className="ii-num">PTRS in</th>
                    <th className="ii-num">Sim approval</th>
                    <th className="ii-num">Status</th>
                  </tr>
                </thead>
                <tbody>
                  {mc.programs.map((prog) => (
                    <tr key={prog.intervention ?? prog.area ?? "program"}>
                      <td className="ii-companyName">{prog.intervention}</td>
                      <td className="ii-mono ii-faint">{prog.area ?? "—"}</td>
                      <td className="ii-num">{percent(prog.ptrs_input, 0)}</td>
                      <td className="ii-num">{percent(prog.approval_rate_sim, 0)}</td>
                      <td className="ii-num">{prog.approved ? "approved" : prog.cure ? "cure" : "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}
      {rnpv && (
        <div className="ii-card">
          <div className="ii-cardHead">
            <div>
              <h3><GlossaryTerm term="rNPV">rNPV</GlossaryTerm> sum-of-the-parts (development-stage recipe)</h3>
              <span className="ii-mono ii-faint">
                BIO base rates, unadjusted · conservative registry peaks (US lead indications)
              </span>
            </div>
            <span className="ii-tag">
              lead {rnpv.lead_intervention} · base PoS {percent(rnpv.lead_ptrs, 0)}
            </span>
          </div>
          <div className="ii-kpiGrid" style={{ padding: "0 18px" }}>
            <div className="ii-kpi">
              <span>SOTP value / share</span>
              <strong>{money(rnpv.per_share, 2)}</strong>
            </div>
            <div className="ii-kpi">
              <span>success / failure</span>
              <strong>
                {money(rnpv.success_per_share, 2)} / {money(rnpv.failure_per_share, 2)}
              </strong>
            </div>
            <div className="ii-kpi">
              <span>price-implied PoS</span>
              <strong>
                {rnpv.implied_pos_raw === null || rnpv.implied_pos_raw === undefined
                  ? "—"
                  : `${rnpv.implied_pos_raw.toFixed(2)}x success value`}
              </strong>
            </div>
            <div className="ii-kpi">
              <span>discount rate</span>
              <strong>{percent(rnpv.discount_rate, 0)}</strong>
            </div>
          </div>
          <div className="ii-tableWrap" style={{ border: 0 }}>
            <table className="ii-table">
              <thead>
                <tr>
                  <th>Program</th>
                  <th className="ii-num">Phase</th>
                  <th className="ii-num">PTRS</th>
                  <th className="ii-num">Peak sales</th>
                  <th className="ii-num">Unrisked NPV</th>
                  <th className="ii-num">rNPV</th>
                  <th className="ii-num">Launch</th>
                </tr>
              </thead>
              <tbody>
                {rnpv.programs.map((prog) => (
                  <tr key={`${prog.nct_id ?? prog.intervention}`}>
                    <td className="ii-companyName">{prog.intervention}</td>
                    <td className="ii-num">{prog.phase}</td>
                    <td className="ii-num">{percent(prog.ptrs, 0)}</td>
                    <td className="ii-num">{moneyM(prog.peak_sales_usd)}</td>
                    <td className="ii-num">{moneyM(prog.unrisked_npv_usd)}</td>
                    <td className="ii-num">{moneyM(prog.rnpv_usd)}</td>
                    <td className="ii-num">{prog.launch_year}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="ii-note" style={{ padding: "0 18px 18px" }}>
            Price-implied multiple above 1.0x means the market embeds peak-sales/PoS
            assumptions far above this conservative registry base case. Corporate-cost PV{" "}
            {moneyM(rnpv.corporate_cost_pv_usd)} already deducted (SG&amp;A basis).
          </p>
        </div>
      )}
      {pipeline.length > 0 && (
        <div className="ii-card ii-tableWrap">
          <div className="ii-cardHead">
            <h3>Clinical pipeline (ClinicalTrials.gov)</h3>
            <span className="ii-mono ii-faint">{pipeline.length} programs</span>
          </div>
          <table className="ii-table">
            <thead>
              <tr>
                <th>Intervention</th>
                <th>Phase</th>
                <th>Status</th>
                <th>Primary completion</th>
                <th className="ii-num">Enrollment</th>
                <th>NCT</th>
              </tr>
            </thead>
            <tbody>
              {pipeline.map((prog) => (
                <tr key={prog.nct_id}>
                  <td className="ii-companyName">{prog.intervention_name}</td>
                  <td>{(prog.phases ?? []).map((ph) => title(ph.toLowerCase())).join(" / ") || "—"}</td>
                  <td>{title((prog.overall_status ?? "").toLowerCase())}</td>
                  <td className="ii-mono">{prog.primary_completion_date ?? "—"}</td>
                  <td className="ii-num">{number(prog.enrollment, 0)}</td>
                  <td className="ii-mono">
                    <a
                      className="ii-link"
                      href={`https://clinicaltrials.gov/study/${prog.nct_id}`}
                      target="_blank"
                      rel="noreferrer"
                    >
                      {prog.nct_id} ↗
                    </a>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

function GraphPanel({ data }: { data: CompanyDetail }) {
  if (!data.graph_node) {
    return (
      <div className="ii-card ii-empty">
        No company node in the graph yet. This company is valued but not connected to a supply
        chain in the current extraction.
      </div>
    );
  }
  return (
    <div className="ii-graphSplit">
      <div className="ii-card">
        <div className="ii-cardHead">
          <h3>Chain positions</h3>
          <span className="ii-mono ii-faint">{data.graph_edges.length} live edges</span>
        </div>
        <div className="ii-summaryList">
          <div>
            <span>Chains</span>
            <p>
              {data.chains.length === 0
                ? data.graph_edges.length > 0
                  ? "Connected via published edges below (full graph view), but not yet on any bill-of-materials path."
                  : "No published chain includes this company yet."
                : data.chains.map((chain) => (
                    <Link
                      key={chain.anchor_node}
                      className="ii-link ii-linkBlock"
                      href={`/sectors/${data.company.sector_key ?? "health_care"}/graph?anchor=${encodeURIComponent(chain.anchor_node)}`}
                    >
                      {shortId(chain.anchor_node)} →
                    </Link>
                  ))}
            </p>
          </div>
          <div>
            <span>Chokepoint scores</span>
            {data.graph_scores.length === 0 ? (
              <p>No chokepoint score for this company.</p>
            ) : (
              data.graph_scores.map((score) => (
                <div key={`${score.anchor_node}-${score.chain_version}`} className="ii-scoreLine">
                  <span>{shortId(score.anchor_node)}</span>
                  <strong>{number(score.chokepoint_score, 0)}/100</strong>
                </div>
              ))
            )}
          </div>
        </div>
      </div>
      <div className="ii-card ii-tableWrap">
        <div className="ii-cardHead">
          <h3>Graph edges</h3>
          <span className="ii-mono ii-faint">hypothesis edges are not scored</span>
        </div>
        <table className="ii-table">
          <thead>
            <tr>
              <th>Relation</th>
              <th>Edge</th>
              <th>Status</th>
              <th className="ii-num">Confidence</th>
              <th>Quote</th>
            </tr>
          </thead>
          <tbody>
            {data.graph_edges.map((edge) => (
              <tr key={edge.edge_id}>
                <td className="ii-mono">{edge.relation}</td>
                <td className="ii-mono ii-small">
                  {shortId(edge.src_node_id)} → {shortId(edge.dst_node_id)}
                </td>
                <td>
                  <span className={`ii-tag ${edge.status === "hypothesis" ? "ii-tagWarn" : ""}`}>
                    {edge.status}
                  </span>
                </td>
                <td className="ii-num">{percent(edge.confidence, 0)}</td>
                <td className="ii-quote ii-small">{edge.quote ?? "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {data.graph_edges.length === 0 && (
          <div className="ii-empty">No published edges for this company node.</div>
        )}
      </div>
    </div>
  );
}

type TimelinePeriod = {
  key: string;
  period_end: string;
  period_type: string;
  filed_at: string;
  forms: string[];
  versionDates: string[];
  metrics: FactRow[];
};

const TIMELINE_METRICS = new Set([
  "revenue",
  "gross_profit",
  "operating_income",
  "net_income",
  "eps_diluted",
  "operating_cash_flow",
  "shares_diluted",
]);

const METRIC_ORDER = [
  "revenue",
  "net_income",
  "operating_cash_flow",
  "eps_diluted",
  "shares_diluted",
  "gross_profit",
  "operating_income",
];

function buildTimeline(facts: FactRow[]): (TimelinePeriod & { versions: number })[] {
  const groups = new Map<string, TimelinePeriod>();
  for (const row of facts) {
    if (row.period_type !== "annual" && row.period_type !== "quarter" && row.period_type !== "ytd") {
      continue;
    }
    if (!TIMELINE_METRICS.has(row.metric)) continue;
    const key = `${row.period_end}|${row.period_type}`;
    let group = groups.get(key);
    if (!group) {
      group = {
        key,
        period_end: row.period_end,
        period_type: row.period_type,
        filed_at: row.filed_at,
        forms: [],
        versionDates: [],
        metrics: [],
      };
      groups.set(key, group);
    }
    if (row.filed_at > group.filed_at) group.filed_at = row.filed_at;
    if (row.form && !group.forms.includes(row.form)) group.forms.push(row.form);
    if (!group.versionDates.includes(row.filed_at)) group.versionDates.push(row.filed_at);
    if (!group.metrics.some((item) => item.metric === row.metric)) {
      group.metrics.push(row);
    }
  }
  return [...groups.values()]
    .map((group) => ({
      ...group,
      forms: group.forms.sort(),
      metrics: group.metrics
        .sort((a, b) => METRIC_ORDER.indexOf(a.metric) - METRIC_ORDER.indexOf(b.metric))
        .slice(0, 5),
      versions: new Set(group.versionDates).size,
    }))
    .sort((a, b) => b.period_end.localeCompare(a.period_end))
    .slice(0, 16);
}

function FactsPanel({ data }: { data: CompanyDetail }) {
  const timeline = buildTimeline(data.facts);
  return (
    <div className="ii-stack">
      <div className="ii-card ii-timeline">
        <div className="ii-cardHead">
          <div>
            <h3>Evidence timeline</h3>
            <span className="ii-mono ii-faint">
              annual, quarterly and year-to-date filings on one chronological track
            </span>
          </div>
          <span className="ii-tag">{timeline.length} periods</span>
        </div>
        <div className="ii-timelineList">
          {timeline.map((period) => (
            <div className="ii-timelineItem" key={period.key}>
              <div className="ii-timelineDate">
                <strong>{shortDate(period.period_end)}</strong>
                <span>{period.period_type}</span>
              </div>
              <div className="ii-timelineBody">
                <div className="ii-timelineMeta">
                  {period.forms.join(" · ")} · filed {shortDate(period.filed_at)}
                  {period.versions > 1 ? ` · ${period.versions} filing versions` : ""}
                </div>
                <div className="ii-timelineMetrics">
                  {period.metrics.map((fact) => (
                    <span className="ii-timelineMetric" key={fact.metric}>
                      <span>{fact.metric.replaceAll("_", " ")}</span>
                      <strong>{factValue(fact)}</strong>
                    </span>
                  ))}
                </div>
              </div>
            </div>
          ))}
          {timeline.length === 0 && (
            <div className="ii-empty">No annual or quarterly facts to place on the timeline.</div>
          )}
        </div>
      </div>

      <div className="ii-card ii-tableWrap">
        <div className="ii-cardHead">
          <div>
            <h3>Fundamental evidence</h3>
            <span className="ii-mono ii-faint">
              {data.facts.length} rows · source tag, form, period and filing date
            </span>
          </div>
          <a className="ii-link" href={data.sec_url} target="_blank" rel="noreferrer">
            SEC filings →
          </a>
        </div>
        <table className="ii-table ii-tableWide">
          <thead>
            <tr>
              <th>Metric</th>
              <th className="ii-num">Value</th>
              <th>Period end</th>
              <th>Type</th>
              <th>Form</th>
              <th>Filed</th>
              <th>XBRL tag</th>
            </tr>
          </thead>
          <tbody>
            {data.facts.map((fact, index) => (
              <tr key={`${fact.metric}-${fact.period_end}-${fact.source_tag}-${index}`}>
                <td className="ii-mono ii-small">{fact.metric}</td>
                <td className="ii-num">{factValue(fact)}</td>
                <td className="ii-mono ii-small">{shortDate(fact.period_end)}</td>
                <td>
                  <span className="ii-tag">{fact.period_type}</span>
                </td>
                <td className="ii-mono ii-small">{fact.form ?? "—"}</td>
                <td className="ii-mono ii-small">{shortDate(fact.filed_at)}</td>
                <td className="ii-mono ii-small ii-faint">{fact.source_tag}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {data.facts.length === 0 && <div className="ii-empty">No normalized facts.</div>}
      </div>
    </div>
  );
}

export default async function CompanyPage({
  params,
}: {
  params: Promise<{ ticker: string }>;
}) {
  const { ticker } = await params;
  let data: CompanyDetail | null = null;
  let error: string | null = null;
  try {
    data = await loadCompany(ticker);
  } catch (cause) {
    error = cause instanceof Error ? cause.message : "unknown error";
  }

  if (!data) {
    return (
      <main className="ii-page">
        <div className="ii-shell">
          <div className="ii-card ii-empty" style={{ marginTop: 80 }}>
            <div className="ii-sectionEyebrow">company unavailable</div>
            <h1 className="ii-heroTitle" style={{ fontSize: 32 }}>
              {ticker.toUpperCase()}
            </h1>
            <p>
              Start the API on port 8000, or check the ticker. <code>{error}</code>
            </p>
            <Link className="ii-link" href="/sectors">
              ← All sectors
            </Link>
          </div>
        </div>
      </main>
    );
  }

  const snapshot = data.snapshot;
  const value = data.valuation;
  const upside = signed(value?.upside);

  return (
    <main className="ii-page">
      <div className="ii-shell">
        <SiteNav />

        <section className="ii-companyHero">
          <div>
            <div className="ii-eyebrow">
              <a
                className="ii-link"
                href={data.yahoo_url ?? yahooUrl(data.company.ticker)}
                target="_blank"
                rel="noreferrer"
              >
                {data.company.ticker} ↗
              </a>{" "}
              · {title(data.company.archetype)} · {data.company.sector ?? "sector unknown"}
            </div>
            <h1 className="ii-companyTitle">{data.company.name}</h1>
            <p className="ii-companyLede">
              {data.company.sic_description ?? "No SIC description"} · {data.company.market_cap_bucket ?? "—"}{" "}
              cap · {snapshot?.facts ?? 0} normalized facts · {data.facts.length} evidence rows
              shown.
            </p>
          </div>
          <div className="ii-companyPrice">
            <span>price</span>
            <strong>{price(snapshot?.price)}</strong>
            <small>
              {shortDate(snapshot?.price_date)} · {money(snapshot?.market_cap, 1)} market cap
            </small>
            <span className={`ii-upsideBig ${upside.className}`}>{upside.text} to fair mid</span>
          </div>
        </section>

        <section className="ii-kpiStrip">
          <div className="ii-kpi">
            <span>Enterprise value</span>
            <strong>{money(snapshot?.enterprise_value, 1)}</strong>
          </div>
          <div className="ii-kpi">
            <span>Revenue TTM</span>
            <strong>{money(snapshot?.revenue_ttm ?? snapshot?.revenue, 1)}</strong>
          </div>
          <div className="ii-kpi">
            <span>Net income TTM</span>
            <strong>{money(snapshot?.net_income_ttm ?? snapshot?.net_income, 1)}</strong>
          </div>
          <div className="ii-kpi">
            <span>Free cash flow TTM</span>
            <strong>{money(snapshot?.fcf, 1)}</strong>
          </div>
          <div className="ii-kpi">
            <span>Cash</span>
            <strong>{money(snapshot?.cash, 1)}</strong>
          </div>
          <div className="ii-kpi">
            <span>Cash runway</span>
            <strong>{years(value?.metrics?.cash_runway_years)}</strong>
          </div>
        </section>

        <section className="ii-section">
          <div className="ii-sectionHead">
            <div>
              <div className="ii-sectionEyebrow">01 · valuation</div>
              <h2 className="ii-sectionTitle">How the fair value was computed</h2>
            </div>
            <div className="ii-sectionNote">
              Every accepted and rejected method is shown with its median, peer count, input and
              arithmetic. Nothing is rounded into a single opaque score.
            </div>
          </div>
          <ValuationPanel data={data} />
        </section>

        <section className="ii-section">
          <div className="ii-sectionHead">
            <div>
              <div className="ii-sectionEyebrow">02 · peers</div>
              <h2 className="ii-sectionTitle">Peer observations</h2>
            </div>
            <div className="ii-sectionNote">
              Medians only include peers that pass the method filters. Excluded peers stay visible
              with the reason.
            </div>
          </div>
          <PeerPanel data={data} />
        </section>

        <section className="ii-section">
          <div className="ii-sectionHead">
            <div>
              <div className="ii-sectionEyebrow">03 · risk</div>
              <h2 className="ii-sectionTitle">Market, sector and company risk stack</h2>
            </div>
            <div className="ii-sectionNote">
              Regime probabilities compound with company observations. Thresholds are explicit;
              there is no blended risk score yet.
            </div>
          </div>
          <RiskPanel data={data} />
        </section>

        <section className="ii-section">
          <div className="ii-sectionHead">
            <div>
              <div className="ii-sectionEyebrow">04 · graph</div>
              <h2 className="ii-sectionTitle">Supply-chain exposure</h2>
            </div>
            <div className="ii-sectionNote">
              Live graph edges and chokepoint scores for this company node. Open the graph to walk
              the chain.
            </div>
          </div>
          <GraphPanel data={data} />
        </section>

        <section className="ii-section">
          <div className="ii-sectionHead">
            <div>
              <div className="ii-sectionEyebrow">05 · pipeline & rNPV</div>
              <h2 className="ii-sectionTitle">Clinical pipeline and risk-adjusted value</h2>
            </div>
            <div className="ii-sectionNote">
              Development-stage recipe (docs/11): stage-gated probabilities counted once,
              launch curves from patients x net price, readout success/failure values.
            </div>
          </div>
          <PipelinePanel data={data} />
        </section>

        <section className="ii-section">
          <div className="ii-sectionHead">
            <div>
              <div className="ii-sectionEyebrow">06 · oversubscription</div>
              <h2 className="ii-sectionTitle">Demand versus capacity, rule by rule</h2>
            </div>
            <div className="ii-sectionNote">
              Every rule shows its raw evidence value, score and threshold. "Fired" means the
              value met the registry threshold in <code>config/oversubscribed.yaml</code>.
            </div>
          </div>
          <OversubscriptionPanel data={data} />
        </section>

        <section className="ii-section">
          <div className="ii-sectionHead">
            <div>
              <div className="ii-sectionEyebrow">07 · evidence</div>
              <h2 className="ii-sectionTitle">Fundamental rows behind the numbers</h2>
            </div>
            <div className="ii-sectionNote">
              Point-in-time rows, newest first. The XBRL tag and filing date let you tie the number
              back to the source.
            </div>
          </div>
          <FactsPanel data={data} />
        </section>

        <footer className="ii-footer">
          <span>
            <strong>Not investment advice.</strong> Public data only: SEC EDGAR, USGS, openFDA,
            FRED, yfinance.
          </span>
          <span>
            <a className="ii-link" href={data.yahoo_url ?? yahooUrl(data.company.ticker)} target="_blank" rel="noreferrer">
              {data.company.ticker} ↗
            </a>{" "}
            · {data.facts.length} evidence rows · {shortDate(snapshot?.price_date)}
          </span>
        </footer>
      </div>
    </main>
  );
}
