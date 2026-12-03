"""Spatial parameter atlas inspired by journal map/profile layouts.

All expanded-road elevations and transferred demands retain their scenario /
estimate status. No actual terrain surface or per-slice measured energy implied.
"""
from pathlib import Path
from collections import defaultdict
import json,math
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.collections import LineCollection
from mpl_toolkits.mplot3d.art3d import Line3DCollection
P=Path(__file__).resolve().parent;R=P.parent
m=json.loads((R/'mine_map_v2_20261019/model/mine.json').read_text(encoding='utf8'));q=json.loads((R/'mine_map_v2_20261019/model/query_joint_shrinkage_100.json').read_text(encoding='utf8'))['rows'];qq={(r['segment_id'],r['direction']):r for r in q if r['truck_type']=='dn145' and r['payload_state']=='loaded'}
segs=m['segments'];zmax=max(s['z_start_m'] for s in segs)
lines=[];lines3=[];va=[];vb=[];grade=[]
for s in segs:
 a,b=s['points_m'][0],s['points_m'][-1];lines.append([[a[0]/1000,a[1]/1000],[b[0]/1000,b[1]/1000]])
 lines3.append([[a[0]/1000,a[1]/1000,s['z_start_m']],[b[0]/1000,b[1]/1000,s['z_end_m']]])
 va.append(qq[(s['segment_id'],'ab')]['soc_drop_pct_per_km']);vb.append(qq[(s['segment_id'],'ba')]['soc_drop_pct_per_km']);grade.append(s['grade_ab_pct'])
va=np.array(va);vb=np.array(vb);grade=np.array(grade)
plt.rcParams.update({'font.family':'DejaVu Sans','font.size':10,'axes.spines.top':False,'axes.spines.right':False,'svg.fonttype':'none','pdf.fonttype':42})
fig=plt.figure(figsize=(13,10),layout='constrained');gs=fig.add_gridspec(2,2);norm=plt.Normalize(0,max(va.max(),vb.max()))
ax=fig.add_subplot(gs[0,0],projection='3d');lc=Line3DCollection(lines3,cmap='viridis',norm=norm,linewidths=1.3);lc.set_array(va);ax.add_collection3d(lc)
arr=np.array(lines3);ax.set_xlim(arr[:,:,0].min(),arr[:,:,0].max());ax.set_ylim(arr[:,:,1].min(),arr[:,:,1].max());ax.set_zlim(0,zmax);ax.view_init(elev=30,azim=-60);ax.set_xlabel('Easting (km)');ax.set_ylabel('Northing (km)');ax.set_zlabel('Scenario elevation (m)');ax.set_title('(a) Scenario geometry and AB demand',loc='left');fig.colorbar(lc,ax=ax,shrink=.65,pad=.08,label='Transferred SOC demand (pp/km)')
ax=fig.add_subplot(gs[0,1]);delta=va-vb;lim=max(abs(delta.min()),abs(delta.max()));lc=LineCollection(lines,cmap='RdBu_r',norm=plt.Normalize(-lim,lim),linewidths=1.6);lc.set_array(delta);ax.add_collection(lc);ax.autoscale();ax.set_aspect('equal');ax.set_xlabel('Easting (km)');ax.set_ylabel('Northing (km)');ax.set_title('(b) Directional difference: AB minus BA',loc='left');fig.colorbar(lc,ax=ax,shrink=.8,label='SOC demand difference (pp/km)')
ax=fig.add_subplot(gs[1,0]);ax.scatter(grade,va,s=5,color='#297c89',alpha=.25,label='AB loaded estimates');ax.set_xlabel('Scenario AB grade (%)');ax.set_ylabel('Transferred SOC demand (pp/km)');ax.set_title('(c) Grade and assigned demand',loc='left');ax.grid(alpha=.2)
ax=fig.add_subplot(gs[1,1]);rid='S00077@102';ss=sorted([s for s in segs if s['road_id']==rid],key=lambda s:s['fraction_start']);dist=np.cumsum([0]+[s['distance_m'] for s in ss])/1000;ratesa=np.array([qq[(s['segment_id'],'ab')]['soc_drop_pct_per_km'] for s in ss]);ratesb=np.array([qq[(s['segment_id'],'ba')]['soc_drop_pct_per_km'] for s in ss]);width=np.diff(dist)
ax.step(dist[:-1],ratesa,where='post',label='AB demand',color='#2e6e8b');ax.step(dist[:-1],ratesb,where='post',label='BA demand at same location',color='#bf7845');ax.set_xlabel('AB distance coordinate on S00077@102 (km)');ax.set_ylabel('SOC demand (pp/km)');ax.set_title('(d) Direction-aware corridor profile',loc='left');ax.grid(alpha=.2);ax.legend(frameon=False,fontsize=8)
other=ax.twinx();other.plot(dist,[ss[0]['z_start_m']]+[s['z_end_m'] for s in ss],color='#718179',lw=1,ls='--');other.set_ylabel('Scenario elevation (m)',color='#718179')
fig.suptitle('Expanded-mine spatial energy parameter atlas',fontweight='bold',fontsize=16);fig.get_layout_engine().set(rect=(0,.065,1,.89));fig.text(.5,.018,'DN145 loaded query. Extended-road demand is transferred; elevations are scenario values, not a surveyed terrain model.\nAB/BA refer to each road\'s stored orientation. No measured slice-level electricity accuracy is asserted.',ha='center',fontsize=9)
for ext in ['png','svg','pdf']:fig.savefig(P/f'spatial_energy_atlas.{ext}',dpi=220)
audit={'segments':len(segs),'type':'transferred parameter visualization, not measured energy clustering','corridor':rid,'corridor_selection':'first high-exposure archived corridor with |scenario grade|>=3% and length>=200m; descriptive example, not a selected performance result','AB_cumulative_soc_pp':float(ratesa@width),'BA_cumulative_soc_pp':float(ratesb@width),'elevation_source':'constrained_simulated_not_surveyed','references':['Nobahar et al. 2026 DOI 10.1177/25726668261449728: spatial route coloring','Baranauskas et al. 2025 DOI 10.1109/ACCESS.2025.3586728: aligned route profiles']}
(P/'spatial_energy_atlas_audit.json').write_text(json.dumps(audit,indent=2),encoding='utf8');print(json.dumps(audit,indent=2))
