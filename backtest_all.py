"""Backtest summary used on the scanner page."""
import json; from portfolio import *; from scan import confirm_route
from checks_random import randomize
folder=DATA
stocks=load_all(folder);last=max(d.index[-1] for d in stocks.values());ctx=make_context(stocks,last);cal=ctx["cal"][ctx["cal"]>="2019-01-01"];x=pd.read_pickle("trades_2.pkl")
rt=[]
for s,g in x[x.tf=="D"].groupby("sym"):
    S=analyse(stocks[s],last)
    for r in g.itertuples():
        k=confirm_route(S,r.t0-1)
        if k and k["zone"] and abs(k["zone"][0]-r.prox)<1e-6*r.prox: rt.append(r.Index)
ok=["ok_"+k for k,_,_ in RULES];rest=[k for k in ok if k!="ok_core7"]
M={"GTF Mode":x[x[ok].all(axis=1)],"Near-GTF":x[x[rest].all(axis=1)&(x.core>=6)],"Confirmation route":x.loc[rt],"Every zone":x}
rng=np.random.default_rng(1);res=[];idx=ctx["idx"]["NEPSE market"][0].c.reindex(cal).ffill();idx=idx/idx.iloc[0]*5e5;cur={"Hold the market":idx};wk=np.r_[np.arange(0,len(cal),5),len(cal)-1]
for n,g in M.items():
    g=g[g.tf.isin(["D","W"])]
    r=(g.zone_ret-0)*100;row=dict(name=n,trades=len(g))
    for e in("x2","zone"):
        v=g[e+"_ret"]*100;d=(g[e+"_ret"]-g.ctl)*100;m=g.date.dt.to_period("M");q=pd.DataFrame(dict(v=d.values,m=m.values)).dropna().groupby("m").v.agg(["sum","size"]).values
        b=[(lambda z:z[:,0].sum()/z[:,1].sum())(q[rng.integers(0,len(q),len(q))]) for _ in range(2000)]
        c,log,u=simulate(g,stocks,cal,e);st={k:float(v2) for k,v2 in stats(c).items()}
        row[e]=dict(win=round(float((v>0).mean()*100),1),avg=round(float(v.mean()),2),edge=round(float(d.mean()),2),lo=round(float(np.percentile(b,5)),2),hi=round(float(np.percentile(b,95)),2),taken=len(log),inv=round(u*100),**st)
        cur[n+"|"+e]=c
    row["halves"]=[[round(float(h.x2_ret.mean()*100),2),round(float((h.x2_ret-h.ctl).mean()*100),2),len(h)] for h in (g[g.date<"2023"],g[g.date>="2023"])]
    if n!="Every zone":
        T=[stats(simulate(randomize(g,np.random.default_rng(i),stocks),stocks,cal,"x2")[0])["yearly"] for i in range(60)];row["rand"]=round(float(np.median(T)),1);row["beat"]=round(float(np.mean(np.array(T)<row["x2"]["yearly"])*100))
    res.append(row);print(json.dumps(row))
S={k:float(v) for k,v in stats(idx).items()}
json.dump(dict(rows=res,hold=S,dates=[f"{d:%Y%m%d}" for d in cal[wk]],curves={k:[int(v) for v in c.values[wk]/1000] for k,c in cur.items() if k in("Hold the market","GTF Mode|zone","Near-GTF|zone","Confirmation route|zone")}),open("backtest_summary.json","w"))
