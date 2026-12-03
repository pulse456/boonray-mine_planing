"""Resource-diverse, material-diverse short-horizon production chains."""
from revision9_dispatch import ProductionContinuityMCF as R9,SPEC as R9_SPEC
from fair_dispatch import clone
SPEC=dict(R9_SPEC,version='production-continuity-v4-r10',
    future_candidate_coverage='one feasible representative for every shovel plus material energy alternatives',
    future_beam_width=4,future_beam_diversity='coal production, spoil production, necessary swap, best remaining')
class ProductionContinuityMCF(R9):
    def ranked_transports(self,decoder,loc,soc,at,state,limit=None):
        actions=super().ranked_transports(decoder,loc,soc,at,state,None)
        if limit is None:return actions
        rows=[]
        for a in actions:
            t,e=decoder.s.route(loc,a[1],'empty');lt,le=decoder.s.route(a[1],a[2],'loaded')
            load=max(at+t,state[0][a[1]])+decoder.s.load_minutes[a[1]]
            finish=max(load+lt,state[0][a[2]])+decoder.s.unload_minutes[a[2]]
            rows.append((finish,e+le,a))
        keep=[]
        def add(a):
            if a not in keep:keep.append(a)
        for sid in sorted({a[1] for a in actions}):
            add(min((r for r in rows if r[2][1]==sid),key=lambda r:(r[0],r[1],r[2]))[2])
        for material in ['coal','spoil']:
            values=[r for r in rows if self.shovel_by_id[r[2][1]].material==material]
            if values:add(min(values,key=lambda r:(r[1],r[0],r[2]))[2])
        return keep

    def extend(self,decoder,chain,state,home):
        now=decoder.s.now;beam=[(chain,clone(state))];best=(chain,clone(state))
        for step in range(4-len(chain)):
            candidates=[]
            for existing,st in beam:
                if sum(v['tons']>0 for v in existing)>=2 or existing[-1]['finish']>=min(self.base.shift_min,now+120):continue
                for v,newstate in self.expansions(decoder,existing[-1],st,home):
                    if existing[-1]['kind']=='swap' and v['kind']=='swap':continue
                    item=(existing+[v],newstate);candidates.append(item)
                    if self.chain_value(item[0],now)>self.chain_value(best[0],now)+1e-9:best=item
            if not candidates:break
            candidates.sort(key=lambda x:(-self.chain_value(x[0],now),x[0][-1]['finish'],repr(x[0][-1]['action'])))
            selected=[]
            for category in ['coal','spoil','swap']:
                def belongs(item):
                    v=item[0][-1]
                    return v['kind']=='swap' if category=='swap' else v['kind']=='transport' and self.shovel_by_id[v['action'][1]].material==category
                found=next((item for item in candidates if belongs(item)),None)
                if found is not None:selected.append(found)
            for item in candidates:
                if len(selected)>=SPEC['future_beam_width']:break
                if not any(item is x for x in selected):selected.append(item)
            beam=selected[:SPEC['future_beam_width']]
        return best

    def run(self):
        r=super().run();r['chain_method_spec']=SPEC;return r
