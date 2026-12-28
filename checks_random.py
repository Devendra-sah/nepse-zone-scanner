"""Control test: random liquid stocks bought at the close on the same days, with the same stop sizes and a 2 x risk target."""
from portfolio import *
_c = {}
def randomize(g, r, stocks):
    if not _c: _c.update({s: (d.o.values, d.h.values, d.l.values, d.c.values, pd.Series(d.t.values).rolling(60, min_periods=30).median().values, {k: i for i, k in enumerate(d.index)}, d.index) for s, d in stocks.items()})
    rows = []; names = list(_c)
    for day, k in zip(pd.DatetimeIndex(g.date.values), r.permutation(g.risk.values)):
        for _ in range(60):
            s = names[r.integers(len(names))]; o, h, l, c, t, ix, di = _c[s]; j = ix.get(day)
            if j is None or j < 60 or not t[j-1] >= 1e6 or h[j] == l[j]: continue
            e, px, why = run(o, h, l, c, j, c[j], c[j] * (1 - k), c[j] * (1 + 2 * k), np.zeros(len(o)), 250)
            rows.append(dict(sym=s, sector=SECTOR[s], date=day, risk=k, fill=c[j], turnover=t[j-1], total=r.random(), loc=0, x2_ret=px * (1 - FEE) / (c[j] * (1 + FEE)) - 1, x2_t=di[e])); break
    return pd.DataFrame(rows)
