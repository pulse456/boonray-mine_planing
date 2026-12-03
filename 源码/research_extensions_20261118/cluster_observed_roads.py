"""Exploratory road-block clusters; modeled SOC is never called measured truth."""
from pathlib import Path
import json,gzip,math,warnings
from collections import defaultdict
import numpy as np
import pandas as pd
from scipy.cluster.vq import kmeans2
from scipy.spatial.distance import cdist
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.collections import LineCollection
P=Path(__file__).resolve().parent;R=P.parent
d=pd.read_csv(P/'observed_road_intervals.csv.gz')
mov=d.loc[(d.speed_mps>=.5)&(d.gps_speed_mps>=.5)&(d.ambiguous_parallel==0)&(d.near_task_endpoint==0)].copy()
ratio=mov.speed_mps/mov.gps_speed_mps
qc={'all_intervals':len(d),'filtered_intervals':len(mov),'telemetry_gps_ratio_median':float(ratio.median()),'ratio_q05_q95':ratio.quantile([.05,.95]).tolist(),'ratio_near_one_fraction':float(ratio.between(.5,1.5).mean()),'excluded_ambiguous_fraction':float(d.ambiguous_parallel.mean())}
keys=['block_id','direction','payload_state']
def aggregate(dd):
 g=dd.groupby(keys,sort=True)
 z=g.agg(n=('task_id','size'),tasks=('task_id','nunique'),vehicles=('vehicle','nunique'),dates=('date','nunique'),speed_median_mps=('speed_mps','median'),gps_speed_median_mps=('gps_speed_mps','median'),turn_median_deg=('turn_deg','median'))
 z['speed_iqr_mps']=g.speed_mps.quantile(.75)-g.speed_mps.quantile(.25)
 return z.reset_index()
g=aggregate(mov)
g=g.loc[(g.tasks>=20)&(g.vehicles>=3)&(g.dates>=5)&(g.n>=40)].reset_index(drop=True)
S=json.loads((R/'operations_rebuild_20261014/data/slices_30.json').read_text(encoding='utf8'))['segments'];geom={};blocksegs=defaultdict(list)
for s in S:
 seq=int(s['segment_id'].rsplit('_S',1)[1]);block=str(s['lane_uid'])+f'_B{seq//5:04d}';blocksegs[block].append(s)
for block,rows in blocksegs.items():
 xy=np.array([[(s['x1']+s['x2'])/2,(s['y1']+s['y2'])/2] for s in rows]);geom[block]=(float(xy[:,0].mean()),float(xy[:,1].mean()))
q=json.loads((R/'operations_rebuild_20261014/results/query_table_30.json').read_text(encoding='utf8'))['rows']
query={(r['segment_id'],r['direction'],r['payload_state']):r for r in q if r['truck_type']=='dn145'}
grades=[];energy=[];coverage=[];longitude=[];latitude=[]
for row in g.itertuples():
 ss=blocksegs[row.block_id];length=sum(s['distance_m'] for s in ss);qq=[(query[(s['segment_id'],row.direction,row.payload_state)],s['distance_m']) for s in ss]
 good=[(r,w) for r,w in qq if r.get('grade_pct') is not None];w=sum(w for r,w in good)
 grades.append(sum(float(r['grade_pct'])*v for r,v in good)/w if w else np.nan);coverage.append(w/length)
 energy.append(sum(r['soc_drop_pct_per_km']*w for r,w in qq)/length);lon,lat=geom[row.block_id];longitude.append(lon);latitude.append(lat)
g['grade_pct']=grades;g['grade_support_fraction']=coverage;g['modeled_soc_pp_per_km']=energy;g['longitude']=longitude;g['latitude']=latitude
features=['speed_median_mps','speed_iqr_mps','turn_median_deg']
def robust(z):
 med=np.median(z,axis=0);scale=np.quantile(z,.75,axis=0)-np.quantile(z,.25,axis=0);scale=np.maximum(scale,1e-6);return (z-med)/scale,med,scale
