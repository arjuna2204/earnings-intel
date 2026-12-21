-- Rewrites the two tables so deleted rows' space is returned (plain VACUUM
-- only marks it reusable). Each takes an exclusive lock while it runs.
select pg_size_pretty(pg_database_size(current_database())) as before;
vacuum (full, analyze) public.metric_values;
vacuum (full, analyze) public.prices;
select pg_size_pretty(pg_database_size(current_database())) as after;
