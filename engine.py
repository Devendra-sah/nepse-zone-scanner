"""
GTF-style demand and supply engine for NEPSE (end-of-day data).
Rule numbers such as R83 match the "Trading in the Zone" study notes.

No look-ahead: every zone carries the DAY INDEX on which each fact became known
(born, second leg-out, good closing, broken ...). A setup on day t only uses facts known at the close of t-1.
"""
import os, glob
import numpy as np, pandas as pd
from sectors import SECTOR
try:
    from numba import njit
except Exception:                       # works without numba, only slower
    def njit(*a, **k):
        if a and callable(a[0]): return a[0]
        return lambda f: f

NEVER = 10**9
DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "prices")
REAL_OPEN_FROM = "2018-03-15"           # before this the data's "open" is only the previous close

# ---------------------------------------------------------------- settings
P = dict(
    exciting_body=0.50,                 # R1, R132
    min_range_atr=0.50,                 # R133
    max_base=5,                         # R21
    gap_atr=0.25,                       # R79, R105 starting guess
    garbage_n=6, garbage_look=15,       # R154
    move_pct=dict(D=0.03, W=0.05, M=0.08, Q=0.10, H=0.12, Y=0.15),   # R146; H and Y are used only by the scanner screen
    entry_buf=0.002, stop_buf=0.005, stop_zone=0.10, # R130
    min_stop_atr=2.0,
    min_turnover=1_000_000,             # median Rs per day
    min_days=45,                        # traded on at least 45 of the last 60 market days
    rr=2.0,
)

# ---------------------------------------------------------------- data
def load_symbol(path, gap_days=()):
    """gap_days: dates right after a day that is missing from the data file, where the % change cannot be trusted."""
    d = pd.read_csv(path, na_values=["-", "nan"])
    for c in ["open", "high", "low", "close", "per_change", "traded_quantity", "traded_amount"]:
        d[c] = pd.to_numeric(d[c].astype(str).str.replace(",", ""), errors="coerce")
    d["date"] = pd.to_datetime(d.published_date, errors="coerce")
    d = d.dropna(subset=["date", "close"]).query("close>0").sort_values("date").drop_duplicates("date", keep="last").reset_index(drop=True)
    if len(d) < 5: return None
    old = (d.date < REAL_OPEN_FROM).values
    o, h, l, c = (d[k].values.astype(float).copy() for k in ["open", "high", "low", "close"])
    pc = np.r_[np.nan, c[:-1]]
    # R135: bonus / right share adjustment. The exchange's own % change tells us the adjusted previous close.
    ref = c / (1 + d.per_change.values / 100)
    ref = np.where(old, o, ref)                                   # old rows: open = adjusted previous close
    f = ref / pc
    days = d.date.diff().dt.days.values
    lim = np.where(d.date.values >= np.datetime64("2026-04-20"), .15, .10) + .02
    raw = c / pc - 1
    hidden = (raw < -lim) & (np.abs(f - 1) < .02) & (days < 60)   # drop beyond the daily limit but not flagged
    f = np.where(hidden, o / pc, f)
    f = np.where(np.isfinite(f) & (f < .985) & (f > .05), f, 1.0)
    shaky = d.date.isin(gap_days).values | ((d.date >= "2017-12-15") & old).values
    f = np.where(shaky & (f > .90), 1.0, f)
    # repair rows
    bad = ~np.isfinite(o) | (o <= 0); o = np.where(bad, c, o)
    h = np.where(np.isfinite(h) & (h > 0), h, c); l = np.where(np.isfinite(l) & (l > 0), l, c)
    h = np.maximum(h, c); l = np.minimum(l, c)
    o = np.clip(o, l, h)                                          # R158
    adj = np.r_[np.cumprod(f[::-1])[::-1][1:], 1.0]               # factor for all days BEFORE each event
    x = pd.DataFrame(dict(o=o * adj, h=h * adj, l=l * adj, c=c * adj, v=d.traded_quantity.fillna(0).values / adj,
                          t=d.traded_amount.fillna(0).values, raw=c), index=pd.DatetimeIndex(d.date))
    x.attrs["events"] = [(str(d.date[i].date()), round(float(f[i]), 4)) for i in np.where(f != 1)[0]]
    return x

