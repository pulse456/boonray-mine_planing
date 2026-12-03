"""Algebraically identical V25 score with public-state memoization only."""
from pathlib import Path
import importlib.util,sys

FILE=Path('D:/boonray_codex_worktrees/5931/boonray/mine_operations_v25_case_refine_20261023/tuned_dispatch.py')
spec=importlib.util.spec_from_file_location('v25_tuned_base',FILE)
old=importlib.util.module_from_spec(spec);sys.modules[spec.name]=old;spec.loader.exec_module(old)

class CachedPreviewB(old.PreviewB):
    def public_prices(self,now):
        token=(now,len(self.base.reservations),len(self.base.public_commitments),len(self.base.pending_swap_arrivals))
        if getattr(self,'_price_token',None)==token:return self._price_cache
        covers={sid:self.base.forecast_finish(sid,now) for sid in self.shovel_by_id}
        pressure={}
        for material,dumps in self.base.dump_servers.items():
            for dump in dumps:
                rid=dump.resource_id
                occupied=sum(max(0,min(now+30,b)-max(now,a))
                    for task in self.base.public_commitments.values() for resource,a,b in task['resources'] if resource==rid)
                pressure[rid]=self.base.unload_time(material)*min(1,occupied/30)
        swaps={}
        for sid,station in self.station_by_id.items():
            ready,_=self.base.public_station_state(station)
            swaps[sid]=self.base.swap_service_time*sum(x>now for x in ready)/max(1,len(ready))
        self._price_token=token;self._price_cache=(covers,pressure,swaps)
        return self._price_cache

    def chain_value(self,chain,now):
        if not chain:return -1e6
        end=min(self.base.shift_min,now+120.)
        productive=[v for v in chain if v['tons'] and v['finish']<=end+1e-9]
        terminal=sum(.25*max(0,min(1,(end-now)/max(1e-9,v['finish']-now)))
                     for v in chain if v['tons'] and v['finish']>end+1e-9)
        coal=sum(self.shovel_by_id[v['action'][1]].material=='coal' for v in productive)
        early=sum(max(0,end-v['finish'])/max(1,end-now) for v in productive)/max(1,len(productive))
        money=sum(v['energy']*8 for v in chain)+20*sum(v['kind']=='swap' for v in chain)
        overlap=sum(self.overlap_integral(rid,a,b) for v in chain for rid,a,b in v.get('service_intervals',[]))
        cost=.1*sum(v.get('empty_min',0) for v in chain)+.05*sum(v['queue'] for v in chain)+money/10+.15*overlap
        if self.config.alpha or self.config.beta:
            covers,pressures,swaps=self.public_prices(now)
            for v in chain:
                if v['kind']=='transport':
                    sid=v['action'][1];shovel=self.shovel_by_id[sid]
                    avoidable=shovel.loading_min if covers[sid]<=v['arrival'] else 0.
                    cost+=-self.config.alpha*avoidable+self.config.beta*pressures[v['action'][2]]
                elif v['kind']=='swap':cost+=self.config.beta*swaps[v['action'][1]]
        bounded=80.*cost/(80.+abs(cost))
        value=10000.*(len(productive)+terminal)+self.coal_weight()*coal+self.tune['early_credit']*early-bounded
        # Optional arithmetic equality probe used only in the short engineering check.
        if self.tune.get('verify_equivalent_score',False):
            expected=old.PreviewB.chain_value(self,chain,now)
            assert value==expected,(value,expected)
        return value

def policy(parameters):
    old.ACTIVE=dict(parameters)
    return old.ShortB if parameters['preview_cycles']==0 else CachedPreviewB
