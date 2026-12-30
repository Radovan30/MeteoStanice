"""Paired block bootstrap, jump threshold sensitivity and unfiltered operational alarm rates."""
from pathlib import Path
import numpy as np
import pandas as pd
import sys
from prepare_db_export import undervoltage_windows
from detekce.data import grid
from interval_quality import windows

folder=Path(sys.argv[1])
out=Path(sys.argv[2])
out.mkdir(exist_ok=True,parents=True)
codes=pd.read_csv(folder/'Stations_20.12.2026.csv').set_index('Id').StationCode
def read(day, first, last):
    df=pd.read_csv(folder/f'SensorsSample_{day}.12.2026.csv', usecols=['StationId','MeasuredAt','Pm25','BatteryVoltage','Sps30Status'],low_memory=False)
    df['StationCode']=df.StationId.map(codes)
    df['MeasuredAt']=pd.to_datetime(df.MeasuredAt,format='ISO8601',utc=True)
    return df[df.MeasuredAt.between(first,last,inclusive='left')].sort_values(['StationCode','MeasuredAt']).reset_index(drop=True)

s=read(20,'2026-11-18 19:40Z','2026-12-20 18:00Z')
assert len(s)==822192
pm=grid(s,'Pm25')
a=pm.resample('10min').mean().diff().abs()
jumps=pd.DataFrame({limit:(a>=limit).sum() for limit in [10,15,20,30,50,100,150]})
print(jumps)
jumps.to_csv(out/'jumps.csv')
masked=pm.copy()
for sid,start,end in undervoltage_windows(s):
    masked.loc[start:end,codes[sid]]=np.nan
m=masked.resample('10min')
m=m.mean().where(m.count()>=45).dropna()
assert len(m)==4463
d=m.iloc[:,1]-m.iloc[:,[0,2]].mean(axis=1)
rows=[]
for hours in [1,6,12,24,48]:
    rng=np.random.default_rng(42)
    blocks=d.groupby(d.index.floor(f'{hours}h')).agg(['sum','size']).to_numpy()
    sample=blocks[rng.integers(0,len(blocks),size=(2000,len(blocks)))].sum(axis=1)
    lo,hi=np.quantile(sample[:,0]/sample[:,1],[.025,.975])
    rows.append([hours,len(blocks),d.mean(),lo,hi])
print(rows)
pd.DataFrame(rows,columns=['hours','blocks','mean','q025','q975']).to_csv(out/'blocks.csv',index=False)
pred=read(30,'2026-12-21 23:00Z','2026-12-28 07:10Z')
rows=[]
for phase,frame,first in [('old',pm,pd.Timestamp('2026-12-07 23:00Z')),('new',grid(pred,'Pm25'),pd.Timestamp('2026-12-21 23:00Z'))]:
    last=(frame.index.max()+pd.Timedelta('10s')).floor('10min')
    hits=windows(frame.loc[first-pd.Timedelta('1h'):last-pd.Timedelta('10s')])
    union=None
    for name,v in hits.items():
        data=v.loc[first:].fillna(False).astype(bool)
        union=data if union is None else union | data
    days=(last-first).total_seconds()*3/86400
    segments=int((union&~union.shift(fill_value=False)).sum().sum())
    rows.append([phase,int(union.sum().sum()),segments,days,segments/days])
print(rows)
pd.DataFrame(rows,columns=['phase','periods','segments','station_days','rate']).to_csv(out/'union.csv',index=False)
