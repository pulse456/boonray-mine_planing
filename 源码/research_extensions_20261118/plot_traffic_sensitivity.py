from pathlib import Path
import json
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
P=Path(__file__).resolve().parent
d=json.loads((P/'traffic_single_corridor_sensitivity.json').read_text(encoding='utf8'))['rows']
roads=list(dict.fromkeys(r['road_id'] for r in d));cases=list(dict.fromkeys(r['scenario'] for r in d));labels=['Two lanes\n3 s headway','Two lanes\n6 s headway','Narrow\n100 m','Narrow\n300 m']
plt.rcParams.update({'font.family':'DejaVu Sans','font.size':10,'axes.spines.top':False,'axes.spines.right':False,'svg.fonttype':'none','pdf.fonttype':42})
fig,axs=plt.subplots(1,2,figsize=(12,5),layout='constrained');cols=['#2e6d83','#bf7941','#598c76']
for road,c in zip(roads,cols):
 rr=[next(r for r in d if r['road_id']==road and r['scenario']==case) for case in cases]
 axs[0].plot(range(4),[r['mean_extra_wait_min'] for r in rr],'-o',label=road,color=c)
 axs[1].plot(range(4),[r['p95_extra_wait_min'] for r in rr],'-o',label=road,color=c)
for ax,yl,t in zip(axs,['Mean added delay (min/traversal)','95th-percentile added delay (min)'],['(a) Mean delay response','(b) Upper-tail delay response']):
 ax.set_xticks(range(4),labels);ax.set_ylabel(yl);ax.set_title(t,loc='left');ax.grid(axis='y',alpha=.2);ax.legend(frameon=False,fontsize=9)
fig.suptitle('Fixed-demand corridor sensitivity: topology assumptions matter',fontweight='bold',fontsize=14)
fig.get_layout_engine().set(rect=(0,.1,1,.86));fig.text(.5,.025,'One archived mixed-operation run supplies reconstructed arrival demands. No dispatch or production feedback.\nNarrow sections and headways are scenarios, not surveyed roads. This is not a throughput or strategy comparison.',ha='center',fontsize=9)
for ext in ['png','svg','pdf']:fig.savefig(P/f'traffic_single_corridor_sensitivity.{ext}',dpi=220)
