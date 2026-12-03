"""Explicit money surfaces for speed/payload wear and expected repair risk.

Scenario assumptions only. TKPH literature motivates checking load and speed,
but does not calibrate these exponents or a DN145 service life function.
"""
from pathlib import Path
import json,csv,math
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
P=Path(__file__).resolve().parent
C={'currency':'CNY','price_year':2026,'reference_total_mass_t':145,'reference_speed_kmh':20,'tyres_assumed':10,'price_per_tyre_cny':8000,'reference_life_h':4000,'other_wear_reference_cny_per_h':20,
 'mass_exponent':2,'supra_reference_speed_coefficient':1,'supra_reference_speed_exponent':2,'reference_failure_rate_per_moving_h':.0025,'hazard_mass_exponent':2,'hazard_speed_exponent':2,'direct_repair_cny':5000,'repair_duration_h':4,'occupied_vehicle_cny_per_h':180,'distance_basis_km':100,
 'status':'illustrative money and risk parameters, no enterprise ledger calibration',
 'important_distinction':'A wear rate proportional to speed per hour cancels into constant wear per km. The explicit supra-reference speed term tests a separate speed penalty.'}
def estimate(payload,speed,config=C):
 c=config;m=(58+payload)/c['reference_total_mass_t'];v=speed/c['reference_speed_kmh'];hours=c['distance_basis_km']/speed
 tyre_base=c['tyres_assumed']*c['price_per_tyre_cny']/(c['reference_life_h']*c['reference_speed_kmh']);mech_base=c['other_wear_reference_cny_per_h']/c['reference_speed_kmh'];damage=m**c['mass_exponent']*(1+c['supra_reference_speed_coefficient']*max(0,v-1)**c['supra_reference_speed_exponent'])
 wear=c['distance_basis_km']*(tyre_base+mech_base)*damage;hazard=c['reference_failure_rate_per_moving_h']*m**c['hazard_mass_exponent']*v**c['hazard_speed_exponent'];prob=-math.expm1(-hazard*hours);repair=prob*c['direct_repair_cny'];down=prob*c['repair_duration_h'];occupied=down*c['occupied_vehicle_cny_per_h']
 return {'payload_t':payload,'speed_kmh':speed,'total_mass_t':58+payload,'within_temporary_mass_ceiling':payload<=87,'distance_km':c['distance_basis_km'],'wear_cny_per_100km':wear,'failure_probability_per_100km':prob,'expected_direct_repair_cny_per_100km':repair,'expected_downtime_h_per_100km':down,'expected_occupied_downtime_cny_per_100km':occupied,'total_wear_risk_cny_per_100km':wear+repair+occupied,'total_wear_risk_cny_per_km':(wear+repair+occupied)/100,'not_included':'energy, regular vehicle occupancy, services, facility cost; no actual failure event simulation'}
rows=[estimate(q,v) for q in [0,43.5,60.9,73.95,87,91.35,95.7] for v in [10,15,20,25,30]]
with (P/'wear_speed_payload_money_table.csv').open('w',encoding='utf-8-sig',newline='') as f:
 w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
(P/'wear_speed_payload_money_parameters.json').write_text(json.dumps(C,ensure_ascii=False,indent=2),encoding='utf8')
plt.rcParams.update({'font.family':'DejaVu Sans','font.size':10,'axes.spines.top':False,'axes.spines.right':False,'svg.fonttype':'none','pdf.fonttype':42})
fig,axs=plt.subplots(1,2,figsize=(11,4.8),layout='constrained');qq=np.linspace(0,87,60);vv=np.linspace(10,30,60);x,y=np.meshgrid(qq,vv);z=np.array([[estimate(q,v)['total_wear_risk_cny_per_km'] for q in qq] for v in vv]);im=axs[0].pcolormesh(x,y,z,cmap='viridis',shading='auto');cs=axs[0].contour(x,y,z,colors='white',linewidths=.6,levels=6);axs[0].clabel(cs,fontsize=8,fmt='%.1f');fig.colorbar(im,ax=axs[0],label='Illustrative CNY/km');axs[0].set_xlabel('Payload (t)');axs[0].set_ylabel('Speed (km/h)');axs[0].set_title('(a) Wear plus expected repair exposure',loc='left')
for q,color in [(43.5,'#3b728a'),(73.95,'#bc814a'),(87,'#528670')]:axs[1].plot(vv,[estimate(q,v)['total_wear_risk_cny_per_km'] for v in vv],label=f'{q:g} t',color=color)
axs[1].set_title('(b) Speed sensitivity at fixed payload',loc='left');axs[1].set_xlabel('Speed (km/h)');axs[1].set_ylabel('Illustrative CNY/km');axs[1].legend(frameon=False);axs[1].grid(alpha=.2)
fig.suptitle('Conditional wear and repair cost by speed and payload',fontweight='bold',fontsize=14);fig.get_layout_engine().set(rect=(0,.12,1,.83));fig.text(.5,.025,'All hazard rates, exponents, tyre prices and repair prices are explicit scenario assumptions.\nNot a measured DN145 maintenance function. Weight and volume limits remain separate constraints.',ha='center',fontsize=9)
for ext in ['png','svg','pdf']:fig.savefig(P/f'wear_speed_payload_money_surface.{ext}',dpi=220)
print(json.dumps([r for r in rows if r['payload_t'] in [43.5,87] and r['speed_kmh'] in [20,30]],indent=2))
