# 02 — Data Sources, Contracts and Provenance

## 1. Principles

1. **Raw is sacred.** The exact bytes returned by a source are stored once and never mutated.
2. **Normalized is versioned.** A correction creates a new version with `valid_from`/`valid_to`.
3. **Every fact is traceable.** `source`, `endpoint`, `as_of`, `retrieved_at`, `hash`,
   `transform_version` are mandatory.
4. **Point-in-time by default.** The system must be able to answer "what did we know on date T?"
5. **Loud failure.** A broken source stops the job and marks the affected scores stale. It never
   silently substitutes an old value.

## 2. Source catalog

Limits and terms are as documented in late 2026; verify at implementation time.

| Source | What we use | Access | Limits / notes | Cadence |
|---|---|---|---|---|
| SEC EDGAR `data.sec.gov` | submissions, companyfacts, companyconcept, frames | JSON, no key | User-Agent with contact required; ~10 req/s fair access | daily incremental |
| SEC EFTS `efts.sec.gov` | full-text filing search | JSON | same fair-access policy; 10k document ceiling per query | weekly / on demand |
| SEC bulk datasets | insider (Form 3/4/5), 13F, financial statement data sets | ZIP/TSV | free, quarterly | quarterly |
| SEC filing documents | 10-K/10-Q/8-K HTML/XML | HTML/XML | parse, don't mirror beyond raw cache | daily |
| FRED | macro series | JSON API, free key | series-level; attribution required | daily |
| US Treasury Fiscal Data | yields, debt, auctions | JSON/CSV | free | daily |
| BLS | employment, CPI, JOLTS | API v2, free key | key raises limits; v2 requires registration | monthly/daily |
| BEA | GDP, PCE, industry value added | API, free key | free | quarterly/monthly |
| Census | retail, inventories, trade | API, free key | free | monthly |
| EIA | energy, power generation | API, free key | free | weekly/monthly |
| CFTC | Commitments of Traders | CSV/API | free, weekly | weekly |
| openFDA | labels, approvals, recalls, adverse events | JSON | 240/min; 1,000/day no key, 120,000/day with key | weekly |
| Drugs@FDA | approval packages, application history | HTML/JSON | public | weekly |
| Orange Book / Purple Book | patents, exclusivity, biologics | downloadable data | public | monthly |
| FDA Drug Shortages | shortages and discontinuations | HTML/JSON | public | weekly |
| ClinicalTrials.gov v2 | trials, phases, status, enrollment, results | REST JSON | no key; ~3–5 req/s practical; bulk via AACT | weekly |
| PubMed / Europe PMC | publications, KOL evidence | REST | free | weekly |
| PatentsView | patents, assignees, citations | API/bulk | verify current key/rate limits | monthly |
| USGS Mineral Commodity Summaries | production, reserves, concentration | PDF/CSV | public | annual |
| USITC DataWeb / UN Comtrade | trade flows by HS code | bulk/API | free tiers/limits vary | quarterly |
| CMS | ASP pricing, Part D spending, coverage | CSV/API | public | quarterly/monthly |
| Company IR | press releases, earnings decks | HTML/PDF | public but check ToS; link, don't mirror | weekly/monthly |
| yfinance | daily OHLCV, corporate actions, some fundamentals | Python lib | unofficial Yahoo access; rate-limited; personal research; no SLA | daily |
| Stooq | EOD fallback | CSV | free, automation unreliable | daily fallback |
| GDELT | news/event signals | API/big files | free | later phase |
| Wikidata / Wikipedia | entity relationships, aliases | API/dumps | CC-BY-SA attribution | on demand |

### Deliberately excluded

- IQVIA, Bloomberg, Refinitiv, S&P Capital IQ, Morningstar, FactSet — paid.
- Scraped paywalled analyst reports, broker notes, rating actions — licensing risk.
- Real-time exchange feeds — unnecessary for a 3–12 month horizon.

## 3. Raw zone contract

```
s3://ii-raw/{source}/{dataset}/{as_of=YYYY-MM-DD}/{sha256}.{ext}
```

Alongside each object:

```json
{
  "source": "sec",
  "dataset": "companyfacts",
  "endpoint": "https://data.sec.gov/api/xbrl/companyfacts/CIK0000320193.json",
  "as_of": "2026-12-05",
  "retrieved_at": "2026-12-05T22:41:03Z",
  "http_status": 200,
  "etag": "...",
  "sha256": "...",
  "bytes": 1234567,
  "run_id": "run_20261205_2240_sec_facts"
}
```

Rules:

- Never edit a raw object.
- If a source supports `ETag`/`Last-Modified`, store it and skip unchanged pulls.
- Retries use exponential backoff with jitter; 429/503 are retried, 4xx contract errors are not.
- A run manifest lists every object fetched, skipped or failed.

## 4. Core normalized schemas

### 4.0 Universe input — `USmarkcapCompanies.csv`

The current file is a **TradingView screener snapshot**, not a curated point-in-time dataset:

