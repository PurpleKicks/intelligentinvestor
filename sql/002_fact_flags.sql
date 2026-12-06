-- XBRL companyfacts includes schedule facts whose stated period extends beyond the filing
-- date (e.g. long-term debt maturities by year). They are known at filing time, so they are
-- not look-ahead, but they must not be used as reported-period fundamentals. Flag them.

alter table fact
  add column if not exists is_future_dated boolean not null default false;

update fact
   set is_future_dated = (period_end > filed_at)
 where is_future_dated is distinct from (period_end > filed_at);

create index if not exists fact_reported_idx
  on fact (cik, tag, period_end, filed_at)
  where not is_future_dated;
