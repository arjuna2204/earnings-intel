-- Deletes pre-2015 prices and pre-FY2016 XBRL facts in one transaction.
-- Run 1-backup.sh first. Aborts (and rolls back) if counts differ from the
-- Dec 2026 measurement by more than 5%, which would mean something changed.
begin;

do $$
declare
  p bigint;
  m bigint;
begin
  select count(*) into p from public.prices where date < '2015-01-01';
  select count(*) into m from public.metric_values where fiscal_year < 2016;
  raise notice 'about to delete % price rows and % metric rows', p, m;
  if p not between 188819 and 208695 then
    raise exception 'prices count % is not near the expected 198757; check before deleting', p;
  end if;
  if m not between 178630 and 197434 then
    raise exception 'metric_values count % is not near the expected 188032; check before deleting', m;
  end if;
end $$;

delete from public.prices where date < '2015-01-01';
delete from public.metric_values where fiscal_year < 2016;

commit;
