#!/usr/bin/env bash
# Exports the rows 2-delete.sql removes, as gzipped CSV, to ./backup/.
set -euo pipefail
: "${DATABASE_URL:?export DATABASE_URL first (Supabase → Connect → Session pooler)}"
command -v psql >/dev/null || { echo "psql not found: brew install libpq && brew link --force libpq" >&2; exit 1; }

mkdir -p backup
psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -c "\copy (select * from public.prices where date < '2015-01-01' order by ticker, date) to stdout with (format csv, header true)" \
  | gzip > backup/prices_before_2015.csv.gz
psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -c "\copy (select * from public.metric_values where fiscal_year < 2016 order by cik, metric, fiscal_year, fiscal_period) to stdout with (format csv, header true)" \
  | gzip > backup/metric_values_before_fy2016.csv.gz

p=$(gunzip -c backup/prices_before_2015.csv.gz | tail -n +2 | wc -l | tr -d ' ')
m=$(gunzip -c backup/metric_values_before_fy2016.csv.gz | tail -n +2 | wc -l | tr -d ' ')
echo "Backed up $p price rows and $m metric rows:"
ls -lh backup/
[ "$p" -gt 0 ] && [ "$m" -gt 0 ] || { echo "Backup looks empty; do not delete." >&2; exit 1; }
