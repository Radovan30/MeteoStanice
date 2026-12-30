"""Reproducible 10 s PM2.5 tests, with optional clean control and fault labels."""
import argparse
from pathlib import Path
import numpy as np
import pandas as pd

CODES = ['HampelOutlier','SampleFlatline','ExcessiveNoise','CrossStationDeviation']

def load(path):
    frame = pd.read_csv(path, dtype={'station':str,'status':str})
    if not {'station','time','pm25'}.issubset(frame.columns):
        raise ValueError('Expected columns time,station,pm25')
    frame['time'] = pd.to_datetime(frame.time, utc=True, format='ISO8601')
    if frame.empty or frame.station.isna().any() or frame.time.isna().any():
        raise ValueError('Missing station or timestamp')
    if not frame.time.eq(frame.time.dt.floor('10s')).all():
        raise ValueError('Expected a 10 s grid')
    frame['pm25'] = pd.to_numeric(frame.pm25)
    if 'status' in frame:
        frame.loc[~frame.status.fillna('').str.upper().isin(['OK','NONE','']), 'pm25'] = np.nan
    x = frame.pivot(index='time', columns='station', values='pm25').sort_index().asfreq('10s')
    return x.where(np.isfinite(x) & (x >= 0))

def trailing_mad(x, length, minimum):
    """Chunked median deviation from each window's own median."""
    def calc(col):
        prior=np.r_[np.full(length,np.nan),col.to_numpy(dtype=float)]
        windows=np.lib.stride_tricks.sliding_window_view(prior,length)[:-1]
        scales=np.full(len(col),np.nan)
        for start in range(0,len(col),4096):
            w=windows[start:start+4096]
            use=np.isfinite(w).sum(axis=1)>=minimum
            if use.any():
                v=w[use]
                scales[start:start+len(w)][use]=np.nanmedian(np.abs(v-np.nanmedian(v,axis=1)[:,None]),axis=1)
        return pd.Series(scales,index=col.index)
    return x.apply(calc) if isinstance(x,pd.DataFrame) else calc(x)

def detect(x, others=False):
    """Indexed by interval start UTC. Available only after the interval closes."""
    result = {}
    prev = x.shift().rolling(31, min_periods=16)
    med = prev.median()
    # Scaled MAD of the preceding samples; the candidate is not in this window.
    scale = np.maximum(1.4826 * trailing_mad(x,31,16), np.maximum(.5, .05 * med))
    result[CODES[0]] = (x - med).abs() > 6.05 * scale
    last = x.rolling(30)
    result[CODES[1]] = last.min().eq(last.max())
    level = x.resample('10min').median()
    dif = x.groupby(x.index.floor('10min')).diff().abs().resample('10min')
    noise = (dif.median() > np.maximum(3.,.20 * level)).astype("boolean").where(dif.count()>=45)
    result[CODES[2]] = noise
    cross = pd.DataFrame(pd.NA,index=level.index,columns=x.columns,dtype='boolean')
    if len(x.columns) == 3:
        mins = x.resample('min')
        y = mins.median().where(mins.count() >= 4)
        center = y.median(axis=1, skipna=False)
        for st in x.columns:
            c = y.drop(columns=st).mean(axis=1,skipna=False) if others else center
            r = np.log((y[st]+1)/(c+1))
            history = r.shift().rolling(60,min_periods=30)
            typical = history.median()
            scale = (1.4826 * trailing_mad(r,60,30)).clip(lower=.03)
            flag = ((r-typical).abs()>6*scale) & ((y[st]-((c+1)*np.exp(typical)-1)).abs()>5)
            cross[st] = flag.astype("boolean").where(r.notna() & typical.notna()).resample("10min").max()
    result[CODES[3]] = cross
    for code,valid in [(CODES[0],x.notna() & med.notna()),(CODES[1],last.count().eq(30))]:
        result[code]=result[code].astype("boolean").where(valid).resample('10min').max()
    return result

def windows(x):
    return detect(x)