def find_gap_days(folder):
    """If many stocks seem to have a share adjustment on the same day, a trading day is missing in the data instead."""
    n = {}; tot = {}
    for p in glob.glob(os.path.join(folder, "*.csv")):
        if os.path.basename(p)[:-4] not in SECTOR: continue
        d = pd.read_csv(p, usecols=["published_date", "close", "per_change"], na_values=["-", "nan"])
        c, q = pd.to_numeric(d.close, errors="coerce"), pd.to_numeric(d.per_change, errors="coerce")
        off = ((c / (1 + q / 100)) / c.shift() - 1).abs() > .004
        for x, y in zip(d.published_date, off):
            tot[x] = tot.get(x, 0) + 1; n[x] = n.get(x, 0) + int(y)
    return [pd.Timestamp(x) for x in n if x >= "2018-03-15" and tot[x] >= 20 and n[x] > .25 * tot[x]]

def load_all(folder):
    out = {}; gaps = find_gap_days(folder)
    for p in sorted(glob.glob(os.path.join(folder, "*.csv"))):
        s = os.path.basename(p)[:-4]
        if s in SECTOR:
            x = load_symbol(p, gaps)
            if x is not None and len(x) >= 30: out[s] = x
    load_all.gap_days = gaps
    return out

def period(ix, tf):
    """A number for the week, month, quarter, half-year or year of each day, and the last calendar day of the newest one."""
    if tf in "HY":
        half = (ix.month > 6).astype(int) if tf == "H" else 1; code = np.asarray(ix.year * 2 + half); y = ix[-1].year
        return code, pd.Timestamp(y, 12, 31) if code[-1] % 2 else pd.Timestamp(y, 6, 30)
    per = ix.to_period({"W": "W-FRI", "M": "M", "Q": "Q"}[tf]); return per.asi8, per[-1].end_time.normalize()

def resample(d, tf, last_market_day):
    """Finished candles only (R14). Returns arrays plus, for each candle, the index of its last day."""
    if tf == "D":
        return dict(o=d.o.values, h=d.h.values, l=d.l.values, c=d.c.values, end=np.arange(len(d)), start=np.arange(len(d)))
    code, over = period(d.index, tf)
    first = np.r_[True, code[1:] != code[:-1]]; st = np.where(first)[0]; en = np.r_[st[1:] - 1, len(d) - 1]
    fin = over <= pd.Timestamp(last_market_day) + pd.Timedelta(days=1 if tf == "W" else 0)
    if not fin: st, en = st[:-1], en[:-1]
    h = np.maximum.reduceat(d.h.values, np.where(first)[0])[:len(st)]; l = np.minimum.reduceat(d.l.values, np.where(first)[0])[:len(st)]
    return dict(o=d.o.values[st], h=h, l=l, c=d.c.values[en], end=en, start=st)

# ---------------------------------------------------------------- indicators
def sma(x, n):
    r = np.full(len(x), np.nan)
    if len(x) >= n:
        cs = np.cumsum(np.r_[0., x]); r[n-1:] = (cs[n:] - cs[:-n]) / n
    return r

@njit(cache=True)
def ema(x, n):
    r = np.full(len(x), np.nan)
    if len(x) < n: return r
    a = 2 / (n + 1); e = x[:n].mean(); r[n-1] = e
    for i in range(n, len(x)): e += a * (x[i] - e); r[i] = e
    return r

@njit(cache=True)
def atr(h, l, c, n=14):
    r = np.full(len(c), np.nan); s = 0.; 
    for i in range(len(c)):
        tr = h[i] - l[i] if i == 0 else max(h[i] - l[i], abs(h[i] - c[i-1]), abs(l[i] - c[i-1]))
        k = min(i + 1, n); s = tr if i == 0 else s + (tr - s) / k
        r[i] = s
    return r

@njit(cache=True)
def rsi(c, n=14):                       # Wilder's RSI
    r = np.full(len(c), np.nan); g = 0.; b = 0.
    for i in range(1, len(c)):
        d = c[i] - c[i-1]; u = max(d, 0.); w = max(-d, 0.)
        if i <= n: g += u / n; b += w / n
        else: g = (g * (n-1) + u) / n; b = (b * (n-1) + w) / n
        if i >= n: r[i] = 100. if b == 0 else 100 - 100 / (1 + g / b)
    return r

def stoch(h, l, c, n=14):
    hh = pd.Series(h).rolling(n).max().values; ll = pd.Series(l).rolling(n).min().values
    k = np.where(hh > ll, 100 * (c - ll) / np.where(hh > ll, hh - ll, 1), 50.)
    return pd.Series(k).rolling(3).mean().values

