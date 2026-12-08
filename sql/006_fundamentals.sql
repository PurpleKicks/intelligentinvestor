-- Phase 2: normalized fundamentals, corporate actions, peers and a valuation preview.
-- Additive only; never edit a migration after it is applied.

-- Curated mapping output. One row per fact and metric, preserving every filed_at
-- version so point-in-time queries can see what was known on a given date.
create table if not exists company_fundamental (
  fundamental_id bigserial primary key,
  cik            text not null,
  fact_id        bigint not null references fact(fact_id) on delete cascade,
  metric         text not null,
  value          numeric,
  unit           text not null,
  period_start   date,
  period_end     date not null,
  period_type    text not null check (period_type in ('instant', 'quarter', 'ytd', 'annual')),
  fiscal_year    integer,
  fiscal_period  text,
  form           text,
  filed_at       date not null,
  source_tag     text not null,
  unique (fact_id, metric)
);
create index if not exists company_fundamental_cik_idx
  on company_fundamental (cik, metric, period_end desc, filed_at desc);
create index if not exists company_fundamental_pit_idx
  on company_fundamental (cik, metric, filed_at, period_end);

-- Corporate actions are stored separately from adjusted prices. The price series
-- keeps both close and adj_close so split/dividend adjustment is auditable.
create table if not exists price_action (
  symbol      text not null,
  date        date not null,
  action_type text not null check (action_type in ('dividend', 'split')),
  value       numeric not null,
  source      text not null default 'yfinance',
  retrieved_at timestamptz not null default now(),
  primary key (symbol, date, action_type)
);
create index if not exists price_action_symbol_idx on price_action (symbol, date desc);

-- One peer set per company. A fallback is explicit, never silent.
create table if not exists peer_set (
  company_id   text primary key references company(company_id) on delete cascade,
  as_of        date not null,
  method       text not null check (method in ('archetype_size', 'archetype', 'vertical')),
  member_count integer not null,
  updated_at   timestamptz not null default now()
);

create table if not exists peer_member (
  company_id       text not null references peer_set(company_id) on delete cascade,
  peer_company_id  text not null references company(company_id) on delete cascade,
  rank             integer not null,
  primary key (company_id, peer_company_id)
);
create index if not exists peer_member_company_idx on peer_member (company_id, rank);

-- Phase 2 valuation preview: peer multiples only. The full stage-aware engine
-- (reverse DCF, rNPV, watchlist) remains Phase 4.
create table if not exists company_valuation (
  company_id       text primary key references company(company_id) on delete cascade,
  as_of            date not null,
  method_version   text not null,
  price            numeric,
  shares           numeric,
  market_cap       numeric,
  enterprise_value numeric,
  revenue_ttm      numeric,
  net_income_ttm   numeric,
  fcf_ttm          numeric,
  ev_sales         numeric,
  pe               numeric,
  fcf_yield        numeric,
  fair_low         numeric,
  fair_mid         numeric,
  fair_high        numeric,
  peer_count       integer not null default 0,
  confidence       numeric not null default 0,
  metrics          jsonb not null default '{}'::jsonb,
  updated_at       timestamptz not null default now()
);
create index if not exists company_valuation_asof_idx on company_valuation (as_of desc);
