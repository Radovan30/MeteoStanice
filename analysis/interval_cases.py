"""Build local (unpublished) input for comparing the C# interval checks to Python."""
import sys
from pathlib import Path
import pandas as pd
import numpy as np
from detekce.semisynteza import inject
from detekce.data import grid
from detekce.d3_mezi_stanicemi import d3_cross

folder,refdir,out=map(Path,sys.argv[1:4])
codes=pd.read_csv(folder/'Stations_20.12.2026.csv').set_index('Id').StationCode
reference=pd.read_csv(refdir/'real.csv')
for k in ['od','do']:reference[k]=pd.to_datetime(reference[k],format='ISO8601',utc=True)
rows=[]
with (out/'comparison.bin').open('wb') as stream:
    for phase,day,first,last,seeds in [('old',20,'2026-12-07 23:00Z','2026-12-20 18:00Z',range(1,21)),('new',30,'2026-12-21 23:00Z','2026-12-28 07:10Z',range(21,41))]:
        ss=pd.read_csv(folder/f'SensorsSample_{day}.12.2026.csv',usecols='StationId MeasuredAt CreatedAt Pm25 Pm1 BatteryVoltage Sps30Status HumidityPercent TypicalParticleSize PowerSource'.split(),low_memory=False)
        ss['StationCode']=ss.StationId.map(codes)
        for k in ['MeasuredAt','CreatedAt']:
            ss[k]=pd.to_datetime(ss[k],utc=True,format='ISO8601')
        ss=ss[ss.MeasuredAt.between('2026-11-18 19:40Z' if day==20 else first,last,inclusive='left')].sort_values(['StationCode','MeasuredAt']).reset_index(drop=True)
        pm=grid(ss,'Pm25')
        if day==20:
            print(ss.groupby(['StationCode','PowerSource']).BatteryVoltage.agg(['min','median','max']))
            print(d3_cross(pm)[2])
            print([(n,int((pm.resample('10min').mean().diff().abs()>=n).sum().sum())) for n in (10,20,30,150)])
        for seed in seeds:
            inj,labs=inject(ss,pm,reference if phase=='old' else pd.DataFrame(),pd.Timestamp(first),seed)
            ipm=grid(inj,'Pm25')
            for lab in labs[labs.oblast=='senzor'].itertuples():
                lo=lab.od.floor('10min');hi=lab.do.floor('10min')+pd.Timedelta('10min')
                ix=pd.date_range(lo-pd.Timedelta('1h'),hi,freq='10s',inclusive='left')
                j=list(pm.columns).index(lab.stanice)
                stream.write(np.asarray([j,len(ix)],dtype='<i4').tobytes())
                for a in (pm,ipm):
                    stream.write(a.reindex(ix).to_numpy(dtype='<f8').tobytes())
                rows.append([phase,seed,lab.typ,lab.stanice,lab.od,lab.do])
            print(seed,flush=True)
pd.DataFrame(rows,columns=['phase','seed','kind','station','start','end']).to_csv(out/'cases.csv',index=False)

