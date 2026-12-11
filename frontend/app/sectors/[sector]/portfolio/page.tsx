import { connection } from "next/server";

import SectorTabs from "@/components/SectorTabs";
import SiteNav from "@/components/SiteNav";
import {
  CatalystsSection,
  RankingSection,
  SubPortfolioSection,
} from "@/components/sector-sections";
import {
  loadPipeline,
  loadRanking,
  loadSectorPortfolio,
  loadSectors,
  percent,
  type PipelineProgram,
  type RankingSnapshot,
  type SectorPortfolio,
} from "@/lib/api";
import "../../../dashboard.css";

export const instant = false;

export default async function SectorPortfolioPage({
  params,
}: {
  params: Promise<{ sector: string }>;
}) {
  await connection();
  const { sector } = await params;
  const sectors = await loadSectors().catch(() => []);
  const current = sectors.find((s) => s.sector_key === sector) ?? null;

  let ranking: RankingSnapshot | null = null;
  let sub: SectorPortfolio | null = null;
  let programs: PipelineProgram[] = [];
  try {
    [ranking, sub, programs] = await Promise.all([
      loadRanking(sector).catch(() => null),
      loadSectorPortfolio(sector).catch(() => null),
      loadPipeline(sector).catch(() => [] as PipelineProgram[]),
    ]);
  } catch {
    ranking = null;
    sub = null;
  }

  return (
    <main className="ii-page">
      <div className="ii-shell">
        <SiteNav />
        {current && <SectorTabs sectorKey={sector} sectorLabel={current.label} />}

        <section className="ii-hero">
          <div>
            <div className="ii-eyebrow">&gt; {current?.label ?? sector} · pre-regime sleeve</div>
            <h1 className="ii-heroTitle">This sector&apos;s own track record.</h1>
            <p className="ii-heroLede">
              Fully invested, no market/sector overlay — cash decisions happen only at the
              master assembly. Performance below is forward paper tracking from inception.
            </p>
          </div>
        </section>

        {ranking ? (
          <RankingSection ranking={ranking} />
        ) : (
          <div className="ii-card ii-empty">
            No ranking snapshot for {current?.label ?? sector} yet. Run{" "}
            <code>ii ranking build --sector {sector}</code>.
          </div>
        )}
        {sub && <SubPortfolioSection sub={sub} />}
        <CatalystsSection programs={programs} />

        <footer className="ii-footer">
          <span>
            <strong>Not investment advice.</strong> Model/paper portfolio from public data only.
          </span>
          <span>
            {percent(sub?.payload.fully_invested ?? null, 0)} invested · pre-regime sleeve
          </span>
        </footer>
      </div>
    </main>
  );
}
