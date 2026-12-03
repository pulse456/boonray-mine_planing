from pathlib import Path
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
P=Path(__file__).resolve().parent
d=pd.read_csv(P/'road_speed_grade_modeled_energy_profiles.csv')
plt.rcParams.update({'font.family':'DejaVu Sans','font.size':10,'axes.spines.top':False,'axes.spines.right':False,'svg.fonttype':'none','pdf.fonttype':42})
fig,axs=plt.subplots(2,2,figsize=(12,8),layout='constrained');colors=['#387c8d','#be7c42','#7b729a']
for col,load in enumerate(['empty','loaded']):
 g=d.loc[d.payload_state==load].copy();order=g.groupby('profile_cluster').modeled_soc_pp_per_km.median().sort_values().index.tolist();mapping={k:i+1 for i,k in enumerate(order)};g['ordered_cluster']=g.profile_cluster.map(mapping)
 for label,part in g.groupby('ordered_cluster'):
  axs[0,col].scatter(part.grade_pct,part.speed_median_mps*3.6,c=colors[label-1],s=28,alpha=.75,label=f'P{label} (n={len(part)})')
 axs[0,col].set_title(f'({"a" if col==0 else "b"}) {load.title()}: speed and grade',loc='left');axs[0,col].set_xlabel('Supported grade estimate (%)');axs[0,col].set_ylabel('Observed median speed (km/h)');axs[0,col].legend(frameon=False,fontsize=9)
 groups=[g.loc[g.ordered_cluster==i,'modeled_soc_pp_per_km'] for i in range(1,len(order)+1)]
 bp=axs[1,col].boxplot(groups,patch_artist=True,tick_labels=[f'P{i}' for i in range(1,len(order)+1)],showfliers=True,widths=.5)
 for patch,c in zip(bp['boxes'],colors):patch.set_facecolor(c);patch.set_alpha(.65)
 axs[1,col].set_title(f'({"c" if col==0 else "d"}) {load.title()}: associated modeled demand',loc='left');axs[1,col].set_ylabel('Modeled SOC demand (pp/km)');axs[1,col].set_xlabel('Profile group, ordered by modeled demand')
for ax in axs.flat:ax.grid(axis='y',alpha=.18)
fig.suptitle('Joint speed–grade–modeled-energy profiles',fontweight='bold',fontsize=16);fig.get_layout_engine().set(rect=(0,.07,1,.88));fig.text(.5,.02,'Payloads are grouped separately. Grade-supported blocks only. Observed speed + frozen grade / SOC estimates.\nProfile groups describe model-associated conditions and do not validate measured slice-level energy.',ha='center',fontsize=9)
for ext in ['png','svg','pdf']:fig.savefig(P/f'joint_road_profiles.{ext}',dpi=220)
