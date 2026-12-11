import Link from "next/link";

import GlossaryTerm from "@/components/GlossaryTerm";

import GlobalSearch from "@/components/GlobalSearch";

import ReviewActions from "@/components/ReviewActions";
import {
  money,
  multiple,
  number,
  percent,
  price,
  sharePercent,
  shortDate,
  title,
  type ChainRow,
  type CompanyRow,
  type RegimeRow,
  type OversubSummary,
  type SectorDashboard,
} from "@/lib/api";

// The page uses plain global CSS (see dashboard.css) because the project's custom
// Turbopack CSS rule treats modules as global styles. Map the module-like names
// to the namespaced classes so the JSX stays readable.
const styles = new Proxy({} as Record<string, string>, {
  get: (_target, key) => `ii-${String(key)}`,
});

function stateClass(state: string): string {
  if (state === "growing") return `${styles.state} ${styles.stateGrowing}`;
  if (state === "crashing") return `${styles.state} ${styles.stateCrashing}`;
  return `${styles.state} ${styles.stateFlat}`;
}

function signed(value: number | null | undefined, format = percent): {
  text: string;
  className: string;
} {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return { text: "—", className: "" };
  }
  return {
    text: `${value >= 0 ? "+" : ""}${format(value)}`,
    className: value >= 0 ? styles.pos : styles.neg,
  };
}

function chokeLabel(choke: unknown): string {
  if (typeof choke === "string") return choke.replace(/^[a-z_]+:/, "").replaceAll("_", " ");
  if (choke && typeof choke === "object") {
    const item = choke as { label?: string; node_id?: string; node?: string; score?: number };
    return (item.label ?? item.node_id ?? item.node ?? "unknown")
      .replace(/^[a-z_]+:/, "")
      .replaceAll("_", " ");
  }
  return "unknown";
}

function coverage(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return "—";
  return `${value.toFixed(1)}%`;
}

function RegimeCard({ row }: { row: RegimeRow }) {
  const growing = row.prob_growing ?? 0;
  const flat = row.prob_flat ?? 0;
  const crashing = row.prob_crashing ?? 0;
  const total = growing + flat + crashing || 1;
  return (
    <div className={`${styles.card} ${styles.regimeCard}`}>
      <div className={styles.regimeTop}>
        <span className={styles.entity}>{row.label ?? row.entity}</span>
        <span className={stateClass(row.state)}>{row.state}</span>
      </div>
      <div className={styles.monoMuted} style={{ marginBottom: 10 }}>
        {row.level_label ?? title(row.level)} · {shortDate(row.as_of)}
      </div>
      <div className={styles.probBar} aria-hidden="true">
        <span className={styles.probGrowing} style={{ width: `${(growing / total) * 100}%` }} />
        <span className={styles.probFlat} style={{ width: `${(flat / total) * 100}%` }} />
        <span className={styles.probCrashing} style={{ width: `${(crashing / total) * 100}%` }} />
      </div>
      <div className={styles.probLabels}>
        <span>grow {percent(growing, 0)}</span>
        <span>flat {percent(flat, 0)}</span>
        <span>crash {percent(crashing, 0)}</span>
      </div>
      <div className={styles.regimeFoot}>
        <span>crash overlay {percent(row.crash_prob, 0)}</span>
        <span>{row.parent ? `context for ${title(row.parent)}` : "level " + (row.level ?? "—")}</span>
      </div>
    </div>
  );
}

