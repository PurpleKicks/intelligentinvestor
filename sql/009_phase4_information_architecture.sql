-- Phase 4: sector-first information architecture, graph integrity, and the
-- company/product market-position layer.
--
-- Additive. A migration is never edited after it is applied.

-- ---------------------------------------------------------------- sectors
create table if not exists sector (
  sector_key    text primary key,
  label         text not null,
  short_label   text not null,
  etf_symbol    text,
  display_order integer not null default 100,
  is_active     boolean not null default false,
  vertical      text,
  created_at    timestamptz not null default now(),
  updated_at    timestamptz not null default now()
);

alter table company add column if not exists sector_key text;
create index if not exists company_sector_key_idx on company (sector_key);

-- ---------------------------------------------------------------- regimes
-- Transition tables and driver explanations are persisted with the snapshot so
-- the UI never has to refit the model to answer "how did we get here?". They live
-- in `metrics` today; the index keeps the hierarchy queries cheap.
create index if not exists regime_snapshot_entity_asof_idx
  on regime_snapshot (entity, as_of desc, created_at desc);

-- ---------------------------------------------------------------- graph integrity
-- Close duplicate open edges, keeping the newest row. Duplicates were produced by
-- re-parsing before the ownership marker existed and inflated path sums.
with ranked as (
  select edge_id,
         row_number() over (
           partition by src_node_id, dst_node_id, relation
           order by created_at desc, edge_id desc
         ) as rank
    from graph_edges
   where valid_to is null
)
update graph_edges e
   set valid_to = current_date
  from ranked r
 where e.edge_id = r.edge_id
   and r.rank > 1;

create unique index if not exists graph_edges_open_unique
  on graph_edges (src_node_id, dst_node_id, relation)
  where valid_to is null;

-- Inputs behind each chokepoint sub-score, so the UI can show *how* it was calculated.
alter table graph_chokepoint
  add column if not exists inputs jsonb not null default '{}'::jsonb;

-- ---------------------------------------------------------------- market positions
-- Which companies produce a node, how large their position is, and how it is
-- changing. A null market share is honest: not every company discloses it.
create table if not exists company_product_position (
  position_id      bigserial primary key,
  company_id       text not null references company(company_id) on delete cascade,
  node_id          text not null references graph_nodes(node_id) on delete cascade,
  role             text not null check (role in ('manufactures', 'provides_service', 'supplies', 'depends_on')),
  market_share_pct numeric check (market_share_pct between 0 and 100),
  share_change_pct numeric check (share_change_pct between -100 and 100),
  revenue_usd      numeric,
  revenue_period   text,
  growth_yoy       numeric,
  share_basis      text not null default 'not_disclosed',
  as_of            date not null default current_date,
  source_type      text,
  source_url       text,
  quote            text,
  locator          text,
  created_at       timestamptz not null default now(),
  unique (company_id, node_id, as_of)
);
create index if not exists company_product_position_node_idx
  on company_product_position (node_id, market_share_pct desc nulls last);

-- Company-level graph qualification. `qualified` is the gate the ranked table
-- uses; the underlying best score and dependency are kept for explanation.
create table if not exists graph_company_exposure (
  company_id        text primary key references company(company_id) on delete cascade,
  ticker            text,
  qualified         boolean not null default false,
  qualification     text not null default 'unmapped',
  best_chokepoint   numeric check (best_chokepoint between 0 and 100),
  best_dependency   numeric,
  nodes             jsonb not null default '[]'::jsonb,
  chains            jsonb not null default '[]'::jsonb,
  computed_at       timestamptz not null default now()
);
create index if not exists graph_company_exposure_qualified_idx
  on graph_company_exposure (qualified, best_chokepoint desc nulls last);

-- ---------------------------------------------------------------- peer groups
alter table peer_set drop constraint if exists peer_set_method_check;
alter table peer_set
  add constraint peer_set_method_check
  check (method in (
    'archetype_size', 'archetype', 'archetype_fallback', 'vertical', 'peer_group'
  ));
