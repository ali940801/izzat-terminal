"""Compare normalised SEC statements with a second compilation and with accounting identities, on live data. About 40 seconds.
Run from backend/: python ../scripts/check_fundamentals.py"""
import sys; sys.path.insert(0,'.')
from izzat.providers import sec,market,macro
from izzat.screens import screener
from izzat.screens.equity import cik_of
U={r['sym']:r for r in screener.universe()[0]}
bad=n=0; idb=idn=0; qn=qb=0; missing={}; ids={}
for t in "AAPL MSFT NVDA JPM XOM WMT KO PFE CAT DIS INTC ORCL COST UNH T HD MCD CSCO GE BA NFLX CRM NEE PLD UPS".split():
    try: d,_=sec.company(cik_of(market.resolve(t+" US EQUITY")))
    except Exception as e: print(t,'ERR',repr(e)[:150]); continue
    if not d['A']: print(t,'EMPTY'); continue
    e=max(d['A']); a=d['A'][e]; u=U.get(t); out=[]
    for k in ("Revenue","Operating income","Net income","Diluted EPS","Total assets","Equity","Operating cash flow","Capex","Long-term debt","Gross profit"):
        if k not in a: missing.setdefault(k,[]).append(t)
    if u:
        for k,f in (("Revenue","rev"),("Net income","ni"),("Total assets","assets"),("Equity","equity"),("Operating cash flow","cfo"),("Diluted EPS","eps")):
            if a.get(k) is not None and u.get(f) is not None:
                n+=1
                if abs(a[k]/u[f]-1)>.005: bad+=1; out.append((k,a[k],u[f]))
    for y,v in d['A'].items():
        if v.get("Total assets") and v.get("Total liabilities") is not None and v.get("Equity") is not None:
            idn+=1; g=abs(v["Total liabilities"]+v["Equity"]-v["Total assets"])/v["Total assets"]
            if g>.02: idb+=1; ids.setdefault(t,[]).append((y[:4],round(g,3)))
        es=[q for q in sorted(d['Q']) if q<=y][-4:]
        if len(es)==4 and all("Revenue" in d['Q'][q] for q in es) and "Revenue" in v:
            import datetime as D
            if 255<=(D.date.fromisoformat(y)-D.date.fromisoformat(es[0])).days<=290:
                qn+=1
                if abs(sum(d['Q'][q]["Revenue"] for q in es)/v["Revenue"]-1)>.005: qb+=1; out.append(("Qsum",y,sum(d['Q'][q]["Revenue"] for q in es)/v["Revenue"]))
    print(t,e,u and u.get('fy') or '',out[:6])
print("second-source fields",n,"differ",bad,"| balance identity",idn,"off>2%",idb,"| quarter sums",qn,"off",qb); print("missing",missing)
c,_=macro.treasury_curve() if isinstance(macro.treasury_curve(),tuple) else (macro.treasury_curve(),0)
f,_=macro.fred("DGS10"); f=dict(f)
try:
    last=c[-1] if isinstance(c,list) else c
    rows=c if isinstance(c,list) else [c]
    m=[(d,v.get(10),f.get(d)) for d,v in rows if d in f][-250:]; print("10y match",len(m),"max diff",max(abs(a-b) for _,a,b in m))
except Exception as x: print(repr(x),str(c)[:200])

print(ids)
