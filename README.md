# NQ live: support & resistance break and retest

A GitHub Pages site that runs the break-and-retest strategy on NQ futures during market hours and shows
every zone, breakout, retest, confirmation candle, entry, stop and target on a live 1-minute chart,
plus a forward-test record that is never edited after the fact.

## How it works
- `.github/workflows/live.yml` runs `engine/loop.sh`. Each run lasts under 6 hours and starts the next run itself before it ends,
  because GitHub's scheduler delays or skips runs on new repos. The scheduled times only restart the chain after its weekend pause
  (Friday 16:20 to Sunday 17:00 New York time). Every minute from 07:45 to 16:20 New York time on weekdays (every 10 minutes
  otherwise) it downloads NQ=F 1-minute bars from Yahoo Finance (CME data, about 10 minutes delayed) and runs `engine/live.py`
  with the rules in `engine/config.json`.
- Fresh `live.json` and `history.json` go to the `data` branch every minute; the page reads them through the GitHub API.
  The full site, with a copy of the data, is published to `gh-pages` every 10 minutes as a fallback.
- Forward-test record: each session's trades are written once, by the first run after that day's close, and never changed.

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
