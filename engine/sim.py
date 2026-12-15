"""$50K prop-style account simulation.
Rules (typical 50K futures evaluation): start $50,000; profit target +$3,000; trailing max loss $2,000
(trails end-of-day high-water balance, stops trailing once floor reaches $50,000); daily loss limit $1,000
(trading stops for the day, account survives); max 5 NQ / 50 MNQ. Breach of max loss intraday (incl. open
trade drawdown via MAE) = account failed."""
import numpy as np, pandas as pd
SPEC={'MNQ':dict(pv=2.0,comm=1.04),'NQ':dict(pv=20.0,comm=4.24)}

def size(risk_pts, risk_usd, contract, max_q):
    s=SPEC[contract]; q=int(risk_usd//(risk_pts*s['pv']+s['comm']))
    return max(0,min(q,max_q))

def simulate(tr, contract='MNQ', risk_usd=300, max_q=50, start=50000, target=3000, mll=2000, dll=1000, mode='eval'):
    """mode='eval': restart a fresh account after each pass/fail. mode='funded': one account, no target."""
    s=SPEC[contract]; out=[]; accounts=[]
    bal=start; peak_eod=start; floor=start-mll; day=None; day_pnl=0; halted=False; acct_start_day=None; acct_n=0
    def new_acct(d):
        nonlocal bal,peak_eod,floor,acct_start_day,acct_n
        bal=start; peak_eod=start; floor=start-mll; acct_start_day=d; acct_n=0
    new_acct(tr.day.iloc[0] if len(tr) else None)
    days=sorted(tr.day.unique()); by_day={d:g for d,g in tr.groupby('day')}
    for d in days:
        day_pnl=0; halted=False
        if acct_start_day is None: new_acct(d)
        for ti,t in by_day[d].iterrows():
            if halted: continue
            q=size(t.risk,risk_usd,contract,max_q)
            if q==0: continue
            pnl=t.pts*s['pv']*q - s['comm']*q
            worst=t.mae*s['pv']*q - s['comm']*q
            status=None
            if bal+worst<=floor:  # account blown intratrade
                pnl=floor-bal; status='fail'
            elif day_pnl+worst<=-dll:
                pnl=-dll-day_pnl; halted=True
            bal+=pnl; day_pnl+=pnl; acct_n+=1
            out.append(dict(ti=ti,day=d,entry_time=t.entry_time,q=q,pnl=round(pnl,2),bal=round(bal,2),acct=len(accounts)))
            if status=='fail':
                accounts.append(dict(start=acct_start_day,end=d,result='fail',pnl=round(bal-start,2),trades=acct_n)); acct_start_day=None; break
            if day_pnl<=-dll: halted=True
        if acct_start_day is None: continue
        # end of day trailing
        peak_eod=max(peak_eod,bal); floor=min(start, peak_eod-mll) if mode=='eval' else min(start+100, peak_eod-mll)
        if mode=='eval' and bal-start>=target:
            accounts.append(dict(start=acct_start_day,end=d,result='pass',pnl=round(bal-start,2),trades=acct_n)); acct_start_day=None
    if acct_start_day is not None:
        accounts.append(dict(start=acct_start_day,end=days[-1],result='open',pnl=round(bal-start,2),trades=acct_n))
    return pd.DataFrame(out), pd.DataFrame(accounts)
