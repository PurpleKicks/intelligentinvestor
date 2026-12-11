import Link from "next/link";

import GlobalSearch from "@/components/GlobalSearch";

import { loadChains, shortDate, type ChainRow } from "@/lib/api";
import GraphExplorer from "./graph-explorer";
import "../dashboard.css";

export const instant = false;

function shortId(value: string): string {
  return value.replace(/^[a-z_]+:/, "").replaceAll("_", " ");
}

function ChainStrip({ chains }: { chains: ChainRow[] }) {
  return (
    <div className="ii-grid4">
      {chains.map((chain) => (
        <div key={chain.anchor_node} className="ii-card ii-regimeCard">
          <div className="ii-chainHead">
            <span className="ii-chainName">{shortId(chain.anchor_node)}</span>
            <span className="ii-tag">{chain.chain_version}</span>
          </div>
          <div className="ii-chainMetrics">
            <span className="ii-chainMetric">
              nodes <strong>{chain.node_count}</strong>
            </span>
            <span className="ii-chainMetric">
              edges <strong>{chain.edge_count}</strong>
            </span>
            <span className="ii-chainMetric">
              depth <strong>{chain.max_depth}</strong>
            </span>
          </div>
          <div className="ii-chainFoot">
            <span>{chain.countries?.length ?? 0} countries</span>
            <span>{shortDate(chain.computed_at)}</span>
          </div>
        </div>
      ))}
    </div>
  );
}

export default async function GraphPage({
  searchParams,
}: {
  searchParams: Promise<{ [key: string]: string | string[] | undefined }>;
}) {
  let chains: ChainRow[] = [];
  let error: string | null = null;
  try {
    chains = await loadChains();
  } catch (cause) {
    error = cause instanceof Error ? cause.message : "unknown error";
  }
  const params = await searchParams;
  const requested = params.anchor;
  const initialAnchor = typeof requested === "string" ? requested : undefined;

  return (
    <main className="ii-page">
      <div className="ii-shell">
        <header className="ii-topbar">
          <div className="ii-brand">
            <span className="ii-brandMark">Intelligent Investor</span>
            <span className="ii-brandMeta">supply-chain graph</span>
          </div>
          <nav className="ii-nav">
            <GlobalSearch />
            <Link href="/" className="ii-navLink">
              Home
            </Link>
            <Link href="/sectors" className="ii-navLink">
              Sectors
            </Link>
            <Link href="/sectors/health_care" className="ii-navLink">
              Health care
            </Link>
            <Link href="/graph" className="ii-navLink ii-navLinkActive">
              Graph
            </Link>
            <Link href="/portfolio" className="ii-navLink">Portfolio</Link>
          </nav>
        </header>

        <section className="ii-hero">
          <div>
            <div className="ii-eyebrow">&gt; nodes, edges and evidence</div>
            <h1 className="ii-heroTitle">The chain behind the demand.</h1>
            <p className="ii-heroLede">
              Depth-limited traversal from a demand anchor toward materials, components and
              companies. Node colour is node type; thick borders are computed chokepoints.
              Dashed amber edges are machine-extracted hypotheses and are excluded from scores.
            </p>
          </div>
          <div className="ii-metaBlock">
            <span className="ii-statusPill">
              <span className="ii-statusDot" />
              published graph
            </span>
            <div className="ii-metaRow">
              <span className="ii-metaLabel">Chains</span>
              <span className="ii-metaValue">{chains.length}</span>
            </div>
            <div className="ii-metaRow">
              <span className="ii-metaLabel">Nodes</span>
              <span className="ii-metaValue">
                {chains.reduce((total, chain) => total + chain.node_count, 0)}
              </span>
            </div>
            <div className="ii-metaRow">
              <span className="ii-metaLabel">Edges</span>
              <span className="ii-metaValue">
                {chains.reduce((total, chain) => total + chain.edge_count, 0)}
              </span>
            </div>
          </div>
        </section>

        {error ? (
          <div className="ii-card ii-empty">
            Could not load chains. Start the API on port 8000. <code>{error}</code>
          </div>
        ) : (
          <>
            <section className="ii-section">
              <div className="ii-sectionHead">
                <div>
                  <div className="ii-sectionEyebrow">01 · coverage</div>
                  <h2 className="ii-sectionTitle">Published chains</h2>
                </div>
                <div className="ii-sectionNote">
                  Coverage is the share of nodes with a published evidence edge. Hypothesis edges
                  are visible but do not contribute.
                </div>
              </div>
              <ChainStrip chains={chains} />
            </section>

            <section className="ii-section">
              <div className="ii-sectionHead">
                <div>
                  <div className="ii-sectionEyebrow">02 · explorer</div>
                  <h2 className="ii-sectionTitle">Walk the graph</h2>
                </div>
                <div className="ii-sectionNote">
                  Click a node to inspect properties and chokepoint sub-scores. Click a company
                  node to open its valuation.
                </div>
              </div>
              <GraphExplorer chains={chains} initialAnchor={initialAnchor} />
            </section>
          </>
        )}

        <footer className="ii-footer">
          <span>
            <strong>Not investment advice.</strong> Graph evidence from SEC filings, USGS and
            openFDA labels. Hypothesis edges require review.
          </span>
          <span>README: docs/03-knowledge-graph.md</span>
        </footer>
      </div>
    </main>
  );
}
