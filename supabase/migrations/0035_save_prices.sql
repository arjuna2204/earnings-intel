-- Keep dividend- and split-adjusted prices right. A dividend or split changes the adjusted price of every earlier
-- day, but the nightly run only added new days, so older ones kept the old basis. The run now sends the last few
-- months again: this rescales everything older to match, then saves the days that changed, all in one transaction
-- (half-done work would be rescaled twice on the next run). Returns the factor applied (1 = nothing to rescale).
create function public.save_prices(p_ticker text, p_rows jsonb)
returns double precision language plpgsql security invoker set search_path = '' as $$
declare
  v_from date;
  v_factor double precision;
begin
  perform pg_advisory_xact_lock(hashtextextended('prices:' || p_ticker, 0));

  -- the earliest day we have both saved and fresh
  select p.date, r.adj_close / p.adj_close into v_from, v_factor
  from jsonb_to_recordset(p_rows) as r(date date, adj_close double precision)
  join public.prices p on p.ticker = p_ticker and p.date = r.date
  where p.adj_close > 0 and r.adj_close > 0
  order by p.date
  limit 1;

  if v_factor is null or abs(v_factor - 1) <= 1e-6 then
    v_factor := 1;
  else
    update public.prices set adj_close = adj_close * v_factor where ticker = p_ticker and date < v_from;
  end if;

  insert into public.prices as p (ticker, date, close, adj_close, volume, split_factor)
  select p_ticker, r.date, r.close, r.adj_close, r.volume, coalesce(r.split_factor, 1)
  from jsonb_to_recordset(p_rows)
    as r(date date, close double precision, adj_close double precision, volume bigint, split_factor double precision)
  on conflict (ticker, date) do update
    set close = excluded.close, adj_close = excluded.adj_close,
        volume = excluded.volume, split_factor = excluded.split_factor
    where (p.close, p.adj_close, p.volume, p.split_factor)
      is distinct from (excluded.close, excluded.adj_close, excluded.volume, excluded.split_factor);

  return v_factor;
end;
$$;

revoke all on function public.save_prices(text, jsonb) from public, anon, authenticated;
grant execute on function public.save_prices(text, jsonb) to service_role;
