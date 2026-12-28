"""Downloads the newest end-of-day NEPSE prices and runs the scan. live.py uses this too."""
import os, io, sys, zipfile, urllib.request, webbrowser, pathlib
here = pathlib.Path(__file__).resolve().parent; os.chdir(here)
MAIN = "https://codeload.github.com/binayabaral/nepal-market-data/zip/refs/heads/main"      # usually has the day's prices about an hour after the close
BACKUP = "https://codeload.github.com/Aabishkar2/nepse-data/zip/refs/heads/main"

def grab(url, folder):
    """Returns {symbol: {date: csv line}} from one price collection, and its header."""
    z = zipfile.ZipFile(io.BytesIO(urllib.request.urlopen(url, timeout=300).read())); out = {}
    for n in z.namelist():
        if folder in n and n.endswith(".csv"):
            L = z.read(n).decode("utf-8-sig").splitlines()
            if L and L[0].strip() == HEAD: out[pathlib.PurePosixPath(n).stem] = {x.split(",", 1)[0]: x for x in L[1:] if x[:2] == "20"}
    if len(out) < 200: raise RuntimeError("the price collection has changed its format")
    return out

HEAD = "published_date,open,high,low,close,per_change,traded_quantity,traded_amount,status"
def download():
    """Joins both collections into the prices folder. Returns True if at least one worked."""
    got = []
    for name, url, folder in [("backup", BACKUP, "/data/company-wise/"), ("main", MAIN, "/data/nepse/")]:
        print(f"Downloading past prices ({name} source)...")
        try: got.append(grab(url, folder))
        except Exception as e: print(f"  The {name} source did not work:", e)
    if not got: print("Using the prices already saved, if there are any."); return False
    from engine import DATA
    os.makedirs(DATA, exist_ok=True)
    for s in set().union(*got):
        if s == "NEPSE_INDEX": continue
        rows = {}
        for g in got: rows.update(g.get(s, {}))                 # the main source wins where both have a day
        pathlib.Path(DATA, s + ".csv").write_text(HEAD + "\n" + "\n".join(rows[d] for d in sorted(rows)) + "\n", encoding="utf-8")
    return True

def scan_now():
    """Scans every stock, writes data.js, returns the date of the newest prices."""
    import engine, scan
    if not os.path.isdir(engine.DATA): sys.exit("No price data found. Check your internet connection and try again.")
    print("Scanning every stock. This takes about a minute..."); scan.main(engine.DATA, "data.new.js"); os.replace("data.new.js", "data.js")
    return scan_date()

def scan_date():
    try: return open("data.js", encoding="utf-8").read(60).split('"date":"')[1][:10]
    except Exception: return ""

if __name__ == "__main__":
    if "--offline" not in sys.argv: download()
    scan_now()
    if "--no-open" not in sys.argv: webbrowser.open((here / "index.html").as_uri())
