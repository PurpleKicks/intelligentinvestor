-- Phase 4F: persisted pre-regime healthcare catch ranking.
-- Deliberately separate from portfolio_snapshot: this ranking contains NO
-- market/sector regime overlay (user decision 2026-12-11). Regime/cash
-- adjustments apply only at the final multi-sector portfolio step.

create table if not exists ranking_snapshot (
  snapshot_id bigint generated always as identity primary key,
  as_of date not null,
  registry_version text not null,
  sector_key text not null default 'health_care',
  payload jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now(),
  unique (as_of, sector_key, registry_version)
);

create index if not exists ranking_snapshot_asof_sector_idx
  on ranking_snapshot (sector_key, as_of desc, created_at desc);
