# NEPSE zone scanner

Finds demand zones on NEPSE stocks using the rules from the GTF "Trading in the Zone" notes.

## Daily use (Windows)
1. Install Python from python.org. Tick "Add Python to PATH".
2. Double-click `Run Scanner.bat`. The first start takes a few minutes.
3. The scanner opens in your browser. Keep the black window open; closing it stops the live prices.
4. Click "Turn on alerts" to get a sound and a message when a GTF or Near-GTF stock reaches its zone or its stop.

While NEPSE is open (11:00 to 15:00 Nepal time, Monday to Friday) prices refresh every minute from ShareSansar's live page. After the close, the scanner downloads the final prices and finds the zones again by itself.

On Mac or Linux: `pip install -r requirements.txt`, then `python live.py`.

If ShareSansar stops working, you can add a second live source that reads NEPSE's own site (needs Python 3.11 or newer):
`python -m pip install https://github.com/basic-bgnr/NepseUnofficialApi/archive/refs/heads/dev.zip`

## Put it on Render
1. Push these files to GitHub, with `render.yaml` in the top folder.
2. On Render: New, Blueprint, choose the repo, Apply.
The page is public to anyone with the address. On the free plan it sleeps after 15 minutes without visitors.

## The chart
Click a stock card to open it. Scroll or pinch to zoom, drag to move, drag the price scale to stretch it, double-click the scale to reset.
Drawing tools: trend line, ray, price line, demand and supply boxes, Fibonacci, buy plan, measure and text. Click a drawing to move it; press Delete to remove it, Ctrl+Z to undo. Drawings are saved in this browser for each stock.

## Files
| File | What it does |
|---|---|
| `live.py` | Live prices, alerts and the page at http://127.0.0.1:8765 |
| `update_and_scan.py` | Downloads past prices and scans once, without live prices |
| `engine.py` | Cleans prices, adjusts for bonus and right shares, finds zones and trends. All settings are in `P` at the top |
| `setups.py` | The seven-rule checklist, trade score, entry, stop and target |
| `index.html`, `lightweight-charts.js` | The screen, and the chart library (TradingView Lightweight Charts, Apache 2.0 licence) |
| `scan.py` | Today's scan. Writes `data.js` for `index.html` |
| `backtest.py` | Lists every past trade |
| `backtest_all.py` | Runs the account test and updates the Backtest tab. Run `backtest.py` first |
| `check_no_lookahead.py` | Proves the scan does not use future prices |
| `sectors.py` | Sector of each stock. Add new listings here |

## Re-run the backtest
`python backtest.py`, then `python backtest_all.py`. About 10 minutes in total.

## Know the limits
- Monthly, quarterly, half-yearly and yearly zones, and all supply zones, use a shorter five-point check that is not in the backtest.
- Zones come from finished daily, weekly and monthly candles. Live prices are only checked against them. There are no 5-minute or hourly charts.
- Live prices can be a minute or more late, and the live page can change or stop. Confirm the price in your broker's TMS before you order.
- Daily candles before March 2018 are not used, because the open price in the data was only the previous close.
- New listings are skipped until you add them to `sectors.py`.
- Prices come from two free GitHub collections. The main one usually has the day's prices about an hour after the close (around 4 pm Nepal time). Always check the date at the top of the scanner.
- Past results do not promise future results. This is a study tool, not financial advice.
