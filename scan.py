"""Daily scan. Reads the price files, applies every rule, and writes data.js for the scanner page."""
import sys, json, datetime
from setups import *
from setups import _active

def confirm_route(S, u, look=120):
    """Episode 14 (R54 to R58): price touched a monthly or quarterly demand zone, then a daily supply zone broke. Returns the latest story."""
    out = []
    for q in ("M", "Q"):
        a = S["dz"][q]; a = a[(a.bornd <= u) & (a.bk > u)]
        for z in a.itertuples():
            tt = [x for x in (z.ft, z.t2) if u - look <= x <= u]
            if not tt: continue
            t = max(tt); s = S["sz"]["D"]; s = s[(s.bornd < t + 40) & (s.bk > t) & (s.prox > z.dist)]
            br = s.bk[s.bk <= u]; r = dict(tf=q, prox=float(z.prox), dist=float(z.dist), touch=int(t), stage="Watching", zone=None)
            if len(br):
                r["stage"] = "Confirmed"; r["conf"] = int(br.min()); d = S["dz"]["D"]
                d = d[(d.b0d > t - 3) & (d.bornd <= u) & (d.bk > u) & (d.ft > u)]
                if len(d): k = d.loc[d.prox.idxmin()]; r["zone"] = (float(k.prox), float(k.dist))
            out.append(r)
    return max(out, key=lambda r: r["touch"]) if out else None

def story(r, S, u):
    T = {1: "up", 0: "sideways", -1: "down"}; tn = {"D": "daily", "W": "weekly", "M": "monthly", "Q": "quarterly"}
    k = {0: "drop, base, rally", 1: "rally, base, rally", 2: "sharp turn with no base"}[r["kind"]]
    p = [f"A {tn[r['tf']]} demand zone ({k}) formed on {S['date'][r['bornd']]:%d %b %Y}."]
    if r["loc_zone"]: q, a, b = r["loc_zone"]; p.append(f"It sits {'inside' if r['loc'] == 2 else 'just above'} a {tn[q]} demand zone at {b:,.1f} to {a:,.1f}.")
    else: p.append("No monthly or quarterly demand zone supports it.")
    p.append(f"The {tn[EXEC[r['tf']]['trend']]} trend is {T[r['zt']]} by broken zones and {T[r['st']]} by the 50-candle average.")
    if r["b_sector"]: p.append("Its sector is also at a demand zone.")
    if r["sector_warn"]: p.append("Warning: its sector has just hit a supply zone.")
    return " ".join(p)

ALL = ["D", "W", "M", "Q", "H", "Y"]; KEEP = dict(D=700, W=520)
BIGGER = dict(D=["M", "Q"], W=["Q"], M=["Q", "H"], Q=["H", "Y"], H=["Y"], Y=[])
RULES2 = ["Score 7/7", "The trend does not go against it", "Good closing", "Clean area, and price moved away with force", "A bigger zone supports it"]

def pack(d, tf, cal0):
    """Candles for the chart, the unfinished one included. One flat list: day step, close step, open/high/low minus close (prices x 10), volume."""
    if tf == "D": st = en = np.arange(len(d))
    else:
        code, _ = period(d.index, tf); st = np.where(np.r_[True, code[1:] != code[:-1]])[0]; en = np.r_[st[1:] - 1, len(d) - 1]
    x10 = lambda v: np.round(v * 10).astype(int)
    c = x10(d.c.values[en]); o = x10(d.o.values[st]); h = x10(np.maximum.reduceat(d.h.values, st)); l = x10(np.minimum.reduceat(d.l.values, st))
    v = np.add.reduceat(d.v.values, st); t = cal0.get_indexer(d.index[en]); k = KEEP.get(tf, 400)
    if tf == "D": k = min(k, int((d.index >= REAL_OPEN_FROM).sum()))
    c, o, h, l, v, t = (a[-k:] for a in (c, o, h, l, v, t)); g = t >= 0; c, o, h, l, v, t = (a[g] for a in (c, o, h, l, v, t)); out = []
    for i in range(len(c)): out += [int(t[i] - (t[i-1] if i else 0)), int(c[i] - (c[i-1] if i else 0)), int(o[i] - c[i]), int(h[i] - c[i]), int(l[i] - c[i]), int(float(f"{v[i]:.2g}"))]
    return out

