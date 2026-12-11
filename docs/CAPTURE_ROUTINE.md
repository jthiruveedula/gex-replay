# Daily forward capture (build the GEX history day by day)

The data source has no picker for older dates, so GEX history grows one day at a time. Run this after each close, at 16:05 ET or later.

Setup once: copy `.env.example` to `.env` and set `DATA_API_BASE`. Market data stays local; `data/` and `site/*.json` are gitignored.

1. Start the receiver with `python3 scripts/receiver.py`. It listens on 127.0.0.1:8765.
2. Open your data source on the default layout, already signed in. Let the GEX heatmap and replay load for today. The page's capture hook (`the capture buffer`) records the app's own `gex/series` and `candlestick` responses; no auth token is read or copied.
3. POST `captured responses` to the receiver, as on Dec 9–11. Files land in `data/raw/`.
4. Fetch public 1-minute candles: `python3 scripts/fetch_candles.py SPY <first-day> <today>`. The API keeps about two weeks, so run this at least weekly.
5. Rebuild:
   - `python3 scripts/build_db.py`
   - `python3 scripts/journal_engine.py`
   - `python3 scripts/test_journal_engine.py`
6. Open `site/journal.html`. Stats drop their "unproven" tag once n≥30 and more than one regime is covered.

Data today: GEX for 12/07 through 12/11 (12/11 full day, captured after close). Candles start 11/27; 12/11 candles appear on the public API only after the feed's end-of-day processing.

GEX replay follows the CHART symbol, not the heatmap panel ticker: set the chart to SPY before capturing. On a symbol change the app fetches the last five days without a cursor; those are the files to keep. `build_db.py` loads the receiver's per-request `gex_series_*.json` files automatically (they override the older bundle).

Indicator backtest: `python3 scripts/backtest_indicator.py` (writes `data/backtest_indicator.json`).

## GEX King-Magnet algo
Run after build_db, before journal_engine: `python3 scripts/gex_algo.py` writes data/gex_algo.json (LODO walk-forward, signals); journal_engine merges it into journal.json (Algo button / A key). Research: `scripts/research/gex_features.py`, `scripts/research/gex_node_reactions.py`. Rerun all as GEX days accumulate.
