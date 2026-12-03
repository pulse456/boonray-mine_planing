from pathlib import Path
from datetime import datetime,timedelta
import ast,csv,re,json,sys
import pandas as pd
import numpy as np
P=Path(__file__).resolve().parent
site='marrviken' if '--marrviken' in sys.argv else 'bjorsjo'
command='InchPedalPosition' if site=='marrviken' else 'InchFactor'
cols=['PCTime','GNSSTime','GNSSGroundSpeed','FuelConsumptionCurrent','FuelConsumptionCumulative',command,'Gear','Pitch','Latitude','Longitude']
file=P/f'public_data/FORWARD_{site}_machine_signals.csv'
d=pd.read_csv(file,sep=';',usecols=cols)
ts=pd.to_datetime(d['PCTime'],utc=True,format='ISO8601',errors='coerce')
report={'rows':len(d),'time_range':[str(ts.min()),str(ts.max())],'columns':{}}
for key in ['GNSSGroundSpeed','FuelConsumptionCurrent','FuelConsumptionCumulative',command,'Pitch']:
 a=pd.to_numeric(d[key],errors='coerce').to_numpy(dtype=float);good=np.isfinite(a)
 report['columns'][key]={'nonmissing':int(good.sum()),'quantiles':np.quantile(a[good],[0,.01,.5,.99,1]).tolist()}
scenarios=list(csv.DictReader((P/'public_data/FORWARD_Scenario_timecodes_table.csv').read_text(encoding='utf-8-sig').splitlines()))
scenarios=[r for r in scenarios if r['location']==('Märrviken' if site=='marrviken' else 'Björsjö')]
reports=[]
for offset in [0,-2]:
 rows=[]
 for r in scenarios:
  start,duration=ast.literal_eval(r['timecode']);h,m,s=map(int,duration.split(':'));dur=3600*h+60*m+s
  begin=pd.Timestamp(start,tz='UTC')+pd.Timedelta(hours=offset);end=begin+pd.Timedelta(seconds=dur)
  z=d.loc[(ts>=begin)&(ts<end)];n=len(z);target=re.search(r'inch_(\d+)',r['scenario'])
  speed=pd.to_numeric(z['GNSSGroundSpeed'],errors='coerce');factor=pd.to_numeric(z[command],errors='coerce')
  moving=speed>.1
  target=float(target[1])*(2.5 if site=='marrviken' else 10) if target else None
  med=float(factor.loc[moving].median()) if moving.any() else None
  rows.append({'scenario':r['scenario'],'load':r['load'],'material':r['material'],'gear':r['gear'],'tracks':r['tracks'],
   'duration_s':dur,'n':n,'moving_n':int(moving.sum()),'declared_inch_factor':target,'observed_inch_factor_median':med,
   'factor_abs_difference':abs(med-target) if med is not None and target is not None else None})
 valid=[x['factor_abs_difference'] for x in rows if x['factor_abs_difference'] is not None]
 reports.append({'scenario_timestamp_offset_hours':offset,'median_command_difference':float(np.median(valid)),
    'n_comparable':len(valid),'scenario_diagnostics':rows})
report['time_alignment_candidates']=reports
report['status']='unit_and_timestamp_check_only_not_payload_effect_estimate'
(P/f'forward_signal_qc_{site}.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
print(json.dumps({'rows':report['rows'],'time_range':report['time_range'],'columns':report['columns'],
 'offset_comparison':[{k:v for k,v in r.items() if k!='scenario_diagnostics'} for r in reports]},ensure_ascii=False,indent=2))