def generate(folder):
    folder.mkdir(exist_ok=True,parents=True)
    t = pd.date_range('2026-01-01',periods=1080,freq='10s',tz='UTC')
    rng = np.random.default_rng(42)
    a = pd.DataFrame(20+np.sin(np.arange(len(t))[:,None]/40)+rng.normal(0,.15,(len(t),3)),
                     index=t, columns=['001','002','003'])
    def save(name, y):
        y.rename_axis('time').reset_index().melt('time',var_name='station',value_name='pm25').to_csv(folder/(name+'.csv'), index=False,float_format='%.4f')
    save('clean',a)
    b=a.copy()
    labels=[]
    for typ,st,i,delta in [
        ('spike','001',367,[80]),('freeze','002',465,np.repeat(18.,36)),
        ('noise','003',540,np.tile([6.,-6.],30)),('shift','002',660,np.repeat(12.,60)),
        ('ramp','001',780,np.linspace(0,12,180)),('weak','003',990,np.repeat(.05,30))]:
        ix=t[i:i+len(delta)]
        b.loc[ix,st]=delta if typ=='freeze' else b.loc[ix,st]+delta
        goal=dict(spike=CODES[0],freeze=CODES[1],noise=CODES[2],shift=CODES[3],ramp=CODES[3],weak='none')
        labels.append([typ,st,ix[0],ix[-1]+pd.Timedelta(seconds=10),goal[typ]])
        isolated=a.copy()
        isolated.loc[ix,st]=b.loc[ix,st]
        (folder/'single').mkdir(exist_ok=True)
        save('single/'+typ,isolated)
        pd.DataFrame(labels[-1:],columns=['type','station','start','end','expected']).to_csv(
            folder/'single'/(typ+'_labels.csv'),index=False)
    save('faults',b)
    pd.DataFrame(labels,columns=['type','station','start','end','expected']).to_csv(folder/'labels.csv',index=False)

def report(x, control=None, labels=None):
    if x.index[0]!=x.index[0].floor('10min') or x.index[-1].second!=50 or x.index[-1].minute%10!=9:
        raise ValueError('Use complete 10 min windows, including boundary timestamps')
    hits=windows(x)
    if control is not None:
        if not (control.index.equals(x.index) and control.columns.equals(x.columns)):
            raise ValueError('Control must have the same station codes and time grid')
        base=windows(control)
        hits={k:(v & ~base[k]).where(v.notna() & base[k].notna()) for k,v in hits.items()}
    idx=pd.MultiIndex.from_product([hits[CODES[0]].index,x.columns],names=['time','station'])
    tab=pd.DataFrame({k:pd.array(v.to_numpy().ravel(),dtype='boolean') for k,v in hits.items()},index=idx)
    if labels is not None:
        covered=pd.Series(False,index=tab.index)
        for row in pd.read_csv(labels,dtype={'station':str}).itertuples():
            start,end=pd.to_datetime([row.start,row.end],utc=True,format='ISO8601')
            if start!=start.floor('10s') or end!=end.floor('10s'):
                raise ValueError('Expected labels on a 10 s grid')
            if not (x.index.min()<=start<end<=x.index.max()+pd.Timedelta('10s')) or row.station not in x:
                raise ValueError('Label outside observation')
            sub=tab.xs(row.station,level='station')
            selected=sub[(sub.index<end)&(sub.index+pd.Timedelta('10min')>start)]
            covered.loc[(covered.index.get_level_values('station')==row.station) & covered.index.get_level_values('time').isin(selected.index)]=True
            goal=getattr(row,'expected',None)
            observed=selected.any()
            state=''
            if goal=='none':
                state='unexpected' if observed.any() else ('unknown' if selected.isna().any().any() else 'pass')
            elif pd.notna(goal):
                state='pass' if observed[goal] else ('unknown' if selected[goal].isna().any() else 'miss')
            print(row.type,row.station,','.join(observed.index[observed]) or '—',state)
        print('Flagged station intervals outside labels:',int(tab[~covered].any(axis=1).sum()))
    tab["valid_samples"]=x.resample("10min").count().to_numpy().ravel()
    tab["end_utc"]=tab.index.get_level_values("time")+pd.Timedelta("10min")
    return tab

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('csv',nargs='?',type=Path)
    p.add_argument('--generate',type=Path)
    p.add_argument('--control',type=Path)
    p.add_argument('--labels',type=Path)
    p.add_argument('--out',type=Path)
    args=p.parse_args()
    if args.out and args.out.resolve() in [p.resolve() for p in (args.csv,args.labels,args.control) if p]:
        p.error('Output must differ from inputs')
    if args.generate:
        if args.csv or args.out or args.labels or args.control:
            p.error('Run --generate separately from detection')
        if args.generate.exists() and any(args.generate.iterdir()):
            p.error('Choose an empty directory for --generate')
        generate(args.generate)
    if args.csv:
        if len((samples:=load(args.csv)).columns)!=3:
            print('CrossStationDeviation skipped: requires exactly three co-located stations.')
        data=report(samples,load(args.control) if args.control else None,args.labels)
        print('New flags vs control' if args.control else 'Flagged station intervals')
        print(data[CODES].sum())
        if args.out:
            data.to_csv(args.out,na_rep="NA")
    elif not args.generate:
        p.error('Provide CSV or --generate')

