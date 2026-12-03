from pathlib import Path
from copy import deepcopy
import subprocess
import sys
import unittest
import uuid
from core import read,write,Project,DEFAULT_PROJECTS
from mine_editor import make_source,build_model,publish


class DirectedTopology(unittest.TestCase):
    def test_directed_route_and_closed_cycle(self):
        folder=DEFAULT_PROJECTS/'工程验收'/('有向连接单元验收_'+uuid.uuid4().hex[:8])
        p=Project(folder/'project.json') if (folder/'project.json').exists() else Project.create(folder.parent,folder.name,'spoil')
        p.select_revision(0)
        mine=read(p.model_dir()/'mine.json');query=read(p.model_dir()/'query_joint_shrinkage_100.json')
        s=make_source(mine,'spoil');s['_base_revision']=0
        s['nodes']=[{'id':'A','xy':[0,0]},{'id':'B','xy':[30,0]},{'id':'C','xy':[30,40]}]
        s['roads']=[{'id':'AB','from':'A','to':'B','points_m':[[0,0],[30,0]],'direction':'ab'},
                    {'id':'BC','from':'B','to':'C','points_m':[[30,0],[30,40]],'direction':'ab'},
                    {'id':'CA','from':'C','to':'A','points_m':[[30,40],[0,0]],'direction':'ab'}]
        s['facilities']=[{'id':'P','label':'停车场','type':'parking','xy':[0,0],'access_road_id':'AB','access_fraction':0},
                         {'id':'S','label':'电铲','type':'overburden_shovel','xy':[30,0],'access_road_id':'AB','access_fraction':1,
                          'operating_profile':{'loading_min':5,'empty_factor':1,'loaded_factor':1}},
                         {'id':'D','label':'排土点','type':'spoil_dump','xy':[30,40],'access_road_id':'BC','access_fraction':1},
                         {'id':'Q','label':'换电站','type':'swap_station','xy':[0,0],'access_road_id':'CA','access_fraction':1}]
        model,q,report=build_model(s,mine,query);self.assertTrue(report['passed'],report)
        invalid=deepcopy(s);invalid['roads'][0]['direction']='closed';self.assertFalse(build_model(invalid,mine,query)[2]['passed'])
        invalid=deepcopy(s);invalid['roads'].append(deepcopy(invalid['roads'][0]));invalid['roads'][-1]['id']='DUP'
        self.assertTrue(any(e['code']=='DUPLICATE_ROAD' for e in build_model(invalid,mine,query)[2]['errors']))
        revision,_=publish(p,s,'有向三角网络工程验收')
        j=p.new_job('route',{'from_id':'S','to_id':'P','payload_state':'empty'});job=p.root/'jobs'/f'{j["id"]}.json'
        subprocess.run([sys.executable,str(Path(__file__).parent/'main.py'),'--worker',str(job)],check=True,stdout=subprocess.DEVNULL)
        row=read(job);self.assertEqual(row['state'],'succeeded',row);route=read(p.root/row['output'])
        self.assertAlmostEqual(route['distance_km'],.09,places=9)
        self.assertTrue(all(s.startswith(('BC:','CA:')) for s in route['segment_ids']))
        write(Path(__file__).parent/'verification/directed_latest.json',{'passed':True,'reverse_route_length_m':route['distance_km']*1000,
               'illegal_reverse_arc_not_used':True,'closed_cycle_blocked':True,'duplicate_geometry_blocked':True})


if __name__=='__main__':unittest.main()
