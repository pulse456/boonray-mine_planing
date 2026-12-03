import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

HERE=Path(__file__).resolve().parent
summary=json.loads((HERE/"summary.json").read_text(encoding="utf8"))
plt.rcParams.update({"font.family":"DejaVu Sans","font.size":9.5,
                     "axes.spines.top":False,"axes.spines.right":False,"axes.axisbelow":True})
names={"calendar":"Junction calendar","platoon":"Calendar and platoon"}
colors=["#526b8a","#ad724d","#208783"]


def save(fig,name):
    fig.savefig(HERE/(name+".png"),bbox_inches="tight",facecolor="white",dpi=230)
    fig.savefig(HERE/(name+".svg"),bbox_inches="tight",facecolor="white")
    plt.close(fig)


f,aa=plt.subplots(1,2,sharey=True,figsize=(9.1,3.15),layout="constrained")
all_values=[]
for ax,(arm,group) in zip(aa,summary["groups"].items()):
    x=np.arange(3)
    for dx,key,color,label in [(-.16,"coal_tons",colors[0],"Coal"),(.16,"spoil_tons",colors[1],"Spoil")]:
        v=[r[key] for r in group["vs_guard"]["paired"]]
        all_values.extend(v)
        ax.bar(x+dx,v,width=.30,color=color,label=label)
    ax.axhline(0,color="#555555",linewidth=.8)
    ax.set_xticks(x,["01","02","03"])
    ax.set(title=names[arm],xlabel="Paired seed suffix")
    ax.grid(axis="y",alpha=.25)
width=max(all_values+[0])-min(all_values+[0])
aa[0].set_ylim(min(all_values+[0])-.07*width,max(all_values+[0])+.30*width)
aa[0].set_ylabel("Throughput change from guarded archive (t)")
aa[0].legend(frameon=False,ncol=2,loc="upper center")
save(f,"production_pairs")

f,aa=plt.subplots(1,2,sharey=True,figsize=(9.1,3.0),layout="constrained")
limit=0.
for ax,(arm,group) in zip(aa,summary["groups"].items()):
    x=np.arange(3)
    for i,(version,label) in enumerate([("before_guard","Before guard"),("guard","Guarded"),("flow","Current")]):
        rows=sorted((r for r in summary["rows"] if r["arm"]==arm and r["version"]==version),key=lambda r:r["seed"])
        val=[r["corridor_wait"] for r in rows]
        limit=max(limit,*val)
        ax.bar(x+(i-1)*.25,val,width=.23,color=colors[i],label=label)
    ax.set_xticks(x,["01","02","03"])
    ax.set(title=names[arm],xlabel="Paired seed suffix")
    ax.grid(axis="y",alpha=.25)
aa[0].set_ylim(0,limit*1.28)
aa[0].set_ylabel("S00077@102 waiting (truck-min)")
aa[1].legend(frameon=False,ncol=2,loc="upper center",fontsize=8)
save(f,"corridor_pairs")
