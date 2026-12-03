"""Install the local working-face calendar on the packaged worker."""
from core import read
from shovel_mobility import KEY, MODEL, available_start, make_schedule, scenario_rate, shift_audit


def attach(worker, job):
    rate=scenario_rate(job['payload']['scenario']) if job['kind']=='run' else 0.
    if not rate and job['kind']!='audit':
        return
    original=worker.setup

    def setup(case,project=None,revision=0,scenario=None):
        engine=original(case,project,revision,scenario)
        import frozen_engine
        from src import independent_audit
        standard_audit=independent_audit.audit_serialized_log

        def audit(log,*args,**kwargs):
            report=standard_audit(log,*args,**kwargs)
            errors=shift_audit(log)
            if errors:
                report['violations'].extend(errors)
                report['violation_count']=len(report['violations'])
                report['passed']=False
            return report

        independent_audit.audit_serialized_log=audit
        frozen_engine.audit_serialized_log=audit
        if rate:
            mine=read(project.model_dir(revision)/'mine.json')
            parent=frozen_engine.OperationsSimulator

            class WorkingFaceSimulator(parent):
                def __init__(self,*args,**kwargs):
                    self._local_moves={}
                    super().__init__(*args,**kwargs)
                    self._local_moves=make_schedule(mine,[s.shovel_id for s in self.shovels],
                                                    scenario['seed'],scenario['shift_min'],rate)
                    self.scenario.update(shovel_motion=self._local_moves,
                                         shovel_motion_version=MODEL,**{KEY:rate})

                def resource_service_start(self,resource_id,ready_at,service_duration,*,record=False,entity_id=''):
                    start=super().resource_service_start(resource_id,ready_at,service_duration,
                                                        record=record,entity_id=entity_id)
                    plan=self._local_moves.get(resource_id)
                    return available_start(plan['moves'],start,service_duration) if plan else start

            frozen_engine.OperationsSimulator=WorkingFaceSimulator
            frozen_engine.FACADE.SmallScaleSimulator=WorkingFaceSimulator
            original_run=engine.run

            def run(*args,**kwargs):
                result=original_run(*args,**kwargs)
                schedules=result['replay_log']['scenario']['shovel_motion']
                events=[m for plan in schedules.values() for m in plan['moves']]
                result['kpi'].update(shovels_repositioned=len(schedules),shovel_moves=len(events),
                    shovel_reposition_min=sum(m['end_min']-m['start_min'] for m in events),
                    shovel_reposition_max_m=max((sum(m['distance_m'] for m in plan['moves']) for plan in schedules.values()),default=0.))
                return result

            engine.run=run
        return engine

    worker.setup=setup
