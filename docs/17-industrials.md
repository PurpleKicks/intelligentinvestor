# 17 — Industrials: Breakthroughs, Graphs and Fair Value

Companion to docs/03 and docs/11. Research synthesis, 2026-12-11.

## 1. How this sector makes money

Industrials sell **capability × installed base**: make complex things (aero engines, elevators,
pumps), then rent the obligation to keep them running forever. The economic centre of gravity
shifts over a product's life from one-time equipment sales to **aftermarket annuity** (spares,
service, upgrades) — the highest-quality industrial revenue. Backlog (contracted future work)
is the sector's forward-revenue visibility mechanism.

## 2. Identifying breakthroughs

Industrial breakthroughs are **process and systems** shifts:
- Containerization (1956): freight cost collapse — arguably the largest productivity event of
  the century; winners were ports, chassis, logistics networks.
- Mass production / moving assembly line (Ford): unit cost curves.
- Jet propulsion + hub-and-spoke aviation (1950s-70s): aero + networks.
- Electrification of everything (AC motors, drives): efficiency compounding across all factories.
- Automation/robotics cycles: each wave (CNC, PLC, collaborative robots, vision AI) reprices labor.
- Additive manufacturing (selective breakthrough): wins where geometry/complexity beats subtraction.
- Hub-and-spoke package logistics (FedEx): network as product.

Intuition heuristics: (1) **aftermarket attach is the tell** — a breakthrough that creates a
huge installed base with proprietary spares is an annuity machine; (2) certification/qualification
moats (AS9100, FAA parts approval) are regulatory breakthroughs in slow motion; (3) backlog
book-to-bill >1 for 4+ quarters with pricing escalators = demand outrunning capacity (our
oversubscription definition, natively).

BOM sketch (aero engine platform): platform:jet_propulsion → engines → hot-section alloys
(nickel superalloys), turbine blades (single-crystal casting), FADEC controls, MRO network →
fundamental: nickel, rhenium, precious-metal catalysts. Shared deep nodes: superalloys with
materials sector (nickel), precision casting capacity with energy turbines.

## 3. Fair value recipes by company type

| Company type | Primary recipe | Cross-checks | Why |
|---|---|---|---|
| Aerospace & defense primes | EV/EBITDA (low-double-digit for primes; sector M&A ~11× 2025) anchored on **backlog coverage** (backlog/revenue years ≥2 at primes supports premium) | FCF conversion; SOTP by segment (defense vs commercial aero cycles differ) | Backlog visibility is the visibility; top-5 primes held $1.36T backlog end-FY25 (+23.7% YoY) |
| Aftermarket-heavy (engines, elevators, HVAC service) | SOTP: OE cycle value + aftermarket annuity capitalized at higher multiple (recurring, contracted) | Aftermarket mix % trend | Spares/service margins are structurally above OE; mix shift = multiple expansion driver |
| Diversified industrials / machinery | EV/EBITDA mid-cycle + DCF with backlog conversion | EV/Sales on normalized margins | Order cycles (ag/construction) must be normalized; spot EBITDA at cycle peak overvalues |
| Transport/logistics (rails, parcel, freight) | EV/EBITDA + FCF yield on network density economics; rail OR (operating ratio) as quality metric | Dividend capacity post-capex | Network density = pricing power; capex intensity (track/fleet) is the constraint |
| Electrical/HVAC (electrification beneficiaries) | EV/EBITDA with backlog-book quality check; SOTP by segment (data-center power vs residential cycle) | Orders growth vs shipments (true demand signal) | Electrification capex supercycle (datacenters, grid) is the current demand breakthrough — orders lead revenue by quarters |

Cross-cutting: backlog is to industrials what peak sales is to pharma — the forward revenue
stock. Value the *convertibility* (escalators, cancellation terms, funding status) not just its size.

## 4. Intuition checklist & failure modes
- **Peak order-rate capitalization**: machinery orders at cycle top (2018, 2021) look like growth, are inventory cycles.
- Backlog quality: funded vs unfunded government backlog; commercial aero order books with escalation clauses vs fixed-price pain (BA 787-era lesson).
- Aftermarket double-count: valuing installed base growth twice (in OE multiple and service multiple).
- Human check: *"What breaks first when orders fall — price, volume, or mix — and who eats it?"* (OEM vs supplier vs customer determines multiple through the cycle.)

