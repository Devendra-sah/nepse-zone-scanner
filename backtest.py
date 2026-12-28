"""Backtest. Step 1 lists every first touch of a fresh zone with all its checks. Step 2 tests the rules and exits."""
import sys, time
from setups import *
SETTLE = 3                 # shares bought today can be sold from the 3rd trading day after (T+2 settlement)
FEE = 0.00375              # broker 0.36% + SEBON 0.015%, each side
SLIP = 0.002               # extra cost when a stop is hit

@njit(cache=True)
def run(o, h, l, c, t0, entry, stop, target, trail, maxhold):
    """Returns exit day, exit price, reason (1 target, 2 stop, 3 time, 0 still open). Stop is assumed first when both are possible."""
    n = len(c); s = stop
    for t in range(t0 + 1, n):
        if trail[t] > s: s = trail[t]
        if t < t0 + SETTLE: continue
        locked = h[t] == l[t] and c[t] < c[t-1] * .92                  # limit-down with no buyers: cannot sell
        if locked: continue
        if o[t] <= s: return t, o[t] * (1 - SLIP), 2
        if l[t] <= s: return t, s * (1 - SLIP), 2
        if o[t] >= target: return t, o[t], 1
        if h[t] >= target: return t, target, 1
        if t - t0 >= maxhold: return t, c[t], 3
    return n - 1, c[n-1], 0

def trail_series(S, t0, tf="W"):
    """R118: after entry, the stop moves below each new weekly demand zone, never down."""
    x = np.zeros(S["n"]); a = S["dz"][tf]; a = a[a.bornd > t0]
    for p, d, b in zip(a.prox, a.dist, a.bornd):
        if b + 1 < S["n"]: x[int(b) + 1:] = np.maximum(x[int(b) + 1:], levels(p, d, 0)[1])
    return x

def list_trades(name, S, ctx, tf="D", start="2019-01-01", rng=None):
    D = S["D"]; o, h, l, c = D["o"], D["h"], D["l"], D["c"]; n = S["n"]; rows = []
    s0 = int(np.searchsorted(S["date"].values, np.datetime64(start))); none = np.zeros(n)
    for z in S["dz"][tf].itertuples():
        entry, stop = levels(z.prox, z.dist, S["atr"][int(z.bornd)]); t = int(z.bornd) + 1
        hit = np.where(l[t:] <= entry)[0]
        if not len(hit): continue
        t += int(hit[0])
        if t < max(s0, 60): continue
        if o[t] <= stop or c[t-1] <= entry: continue                       # gap through the stop, or never left the zone
        ctx["name"] = SECTOR.get(name); r = check(S, z, t - 1, ctx)
        if not r["liquid"]: continue
        fill = min(o[t], entry); r.update(sym=name, sector=SECTOR.get(name), t0=t, date=S["date"][t], fill=fill, b_gap=int(o[t] < c[t-1] - .25 * S["atr"][t-1]))
        risk = entry - stop; r["risk"] = risk / entry; tgz = r["target_zone"]
        tr = trail_series(S, t)
        ex = dict(x2=(entry + 2 * (entry - stop), none, 250), x3=(entry + 3 * (entry - stop), none, 250),
                  zone=(tgz if tgz and r["tgt_R"] >= 2 else entry + 2 * (entry - stop), none, 250), trail=(1e18, tr, 750),
                  time20=(1e18, none, 20), time60=(1e18, none, 60))
        for k, (tg, tl, mh) in ex.items():
            e, px, why = run(o, h, l, c, t, fill, stop, tg, tl, mh)
            net = px * (1 - FEE) / (fill * (1 + FEE)) - 1
            r[k + "_ret"], r[k + "_R"], r[k + "_t"], r[k + "_why"] = net, net / r["risk"], S["date"][e], why
        # control: same stock, similar period, random day, same stop size
        q = []; q2 = []; q3 = []
        for _ in range(6):
            j = int(rng.integers(max(s0, t - 125), min(n - 5, t + 125))) if n - 5 > max(s0, t - 125) else t
            f = o[j]; st = f * (1 - r["risk"])
            for lst, tg, mh in ((q, f * (1 + 2 * r["risk"]), 250), (q2, 1e18, 20)):
                e, px, why = run(o, h, l, c, j, f, st, tg, none, mh)
                if why: lst.append(px * (1 - FEE) / (f * (1 + FEE)) - 1)
            if _ < 3:
                e, px, why = run(o, h, l, c, j, f, st, 1e18, trail_series(S, j), 750); q3.append(px * (1 - FEE) / (f * (1 + FEE)) - 1)
        r["ctl"] = np.mean(q) if q else np.nan; r["ctl20"] = np.mean(q2) if q2 else np.nan
        r["ctl_trail"] = np.mean(q3) if q3 else np.nan
        # entry types 2 and 3 (Episode 9): wait for a close inside the zone and an open inside it
        r["e2_ret"] = r["e3_ret"] = np.nan
        if t + 1 < n and z.dist <= c[t] <= z.prox and z.dist <= o[t+1] <= z.prox:
            f = o[t+1]; e, px, why = run(o, h, l, c, t + 1, f, stop, f + 2 * (f - stop), none, 250); r["e2_ret"] = px * (1 - FEE) / (f * (1 + FEE)) - 1
            for j in range(t + 1, min(n, t + 11)):
                if l[j] <= stop: break
                if h[j] > z.prox:
                    f = max(o[j], entry); e, px, why = run(o, h, l, c, j, f, stop, f + 2 * (f - stop), none, 250); r["e3_ret"] = px * (1 - FEE) / (f * (1 + FEE)) - 1; break
        for k, _, f in RULES: r["ok_" + k] = bool(f(r))
        rows.append(r)
    return rows

if __name__ == "__main__":
    folder = sys.argv[1] if len(sys.argv) > 1 else DATA
    P["min_stop_atr"] = float(sys.argv[2]) if len(sys.argv) > 2 else P["min_stop_atr"]
    t = time.time(); stocks = load_all(folder); last = max(d.index[-1] for d in stocks.values())
    ctx = make_context(stocks, last); rng = np.random.default_rng(7); rows = []
    for s, d in stocks.items():
        if len(d) < 150: continue
        S = analyse(d, last)
        for tf in ("D", "W"): rows += list_trades(s, S, ctx, tf, rng=rng)
    x = pd.DataFrame(rows); x.to_pickle(f"trades_{P['min_stop_atr']:g}.pkl"); print(len(x), "first touches", round(time.time() - t), "s")
