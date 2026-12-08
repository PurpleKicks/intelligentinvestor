# 08 — Frontend and Design System

Direction: **Securo's colour and calm** (off-white, ink, indigo, mono micro-labels) + **OpenStock's
terminal UX** (market status, command palette, tabbed entity pages, dense honest data) +
**Screw Street's information architecture** (sectors → chains → nodes → chokepoints → filings →
signals). Not a bulletin board, not a trading app.

## 1. Design tokens

```css
:root {
  /* canvas */
  --ii-bg:            #FAFBFD;   /* page */
  --ii-surface:       #FFFFFF;   /* cards */
  --ii-surface-2:     #F4F6F9;   /* subtle fills */
  --ii-ink:           #14161C;   /* primary text */
  --ii-muted:         #5B6070;   /* secondary text */
  --ii-faint:         #8A90A0;   /* tertiary */
  --ii-line:          #E4E7EC;   /* rules, borders */
  --ii-line-strong:   #D3D8E0;

  /* accent */
  --ii-accent:        #4F46E5;
  --ii-accent-hover:  #4338CA;
  --ii-accent-soft:   #EEF2FF;
  --ii-accent-line:   #C7D2FE;

  /* semantic */
  --ii-pos:           #12705A;
  --ii-pos-bg:        #F0F8F5;
  --ii-warn:          #8A6414;
  --ii-warn-bg:       #FCF7EE;
  --ii-neg:           #B42318;
  --ii-neg-bg:        #FEF3F2;
  --ii-info:          #3F5F79;
  --ii-info-bg:       #F1F6FA;

  /* categorical (charts, graph) */
  --ii-cat-1: #4F46E5;
  --ii-cat-2: #12705A;
  --ii-cat-3: #8A6414;
  --ii-cat-4: #3F5F79;
  --ii-cat-5: #5250C9;
  --ii-cat-6: #9A3412;

  /* type */
  --ii-font-sans: "DM Sans", system-ui, sans-serif;
  --ii-font-mono: "JetBrains Mono", ui-monospace, monospace;

  /* radius / spacing */
  --ii-radius-sm: 6px;
  --ii-radius:    8px;
  --ii-radius-lg: 12px;
  --ii-shadow:    0 1px 2px rgba(20,22,28,.04);
}
```

Rules:

- No gradients, no glassmorphism, no neon. Securo is editorial, not "fintech".
- Borders over shadows. 1px `--ii-line` separates most surfaces.
- Indigo is for action and focus, not decoration. Use it sparingly.
- Gains/losses are green/red but always paired with an arrow and text, never colour alone.
- Dark mode is a Phase 7+ option, not a launch requirement. The Securo light canvas is the brand.

## 2. Typography

| Role | Font | Size / weight |
|---|---|---|
| Display | DM Sans | 40–64px, 600, tight tracking |
| H1 | DM Sans | 32–40px, 600 |
| H2 | DM Sans | 24px, 600 |
| Body | DM Sans | 15–16px, 400, 1.55 line-height |
| Label / eyebrow | JetBrains Mono | 11–12px, 500, uppercase, letter-spacing .08em |
| Data / numbers | JetBrains Mono | 12–14px, tabular-nums |
| Micro | JetBrains Mono | 10–11px, muted |

Use mono for: section eyebrows (`> OPEN SOURCE · PRIVACY FIRST`), table headers, IDs, tickers,
timestamps, formulas, freshness labels. This is the Securo signature and it makes dense data
readable.

## 3. Layout

- Max width 1280px, 24px gutters, 12-column grid.
- Sticky top bar: brand, sector tabs, search (⌘K), data freshness, GitHub/star, theme later.
- Market status strip under the bar: SPY/QQQ/XLV/IBB/XBI, "market closed · opens in 1d 18h",
  last refresh.
- Page header: eyebrow (mono), H1, one-line thesis, metadata row (as-of, model version, sources).
- Content: left rail (section nav) + main + right rail (evidence/freshness) on desktop; stacked
  on mobile.

## 4. Pages

### `/` — Home

1. **Status pill**: "Market closed · data as of Fri 4 Dec · model v0.1".
2. **Hero**: "Find what the market needs and can't replace." Subline: healthcare supply chain,
   valuation, oversubscription, model portfolio. Two actions: "See the portfolio", "How it works".
3. **Index pulse**: XLV, IBB, XBI, SPY, QQQ with 1D/1W/1M and a sparkline.
4. **Top opportunities table**: rank, ticker, archetype, valuation gap, oversubscription,
   chokepoint, composite, confidence. Click → company.
5. **Model portfolio strip**: 5–10 holdings, weights, cash, MTD/YTD, "view full portfolio".
6. **What stands out**: rule-based signal cards, each with "why this fired" and values.
7. **Chain map preview**: 3 anchors with depth and chokepoint counts.
8. **Method + data sources + disclaimer** footer.

### `/healthcare`

- Sector regime: state probabilities, drivers.
- Sub-industry tabs: pharma, biotech, tools, devices, diagnostics, distributors.
- Chain cards: name, depth, nodes, US-listed, chokepoints, coverage/confidence.
- Ranked table with filters (archetype, size, liquidity, score).
- "Coverage gaps" panel: what we can't see yet, honestly.

### `/chains/[slug]`

- Header: chain name, anchor demand, depth, nodes, last updated.
- Depth breadcrumb: `Patient → Payer → Product → Fill-finish → API → Materials`.
- Chain rail: horizontal steps; click a step to focus.
- Graph canvas: 2–3 levels visible; node cards coloured by type; edge labels on hover; "expand"
  loads deeper (full graph underneath).
