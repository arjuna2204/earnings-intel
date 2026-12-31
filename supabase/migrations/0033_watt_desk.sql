-- Watt Street desk (readable at /watt; only the owner approves): the daily research scan's news items -> scored ideas -> a cited report
-- once the owner approves one. No trading. Server-only like every other table (RLS on, no public policies).

create table if not exists public.watt_items (
  id bigint generated always as identity primary key,
  scan_date date not null,
  theme text not null check (length(theme) <= 200),
  summary text not null check (length(summary) <= 1000),
  tickers text[] not null default '{}',
  source_url text check (source_url ~* '^https?://' and length(source_url) <= 500),
  time_sensitive boolean not null default false,
  deadline_note text check (length(deadline_note) <= 300),
  not_scored jsonb not null default '{}',   -- {ticker: why it has no idea yet}, set by the nightly scoring
  item_key text generated always as (md5(theme || '|' || summary)) stored,
  created_at timestamptz not null default now(),
  unique (scan_date, item_key)              -- sending the same scan twice adds nothing
);
create index if not exists watt_items_date on public.watt_items (scan_date desc);
alter table public.watt_items enable row level security;

create table if not exists public.theses (
  id bigint generated always as identity primary key,
  scan_date date not null,                  -- date of the newest item behind it
  ticker text not null,
  cik integer not null references public.companies (cik),
  watt_item_ids bigint[] not null default '{}',
  direction text not null check (direction in ('long', 'short', 'avoid')),
  valuation_metric text not null,
  valuation_value numeric not null,
  peer_median numeric not null,
  peers text[] not null default '{}',       -- who it was compared with
  score numeric not null check (score between 0 and 1),  -- strength of the case; 0 when 'avoid'
  rationale text not null,
  status text not null default 'candidate' check (status in ('candidate', 'approved', 'rejected', 'expired')),
  reviewed_at timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create unique index if not exists theses_one_candidate on public.theses (ticker) where status = 'candidate';
alter table public.theses enable row level security;

create table if not exists public.watt_reports (
  thesis_id bigint primary key references public.theses (id) on delete cascade,
  version text not null,
  facts jsonb not null,
  sizing jsonb not null,
  claims jsonb not null,
  dropped jsonb,
  cost_usd numeric(12,6) not null default 0,
  created_at timestamptz not null default now()
);
alter table public.watt_reports enable row level security;
