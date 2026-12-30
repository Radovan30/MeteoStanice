"""Additional calculations for sections 5.3, 5.6, 5.9. Works with the two dated exports."""
from pathlib import Path
import sys, subprocess, tempfile
import numpy as np
import pandas as pd
from detekce.data import grid
from detekce.d3_mezi_stanicemi import d3_cross,log_ratio
from detekce.d5_cusum import d5_cusum
from detekce.d6_isolation_forest import features, FEATURES
from detekce.semisynteza import inject
from prepare_db_export import undervoltage_windows
from interval_quality import windows,CODES

if len(sys.argv)!=5 or not Path(sys.argv[4]).is_file():
    raise SystemExit('usage: validation_extra.py EXPORTS REFERENCES OUTPUT Skore30.dll')
folder=Path(sys.argv[1])
refdir=Path(sys.argv[2])
out=Path(sys.argv[3])
out.mkdir(exist_ok=True,parents=True)
def stamp(t):return pd.Timestamp('2026-'+t,tz='UTC')
cut=stamp('12-07 23:00')
start=stamp('12-21 23:00')
service=stamp('12-28 07:18')
end=stamp('12-28 07:32')
finish=stamp('12-30 02:00')
def read(name,day=20,**kw):
    return pd.read_csv(folder/f'{name}_{day}.12.2026.csv',**kw)
codes=read('Stations').set_index('Id').StationCode
def load(day):
    df=read('SensorsSample',day,usecols='StationId MeasuredAt CreatedAt Pm25 Pm1 BatteryVoltage Sps30Status HumidityPercent TypicalParticleSize'.split(),low_memory=False)
    df['StationCode']=df.StationId.map(codes)
    for k in ['MeasuredAt','CreatedAt']:
        df[k]=pd.to_datetime(df[k],utc=True,format='ISO8601')
    return df.sort_values(['StationCode','MeasuredAt']).reset_index(drop=True)
orig=load(20)
orig=orig[orig.MeasuredAt>=stamp('11-18 19:40')].reset_index(drop=True)
latest=load(30)
between=latest[latest.MeasuredAt.between(orig.MeasuredAt.max(),start,inclusive='neither')]
assert len(orig)==822192 and len(between)==32205
new=latest[latest.MeasuredAt.between(start,finish,inclusive='left')].reset_index(drop=True)
assert len(new)==210595
pred=new[new.MeasuredAt<service.floor('10min')].reset_index(drop=True)
raw=grid(orig,'Pm25')
y=raw.copy()
for sid,a,b in undervoltage_windows(orig):
    y.loc[a:b,codes[sid]]=np.nan
_,stats=d5_cusum(y)
t0=pd.Timestamp(next(iter(stats.values()))['konec_treninku_utc'],tz='UTC')
def hourly(pm,st):
    other=pm.drop(columns=st).mean(axis=1,skipna=False)
    return pd.DataFrame({'c':np.log1p(other),'r':np.log((pm[st]+1)/(other+1))}).resample('h').median()
train={st:hourly(y,st).loc[lambda q:q.index<t0] for st in y}
tr=pd.concat(train.values()).c
edges=np.linspace(tr.min(),tr.max(),9)
mid={st:g.dropna().groupby(pd.cut(g.dropna().c,edges,include_lowest=True),observed=True).median() for st,g in train.items()}
def zscore(pm,st):
    df=hourly(pm,st)
    return ((df.r-np.interp(df.c,mid[st].c,mid[st].r))/stats[st]['rozptyl_treninku_MAD']).loc[lambda q:q.index>=t0]
def alarms(z,h=10):
    up=down=0;events={}
    for t,v in z.items():
        if not np.isfinite(v):up=down=0;continue
        up=max(0,up+v-.5);down=min(0,down+v+.5)
        if max(up,-down)>h:
            events[t+pd.Timedelta('1h')]=1 if up>h else -1
            up=down=0
    return events
allpm=grid(new,'Pm25')
_,_,sc=d3_cross(raw)
res,expected=log_ratio(allpm)
cross=(res.abs()>6*pd.Series(sc))&((allpm.resample('min').median()-expected).abs()>5)
changes=[]
for st in allpm:
    for t in cross.index[cross[st]]:
        changes.append([st,'D3',t,t+pd.Timedelta('1min'),0])
    for t,direction in alarms(zscore(allpm,st)).items():
        changes.append([st,'D5',t-pd.Timedelta('1h'),t,direction])
# Evaluate D6 with the same ONNX model and the complete series.
if len(sys.argv)>4:
    feat=features(new,allpm,res)
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        ip=Path(tmp)/'i';op=Path(tmp)/'o'
        feat[FEATURES].to_csv(ip,index=False,header=False)
        subprocess.run(['dotnet',sys.argv[4],Path(__file__).parent/'model/hodnotici/model.onnx',ip,op],check=True)
        for t,row in feat[np.loadtxt(op)<0].iterrows():
            changes.append([row.stanice,'D6',t,t+pd.Timedelta('10min'),0])
