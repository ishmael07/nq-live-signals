# NQ live: support & resistance break and retest

A GitHub Pages site that runs the break-and-retest strategy on NQ futures during market hours and shows
every zone, breakout, retest, confirmation candle, entry, stop and target on a live 1-minute chart,
plus a forward-test record that is never edited after the fact.

## How it works
- `.github/workflows/live.yml` runs every 5 minutes, Monday–Friday, 13:00–21:55 UTC (covers 9:30–16:00 New York).
- `engine/live.py` downloads NQ=F 1-minute bars from Yahoo Finance (CME data, about 10 minutes delayed),
  runs `engine/engine3.py` with the rules in `engine/config.json`, and writes `data/live.json` and `data/history.json`.
- The workflow publishes `site/` plus the fresh data to the `gh-pages` branch (single commit, force-pushed, so history doesn't bloat).
- The page (`site/index.html`) reloads its data every 60 seconds.

## One-time setup
Settings → Pages → Source: **Deploy from a branch**, Branch: **gh-pages** / **(root)** → Save.
The site then lives at https://ishmael07.github.io/nq-live-signals/

GitHub Pages on a free account needs the repository to be **public**. Scheduled workflows on public repos are free;
on a private repo each run uses about 1 minute of your monthly Actions allowance (~1,600–2,300 minutes a month).

## TradingView
`tradingview/sr_break_retest_v3.pine` is the same strategy as a TradingView strategy (Pine Script v6).
Open the Pine Editor on a 1-minute NQ1! or MNQ1! chart, paste it in, click **Add to chart**.

## Change the rules
Edit `engine/config.json`. Keys match the parameters in `engine/engine3.py` (`DEF` dict).

Paper signals for research. Not trading advice.
