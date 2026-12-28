"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

import GlobalSearch from "./GlobalSearch";
import RefreshPill from "./RefreshPill";
import "../app/dashboard.css";

/**
 * The one navigation bar, identical on every page (user feedback 2026-12-11:
 * per-page nav variants confused users). Graph and sector portfolios live
 * *inside* each sector; the only top-level portfolio is the Master.
 */
export default function SiteNav() {
  const pathname = usePathname() ?? "";
  const isSectors = pathname.startsWith("/sectors") || pathname.startsWith("/company");
  const isMaster = pathname === "/portfolio";
  return (
    <header className="ii-topbar">
      <div className="ii-brand">
        <Link href="/" className="ii-brandMark" style={{ textDecoration: "none", color: "inherit" }}>
          Intelligent Investor
        </Link>
        <span className="ii-brandMeta">eleven-sector research</span>
      </div>
      <nav className="ii-nav">
        <GlobalSearch />
        <Link href="/sectors" className={`ii-navLink${isSectors ? " ii-navLinkActive" : ""}`}>
          Sectors
        </Link>
        <Link href="/portfolio" className={`ii-navLink${isMaster ? " ii-navLinkActive" : ""}`}>
          Master Portfolio
        </Link>
        <RefreshPill />
      </nav>
    </header>
  );
}
