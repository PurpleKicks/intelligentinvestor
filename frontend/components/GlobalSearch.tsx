"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";

import { API_BASE } from "@/lib/api";

type SearchResults = {
  companies: { ticker: string; name: string; archetype: string | null }[];
  nodes: { node_id: string; node_type: string; label: string }[];
};

export default function GlobalSearch() {
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<SearchResults | null>(null);
  const [open, setOpen] = useState(false);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    if (query.trim().length < 2) {
      setResults(null);
      return;
    }
    if (timer.current) clearTimeout(timer.current);
    timer.current = setTimeout(async () => {
      try {
        const res = await fetch(`${API_BASE}/api/search?q=${encodeURIComponent(query.trim())}&limit=8`);
        if (res.ok) {
          setResults((await res.json()) as SearchResults);
          setOpen(true);
        }
      } catch {
        setResults(null);
      }
    }, 250);
    return () => {
      if (timer.current) clearTimeout(timer.current);
    };
  }, [query]);

  return (
    <div className="ii-globalSearch">
      <input
        className="ii-globalSearchInput"
        value={query}
        onChange={(e) => setQuery(e.target.value)}
        onFocus={() => results && setOpen(true)}
        onBlur={() => setTimeout(() => setOpen(false), 180)}
        placeholder="Search company or node…"
        aria-label="Search companies and graph nodes"
      />
      {open && results && (results.companies.length > 0 || results.nodes.length > 0) && (
        <div className="ii-globalSearchResults">
          {results.companies.map((c) => (
            <Link key={`c-${c.ticker}`} className="ii-globalSearchItem" href={`/company/${c.ticker}`}>
              <span>
                <strong>{c.ticker}</strong> · {c.name}
              </span>
              <span className="ii-globalSearchKind">company</span>
            </Link>
          ))}
          {results.nodes.map((n) => (
            <Link
              key={`n-${n.node_id}`}
              className="ii-globalSearchItem"
              href={n.node_type === "company" ? `/company/${n.node_id.replace(/^company:/, "")}` : "/graph"}
            >
              <span>{n.label}</span>
              <span className="ii-globalSearchKind">{n.node_type}</span>
            </Link>
          ))}
        </div>
      )}
    </div>
  );
}
