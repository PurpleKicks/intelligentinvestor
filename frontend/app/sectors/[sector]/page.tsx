import Link from "next/link";

import { loadSectorDashboard, type SectorDashboard } from "@/lib/api";
import SectorDashboardView from "./sector-dashboard";
import "../../dashboard.css";

export const instant = false;

export default async function SectorPage({
  params,
}: {
  params: Promise<{ sector: string }>;
}) {
  const { sector } = await params;
  let data: SectorDashboard | null = null;
  let error: string | null = null;
  try {
    data = await loadSectorDashboard(sector);
  } catch (cause) {
    error = cause instanceof Error ? cause.message : "unknown error";
  }

  if (!data) {
    return (
      <main className="ii-page">
        <div className="ii-shell">
          <div className="ii-card ii-empty" style={{ marginTop: 80 }}>
            <div className="ii-sectionEyebrow">API unavailable</div>
            <h1 className="ii-heroTitle" style={{ fontSize: 32 }}>
              Could not load {sector}.
            </h1>
            <p>
              Run <code>uv run uvicorn ii.api:app --port 8000</code> and reload this page.
            </p>
            <p className="ii-reviewMeta">{error}</p>
            <Link className="ii-link" href="/sectors">
              ← All sectors
            </Link>
          </div>
        </div>
      </main>
    );
  }

  return <SectorDashboardView data={data} />;
}