function TransitionMatrix({ row }: { row: RegimeRow }) {
  const matrix = row.transition_matrix;
  const empirical = row.empirical_transitions?.probabilities;
  const durations = row.expected_duration_weeks ?? {};
  if (!matrix) {
    return (
      <div className={`${styles.card} ${styles.empty}`}>
        No transition matrix stored for {row.label ?? row.entity}. Re-run{" "}
        <code>ii regime run</code>.
      </div>
    );
  }
  const states = ["growing", "flat", "crashing"];
  return (
    <div className={styles.card}>
      <div className={styles.cardHead}>
        <div>
          <h3>{row.label ?? row.entity}</h3>
          <span className={styles.monoMuted}>
            fitted HMM matrix · rows = this week, columns = next week · weekly horizon
          </span>
        </div>
        <span className={styles.tag}>{row.level ?? "market"}</span>
      </div>
      <div className={styles.tableWrap} style={{ border: 0 }}>
        <table className={styles.table}>
          <thead>
            <tr>
              <th>From ↓ / To →</th>
              {states.map((state) => (
                <th key={state} className={styles.num}>
                  {title(state)}
                </th>
              ))}
              <th className={styles.num}>Expected stay</th>
              <th className={styles.num}>Observed next</th>
            </tr>
          </thead>
          <tbody>
            {states.map((state) => (
              <tr key={state}>
                <td>
                  <span className={stateClass(state)}>{state}</span>
                </td>
                {states.map((target) => (
                  <td key={target} className={styles.num}>
                    {percent(matrix[state]?.[target], 1)}
                  </td>
                ))}
                <td className={styles.num}>
                  {durations[state] === null || durations[state] === undefined
                    ? "—"
                    : `${durations[state]}w`}
                </td>
                <td className={styles.num}>
                  {empirical ? percent(empirical[state]?.[row.state] ?? 0, 1) : "—"}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className={styles.note}>
        The fitted matrix comes from the Gaussian HMM transition probabilities. &ldquo;Observed
        next&rdquo; is the walk-forward outcome for the current state; it is shown as a check, not
        used to fit the row. Expected stay = 1 / (1 − P(stay)).
      </p>
    </div>
  );
}

function DriverTable({ row }: { row: RegimeRow }) {
  const drivers = row.drivers_detail ?? [];
  if (drivers.length === 0) return null;
  return (
    <div className={styles.card}>
      <div className={styles.cardHead}>
        <h3>What moved {row.label ?? row.entity}</h3>
        <span className={styles.monoMuted}>z-score × state contribution</span>
      </div>
      <div className={styles.tableWrap} style={{ border: 0 }}>
        <table className={styles.table}>
          <thead>
            <tr>
              <th>Driver</th>
              <th className={styles.num}>Value</th>
              <th className={styles.num}>z</th>
              <th>Favours</th>
              <th className={styles.num}>Contribution</th>
              <th>Source</th>
            </tr>
          </thead>
          <tbody>
            {drivers.map((driver) => (
              <tr key={`${row.entity}-${driver.feature}`}>
                <td className={styles.mono}>{driver.feature}</td>
                <td className={styles.num}>{number(driver.value ?? null, 2)}</td>
                <td className={styles.num}>{number(driver.z, 2)}</td>
                <td>
                  <span className={stateClass(driver.favours)}>{driver.favours}</span>
                </td>
                <td className={styles.num}>{number(driver.contribution, 2)}</td>
                <td className={styles.monoMuted}>{driver.source ?? "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {row.crash_model_note && <p className={styles.note}>{row.crash_model_note}</p>}
    </div>
  );
}

function Levels({ data }: { data: SectorDashboard }) {
  const market = data.regime.find((row) => row.level === "market");
  const sector = data.regime.find((row) => row.level === "sector");
  const context = data.regime.filter((row) => row.level === "context");
  const companies = [...data.opportunities.qualified, ...data.opportunities.unmapped];
  const flags = companies.reduce(
    (total, company) =>
      total + (company.valuation?.risk_flags ?? []).filter((flag) => flag.active).length,
    0,
  );
  return (
    <div className={styles.grid3}>
      <div className={`${styles.card} ${styles.regimeCard}`}>
        <div className={styles.sectionEyebrow}>level 1 · market</div>
        <h3>{market ? `${title(market.state)} — ${percent(market.prob_crashing, 0)} crash` : "No market snapshot"}</h3>
        <p className={styles.note}>
          US equity market state. It is the top of the hierarchy and is shown on every sector page
          so a sector call is never read in isolation.
        </p>
      </div>
      <div className={`${styles.card} ${styles.regimeCard}`}>
        <div className={styles.sectionEyebrow}>level 2 · sector</div>
        <h3>
          {sector
            ? `${title(sector.state)} — ${percent(sector.prob_crashing, 0)} crash`
            : "No sector snapshot for this vertical"}
        </h3>
        <p className={styles.note}>
          Sector HMM fitted per sector from its own index history and macro features.
        </p>
      </div>
      <div className={`${styles.card} ${styles.regimeCard}`}>
        <div className={styles.sectionEyebrow}>level 3 · idiosyncratic stock</div>
        <h3>{flags} active company flags</h3>
        <p className={styles.note}>
          Company-specific risk is shown as explicit observations on each row and company page:
          FCF, margin, runway, leverage, implied growth and trend. It is not folded into the market
          or sector probability.
        </p>
      </div>
      {context.length > 0 && (
        <div className={`${styles.card} ${styles.regimeCard}`}>
          <div className={styles.sectionEyebrow}>context · not a risk level</div>
          <h3>{context.map((row) => `${title(row.entity)}: ${row.state}`).join(" · ")}</h3>
          <p className={styles.note}>
            Biotech is a sub-regime of health care. It is shown for context and never counted as a
            fourth top-level risk level.
          </p>
        </div>
      )}
    </div>
  );
}

function ChainCard({ chain }: { chain: ChainRow }) {
  const chokes = Array.isArray(chain.top_chokepoints)
    ? chain.top_chokepoints
        .filter((choke) => (choke as { score?: number }).score !== 0)
        .slice(0, 3)
    : [];
  const anchor = chain.anchor_node.replace(/^[a-z_]+:/, "").replaceAll("_", " ");
  return (
    <div className={`${styles.card} ${styles.chainCard}`}>
      <div className={styles.chainHead}>
        <span className={styles.chainName}>{anchor}</span>
        <span className={styles.tag}>{chain.chain_version}</span>
      </div>
      <div className={styles.chainMetrics}>
        <span className={styles.chainMetric}>
          nodes <strong>{chain.node_count}</strong>
        </span>
        <span className={styles.chainMetric}>
          edges <strong>{chain.edge_count}</strong>
        </span>
        <span className={styles.chainMetric}>
          depth <strong>{chain.max_depth}</strong>
        </span>
        <span className={styles.chainMetric}>
          coverage <strong>{coverage(chain.coverage_pct)}</strong>
        </span>
      </div>
      <div className={styles.chokeList}>
        {chokes.length > 0 ? (
          chokes.map((choke, index) => (
            <span key={index} className={styles.choke}>
              {chokeLabel(choke)}
            </span>
          ))
        ) : (
          <span className={styles.reviewMeta}>no chokepoints computed yet</span>
        )}
      </div>
      <div className={styles.chainFoot}>
        <span>{chain.countries?.length ?? 0} countries</span>
        <Link
          className={styles.link}
          href={`/graph?anchor=${encodeURIComponent(chain.anchor_node)}`}
        >
          open graph →
        </Link>
      </div>
    </div>
  );
}

function Opportunities({ companies }: { companies: CompanyRow[] }) {
  const ranked = companies
    .filter(
      (company) =>
        company.valuation?.fair_mid !== null &&
        company.valuation?.fair_mid !== undefined,
    )
    .sort((a, b) => (b.valuation?.upside ?? -Infinity) - (a.valuation?.upside ?? -Infinity))
    .slice(0, 20);

  return (
    <div className={`${styles.card} ${styles.tableWrap}`}>
      <table className={styles.table}>
        <thead>
          <tr>
            <th>Ticker</th>
            <th>Company</th>
            <th>Graph gate</th>
            <th className={styles.num}>Price</th>
            <th className={styles.num}>Fair mid</th>
            <th className={styles.num}>Gap</th>
            <th className={styles.num}>Composite</th>
            <th className={styles.num}>PEG</th>
            <th className={styles.num}>FCF trend</th>
            <th className={styles.num}>Growth vs peers</th>
            <th>Risk flags</th>
            <th className={styles.num}>Methods</th>
          </tr>
        </thead>
        <tbody>
          {ranked.map((company) => {
            const upside = signed(company.valuation?.upside);
            const ticker = company.ticker ?? "";
            const trend = company.valuation?.trend ?? {};
            const flags = (company.valuation?.risk_flags ?? []).filter((flag) => flag.active);
            return (
              <tr key={company.company_id}>
                <td className={styles.ticker}>
                  <a
                    className={styles.link}
                    href={company.yahoo_url ?? `https://finance.yahoo.com/quote/${ticker}`}
                    target="_blank"
                    rel="noreferrer"
                  >
                    {ticker || "—"} ↗
                  </a>
                </td>
                <td className={styles.companyName}>
                  <Link className={styles.linkMuted} href={`/company/${ticker}`}>
                    {company.name}
                  </Link>
                </td>
                <td>
                  <span className={styles.tag}>
                    {title(company.graph?.qualification)} ·{" "}
                    {number(company.graph?.best_chokepoint ?? 0, 0)}
                  </span>
                </td>
                <td className={styles.num}>{price(company.price)}</td>
                <td className={styles.num}>{money(company.valuation?.fair_mid, 2)}</td>
                <td className={`${styles.num} ${upside.className}`}>{upside.text}</td>
                <td className={styles.num}>
                  {number(company.valuation?.composite?.score ?? null, 1)}
                </td>
                <td className={styles.num}>{multiple(trend.peg)}</td>
                <td className={styles.num}>
                  {trend.fcf_trend === null || trend.fcf_trend === undefined
                    ? "—"
                    : `${trend.fcf_trend >= 0 ? "+" : ""}${money(trend.fcf_trend, 1)}`}
                </td>
                <td className={styles.num}>{percent(trend.growth_vs_peers)}</td>
                <td>
                  {flags.length === 0 ? (
                    <span className={styles.tag}>none</span>
                  ) : (
                    <span className={styles.tagWarn} title={flags.map((flag) => flag.detail).join(" · ")}>
                      {flags.length} active
                    </span>
                  )}
                </td>
                <td className={styles.num}>{company.valuation?.method_count ?? 0}</td>
              </tr>
            );
          })}
          {ranked.length === 0 && (
            <tr>
              <td colSpan={12} className={styles.empty}>
                No graph-qualified company has a fair value yet. Run <code>ii fundamentals build</code>.
              </td>
            </tr>
          )}
        </tbody>
      </table>
    </div>
  );
}

function UnmappedTable({ companies }: { companies: CompanyRow[] }) {
  const rows = companies
    .slice()
    .sort((a, b) => (b.valuation?.upside ?? -Infinity) - (a.valuation?.upside ?? -Infinity))
    .slice(0, 20);
  return (
    <div className={`${styles.card} ${styles.tableWrap}`}>
      <table className={styles.table}>
        <thead>
          <tr>
            <th>Ticker</th>
            <th>Company</th>
            <th>Archetype</th>
            <th>Graph status</th>
            <th className={styles.num}>Price</th>
            <th className={styles.num}>Fair mid</th>
            <th className={styles.num}>Gap</th>
            <th>Why it is not ranked</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((company) => {
            const upside = signed(company.valuation?.upside);
            const ticker = company.ticker ?? "";
            return (
              <tr key={company.company_id}>
                <td className={styles.ticker}>
                  <a
                    className={styles.link}
                    href={company.yahoo_url ?? `https://finance.yahoo.com/quote/${ticker}`}
                    target="_blank"
                    rel="noreferrer"
                  >
                    {ticker || "—"} ↗
                  </a>
                </td>
                <td className={styles.companyName}>
                  <Link className={styles.linkMuted} href={`/company/${ticker}`}>
                    {company.name}
                  </Link>
                </td>
                <td>
                  <span className={styles.tag}>{title(company.archetype)}</span>
                </td>
                <td>
                  <span className={styles.tag}>
                    {title(company.graph?.qualification ?? "unmapped")}
                  </span>
                </td>
                <td className={styles.num}>{price(company.price)}</td>
                <td className={styles.num}>{money(company.valuation?.fair_mid, 2)}</td>
                <td className={`${styles.num} ${upside.className}`}>{upside.text}</td>
                <td className={styles.monoMuted}>
                  {company.graph?.qualification === "below_threshold"
                    ? "Connected to the graph, but below the chokepoint/dependency threshold."
                    : "No published edge from a company node to a dependency node."}
                </td>
              </tr>
            );
          })}
          {rows.length === 0 && (
            <tr>
              <td colSpan={8} className={styles.empty}>
                Every company in this sector has a qualifying graph connection.
              </td>
            </tr>
          )}
        </tbody>
      </table>
    </div>
  );
}

function RiskStrip({ companies, regime }: { companies: CompanyRow[]; regime: RegimeRow[] }) {
  const negativeFcf = companies.filter(
    (company) => company.fcf !== null && company.fcf < 0,
  ).length;
  const shortRunway = companies.filter(
    (company) =>
      company.cash_runway_years !== null && company.cash_runway_years < 2,
  ).length;
  const clinical = companies.filter(
    (company) => company.valuation?.status === "clinical_stage",
  ).length;
  const noValue = companies.filter((company) => !company.valuation?.fair_mid).length;
  const expensive = companies.filter(
    (company) =>
      company.valuation?.upside !== null &&
      company.valuation?.upside !== undefined &&
      company.valuation.upside < -0.25,
  ).length;

  return (
    <div className={styles.riskStrip}>
      <div className={styles.riskStackCard}>
        <div className={styles.sectionEyebrow}>market + sector states</div>
        <div className={styles.riskStackRows}>
          {regime.map((row) => (
            <div key={row.entity} className={styles.riskStackRow}>
              <span className={styles.entity}>{row.entity}</span>
              <span className={stateClass(row.state)}>{row.state}</span>
              <span className={styles.monoMuted}>
                crash {percent(row.crash_prob ?? row.prob_crashing, 0)}
              </span>
            </div>
          ))}
        </div>
      </div>
      <div className={styles.riskStackCard}>
        <div className={styles.sectionEyebrow}>company observations</div>
        <div className={styles.riskStackRows}>
          <div className={styles.riskStackRow}>
            <span>Negative FCF</span>
            <strong>{negativeFcf}</strong>
            <span className={styles.monoMuted}>of {companies.length}</span>
          </div>
          <div className={styles.riskStackRow}>
            <span>Runway &lt; 2y</span>
            <strong>{shortRunway}</strong>
            <span className={styles.monoMuted}>cash / burn</span>
          </div>
          <div className={styles.riskStackRow}>
            <span>Clinical stage</span>
            <strong>{clinical}</strong>
            <span className={styles.monoMuted}>no peer value</span>
          </div>
          <div className={styles.riskStackRow}>
            <span>Above fair value</span>
            <strong>{expensive}</strong>
            <span className={styles.monoMuted}>downside &gt; 25%</span>
          </div>
          <div className={styles.riskStackRow}>
            <span>No fair value</span>
            <strong>{noValue}</strong>
            <span className={styles.monoMuted}>missing inputs</span>
          </div>
        </div>
      </div>
    </div>
  );
}

function ReviewQueue({ review }: { review: SectorDashboard["review"] }) {
  if (review.length === 0) {
    return <div className={`${styles.card} ${styles.empty}`}>Review queue is empty.</div>;
  }
  return (
    <div className={styles.card}>
      {review.map((item) => (
        <div key={item.edge_id} className={styles.reviewItem}>
          <div className={styles.reviewEdge}>
            <span>
              {item.src_node_id} → {item.dst_node_id}
            </span>
            <span>{percent(item.confidence, 0)}</span>
          </div>
          <p className={styles.reviewQuote}>“{item.quote ?? "No quote recorded."}”</p>
          <div className={styles.reviewMeta}>
            {item.locator ?? "no locator"} · {item.extractor ?? "unknown"} · {shortDate(item.created_at)}
          </div>
          <ReviewActions edgeId={item.edge_id} />
        </div>
      ))}
    </div>
  );
}


function OversubscriptionTable({ data }: { data: OversubSummary }) {
  const rows = data.ranked.slice(0, 12);
  const driverScore = (row: OversubSummary["ranked"][number], driverId: string) =>
    row.drivers.find((d) => d.driver_id === driverId)?.score ?? null;
  return (
    <div>
      <div className={styles.chainMetrics} style={{ flexWrap: "wrap", gap: 12, marginBottom: 16 }}>
        {Object.entries(data.counts).map(([band, count]) => (
          <span key={band} className={styles.tag}>
            {title(band)}: {count}
          </span>
        ))}
      </div>
      <div className={`${styles.card} ${styles.tableWrap}`}>
        <table className={styles.table}>
          <thead>
            <tr>
              <th>Ticker</th>
              <th>Company</th>
              <th className={styles.num}>Score</th>
              <th>Band</th>
              <th className={styles.num}>Conf / Cov</th>
              <th>Graph gate</th>
              <th className={styles.num}>Demand</th>
              <th className={styles.num}>Capacity</th>
              <th className={styles.num}>Share gain</th>
              <th className={styles.num}>Pricing</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => {
              const ticker = row.ticker ?? "";
              return (
                <tr key={row.company_id}>
                  <td className={styles.ticker}>
                    <a
                      className={styles.link}
                      href={`https://finance.yahoo.com/quote/${ticker}`}
                      target="_blank"
                      rel="noreferrer"
                    >
                      {ticker || "—"} ↗
                    </a>
                  </td>
                  <td className={styles.companyName}>
                    <Link className={styles.linkMuted} href={`/company/${ticker}`}>
                      {row.name}
                    </Link>
                  </td>
                  <td className={styles.num}>{number(row.score, 1)}</td>
                  <td>
                    <span className={row.low_confidence ? styles.tagWarn : styles.tag}>
                      {title(row.band ?? "unscored")}
                      {row.low_confidence ? " · low-conf" : ""}
                    </span>
                  </td>
                  <td className={styles.num}>
                    {percent(row.confidence, 0)} / {percent(row.coverage, 0)}
                  </td>
                  <td>
                    <span className={styles.tag}>
                      {row.qualified ? "qualified" : "not gated"} ·{" "}
                      {number(row.best_chokepoint ?? 0, 0)}
                    </span>
                  </td>
                  <td className={styles.num}>{number(driverScore(row, "demand_supply_tension"), 2)}</td>
                  <td className={styles.num}>{number(driverScore(row, "capacity_constraint"), 2)}</td>
                  <td className={styles.num}>{number(driverScore(row, "market_share_gain"), 2)}</td>
                  <td className={styles.num}>{number(driverScore(row, "pricing_power"), 2)}</td>
                </tr>
              );
            })}
            {rows.length === 0 && (
              <tr>
                <td colSpan={10} className={styles.empty}>
                  No oversubscription scores yet.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
      <p className={styles.note}>
        Coverage-adjusted composite: drivers without evidence contribute 0 to the score and lower
        confidence — they are never renormalized away. Open a company page for the full
        rule-by-rule breakdown ("why this fired").
      </p>
    </div>
  );
}

function DashboardView({ data }: { data: SectorDashboard }) {
  const { meta, current, regime, opportunities, chains, review, oversubscription, deep } = data;
  const counts = meta.counts;
  const companies = [...opportunities.qualified, ...opportunities.unmapped];
  const analysed = companies.filter((company) => company.valuation?.fair_mid).length;
  const filings = meta.filings.reduce((total, item) => total + item.filings, 0);
  const isHealthcare = current?.vertical === "healthcare";
  const hasVertical = isHealthcare || chains.length > 0;
  const topChokes = chains
    .flatMap((chain) =>
      (chain.top_chokepoints ?? []).map((choke) => ({
        anchor: chain.anchor_node,
        node: chokeLabel(choke),
        score: (choke as { score?: number }).score ?? 0,
        depth: (choke as { depth?: number }).depth ?? null,
      })),
    )
    .filter((item) => item.score > 0)
    .sort((a, b) => b.score - a.score)
    .slice(0, 8);

  if (!current) {
    return (
      <main className={styles.page}>
        <div className={styles.shell}>
          <div className={`${styles.card} ${styles.empty}`} style={{ marginTop: 80 }}>
            <div className={styles.sectionEyebrow}>unknown sector</div>
            <h1 className={styles.heroTitle} style={{ fontSize: 32 }}>
              Sector not found.
            </h1>
            <Link className={styles.link} href="/sectors">
              ← All sectors
            </Link>
          </div>
        </div>
      </main>
    );
  }

  return (
    <main className={styles.page}>
      <div className={styles.shell}>
        <header className={styles.topbar}>
          <div className={styles.brand}>
            <span className={styles.brandMark}>Intelligent Investor</span>
            <span className={styles.brandMeta}>
              {current.short_label} · {current.etf_symbol ?? "no ETF"}
            </span>
          </div>
          <nav className={styles.nav}>
            <GlobalSearch />
            <Link href="/" className={styles.navLink}>
              Home
            </Link>
            <Link href="/sectors" className={`${styles.navLink} ${styles.navLinkActive}`}>
              Sectors
            </Link>
            {hasVertical && (
              <Link href="/graph" className={styles.navLink}>
                Graph
              </Link>
            )}
            <Link href="/portfolio" className={styles.navLink}>
              Portfolio
            </Link>
            
          </nav>
        </header>

        <section className={styles.hero}>
          <div>
            <div className={styles.eyebrow}>
              &gt; sector page · {current.is_active ? "built vertical" : "structure only"}
            </div>
            <h1 className={styles.heroTitle}>{current.label}</h1>
            <p className={styles.heroLede}>
              {hasVertical
                ? "Supply-chain chokepoints, point-in-time fundamentals, graph-gated valuation and company-specific risk for this sector. Every number links back to a filing, a price series or a public source."
                : "This sector is present in the canonical eleven-sector taxonomy and its companies are mapped, but its supply-chain graph and valuation build have not been run yet."}
            </p>
          </div>
          <div className={styles.metaBlock}>
            <span className={styles.statusPill}>
              <span className={styles.statusDot} />
              {current.is_active ? "Published data" : "not built · structure only"}
            </span>
            <div className={styles.metaRow}>
              <span className={styles.metaLabel}>Prices as of</span>
              <span className={styles.metaValue}>{shortDate(counts.latest_price)}</span>
            </div>
            <div className={styles.metaRow}>
              <span className={styles.metaLabel}>Valuation as of</span>
              <span className={styles.metaValue}>{shortDate(counts.valuation_as_of)}</span>
            </div>
            <div className={styles.metaRow}>
              <span className={styles.metaLabel}>Companies mapped</span>
              <span className={styles.metaValue}>{current.companies}</span>
            </div>
            <div className={styles.metaRow}>
              <span className={styles.metaLabel}>In built vertical</span>
              <span className={styles.metaValue}>{current.vertical_companies}</span>
            </div>
          </div>
        </section>

        <section className={styles.stats} aria-label="Sector coverage">
          <div className={styles.stat}>
            <div className={styles.statLabel}>Sector companies</div>
            <div className={styles.statValue}>{current.companies}</div>
            <div className={styles.statNote}>{current.label}</div>
          </div>
          <div className={styles.stat}>
            <div className={styles.statLabel}>In vertical</div>
            <div className={styles.statValue}>{current.vertical_companies}</div>
            <div className={styles.statNote}>{hasVertical ? `${current.companies}-name build` : "awaiting build"}</div>
          </div>
          <div className={styles.stat}>
            <div className={styles.statLabel}>Valued</div>
            <div className={styles.statValue}>{analysed}</div>
            <div className={styles.statNote}>fair-value range</div>
          </div>
          <div className={styles.stat}>
            <div className={styles.statLabel}>Graph-qualified</div>
            <div className={styles.statValue}>{opportunities.counts.qualified}</div>
            <div className={styles.statNote}>gate passed</div>
          </div>
          <div className={styles.stat}>
            <div className={styles.statLabel}>Chains</div>
            <div className={styles.statValue}>{chains.length}</div>
            <div className={styles.statNote}>{counts.graph_edges} live edges</div>
          </div>
          <div className={styles.stat}>
            <div className={styles.statLabel}>Review queue</div>
            <div className={styles.statValue}>{isHealthcare ? counts.review_edges : "—"}</div>
            <div className={styles.statNote}>hypothesis edges</div>
          </div>
        </section>

        <section className={styles.section}>
          <div className={styles.sectionHead}>
            <div>
              <div className={styles.sectionEyebrow}>01 · gated screen</div>
              <h2 className={styles.sectionTitle}>Largest gaps to fair value, after the <GlossaryTerm term="graph gate">graph gate</GlossaryTerm></h2>
            </div>
            <div className={styles.sectionNote}>
              {opportunities.gate.rule}. {opportunities.gate.note}
            </div>
          </div>
          {hasVertical ? (
            <>
              <Opportunities companies={opportunities.qualified} />
              {opportunities.qualified_without_value.length > 0 && (
                <div className={styles.card} style={{ marginTop: 16 }}>
                  <div className={styles.cardHead}>
                    <div>
                      <h3>Graph-qualified, but not valued</h3>
                      <span className={styles.monoMuted}>
                        The supply-chain gate passed; the valuation stack has no accepted method.
                      </span>
                    </div>
                    <span className={styles.tag}>
                      {opportunities.qualified_without_value.length} names
                    </span>
                  </div>
                  <div className={styles.tableWrap} style={{ border: 0 }}>
                    <table className={styles.table}>
                      <thead>
                        <tr>
                          <th>Ticker</th>
                          <th>Company</th>
                          <th>Graph gate</th>
                          <th>Valuation status</th>
                          <th>Why no range</th>
                        </tr>
                      </thead>
                      <tbody>
                        {opportunities.qualified_without_value.map((company) => (
                          <tr key={company.company_id}>
                            <td className={styles.ticker}>
                              <a
                                className={styles.link}
                                href={company.yahoo_url ?? "#"}
                                target="_blank"
                                rel="noreferrer"
                              >
                                {company.ticker ?? "—"} ↗
                              </a>
                            </td>
                            <td className={styles.companyName}>
                              <Link
                                className={styles.linkMuted}
                                href={`/company/${company.ticker ?? ""}`}
                              >
                                {company.name}
                              </Link>
                            </td>
                            <td>
                              <span className={styles.tag}>
                                {title(company.graph?.qualification)} ·{" "}
                                {number(company.graph?.best_chokepoint ?? 0, 0)}
                              </span>
                            </td>
                            <td>
                              <span className={styles.tag}>
                                {title(company.valuation?.status ?? "not built")}
                              </span>
                            </td>
                            <td className={styles.monoMuted}>
                              {company.valuation?.note ?? "No valuation row."}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}
              <div className={styles.sectionHead} style={{ marginTop: 28 }}>
                <div>
                  <div className={styles.sectionEyebrow}>not ranked</div>
                  <h2 className={styles.sectionTitle}>Graph-unmapped companies</h2>
                </div>
                <div className={styles.sectionNote}>
                  Kept visible so a large valuation gap cannot hide behind a missing supply-chain
                  connection. These names are not eligible for the ranked table.
                </div>
              </div>
              <UnmappedTable companies={opportunities.unmapped} />
            </>
          ) : (
            <div className={`${styles.card} ${styles.empty}`}>
              The graph-gated screen is not built for {current.label} yet. The taxonomy and company
              mapping are in place; the next vertical build will add the chain graph, supplier
              landscape and valuation stack. Health care is the reference implementation.
            </div>
          )}
        </section>

        {oversubscription && (
          <section className={styles.section}>
            <div className={styles.sectionHead}>
              <div>
                <div className={styles.sectionEyebrow}>02 · oversubscription scorecard</div>
                <h2 className={styles.sectionTitle}><GlossaryTerm term="oversubscription">Demand versus capacity</GlossaryTerm> to deliver</h2>
              </div>
              <div className={styles.sectionNote}>
                The <em>Oversubscribed</em> lens: demand exceeding capacity. Four drivers, twelve
                named rules with evidence on every company page. Missing data lowers coverage and
                confidence — it never reads as a perfect score.
              </div>
            </div>
            <OversubscriptionTable data={oversubscription} />
          </section>
        )}

        <section className={styles.section}>
          <div className={styles.sectionHead}>
            <div>
              <div className={styles.sectionEyebrow}>03 · supply chain</div>
              <h2 className={styles.sectionTitle}>Chains and chokepoints</h2>
            </div>
            <div className={styles.sectionNote}>
              Primary dependency graph: products, components and materials. Company and geography
              suppliers are a secondary view on each node.
            </div>
          </div>
          {hasVertical ? (
            <>
              <div className={styles.grid3}>
                {chains.map((chain) => (
                  <ChainCard key={chain.anchor_node} chain={chain} />
                ))}
              </div>
              <div className={styles.card} style={{ marginTop: 16 }}>
                <div className={styles.cardHead}>
                  <h3>How a <GlossaryTerm term="chokepoint">chokepoint</GlossaryTerm> is calculated</h3>
                  <span className={styles.monoMuted}>
                    score = 100 × Σ weight × sub-score × min(confidence)
                  </span>
                </div>
                <div className={styles.tableWrap} style={{ border: 0 }}>
                  <table className={styles.table}>
                    <thead>
                      <tr>
                        <th>Input</th>
                        <th className={styles.num}>Weight</th>
                        <th>Measured from</th>
                      </tr>
                    </thead>
                    <tbody>
                      {[
                        ["Concentration", "25%", "top geography or company share; HHI fallback"],
                        ["Substitutability", "20%", "hand-authored node property"],
                        ["Capacity tightness", "20%", "hand-authored node property"],
                        ["Switching cost", "15%", "qualification months / 24"],
                        ["Geographic concentration", "10%", "top country share"],
                        ["Pricing power", "10%", "hand-authored node property"],
                      ].map(([label, weight, source]) => (
                        <tr key={label}>
                          <td>{label}</td>
                          <td className={styles.num}>{weight}</td>
                          <td className={styles.monoMuted}>{source}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <p className={styles.note}>
                  Missing evidence scores zero, never one. A 93% country share is stored as 93.27,
                  not 9,327: percentages are 0–100 and criticality is 0–1. Company market shares
                  are used only when explicitly disclosed; otherwise the supplier view labels a
                  revenue-share proxy.
                </p>
                {topChokes.length > 0 && (
                  <div className={styles.chainMetrics} style={{ flexWrap: "wrap", gap: 12 }}>
                    {topChokes.map((item) => (
                      <span key={`${item.anchor}-${item.node}`} className={styles.tag}>
                        {item.node} · {number(item.score, 1)}
                      </span>
                    ))}
                  </div>
                )}
              </div>

              {deep && deep.nodes.length > 0 && (
                <div className={styles.card} style={{ marginTop: 16 }}>
                  <div className={styles.cardHead}>
                    <div>
                      <h3>Deepest shared dependencies</h3>
                      <span className={styles.monoMuted}>
                        one unified graph: nodes at depth ≥ {deep.min_depth} accumulating
                        dependency across every anchor that flows through them
                      </span>
                    </div>
                    <Link className={styles.link} href="/graph">
                      open graph →
                    </Link>
                  </div>
                  <div className={styles.tableWrap} style={{ border: 0 }}>
                    <table className={styles.table}>
                      <thead>
                        <tr>
                          <th>Node</th>
                          <th>Type</th>
                          <th className={styles.num}>Anchors</th>
                          <th className={styles.num}>Σ dependency</th>
                          <th className={styles.num}>Best chokepoint</th>
                          <th className={styles.num}>Max depth</th>
                        </tr>
                      </thead>
                      <tbody>
                        {deep.nodes.map((node) => (
                          <tr key={node.node_id}>
                            <td className={styles.companyName}>
                              {node.label ?? node.node_id}
                              <div className={styles.monoMuted}>{node.node_id}</div>
                            </td>
                            <td>
                              <span className={styles.tag}>{title(node.node_type ?? "")}</span>
                            </td>
                            <td className={styles.num}>{node.anchor_count}</td>
                            <td className={styles.num}>{number(node.dependency_sum_x, 2)}</td>
                            <td className={styles.num}>{number(node.best_chokepoint, 1)}</td>
                            <td className={styles.num}>{node.max_depth}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  <p className={styles.note}>
                    Breakthrough platforms (amber in the graph explorer) are first-class nodes:
                    mRNA-LNP, ADC conjugation, CAR-T, AAV, GalNAc-siRNA, radioligand theranostics,
                    GLP-1 and single-use bioprocessing each <em>unblock</em> downstream products,
                    whose own inputs then stack beneath them.
                  </p>
                </div>
              )}
            </>
          ) : (
            <div className={`${styles.card} ${styles.empty}`}>
              No chain data for this sector yet. The eleven-sector structure is in place; the next
              vertical build will populate it.
            </div>
          )}
        </section>

        <details className={styles.regimeDetails}>
          <summary className={styles.regimeSummary}>04 · Market weather — regime probabilities & transitions (tap to expand)</summary>
        <section className={styles.section}>
          <div className={styles.sectionHead}>
            <div>
              <div className={styles.sectionEyebrow}>Market → sector → stock</div>
              <h2 className={styles.sectionTitle}>Market → sector → stock</h2>
            </div>
            <div className={styles.sectionNote}>
              Exactly three levels. Biotech is a context sub-regime of health care, not a fourth
              top-level entity.
            </div>
          </div>
          <Levels data={data} />
          <div className={styles.grid3} style={{ marginTop: 16 }}>
            {regime
              .filter((row) => row.level !== "context")
              .map((row) => (
                <RegimeCard key={row.entity} row={row} />
              ))}
          </div>
        </section>

        <section className={styles.section}>
          <div className={styles.sectionHead}>
            <div>
              <div className={styles.sectionEyebrow}>How the regime probabilities arise</div>
              <h2 className={styles.sectionTitle}>How the state probabilities arise</h2>
            </div>
            <div className={styles.sectionNote}>
              A three-state Gaussian HMM is fitted causally on weekly features. The transition
              matrix is the fitted model; the observed table is an out-of-sample check.
            </div>
          </div>
          <div className={styles.stack}>
            {regime.map((row) => (
              <TransitionMatrix key={`transition-${row.entity}`} row={row} />
            ))}
          </div>
          {regime.length > 0 && (
            <div className={styles.grid2} style={{ marginTop: 16 }}>
              {regime.slice(0, 2).map((row) => (
                <DriverTable key={`drivers-${row.entity}`} row={row} />
              ))}
            </div>
          )}
        </section>

        </details>

        {isHealthcare && (
          <section className={styles.section}>
            <div className={styles.sectionHead}>
              <div>
                <div className={styles.sectionEyebrow}>05 · evidence</div>
                <h2 className={styles.sectionTitle}>SEC review queue</h2>
              </div>
              <div className={styles.sectionNote}>
                Machine-extracted claims stay <code>hypothesis</code> until a reviewer accepts them.
                Accepting publishes the edge; run <code>ii graph compute --yes</code> to rescore the chain.
              </div>
            </div>
            <div className={styles.grid2}>
              <ReviewQueue review={review} />
              <div className={`${styles.card} ${styles.regimeCard}`}>
                <div className={styles.sectionEyebrow}>pipeline</div>
                <div className={styles.chainMetrics} style={{ flexDirection: "column", gap: 12 }}>
                  <span className={styles.chainMetric}>
                    source documents <strong>{counts.source_documents.toLocaleString()}</strong>
                  </span>
                  <span className={styles.chainMetric}>
                    live graph edges <strong>{counts.graph_edges}</strong>
                  </span>
                  <span className={styles.chainMetric}>
                    hypothesis edges <strong>{counts.review_edges}</strong>
                  </span>
                </div>
                <div className={styles.reviewMeta} style={{ marginTop: 16 }}>
                  {Object.entries(meta.sources)
                    .map(([key, value]) => `${key}: ${value}`)
                    .join(" · ")}
                </div>
              </div>
            </div>
          </section>
        )}

        <footer className={styles.footer}>
          <span>
            <strong>Not investment advice.</strong> Public data only: SEC EDGAR, USGS, openFDA,
            FRED, yfinance.
          </span>
          <span>
            {companyLine(companies)} · {current.label} · data {shortDate(counts.latest_price)}
          </span>
        </footer>
      </div>
    </main>
  );
}

function companyLine(companies: CompanyRow[]): string {
  const covered = companies.filter((company) => company.revenue_ttm !== null).length;
  return `${covered}/${companies.length} with TTM revenue`;
}

export default function SectorDashboardView({ data }: { data: SectorDashboard }) {
  return <DashboardView data={data} />;
}
