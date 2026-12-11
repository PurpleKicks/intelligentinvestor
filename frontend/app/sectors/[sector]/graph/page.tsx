import Link from "next/link";

import SectorTabs from "@/components/SectorTabs";
import SiteNav from "@/components/SiteNav";
import { loadChainsForSector, loadSectors, shortDate, type ChainRow } from "@/lib/api";
import GraphExplorer from "../../../graph/graph-explorer";
import "../../../dashboard.css";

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

export default async function SectorGraphPage({
  params,
  searchParams,
}: {
  params: Promise<{ sector: string }>;
  searchParams: Promise<{ [key: string]: string | string[] | undefined }>;
}) {
  const { sector } = await params;
  let chains: ChainRow[] = [];
  let error: string | null = null;
  try {
    chains = await loadChainsForSector(sector);
  } catch (cause) {
    error = cause instanceof Error ? cause.message : "unknown error";
  }
  const sectors = await loadSectors().catch(() => []);
  const current = sectors.find((s) => s.sector_key === sector) ?? null;
  const sp = await searchParams;
  const requested = sp.anchor;
  const initialAnchor = typeof requested === "string" ? requested : undefined;

  return (
    <main className="ii-page">
      <div className="ii-shell">
        <SiteNav />
        {current && <SectorTabs sectorKey={sector} sectorLabel={current.label} />}

        <section className="ii-hero">
          <div>
            <div className="ii-eyebrow">&gt; {current?.label ?? sector} · supply-chain graph</div>
            <h1 className="ii-heroTitle">The chain behind the demand.</h1>
            <p className="ii-heroLede">
              Bill-of-materials decomposition from each breakthrough platform down to fundamental
              elements. Click a node to inspect its chokepoint scores — and who supplies it.
            </p>
          </div>
        </section>

        {error ? (
          <div className="ii-card ii-empty">
            Could not load chains for {sector}. Start the API on port 8000. <code>{error}</code>
          </div>
        ) : chains.length === 0 ? (
          <div className="ii-card ii-empty">
            No chains computed for {current?.label ?? sector} yet. Run{" "}
            <code>ii graph seed all</code> and <code>ii graph compute --yes</code>.{" "}
            <Link className="ii-link" href={`/sectors/${sector}`}>
              ← Sector overview
            </Link>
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
                  Hypothesis edges are visible in the explorer but excluded from scores.
                </div>
              </div>
              <ChainStrip chains={chains} />
            </section>
            <GraphExplorer chains={chains} initialAnchor={initialAnchor} />
          </>
        )}
      </div>
    </main>
  );
}
