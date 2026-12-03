from pathlib import Path
import json
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

P=Path(__file__).resolve().parent
r=json.loads((P/"summary.json").read_text(encoding="utf8"))
plt.rcParams.update({"font.family":"DejaVu Sans","font.size":10,"axes.spines.top":False,"axes.spines.right":False})
f, axes=plt.subplots(1,2,figsize=(9.0,3.2),layout="constrained",sharey=True)
for ax,(arm,g),title in zip(axes,r["groups"].items(),("Junction calendar","Calendar and platoon")):
    labels=["01","02","03"]
    x=np.arange(len(labels))
    for dx,key,color,name in [(-.17,"coal_tons","#406a84","Coal"),(.17,"spoil_tons","#be783e","Spoil")]:
        y=[d[key] for d in g["paired_deltas"]]
        ax.bar(x+dx,y,.31,color=color,label=name)
    ax.axhline(0,color="#454545",linewidth=.8)
    ax.set_xticks(x,labels)
    ax.set(xlabel="Paired exploration seed suffix",ylabel="New minus archived throughput (t)",title=title)
    ax.set_ylim(-5550,1500)
    ax.grid(axis="y",alpha=.25)
    ax.set_axisbelow(True)
axes[0].legend(frameon=False,ncol=2,loc="upper center",bbox_to_anchor=(.5,1.0))
f.savefig(P/"paired_production.png",dpi=230,bbox_inches="tight",facecolor="white")
f.savefig(P/"paired_production.svg",bbox_inches="tight",facecolor="white")
