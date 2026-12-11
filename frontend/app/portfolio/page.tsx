import Link from "next/link";

import SiteNav from "@/components/SiteNav";

import GlobalSearch from "@/components/GlobalSearch";
import { connection } from "next/server";

import {
  loadMasterPortfolio,
  loadSectorPortfolio,
  money,
  number,
  percent,
  price,
  signedPercent,
  title,
  type MasterPortfolio,
  type SectorPortfolio,
} from "@/lib/api";
import "../dashboard.css";

export const instant = false;



function MasterSection({ master }: { master: MasterPortfolio }) {
  const payload = master.payload;
  const perf = master.performance;
  const sectorKeys = new Set([
    ...Object.keys(payload.sector_weights ?? {}),
    ...Object.keys(payload.sector_fits ?? {}),
  ]);
  const sectors = [...sectorKeys]
    .map((sector) => [sector, payload.sector_weights?.[sector] ?? 0] as [string, number])
    .sort((a, b) => b[1] - a[1]);
  return (
    <section className="ii-section">
      <div className="ii-sectionHead">
        <div>
          <div className="ii-sectionEyebrow">★ · master portfolio (regime-applied)</div>
          <h2 className="ii-sectionTitle">All sectors combined — where cash lives</h2>
        </div>
        <div className="ii-sectionNote">
          Sector sleeves are pre-regime and fully invested; this assembly applies regime fit
          per sector and the market cash switch on top. Indexed since{" "}
          {perf?.inception_date ?? payload.as_of}.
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
          <strong>{percent(1 - (payload.cash_weight ?? 0), 0)}</strong>
        </div>
        <div className="ii-kpi">
          <span>cash switch</span>
          <strong>{percent(payload.cash_switch_weight, 0)}</strong>
        </div>
        <div className="ii-kpi">
          <span>sectors held</span>
          <strong>{sectors.length}</strong>
        </div>
        <div className="ii-kpi">
          <span>holdings</span>
          <strong>{payload.holdings.length}</strong>
        </div>
      </div>
      <div className="ii-graphSplit" style={{ marginTop: 16 }}>
        <div className="ii-card ii-tableWrap">
          <div className="ii-cardHead"><h3>Sector weights (regime fit)</h3></div>
          <table className="ii-table">
            <thead>
              <tr><th>Sector</th><th className="ii-num">Weight</th><th className="ii-num">Fit (1−Pcrash)</th></tr>
            </thead>
            <tbody>
              {sectors.map(([sector, weight]) => (
                <tr key={sector}>
                  <td>
                    <Link className="ii-linkMuted" href={`/sectors/${sector}`}>{title(sector)}</Link>
                  </td>
                  <td className="ii-num">{percent(weight, 1)}</td>
                  <td className="ii-num">{number(payload.sector_fits?.[sector] ?? null, 2)}</td>
                </tr>
              ))}
              {sectors.length === 0 && (
                <tr><td colSpan={3} className="ii-empty">Cash switch engaged or no sleeves built yet.</td></tr>
              )}
            </tbody>
          </table>
        </div>
        <div className="ii-card ii-tableWrap">
          <div className="ii-cardHead"><h3>Top holdings</h3></div>
          <table className="ii-table">
            <thead>
              <tr><th>Ticker</th><th>Sector</th><th className="ii-num">Weight</th></tr>
            </thead>
            <tbody>
              {(payload.holdings ?? []).slice(0, 12).map((h) => (
                <tr key={`${h.sector_key}-${h.ticker}`}>
                  <td className="ii-ticker">
                    <a className="ii-link" href={`https://finance.yahoo.com/quote/${h.ticker}`} target="_blank" rel="noreferrer">
                      {h.ticker} ↗
                    </a>
                  </td>
                  <td>{title(h.sector_key)}</td>
                  <td className="ii-num">{percent(h.weight, 2)}</td>
                </tr>
              ))}
              {(payload.holdings ?? []).length === 0 && (
                <tr><td colSpan={3} className="ii-empty">No invested holdings at current regime.</td></tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
    </section>
  );
}


async function loadAllSleeves(): Promise<{ sector: string; sub: SectorPortfolio | null }[]> {
  const { loadSectors } = await import("@/lib/api");
  const sectors = await loadSectors().catch(() => []);
  return Promise.all(
    sectors.map(async (s) => ({
      sector: s.sector_key,
      sub: await loadSectorPortfolio(s.sector_key).catch(() => null),
    })),
  );
}

function SleevesSummary({ sleeves }: { sleeves: { sector: string; sub: SectorPortfolio | null }[] }) {
  return (
    <section className="ii-section">
      <div className="ii-sectionHead">
        <div>
          <div className="ii-sectionEyebrow">Sector sleeves (pre-regime)</div>
          <h2 className="ii-sectionTitle">Each sector's own track record</h2>
        </div>
        <div className="ii-sectionNote">
          Fully-invested sleeves, indexed at inception (2026-12-11 = 100). Open a sector to see
          its ranking, graph and sleeve detail.
        </div>
      </div>
      <div className="ii-card ii-tableWrap">
        <table className="ii-table">
          <thead>
            <tr>
              <th>Sector</th>
              <th className="ii-num">Indexed value</th>
              <th className="ii-num">Return since inception</th>
              <th className="ii-num">Holdings</th>
              <th className="ii-num">Invested</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            {sleeves.map(({ sector, sub }) => (
              <tr key={sector}>
                <td>
                  <Link className="ii-linkMuted" href={`/sectors/${sector}/portfolio`}>
                    {title(sector)}
                  </Link>
                </td>
                <td className="ii-num">{sub ? number(sub.performance.indexed_value_100, 2) : "—"}</td>
                <td className="ii-num">{sub ? signedPercent(sub.performance.total_return) : "—"}</td>
                <td className="ii-num">{sub ? sub.payload.holdings.length : "—"}</td>
                <td className="ii-num">{sub ? percent(sub.payload.fully_invested, 0) : "—"}</td>
                <td>
                  <Link className="ii-link" href={`/sectors/${sector}/portfolio`}>
                    sleeve →
                  </Link>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

export default async function PortfolioPage() {
  await connection();
  let master: MasterPortfolio | null = null;
  let sleeves: { sector: string; sub: SectorPortfolio | null }[] = [];
  let error: string | null = null;
  try {
    [master, sleeves] = await Promise.all([
      loadMasterPortfolio().catch(() => null),
      loadAllSleeves().catch(() => []),
    ]);
    if (!master) error = "no master portfolio yet";
  } catch (cause) {
    error = cause instanceof Error ? cause.message : "unknown error";
  }

  return (
    <main className="ii-page">
      <div className="ii-shell">
        <SiteNav />

        <section className="ii-hero">
          <div>
            <div className="ii-eyebrow">&gt; master assembly · regime-applied, not advice</div>
            <h1 className="ii-heroTitle">All sectors combined — where cash lives.</h1>
            <p className="ii-heroLede">
              Each sector sleeve is pre-regime and fully invested (see any sector&apos;s Portfolio
              tab). This page is the only place market/sector regime applies: sector weights by
              regime fit, total invested fraction by the market cash switch.
            </p>
          </div>
        </section>

        {master ? (
          <MasterSection master={master} />
        ) : (
          <div className="ii-card ii-empty" style={{ marginTop: 32 }}>
            No master portfolio yet. Run <code>ii portfolio master</code>.{" "}
            {error ? <code>{error}</code> : null}
          </div>
        )}
        <SleevesSummary sleeves={sleeves} />

        <footer className="ii-footer">
          <span>
            <strong>Not investment advice.</strong> Model/paper portfolio from public data only:
            SEC EDGAR, USGS, openFDA, FRED, yfinance, ClinicalTrials.gov.
          </span>
          <span>{percent(master?.payload.cash_weight ?? null, 0)} master cash · sleeves fully invested</span>
        </footer>
      </div>
    </main>
  );
}
