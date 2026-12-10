import Link from "next/link";

import {
  loadPipeline,
  loadPortfolio,
  money,
  number,
  percent,
  price,
  signedPercent,
  title,
  type PipelineProgram,
  type PortfolioSnapshot,
} from "@/lib/api";
import "../dashboard.css";

export const instant = false;

function SnapshotSection({ snap }: { snap: PortfolioSnapshot }) {
  const payload = snap.payload;
  const holdings = payload.holdings ?? [];
  const shadow = payload.shadow_holdings ?? [];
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

      {shadow.length > 0 && (
        <div className="ii-card ii-tableWrap" style={{ marginTop: 16 }}>
          <div className="ii-cardHead">
            <h3>Shadow book (blocked by cash switch)</h3>
            <span className="ii-mono ii-faint">what full investment would hold today</span>
          </div>
          <table className="ii-table">
            <thead>
              <tr>
                <th>Ticker</th>
                <th>Company</th>
                <th className="ii-num">Weight at full investment</th>
                <th className="ii-num">Composite</th>
                <th className="ii-num">Price</th>
                <th className="ii-num">Fair mid</th>
              </tr>
            </thead>
            <tbody>
              {shadow.map((h) => (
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
                  <td className="ii-num">{percent(h.weight_at_full_investment, 2)}</td>
                  <td className="ii-num">{number(h.composite, 3)}</td>
                  <td className="ii-num">{price(h.price)}</td>
                  <td className="ii-num">{money(h.fair_mid, 0)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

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

function CatalystsSection({ programs }: { programs: PipelineProgram[] }) {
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
          <div className="ii-sectionEyebrow">02 · catalyst calendar</div>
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

export default async function PortfolioPage() {
  let snap: PortfolioSnapshot | null = null;
  let programs: PipelineProgram[] = [];
  let error: string | null = null;
  try {
    [snap, programs] = await Promise.all([
      loadPortfolio().catch(() => null),
      loadPipeline().catch(() => [] as PipelineProgram[]),
    ]);
    if (!snap) error = "no snapshot yet";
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
            <div className="ii-eyebrow">&gt; phase 6 + 4D · forward-looking, not advice</div>
            <h1 className="ii-heroTitle">The model portfolio and what happens next.</h1>
            <p className="ii-heroLede">
              Rankings come from a versioned registry: geometric composite of valuation gap,
              oversubscription, chokepoint durability and regime fit — behind the graph gate,
              under hard caps, with a gradual cash switch. Clinical-stage names are valued by
              rNPV sum-of-the-parts (docs/11); the catalyst calendar below is the forward output.
            </p>
          </div>
        </section>

        {snap ? (
          <SnapshotSection snap={snap} />
        ) : (
          <div className="ii-card ii-empty" style={{ marginTop: 32 }}>
            No portfolio snapshot yet. Run <code>ii portfolio build</code>.{" "}
            {error ? <code>{error}</code> : null}
          </div>
        )}
        <CatalystsSection programs={programs} />

        <footer className="ii-footer">
          <span>
            <strong>Not investment advice.</strong> Model/paper portfolio from public data only:
            SEC EDGAR, USGS, openFDA, FRED, yfinance, ClinicalTrials.gov.
          </span>
          <span>{percent(snap?.payload.cash_weight ?? null, 0)} cash · registry v{snap?.registry_version ?? "—"}</span>
        </footer>
      </div>
    </main>
  );
}
