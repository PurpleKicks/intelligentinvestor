import Link from "next/link";

import {
  loadBacktest,
  loadPortfolio,
  money,
  number,
  percent,
  price,
  signedPercent,
  title,
  type BacktestRun,
  type PortfolioSnapshot,
} from "@/lib/api";
import "../dashboard.css";

export const instant = false;

function pct0(value: number | null | undefined): string {
  return percent(value ?? null, 0);
}

function EquityCurve({ run }: { run: BacktestRun }) {
  const points = run.monthly.filter((p) => p.spy_value !== null);
  if (points.length < 2) return null;
  const width = 960;
  const height = 260;
  const pad = 12;
  const all = points.flatMap((p) => [p.portfolio_value, p.spy_value ?? 0]);
  const min = Math.min(...all) * 0.98;
  const max = Math.max(...all) * 1.02;
  const x = (i: number) => pad + (i / (points.length - 1)) * (width - pad * 2);
  const y = (v: number) => height - pad - ((v - min) / Math.max(max - min, 1e-9)) * (height - pad * 2);
  const line = (key: "portfolio_value" | "spy_value") =>
    points.map((p, i) => `${x(i).toFixed(1)},${y(p[key] ?? 0).toFixed(1)}`).join(" ");
  return (
    <div className="ii-card" style={{ padding: 18 }}>
      <div className="ii-cardHead">
        <h3>Growth of 1.00 — portfolio vs SPY (next-open execution)</h3>
        <span className="ii-mono ii-faint">
          solid = model portfolio · dashed = SPY buy &amp; hold
        </span>
      </div>
      <svg viewBox={`0 0 ${width} ${height}`} width="100%" role="img" aria-label="Backtest equity curve">
        <polyline points={line("spy_value")} fill="none" stroke="#94a3b8" strokeWidth="1.5" strokeDasharray="5 4" />
        <polyline points={line("portfolio_value")} fill="none" stroke="#15803d" strokeWidth="2.5" />
      </svg>
      <div className="ii-mono ii-faint" style={{ display: "flex", justifyContent: "space-between" }}>
        <span>{points[0].date}</span>
        <span>
          portfolio {number(points[points.length - 1].portfolio_value, 3)} · SPY{" "}
          {number(points[points.length - 1].spy_value, 3)}
        </span>
        <span>{points[points.length - 1].date}</span>
      </div>
    </div>
  );
}

