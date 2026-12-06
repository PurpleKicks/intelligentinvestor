-- Phase 3: supply-chain knowledge graph.
-- Tables are additive; a migration is never edited after it is applied.
-- Checksums are enforced by src/ii/db.py.
-- Creation order respects foreign-key dependencies.

-- Evidence first: edges reference it. Every published edge cites a verbatim quote and locator.
create table if not exists graph_evidence (
  evidence_id     text primary key,
  source_type     text not null check (source_type in (
    'sec_filing', 'openfda', 'usgs', 'comtrade', 'clinicaltrials', 'patents', 'cms',
    'company_ir', 'press_release', 'llm_extraction', 'hand_authored'
  )),
  source_url      text not null,
  quote           text not null,
  locator         text not null,
  retrieved_at    timestamptz not null default now(),
  source_fact_hash text,
  properties_json jsonb not null default '{}'::jsonb
);
create index if not exists graph_evidence_source_idx on graph_evidence (source_type, retrieved_at);

-- Nodes: every entity in a supply chain, from patient to raw material.
create table if not exists graph_nodes (
  node_id       text primary key,
  node_type     text not null check (node_type in (
    'anchor_demand', 'therapy_area', 'indication', 'product', 'component',
    'material', 'equipment', 'service', 'facility', 'company', 'geography',
    'channel', 'regulation', 'trial', 'patent'
  )),
  label         text not null,
  properties    jsonb not null default '{}'::jsonb,
  active        boolean not null default true,
  created_at    timestamptz not null default now(),
  updated_at    timestamptz not null default now()
);
create index if not exists graph_nodes_type_idx on graph_nodes (node_type, active);

-- Edges: immutable supply-chain facts. A change closes the old edge (valid_to) and inserts a
-- new one; edges are never updated in place.
create table if not exists graph_edges (
  edge_id         bigserial primary key,
  src_node_id     text not null references graph_nodes(node_id) on delete cascade,
  dst_node_id     text not null references graph_nodes(node_id) on delete cascade,
  relation        text not null check (relation in (
    'supplies', 'manufactures', 'uses_input', 'requires_equipment', 'provides_service',
    'operates_facility', 'located_in', 'treats', 'approved_for', 'develops', 'patents',
    'distributes', 'pays_for', 'regulates', 'substitutes', 'competes_with', 'depends_on'
  )),
  criticality     numeric not null check (criticality between 0 and 1),
  share_pct       numeric check (share_pct between 0 and 100),
  quantity        numeric,
  unit            text,
  valid_from      date not null default current_date,
  valid_to        date,
  confidence      numeric not null check (confidence between 0 and 1),
  evidence_id     text not null references graph_evidence(evidence_id) on delete restrict,
  status          text not null check (status in ('published', 'hypothesis')),
  properties_json jsonb not null default '{}'::jsonb,
  created_at      timestamptz not null default now()
);
create index if not exists graph_edges_src_idx on graph_edges (src_node_id, relation);
create index if not exists graph_edges_dst_idx on graph_edges (dst_node_id, relation);
create index if not exists graph_edges_active_idx on graph_edges (src_node_id, dst_node_id, relation)
  where valid_to is null;

-- Chains: a named traversal from an anchor demand through the graph, versioned.
create table if not exists graph_chain (
  chain_id      text primary key,
  anchor_node   text not null references graph_nodes(node_id) on delete cascade,
  chain_version text not null,
  max_depth     integer not null default 6,
  description   text,
  created_at    timestamptz not null default now(),
  unique (anchor_node, chain_version)
);
create index if not exists graph_chain_anchor_idx on graph_chain (anchor_node, chain_version);

-- Chain membership: every edge/node discovered for a chain, at its discovery depth.
create table if not exists graph_chain_edge (
  chain_id     text not null references graph_chain(chain_id) on delete cascade,
  edge_id      bigint not null references graph_edges(edge_id) on delete cascade,
  depth        integer not null check (depth > 0),
  path_weight  numeric not null default 1,
  unique (chain_id, edge_id)
);
create index if not exists graph_chain_edge_depth_idx on graph_chain_edge (chain_id, depth);

-- Chokepoint scores: computed per node per anchor, versioned with the chain.
create table if not exists graph_chokepoint (
  node_id           text not null references graph_nodes(node_id) on delete cascade,
  anchor_node       text not null references graph_nodes(node_id) on delete cascade,
  chain_version     text not null,
  chokepoint_score  numeric not null check (chokepoint_score between 0 and 100),
  concentration     numeric check (concentration between 0 and 1),
  substitutability  numeric check (substitutability between 0 and 1),
  capacity_tightness numeric check (capacity_tightness between 0 and 1),
  switching_cost    numeric check (switching_cost between 0 and 1),
  geographic        numeric check (geographic between 0 and 1),
  pricing_power     numeric check (pricing_power between 0 and 1),
  confidence        numeric not null check (confidence between 0 and 1),
  dependency_max    numeric,
  dependency_sum    numeric,
  betweenness       numeric,
  computed_at       timestamptz not null default now(),
  primary key (node_id, anchor_node, chain_version)
);
create index if not exists graph_chokepoint_anchor_idx on graph_chokepoint (anchor_node, chokepoint_score desc);

-- Chain-level summary published to serving.
create table if not exists graph_chain_summary (
  anchor_node   text not null,
  chain_version text not null,
  node_count    integer not null default 0,
  edge_count    integer not null default 0,
  max_depth     integer not null default 0,
  top_chokepoints jsonb not null default '[]'::jsonb,
  single_points   jsonb not null default '[]'::jsonb,
  countries       jsonb not null default '[]'::jsonb,
  materials       jsonb not null default '[]'::jsonb,
  coverage_pct    numeric check (coverage_pct between 0 and 100),
  computed_at     timestamptz not null default now(),
  primary key (anchor_node, chain_version)
);