def fit(z,k,seed=0):
 best=None
 for i in range(12):
  with warnings.catch_warnings():
   warnings.simplefilter('ignore');c,l=kmeans2(z,k,iter=100,minit='++',seed=seed+i)
  loss=float(np.sum((z-c[l])**2))
  if len(np.unique(l))==k and (best is None or loss<best[0]):best=(loss,c,l)
 if best is None:raise ValueError('no nonempty clustering')
 return best[1],best[2]
def sil(z,l):
 ix=np.random.default_rng(18).choice(len(z),min(700,len(z)),replace=False);zz=z[ix];ll=l[ix];dist=cdist(zz,zz);scores=[]
 for i,label in enumerate(ll):
  own=np.where(ll==label)[0];a=dist[i,own].sum()/max(len(own)-1,1);bs=[dist[i,ll==other].mean() for other in np.unique(ll) if other!=label];b=min(bs);scores.append((b-a)/max(a,b) if len(own)>1 else 0)
 return float(np.mean(scores))
def ari(a,b):
 labs1,aa=np.unique(a,return_inverse=True);labs2,bb=np.unique(b,return_inverse=True);tab=np.zeros((len(labs1),len(labs2)),int);np.add.at(tab,(aa,bb),1)
 comb=lambda x:np.sum(x*(x-1)/2);n=len(a);u=comb(tab);x=comb(tab.sum(axis=0));y=comb(tab.sum(axis=1));e=x*y/(n*(n-1)/2);den=(x+y)/2-e
 return float((u-e)/den) if den else 1.