| Column | Meaning | Use |
|---|---|---|
| `symbol` | company name | display / matching |
| `sector` | TradingView 20-sector taxonomy | mapped to GICS-style sectors |
| `symbol2` | ticker | primary join key |
| `price`, `chg`, `vol`, `rel_vol` | snapshot quote data | validation only, never canonical |
| `mkt_cap` | market cap with `T/B/M` suffix | size bucket, liquidity filter |
| `p_e`, `eps_dilttm`, `div_yieldttm`, `eps_dil_growthttm_yoy` | snapshot fundamentals | validation only |

Rules:

- Treat the file as a **seed universe**, not a data source. Re-derive prices and fundamentals from
  SEC/yfinance; never publish the scraped snapshot values.
- Map by **business model, not by TradingView sector**. The seed's `sector` column scatters the
  healthcare chain across labels: `Health technology` (83 names), `Health services` (17, mixed
  payers/providers/labs), `Distribution services` (`MCK`, `COR`, `CAH`, `HSIC`),
  `Commercial services` (`CRL`, `ICLR`, `MEDP` CROs), `Process industries` (`LIN`, `APD`, `ALB`),
  `Electronic technology` (`BWXT`). Only the first two are core healthcare; the rest are
  included when they are genuine nodes in a healthcare chain, and keep their own sector.
- Payers and providers are excluded from the vertical; labs/diagnostics (`LH`, `DGX`) are
  included. See `05`, sections 1.1–1.2 for the exact include/exclude list.
- The file is **current-constituent only** and therefore survivorship-biased for backtests.
- `mkt_cap` strings use non-breaking spaces and `T/B/M`; parse into USD integers with tests.
- The file is a third-party scrape. Keep it out of the public repo (`data/universe/`, gitignored)
  and do not redistribute its values. If ToS becomes a problem, replace the seed with an
  SEC-derived list.

### 4.1 `companies`

| Column | Type | Notes |
|---|---|---|
| `company_id` | text PK | internal stable id |
| `cik` | text unique | SEC Central Index Key, zero-padded |
| `name` | text | legal name |
| `ticker` | text | current primary ticker (security-level, see below) |
| `exchange` | text | NYSE/Nasdaq/other |
| `sector` | text | GICS-style 11-sector label |
| `sub_industry` | text | e.g. biotechnology, medical devices |
| `archetype` | text | valuation archetype (see `05`) |
| `market_cap_bucket` | text | micro/small/mid/large/mega |
| `active` | boolean | listing status |
| `first_seen` | date | first observation |
| `last_seen` | date | last observation |

`ticker` is a *security* attribute. A company can have multiple securities (share classes,
warrants); a ticker can be reused after a delisting. Use `security_id` for price joins.

### 4.2 `securities`

`security_id`, `company_id`, `ticker`, `exchange`, `share_class`, `valid_from`, `valid_to`,
`delisted_at`, `delisting_reason`.

### 4.3 `filings`

`filing_id`, `accession_no`, `cik`, `form`, `filed_at`, `period_end`, `primary_doc_url`,
`raw_hash`, `is_amendment`, `items` (for 8-K item codes).

### 4.4 `facts`

`fact_id`, `cik`, `taxonomy`, `tag`, `unit`, `value`, `period_start`, `period_end`,
`filed_at`, `frame`, `source_fact_hash`, `transform_version`.

Critical index: `(cik, tag, period_end, filed_at)`.

### 4.5 `prices_daily`

`security_id`, `date`, `open`, `high`, `low`, `close`, `adj_close`, `volume`, `source`,
`retrieved_at`, `is_stale`.

Store raw and adjusted separately. Never mix adjusted and unadjusted returns in one series.

### 4.6 Healthcare entities

| Table | Key fields |
|---|---|
| `therapy_areas` | id, name, parent_id |
| `products` | id, name, modality, route, manufacturer_company_id, first_approval |
| `indications` | id, name, therapy_area_id, prevalence, unmet_need_note |
| `product_indications` | product_id, indication_id, approval_status, line_of_therapy |
| `trials` | nct_id, title, phase, status, conditions, interventions, sponsor_company_id, enrollment, start_date, primary_completion, first_posted, last_update, results_first_posted, url |
| `approvals` | application_no, product_id, sponsor_company_id, approval_date, pathway, indication_id, label_url |
| `patents` | patent_no, product_id, assignee_company_id, filing_date, grant_date, expiry_estimate, claims_summary, citations |
| `shortages` | product_id, status, start_date, end_date, reason, source_url |
| `guidelines` | id, body, indication_id, recommendation_strength, date, url |

### 4.7 Graph

`graph_nodes`, `graph_edges`, `graph_metrics` — see `03-knowledge-graph.md`.

### 4.8 Evidence

`evidence_id`, `source_type`, `source_url`, `locator` (section/page/table/line), `quote`,
`retrieved_at`, `hash`, `extraction_method` (structured/llm/human), `confidence`.

## 5. Provenance model

Every derived value points to its inputs:

```
score (value, model_version, methodology_version, as_of)
  └── contribution (rule_id, raw_value, normalized_value, weight, evidence_ids[])
        └── evidence (source_url, locator, quote, retrieved_at, hash)
              └── raw_object (s3_uri, sha256)
```

