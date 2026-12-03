"""Read-only serialization equivalence checks; not a simulation experiment."""
import json
import numpy as np
import torch
import extend as ex


def main():
    ex.init('mixed')
    import direct_policy as dp
    rows = []
    for case in ['mixed','spoil']:
        # These are self-produced, immutable recovery artifacts, not downloads.
        path = ex.R/'recovery'/case/'episode_0200.pt'
        with path.open('rb') as f:
            saved = torch.load(f,map_location='cpu',weights_only=False)
        assert saved['source_sha256']==ex.sha(ex.V13/'direct_policy.py')
        exported = ex.read(ex.R/'models'/case/'episode_0200.json')
        loaded = dp.Agent(exported['state_size'],exported['action_count'],0,exported)
        reference = dp.DuelingNetwork(exported['state_size'],exported['action_count'])
        reference.load_state_dict(saved['online'])
        assert all(torch.equal(v,loaded.online.state_dict()[k]) for k,v in saved['online'].items())
        rng = np.random.default_rng(20799901)
        values = np.vstack([np.zeros(exported['state_size']),np.ones(exported['state_size']),
                            rng.uniform(-1,2,(32,exported['state_size']))]).astype(np.float32)
        with torch.no_grad():
            a = reference(torch.from_numpy(values))
            b = loaded.online(torch.from_numpy(values))
        assert torch.equal(a,b)
        assert torch.isfinite(a).all()
        rows.append({'case':case,'checkpoint':200,'all_parameter_tensors_exact':True,
                     'probe_states':len(values),'q_max_abs_difference':float((a-b).abs().max()),
                     'finite':True,'no_simulation_runs_added':True})
    ex.write(ex.R/'checks/model_io_equivalence.json',{'passed':True,'checks':rows})
    print(json.dumps(rows),flush=True)


if __name__=='__main__':
    main()
