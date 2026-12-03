"""Publication-style public-data diagnostics; no mining calibration claims."""
from pathlib import Path
from collections import defaultdict
import json,re
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
P=Path(__file__).resolve().parent
plt.rcParams.update({'font.family':'DejaVu Sans','font.size':10,'axes.spines.top':False,'axes.spines.right':False,'pdf.fonttype':42,'svg.fonttype':'none'})
colors={'empty':'#2c6485','half':'#e1a744','full':'#bd6047'}
reports={s:json.loads((P/f'forward_{s}_cycles.json').read_text(encoding='utf8')) for s in ['bjorsjo','marrviken']}
summary={}
for site,d in reports.items():
 group=defaultdict(list)
 for c in d['within_scenario_comparisons']:
  if c['distance_and_endpoint_screen']:group[c['comparison']].append(c)
 summary[site]={}
 for key,rr in group.items():
  summary[site][key]={'n_scenario_pairs':len(rr),'fuel_per_km_ratio_median':float(np.median([r['fuel_per_km_ratio'] for r in rr])),
   'fuel_per_km_ratio_range':[min(r['fuel_per_km_ratio'] for r in rr),max(r['fuel_per_km_ratio'] for r in rr)],
   'mean_speed_ratio_median':float(np.median([r['mean_speed_ratio'] for r in rr])),
   'warning':'Descriptive matched named scenarios, not independent vehicle replicates. Full/half exact masses unverified.'}
(P/'forward_payload_findings.json').write_text(json.dumps(summary,indent=2),encoding='utf8')
fig=plt.figure(figsize=(12,8.6),layout='constrained');gs=fig.add_gridspec(3,2)
profiles=json.loads((P/'forward_marrviken_profiles.json').read_text(encoding='utf8'))
for j,(field,ylabel) in enumerate([('speed_kmh','Speed (km/h)'),('fuel_l_per_h','Fuel flow (L/h)'),('pitch_deg','Chassis pitch (deg)')]):
 ax=fig.add_subplot(gs[j,0])
 for load in ['empty','half','full']:
  k=f'MRV_terrain_tracks_on_load_{load}_inch_030-flat'
  z=profiles[k];t=np.array(z['time_s']);ax.plot(t/t[-1],z[field],label=load.title(),lw=1.15,color=colors[load],alpha=.85)
 ax.set_ylabel(ylabel);ax.grid(axis='y',alpha=.2)
 if j==0:ax.set_title('(a) Matched terrain scenarios, command 030',loc='left',fontweight='bold');ax.legend(frameon=False,ncol=3)
 if j==2:ax.set_xlabel('Normalized traversal progress in time')
 else:ax.set_xticklabels([])
ax=fig.add_subplot(gs[:2,1]);ax.set_title('(b) Full/half fuel intensity by scenario',loc='left',fontweight='bold')
rr=[r for r in reports['marrviken']['within_scenario_comparisons'] if r['comparison']=='full_vs_half' and r['distance_and_endpoint_screen']]
rr.sort(key=lambda r:r['fuel_per_km_ratio'])
for i,r in enumerate(rr):
 label=r['scenario_key'].replace('MRV_','').replace('tracks_on_','').replace('inch_','cmd ').replace('_',' ')
 ax.plot([1,r['fuel_per_km_ratio']],[i,i],color='#ccc',lw=1)
 ax.scatter(r['fuel_per_km_ratio'],i,color='#297b7c',s=28)
ax.axvline(1,color='#777',ls='--',lw=1);ax.set_yticks(range(len(rr)),[r['scenario_key'].replace('MRV_','').replace('tracks_on_','').replace('inch_','cmd ').replace('_',' ') for r in rr],fontsize=7)
ax.set_xlabel('Full / half fuel per km');ax.grid(axis='x',alpha=.2)
ax=fig.add_subplot(gs[2,1]);ax.set_title('(c) Energy use and payload are different measures',loc='left',fontweight='bold')
ratios=np.array([r['fuel_per_km_ratio'] for r in rr]);x=np.arange(len(ratios))
ax.scatter(x,ratios,label='Fuel/km: full / half',color='#bd6047',s=22)
ax.scatter(x,ratios/2,label='Fuel/(relative load km): full / half*',color='#2c6485',s=22,marker='s')
ax.axhline(1,color='#777',lw=1,ls='--');ax.set_xlabel('Matched scenario index');ax.set_ylabel('Ratio');ax.legend(fontsize=7,frameon=False);ax.grid(axis='y',alpha=.2)
fig.suptitle('FORWARD public-data payload diagnostics',fontweight='bold',fontsize=16)
fig.get_layout_engine().set(rect=(0,.07,1,.86))
fig.suptitle('FORWARD public-data payload diagnostics',fontweight='bold',fontsize=16,y=.985)
fig.text(.5,.025,'*Illustrative normalization assumes full payload = 2 × half payload. Actual payload masses are unverified.\nForestry diesel forwarder data. No DN145 electricity, tyre-life or monetary-cost calibration is claimed.',ha='center',fontsize=8,color='#444')
for ext in ['png','svg','pdf']:fig.savefig(P/f'forward_payload_diagnostics.{ext}',dpi=220)
print(json.dumps(summary,indent=2))
