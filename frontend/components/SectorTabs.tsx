"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

/**
 * Within-sector tabs: Overview / Graph / Portfolio. Graph and the sector
 * sleeve live inside the sector (user decision 2026-12-11); the only
 * top-level portfolio is the Master.
 */
export default function SectorTabs({ sectorKey, sectorLabel }: { sectorKey: string; sectorLabel: string }) {
  const pathname = usePathname() ?? "";
  const tabs = [
    { href: `/sectors/${sectorKey}`, label: "Overview", active: pathname === `/sectors/${sectorKey}` },
    {
      href: `/sectors/${sectorKey}/graph`,
      label: "Graph",
      active: pathname === `/sectors/${sectorKey}/graph`,
    },
    {
      href: `/sectors/${sectorKey}/portfolio`,
      label: "Portfolio",
      active: pathname === `/sectors/${sectorKey}/portfolio`,
    },
  ];
  return (
    <div className="ii-sectorTabs">
      <span className="ii-sectorTabsLabel">{sectorLabel}</span>
      <div className="ii-chainTabs" role="tablist" aria-label={`${sectorLabel} sections`}>
        {tabs.map((tab) => (
          <Link
            key={tab.href}
            href={tab.href}
            role="tab"
            aria-selected={tab.active}
            className={`ii-chainTab${tab.active ? " ii-chainTabActive" : ""}`}
          >
            {tab.label}
          </Link>
        ))}
      </div>
    </div>
  );
}
