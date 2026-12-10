-- Phase 3b: breakthrough-first unified graph.
-- Adds the `platform` node type (reusable breakthrough technologies such as
-- mRNA-LNP, ADC conjugation, CAR-T) and the `unblocks` relation
-- (platform -> product it enabled). Traversal walks `unblocks` backward:
-- from an enabled product upstream to the platform, then into the
-- platform's own input subtree.

alter table graph_nodes drop constraint graph_nodes_node_type_check;
alter table graph_nodes add constraint graph_nodes_node_type_check
  check (node_type = any (array[
    'anchor_demand','therapy_area','indication','product','component','material',
    'equipment','service','facility','company','geography','channel','regulation',
    'trial','patent','platform']));

alter table graph_edges drop constraint graph_edges_relation_check;
alter table graph_edges add constraint graph_edges_relation_check
  check (relation = any (array[
    'supplies','manufactures','uses_input','requires_equipment','provides_service',
    'operates_facility','located_in','treats','approved_for','develops','patents',
    'distributes','pays_for','regulates','substitutes','competes_with','depends_on',
    'unblocks']));
