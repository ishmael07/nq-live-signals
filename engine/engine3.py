"""Engine v3: S/R break -> retest -> entry, with optional key levels, HTF zones, filters and exit styles.
Defaults reproduce v2 behaviour. No look-ahead: every level/pivot is only usable after it is known."""
import numpy as np, pandas as pd

DEF=dict(tf=1, zone_tf=None, piv=3, tol_atr=0.35, zone_w_atr=0.30, max_w_atr=1.2, min_touches=3, zone_life=600,
         levels='pivots',            # 'pivots' | 'keys' | 'both'
         or_min=15,                   # opening range minutes for key levels
         brk_atr=0.20, brk_body=0.5, brk_vol=0.0, retest_bars=12, retest_tol_atr=0.10,
         entry='confirm',             # 'confirm' | 'limit'
         confirm='close_beyond', ent_atr=1.5,
         stop_buf_atr=0.15, rr=3.0, min_risk=0.5, max_risk=2.5,
         exit='fixed',                # 'fixed' | 'partial' | 'trail' | 'nextzone'
         trail_atr=2.0, be_at=0.0,
         vwap=False, htf_trend=0,     # htf_trend: EMA length on 15m closes (0=off)
         t_start='11:00', t_last='15:15', t_flat='15:55', max_trades=2, dirs='both', dow=None,
         accept_bars=0, disp_atr=0.0, daydir=False, skip=None, fade=False, fade_rr=2.0)

def hm(s):
    h,m=s.split(':'); return int(h)*60+int(m)

def resample(m1, tf):
    if tf==1: return m1
    r=m1.resample(f'{tf}min',label='left',closed='left')
    return pd.DataFrame({'o':r.o.first(),'h':r.h.max(),'l':r.l.min(),'c':r.c.last(),'v':r.v.sum()}).dropna()

def atr_of(b,n=14):
    pc=b.c.shift(); tr=np.maximum(b.h-b.l,np.maximum((b.h-pc).abs(),(b.l-pc).abs()))
    return tr.ewm(alpha=1/n,adjust=False).mean().values

class Zone:
    __slots__=('lo','hi','touches','first','last','broken','kind','pivots','day')
    def __init__(s,lo,hi,t,kind='piv',day=None):
        s.lo,s.hi,s.touches,s.first,s.last,s.broken,s.kind,s.pivots,s.day=lo,hi,1,t,t,False,kind,[],day

def pivot_events(m1, ztf, k):
    """Return list of (confirm_time_ns, pivot_time, price, atr) from zone_tf bars, sorted."""
    z=resample(m1,ztf); A=atr_of(z); H=z.h.values; L=z.l.values; idx=z.index
    rmax=pd.Series(H).rolling(2*k+1,center=True).max().values; rmin=pd.Series(L).rolling(2*k+1,center=True).min().values
    ev=[]; step=pd.Timedelta(minutes=ztf)
    for j in np.where((H==rmax)|(L==rmin))[0]:
        if j+k>=len(z) or not np.isfinite(A[j]): continue
        ct=idx[j+k]+step  # known once bar j+k has closed
        if H[j]==rmax[j]: ev.append((ct.value,idx[j],H[j],A[j]))
        if L[j]==rmin[j]: ev.append((ct.value,idx[j],L[j],A[j]))
    ev.sort(key=lambda e:e[0]); return ev

def key_levels(m1, or_min):
    """Per NY date: list of (known_from_time_ns, name, price)."""
    d=m1.copy(); t=d.index; mins=t.hour*60+t.minute
    d['date']=t.date; d['rth']=(mins>=570)&(mins<960)
    out={}
    days=sorted(d['date'].unique()); rth=d[d.rth]
    rg=rth.groupby('date').agg(h=('h','max'),l=('l','min'))
    for i,day in enumerate(days):
        lv=[]
        tz=t.tz; open_t=pd.Timestamp(f'{day} 09:30',tz=tz)
        prev=[x for x in rg.index if x<day]
        if prev:
            p=prev[-1]; lv+= [(open_t.value,'Prior-day high',rg.loc[p,'h']),(open_t.value,'Prior-day low',rg.loc[p,'l'])]
            on=d[(t>=pd.Timestamp(f'{p} 16:00',tz=tz))&(t<open_t)]
            if len(on): lv+=[(open_t.value,'Overnight high',on.h.max()),(open_t.value,'Overnight low',on.l.min())]
        orr=d[(t>=open_t)&(t<open_t+pd.Timedelta(minutes=or_min))]
        if len(orr): lv+=[((open_t+pd.Timedelta(minutes=or_min)).value,f'{or_min}m opening-range high',orr.h.max()),((open_t+pd.Timedelta(minutes=or_min)).value,f'{or_min}m opening-range low',orr.l.min())]
        out[day]=lv
    return out

