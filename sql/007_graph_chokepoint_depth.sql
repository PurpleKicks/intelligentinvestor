-- Persist the discovery depth on chokepoint scores.
--
-- The API and graph explorer need a node's minimum depth to the anchor to
-- order the chain and to render depth columns. The value was already computed
-- by the traversal but never written, so it was lost between reads.

alter table graph_chokepoint
  add column if not exists depth integer not null default 0;

create index if not exists graph_chokepoint_anchor_depth_idx
  on graph_chokepoint (anchor_node, chain_version, depth);