def screen_zones(s, S, u, R, day, liquid):
    """Zones only for the screen: supply on every timeframe, and demand on monthly and bigger. Not part of the backtest."""
    out = []; c = S["D"]["c"][u]
    for tf in ALL:
        for side, src in ((1, S["dz"]), (-1, S["sz"])):
            if side == 1 and tf in "DW": continue                      # those come from the full seven-rule check
            best = []; ztf = EXEC[tf]["trend"] if tf in EXEC else tf
            for z in _active(src[tf], u).itertuples():
                if z.t2 <= u: continue
                away = (c / z.prox - 1) * side if side == 1 else z.prox / c - 1
                inz = bool(z.ft <= u < z.lv); tests = 0 if z.ft > u else (0 if u < z.lv else 1)
                if away > .15 or (away < 0 and not inz): continue
                pts = [{0: 3, 1: 1.5}[tests], 2 if z.s2d <= u else 1, 2 if z.n <= 3 else 1]; core = sum(pts)
                big = None
                if BIGGER[tf]:
                    big = False
                    for q in BIGGER[tf]:
                        a = _active(src[q], u); a = a[a.t2 > u]
                        if side == 1: big |= bool(((z.dist >= a.dist * .985) & (z.prox >= a.dist) & (z.dist <= a.prox * 1.05)).any())
                        else: big |= bool(((z.dist <= a.dist * 1.015) & (z.prox <= a.dist) & (z.dist >= a.prox * .95)).any())
                ok = [core == 7, bool(S["zt"][ztf][u] * side >= 0), bool(z.gcd <= u), bool(z.md <= u and not z.garbage), big]
                rest = all(x is not False for x in ok[1:]); g = "GTF" if rest and ok[0] else ("NEAR" if rest and core >= 6 else "ZONE")
                r = dict(s=s, tf=tf, side=side, g=g, ok=ok, core=core, total=core, pts=pts, p=R(z.prox), d=R(z.dist), away=R(away * 100), st="In zone" if inz else ("Near" if away <= .03 else "Waiting"),
                         touch=int(u - z.ft) if inz else None, tests=tests, b0=day(z.b0d), liq=liquid, born=f"{S['date'][int(z.bornd)]:%d %b %Y}", kind=int(z.kind))
                if side == 1:
                    e, sl = levels(z.prox, z.dist, S["atr"][int(z.bornd)])
                    if c <= sl: continue
                    up = _active(S["sz"][tf], u); up = up[(up.prox > e) & (up.t2 > u)]; t = float(up.prox.min()) if len(up) else 0; far = t >= e + 2 * (e - sl)
                    r.update(e=R(e), sl=R(sl), t=R(t if far else e + 2 * (e - sl)), tz=bool(far), risk=R((e - sl) / e * 100))
                best.append(r)
            best.sort(key=lambda r: ({"GTF": 0, "NEAR": 1, "ZONE": 2}[r["g"]], r["st"] != "In zone", r["away"]))
            near = min(best, key=lambda r: (r["st"] != "In zone", r["away"]), default=None)
            out += [r for r in best if r["g"] != "ZONE" or r is near]
    return out

