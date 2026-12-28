"""Proof that the scan never uses future prices: cut the data at old dates and compare."""
from portfolio import *
stocks = load_all(DATA); last = max(d.index[-1] for d in stocks.values())
# 1. no look-ahead: cut the data at past dates, the scan must be identical to the full-data version
bad = n = 0; rng = np.random.default_rng(3); ctxf = make_context(stocks, last)
for cut in ["2020-09-17", "2022-05-31", "2024-08-14", "2026-03-12"]:
    cut = pd.Timestamp(cut); sub = {s: d[d.index <= cut] for s, d in stocks.items() if (d.index <= cut).sum() >= 30}
    lastc = max(d.index[-1] for d in sub.values()); ctxc = make_context(sub, lastc)
    for s in rng.choice(sorted(sub), 40, replace=False):
        if sub[s].index[-1] != lastc or len(sub[s]) < 200: continue
        A, B = analyse(sub[s], lastc), analyse(stocks[s], last); u = len(sub[s]) - 1
        for tf in "DW":
            a = _a = A["dz"][tf]; b = B["dz"][tf]; b = b[b.bornd <= u]; a = a[a.bornd <= u]
            if len(a) != len(b): bad += 1; print("zones differ", s, tf, cut.date(), len(a), len(b)); continue
            for x, y in zip(a.itertuples(), b.itertuples()):
                if x.bk <= u: continue
                for c in (ctxc, ctxf): c["name"] = SECTOR[s]
                p, q = check(A, x, u, ctxc), check(B, y, u, ctxf); n += 1
                diff = [k for k in p if k not in ("loc_zone",) and not (p[k] == q[k] or (isinstance(p[k], float) and (np.isclose(p[k], q[k], rtol=1e-6) or (np.isnan(p[k]) and np.isnan(q[k])))))]
                if diff:
                    bad += 1
                    if bad < 25: print(s, tf, cut.date(), diff[:6], [(p[k], q[k]) for k in diff[:3]])
print("no-look-ahead check:", n, "zones compared,", bad, "differences")