# ---------------------------------------------------------------- zones
# columns: kind(0 reversal 1 continuation 2 no base) prox dist bars-in-base first-base-bar legout-bar born-bar s2-bar gc-bar garbage gap legout-size
@njit(cache=True)
def _demand(o, h, l, c, a, body, minr, maxb, gapk, gn, glook):
    out = []; N = len(c)
    ex = np.zeros(N, np.int8)
    for i in range(N):
        r = h[i] - l[i]
        if r > 0 and abs(c[i] - o[i]) > (body + 1e-6) * r and r >= (minr + 1e-6) * a[i]: ex[i] = 1 if c[i] > o[i] else -1
    for i in range(2, N):
        top1 = max(o[i-1], c[i-1])
        gap = (o[i] - top1) >= (gapk + 1e-6) * a[i-1] and o[i] > top1
        if not (ex[i] == 1 or (gap and ex[i] != -1)): continue
        # base
        j = i - 1; n = 0
        while j >= 0 and ex[j] == 0 and n <= maxb: j -= 1; n += 1
        nobase = False
        if n == 0:
            if not (ex[i-1] == -1 and c[i] >= o[i-1]): continue           # R57, R143
            nobase = True
            prox = max(min(o[i-1], c[i-1]), min(o[i], c[i])); dist = min(l[i-1], l[i]); hb = h[i-1]; kind = 2; b0 = i - 1; j = i - 2
            if prox <= dist + 1e-6 * abs(dist): continue
        else:
            if n > maxb or j < 0: continue
            bh = h[i-n:i].max(); bl = l[i-n:i].min()
            while j > 0 and n < maxb and h[j] <= bh + 1e-6 * abs(bh) and l[j] >= bl - 1e-6 * abs(bl):        # R8 hidden leg-in
                j -= 1; n += 1
                while j > 0 and ex[j] == 0 and n < maxb: bh = max(bh, h[j]); bl = min(bl, l[j]); j -= 1; n += 1
            if j < 0 or ex[j] == 0: continue
            b0 = i - n
            prox = -1e18; dist = 1e18; hb = -1e18
            for k in range(b0, i): prox = max(prox, o[k], c[k]); dist = min(dist, l[k]); hb = max(hb, h[k])
            kind = 0 if ex[j] == -1 else 1
            dist = min(dist, l[i])                                         # R11, R12
            if kind == 0: dist = min(dist, l[j])
            if n == 1 and h[b0] - l[b0] <= a[b0] * (1 - 1e-6) and h[i] - l[i] >= (1.5 + 1e-6) * a[b0]: prox = h[b0]   # R139
        # R83: leg-out must close beyond the whole base; allow it to finish within 3 green candles
        born = -1; m = 0
        for k in range(i, min(i + 3, N)):
            if k > i and ex[k] != 1: break
            m += 1
            if c[k] > max(hb, prox) + 1e-6 * abs(hb): born = k; break
        if born < 0 or prox <= dist + 1e-6 * abs(dist): continue
        s2 = NEVER
        if gap and l[i] > top1 + 1e-6 * abs(top1): s2 = born
        elif m >= 2: s2 = born
        elif i + 1 < N and ex[i+1] == 1: s2 = i + 1                         # R20
        # R78 good closing: above the high of the leg-in run that led here
        lev = hb; k = max(j, 0); cnt = 0
        while k >= 0 and cnt < 6 and (ex[k] == -1 or ex[k] == 0 or cnt == 0): lev = max(lev, h[k]); k -= 1; cnt += 1
        gc = NEVER
        for k in range(born, N):
            if c[k] > lev + 1e-6 * abs(lev): gc = k; break
            if c[k] < dist - 1e-6 * abs(dist): break
        g = 0
        for k in range(max(0, j - glook), j):
            if ex[k] == 0 and l[k] <= prox + 1e-6 * abs(prox) and h[k] >= dist - 1e-6 * abs(dist): g += 1
        out.append((float(kind), prox, dist, float(0 if nobase else n), float(b0), float(i), float(born), float(s2), float(gc), 1. if g >= gn else 0., 1. if gap else 0., (h[i] - l[i]) / a[i]))
    return out

COLS = "kind prox dist n b0 lo born s2 gc garbage gap size".split()