pd.DataFrame(changes,columns=['station','method','from','until','direction']).sort_values('from').to_csv(out/'service.csv',index=False)
print('service',len(changes))
reference=pd.read_csv(refdir/'real.csv')
for k in ['od','do']:reference[k]=pd.to_datetime(reference[k],format='ISO8601',utc=True)
d5=[];runs=[];counts=[];alternative=[]
def other_test(pm,others):
    m=pm.resample('min').median()
    flags={}
    for st in pm:
        c=m.drop(columns=st).mean(axis=1,skipna=False) if others else m.median(axis=1,skipna=False)
        r=np.log((m[st]+1)/(c+1))
        b=r.rolling('6h',center=True,min_periods=30).median()
        flags[st]=((r-b).abs()>6*sc[st])&((m[st]-((c+1)*np.exp(b)-1)).abs()>5)
    return pd.DataFrame(flags)
for phase,ss,first,seeds in [('old',orig,cut,range(1,21)),('new',pred,start,range(21,41))]:
    pm=grid(ss,'Pm25')
    evalpm=y if phase=='old' else pm
    z={st:zscore(evalpm,st) for st in pm}
    bases={k:other_test(pm,k) for k in [False,True]}
    # Discard partial trailing 10 min for rate calculations.
    last=(pm.index.max()+pd.Timedelta('10s')).floor('10min')
    base=windows(pm.loc[first-pd.Timedelta('1h'):last].iloc[:int((last-first+pd.Timedelta('1h')).total_seconds()/10)] if phase=='old' else pm)
    for k,v in {**base,**{'D3_other' if i else 'D3':g for i,g in bases.items()}}.items():
        data=v[(v.index>=first)&(v.index<last)].fillna(False).astype(bool)
        counts.append([phase,k,int(data.sum().sum()),int((data&~data.shift(fill_value=False)).sum().sum()),(last-first).total_seconds()*3/86400])
    for seed in seeds:
        inj,labs=inject(ss,pm,reference if phase=='old' else pd.DataFrame(),first,seed)
        ipm=grid(inj,'Pm25')
        test={k:other_test(ipm,k) for k in bases}
        for lab in labs[labs.oblast=='senzor'].itertuples():
            st=lab.stanice
            lo=lab.od.floor('10min');hi=lab.do.floor('10min')
            sample=ipm.loc[lo-pd.Timedelta('60min'):hi+pd.Timedelta('590s')]
            flags=windows(sample)
            result={}
            for k,mask in flags.items():
                changed=mask.loc[lo:hi,st] & ~base[k].loc[lo:hi,st]
                result[k]=int(changed.any())
            runs.append(dict(phase=phase,seed=seed,kind=lab.typ,station=st,**result))
            if lab.typ not in ('posun','drift'):continue
            for k in bases:
                g=(test[k]&~bases[k]).loc[lab.od.floor('min'):lab.do.floor('min')]
                alternative.append([phase,seed,lab.typ,st,k,int(g[st].any()),int(g.drop(columns=st).any().sum())])
            mod=evalpm.copy()
            mod.loc[lab.od:lab.do,st]=ipm.loc[lab.od:lab.do,st]
            diff=zscore(mod,st)-z[st]
            sel=(diff.index>=lab.od.floor('h'))&(diff.index<=lab.do.floor('h'))
            for case,z1,sign in [('full',z[st]+diff,1),('weak',z[st]+sel*.25,1),('negative',z[st]-diff,-1)]:
                for h in [5,10]:
                    before=alarms(z[st],h)
                    after=alarms(z1,h)
                    inrange=lambda t:lab.od<t<=lab.do
                    new_t=[t for t in after.keys()-before.keys() if inrange(t)]
                    matching=[t for t in new_t if after[t]==sign]
                    separated=[t for t in matching if all(abs(t-u)>pd.Timedelta('1h') for u in before)]
                    d5.append([phase,seed,lab.typ,case,h,any(map(inrange,before)),bool(new_t),bool(matching),bool(separated)])
        print(phase,seed,flush=True)
        pd.DataFrame(d5,columns=['phase','seed','kind','case','h','baseline','new','direction','separated']).to_csv(out/'direction.csv',index=False)
        pd.DataFrame(runs).to_csv(out/'intervals.csv',index=False)
        pd.DataFrame(alternative,columns=['phase','seed','kind','station','others','hit','peers']).to_csv(out/'refs.csv',index=False)
        pd.DataFrame(counts,columns=['phase','method','periods','segments','days']).to_csv(out/'counts.csv',index=False)