z,med,scale=robust(g[features].to_numpy());choices=[];fits={}
for k in range(2,min(7,len(g)//10)):
 c,l=fit(z,k);score=sil(z,l);sizes=np.bincount(l,minlength=k);choices.append({'k':k,'silhouette':score,'min_fraction':float(sizes.min()/len(l))});fits[k]=(c,l)
eligible=[r for r in choices if r['min_fraction']>=.05];chosen=max(eligible or choices,key=lambda r:r['silhouette'])['k'];c,l=fits[chosen]
# Stable display numbering by median observed speed, not quality ranking.
order=np.argsort(c[:,0]);remap={int(old):i for i,old in enumerate(order)};l=np.array([remap[int(a)] for a in l]);c=c[order];g['cluster']=l+1
stability=[]
for i in range(10):
 _,ll=fit(z,chosen,seed=100+i*20);stability.append(ari(l,ll))
dates=sorted(mov.date.unique());half_dates=dates[::2];h=aggregate(mov.loc[mov.date.isin(half_dates)]);h=h.loc[(h.tasks>=10)&(h.n>=20)];joined=g.merge(h,on=keys,suffixes=('','_half'))
half_ari=None
if len(joined)>=chosen*10:
 zh=(joined[[f+'_half' for f in features]].to_numpy()-med)/scale;_,lh=fit(zh,chosen,seed=500);half_ari=ari(joined.cluster.to_numpy(),lh)
g.to_csv(P/'observed_road_clusters.csv',encoding='utf-8-sig',index=False)
report={'status':'exploratory_observed_kinematic_clustering','qc':qc,'retained_block_direction_load_rows':len(g),'unique_spatial_blocks':int(g.block_id.nunique()),'features':features,'model_energy_in_clustering':False,'selected_k':chosen,'selection':choices,'initialization_ari_range':[min(stability),max(stability)],'alternating_date_stability':{'common_rows':len(joined),'ari':half_ari},'profile':g.groupby('cluster')[features+['grade_pct','modeled_soc_pp_per_km','tasks']].median().to_dict(orient='index'),
 'limitations':['Clustering is exploratory and uses the historical month, not an independent energy-prediction test.','Directions and payload states are distinct condition rows; spatial blocks are not independent vehicle replicates.','SOC profiles are frozen model associations, not measured slice-level truth.','Grade is associated only where frozen training-profile support exists; unknown grade is not zero.','Nearest-line ambiguity and endpoint neighbourhoods excluded.','Only moving intervals, so no complete road stopping or facility wait estimate.']}
(P/'observed_road_clustering_report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
plt.rcParams.update({'font.family':'DejaVu Sans','font.size':10,'axes.spines.top':False,'axes.spines.right':False,'svg.fonttype':'none','pdf.fonttype':42})
fig,axs=plt.subplots(2,2,figsize=(13,9),layout='constrained');palette=['#287a8c','#c47a39','#7b6f9e','#648657','#b65f69','#677789']
ax=axs[0,0]
lat0=g.latitude.mean();lon0=g.longitude.mean()
for s in S:ax.plot([(s['x1']-lon0)*111.32*math.cos(math.radians(lat0)),(s['x2']-lon0)*111.32*math.cos(math.radians(lat0))],[(s['y1']-lat0)*111.32,(s['y2']-lat0)*111.32],color='#ddd',lw=.5,zorder=0)
for k in range(chosen):
 a=g.loc[(g.cluster==k+1)&(g.payload_state=='loaded')&(g.direction=='ab')];ax.scatter((a.longitude-lon0)*111.32*math.cos(math.radians(lat0)),(a.latitude-lat0)*111.32,s=15,c=palette[k],label=f'C{k+1}')
ax.set_aspect('equal');ax.set_xlabel('Easting relative to centre (km)');ax.set_ylabel('Northing relative to centre (km)');ax.set_title('(a) Observed block clusters: loaded, AB',loc='left');ax.legend(frameon=False,ncol=chosen,fontsize=8)
ax=axs[0,1];_,_,vt=np.linalg.svd(z-z.mean(axis=0),full_matrices=False);pc=(z-z.mean(axis=0))@vt[:2].T
for k in range(chosen):ax.scatter(pc[l==k,0],pc[l==k,1],s=13,color=palette[k],alpha=.65,label=f'C{k+1}')
ax.set_xlabel('PC1');ax.set_ylabel('PC2');ax.set_title('(b) Kinematic feature projection',loc='left');ax.grid(alpha=.15)
ax=axs[1,0];im=ax.imshow(c,aspect='auto',cmap='RdBu_r',vmin=-2,vmax=2);ax.set_xticks(range(3),['Median speed','Speed IQR','Median turn']);ax.set_yticks(range(chosen),[f'C{i+1}' for i in range(chosen)]);ax.set_title('(c) Robust-scaled kinematic centroids',loc='left');fig.colorbar(im,ax=ax,label='IQR-scaled value',shrink=.8)
ax=axs[1,1]
for k in range(chosen):
 a=g.loc[(g.cluster==k+1)&(g.grade_support_fraction>=.8)];ax.scatter(a.grade_pct,a.modeled_soc_pp_per_km,s=16,c=palette[k],alpha=.65,label=f'C{k+1}')
ax.set_xlabel('Supported frozen grade estimate (%)');ax.set_ylabel('Modeled SOC demand (pp/km)');ax.set_title('(d) Associated energy profile, not slice truth',loc='left');ax.grid(alpha=.2)
fig.suptitle('Historic road operating-condition clusters',fontweight='bold',fontsize=16)
fig.get_layout_engine().set(rect=(0,.045,1,.94));fig.text(.5,.012,'Five consecutive 30 m slices per spatial block. Ambiguous matches and task endpoints removed.\nEnergy is shown only as a frozen-model association and was not used to select clusters.',ha='center',fontsize=9)
for ext in ['png','svg','pdf']:fig.savefig(P/f'observed_road_clusters.{ext}',dpi=220)
print(json.dumps({k:v for k,v in report.items() if k not in ['profile','limitations']},ensure_ascii=False,indent=2))
