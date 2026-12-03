"""Contract checks only; no simulator import, no baseline execution."""
import copy
from archived_comparison import baseline,validate_new
from freeze_registry import HERE,read,SPEC,RESOURCES,SEEDS

for case in ['mixed','spoil']:
    for method in ['alns','ga','fixed_1min','basic','ss_ambc_b','vns']:
        rows=baseline(case,method)
        assert [r['seed'] for r in rows]==SEEDS
    valid=[dict(case=case,parameters=dict(RESOURCES,seed=seed),joint_noise_spec=SPEC,
                kpi=dict(scenario=SPEC)) for seed in SEEDS]
    assert validate_new(valid,case)
    for kind in ['seed','noise','resources']:
        invalid=copy.deepcopy(valid)
        if kind=='seed':invalid[0]['parameters']['seed']=999
        elif kind=='noise':invalid[0]['joint_noise_spec']['swap_time_variation_pct']=0
        else:invalid[0]['parameters']['truck_count']=101
        try:validate_new(invalid,case)
        except ValueError:pass
        else:raise AssertionError(('invalid comparison accepted',case,kind))
print('PASS: 12 archived method/case lookups; 2 valid contracts; 6 invalid contracts rejected; 0 simulation runs.')
