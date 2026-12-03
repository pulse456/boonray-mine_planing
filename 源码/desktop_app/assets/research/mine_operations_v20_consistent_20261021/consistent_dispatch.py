"""Match frozen append-only execution calendars; no physical guard changes."""
from intent_dispatch import IntentMCF as InitialMCF,ArrivalDecoder,SPEC as INITIAL_SPEC,gap
from fair_dispatch import clone

SPEC=dict(INITIAL_SPEC,version='arrival-intent-v3-consistent',
 prediction_calendar='append-only matching frozen physical executor',
 intent_release='latest public committed first-action plan',
 parameter_tuning=False)


class ConsistentDecoder(ArrivalDecoder):
    def action(self,action,loc,soc,at,home,state,commit=False):
        # The frozen executor cannot insert a newly dispatched service before
        # its already committed tail. Do not promise such gaps in prediction.
        st=clone(state);kind=action[0]
        if kind=='transport':
            for rid in action[1:3]:
                end=st[0][rid]
                st[0][('intervals',rid)]=((self.s.now,end),) if end>self.s.now else ()
        elif kind=='swap':
            sid=action[1];end=st[1][sid][1]
            st[0][('intervals',sid)]=((self.s.now,end),) if end>self.s.now else ()
        result=super().action(action,loc,soc,at,home,st,commit)
        if result is not None and commit:state[0],state[1]=st
        return result


class IntentMCF(InitialMCF):
    def planner(self,trucks,now):
        d=super().planner(trucks,now)
        return ConsistentDecoder(d.s,d.intervals)

    def public_swap_release(self,tid):
        b=self.base
        calendars={s.station_id:[list(v) if isinstance(v,list) else v for v in b.public_station_state(s)]
                   for s in b.stations}
        pending=[]
        for truck_id,p in b.pending_swap_arrivals.items():
            t=b.trucks[truck_id];sid=p['station'].station_id
            travel,_=self.plan_route(t.loc_id,sid,'empty')
            pending.append((p['depart']+travel,p.get('order',0),truck_id,sid,p['planned_route_soc_pct']))
        releases={}
        for arrival,order,truck_id,sid,need in sorted(pending):
            ready,bay=calendars[sid];slot=min(range(len(ready)),key=lambda i:(ready[i],i))
            finish=max(arrival,bay,ready[slot])+b.swap_service_time
            ready[slot]=finish+b.charge_minutes(max(0,min(100,b.trucks[truck_id].soc-need)))
            calendars[sid][1]=finish;releases[truck_id]=finish
        return releases.get(tid)

    def execute_assignment(self,truck,assignment,now):
        super().execute_assignment(truck,assignment,now)
        tid=truck.truck_id
        if tid not in self.intents:return
        if assignment['kind']=='transport':
            task=self.base.public_commitments.get(tid)
            release=task['finish'] if task else None
        elif assignment['kind']=='swap':release=self.public_swap_release(tid)
        else:release=None
        if release is not None:
            self.intents[tid]['release']=release
            if self.intent_trace and self.intent_trace[-1]['truck']==tid:
                self.intent_trace[-1]['release']=release
            self.chain_counts['intents_refreshed_from_public_commitment']+=1

    def run(self):
        r=super().run();r['chain_method_spec']=SPEC;return r
