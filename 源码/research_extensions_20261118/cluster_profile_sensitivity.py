"""Feature-choice checks and separate modeled energy/grade profile grouping."""
from pathlib import Path
import json,warnings
import numpy as np
import pandas as pd
from scipy.cluster.vq import kmeans2
from scipy.spatial.distance import cdist
P=Path(__file__).resolve().parent;d=pd.read_csv(P/'observed_road_clusters.csv')
def fit(z,k,seed=18):
 best=None
 for i in range(12):
  with warnings.catch_warnings():
   warnings.simplefilter('ignore');c,l=kmeans2(z,k,iter=100,minit='++',seed=seed+i)
  loss=np.sum((z-c[l])**2)
  if len(np.unique(l))==k and (best is None or loss<best[0]):best=(loss,c,l)
 return best[1:]
def analyze(frame,cols):
 z=frame[cols].to_numpy();med=np.median(z,axis=0);scale=np.maximum(np.quantile(z,.75,axis=0)-np.quantile(z,.25,axis=0),1e-6);z=(z-med)/scale
 choices=[];models={};dist=cdist(z,z)
 for k in range(2,min(7,len(z)//10)):
  c,l=fit(z,k);scores=[]
  for i,label in enumerate(l):
   own=np.where(l==label)[0];a=dist[i,own].sum()/max(len(own)-1,1);b=min(dist[i,l==other].mean() for other in np.unique(l) if other!=label);scores.append((b-a)/max(a,b) if len(own)>1 else 0)
  choices.append({'k':k,'silhouette':float(np.mean(scores)),'min_fraction':float(np.bincount(l,minlength=k).min()/len(z))});models[k]=(c,l)
 eligible=[x for x in choices if x['min_fraction']>=.05];chosen=max(eligible or choices,key=lambda x:x['silhouette']);c,l=models[chosen['k']]
 return {'n':len(frame),'features':cols,'chosen':chosen,'choices':choices},l
d['log_turn']=np.log1p(d.turn_median_deg);d['log_speed_iqr']=np.log1p(d.speed_iqr_mps)
reports={};reports['log_kinematic_sensitivity'],ll=analyze(d,['speed_median_mps','log_speed_iqr','log_turn']);d['log_kinematic_cluster']=ll+1
output=[]
for load in ['empty','loaded']:
 g=d.loc[(d.payload_state==load)&(d.grade_support_fraction>=.8)].copy()
 if len(g)<30:reports[load]={'status':'insufficient_supported_profile_rows','n':len(g)};continue
 reports[load],l=analyze(g,['speed_median_mps','grade_pct','modeled_soc_pp_per_km']);g['profile_cluster']=l+1;output.append(g)
reports['interpretation']=['Raw angular-change features can yield a turn-heavy two-cluster split; log-transformed sensitivity is reported separately.','Energy-profile clusters use modeled SOC demand, not observed slice energy, and are fitted separately by payload.','Unknown-grade blocks are excluded from joint speed-grade-energy profiles; they are not treated as flat.','No cluster count is fixed for graphical attractiveness.']
reports['observed_vs_profile_labels']='Different questions and feature spaces; silhouette values across representations do not certify physical truth.'
(P/'road_profile_sensitivity_report.json').write_text(json.dumps(reports,ensure_ascii=False,indent=2),encoding='utf8')
d.to_csv(P/'road_clustering_feature_sensitivity.csv',encoding='utf-8-sig',index=False)
if output:pd.concat(output).to_csv(P/'road_speed_grade_modeled_energy_profiles.csv',encoding='utf-8-sig',index=False)
print(json.dumps({k:v for k,v in reports.items() if k in ['empty','loaded','log_kinematic_sensitivity']},ensure_ascii=False,indent=2))
