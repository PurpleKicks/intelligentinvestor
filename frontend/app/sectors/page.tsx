import Link from "next/link";

import GlobalSearch from "@/components/GlobalSearch";

import { loadSectors, type Sector } from "@/lib/api";
import "../dashboard.css";

export const instant = false;

function SectorCard({ sector }: { sector: Sector }) {
  return (
    <Link
      href={`/sectors/${sector.sector_key}`}
      className="ii-card ii-sectorCard"
      aria-label={`Open ${sector.label}`}
    >
      <div className="ii-sectorHead">
        <div>
          <div className="ii-sectionEyebrow">
            {sector.is_active ? "built vertical" : "structure only"}
          </div>
          <h2 className="ii-sectorName">{sector.label}</h2>
        </div>
        <span className={`ii-tag ${sector.is_active ? "ii-tagActive" : ""}`}>
          {sector.etf_symbol ?? "—"}
        </span>
      </div>
      <p className="ii-sectorNote">
        {sector.is_active
          ? "Supply-chain graph, point-in-time fundamentals, gated valuation and company risk."
          : "Mapped companies and taxonomy are present. The vertical build and graph are next."}
      </p>
      <div className="ii-sectorMetrics">
        <span>
          companies <strong>{sector.companies}</strong>
        </span>
        <span>
          in vertical <strong>{sector.vertical_companies}</strong>
        </span>
        <span>
          classified <strong>{sector.classified}</strong>
        </span>
      </div>
      <div className="ii-sectorFoot">
        <span>{sector.short_label}</span>
        <span className="ii-link">{sector.is_active ? "open dashboard →" : "view structure →"}</span>
      </div>
    </Link>
  );
}

export default async function SectorsPage() {
  let sectors: Sector[] = [];
  let error: string | null = null;
  try {
    sectors = await loadSectors();
  } catch (cause) {
    error = cause instanceof Error ? cause.message : "unknown error";
  }

  const active = sectors.filter((sector) => sector.is_active);
  const companies = sectors.reduce((total, sector) => total + sector.companies, 0);

  return (
    <main className="ii-page">
      <div className="ii-shell">
        <header className="ii-topbar">
          <div className="ii-brand">
            <span className="ii-brandMark">Intelligent Investor</span>
            <span className="ii-brandMeta">eleven-sector dashboard</span>
          </div>
          <nav className="ii-nav">
            <GlobalSearch />
            <Link href="/" className="ii-navLink">
              Home
            </Link>
            <Link href="/sectors" className="ii-navLink ii-navLinkActive">
              Sectors
            </Link>
            <Link href="/graph" className="ii-navLink">
              Graph
            </Link>
            <Link href="/portfolio" className="ii-navLink">Portfolio</Link>
          </nav>
        </header>

        <section className="ii-hero">
          <div>
            <div className="ii-eyebrow">&gt; sector index · health care is one of eleven</div>
            <h1 className="ii-heroTitle">Pick a sector. Then go down the chain.</h1>
            <p className="ii-heroLede">
              The product is sector-first. Every page keeps the same three-level risk hierarchy —
              market, sector, then idiosyncratic stock — and only ranks companies that pass the
              supply-chain graph gate. All eleven sectors are built; health care was the
              reference vertical the others were templated from.
            </p>
          </div>
          <div className="ii-metaBlock">
            <span className="ii-statusPill">
              <span className="ii-statusDot" />
              eleven-sector taxonomy
            </span>
            <div className="ii-metaRow">
              <span className="ii-metaLabel">Sectors</span>
              <span className="ii-metaValue">{sectors.length}</span>
            </div>
            <div className="ii-metaRow">
              <span className="ii-metaLabel">Built verticals</span>
              <span className="ii-metaValue">{active.length}</span>
            </div>
            <div className="ii-metaRow">
              <span className="ii-metaLabel">Mapped companies</span>
              <span className="ii-metaValue">{companies}</span>
            </div>
            <div className="ii-metaRow">
              <span className="ii-metaLabel">Ranking rule</span>
              <span className="ii-metaValue">graph gate first</span>
            </div>
          </div>
        </section>

        {error ? (
          <div className="ii-card ii-empty">
            Could not load sectors. Start the API on port 8000. <code>{error}</code>
          </div>
        ) : (
          <section className="ii-section">
            <div className="ii-sectionHead">
              <div>
                <div className="ii-sectionEyebrow">01 · sectors</div>
                <h2 className="ii-sectionTitle">The eleven-sector map</h2>
              </div>
              <div className="ii-sectionNote">
                Sector labels are a reviewable mapping from the vendor labels in the seed file,
                not a direct copy. Health care remains a vertical, not the default page.
              </div>
            </div>
            <div className="ii-grid3 ii-sectorGrid">
              {sectors.map((sector) => (
                <SectorCard key={sector.sector_key} sector={sector} />
              ))}
            </div>
          </section>
        )}

        <footer className="ii-footer">
          <span>
            <strong>Not investment advice.</strong> Public data only: SEC EDGAR, USGS, openFDA,
            FRED, yfinance.
          </span>
          <span>Health care is sector 2 of 11 · not the home page.</span>
        </footer>
      </div>
    </main>
  );
}
