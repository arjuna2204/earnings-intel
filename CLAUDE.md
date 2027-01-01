# Earnings Intel: notes for Claude Code

Arjun's personal side project. Read this file, then README.md, DESIGN.md and AGENTS.md, before changing anything. At the start of a session, summarize what you understand and ask Arjun what to work on. Don't start building on your own.

## What it is

A free research site for individual investors: "Finance sites show you the numbers. Earnings Intel explains what changed." It reads SEC filings and earnings calls, shows what changed between any two quarters with a source for every claim, and does the analyst math (adjusted earnings, peer benchmarks, a DCF with bull/base/bear cases you can export to Excel). It's in development, as a live beta.

- Live: https://earnings-intel-eight.vercel.app
- Repo: github.com/arjuna2204/earnings-intel (public)
- Portfolio page about it: https://iamarjunagarwal.com/earningsintel. It lives in another repo (arjuna2204/job-agent, folder `site/`); leave it alone unless Arjun asks.

## Stack and layout

- **Website:** Next.js 16 (App Router). Read `node_modules/next/dist/docs` before writing Next code; its APIs differ from older versions. Tailwind v4, ECharts, IBM Plex via @fontsource. Code in `src/app`, `src/components`, `src/lib`. Dark "Quarrow" look by default; design tokens in `src/app/globals.css`.
- **Database:** Supabase project `umbrmyiqsgxfvvdqvoxk`. Every table has RLS on with no public policies; the site reads and writes through server code with the secret key. Migrations live in `supabase/migrations`. When you add one, also apply it to the live database.
- **Data pipeline:** Python in `pipeline/ei`, run by GitHub Actions (`.github/workflows/pipeline.yml`) daily at 11:17 UTC. It covers prices (Tiingo), SEC EDGAR filings, Cboe quotes (switchable with the `CBOE_DATA` setting), transcripts (Alpha Vantage, 25 a day), auto-research of companies that just reported, risk stats, the 500-largest "lite" data, the buy-plan check and the Watt Street desk scoring.
- **Hosting:** Vercel, team joons (`team_pPV2egY6EZsUJyy0oEPweAn2`), project earnings-intel (`prj_KJIh4Fh23jdpZPpOT4hO8Qxfhqtz`). Every push to main deploys to production.
- **Running a pipeline command without the Actions UI:** commit `ops/run.json` as `{"command": "...", "args": [...], "nonce": "<unique>"}`; the workflow runs `python -m ei.cli <command> <args>`. `"daily"` starts the full daily run.

## AI and budget (important)

- AI is capped at $10 a month; auto-research stops at $7 a month. The budget is checked before every call, and every call is logged in `ai_spend`.
- Haiku reads filings and calls, once per filing (cached in `filing_analysis`); Sonnet writes the brief and the bull/base/bear cases in one call (`prompts/brief_cases.v1.md`, `write_brief_and_cases`). The cases-only call remains for companies without scenario values. `verify.py` drops any quote not found in the filing, and `verify_claims` drops any brief or case sentence whose numbers aren't in its cited facts.
- The nightly run sends AI calls through the Batches API at half price (`EI_AI_BATCH=1`, six companies at once, a normal call after 4 minutes if a batch is slow). In December 2026, 413 of 492 calls were batched and the month cost $2.55. Visitor-started runs use normal calls.
- Cost idea not done yet: tighter output limits.
- Anything that adds AI calls needs a cost estimate first.

## Owner-only features

The site has no accounts. `/owner` unlocks a browser with a passcode whose salted hash is in `plan_settings`; never put it in code. Owner-only pages and controls check the `ei_owner` cookie through `src/lib/owner.ts`.

- **Buy plans** (tables `buy_plans`, `plan_alerts`, `plan_settings`): for stocks Arjun wants after a news jump. Each plan has a buy zone (default 5% under the price when planned), a decision day (default 6 weeks), an amount, and "half now, half later" or "all at the zone". "Plan a buy" shows on company pages and a "Buy plans" section on `/my-stocks`, for the owner only. The nightly `ei.cli plans` step writes alerts. A daily Claude scheduled task, "Buy-plan reminders" (8:51am ET), sends unsent alerts (`pushed = false`) to Arjun as a Claude notification plus email and marks them sent, so don't set `pushed = true` anywhere else. Background: in a test of 812 news jumps (2015-2025), waiting for a 10% dip usually cost more than it saved, and a 5% dip with a deadline was about even with buying right away. That's why the deadline matters.
- **Watt Street desk** (`/watt`, migration 0033): scores the daily energy research scan into ideas to review, with no AI. Approving an idea writes one cited report (2-4 cents). Nothing is traded.

## Checks before every commit

From the repo root: `npx next typegen && npx tsc --noEmit`, `npm run lint`, `node scripts/check-client-imports.mjs`, `npx next build`. From `pipeline/`: `ruff check ei tests`, `ruff format --check ei tests`, `mypy ei`, `pytest -q`. All must pass. Run `ruff format` only on files you changed.

## Arjun's rules

- Never put API keys, passwords or tokens in code, and never commit them.
- Never ask Arjun to edit code; make the changes yourself. If something needs him (a dashboard click, a secret), give the exact link and steps.
- Ask before decisions he hasn't made. Don't guess on product direction.
- His email address is private: never send it to any outside service.
- The design is inspired by Robinhood but never copies it: no Robinhood name, logo or assets.
- Don't spoof User-Agents or get around bot checks on any site.
- Keep the Cboe data switchable with `CBOE_DATA`.
- Stay within the AI budget above.
- Earnings Intel is unfinished: don't call it finished, and don't add it to his resume.
- Don't mention Gustavo AI anywhere.
- Explain things in plain words. Arjun is a finance person, not an engineer.

## Open items

- Decide what "finished" means for Earnings Intel (for example: briefs for the companies he cares about, two weeks with no failed nightly runs, the redesign reviewed).
- NVDA's bull/base/bear values are all far above today's price (bear +82%) with a forward P/E of 8.7x vs a 3-year median of 26x: check the EPS estimates and price history for a split or scaling problem.
- Buy plans v2 ideas: suggest a plan automatically when a saved stock jumps 8% or more on high volume, and show the jump test on the backtest page.