- Chokepoint panel: top-10 nodes, score, why, evidence, single points of failure.
- Materials panel: rare inputs, country concentration, trade exposure.
- Evidence drawer for every edge.

### `/companies/[ticker]`

Header: company, ticker, archetype, price, market cap, last filing.
Score strip: valuation, oversubscription, chokepoint, composite, confidence.
Tabs:

- **Overview**: thesis, valuation range, EV scenarios, key metrics.
- **Valuation**: peer table, multiple ranges, reverse-DCF implied growth, rNPV sum-of-parts.
- **Pipeline/Products**: assets, phases, approvals, patents, catalysts.
- **Supply chain**: upstream/downstream nodes, depth, chokepoints, materials.
- **Oversubscription**: driver breakdown, rules, evidence.
- **Filings**: latest 10-K/10-Q/8-K, extracted claims.
- **Evidence**: full provenance chain.

### `/portfolio`

- Inception date, methodology version, cash weight.
- Holdings table: ticker, weight, entry, price, fair range, EV, composite, thesis-break.
- Performance: vs SPY/QQQ/60-40, hit rate, max drawdown, monthly returns.
- Rebalance history + changelog.
- "Paper portfolio" label and disclaimer.

### `/signals`

Rule-based feed, Screw Street "Insights" style:

- signal name, entity, date, rule id, values, "why this fired", evidence.
- filters by rule family, severity, sector.
- no ML black box.

### `/methodology`

- the hypothesis;
- per-archetype valuation methods and formulas;
- oversubscription drivers and rules;
- chokepoint criteria and weights;
- limitations and known gaps;
- version history and changelog;
- "what would make this wrong".

### `/about`

- thesis, who it's for, data sources, open-source status, disclaimer.

## 5. Components

| Component | Notes |
|---|---|
| `MarketStatusStrip` | exchange state, last close, freshness |
| `IndexPulse` | ETF tiles + sparkline |
| `CommandPalette` | ⌘K, companies/chains/nodes/rules |
| `ScoreBadge` | 0–100 with confidence dot |
| `ScoreBreakdown` | driver bars + rule list |
| `ValuationRange` | low/mid/high band vs price marker |
| `ScenarioTable` | bear/base/bull, probability, target, EV |
| `EvidenceDrawer` | source, locator, quote, retrieved_at, hash |
| `FreshnessBadge` | fresh / stale / missing |
| `ChainRail` | depth steps, click to focus |
| `GraphCanvas` | SVG/D3, 2–3 levels, expandable |
| `NodeCard` | type, name, chokepoint, confidence |
| `ChokepointBadge` | score + top reason |
| `DataTable` | sortable, sticky header, mono numerics |
| `RuleCard` | signal + "why this fired" |
| `Tabs` | company page sections |
| `EmptyState` | honest "no data / low confidence" |
| `Disclaimer` | not investment advice |

## 6. Data visualisation

- Prefer **small multiples and bands** over complex charts.
- Graph: 2–3 levels, node colour by type, edge thickness by criticality, dashed for low
  confidence. Expand on click; never render the full 10k-node graph.
- Valuation: horizontal range band with a price marker and a fair-value marker.
- Regime: stacked probability area over time, plus a state ribbon.
- Performance: equity curve + drawdown, monthly heatmap.
- Colour-blind safe palette; never rely on red/green alone.
- Every chart has a table fallback and a source note.

Libraries: `d3` + `visx` for custom charts (SSR-friendly), or lightweight SVG for simple
sparklines. Avoid heavy chart bundles on the home page.

## 7. Interaction patterns (OpenStock-inspired)

- ⌘K opens search; `/` focuses search.
- Company pages open in tabs (client-side) so users can compare without losing context.
- Sticky sub-nav on long pages.
- Filter chips, not modal dialogs.
- "Data as of" on every card; click to see the pipeline run.
- Inline definitions for every metric (`P/E (TTM)` → tooltip).
- No infinite scroll; paginated tables with counts.

## 8. Accessibility and performance

- WCAG AA contrast; focus rings in `--ii-accent`.
- Keyboard navigable tables, tabs and graph (graph has a list fallback).
- Reduced-motion support.
- Fonts: `next/font` with `display: swap`; subset Latin.
- ISR/SSG for all public pages; API responses cached at the edge.
- No client-side API keys; no analytics that block render.
- Lighthouse target: performance/accessibility/SEO ≥ 90.

## 9. Content and trust

- Every page footer: data sources, as-of date, model version, disclaimer.
- "How to read this" page explains scores, confidence and what the model does not know.
- Track record shows failures, not just wins.
- No fake urgency, no "buy" language, no price targets without ranges.
- If a source is stale, say so at the top of the page.

## 10. What to do with the existing `frontend/`

The first cut keeps the existing home sketch and adds `/results` as a self-contained dashboard
built on the tokens above. Replacing the whole sketch is still the launch plan, but it is deferred
so the working results layer can be reviewed first. Do not carry the hardcoded hero data into the
launch UI.

Implemented in the first cut:

- FastAPI read endpoints under `/api/*`, no request-time model or LLM;
- `/results`: coverage strip, regime probabilities, peer-multiple gaps, chain cards with
  chokepoints, and the SEC review queue;
- server-rendered data fetch with an explicit "start the API" empty state;
- horizontal-scroll table fallback on narrow screens.