@njit(cache=True)
def _life(prox, dist, born, bar_end, bc, H, L, mv):
    """Daily history of one demand zone: first touch, first leave, second touch, broken day, day the move target was met."""
    N = len(H); ft = lv = t2 = bk = md = NEVER; inz = False; nt = 0
    for t in range(born + 1, N):
        if md == NEVER and H[t] >= prox + mv and ft == NEVER: md = t
        if L[t] <= prox + 1e-6 * abs(prox):
            if not inz:
                nt += 1; inz = True
                if nt == 1: ft = t
                elif nt == 2: t2 = t
        elif inz:
            inz = False
            if nt == 1: lv = t
    for k in range(len(bar_end)):
        if bar_end[k] > born and bc[k] < dist - 1e-6 * abs(dist): bk = bar_end[k]; break
    return ft, lv, t2, bk, md

def zones(b, D, side, tf):
    """side +1 demand, -1 supply (found by turning the chart upside down)."""
    if side == 1: o, h, l, c, H, L = b["o"], b["h"], b["l"], b["c"], D["h"], D["l"]
    else:
        o, h, l, c, H, L = -b["o"], -b["l"], -b["h"], -b["c"], -D["l"], -D["h"]
    a = atr(h, l, c)
    r = _demand(o, h, l, c, a, P["exciting_body"], P["min_range_atr"], P["max_base"], P["gap_atr"], P["garbage_n"], P["garbage_look"])
    if not r: return pd.DataFrame(columns=COLS + ["side", "tf", "bornd", "s2d", "gcd", "ft", "lv", "t2", "bk", "md", "b0d", "auth"])
    z = pd.DataFrame(r, columns=COLS); e = b["end"]
    day = lambda k: np.array([e[int(x)] if x < NEVER else NEVER for x in k])
    z["bornd"], z["s2d"], z["gcd"], z["b0d"] = day(z.born), day(z.s2), day(z.gc), b["start"][z.b0.astype(int).values]
    mv = P["move_pct"][tf]
    mvs = [mv * abs(p) for p in z.prox]
    life = [_life(p, d, int(bd), e, c, H, L, m) for p, d, bd, m in zip(z.prox, z.dist, z.bornd, mvs)]
    z[["ft", "lv", "t2", "bk", "md"]] = np.array(life, dtype=np.int64)
    # R151, R152: born while price reacted from an older, unbroken zone
    pr, di, bn, bk, b0, lo = (z[k].values for k in ["prox", "dist", "bornd", "bk", "b0", "lo"])
    au = np.ones(len(z), bool)
    for i in range(len(z)):
        lowest = l[int(b0[i]):int(lo[i]) + 1].min(); d0 = e[int(b0[i])]
        au[i] = not np.any((bn[:i] < d0) & (bk[:i] > d0) & (pr[:i] >= lowest - 1e-6 * abs(lowest)) & (di[:i] <= lowest + 1e-6 * abs(lowest)))
    z["auth"] = au
    if side == -1: z["prox"], z["dist"] = -z.prox, -z.dist
    z["side"], z["tf"] = side, tf
    return z

# ---------------------------------------------------------------- trend
def zone_trend(b, dz, sz, nd):
    """R39 to R41: trend state from broken zones. Returns the state known at the close of each day."""
    e = b["end"]; a = atr(b["h"], b["l"], b["c"]); pos = {int(x): k for k, x in enumerate(e)}
    ev = {}
    for z, s in ((dz, -1), (sz, 1)):
        for p, bk in zip(z.prox.values, z.bk.values):
            if bk < NEVER: ev.setdefault(int(bk), {-1: [], 1: []})[s].append(p)
    st = np.zeros(nd, np.int8); s = 0; last = 0
    for d in sorted(ev):
        st[last:d] = s; last = d; w = a[pos[d]]
        for sg in (-1, 1):
            q = sorted(ev[d][sg]); n = sum(1 for i in range(len(q)) if i == 0 or q[i] - q[i-1] > w)   # R41 merge close zones
            s = max(-1, min(1, s + sg * n))
    st[last:] = s
    return st

def sma_trend(b, nd, flat):
    """R31, R32: SMA 50 now against 7 candles ago."""
    m = sma(b["c"], 50); r = np.full(len(m), np.nan); r[7:] = m[7:] / m[:-7] - 1
    x = np.where(np.isnan(r), 0, np.where(r > flat, 1, np.where(r < -flat, -1, 0))).astype(np.int8)
    return spread(x, b["end"], nd, 0)

def spread(x, end, nd, fill):
    """Candle values -> value known at the close of each day."""
    k = np.searchsorted(end, np.arange(nd), side="right") - 1
    return np.where(k >= 0, np.asarray(x)[np.maximum(k, 0)], fill) if len(x) else np.full(nd, fill)

