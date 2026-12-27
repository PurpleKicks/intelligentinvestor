import Link from "next/link";

import {
  money,
  number,
  percent,
  price,
  signedPercent,
  title,
  type PipelineProgram,
  type RankingSnapshot,
  type SectorPortfolio,
} from "@/lib/api";

// Sector-scoped sections shared by the within-sector portfolio page.
// (Master assembly lives on /portfolio; these are pre-regime views.)

export function RankingSection({ ranking }: { ranking: RankingSnapshot }) {
  const payload = ranking.payload;
  const rows = (payload.ranked ?? []).slice(0, 20);
  return (
    <section className="ii-section">
      <div className="ii-sectionHead">
        <div>
          <div className="ii-sectionEyebrow">00 · healthcare catch ranking (pre-regime)</div>
          <h2 className="ii-sectionTitle">Top risers before the hype — sector view</h2>
        </div>
        <div className="ii-sectionNote">
          No market/sector risk overlay in this table (applied only at the final
          multi-sector portfolio step). Score = value ratio (promise/fair vs price),
          oversubscription, chokepoint, and clinical signal. 
        </div>
      </div>
      <div className="ii-card ii-tableWrap">
        <table className="ii-table">
          <thead>
            <tr>
              <th className="ii-num">#</th>
              <th>Ticker</th>
              <th>Company</th>
              <th className="ii-num">Catch</th>
              <th className="ii-num">Promise/fair ÷ price</th>
              <th>Regime tag</th>
              <th className="ii-num">Oversub</th>
              <th className="ii-num">Choke</th>
              <th>Signal</th>
              <th>Graph</th>
              <th>Next catalyst</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.ticker}>
                <td className="ii-num">{row.rank}</td>
                <td className="ii-ticker">
                  <a
                    className="ii-link"
                    href={`https://finance.yahoo.com/quote/${row.ticker}`}
                    target="_blank"
                    rel="noreferrer"
                  >
                    {row.ticker} ↗
                  </a>
                </td>
                <td className="ii-companyName">
                  <Link className="ii-linkMuted" href={`/company/${row.ticker}`}>
                    {row.name}
                  </Link>
                  <div className="ii-mono ii-faint">{title(row.archetype ?? "")}</div>
                </td>
                <td className="ii-num">{number(row.catch_score, 1)}</td>
                <td className="ii-num">{number(row.value_ratio, 2)}x</td>
                <td>
                  {row.regime_tag ? (
                    <span className={row.regime_tag === "overvalued" ? "ii-tagWarn" : "ii-tag"}>
                      {title(row.regime_tag)}
                    </span>
                  ) : (
                    <span className="ii-tag">n/a</span>
                  )}
                </td>
                <td className="ii-num">{number(row.oversub_score, 0)}</td>
                <td className="ii-num">{number(row.best_chokepoint, 0)}</td>
                <td>{title(String(row.signal ?? "—"))}</td>
                <td>
                  <span className={row.graph_qualified ? "ii-tag" : "ii-tagWarn"}>
                    {row.graph_qualified ? "qualified" : title(row.graph_qualification ?? "unmapped")}
                  </span>
                </td>
                <td className="ii-monoMuted">
                  {row.next_catalyst
                    ? `${row.next_catalyst.date} · ${row.next_catalyst.intervention}`
                    : "—"}
                </td>
              </tr>
            ))}
            {rows.length === 0 && (
              <tr>
                <td colSpan={11} className="ii-empty">
                  No ranking snapshot yet. Run <code>ii ranking build</code>.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </section>
  );
}



