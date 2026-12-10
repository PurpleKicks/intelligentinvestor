-- Phase 6: portfolio snapshots and backtest runs.
-- Snapshots are immutable once written (docs/06 section 6 honesty rules:
-- never backfill, never delete). A new build inserts a new row.

create table if not exists portfolio_snapshot (
  snapshot_id bigint generated always as identity primary key,
  as_of date not null,
  registry_version text not null,
  cash_weight numeric not null default 0,
  payload jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now(),
  unique (as_of, registry_version)
);

create table if not exists portfolio_holding (
  snapshot_id bigint not null references portfolio_snapshot(snapshot_id) on delete cascade,
  ticker text not null,
  company_id text not null,
  weight numeric not null,
  composite numeric,
  ev_return numeric,
  rationale jsonb not null default '{}'::jsonb,
  primary key (snapshot_id, ticker)
);

create table if not exists backtest_run (
  run_id bigint generated always as identity primary key,
  registry_version text not null,
  started_at date not null,
  ended_at date not null,
  params jsonb not null default '{}'::jsonb,
  metrics jsonb not null default '{}'::jsonb,
  bias_checks jsonb not null default '[]'::jsonb,
  monthly jsonb not null default '[]'::jsonb,
  created_at timestamptz not null default now()
);

create index if not exists portfolio_snapshot_asof_idx
  on portfolio_snapshot (as_of desc, created_at desc);
create index if not exists backtest_run_created_idx
  on backtest_run (created_at desc);
