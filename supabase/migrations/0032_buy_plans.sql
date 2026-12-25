-- Buy plans: the owner's "buy this when it cools off" list, checked every night.
-- Server-only like every other table (RLS on, no public policies).

create table if not exists public.buy_plans (
  id bigint generated always as identity primary key,
  ticker text not null,
  name text,
  created_at timestamptz not null default now(),
  hype_price numeric not null,            -- price when the plan was made
  reason text,                            -- one line: why it caught your eye
  dip_pct numeric not null default 5,     -- buy zone: this % under hype_price
  deadline date not null,                 -- decide by this day even if it never dips
  amount_usd numeric,                     -- total you plan to put in
  split text not null default 'half' check (split in ('half', 'all')),  -- half now + half later, or all at once
  status text not null default 'watching'
    check (status in ('watching', 'in_zone', 'deadline', 'bought', 'dropped')),
  last_price numeric,
  last_price_date date,
  high_price numeric,                     -- highest close seen since the plan was made
  zone_hit_on date,
  zone_hit_price numeric,
  deadline_alerted_on date,
  bought_on date,
  bought_price numeric,
  closed_on date,
  updated_at timestamptz not null default now()
);
create index if not exists buy_plans_open on public.buy_plans (status) where status in ('watching', 'in_zone', 'deadline');
alter table public.buy_plans enable row level security;

create table if not exists public.plan_alerts (
  id bigint generated always as identity primary key,
  plan_id bigint not null references public.buy_plans (id) on delete cascade,
  kind text not null check (kind in ('zone', 'deadline')),
  price numeric,
  message text not null,
  pushed boolean not null default false,
  seen boolean not null default false,
  created_at timestamptz not null default now()
);
create index if not exists plan_alerts_unseen on public.plan_alerts (seen) where not seen;
alter table public.plan_alerts enable row level security;

-- One row of owner settings: plan defaults, the hashed site passcode and the private push topic.
create table if not exists public.plan_settings (
  id int primary key default 1 check (id = 1),
  default_amount numeric not null default 1000,
  default_dip numeric not null default 5,
  default_days int not null default 42,
  default_split text not null default 'half' check (default_split in ('half', 'all')),
  owner_key_hash text,   -- sha256 of salt + passcode
  owner_key_salt text,
  ntfy_topic text,       -- push topic name; acts as a password, never shown on the site
  updated_at timestamptz not null default now()
);
insert into public.plan_settings (id) values (1) on conflict (id) do nothing;
alter table public.plan_settings enable row level security;
