-- Phase 0 schema. Everything is additive; a migration is never edited after it is applied.
-- Checksums are enforced by src/ii/db.py.

create table if not exists schema_migration (
  filename   text primary key,
  checksum   text not null,
  applied_at timestamptz not null default now()
);

-- One row per pipeline execution. Written before work starts, closed when it ends.
create table if not exists run (
  run_id        text primary key,
  source        text not null,
  dataset       text not null,
  status        text not null check (status in ('running', 'ok', 'partial', 'failed')),
  started_at    timestamptz not null,
  finished_at   timestamptz,
  rows_written  bigint not null default 0,
  bytes_fetched bigint not null default 0,
  error         text,
  git_sha       text,
  params        jsonb not null default '{}'::jsonb
);

-- Immutable raw payloads. relative_path is repo-relative and mirrors the future S3 key.
create table if not exists raw_object (
  raw_id        bigserial primary key,
  run_id        text references run(run_id) on delete set null,
  source        text not null,
  dataset       text not null,
  as_of         date not null,
  url           text not null,
  http_status   integer,
  etag          text,
  sha256        text not null,
  bytes         bigint not null,
  relative_path text not null unique,
  retrieved_at  timestamptz not null
);
create index if not exists raw_object_source_idx on raw_object (source, dataset, as_of);

create table if not exists company (
  company_id       text primary key,
  cik              text not null unique,
  name             text not null,
  ticker           text,
  exchange         text,
  sector           text,
  sub_industry     text,
  sic              text,
  sic_description  text,
  archetype        text,
  market_cap_bucket text,
  active           boolean not null default true,
  first_seen       date not null default current_date,
  last_seen        date not null default current_date,
  updated_at       timestamptz not null default now()
);

-- ticker lives on the security, not the company. Phase 0 only stores current listings;
-- valid_from/valid_to and delisting columns are the seam for point-in-time reconstruction.
create table if not exists security (
  security_id  text primary key,
  company_id   text not null references company(company_id) on delete cascade,
  ticker       text not null,
  exchange     text,
  share_class  text,
  valid_from   date not null default current_date,
  valid_to     date,
  delisted_at  date,
  delisting_reason text,
  unique (ticker)
);

create table if not exists filing (
  filing_id      text primary key,          -- SEC accession number
  cik            text not null,
  form           text not null,
  filed_at       date not null,
  period_end     date,
  primary_doc_url text,
  is_amendment   boolean not null default false,
  items          text,
  raw_hash       text
);
create index if not exists filing_cik_filed_idx on filing (cik, filed_at desc);

-- XBRL facts. period_* use the sentinel 0001-01-01 for instantaneous facts so the unique
-- constraint works without COALESCE expression indexes.
create table if not exists fact (
  fact_id            bigserial primary key,
  cik                text not null,
  taxonomy           text not null,
  tag                text not null,
  unit               text not null,
  value              numeric,
  period_start       date not null default '0001-01-01',
  period_end         date not null default '0001-01-01',
  filed_at           date not null,
  form               text,
  fiscal_year        integer,
  fiscal_period      text,
  frame              text,
  accession_no       text not null default '',
  source_fact_hash   text not null,
  transform_version  text not null default 'v1',
  unique (cik, taxonomy, tag, unit, period_start, period_end, filed_at, accession_no)
);
create index if not exists fact_pit_idx on fact (cik, tag, period_end, filed_at);
create index if not exists fact_filed_idx on fact (cik, filed_at);

create table if not exists macro_series (
  series_id        text not null,
  observation_date date not null,
  value            numeric,
  source           text not null default 'fred',
  retrieved_at     timestamptz not null default now(),
  primary key (series_id, observation_date)
);

-- Seed universe as scraped. Never published: it is an input and a cross-check only.
create table if not exists universe_seed (
  seed_id            bigserial primary key,
  snapshot_at        timestamptz not null,
  snapshot_date      date not null,
  row_no             integer not null,
  company_name       text,
  tradingview_sector text,
  ticker             text not null,
  market_cap_usd     numeric,
  price_usd          numeric,
  pe                 numeric,
  raw                jsonb not null,
  unique (snapshot_at, row_no)
);

create table if not exists universe_mapping (
  seed_id          bigint primary key references universe_seed(seed_id) on delete cascade,
  cik              text,
  company_id       text,
  match_method     text not null default 'none',
  match_confidence numeric not null default 0,
  in_vertical      boolean not null default false,
  vertical_role    text,
  archetype_hint   text,
  reason           text,
  updated_at       timestamptz not null default now()
);
create index if not exists universe_mapping_vertical_idx on universe_mapping (in_vertical, vertical_role);

create table if not exists data_incident (
  incident_id bigserial primary key,
  run_id      text references run(run_id) on delete set null,
  source      text,
  severity    text not null check (severity in ('info', 'warn', 'error')),
  code        text not null,
  detail      text,
  created_at  timestamptz not null default now()
);
create index if not exists data_incident_recent_idx on data_incident (created_at desc);
