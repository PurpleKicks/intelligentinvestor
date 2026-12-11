-- Phase 4J: pre-regime sector sub-portfolios (fully invested, no cash switch).
-- Performance is tracked forward from inception using prices_daily
-- (paper-track record, not a historical backtest).

create table if not exists sector_portfolio_snapshot (
  snapshot_id bigint generated always as identity primary key,
  as_of date not null,
  registry_version text not null,
  sector_key text not null default 'health_care',
  payload jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now(),
  unique (as_of, sector_key, registry_version)
);

create index if not exists sector_portfolio_asof_sector_idx
  on sector_portfolio_snapshot (sector_key, as_of desc, created_at desc);