def run(m1, P=None, collect=False, cache=None):
    P={**DEF,**(P or {})}
    tf=P['tf']; ztf=P['zone_tf'] or tf; k=P['piv']
    b=resample(m1,tf)
    O,H,L,C,V=b.o.values,b.h.values,b.l.values,b.c.values,b.v.values
    A=atr_of(b); n=len(b); idx=b.index; ival=idx.as_unit('ns').asi8
    step=pd.Timedelta(minutes=tf).value
    mins=(idx.hour*60+idx.minute).values; dates=idx.date
    # filters
    vavg=pd.Series(V).rolling(20,min_periods=5).mean().values
    if P['vwap']:
        rthmask=(mins>=570)&(mins<960)
        tp=(H+L+C)/3; w=np.where(V>0,V,1.0)
        g=pd.Series(dates)
        pv=pd.Series(np.where(rthmask,tp*w,0)).groupby(g).cumsum().values; vv=pd.Series(np.where(rthmask,w,0)).groupby(g).cumsum().values
        VW=np.where(vv>0,pv/np.maximum(vv,1e-9),np.nan)
    if P['htf_trend']:
        h15=resample(m1,15); e=h15.c.ewm(span=P['htf_trend'],adjust=False).mean()
        e.index=e.index+pd.Timedelta(minutes=15)  # known at bar close
        EM=e.reindex(idx,method='ffill').values
    if P['daydir']:
        op=pd.Series(np.where(mins==570,O,np.nan)); op=op.groupby(pd.Series(dates)).transform(lambda x:x.ffill()).values
        DO=op
    ev=pivot_events(m1,ztf,k) if P['levels'] in ('pivots','both') else []
    kl=key_levels(m1,P['or_min']) if P['levels'] in ('keys','both') else {}
    klq=[]  # flatten key levels
    for day,lv in kl.items():
        for (tk,name,px) in lv: klq.append((tk,name,px,day))
    klq.sort(key=lambda x:x[0])
    ei=0; ki=0
    t0,tl,tflat=hm(P['t_start']),hm(P['t_last']),hm(P['t_flat'])
    zones=[]; setups=[]; signals=[]
    for i in range(n):
        a=A[i]
        if not np.isfinite(a) or a<=0: continue
        tend=ival[i]+step
        # 1) pivots now known
        while ei<len(ev) and ev[ei][0]<=tend:
            _,pt,price,pa=ev[ei]; ei+=1
            tol=P['tol_atr']*pa; best=None
            for z in zones:
                if z.broken or z.kind!='piv': continue
                if z.lo-tol<=price<=z.hi+tol and max(z.hi,price)-min(z.lo,price)<=P['max_w_atr']*pa: best=z; break
            if best:
                best.lo=min(best.lo,price); best.hi=max(best.hi,price); best.touches+=1; best.last=i; best.pivots.append((pt,price))
            else:
                w=P['zone_w_atr']*pa/2; z=Zone(price-w,price+w,pt); z.last=i; z.pivots.append((pt,price)); zones.append(z)
        # key levels now known
        while ki<len(klq) and klq[ki][0]<=tend:
            tk,name,px,day=klq[ki]; ki+=1
            w=P['zone_w_atr']*a/2; z=Zone(px-w,px+w,pd.Timestamp(tk,tz=idx.tz),kind=name,day=day); z.touches=99; z.last=i; zones.append(z)
        if i%50==0:
            zones=[z for z in zones if not z.broken and ((z.kind=='piv' and i-z.last<=P['zone_life']) or (z.kind!='piv' and z.day==dates[i]))]
        # 2) setups
        new=[]
        for s in setups:
            z=s['z']; d=s['dir']
            if i-s['brk']>P['retest_bars'] or dates[i]!=dates[s['brk']]: continue
            edge = z.hi if d>0 else z.lo; far = z.lo if d>0 else z.hi
            if (C[i]-far)*d<0:  # failed breakout
                if P['fade'] and i>s['brk']:
                    ext=max(H[s['brk']:i+1]) if d>0 else min(L[s['brk']:i+1])
                    signals.append(dict(dir=-d,z=z,zs=s['zs'],brk=s['brk'],retest=i,conf=i,fill='close',stop_px=ext+d*P['stop_buf_atr']*a,fadeflag=True))
                continue
            if P['accept_bars'] and s['brk']<i<=s['brk']+P['accept_bars'] and (C[i]-edge)*d<0: continue
            touched = (L[i]<=edge+P['retest_tol_atr']*a) if d>0 else (H[i]>=edge-P['retest_tol_atr']*a)
            if P['entry']=='limit':
                if touched and i>s['brk']:
                    s['retest']=i; s['conf']=i; s['fill']='limit'; signals.append(s); continue
                new.append(s); continue
            if touched and s['retest'] is None and i>s['brk']: s['retest']=i
            if s['retest'] is not None and i>s['brk']:
                ok = (C[i]>O[i] and C[i]>z.hi) if d>0 else (C[i]<O[i] and C[i]<z.lo)
                if ok and P['confirm']=='strong': ok = abs(C[i]-O[i])>=0.5*(H[i]-L[i])
                if ok and P['confirm']=='engulf':
                    ok = abs(C[i]-O[i])>=abs(C[i-1]-O[i-1]) and ((C[i]>H[i-1]) if d>0 else (C[i]<L[i-1]))
                if ok: s['conf']=i; s['fill']='close'; signals.append(s); continue
                if i-s['retest']>=2: s['retest']=None
            new.append(s)
        setups=new
        if P['exit']=='nextzone':
            for sg in signals[::-1]:
                if sg['conf']!=i: break
                if 'nz' in sg: continue
                d=sg['dir']
                cands=[(zz.lo if d>0 else zz.hi) for zz in zones if not zz.broken and zz is not sg['z'] and zz.touches>=2 and ((zz.lo-C[i])*d>0.5*a if d>0 else (C[i]-zz.hi)>0.5*a)]
                sg['nz']=(min(cands) if d>0 else max(cands)) if cands else None
        # 3) breakouts
        if i==0: continue
        body=abs(C[i]-O[i]); rng=H[i]-L[i]+1e-9
        volok = P['brk_vol']<=0 or (np.isfinite(vavg[i-1]) and vavg[i-1]>0 and V[i]>=P['brk_vol']*vavg[i-1])
        if not volok or body/rng<P['brk_body'] or body<P['disp_atr']*a: continue
        for z in zones:
            if z.broken or z.touches<P['min_touches']: continue
            if C[i]>z.hi+P['brk_atr']*a and C[i-1]<=z.hi and C[i]>O[i]:
                z.broken=True; setups.append(dict(dir=1,z=z,zs=(z.lo,z.hi,z.touches,list(z.pivots),z.first,z.kind),brk=i,retest=None))
            elif C[i]<z.lo-P['brk_atr']*a and C[i-1]>=z.lo and C[i]<O[i]:
                z.broken=True; setups.append(dict(dir=-1,z=z,zs=(z.lo,z.hi,z.touches,list(z.pivots),z.first,z.kind),brk=i,retest=None))
    # ---- trades on 1m ----
    m_idx=m1.index; mO,mH,mL,mC=m1.o.values,m1.h.values,m1.l.values,m1.c.values
    mmins=(m_idx.hour*60+m_idx.minute).values; mdates=m_idx.date
    pos_end=None; trades=[]; per_day={}; tick=0.25
    for s in sorted(signals,key=lambda s:s['conf']):
        i=s['conf']; d=s['dir']; z=s['z']; a=A[i]
        bar_end=idx[i]+pd.Timedelta(minutes=tf)
        if not (t0<=mins[i] and mins[i]+tf<=tl): continue
        if P['dirs']=='long' and d<0 or P['dirs']=='short' and d>0: continue
        if P['dow'] is not None and idx[i].dayofweek not in P['dow']: continue
        if P['vwap'] and (not np.isfinite(VW[i]) or (C[i]-VW[i])*d<0): continue
        if P['daydir'] and (not np.isfinite(DO[i]) or (C[i]-DO[i])*d<0): continue
        if P['skip'] and hm(P['skip'][0])<=mins[i]<hm(P['skip'][1]): continue
        if P['htf_trend'] and (not np.isfinite(EM[i]) or (C[i]-EM[i])*d<0): continue
        if pos_end is not None and bar_end<=pos_end: continue
        day=dates[i]
        if per_day.get(day,0)>=P['max_trades']: continue
        if s['fill']=='limit':
            edge = z.hi if d>0 else z.lo
            entry = edge if (O[i]-edge)*d>0 else O[i]   # gap through -> open
            entry = round(entry/tick)*tick
            start_t = idx[i]  # walk this signal bar's minutes from the start
        else:
            if not s.get('fadeflag') and (C[i]-z.hi if d>0 else z.lo-C[i])>P['ent_atr']*a: continue
            entry=C[i]+d*tick; start_t=bar_end
        sp = z.lo-P['stop_buf_atr']*a if d>0 else z.hi+P['stop_buf_atr']*a
        if s.get('fadeflag'): sp=s['stop_px']
        sp=round(sp/tick)*tick; risk=(entry-sp)*d
        if risk<P['min_risk']*a or risk>P['max_risk']*a: continue
        tp=round((entry+d*(P['fade_rr'] if s.get('fadeflag') else P['rr'])*risk)/tick)*tick
        if P['exit']=='nextzone' and s.get('nz') is not None:
            nzt=s['nz']-d*0.1*a
            if (nzt-entry)*d>=1.0*risk: tp=round(min(nzt,tp) /tick)*tick if d>0 else round(max(nzt,tp)/tick)*tick
        j0=m_idx.searchsorted(start_t)
        if j0>=len(m_idx) or mdates[j0]!=day: continue
        if s['fill']=='limit':
            # find the first minute inside the signal bar that actually touches the limit
            j=j0; end=m_idx.searchsorted(bar_end)
            while j<end and not ((mL[j]<=entry) if d>0 else (mH[j]>=entry)): j+=1
            if j>=end: continue
            j0=j
        stop=sp; mae=0.0; ex=None; reason=None; be=False; part=False; trail=None; realized=0.0; size=1.0
        j=j0; first=True
        while j<len(m_idx):
            if mdates[j]!=day or mmins[j]>=tflat:
                if mdates[j]!=day: j-=1; ex=mC[j]
                else: ex=mO[j]
                reason='time'; break
            hi,lo=mH[j],mL[j]
            if first and s['fill']=='limit':
                # fill minute: only stop can be judged (conservative), target needs later minutes
                if (lo<=stop) if d>0 else (hi>=stop): ex=stop-d*tick; reason='stop'; break
                first=False; j+=1; continue
            first=False
            mae=min(mae,(lo-entry)*d if d>0 else (entry-hi))
            fav=(hi-entry) if d>0 else (entry-lo)
            if (lo<=stop) if d>0 else (hi>=stop):
                gap=(mO[j]<stop) if d>0 else (mO[j]>stop)
                ex=(mO[j] if gap else stop)-d*tick; reason='stop' if not be else ('breakeven' if not part else 'runner stop'); break
            if P['exit']=='partial' and not part and fav>=risk:
                realized+=0.5*risk; size=0.5; part=True; stop=entry+d*tick; be=True
            if P['exit'] in ('fixed','partial','nextzone') and ((hi>=tp) if d>0 else (lo<=tp)):
                ex=tp; reason='target'; break
            if P['exit']=='trail':
                if fav>=risk: be=True
                if be:
                    cand=(mH[j]-P['trail_atr']*a) if d>0 else (mL[j]+P['trail_atr']*a)
                    stop=max(stop,cand,entry+tick) if d>0 else min(stop,cand,entry-tick)
            if P['be_at']>0 and not be and fav>=P['be_at']*risk: stop=entry+d*tick; be=True
            j+=1
        if ex is None:
            if j>=len(m_idx) and P.get('live'):
                j=len(m_idx)-1; ex=mC[j]; reason='open'
            else: continue
        pts=realized+size*(ex-entry)*d
        jx=min(max(j,0),len(m_idx)-1)
        t=dict(day=str(day),dir=d,entry_time=m_idx[j0] if s['fill']=='limit' else bar_end,exit_time=m_idx[jx],entry=entry,stop=sp,target=tp,
               exit=ex,pts=pts,R=pts/risk,risk=risk,mae=mae,reason=reason,kind=s['zs'][5],fade=bool(s.get('fadeflag')),
               zlo=z.lo,zhi=z.hi,touches=s['zs'][2],brk_time=idx[s['brk']],retest_time=idx[s['retest']],conf_time=idx[i],
               pivots=s['zs'][3],zfirst=s['zs'][4])
        trades.append(t); per_day[day]=per_day.get(day,0)+1; pos_end=m_idx[jx]
    tr=pd.DataFrame(trades)
    if collect=='state':
        zs=[dict(lo=z.lo,hi=z.hi,touches=z.touches,kind=z.kind,first=str(z.first)) for z in zones if not z.broken and (z.touches>=P['min_touches'])]
        pend=[dict(dir=s['dir'],lo=s['z'].lo,hi=s['z'].hi,brk=str(idx[s['brk']]),retest=str(idx[s['retest']]) if s['retest'] is not None else None) for s in setups]
        return tr,b,dict(zones=zs,pending=pend)
    return (tr,b) if collect else tr

def stats(tr):
    if tr is None or len(tr)==0: return dict(n=0,totR=0.0)
    w=tr[tr.R>0]; l=tr[tr.R<=0]; gl=-l.R.sum()
    eq=tr.R.cumsum(); dd=(eq-eq.cummax()).min()
    return dict(n=len(tr),win=round(len(w)/len(tr),3),avgR=round(float(tr.R.mean()),3),totR=round(float(tr.R.sum()),1),
                pf=round(float(w.R.sum()/gl),2) if gl>0 else 99.0,maxddR=round(float(dd),1),days=int(tr.day.nunique()))