# ---------------------------------------------------------------- one stock
TFS = ["D", "W", "M", "Q"]
def analyse(d, last_day, tfs=TFS):
    nd = len(d); D = dict(o=d.o.values, h=d.h.values, l=d.l.values, c=d.c.values)
    S = dict(n=nd, D=D, date=d.index, t=d.t.values, bars={}, dz={}, sz={})
    for tf in tfs:
        b = resample(d, tf, last_day); S["bars"][tf] = b
        S["dz"][tf], S["sz"][tf] = zones(b, D, 1, tf), zones(b, D, -1, tf)
    first_real = int(np.searchsorted(d.index.values, np.datetime64(REAL_OPEN_FROM)))
    S["dz"]["D"] = S["dz"]["D"][S["dz"]["D"].b0d > first_real].reset_index(drop=True)      # daily candles are only real from here
    S["sz"]["D"] = S["sz"]["D"][S["sz"]["D"].b0d > first_real].reset_index(drop=True)
    S["zt"] = {tf: zone_trend(S["bars"][tf], S["dz"][tf], S["sz"][tf], nd) for tf in tfs}
    S["st"] = {tf: sma_trend(S["bars"][tf], nd, {"D": .003, "W": .01, "M": .02, "Q": .03}[tf]) for tf in tfs}
    S["ema"] = {}
    for tf in tfs[:3]:
        b = S["bars"][tf]; e20 = ema(b["c"], 20); e50 = ema(b["c"], 50)
        clear = np.minimum(b["l"][:], 1e18) > e20; clear[np.isnan(e20)] = False
        tr = clear & np.r_[False, clear[:-1]]                                               # R43
        recent = pd.Series(tr).rolling(6, min_periods=1).max().values.astype(bool)
        up = (e20 > e50); x = up & ~np.r_[True, up[:-1]] & ~np.isnan(e50)
        S["ema"][tf] = (spread(e20, b["end"], nd, np.nan), spread(recent, b["end"], nd, False),
                        spread(pd.Series(x).rolling(4, min_periods=1).max().values, b["end"], nd, 0))
    S["rsi"], S["sto"], S["atr"] = rsi(D["c"]), stoch(D["h"], D["l"], D["c"]), atr(D["h"], D["l"], D["c"])
    S["hi52"] = pd.Series(D["h"]).rolling(240, min_periods=60).max().values
    S["turn"] = pd.Series(d.t.values).rolling(60, min_periods=30).median().values
    return S

def index_from(stocks, cal, members, liquid=True):
    """Build an index from its members: turnover-weighted daily returns, with open, high and low."""
    num = {k: np.zeros(len(cal)) for k in "ohlc"}; den = np.zeros(len(cal))
    for s in members:
        d = stocks[s]; pc = np.r_[np.nan, d.c.values[:-1]]
        w = pd.Series(d.t.values).rolling(60, min_periods=10).mean().shift().values
        i = cal.get_indexer(d.index); ok = np.isfinite(pc) & np.isfinite(w) & (w > 0) & (i >= 0) & (np.abs(d.c.values / pc - 1) < .2)
        for k in "ohlc": np.add.at(num[k], i[ok], w[ok] * np.clip(d[k].values[ok] / pc[ok], .8, 1.2))
        np.add.at(den, i[ok], w[ok])
    good = den > 0; r = {k: np.where(good, num[k] / np.where(good, den, 1), 1.) for k in "ohlc"}
    c = 1000 * np.cumprod(r["c"]); pc = np.r_[1000, c[:-1]]
    x = pd.DataFrame(dict(o=pc * r["o"], h=pc * r["h"], l=pc * r["l"], c=c, v=0., t=den, raw=c), index=cal)
    x["h"] = x[["o", "h", "c"]].max(axis=1); x["l"] = x[["o", "l", "c"]].min(axis=1)
    return x.iloc[int(np.argmax(good)):]

def hit_flags(S, days=3):
    """For an index: demand support now (R88), and supply hit but not broken (R90)."""
    n = S["n"]; sup = np.zeros(n, bool); res = np.zeros(n, bool)
    for tf in S["dz"]:
        for z, f, ok in ((S["dz"][tf], sup, True), (S["sz"][tf], res, tf != "D")):
            if not ok: continue
            for ft, lv, t2, bk in zip(z.ft, z.lv, z.t2, z.bk):
                if ft >= n: continue
                a, b = ft, min(lv + days if lv < NEVER else n, bk, n)
                f[a:max(a, b)] = True
    return sup, res
