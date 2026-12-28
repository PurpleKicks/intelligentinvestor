"use client";

import { useCallback, useEffect, useState } from "react";

import { API_BASE } from "@/lib/api";

/**
 * Decision-freshness pill in the top bar. The backend refreshes prices and
 * rebuilds decisions on startup when stale (src/ii/refresh.py); this shows
 * what the app currently knows and lets the user trigger a refresh by hand.
 */

type RefreshStatus = {
  max_price_date: string | null;
  latest_ranking_as_of: string | null;
  latest_regime_as_of: string | null;
  latest_sleeve_as_of: string | null;
  latest_master_as_of: string | null;
  needs_refresh: boolean;
  prices_due: boolean;
  pipeline_due: boolean;
  running: boolean;
  step: string | null;
  error: string | null;
  started_at: string | null;
  finished_at: string | null;
};

const STEP_LABEL: Record<string, string> = {
  queued: "queued",
  prices: "prices",
  fundamentals_valuation: "valuations",
  regime: "regime",
  rankings_sleeves_master: "decisions",
};

export default function RefreshPill() {
  const [status, setStatus] = useState<RefreshStatus | null>(null);
  const [triggering, setTriggering] = useState(false);

  const load = useCallback(async () => {
    try {
      const res = await fetch(`${API_BASE}/api/refresh/status`, { cache: "no-store" });
      if (res.ok) setStatus((await res.json()) as RefreshStatus);
    } catch {
      /* backend starting or unreachable */
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  useEffect(() => {
    if (!status?.running) return;
    const timer = setInterval(load, 4000);
    return () => clearInterval(timer);
  }, [status?.running, load]);

  const trigger = async () => {
    if (status?.running || triggering) return;
    setTriggering(true);
    try {
      const res = await fetch(`${API_BASE}/api/refresh`, { method: "POST" });
      if (res.ok) setStatus((await res.json()) as RefreshStatus);
    } catch {
      /* next poll will recover */
    } finally {
      setTriggering(false);
    }
  };

  if (!status) return null;

  let state: "current" | "stale" | "running" | "error" = "current";
  let label = `decisions ${status.latest_ranking_as_of ?? "—"}`;
  if (status.running) {
    state = "running";
    label = `refreshing ${STEP_LABEL[status.step ?? ""] ?? status.step ?? ""}…`.replace(/\s+…/, "…");
  } else if (status.error) {
    state = "error";
    label = "refresh failed";
  } else if (status.needs_refresh) {
    state = "stale";
    label = "refresh due";
  }

  const title = status.error
    ? `Last refresh failed: ${status.error}`
    : `Prices ${status.max_price_date ?? "—"} · decisions ${status.latest_ranking_as_of ?? "—"} · click to refresh now`;

  return (
    <button
      type="button"
      className="ii-refreshPill"
      data-state={state}
      onClick={trigger}
      title={title}
      aria-label={title}
    >
      <span className="ii-refreshDot" />
      {label}
    </button>
  );
}
