# Trim price and XBRL history to 10 years (Dec 2026)

**Why:** the Supabase free-plan organization is over its 500 MB database quota
(about 518 MB), and projects get restricted from 16 Jan 2027. This project is
about 480 MB of that.

**What goes:**

| Table | Rows removed | Of | Approx. disk freed |
|---|---|---|---|
| `prices` with `date < 2015-01-01` | 198,757 | 731,075 | ~19 MB |
| `metric_values` with `fiscal_year < 2016` | 188,032 | 688,629 | ~55 MB |

The cutoffs match the pipeline with `HISTORY_YEARS = 10`: new tickers load
prices from Jan 1 of (this year − 11) and XBRL facts from fiscal (this year − 10).
The same change sets `backtest.HISTORY_FROM = 2016`.

Nothing references these tables (no inbound foreign keys, views, functions or
triggers), so the deletes don't cascade.

## Steps

1. Get the connection string: Supabase dashboard → earnings-intel → **Connect** →
   *Session pooler*. Export it in your shell (don't commit it):

   ```bash
   export DATABASE_URL='postgresql://postgres.<ref>:<password>@<host>:5432/postgres'
   ```

2. Install the Postgres client once: `brew install libpq && brew link --force libpq`

3. **Back up** the rows that will be deleted (gzipped CSVs, ~15 MB):

   ```bash
   ./ops/trim-history/1-backup.sh
   ```

4. Merge and deploy the code change (`HISTORY_YEARS = 10`, `HISTORY_FROM = 2016`)
   **before** deleting, so the next pipeline run doesn't refill old rows.

5. **Delete** (one transaction; aborts if the row counts are off by more than 5%):

   ```bash
   psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f ops/trim-history/2-delete.sql
   ```

6. **Compact** so the disk space is actually released. `VACUUM FULL` locks each
   table for the few seconds it takes to rewrite it; run when the pipeline is idle.

   ```bash
   psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f ops/trim-history/3-compact.sql
   ```

The usage page in the Supabase dashboard can take a while to show the new size.

## Undo

```bash
gunzip -c backup/prices_before_2015.csv.gz | psql "$DATABASE_URL" -c "\copy prices from stdin with (format csv, header true)"
gunzip -c backup/metric_values_before_fy2016.csv.gz | psql "$DATABASE_URL" -c "\copy metric_values from stdin with (format csv, header true)"
```

## Trade-offs

- The backtest loses 2014–2015 events, and the revenue-acceleration signal starts at
  fiscal 2017 (it needs the prior year's quarter).
- Charts and trends show about 10 years instead of 15.
- Existing rows don't age out automatically as years pass; only new loads follow
  `HISTORY_YEARS`.
