-- Phase 3 extraction pipeline.
-- Additive only; never edit a migration after it is applied.
--
-- The recursive expander walks the graph one node at a time, asks each source
-- "what is required to make this?", and records evidence-backed candidates.
-- Published edges feed chokepoint scores; hypothesis edges wait for review.

-- One row per fetched source document (PDF, label JSON, 10-K text). The raw bytes
-- live in the filesystem raw zone; this table is the catalog.
create table if not exists graph_source_document (
  doc_id        text primary key,
  source_type   text not null,
  url           text not null,
  title         text,
  published_at  date,
  retrieved_at  timestamptz not null default now(),
  sha256        text not null,
  relative_path text,
  metadata      jsonb not null default '{}'::jsonb
);
create index if not exists graph_source_document_type_idx
  on graph_source_document (source_type, retrieved_at desc);

-- Worklist state: which node has been expanded by which extractor, and why it stopped.
create table if not exists graph_expansion (
  node_id    text not null references graph_nodes(node_id) on delete cascade,
  extractor  text not null,
  status     text not null check (status in ('pending', 'done', 'failed', 'skipped')),
  attempts   integer not null default 0,
  last_error text,
  updated_at timestamptz not null default now(),
  primary key (node_id, extractor)
);
create index if not exists graph_expansion_status_idx on graph_expansion (status, extractor);

-- Structured mineral facts parsed from USGS: production and reserves by country.
create table if not exists graph_mineral_fact (
  fact_id          bigserial primary key,
  material_node_id text not null references graph_nodes(node_id) on delete cascade,
  country_code     text not null,
  country_name     text not null,
  metric           text not null check (metric in ('mine_production', 'reserves')),
  value            numeric,
  unit             text,
  year             integer,
  share_pct        numeric check (share_pct between 0 and 100),
  source_doc_id    text references graph_source_document(doc_id) on delete set null,
  evidence_id      text references graph_evidence(evidence_id) on delete set null,
  unique (material_node_id, country_code, metric, year)
);
create index if not exists graph_mineral_fact_material_idx
  on graph_mineral_fact (material_node_id, metric, year desc);

-- Track which extractor produced an edge, so review can filter by method.
alter table graph_edges add column if not exists extractor text;
create index if not exists graph_edges_review_idx
  on graph_edges (status, extractor) where valid_to is null;
