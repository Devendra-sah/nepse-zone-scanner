"""Turns zones into checked setups. The same function is used by the live scanner and by the backtest."""
from engine import *

def _active(z, u): return z[(z.bornd <= u) & (z.bk > u)]

def levels(prox, dist, atr_now=0.0):
    """R15, R16, R130: entry a little above the zone, stop a little below it.
    NEPSE addition: the stop is never closer than a set number of average daily ranges, because shares cannot be sold for two days."""
    entry = prox * (1 + P["entry_buf"]); stop = dist * (1 - P["stop_buf"]) - P["stop_zone"] * (prox - dist)
    return entry, min(stop, entry - P["min_stop_atr"] * atr_now)

EXEC = {"D": dict(trend="W", loc=["M", "Q"], sup=["M", "Q"], tgt=["W", "M", "Q"]),
        "W": dict(trend="M", loc=["Q"], sup=["Q"], tgt=["M", "Q"])}

def check(S, z, u, ctx=None):
    """All checks for demand zone z (a row of S['dz'][tf]) using only what is known at the close of day u."""
    tf = z.tf; E = EXEC[tf]; D = S["D"]; c = D["c"][u]
    entry, stop = levels(z.prox, z.dist, S["atr"][int(z.bornd)]); risk = entry - stop
    r = dict(tf=tf, kind=int(z.kind), prox=z.prox, dist=z.dist, entry=entry, stop=stop, risk_pct=risk / entry, n_base=int(z.n), close=c,
             away=c / entry - 1, bornd=int(z.bornd), b0d=int(z.b0d))
    # --- core score (R19 to R22)
    tests = 0 if z.ft > u else (0 if z.lv > u else (1 if z.t2 > u else 2))
    r["inzone"] = bool(z.ft <= u < z.lv or z.t2 <= u); r["tests"] = tests
    r["p_fresh"] = {0: 3, 1: 1.5}.get(tests, 0); r["p_strength"] = 2 if z.s2d <= u else 1
    r["p_base"] = 2 if z.n <= 3 else 1; r["core"] = r["p_fresh"] + r["p_strength"] + r["p_base"]
    # --- zone quality
    r["good_close"] = bool(z.gcd <= u); r["moved"] = bool(z.md <= u); r["garbage"] = bool(z.garbage); r["authentic"] = bool(z.auth)
    # --- location (R24, R25, R30, R37)
    best = (0, None)
    for q in E["loc"]:
        a = _active(S["dz"][q], u)
        for p, d, ft, lv, t2 in zip(a.prox, a.dist, a.ft, a.lv, a.t2):
            if t2 <= u: continue                                                    # tested more than once
            if z.dist < d * .985 or z.prox < d: continue
            lvl = 2 if z.dist <= p else (1 if z.dist <= p * 1.05 else 0)            # 2 coinciding, 1 just above
            if lvl > best[0]: best = (lvl, (q, float(p), float(d)))
    r["loc"], r["loc_zone"] = best
    # --- supply above (R28, R29, R49, R70, R76)
    room = np.inf; tgt = None; inside = False; hit = False
    for q in E["sup"]:
        a = _active(S["sz"][q], u)
        for p, d, ft, t2 in zip(a.prox, a.dist, a.ft, a.t2):
            if p <= max(c, entry) and d >= entry and p <= c <= d: inside = True
            if d > entry: room = min(room, max(p, entry) - entry)
            for x in (ft, t2):
                if u - 120 <= x <= u: hit = True
    for q in E["tgt"]:
        a = _active(S["sz"][q], u); a = a[(a.prox > entry) & (a.t2 > u)]
        if len(a):
            tgt = float(a.prox.min()); break
    r["room_R"] = room / risk; r["inside_supply"] = inside; r["supply_hit"] = hit
    r["target_zone"] = tgt; r["tgt_R"] = (tgt - entry) / risk if tgt else np.inf
    # --- trend (R31, R39, R124)
    r["zt"], r["st"] = int(S["zt"][E["trend"]][u]), int(S["st"][E["trend"]][u])
    r["trend_ok"] = r["zt"] == 1 or (r["zt"] == 0 and r["st"] >= 0)
    # --- curve (R33, R34)
    lo = hi = None
    for q in E["loc"]:
        a = _active(S["dz"][q], u); b = _active(S["sz"][q], u)
        a, b = a[a.prox <= max(entry, c)], b[b.prox >= entry]
        if len(a) and len(b): lo, hi = float(a.prox.max()), float(b.prox.min()); break
    r["curve"] = float(np.clip((entry - lo) / (hi - lo), 0, 1)) if lo is not None and hi > lo else np.nan
    # --- bonus points (R42, R44, R88, R112)
    em = 0; cr = 0
    for q in ("D", "W", "M"):
        e, t, x = S["ema"][q]
        if t[u] and z.dist <= e[u] <= z.prox * 1.002: em = 1
        if q in ("D", "W") and x[u]: cr = 1
    r["b_ema"], r["b_cross"] = em, cr if r["zt"] != 0 else 0
    lo5 = slice(max(0, u - 4), u + 1); sto = np.nanmin(S["sto"][lo5]) if u > 20 else 50
    div = False
    if u > 60:
        L, R = D["l"], S["rsi"]; k = u - 4 + int(np.argmin(L[u-4:u+1])); j = u - 45 + int(np.argmin(L[u-45:u-9]))
        div = bool(L[k] < L[j] and R[k] > R[j] and R[j] <= 35)
    r["b_osc"] = int(sto <= 20 or div)
    r["b_sector"] = r["sector_warn"] = r["mkt_warn"] = 0; r["mkt"] = 0
    if ctx:
        day = S["date"][u]; k = ctx["cal"].get_loc(day)
        s = ctx["sec"].get(ctx["name"])
        if s is not None: r["b_sector"], r["sector_warn"] = 2 * int(s[0][k]), int(s[1][k])
        r["mkt_warn"], r["mkt"] = int(ctx["mkt"][1][k]), int(ctx["mkt"][2][k])
    r["bonus"] = r["b_ema"] + r["b_cross"] + r["b_osc"] + r["b_sector"]; r["total"] = r["core"] + r["bonus"]
    # --- can it be traded
    r["turnover"] = S["turn"][u]; r["liquid"] = bool(S["turn"][u] >= P["min_turnover"])
    r["dd52"] = c / S["hi52"][u] - 1 if S["hi52"][u] > 0 else 0
    return r