function SleeveChart({ sub }: { sub: SectorPortfolio }) {
  const series = sub.performance?.series ?? [];
  if (series.length === 0) {
    return (
      <div className="ii-card" style={{ padding: 18, marginTop: 16 }}>
        <h3>Sleeve performance since inception (indexed, inception = 100)</h3>
        <p className="ii-faint">
          No price data after inception yet (latest price:{" "}
          {sub.performance?.latest_price_date ?? "none"}). Run{" "}
          <code>ii ingest prices --companies</code> to backfill — performance is computed
          live from stored daily prices, so the full daily path appears once prices land.
        </p>
      </div>
    );
  }
  const width = 960;
  const height = 220;
  const pad = 12;
  const values = series.flatMap((pt) => [pt.sleeve_indexed, pt.spy_indexed ?? pt.sleeve_indexed]);
  const min = Math.min(...values) * 0.995;
  const max = Math.max(...values) * 1.005;
  const span = Math.max(max - min, 1e-9);
  const x = (i: number) =>
    series.length === 1 ? width / 2 : pad + (i / (series.length - 1)) * (width - pad * 2);
  const y = (v: number) => height - pad - ((v - min) / span) * (height - pad * 2);
  const line = (key: "sleeve_indexed" | "spy_indexed") =>
    series
      .map((pt, i) => (pt[key] === null ? null : `${x(i).toFixed(1)},${y(pt[key] as number).toFixed(1)}`))
      .filter(Boolean)
      .join(" ");
  const last = series[series.length - 1];
  return (
    <div className="ii-card" style={{ padding: 18, marginTop: 16 }}>
      <div className="ii-cardHead">
        <h3>Sleeve performance since inception (indexed, inception = 100)</h3>
        <span className="ii-mono ii-faint">solid = sleeve · dashed = SPY</span>
      </div>
      <svg viewBox={`0 0 ${width} ${height}`} width="100%" role="img" aria-label="Sub-portfolio performance chart">
        {series.length > 1 && (
          <>
            <polyline points={line("spy_indexed")} fill="none" stroke="#94a3b8" strokeWidth="1.5" strokeDasharray="5 4" />
            <polyline points={line("sleeve_indexed")} fill="none" stroke="#15803d" strokeWidth="2.5" />
          </>
        )}
        <circle cx={x(series.length - 1)} cy={y(last.sleeve_indexed)} r="4" fill="#15803d" />
      </svg>
      <div className="ii-mono ii-faint" style={{ display: "flex", justifyContent: "space-between" }}>
        <span>{series[0].date}</span>
        <span>
          sleeve {number(last.sleeve_indexed, 2)} · SPY{" "}
          {last.spy_indexed === null ? "—" : number(last.spy_indexed, 2)}
        </span>
        <span>{last.date}</span>
      </div>
    </div>
  );
}

