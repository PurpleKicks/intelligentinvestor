import Link from "next/link";

import {
  loadDashboard,
  money,
  percent,
  shortDate,
  title,
  type ChainRow,
  type CompanyRow,
  type Dashboard,
  type RegimeRow,
} from "@/lib/api";
import "./results.css";

export const instant = false;

// The page uses plain global CSS (see results.css) because the project's custom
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
        <span className={styles.entity}>{row.entity}</span>
        <span className={stateClass(row.state)}>{row.state}</span>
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
        <span>{shortDate(chain.computed_at)}</span>
      </div>
    </div>
  );
}

function Opportunities({ companies }: { companies: CompanyRow[] }) {
  const ranked = companies
    .filter((company) => company.valuation?.upside !== null && company.valuation?.upside !== undefined)
    .sort((a, b) => (b.valuation?.upside ?? -Infinity) - (a.valuation?.upside ?? -Infinity))
    .slice(0, 12);

  return (
    <div className={`${styles.card} ${styles.tableWrap}`}>
      <table className={styles.table}>
        <thead>
          <tr>
            <th>Ticker</th>
            <th>Company</th>
            <th>Archetype</th>
            <th className={styles.num}>Price</th>
            <th className={styles.num}>Fair mid</th>
            <th className={styles.num}>Upside</th>
            <th className={styles.num}>Rev growth</th>
            <th className={styles.num}>Gross margin</th>
            <th>Confidence</th>
          </tr>
        </thead>
        <tbody>
          {ranked.map((company) => {
            const upside = signed(company.valuation?.upside);
            return (
              <tr key={company.company_id}>
                <td className={styles.ticker}>{company.ticker ?? "—"}</td>
                <td className={styles.companyName}>{company.name}</td>
                <td>
                  <span className={styles.tag}>{title(company.archetype)}</span>
                </td>
                <td className={styles.num}>{money(company.price, 2)}</td>
                <td className={styles.num}>{money(company.valuation?.fair_mid, 2)}</td>
                <td className={`${styles.num} ${upside.className}`}>{upside.text}</td>
                <td className={styles.num}>{percent(company.revenue_growth_yoy)}</td>
                <td className={styles.num}>{percent(company.gross_margin)}</td>
                <td>
                  <span className={styles.confidence}>
                    <span className={styles.confidenceDot} />
                    {percent(company.valuation?.confidence, 0)} · {company.valuation?.peer_count ?? 0}p
                  </span>
                </td>
              </tr>
            );
          })}
          {ranked.length === 0 && (
            <tr>
              <td colSpan={9} className={styles.empty}>
                No valuations yet. Run <code>ii fundamentals build</code>.
              </td>
            </tr>
          )}
        </tbody>
      </table>
    </div>
  );
}

function ReviewQueue({ review }: { review: Dashboard["review"] }) {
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
        </div>
      ))}
    </div>
  );
}

