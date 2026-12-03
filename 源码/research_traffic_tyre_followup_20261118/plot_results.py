from pathlib import Path
import json
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

HERE = Path(__file__).resolve().parent
S = json.loads((HERE/"summary.json").read_text(encoding="utf8"))
COLORS = ["#436981","#248a8d","#bd793e","#8176a3"]
plt.rcParams.update({"font.family":"DejaVu Sans", "font.size":9.5, "axes.spines.top":False,
                     "axes.spines.right":False,"axes.axisbelow":True})


def save(fig, name):
    fig.savefig(HERE/(name+".png"),dpi=240,bbox_inches="tight",facecolor="white")
    fig.savefig(HERE/(name+".svg"),bbox_inches="tight",facecolor="white")
    plt.close(fig)


tyre = S["old_tyre_ordinary"]
fractions = sorted(tyre,key=float)
x = np.arange(len(fractions))
fig, axs = plt.subplots(1,2,figsize=(9.4,3.2),layout="constrained")
f = [tyre[q]["front_wear_cny"]/1000 for q in fractions]
r = [tyre[q]["rear_wear_cny"]/1000 for q in fractions]
axs[0].bar(x,f,color=COLORS[0],width=.58,label="Front group")
axs[0].bar(x,r,bottom=f,color=COLORS[2],width=.58,label="Rear group")
axs[0].set(ylabel="Conditional tyre wear (thousand CNY/shift)",title="(a) Axle-group wear")
axs[0].set_ylim(0,12)
axs[0].legend(frameon=False,loc="upper center",ncol=2)
c = [tyre[q]["conditional_cny_per_t"] for q in fractions]
a = [tyre[q]["conditional_cost_min"] for q in fractions]
b = [tyre[q]["conditional_cost_max"] for q in fractions]
axs[1].fill_between(x,a,b,color=COLORS[1],alpha=.21,label="Scenario range")
axs[1].plot(x,c,marker="o",color=COLORS[1],label="Central setting")
axs[1].set(ylabel="Conditional operating cost (CNY/t)",title="(b) Unit cost and sensitivity")
axs[1].legend(frameon=False)
for ax in axs:
    ax.set_xticks(x,[f"{float(q):.0%}" for q in fractions])
    ax.set_xlabel("Fraction of effective payload ceiling")
    ax.grid(axis="y",alpha=.25)
save(fig,"tyre_by_axle")

groups = list(S["groups"].values())
labels = ["Reference","Calendar","+ Platoon","+ Refuges"]
fig, axs = plt.subplots(1,2,figsize=(9.4,3.35),layout="constrained")
x = np.arange(len(groups))
coal = np.array([g["coal_tons"]/1000 for g in groups])
spoil = np.array([g["spoil_tons"]/1000 for g in groups])
axs[0].bar(x,coal,color=COLORS[0],width=.58,label="Coal")
axs[0].bar(x,spoil,bottom=coal,color=COLORS[2],width=.58,label="Spoil")
axs[0].set(ylabel="Transportation (kt/shift)",title="(a) Material throughput")
axs[0].set_ylim(0,156)
axs[0].legend(frameon=False,loc="upper center",ncol=2)
offset = np.zeros(len(groups))
for key,label,color in [
    ("junction_wait_min","Junction queue",COLORS[0]),("narrow_wait_min","Narrow approaches",COLORS[2]),
    ("bay_wait_min","Refuge approaches",COLORS[3]),("origin_hold_min","Origin hold",COLORS[1]),
]:
    y = np.array([g[key] for g in groups])
    axs[1].bar(x,y,bottom=offset,width=.58,label=label,color=color)
    offset += y
other = np.array([g["road_total_min"] for g in groups])-offset
axs[1].bar(x,other,bottom=offset,width=.58,label="Other & clearance",color="#a0acb2")
axs[1].set(ylabel="Traffic time above free run (truck-min)",title="(b) Delay by waiting location")
axs[1].set_ylim(0,5530)
axs[1].legend(frameon=False,fontsize=8,loc="upper left",ncol=2)
for ax in axs:
    ax.set_xticks(x,labels)
    ax.grid(axis="y",alpha=.25)
save(fig,"paired_traffic_results")
