from pathlib import Path
import json
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
P=Path(__file__).resolve().parent;d=pd.read_csv(P/'network_exploration_metrics.csv');s=json.loads((P/'network_exploration_summary.json').read_text(encoding='utf8'));assert s['completed']==30
plt.rcParams.update({'font.family':'DejaVu Sans','font.size':11,'axes.spines.top':False,'axes.spines.right':False,'svg.fonttype':'none','pdf.fonttype':42})
fig,axs=plt.subplots(2,2,figsize=(12,8.4),layout='constrained');cols={'ordinary':'#33748c','narrow':'#ba7744'}
for mode in ['ordinary','narrow']:
 a=d.loc[(d['mode']==mode)&(d.narrow_m==300)];g=a.groupby('fraction')
 for ax,key,scale in [(axs[0,0],'total_tons',1000),(axs[0,1],'conditional_cny_per_t',1),(axs[1,0],'coal_tons',1000),(axs[1,1],'spoil_tons',1000)]:
  means=g[key].mean()/scale;low=means-g[key].min()/scale;high=g[key].max()/scale-means;ax.errorbar(means.index*100,means,yerr=[low,high],marker='o',lw=1.5,capsize=4,color=cols[mode],label='Ordinary two-way' if mode=='ordinary' else 'Three 300 m narrow zones')
for ax,title,yl in zip(axs.flat,['(a) Total material','(b) Conditional unit cost','(c) Coal component','(d) Spoil component'],['Transported mass (kt)','Illustrative CNY/t','Coal mass (kt)','Spoil mass (kt)']):
 ax.set_title(title,loc='left');ax.set_xlabel('Fraction of material-specific effective payload (%)');ax.set_ylabel(yl);ax.set_xticks([50,70,85,100]);ax.grid(alpha=.18)
axs[0,0].legend(frameon=False,fontsize=9);fig.suptitle('Payload and traffic effects in the isolated mine research model',fontweight='bold',fontsize=15);fig.get_layout_engine().set(rect=(0,.085,1,.88));fig.text(.5,.025,'Means and min–max ranges across 3 exploration seeds. New fixed reference controller, not archived algorithms.\n100 trucks, 10 shovels, 5 swap stations × 5 turnover slots. Coal/spoil full payloads: 49.5 / 87 t.',ha='center',fontsize=9)
for ext in ['png','svg','pdf']:fig.savefig(P/f'network_payload_results.{ext}',dpi=220)
fig,axs=plt.subplots(2,2,figsize=(12,8.4),layout='constrained');cases=[('free',300,'No endogenous\ntraffic'),('ordinary',300,'Two-way\nroad resources'),('narrow',100,'Three narrow\n100 m zones'),('narrow',300,'Three narrow\n300 m zones')];labels=[x[2] for x in cases]
for ax,key,scale,title,yl in [(axs[0,0],'total_tons',1000,'(a) Total transport','Transported mass (kt)'),(axs[0,1],'traffic_wait_truck_min',1,'(b) Endogenous road delay','Truck-minutes'),(axs[1,0],'loading_wait_truck_min',1,'(c) Loading queue','Truck-minutes'),(axs[1,1],'min_swap_arrival_soc',1,'(d) Minimum station-arrival SOC','SOC (%)')]:
 vals=[d.loc[(d['mode']==mode)&(d.narrow_m==length)&(d.fraction==1),key]/scale for mode,length,_ in cases];means=np.array([v.mean() for v in vals]);lo=means-np.array([v.min() for v in vals]);hi=np.array([v.max() for v in vals])-means
 ax.bar(range(4),means,color=['#929ba1','#33748c','#4f8b77','#ba7744'],width=.65);ax.errorbar(range(4),means,yerr=[lo,hi],fmt='none',ecolor='#333',capsize=4);ax.set_xticks(range(4),labels,fontsize=9);ax.set_title(title,loc='left');ax.set_ylabel(yl);ax.grid(axis='y',alpha=.18)
 if key=='min_swap_arrival_soc':ax.axhline(19,color='#b14f4f',ls='--',lw=1,label='Configured arrival floor');ax.set_ylim(18,25);ax.legend(frameon=False,fontsize=8)
fig.suptitle('Network feedback at material-specific full payload',fontweight='bold',fontsize=15);fig.get_layout_engine().set(rect=(0,.085,1,.88));fig.text(.5,.025,'Means and min–max ranges across 3 exploration seeds. Noise applies in every case.\nLane rules, conflict zones, grades and prices are scenarios. This is not a strategy-ranking experiment.',ha='center',fontsize=9)
for ext in ['png','svg','pdf']:fig.savefig(P/f'network_traffic_results.{ext}',dpi=220)
print('network figures generated')
