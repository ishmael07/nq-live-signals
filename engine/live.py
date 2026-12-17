"""Live runner: pulls NQ=F 1-minute bars from Yahoo Finance (CME data, ~10 min delayed),
runs the break-and-retest engine, and writes JSON for the website.
Usage: python engine/live.py OUT_DIR [PREV_HISTORY_JSON]"""
import sys, os, json, time, urllib.request
from datetime import datetime, timezone, timedelta
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(__file__))
import engine3 as E
from sim import simulate

HERE=os.path.dirname(__file__)
CFG=json.load(open(os.path.join(HERE,'config.json')))
TZ='America/New_York'

def fetch(sym='NQ=F', rng='5d'):
    last=None
    for host in ('query1','query2','query1'):
        try:
            url=f'https://{host}.finance.yahoo.com/v8/finance/chart/{sym}?interval=1m&range={rng}&includePrePost=true'
            r=urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':'Mozilla/5.0'}),timeout=30)
            res=json.load(r)['chart']['result'][0]; q=res['indicators']['quote'][0]
            df=pd.DataFrame({'t':res['timestamp'],'o':q['open'],'h':q['high'],'l':q['low'],'c':q['close'],'v':q['volume']}).dropna()
            df['t']=(df.t//60)*60; df=df.drop_duplicates('t',keep='last')
            df.index=pd.to_datetime(df.t,unit='s',utc=True).dt.tz_convert(TZ)
            return df[['o','h','l','c','v']].astype(float)
        except Exception as e:
            last=e; time.sleep(5)
    raise RuntimeError(f'Yahoo fetch failed: {last}')

def ep(t): return int(pd.Timestamp(t).timestamp())

def trade_json(t):
    return dict(day=t.day,dir=int(t.dir),entry=float(t.entry),stop=float(t.stop),target=float(t.target),exit=float(t.exit),
                R=round(float(t.R),2),risk=round(float(t.risk),2),reason=t.reason,kind=t.kind,fade=bool(t.fade),zlo=round(float(t.zlo),2),zhi=round(float(t.zhi),2),
                touches=int(min(t.touches,99)),brk=ep(t.brk_time),rt=ep(t.retest_time),conf=ep(t.conf_time),et=ep(t.entry_time),xt=ep(t.exit_time),
                piv=[[ep(p),round(float(v),2)] for p,v in t.pivots])

def main():
    out=sys.argv[1]; prev=sys.argv[2] if len(sys.argv)>2 else None
    os.makedirs(f'{out}/data',exist_ok=True)
    hist=[]; started=None; done=[]
    if prev and os.path.exists(prev):
        try:
            pj=json.load(open(prev)); hist=pj.get('trades',[]); started=pj.get('started'); done=pj.get('days',[])
        except Exception: hist=[]
    done=set(done)|{h['day'] for h in hist}
    now=datetime.now(timezone.utc)
    df=fetch()
    P={**CFG['params'],'live':True}
    tr,_,state=E.run(df,P,collect='state')
    last=df.index[-1]
    m=df.index.hour*60+df.index.minute
    sess=df.index[m>=570][-1].date()   # latest date that has regular-hours bars
    bars=df[(df.index>=pd.Timestamp(f'{sess} 08:00',tz=TZ))&(df.index<pd.Timestamp(f'{sess} 16:15',tz=TZ))]
    trades=[trade_json(t) for t in tr.itertuples()] if len(tr) else []
    today=[t for t in trades if t['day']==str(sess)]
    # Forward-test record. A session is written once, by the first run after its close, and never
    # changed again. The first 2 days of the data window are skipped (zones need history to form).
    started=started or str(sess)
    warm=max(str(df.index[0].date()+timedelta(days=2)),started)
    rth=sorted({str(d) for d in df.index[(m>=570)&(m<960)].date})
    closed=[d for d in rth if d<str(last.date()) or (d==str(last.date()) and last.hour*60+last.minute>=960)]
    for d in closed:
        if d<warm or d in done: continue
        for t in trades:
            if t['day']==d and t['reason']!='open':
                t2=dict(t); t2.pop('piv',None); hist.append(t2)
        done.add(d)
    hist.sort(key=lambda h:h['et'])
    acct=dict(trades=len(hist))
    if hist:
        h=pd.DataFrame(hist); h['entry_time']=pd.to_datetime(h.et,unit='s'); h['pts']=h.R*h.risk; h['mae']=np.minimum(0,-h.risk)
        o,a=simulate(h,'MNQ',CFG.get('risk_usd',200))
        acct.update(win=round(float((h.R>0).mean()),3),totR=round(float(h.R.sum()),2),net=round(float(o.pnl.sum()),2) if len(o) else 0,
                    eq=[[int(x.entry_time.timestamp()),round(float(x.bal),2)] for x in o.itertuples()] if len(o) else [],
                    evals=a.to_dict('records') if len(a) else [])
    mins=last.hour*60+last.minute; nyn=now.astimezone(pd.Timestamp.now(tz=TZ).tz)
    live=dict(updated=int(now.timestamp()),last_bar=ep(last),delay_min=round((now.timestamp()-ep(last))/60,1),session=str(sess),
              market_open=bool(nyn.weekday()<5 and 570<=nyn.hour*60+nyn.minute<960),
              price=float(df.c.iloc[-1]),params=CFG['params'],risk_usd=CFG.get('risk_usd',200),
              t0=ep(bars.index[0]) if len(bars) else 0,
              bars=[[ep(i)-ep(bars.index[0]),round(r.o,2),round(r.h,2),round(r.l,2),round(r.c,2)] for i,r in zip(bars.index,bars.itertuples())],
              zones=[dict(lo=round(z['lo'],2),hi=round(z['hi'],2),touches=min(z['touches'],99),kind=z['kind'],first=ep(z['first'])) for z in state['zones']],
              pending=[] if not (nyn.weekday()<5 and 570<=nyn.hour*60+nyn.minute<960) else [dict(dir=p['dir'],lo=round(p['lo'],2),hi=round(p['hi'],2),brk=ep(p['brk']),retest=ep(p['retest']) if p['retest'] else None) for p in state['pending']],
              trades=today,hist_n=len(hist),hist_days=len(done))
    json.dump(live,open(f'{out}/data/live.json','w'),separators=(',',':'))
    json.dump(dict(started=started,days=sorted(done),trades=hist,account=acct),open(f'{out}/data/history.json','w'),separators=(',',':'))
    print(f'ok: last bar {last}, {len(today)} trades today, {len(hist)} in history')

if __name__=='__main__': main()
