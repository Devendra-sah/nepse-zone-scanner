"""Live scanner. Finds zones from finished candles, then checks live NEPSE prices against them every minute.
On your computer the page is only served at http://127.0.0.1:8765. On a host such as Render (it sets PORT) the page is open to the web."""
import gzip, json, os, re, subprocess, sys, threading, time, urllib.request, webbrowser
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import update_and_scan as up                       # also moves into the scanner folder

NPT = timezone(timedelta(hours=5, minutes=45)); EVERY = 60
HOSTED = "PORT" in os.environ; PORT = int(os.environ.get("PORT", 8765)); HOST = "0.0.0.0" if HOSTED else "127.0.0.1"
URL = "https://www.sharesansar.com/live-trading"
LIVE = dict(asof="", source="", error="", open=False, busy=False, scan="", stocks={}); LOCK = threading.Lock()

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

def newest_day():
    """The last day in the main price source. One small file, so it is cheap to ask."""
    try: return urllib.request.urlopen("https://raw.githubusercontent.com/binayabaral/nepal-market-data/main/data/nepse/NABIL.csv", timeout=30).read().decode().split()[-1][:10]
    except Exception: return ""

def rescan_if_new():
    """Finds the zones again only when newer prices are out. Runs as its own process, so its memory is freed afterwards."""
    have = up.scan_date()
    if have and newest_day() <= have: return
    with LOCK: LIVE["busy"] = True
    subprocess.run([sys.executable, "update_and_scan.py", "--no-open"], cwd=up.here)
    with LOCK: LIVE.update(busy=False, scan=up.scan_date())

def zones_loop():
    while True:
        try:
            if not market_open() or not up.scan_date(): rescan_if_new()
        except Exception as e: print("The scan did not work:", e)
        time.sleep(1800)

def loop():
    refresh(); at = time.time()
    while True:
        o = market_open()
        with LOCK: LIVE["open"] = o
        if time.time() - at >= (EVERY if o else 900): refresh(); at = time.time()
        time.sleep(5)

class Page(BaseHTTPRequestHandler):
    FILES = {"/": ("index.html", "text/html"), "/index.html": ("index.html", "text/html"), "/data.js": ("data.js", "text/javascript"), "/lightweight-charts.js": ("lightweight-charts.js", "text/javascript")}
    ZIP = {}                                        # packed copies, remade when a file changes
    def do_HEAD(self): self.do_GET()
    def do_GET(self):
        try: self.answer()
        except (BrokenPipeError, ConnectionResetError): pass      # the visitor closed the page early
    def answer(self):
        p = self.path.split("?")[0]; tag = None
        if p == "/live.json":
            with LOCK: b = json.dumps(LIVE).encode()
            kind = "application/json"; b = gzip.compress(b, 5)
        elif p in self.FILES and (up.here / self.FILES[p][0]).exists():
            f, kind = self.FILES[p]; m = (up.here / f).stat().st_mtime_ns; tag = f'"{m}"'
            if self.ZIP.get(f, (0,))[0] != m:
                b = (up.here / f).read_bytes()
                if f == "index.html": b = b.replace(b"<head>", b"<head><script>window.NZS=1</script>", 1)
                self.ZIP[f] = (m, gzip.compress(b, 6))
            b = self.ZIP[f][1]
        else: self.send_error(404); return
        same = tag and self.headers.get("If-None-Match", "").removeprefix("W/") == tag
        self.send_response(304 if same else 200); self.send_header("Cache-Control", "no-cache" if tag else "no-store")
        if tag: self.send_header("ETag", tag)
        if not same: self.send_header("Content-Type", kind + "; charset=utf-8"); self.send_header("Content-Encoding", "gzip"); self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        if not same and self.command == "GET": self.wfile.write(b)
    def log_message(self, *a): pass

if __name__ == "__main__":
    if not HOSTED:                                  # is it already running? (Windows would allow a second copy)
        try: urllib.request.urlopen(f"http://127.0.0.1:{PORT}/live.json", timeout=2); webbrowser.open(f"http://127.0.0.1:{PORT}"); sys.exit("The scanner is already running. Opening it.")
        except OSError: pass
    srv = ThreadingHTTPServer((HOST, PORT), Page); LIVE["scan"] = up.scan_date()
    threading.Thread(target=loop, daemon=True).start()
    if "--offline" not in sys.argv: threading.Thread(target=zones_loop, daemon=True).start()
    print(f"\nThe scanner is running{'' if HOSTED else f' at http://127.0.0.1:{PORT}'}. Live prices refresh every minute while NEPSE is open." + ("" if HOSTED else "\nKeep this window open. Close it to stop. If newer prices are out, the zones update by themselves in a few minutes."), flush=True)
    if not HOSTED and "--no-open" not in sys.argv: webbrowser.open(f"http://127.0.0.1:{PORT}")
    try: srv.serve_forever()
    except KeyboardInterrupt: pass