export function SubPortfolioSection({ sub }: { sub: SectorPortfolio }) {
  const payload = sub.payload;
  const perf = sub.performance;
  const growthByTicker = new Map((perf?.holdings ?? []).map((h) => [h.ticker, h.growth_multiple]));
  return (
    <section className="ii-section">
      <div className="ii-sectionHead">
        <div>
          <div className="ii-sectionEyebrow">01 · healthcare sub-portfolio (pre-regime)</div>
          <h2 className="ii-sectionTitle">Fully invested sleeve — no cash switch here</h2>
        </div>
        <div className="ii-sectionNote">
          Cash allocation is the master portfolio&apos;s job once all sectors exist. This sleeve
          tracks forward paper performance from inception ({perf?.inception_date} = 100).
        </div>
      </div>
      <div className="ii-kpiStrip">
        <div className="ii-kpi">
          <span>indexed value</span>
          <strong>{number(perf?.indexed_value_100 ?? 100, 2)}</strong>
        </div>
        <div className="ii-kpi">
          <span>return since inception</span>
          <strong>{signedPercent(perf?.total_return ?? null)}</strong>
        </div>
        <div className="ii-kpi">
          <span>invested</span>
          <strong>{percent(payload.fully_invested, 0)}</strong>
        </div>
        <div className="ii-kpi">
          <span>holdings</span>
          <strong>{payload.holdings.length}</strong>
        </div>
        <div className="ii-kpi">
          <span>annualized return</span>
          <strong>{perf?.annualized_return === null || perf?.annualized_return === undefined ? "—" : signedPercent(perf.annualized_return)}</strong>
        </div>
        <div className="ii-kpi">
          <span>days held</span>
          <strong>{perf?.days_held ?? 0}</strong>
        </div>
        <div className="ii-kpi">
          <span>prices as of</span>
          <strong>{perf?.latest_price_date ?? "—"}</strong>
        </div>
        <div className="ii-kpi">
          <span>top holding</span>
          <strong>{payload.holdings[0] ? `${payload.holdings[0].ticker} ${percent(payload.holdings[0].weight, 1)}` : "—"}</strong>
        </div>
      </div>
      <SleeveChart sub={sub} />
      <div className="ii-card ii-tableWrap" style={{ marginTop: 16 }}>
        <table className="ii-table">
          <thead>
            <tr>
              <th>Ticker</th>
              <th>Company</th>
              <th className="ii-num">Weight</th>
              <th className="ii-num">Catch</th>
              <th className="ii-num">Value ÷ price</th>
              <th className="ii-num">Inception price</th>
              <th className="ii-num">Growth since inception</th>
            </tr>
          </thead>
          <tbody>
            {payload.holdings.map((h) => (
              <tr key={h.ticker}>
                <td className="ii-ticker">
                  <a
                    className="ii-link"
                    href={`https://finance.yahoo.com/quote/${h.ticker}`}
                    target="_blank"
                    rel="noreferrer"
                  >
                    {h.ticker} ↗
                  </a>
                </td>
                <td className="ii-companyName">
                  <Link className="ii-linkMuted" href={`/company/${h.ticker}`}>
                    {h.name}
                  </Link>
                </td>
                <td className="ii-num">{percent(h.weight, 2)}</td>
                <td className="ii-num">{number(h.catch_score, 1)}</td>
                <td className="ii-num">{number(h.value_ratio, 2)}x</td>
                <td className="ii-num">{price(h.price_at_inception)}</td>
                <td className="ii-num">
                  {growthByTicker.has(h.ticker) ? `${number(growthByTicker.get(h.ticker), 3)}x` : "—"}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

export function CatalystsSection({ programs }: { programs: PipelineProgram[] }) {
  const now = new Date();
  const windowStart = new Date(now.getTime() - 180 * 86400000);
  const windowEnd = new Date(now.getTime() + 548 * 86400000);
  const upcoming = programs
    .filter((p) => {
      if (!p.primary_completion_date) return false;
      const d = new Date(p.primary_completion_date);
      return d >= windowStart && d <= windowEnd;
    })
    .sort((a, b) => String(a.primary_completion_date).localeCompare(String(b.primary_completion_date)))
    .slice(0, 18);
  return (
    <section className="ii-section">
      <div className="ii-sectionHead">
        <div>
          <div className="ii-sectionEyebrow">03 · catalyst calendar</div>
          <h2 className="ii-sectionTitle">Readouts ahead — the forward-looking output</h2>
        </div>
        <div className="ii-sectionNote">
          ClinicalTrials.gov primary-completion dates, −6 to +18 months. Readout disclosure
          typically follows primary completion by weeks to months.
        </div>
      </div>
      <div className="ii-card ii-tableWrap">
        <table className="ii-table">
          <thead>
            <tr>
              <th>Expected</th>
              <th>Ticker</th>
              <th>Company</th>
              <th>Intervention</th>
              <th>Phase</th>
              <th>Status</th>
              <th className="ii-num">Enrollment</th>
            </tr>
          </thead>
          <tbody>
            {upcoming.map((p) => (
              <tr key={p.nct_id}>
                <td className="ii-mono">{p.primary_completion_date ?? "—"}</td>
                <td className="ii-ticker">
                  {p.ticker ? (
                    <a
                      className="ii-link"
                      href={`https://finance.yahoo.com/quote/${p.ticker}`}
                      target="_blank"
                      rel="noreferrer"
                    >
                      {p.ticker} ↗
                    </a>
                  ) : (
                    "—"
                  )}
                </td>
                <td className="ii-companyName">
                  {p.ticker ? (
                    <Link className="ii-linkMuted" href={`/company/${p.ticker}`}>
                      {p.name}
                    </Link>
                  ) : (
                    p.name
                  )}
                </td>
                <td>
                  {p.intervention_name}
                  <div className="ii-mono ii-faint">{p.nct_id}</div>
                </td>
                <td>{(p.phases ?? []).map((ph) => title(ph.toLowerCase())).join(" / ") || "—"}</td>
                <td>{title((p.overall_status ?? "").toLowerCase())}</td>
                <td className="ii-num">{number(p.enrollment, 0)}</td>
              </tr>
            ))}
            {upcoming.length === 0 && (
              <tr>
                <td colSpan={7} className="ii-empty">
                  No primary completions in the window for ingested tickers. Run{" "}
                  <code>ii ingest trials</code> to refresh.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
      <p className="ii-note">
        Backtesting was retired on 2026-12-10 (user decision): the strategy is forward-looking
        valuation — catalyst timing, probability revision, and price-implied expectations.
        Historical backtest outputs remain in the database as plumbing checks only.
      </p>
    </section>
  );
}