The UI must be able to render this chain for any number the user clicks. If a value cannot be
traced, it is not published.

## 6. Point-in-time rules

| Data | "Known at T" date | Rule |
|---|---|---|
| Fundamentals | `filed_at` | never use `period_end` as the knowledge date |
| Restatements | amendment `filed_at` | use the latest amendment known at T |
| FDA approval | `approval_date` | |
| Trial existence | `first_posted` | do not use `last_update` for historical availability |
| Trial results | `results_first_posted` | |
| Patent | `grant_date` | expiry estimates are derived, flagged as estimates |
| Guideline | publication date | |
| Graph edge | source document date | never backfill from a later filing |
| Price | `date` | close is known after market close; use next-day execution in backtests |
| Universe | listing/delisting dates | reconstruct, do not use the current 900 list |

Backtest joins must be `AS OF` joins, not "latest value" joins. This is tested explicitly.

## 7. Data quality gates

Every run must pass:

1. **Schema contract** — column names, types, nullability.
2. **Row count** — within a tolerance of the trailing median for that source.
3. **Referential integrity** — every filing has a CIK; every price has a security; every edge
   has two nodes.
4. **Date sanity** — no future retrieval dates; reported-period facts satisfy
   `period_end <= filed_at`. XBRL also contains future-dated schedule facts (debt maturities,
   lease obligations); these are legitimate at filing time, are flagged `is_future_dated`, and
   are excluded from reported-period metrics rather than deleted.
5. **Duplicate rate** — below a per-source threshold.
6. **Coverage** — % of the healthcare universe with prices, facts, and at least one graph edge.
7. **Freshness** — the newest record is within the expected window.
8. **LLM extraction eval** — precision/recall on a frozen 100-edge hand-labeled set; below
   threshold, the batch is quarantined for review.

Failures write a `data_incident` row and mark affected scores `stale=true`. The UI shows a
freshness banner.

## 8. Refresh schedule

| Dataset | Cadence | Window |
|---|---|---|
| Prices | weekdays after close | 22:30 UTC |
| FRED / Treasury | daily | 06:00 UTC |
| SEC filings + facts | daily incremental | 06:30 UTC |
| openFDA approvals/labels/shortages | weekly | Sunday 02:00 UTC |
| ClinicalTrials.gov | weekly | Sunday 03:00 UTC |
| Patents | monthly | first Sunday |
| USGS/USITC/Comtrade | quarterly/annual | manual |
| Graph rebuild | weekly, after data | Sunday 05:00 UTC |
| Scores + publish | weekly | Sunday 06:00 UTC |
| Portfolio | monthly, first trading day | 07:00 UTC |
| Backtest | monthly / on demand | manual |

## 9. Secrets and access

- GitHub Actions secrets: `FRED_API_KEY`, `BLS_API_KEY`, `BEA_API_KEY`, `EIA_API_KEY`,
  `CENSUS_API_KEY`, `OPENFDA_API_KEY`, `PATENTSVIEW_API_KEY`, `DATABASE_URL`, `AWS_*`.
- AWS SSM Parameter Store for the Lambda's DB credentials.
- SEC User-Agent: `IntelligentInvestor/0.1 (contact email)`.
- No key in the Next.js bundle. All external calls are server-side.

## 10. Licensing and attribution

- SEC, FRED, FDA, ClinicalTrials.gov, USGS, USITC, CMS: public domain or open government data.
- PatentsView: public, attribution requested.
- Wikidata/Wikipedia: CC-BY-SA, attribute and link.
- yfinance/Yahoo: unofficial, personal-research use; do not redistribute raw Yahoo data; store
  derived prices and disclose the source. If this ever becomes commercial, revisit or replace.
- Company IR PDFs: link to the source; do not rehost paid or restricted material.
- Every page carries a "Data sources" footer and a "not investment advice" disclaimer.

## 11. Known gaps (free-data reality)

- **Prescription volumes** (IQVIA/Symphony) are paid. Proxies: company-reported volumes, CMS
  Part D/ASP, FDA shortage data, launch disclosures, trial enrollment. Confidence penalty.
- **Net pricing / gross-to-net** is rarely disclosed. Proxies: gross margin trend, WAC increases,
  payer mix commentary. Confidence penalty.
- **Formulary coverage** is fragmented across payers. Proxies: public plan documents, company
  disclosures, guideline inclusion. Confidence penalty.
- **Private company capacity** (CDMOs, suppliers) is opaque. Proxies: capex, site disclosures,
  trade data, patents. Confidence penalty.
- **Delisted companies** for backtests: SEC submissions cover many, but not all historical
  tickers. Document the coverage and exclude periods where it is too low.
- **Small caps**: the 900-name CSV stops at roughly $7.8B market cap for healthcare, so many
  CDMOs, rare-material suppliers and single-site manufacturers are not in the investable list.
  They remain first-class **graph nodes** (so chokepoints are visible) but are excluded from the
  portfolio until the universe is expanded.