def main(folder, out="data.js"):
    stocks = load_all(folder); last = max(d.index[-1] for d in stocks.values()); ctx = make_context(stocks, last); cal = ctx["cal"]
    cal0 = pd.DatetimeIndex(cal); R = lambda x, k=1: None if x is None or not np.isfinite(x) else round(float(x), k)
    res = dict(date=str(last.date()), made=datetime.datetime.now().strftime("%d %b %Y %H:%M"), cal=[f"{x:%Y%m%d}" for x in cal0], stocks={}, setups=[], zones=[], rules2=RULES2, route=[], supply=[], rules=[t for _, t, _ in RULES],
               gaps=[str(g.date()) for g in sorted(load_all.gap_days) if g > last - pd.Timedelta(days=120)])
    for name, (x, S) in ctx["idx"].items():
        u = S["n"] - 1; sup, hit = hit_flags(S)
        res.setdefault("sectors", []).append(dict(name=name, chg=R((x.c.iloc[-1] / x.c.iloc[-2] - 1) * 100, 2), m1=R((x.c.iloc[-1] / x.c.iloc[-22] - 1) * 100), m12=R((x.c.iloc[-1] / x.c.iloc[-min(236, len(x))] - 1) * 100),
              t=[int(S["zt"][k][u]) for k in "DWM"], sup=bool(sup[u]), hit=bool(hit[u]), n=len(stocks) if name.startswith("NEPSE") else sum(SECTOR[s] == name for s in stocks)))
    for s, d in stocks.items():
        if d.index[-1] < last - pd.Timedelta(days=7) or len(d) < 60: continue
        S = analyse(d, last); u = S["n"] - 1; c = S["D"]["c"][u]; ctx["name"] = SECTOR[s]
        for tf in "HY":                                              # half-yearly and yearly, for the screen only
            b = S["bars"][tf] = resample(d, tf, last); S["dz"][tf], S["sz"][tf] = zones(b, S["D"], 1, tf), zones(b, S["D"], -1, tf)
            S["zt"][tf] = zone_trend(b, S["dz"][tf], S["sz"][tf], S["n"]); S["st"][tf] = np.zeros(S["n"], int)
        zb = {}
        for tf in ALL:
            zz = []
            for side, src in ((1, S["dz"]), (-1, S["sz"])):
                a = _active(src[tf], u); a = a[(a.prox / c - 1).abs() < (.25 if tf == "D" else .6)]
                a = a.iloc[np.argsort(np.abs(a.prox.values.astype(float) / c - 1))[:6]]
                zz += [[side, R(p), R(q), int(cal0.get_loc(S["date"][int(b)])) if S["date"][int(b)] >= cal0[0] else 0, 0 if f > u else (1 if t2 > u else 2)] for p, q, b, f, t2 in zip(a.prox, a.dist, a.b0d, a.ft, a.t2)]
            zb[tf] = zz
        res["stocks"][s] = dict(sec=SECTOR[s], c=R(c), chg=R((c / S["D"]["c"][u-1] - 1) * 100, 2), hi=R(S["hi52"][u]), turn=R(S["turn"][u], 0), liq=bool(S["turn"][u] >= P["min_turnover"]),
              zt=[int(S["zt"][k][u]) for k in ALL], st=[int(S["st"][k][u]) for k in TFS], z=zb,
              b={k: pack(d, k, cal0) for k in ALL})
        for tf in ("D", "W"):
            for z in _active(S["dz"][tf], u).itertuples():
                if z.t2 <= u or z.prox > c * 1.03 and z.dist > c: continue
                r = check(S, z, u, ctx)
                if r["away"] > .15 or c <= r["stop"]: continue
                if z.ft <= u and S["D"]["l"][int(z.ft):u+1].min() <= r["stop"]: continue
                ok = [bool(f(r)) for _, _, f in RULES]; rest = all(ok[1:])
                grade = "GTF" if all(ok) else ("NEAR" if rest and r["core"] >= 6 else "ZONE")
                tgt = r["target_zone"] if r["target_zone"] and r["tgt_R"] >= 2 else r["entry"] + 2 * (r["entry"] - r["stop"])
                res["setups"].append(dict(s=s, tf=tf, g=grade, ok=ok, core=r["core"], total=r["total"], bon=[r["b_sector"], r["b_ema"], r["b_cross"], r["b_osc"]], pts=[r["p_fresh"], r["p_strength"], r["p_base"]],
                    e=R(r["entry"]), sl=R(r["stop"]), t=R(tgt), t2=R(r["entry"] + 2 * (r["entry"] - r["stop"])), tz=bool(r["target_zone"] and r["tgt_R"] >= 2), p=R(z.prox), d=R(z.dist), away=R(r["away"] * 100), risk=R(r["risk_pct"] * 100),
                    st="In zone" if z.ft <= u < z.lv else ("Near" if r["away"] <= .03 else "Waiting"), touch=int(u - z.ft) if z.ft <= u < z.lv else None, tests=r["tests"], b0=int(cal0.get_loc(S["date"][int(z.b0d)])) if S["date"][int(z.b0d)] >= cal0[0] else 0,
                    loc=[r["loc_zone"][0], R(r["loc_zone"][1]), R(r["loc_zone"][2])] if r["loc_zone"] else None, warn=[r["sector_warn"], r["mkt_warn"]], auth=r["authentic"], liq=r["liquid"], story=story(r, S, u)))
        res["zones"] += screen_zones(s, S, u, R, lambda i: max(0, int(cal0.get_indexer([S["date"][int(i)]])[0])), res["stocks"][s]["liq"])
        k = confirm_route(S, u)
        if k and S["turn"][u] >= P["min_turnover"]:
            res["route"].append(dict(s=s, stage="Entry zone ready" if k["zone"] else k["stage"], tf=k["tf"], z=[R(k["prox"]), R(k["dist"])], touch=int(cal0.get_loc(S["date"][k["touch"]])), conf=int(cal0.get_loc(S["date"][k["conf"]])) if "conf" in k else None, e=[R(k["zone"][0]), R(k["zone"][1])] if k["zone"] else None))
        if S["turn"][u] >= P["min_turnover"]:
            for tf in ("Q", "M"):
                a = _active(S["sz"][tf], u); a = a[(a.prox <= c * 1.02) & (a.dist >= c)]
                if len(a): z = a.iloc[0]; res["supply"].append(dict(s=s, tf=tf, z=[R(z.prox), R(z.dist)], inside=bool(c >= z.prox))); break
    order = {"GTF": 0, "NEAR": 1, "ZONE": 2}; res["setups"].sort(key=lambda r: (order[r["g"]], not r["liq"], -sum(r["ok"]), -r["total"], r["away"]))
    try: res["bt"] = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "backtest_summary.json")))
    except FileNotFoundError: res["bt"] = None
    open(out, "w", encoding="utf-8").write("window.GTF=" + json.dumps(res, separators=(",", ":"), allow_nan=False) + ";")
    g = lambda k: sum(r["g"] == k and r["liq"] for r in res["setups"]); print(f"Scan of {res['date']}: {len(res['stocks'])} stocks | GTF Mode {g('GTF')} | Near-GTF {g('NEAR')} | other zones {g('ZONE')}")
    return res

if __name__ == "__main__":
    import setups; from engine import *
    main(sys.argv[1] if len(sys.argv) > 1 else DATA)
