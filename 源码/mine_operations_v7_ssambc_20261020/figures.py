"""Paired gain intervals from the completed stage; no cherry-picked runs."""
from pathlib import Path
import json
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
W=Path(__file__).resolve().parent

def main():
    a=json.loads((W/'results/analysis.json').read_text(encoding='utf8'))
    plt.rcParams.update({'font.sans-serif':['Microsoft YaHei','SimHei','DejaVu Sans'],
                         'font.size':10,'axes.unicode_minus':False})
    configs=list(a['groups']);fig,ax=plt.subplots(figsize=(7.1,4.7))
    panels=[('ss_d3qn_a','d3qn_retrained','A − 同预算重训D3QN','#28689a',-.20),
            ('ss_d3qn_b','ss_d3qn_a','B − A','#b47b25',0.),
            ('ss_d3qn_b','d3qn_retrained','B − 同预算重训D3QN','#138779',.20)]
    for left,right,label,color,offset in panels:
        rows=[next((x for x in a['paired_comparisons'] if x['configuration']==c and x['left']==left and x['right']==right),None) for c in configs]
        ys=[];means=[];low=[];high=[]
        for i,x in enumerate(rows):
            if x is None:continue
            s=x['relative_gain_pct'];ys.append(i+offset);means.append(s['mean']);low.append(s['mean']-s['ci95'][0]);high.append(s['ci95'][1]-s['mean'])
        if ys:ax.errorbar(means,ys,xerr=np.array([low,high]),fmt='o',color=color,label=label,capsize=3,ms=4,lw=1.2)
    ax.axvline(0,color='#666666',lw=.9,ls='--')
    ax.set_yticks(range(len(configs)),configs);ax.invert_yaxis()
    ax.set_xlabel('配对综合运量变化 / %')
    ax.set_ylabel('配置 车 / 铲 / 站 / 每站名额')
    ax.spines[['top','right']].set_visible(False)
    ax.legend(loc='lower center',bbox_to_anchor=(.5,1.01),ncol=1,frameon=False,fontsize=9)
    fig.tight_layout()
    dest=W/'results/figures';dest.mkdir(parents=True,exist_ok=True)
    fig.savefig(dest/'paired_gains.png',dpi=200,bbox_inches='tight');plt.close(fig)
    print(str(dest/'paired_gains.png'))

if __name__=='__main__':main()
