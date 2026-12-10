-- Allow the documented peer-set fallback method.
--
-- A single-name archetype (for example healthcare services) uses a configured
-- business-model fallback instead of a vertical-wide set. The method label is
-- persisted so the UI can show why those peers were chosen.

alter table peer_set
  drop constraint if exists peer_set_method_check;

alter table peer_set
  add constraint peer_set_method_check
  check (method in ('archetype_size', 'archetype', 'archetype_fallback', 'vertical'));
