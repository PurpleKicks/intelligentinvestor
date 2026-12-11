import Link from "next/link";

import {
  loadPipeline,
  loadPortfolio,
  loadRanking,
  loadSectorPortfolio,
  money,
  number,
  percent,
  price,
  signedPercent,
  title,
  type PipelineProgram,
  type PortfolioSnapshot,
  type RankingSnapshot,
  type SectorPortfolio,
} from "@/lib/api";
import "../dashboard.css";

export const instant = false;


function RankingSection({ ranking }: { ranking: RankingSnapshot }) {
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
          oversubscription, chokepoint, and clinical signal. Registry v{payload.registry_version}.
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


function SubPortfolioSection({ sub }: { sub: SectorPortfolio }) {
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
          <span>prices as of</span>
          <strong>{perf?.latest_price_date ?? "—"}</strong>
        </div>
        <div className="ii-kpi">
          <span>top holding</span>
          <strong>{payload.holdings[0] ? `${payload.holdings[0].ticker} ${percent(payload.holdings[0].weight, 1)}` : "—"}</strong>
        </div>
      </div>
      <div className="ii-card ii-tableWrap">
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

function SnapshotSection({ snap }: { snap: PortfolioSnapshot }) {
  const payload = snap.payload;
  const holdings = payload.holdings ?? [];
  const shadow = payload.shadow_holdings ?? [];
  return (
    <section className="ii-section">
      <div className="ii-sectionHead">
        <div>
          <div className="ii-sectionEyebrow">02 · regime-applied snapshot (master step)</div>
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
  let ranking: RankingSnapshot | null = null;
  let sub: SectorPortfolio | null = null;
  let programs: PipelineProgram[] = [];
  let error: string | null = null;
  try {
    [snap, ranking, sub, programs] = await Promise.all([
      loadPortfolio().catch(() => null),
      loadRanking().catch(() => null),
      loadSectorPortfolio().catch(() => null),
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

        {ranking && <RankingSection ranking={ranking} />}
        {sub && <SubPortfolioSection sub={sub} />}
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
