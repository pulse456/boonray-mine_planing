"""Audit archived references without running their scheduling policies."""
import importlib.util
import study as s

def main():
    s.init();d=s.freeze()
    spec=importlib.util.spec_from_file_location('spoil_transfer_analysis',s.W/'analyze.py')
    a=importlib.util.module_from_spec(spec);spec.loader.exec_module(a)
    groups={}
    for i,r in enumerate(s.read(s.HIST/'formal/spoil.json')['runs'],1):
        groups.setdefault(r['label'],[]).append(a.enrich(r,s.HIST/r['replay_file'],r['label']))
        if i%20==0:print('Archived replays checked:',i,flush=True)
    assert all(len(rows)==20 and sorted(r['seed'] for r in rows)==s.TEST for rows in groups.values())
    assert s.sha(s.HIST/'formal/spoil.json')==d['baseline_archive_sha256']
    s.write(s.R/'baseline_replay_checks.json',dict(physical_model_sha256=s.ENGINE.table_hash,
      baseline_archive_sha256=d['baseline_archive_sha256'],analysis_sha256=s.sha(s.W/'analyze.py'),
      baseline_new_runs=0,rows=groups))
    print({p:dict(n=len(rows),audits_passed=sum(r['audit_passed'] for r in rows)) for p,rows in groups.items()})

if __name__=='__main__':main()