function SnapshotSection({ snap }: { snap: PortfolioSnapshot }) {
  const payload = snap.payload;
  const holdings = payload.holdings ?? [];
  return (
    <section className="ii-section">
      <div className="ii-sectionHead">
        <div>
          <div className="ii-sectionEyebrow">01 · model portfolio</div>
          <h2 className="ii-sectionTitle">Holdings as of {snap.as_of}</h2>
        </div>
        <div className="ii-sectionNote">
          Registry v{payload.registry_version} · geometric composite ranked, graph-gated,
          capped — residual is cash or T-bill proxy.
        </div>
      </div>

      <div className="ii-kpiGrid">
        <div className="ii-kpi">
          <span>cash / T-bill proxy</span>
          <strong>{percent(payload.cash_weight, 1)}</strong>
        </div>
        <div className="ii-kpi">
          <span>cash-switch weight</span>
          <strong>{percent(payload.cash_switch_weight, 1)}</strong>
        </div>
        <div className="ii-kpi">
          <span>market P(crash)</span>
          <strong>{percent(payload.p_crash_market, 0)}</strong>
        </div>
        <div className="ii-kpi">
          <span>eligible pool</span>
          <strong>{payload.counts?.eligible ?? 0} of {payload.counts?.candidates ?? 0} gated names</strong>
        </div>
      </div>

      <div className="ii-card ii-tableWrap">
        <table className="ii-table">
          <thead>
            <tr>
              <th>Ticker</th>
              <th>Company</th>
              <th className="ii-num">Weight</th>
              <th className="ii-num">Composite</th>
              <th className="ii-num">V / O / C / R</th>
              <th className="ii-num">Price</th>
              <th className="ii-num">Fair low–high</th>
              <th className="ii-num">EV (net)</th>
              <th>Thesis break</th>
            </tr>
          </thead>
          <tbody>
            {holdings.map((h) => {
              const comp = h.components ?? { v: null, o: null, c: null, r: null };
              return (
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
                  <td className="ii-num">{number(h.composite, 3)}</td>
                  <td className="ii-num">
                    {number(comp.v, 2)} / {number(comp.o, 2)} / {number(comp.c, 2)} / {number(comp.r, 2)}
                  </td>
                  <td className="ii-num">{price(h.price)}</td>
                  <td className="ii-num">
                    {money(h.fair_low, 0)}–{money(h.fair_high, 0)}
                  </td>
                  <td className="ii-num">{signedPercent(h.ev?.ev_return_net ?? null)}</td>
                  <td>
                    {h.thesis_break.length === 0 ? (
                      <span className="ii-tag">none</span>
                    ) : (
                      <span className="ii-tagWarn" title={h.thesis_break.join(" · ")}>
                        {h.thesis_break.length} active
                      </span>
                    )}
                  </td>
                </tr>
              );
            })}
            {holdings.length === 0 && (
              <tr>
                <td colSpan={9} className="ii-empty">
                  No holdings: the cash switch and the entry rule currently keep the model in
                  cash/T-bills. See excluded names below — nothing is silently dropped.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>

      {(payload.excluded ?? []).length > 0 && (
        <div className="ii-card ii-tableWrap" style={{ marginTop: 16 }}>
          <div className="ii-cardHead">
            <h3>Graph-qualified but not held</h3>
            <span className="ii-mono ii-faint">every exclusion carries its rule reason</span>
          </div>
          <table className="ii-table">
            <thead>
              <tr>
                <th>Ticker</th>
                <th>Why it is not held</th>
              </tr>
            </thead>
            <tbody>
              {payload.excluded.map((entry) => (
                <tr key={entry.ticker ?? "—"}>
                  <td className="ii-ticker">
                    {entry.ticker ? (
                      <a
                        className="ii-link"
                        href={`https://finance.yahoo.com/quote/${entry.ticker}`}
                        target="_blank"
                        rel="noreferrer"
                      >
                        {entry.ticker} ↗
                      </a>
                    ) : (
                      "—"
                    )}
                  </td>
                  <td className="ii-monoMuted">{entry.reasons.join(" · ")}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

function BacktestSection({ run }: { run: BacktestRun }) {
  const m = run.metrics;
  const years = Object.entries(m.by_calendar_year ?? {}).sort();
  const sensitivity = Object.entries(m.cost_sensitivity ?? {});
  return (
    <>
      <section className="ii-section">
        <div className="ii-sectionHead">
          <div>
            <div className="ii-sectionEyebrow">02 · backtest</div>
            <h2 className="ii-sectionTitle">
              {run.started_at} → {run.ended_at} (run #{run.run_id})
            </h2>
          </div>
          <div className="ii-sectionNote">
            Monthly signals on point-in-time fundamentals; next-open execution; 15 bps base cost.
            Graph, peer sets and the regime component are disclosed approximations (below).
          </div>
        </div>

        <div className="ii-kpiStrip">
          <div className="ii-kpi">
            <span>total return</span>
            <strong>{signedPercent(m.total_return ?? null)}</strong>
          </div>
          <div className="ii-kpi">
            <span>CAGR</span>
            <strong>{signedPercent(m.cagr ?? null)}</strong>
          </div>
          <div className="ii-kpi">
            <span>SPY total</span>
            <strong>{signedPercent(m.benchmark_total_return ?? null)}</strong>
          </div>
          <div className="ii-kpi">
            <span>excess CAGR</span>
            <strong>{signedPercent(m.excess_cagr_vs_spy ?? null)}</strong>
          </div>
          <div className="ii-kpi">
            <span>max drawdown</span>
            <strong>{percent(m.max_drawdown ?? null, 1)}</strong>
          </div>
          <div className="ii-kpi">
            <span>Sharpe (vs Rf)</span>
            <strong>{number(m.sharpe_vs_risk_free ?? null, 2)}</strong>
          </div>
        </div>

        <EquityCurve run={run} />

        <div className="ii-graphSplit" style={{ marginTop: 16 }}>
          <div className="ii-card ii-tableWrap">
            <div className="ii-cardHead"><h3>Calendar-year folds</h3></div>
            <table className="ii-table">
              <thead>
                <tr><th>Year</th><th className="ii-num">Return</th></tr>
              </thead>
              <tbody>
                {years.map(([year, value]) => (
                  <tr key={year}>
                    <td>{year}</td>
                    <td className="ii-num">{signedPercent(value)}</td>
                  </tr>
                ))}
                {years.length === 0 && (
                  <tr><td colSpan={2} className="ii-empty">No yearly folds.</td></tr>
                )}
              </tbody>
            </table>
          </div>
          <div className="ii-card ii-tableWrap">
            <div className="ii-cardHead"><h3>Cost sensitivity (final value of 1.00)</h3></div>
            <table className="ii-table">
              <thead>
                <tr><th>Scenario</th><th className="ii-num">Final value</th><th className="ii-num">Cost drag</th></tr>
              </thead>
              <tbody>
                {sensitivity.map(([label, value]) => (
                  <tr key={label}>
                    <td>{title(label)}</td>
                    <td className="ii-num">{number(value.final_value, 3)}</td>
                    <td className="ii-num">{number(value.total_cost, 4)}</td>
                  </tr>
                ))}
                {sensitivity.length === 0 && (
                  <tr><td colSpan={3} className="ii-empty">No sensitivity runs.</td></tr>
                )}
              </tbody>
            </table>
          </div>
        </div>
      </section>

      <section className="ii-section">
        <div className="ii-sectionHead">
          <div>
            <div className="ii-sectionEyebrow">03 · bias checks</div>
            <h2 className="ii-sectionTitle">What this backtest does and does not prove</h2>
          </div>
          <div className="ii-sectionNote">
            Honest labelling over flattering numbers: survivorship fails openly; graph and peer
            point-in-time are partial.
          </div>
        </div>
        <div className="ii-card ii-tableWrap">
          <table className="ii-table">
            <thead>
              <tr>
                <th>Check</th>
                <th>Status</th>
                <th>Evidence / limitation</th>
              </tr>
            </thead>
            <tbody>
              {run.bias_checks.map((check) => (
                <tr key={check.check}>
                  <td className="ii-mono">{check.check}</td>
                  <td>
                    <span className={check.status === "pass" ? "ii-tag" : "ii-tagWarn"}>
                      {title(check.status)}
                    </span>
                  </td>
                  <td className="ii-monoMuted">{check.note}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="ii-note">
          What would make this fail: the qualified pool is tiny (5 names) because most companies
          have no published graph edge yet; historical selection therefore rests on today&apos;s
          graph. Treat the curve as a plumbing test of the methodology, not evidence of edge,
          until the graph widens and HMM regime probabilities are stored historically.
        </p>
      </section>
    </>
  );
}

export default async function PortfolioPage() {
  let snap: PortfolioSnapshot | null = null;
  let run: BacktestRun | null = null;
  let error: string | null = null;
  try {
    [snap, run] = await Promise.all([
      loadPortfolio().catch(() => null),
      loadBacktest().catch(() => null),
    ]);
    if (!snap && !run) error = "no snapshot or backtest yet";
  } catch (cause) {
    error = cause instanceof Error ? cause.message : "unknown error";
  }

  return (
    <main className="ii-page">
      <div className="ii-shell">
        <header className="ii-topbar">
          <div className="ii-brand">
            <span className="ii-brandMark">Intelligent Investor</span>
            <span className="ii-brandMeta">model portfolio · paper track record</span>
          </div>
          <nav className="ii-nav">
            <Link href="/" className="ii-navLink">Home</Link>
            <Link href="/sectors" className="ii-navLink">Sectors</Link>
            <Link href="/sectors/health_care" className="ii-navLink">Health care</Link>
            <Link href="/graph" className="ii-navLink">Graph</Link>
            <span className="ii-navLink ii-navLinkActive">Portfolio</span>
          </nav>
        </header>

        <section className="ii-hero">
          <div>
            <div className="ii-eyebrow">&gt; phase 6 · paper portfolio, not advice</div>
            <h1 className="ii-heroTitle">The model portfolio and its honest backtest.</h1>
            <p className="ii-heroLede">
              Rankings come from a versioned registry: geometric composite of valuation gap,
              oversubscription, chokepoint durability and regime fit — behind the graph gate,
              under hard caps, with a gradual cash switch. A crashed market or an empty entry
              list means cash, and the page says why.
            </p>
          </div>
        </section>

        {error && !snap && !run ? (
          <div className="ii-card ii-empty">
            Nothing published yet. Run <code>ii portfolio build</code> and{" "}
            <code>ii portfolio backtest</code>, then reload. <code>{error}</code>
          </div>
        ) : (
          <>
            {snap ? (
              <SnapshotSection snap={snap} />
            ) : (
              <div className="ii-card ii-empty" style={{ marginTop: 32 }}>
                No portfolio snapshot yet. Run <code>ii portfolio build</code>.
              </div>
            )}
            {run && <BacktestSection run={run} />}
          </>
        )}

        <footer className="ii-footer">
          <span>
            <strong>Not investment advice.</strong> Model/paper portfolio from public data only:
            SEC EDGAR, USGS, openFDA, FRED, yfinance.
          </span>
          <span>{pct0(snap?.payload.cash_weight)} cash · registry v{snap?.registry_version ?? "—"}</span>
        </footer>
      </div>
    </main>
  );
}
