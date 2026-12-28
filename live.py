"""Live scanner. Finds zones from finished candles, then checks live NEPSE prices against them every minute.
Everything stays on this computer: the page is only served at http://127.0.0.1:8765"""
import json, os, re, sys, threading, time, urllib.request, webbrowser
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import update_and_scan as up                       # also moves into the scanner folder

NPT = timezone(timedelta(hours=5, minutes=45)); EVERY = 60; PORT = int(os.environ.get("PORT", "8765"))
URL = "https://www.sharesansar.com/live-trading"
LIVE = dict(asof="", source="", error="", open=False, scan="", stocks={}); LOCK = threading.Lock()

class Table(HTMLParser):
    def __init__(self): super().__init__(); self.rows = []; self.cell = None
    def handle_starttag(self, t, a):
        if t == "tr": self.rows.append([])
        elif t in ("td", "th") and self.rows: self.cell = []
    def handle_endtag(self, t):
        if t in ("td", "th") and self.cell is not None: self.rows[-1].append(" ".join("".join(self.cell).split())); self.cell = None
    def handle_data(self, d):
        if self.cell is not None: self.cell.append(d)

def num(x):
    try: return float(str(x).replace(",", ""))
    except ValueError: return None

def parse_sharesansar(html):
    """Reads columns by their names, so a changed order does no harm. Returns (time, {symbol: [last, open, high, low, volume, prev close]})."""
    t = Table(); t.feed(html); want = ["LTP", "Open", "High", "Low", "Volume", "Prev. Close"]; pos = None; out = {}
    for r in t.rows:
        if "Symbol" in r and all(w in r for w in want): pos = [r.index(w) for w in want]; sy = r.index("Symbol"); continue
        if pos and len(r) > max(pos):
            v = [num(r[i]) for i in pos]
            if all(v[:4]) and v[2] >= v[3]: out[r[sy].upper()] = v
    m = re.search(r"As of\s*:?\s*(20\d\d-\d\d-\d\d \d\d:\d\d(?::\d\d)?)", re.sub(r"<[^>]+>", " ", html))
    if len(out) < 100 or not m: raise RuntimeError("the live page has no price table, or its layout has changed")
    return m[1], out

def from_sharesansar():
    q = urllib.request.Request(URL, headers={"User-Agent": "Mozilla/5.0 (NEPSE zone scanner, personal use)"})
    return parse_sharesansar(urllib.request.urlopen(q, timeout=25).read().decode("utf-8", "replace"))

def from_nepse():
    """Optional second source: used only if the 'nepse' package is installed (see README)."""
    from nepse import Nepse
    d = Nepse().getLiveMarket(); out = {}
    for x in d or []:
        if x.get("lastTradedPrice") and x.get("openPrice"): out[x["symbol"]] = [float(x[k] or 0) for k in ("lastTradedPrice", "openPrice", "highPrice", "lowPrice", "totalTradeQuantity", "previousClose")]
    if len(out) < 100: raise RuntimeError("NEPSE sent no live prices")
    return max(x["lastUpdatedDateTime"] for x in d)[:19].replace("T", " "), out

def refresh():
    why = []
    for name, f in (("ShareSansar", from_sharesansar), ("NEPSE", from_nepse)):
        try: asof, st = f()
        except ImportError: continue
        except Exception as e: why.append(f"{name}: {e}"); continue
        with LOCK: LIVE.update(asof=asof, source=name, stocks=st, error="")
        return True
    with LOCK: LIVE["error"] = "; ".join(why)[:300]
    print(datetime.now().strftime("%H:%M"), "No live prices.", LIVE["error"]); return False

def market_open(now=None):
    n = now or datetime.now(NPT); return n.weekday() < 5 and "10:55" <= n.strftime("%H:%M") <= "15:06"

def loop():
    last_try = 0.0; got = refresh(); at = time.time()
    while True:
        o = market_open()
        with LOCK: LIVE["open"] = o; day = LIVE["asof"][:10]
        if time.time() - at >= (EVERY if o else 900): refresh(); at = time.time()
        # after the close: once the day's final prices are out, find the zones again
        if not o and day > LIVE["scan"] and time.time() - last_try > 1800:
            last_try = time.time()
            try:
                up.download(); d = up.scan_now()
                with LOCK: LIVE["scan"] = d
            except (Exception, SystemExit) as e: print("The evening scan did not work:", e)
        time.sleep(5)

class Page(BaseHTTPRequestHandler):
    FILES = {"/": ("index.html", "text/html"), "/index.html": ("index.html", "text/html"), "/data.js": ("data.js", "text/javascript"), "/lightweight-charts.js": ("lightweight-charts.js", "text/javascript")}
    def do_GET(self):
        p = self.path.split("?")[0]
        if p == "/live.json":
            with LOCK: b = json.dumps(LIVE).encode()
            kind = "application/json"
        elif p in self.FILES: f, kind = self.FILES[p]; b = (up.here / f).read_bytes()
        else: self.send_error(404); return
        self.send_response(200); self.send_header("Content-Type", kind + "; charset=utf-8"); self.send_header("Cache-Control", "no-store"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def log_message(self, *a): pass

if __name__ == "__main__":
    try: srv = ThreadingHTTPServer(("0.0.0.0", PORT), Page)
    except OSError: webbrowser.open(f"http://127.0.0.1:{PORT}"); sys.exit("The scanner is already running. Opening it.")
    today = datetime.now(NPT).strftime("%Y-%m-%d")
    if "--offline" not in sys.argv and up.scan_date() < today:
        if up.download() or not up.scan_date(): up.scan_now()
    LIVE["scan"] = up.scan_date()
    threading.Thread(target=loop, daemon=True).start()
    print(f"\nThe scanner is running at http://127.0.0.1:{PORT}\nLive prices refresh every minute while NEPSE is open. Keep this window open. Close it to stop.")
    if "--no-open" not in sys.argv: webbrowser.open(f"http://127.0.0.1:{PORT}")
    try: srv.serve_forever()
    except KeyboardInterrupt: pass
