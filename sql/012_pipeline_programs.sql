-- Phase 4D: clinical pipeline programs (ClinicalTrials.gov) feeding the
-- healthcare-specific rNPV valuation (docs/11). One row per NCT study,
-- matched to a company by sponsor. Raw payloads live in the raw zone.

create table if not exists pipeline_program (
  nct_id text primary key,
  company_id text references company(company_id) on delete cascade,
  ticker text,
  sponsor_name text,
  intervention_name text not null,
  other_names jsonb not null default '[]'::jsonb,
  conditions jsonb not null default '[]'::jsonb,
  phases jsonb not null default '[]'::jsonb,
  overall_status text,
  start_date date,
  primary_completion_date date,
  completion_date date,
  enrollment integer,
  lead_sponsor_class text,
  source_update_date date,
  raw jsonb not null default '{}'::jsonb,
  updated_at timestamptz not null default now()
);

create index if not exists pipeline_program_company_idx
  on pipeline_program (company_id, intervention_name);
create index if not exists pipeline_program_catalyst_idx
  on pipeline_program (primary_completion_date)
  where primary_completion_date is not null;
create index if not exists pipeline_program_ticker_idx
  on pipeline_program (ticker);