function DashboardView({ data }: { data: Dashboard }) {
  const { meta, regime, chains, companies, review } = data;
  const counts = meta.counts;
  const analysed = companies.filter((company) => company.valuation?.fair_mid).length;
  const filings = meta.filings.reduce((total, item) => total + item.filings, 0);

  return (
    <main className={styles.page}>
      <div className={styles.shell}>
        <header className={styles.topbar}>
          <div className={styles.brand}>
            <span className={styles.brandMark}>Intelligent Investor</span>
            <span className={styles.brandMeta}>healthcare supply chain</span>
          </div>
          <nav className={styles.nav}>
            <Link href="/" className={styles.navLink}>
              Home
            </Link>
            <Link href="/results" className={`${styles.navLink} ${styles.navLinkActive}`}>
              Results
            </Link>
            <span className={styles.navLink}>v{meta.version}</span>
          </nav>
        </header>

        <section className={styles.hero}>
          <div>
            <div className={styles.eyebrow}>&gt; live from postgres · no model at request time</div>
            <h1 className={styles.heroTitle}>What the market needs and cannot replace.</h1>
            <p className={styles.heroLede}>
              A first cut of the results layer: supply-chain chokepoints, point-in-time
              fundamentals, peer sets and an auditable valuation preview for the US healthcare
              universe. Every number links back to a filing, a price series or a public source.
            </p>
          </div>
          <div className={styles.metaBlock}>
            <span className={styles.statusPill}>
              <span className={styles.statusDot} />
              published data · local build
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
              <span className={styles.metaLabel}>Universe</span>
              <span className={styles.metaValue}>{counts.companies} healthcare names</span>
            </div>
            <div className={styles.metaRow}>
              <span className={styles.metaLabel}>Periodic filings</span>
              <span className={styles.metaValue}>{filings.toLocaleString()}</span>
            </div>
          </div>
        </section>

        <section className={styles.stats} aria-label="Dataset coverage">
          <div className={styles.stat}>
            <div className={styles.statLabel}>Companies</div>
            <div className={styles.statValue}>{counts.companies}</div>
            <div className={styles.statNote}>in vertical</div>
          </div>
          <div className={styles.stat}>
            <div className={styles.statLabel}>Fundamental rows</div>
            <div className={styles.statValue}>{counts.fundamental_rows.toLocaleString()}</div>
            <div className={styles.statNote}>10-K · 10-Q · 20-F</div>
          </div>
          <div className={styles.stat}>
            <div className={styles.statLabel}>Valued</div>
            <div className={styles.statValue}>{analysed}</div>
            <div className={styles.statNote}>peer multiples</div>
          </div>
          <div className={styles.stat}>
            <div className={styles.statLabel}>Price symbols</div>
            <div className={styles.statValue}>{counts.price_symbols}</div>
            <div className={styles.statNote}>{counts.price_rows.toLocaleString()} rows</div>
          </div>
          <div className={styles.stat}>
            <div className={styles.statLabel}>Graph nodes</div>
            <div className={styles.statValue}>{counts.graph_nodes.toLocaleString()}</div>
            <div className={styles.statNote}>{counts.graph_edges} live edges</div>
          </div>
          <div className={styles.stat}>
            <div className={styles.statLabel}>Review queue</div>
            <div className={styles.statValue}>{counts.review_edges}</div>
            <div className={styles.statNote}>hypothesis edges</div>
          </div>
        </section>

        <section className={styles.section}>
          <div className={styles.sectionHead}>
            <div>
              <div className={styles.sectionEyebrow}>01 · regime</div>
              <h2 className={styles.sectionTitle}>Market state</h2>
            </div>
            <div className={styles.sectionNote}>
              HMM probabilities from SPY, QQQ, XLV, XBI and IBB. Not a forecast.
            </div>
          </div>
          <div className={styles.grid3}>
            {regime.length > 0 ? (
              regime.slice(0, 6).map((row) => <RegimeCard key={row.entity} row={row} />)
            ) : (
              <div className={`${styles.card} ${styles.empty}`}>No regime snapshot yet.</div>
            )}
          </div>
        </section>

        <section className={styles.section}>
          <div className={styles.sectionHead}>
            <div>
              <div className={styles.sectionEyebrow}>02 · screen</div>
              <h2 className={styles.sectionTitle}>Largest gaps to peer fair value</h2>
            </div>
            <div className={styles.sectionNote}>
              Preview only: EV/Sales, P/E and FCF yield medians. Missing inputs are skipped, not
              guessed.
            </div>
          </div>
          <Opportunities companies={companies} />
        </section>

        <section className={styles.section}>
          <div className={styles.sectionHead}>
            <div>
              <div className={styles.sectionEyebrow}>03 · supply chain</div>
              <h2 className={styles.sectionTitle}>Chains and chokepoints</h2>
            </div>
            <div className={styles.sectionNote}>
              Depth-limited expansion toward raw materials. Chokepoints are scored from
              concentration, substitution and dependency.
            </div>
          </div>
          <div className={styles.grid3}>
            {chains.length > 0 ? (
              chains.slice(0, 6).map((chain) => <ChainCard key={chain.anchor_node} chain={chain} />)
            ) : (
              <div className={`${styles.card} ${styles.empty}`}>No chain summaries yet.</div>
            )}
          </div>
        </section>

        <section className={styles.section}>
          <div className={styles.sectionHead}>
            <div>
              <div className={styles.sectionEyebrow}>04 · evidence</div>
              <h2 className={styles.sectionTitle}>SEC review queue</h2>
            </div>
            <div className={styles.sectionNote}>
              Machine-extracted claims stay <code>hypothesis</code> until a reviewer accepts them.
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

        <footer className={styles.footer}>
          <span>
            <strong>Not investment advice.</strong> Public data only: SEC EDGAR, USGS, openFDA,
            FRED, yfinance.
          </span>
          <span>
            {companyLine(companies)} · data {shortDate(counts.latest_price)}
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

export default async function ResultsPage() {
  let data: Dashboard | null = null;
  let error: string | null = null;
  try {
    data = await loadDashboard();
  } catch (cause) {
    error = cause instanceof Error ? cause.message : "unknown error";
  }

  if (!data) {
    return (
      <main className={styles.page}>
        <div className={styles.shell}>
          <div className={`${styles.card} ${styles.empty}`} style={{ marginTop: 80 }}>
            <div className={styles.sectionEyebrow}>API unavailable</div>
            <h1 className={styles.heroTitle} style={{ fontSize: 32 }}>
              Start the results API.
            </h1>
            <p>
              Run <code>uv run uvicorn ii.api:app --port 8000</code> and reload this page.
            </p>
            <p className={styles.reviewMeta}>{error}</p>
          </div>
        </div>
      </main>
    );
  }

  return <DashboardView data={data} />;
}
