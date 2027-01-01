-- Watt Street desk: what the news said about each stock when it came out, and how following it would have done.
alter table public.watt_items
  add column if not exists calls jsonb not null default '{}',   -- {ticker: "buy" | "sell"}: good or bad news for that stock
  add column if not exists trades jsonb not null default '{}';  -- {ticker: result so far}, set by the daily watt-track step
