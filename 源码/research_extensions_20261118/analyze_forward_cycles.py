"""Exploratory within-scenario comparisons; no mining-vehicle parameter transfer."""
from pathlib import Path
from collections import defaultdict
import csv,json,ast,re,hashlib,sys
import pandas as pd
import numpy as np

P=Path(__file__).resolve().parent;site='marrviken' if '--marrviken' in sys.argv else 'bjorsjo'
file=P/f'public_data/FORWARD_{site}_machine_signals.csv'
meta=json.loads((P/'sources/FORWARD_file_index.json').read_text(encoding='utf8'))
source=next(r for r in meta if r['name'].endswith(f'drivingCycleLogUMIT_8950022769_{site}.csv'))
assert file.exists() and hashlib.sha256(file.read_bytes()).hexdigest()==source['sha256']
command_col='InchPedalPosition' if site=='marrviken' else 'InchFactor'
cols=['PCTime','GNSSGroundSpeed','FuelConsumptionCurrent','FuelConsumptionCumulative',command_col,'Pitch','Latitude','Longitude','Gear']
d=pd.read_csv(file,sep=';',usecols=cols)
t=pd.to_datetime(d['PCTime'],utc=True,format='ISO8601',errors='coerce').dt.as_unit('ns')
scenarios=list(csv.DictReader((P/'public_data/FORWARD_Scenario_timecodes_table.csv').read_text(encoding='utf-8-sig').splitlines()))
name='Märrviken' if site=='marrviken' else 'Björsjö';scenarios=[r for r in scenarios if r['location']==name]
rows=[];profiles={};excluded=[]
for r in scenarios:
 if '-part_' in r['scenario'] or 'idle' in r['scenario']:
  excluded.append({'scenario':r['scenario'],'reason':'nested_subinterval_or_idle_not_independent_route'});continue
 start,duration=ast.literal_eval(r['timecode']);h,m,s=map(int,duration.split(':'));dur=3600*h+60*m+s
 begin=pd.Timestamp(start,tz='UTC')-pd.Timedelta(hours=2);end=begin+pd.Timedelta(seconds=dur)
 ix=(t>=begin)&(t<end);z=d.loc[ix].copy();tz=t.loc[ix]
 if len(z)<2:excluded.append({'scenario':r['scenario'],'reason':'no_time_coverage'});continue
 sec=(tz.astype('int64').to_numpy()-begin.value)/1e9;dt=np.diff(sec)
 speed=pd.to_numeric(z['GNSSGroundSpeed'],errors='coerce').to_numpy(float)
 fuel=pd.to_numeric(z['FuelConsumptionCurrent'],errors='coerce').to_numpy(float)
 counter=pd.to_numeric(z['FuelConsumptionCumulative'],errors='coerce').to_numpy(float)
 inch=pd.to_numeric(z[command_col],errors='coerce').to_numpy(float)
 pitch=pd.to_numeric(z['Pitch'],errors='coerce').to_numpy(float)/10
 good=(dt>0)&(dt<=2)&np.isfinite(speed[:-1])&np.isfinite(speed[1:])&np.isfinite(fuel[:-1])&np.isfinite(fuel[1:])
 good&=(speed[:-1]>=0)&(speed[:-1]<=42)&(speed[1:]>=0)&(speed[1:]<=42)&(fuel[:-1]>=0)&(fuel[:-1]<=150)&(fuel[1:]>=0)&(fuel[1:]<=150)
 distance=float(np.sum((speed[:-1]+speed[1:])/2*dt*good))/1000
 litres=float(np.sum((fuel[:-1]+fuel[1:])/2*dt*good))/3600
 valid_s=float(np.sum(dt*good));coverage=valid_s/dur
 # 10% missing time is a QC flag. All intervals remain in the output.
 valid=coverage>=.9 and distance>=.02
 moving=np.isfinite(speed)&(speed>.1)
 a=z.iloc[0];b=z.iloc[-1]
 cc=counter[np.isfinite(counter)]
 delta=float(cc[-1]-cc[0]) if len(cc)>1 else None
 target=re.search(r'inch_(\d+)',r['scenario']);target=float(target[1])*(2.5 if site=='marrviken' else 10) if target else None
 row={'scenario':r['scenario'],'site':site,'load':r['load'],'material':r['material'],'tracks':r['tracks'],'gear':r['gear'],
 'duration_s':dur,'covered_valid_s':valid_s,'coverage':coverage,'n':len(z),'distance_km':distance,'fuel_l':litres,
 'fuel_l_per_km':litres/distance if distance>0 else None,'mean_speed_kmh':distance/(valid_s/3600) if valid_s else None,
 'moving_speed_median_kmh':float(np.nanmedian(speed[moving])*3.6) if moving.any() else None,
 'stop_fraction':float(np.mean(speed<=.1)),'pitch_median_deg':float(np.nanmedian(pitch)),
 'observed_inch_median':float(np.nanmedian(inch[moving])) if moving.any() else None,'declared_inch':target,'command_sensor':command_col,
 'counter_delta_raw':delta,'l_per_counter_unit':litres/delta if delta and delta>0 else None,
 'start_lat':float(a.Latitude),'start_lon':float(a.Longitude),'end_lat':float(b.Latitude),'end_lon':float(b.Longitude),
 'quality_pass':valid,'time_alignment':'scenario local time minus 2 h to UTC; command consistency screened separately'}
 rows.append(row)
 stride=max(1,len(z)//800)
 profiles[r['scenario']]={'time_s':sec[::stride].tolist(),'speed_kmh':np.nan_to_num(speed[::stride]*3.6,nan=-1).tolist(),
  'speed_unit':'km/h','fuel_l_per_h':np.nan_to_num(fuel[::stride],nan=-1).tolist(),'pitch_deg':np.nan_to_num(pitch[::stride],nan=0).tolist()}
groups=defaultdict(dict)
for r in rows:
 if r['quality_pass']:groups[re.sub(r'_load_(empty|half|full)', '',r['scenario'])][r['load']]=r
comparisons=[]
def geographic_distance(lat1,lon1,lat2,lon2):return np.hypot((lon2-lon1)*np.cos(np.radians((lat1+lat2)/2)),lat2-lat1)*111320
for key,g in groups.items():
 if len(g)<2:continue
 ref=g.get('full')
 if ref is None:continue
 for load in ['empty','half']:
  if load not in g:continue
  r=g[load];start_d=geographic_distance(r['start_lat'],r['start_lon'],ref['start_lat'],ref['start_lon']);end_d=geographic_distance(r['end_lat'],r['end_lon'],ref['end_lat'],ref['end_lon'])
  comparisons.append({'scenario_key':key,'comparison':f'full_vs_{load}','same_command_and_surface':True,
   'distance_ratio':ref['distance_km']/r['distance_km'],'start_offset_m':float(start_d),'end_offset_m':float(end_d),
   'fuel_per_km_ratio':ref['fuel_l_per_km']/r['fuel_l_per_km'],'mean_speed_ratio':ref['mean_speed_kmh']/r['mean_speed_kmh'],
   'distance_and_endpoint_screen':bool(.8<=ref['distance_km']/r['distance_km']<=1.2 and start_d<=30 and end_d<=30)})
report={'site':site,'source_sha256':source['sha256'],'scenarios_total':len(scenarios),'non_nested_cycles':len(rows),
 'qc_pass_cycles':sum(r['quality_pass'] for r in rows),'excluded_nested_or_idle':excluded,'cycles':rows,
 'within_scenario_comparisons':comparisons,'units':'GNSS speed m/s; fuel current L/h; pitch deci-degree divided by 10',
 'cautions':['Same command is not same achieved speed.','Nested one-minute subintervals are not independent replicates.',
 'Categorical full/half loads are not verified tonnes.','No conversion from diesel fuel to DN145 electricity or wear cost.',
 'Route screening is exploratory, not randomized causal inference.']}
for name,value in [(f'forward_{site}_cycles.json',report),(f'forward_{site}_profiles.json',profiles)]:
 (P/name).write_text(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf8')
with (P/f'forward_{site}_cycles.csv').open('w',encoding='utf-8-sig',newline='') as f:
 w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
print(json.dumps({'site':site,'scenarios_total':len(scenarios),'non_nested_cycles':len(rows),'qc_pass':sum(r['quality_pass'] for r in rows),'comparisons':comparisons},ensure_ascii=False,indent=2))
