from pathlib import Path
import json
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

W=Path(__file__).resolve().parent


def main():
    a=json.loads((W/'results/analysis.json').read_text(encoding='utf-8'))
    tests=[x for x in a['comparisons'] if x['right']=='immediate_mcf']
    plt.rcParams.update({'font.family':'Microsoft YaHei','axes.unicode_minus':False,'font.size':11})
    fig,axes=plt.subplots(1,2,figsize=(8.0,4.3),sharey=True)
    labels=[('混合 ' if x['case']=='mixed' else '剥离 ')+x['config'].split('/')[0]+'车' for x in tests]
    for ax,key,title in zip(axes,['tonnage_relative_pct','unit_cost_relative_pct'],['B相对立即MCF的运输量变化','B相对立即MCF的示例单位费用变化']):
        for i,x in enumerate(tests):
            s=x[key];m=s['mean'];lo,hi=s['ci95']
            ax.errorbar(m,i,xerr=[[m-lo],[hi-m]],fmt='o',capsize=3,color='#1F6378')
        ax.axvline(0,color='#666666',linestyle='--',linewidth=.9)
        ax.set_title(title,fontsize=11);ax.set_xlabel('种子内相对变化及95%区间 / %')
        ax.spines[['top','right']].set_visible(False)
        ax.grid(axis='x',alpha=.18)
    axes[0].set_yticks(range(len(labels)),labels);axes[0].invert_yaxis()
    fig.tight_layout()
    out=W/'results/figures';out.mkdir(exist_ok=True,parents=True)
    fig.savefig(out/'paired_effects.png',dpi=210,bbox_inches='tight');plt.close(fig)


if __name__=='__main__':main()