## 5. Alternatives considered
- **P/E spot**: rejected (cyclicality + pension/lease noise); lease-adjusted EV/EBITDA + FCF conversion preferred.
- **SOTP for everything**: retained only where segment cycles genuinely diverge (aero/defense, electrification/residential); conglomerate SOTP otherwise manufactures false precision — plain mid-cycle multiples are more robust.

## 6. Data sources (free)
SEC filings (backlog disclosures in MD&A — harvestable by our extractor), Census M3 orders/
shipments (FRED), FAA/EIA activity data, company investor days (backlog bridges).

## Sources
- Capstone Partners A&D reports via press (primes $1.36T backlog FY25; A&D M&A ~11.4× EBITDA 2025).
- IB interviews A&D valuation (primes 11-16× EBITDA on multi-year backlog visibility).
- Selborne Research aerospace valuation (EV/EBITDA + FCF frames; OE vs aftermarket blend).
- Crowe A&D M&A outlook 2026 (contracted backlog visibility premium).

## Build status addendum — decision-grade pass (2026-12-29)

**Physics.** Capability × installed base: equipment sales decay into aftermarket annuity
(spares/service/upgrades); backlog is the forward-revenue stock (docs/17 §1/§3).

**Recipe shipped.** `machinery`, `industrial_diversified`: primary **`pe_normalized`**
(mid-cycle earnings; spot order-rate capitalization is the trap), `dcf` cross-check.
`aerospace_defense`/`electrical`: primary `pe` (backlog-supported visibility per docs/17),
`pe_normalized` second. `transport`/`logistics`: `pe` primary, `fcf_yield` cross-check.
**Backlog flag:** no backlog/book-to-bill fact exists in schema and deterministic `sec_text`
surfaces dependency sentences, not backlog dollars — every backlog-driven archetype now
carries `backlog_not_in_value` ("missing, not estimated"). This is the sector's #1 data gap
(docs/17 §6 already lists MD&A backlog harvesting as the source).

**Live spot-checks.** Machinery median 1.00 (CAT 1.00, DE 1.07, ITW 1.00, ETN 0.76) — the
normalized recipe lands where spot-median previously sat at 0.82 with wider tails.
Industrial_diversified median 0.94 but PWR 0.30 (spot 1.86x peak flag) and WM 0.90.
BWXT 0.60 via dcf fallback (weak 2-name peer group). GEV (electrical, sole member) 1.38–1.51
with spot/midcycle ~6.7x — peak flag fires; the electrification backlog story is exactly
what the normalized anchor cannot see. RTX still sits in the IT sector_key (archetype fixed
to aerospace_defense; sector remap is a separate seed-label fix, noted not hidden).

**PIT calibration** (n=53): bucket 0 +24% (hit 60%) → bucket 3 +44% (hit 100%), bucket 4
falls back to +13% — mid-gap discrimination, top-gap noise (AMZN-class artifacts in other
sectors show the same pattern). Not a clean monotonic lens yet.

**Graph.** Qualified industrials 2/21 (10%) before → 3/18 (17%) after reclassification
(GE/BWXT in-aerospace, EPD/WMB/AMAT/LRCX out). `jet_propulsion`/`container_shipping`/
`logistics_parks` already seeded.

**Verdicts**

| Archetype (n) | Grade | Reason |
|---|---|---|
| machinery (4) | **Decision-grade** | Normalized anchor med 1.00, tight; backlog gap flagged |
| industrial_diversified (6) | Screen-only | Med sane, PWR tail + backlog gap |
| aerospace_defense (2) | Screen-only | Backlog physics not in data; weak peers |
| electrical (1) | Screen-only | GEV only; peak-cycle flag doing its job |
| transport (2) | Screen-only | Rails sane (0.89/1.13), n=2 |
| logistics (1) | Not-yet | UPS only |

**D-pass update (2026-12-31).** Backlog harvester live (`ii signals harvest`, deterministic
regex over latest 10-K full text, dated registry + 540d staleness guard): fresh backlog
surfaced in diagnostics for CAT ($51.2B firm), RTX ($268B), PWR ($43.98B), ETN ($19.8B,
book-to-bill 1.2), DE ($5.2B), BWXT ($7.3B), APH ($8.9B), PH ($12.8B), ATI, NUE, LIN and
others (12 names with backlog_usd; remainder keep `backlog_not_in_value`). Backlog is
surfaced, not yet in the anchor multiple — grades unchanged (machinery decision-grade,
others screen-only/not-yet).