# the GTF Mode checklist: (key, text, test)
RULES = [
    ("core7", "Score 7/7", lambda r: r["core"] == 7),
    ("location", "Monthly or quarterly demand zone supports it", lambda r: r["loc"] >= 1),
    ("trend", "Weekly trend is up, or sideways without a falling average", lambda r: r["trend_ok"]),
    ("closing", "Good closing", lambda r: r["good_close"]),
    ("clean", "Clean area, and price moved away with force", lambda r: r["moved"] and not r["garbage"]),
    ("supply", "Not inside big supply, and at least 2 x risk of room", lambda r: not r["inside_supply"] and r["room_R"] >= 2 and r["tgt_R"] >= 2),
    ("curve", "Not in the expensive third", lambda r: not (r["curve"] > 2 / 3)),
]

def make_context(stocks, last):
    cal = pd.DatetimeIndex(sorted(set().union(*[d.index for d in stocks.values()])))
    cal = cal[cal >= "2012-01-01"]
    names = sorted({SECTOR[s] for s in stocks}); ctx = dict(cal=cal, sec={}, idx={})
    def build(members):
        x = index_from(stocks, cal, members); return x, analyse(x, last)
    x, S = build(list(stocks)); sup, res = hit_flags(S)
    pad = lambda a, x, f: np.r_[np.full(len(cal) - len(x), f), a]
    ctx["mkt"] = (pad(sup, x, False), pad(res, x, False), pad(S["zt"]["W"], x, 0)); ctx["idx"]["NEPSE market"] = (x, S)
    for n in names:
        m = [s for s in stocks if SECTOR[s] == n]
        if len(m) < 4: continue
        x, S = build(m); sup, res = hit_flags(S)
        few = sum((np.arange(len(cal)) >= cal.searchsorted(stocks[q].index[0])).astype(int) for q in m)[-len(x):] < 4   # too few members on that day
        sup, res = sup & ~few, res & ~few; ctx["sec"][n] = (pad(sup, x, False), pad(res, x, False), pad(S["zt"]["W"], x, 0)); ctx["idx"][n] = (x, S)
    return ctx
