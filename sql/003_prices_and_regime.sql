-- Phase 1: daily prices for regimes/labels, and the published regime snapshot.

create table if not exists prices_daily (
  symbol       text not null,
  date         date not null,
  open         numeric,
  high         numeric,
  low          numeric,
  close        numeric,
  adj_close    numeric,
  volume       bigint,
  source       text not null default 'yfinance',
  retrieved_at timestamptz not null default now(),
  primary key (symbol, date)
);
create index if not exists prices_daily_symbol_date_idx on prices_daily (symbol, date desc);

create table if not exists regime_snapshot (
  snapshot_id    bigserial primary key,
  as_of          date not null,
  entity         text not null,
  model_version  text not null,
  state          text not null check (state in ('growing', 'flat', 'crashing')),
  prob_growing   numeric,
  prob_flat      numeric,
  prob_crashing  numeric,
  crash_prob     numeric,
  drivers        jsonb not null default '[]'::jsonb,
  metrics        jsonb not null default '{}'::jsonb,
  created_at     timestamptz not null default now(),
  unique (as_of, entity, model_version)
);
create index if not exists regime_snapshot_latest_idx
  on regime_snapshot (entity, as_of desc, model_version);
