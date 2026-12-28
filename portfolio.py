"""Turns the trade list into one account: Rs 5 lakh, 1% risk per trade, limits on size, holdings and sector."""
from backtest import *
def simulate(x, stocks, cal, exit_="x2", cash0=500_000, risk=.01, max_pos=.15, max_hold=12, max_sec=4, part=.05, seed=0):
    px = {s: stocks[s].c.reindex(cal).ffill().values for s in x.sym.unique()}
    ix = {d: i for i, d in enumerate(cal)}; x = x.sort_values(["date", "total", "loc"], ascending=[True, False, False])
    by = {k: g for k, g in x.groupby("date")}; cash = cash0; hold = []; eq = np.zeros(len(cal)); log = []; used = []
    for i, day in enumerate(cal):
        keep = []
        for p in hold:                                            # exits
            if p["out"] == day: cash += p["cost"] * (1 + p["ret"]); log.append(p)
            else: keep.append(p)
        hold = keep; val = cash + sum(p["q"] * px[p["sym"]][i] for p in hold)
        for r in (by[day].itertuples() if day in by else ()):
            if len(hold) >= max_hold or sum(p["sector"] == r.sector for p in hold) >= max_sec or any(p["sym"] == r.sym for p in hold): continue
            size = min(val * risk / r.risk, val * max_pos, cash / (1 + FEE), r.turnover * part); q = int(size // (r.fill * 10)) * 10
            if q < 10: continue
            cost = q * r.fill * (1 + FEE); cash -= cost
            hold.append(dict(sym=r.sym, sector=r.sector, q=q, cost=cost, ret=getattr(r, exit_ + "_ret"), out=getattr(r, exit_ + "_t"), date=day))
            if hold[-1]["out"] == day: hold[-1]["out"] = cal[min(i + 1, len(cal) - 1)]
        eq[i] = cash + sum(p["q"] * px[p["sym"]][i] for p in hold); used.append(1 - cash / eq[i])
    e = pd.Series(eq, cal); return e, log, float(np.mean(used))
def stats(e):
    y = (e.index[-1] - e.index[0]).days / 365.25; dd = (e / e.cummax() - 1).min(); r = e.pct_change().dropna()
    return dict(total=round((e.iloc[-1] / e.iloc[0] - 1) * 100, 1), yearly=round(((e.iloc[-1] / e.iloc[0]) ** (1 / y) - 1) * 100, 1), worst_fall=round(dd * 100, 1), sharpe=round(r.mean() / r.std() * 235 ** .5, 2) if r.std() else 0)
if __name__ == "__main__":
    import json
    stocks = load_all(DATA); last = max(d.index[-1] for d in stocks.values())
    ctx = make_context(stocks, last); cal = ctx["cal"][ctx["cal"] >= "2019-01-01"]; x = pd.read_pickle("trades_2.pkl")
    ok = ["ok_" + k for k, _, _ in RULES]; rest = [k for k in ok if k != "ok_core7"]
    M = {"Every zone": x, "Near-GTF (6/7 or 7/7)": x[x[rest].all(axis=1) & (x.core >= 6)], "GTF Mode (7/7)": x[x[ok].all(axis=1)]}
    out = {}; idx = ctx["idx"]["NEPSE market"][0].c.reindex(cal).ffill(); out["Hold the market"] = idx / idx.iloc[0] * 500_000
    print("Hold the market", stats(out["Hold the market"]))
    # equal amount in every liquid stock at the start
    s0 = [s for s, d in stocks.items() if d.index[0] < pd.Timestamp("2018-06-01") and d.t[d.index < "2019-01-01"].tail(60).median() >= 1e6]
    ew = pd.concat([stocks[s].c.reindex(cal, method="ffill") / stocks[s].c.asof(cal[0]) for s in s0], axis=1).mean(axis=1); print("equal weight hold", len(s0), stats(ew))
    for k, g in M.items():
        for ex in ("x2", "x3", "zone", "trail"):
            for tf in (["D"], ["D", "W"]):
                e, log, u = simulate(g[g.tf.isin(tf)], stocks, cal, ex); print(k, ex, tf, stats(e), "trades", len(log), "win", round(np.mean([p["ret"] > 0 for p in log]) * 100, 1), "invested", round(u * 100))
                out[f"{k}|{ex}|{''.join(tf)}"] = e
    pd.DataFrame(out).to_pickle("curves.pkl")
    for r_, mp in ((.02, .25), (.03, .34)): e, log, u = simulate(M["Near-GTF (6/7 or 7/7)"], stocks, cal, "x2", risk=r_, max_pos=mp); print("near risk", r_, stats(e), len(log), round(u * 100))
    y = pd.DataFrame(out)[["Hold the market"] + [c for c in out if c.endswith("|x2|DW")]].groupby(cal.year).agg(lambda s: s.iloc[-1]); print((y / y.shift().fillna(500000) * 100 - 100).round(1).to_string())
