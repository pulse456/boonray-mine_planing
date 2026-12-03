"""Exact memoization of repeated task-chain scores, no rounding or pruning."""
from pathlib import Path
import importlib.util,sys
file=Path('D:/boonray_codex_worktrees/5931/boonray/mine_operations_v26_cached_refine_20261023/tuned_dispatch.py')
spec=importlib.util.spec_from_file_location('v26_score_base',file)
previous=importlib.util.module_from_spec(spec);sys.modules[spec.name]=previous;spec.loader.exec_module(previous)

class MemoPreviewB(previous.CachedPreviewB):
    def prepare_soft(self,*a,**k):
        self._score_cache={};self._score_scope=None
        return super().prepare_soft(*a,**k)

    def chain_value(self,chain,now):
        scope=(now,len(self.base.reservations),len(self.base.public_commitments),len(self.base.pending_swap_arrivals))
        if getattr(self,'_score_scope',None)!=scope:
            self._score_scope=scope;self._score_cache={}
        key=tuple((v['kind'],v.get('action'),v['finish'],v.get('arrival'),v['queue'],v['energy'],
                   v.get('empty_min',0),v['tons'],tuple(v.get('service_intervals',()))) for v in chain)
        if key in self._score_cache:
            value=self._score_cache[key];self.tune_counts['exact_score_cache_hits']+=1
            if self.tune.get('verify_equivalent_score',False):
                expected=previous.old.PreviewB.chain_value(self,chain,now)
                assert value==expected,(value,expected)
            return value
        value=super().chain_value(chain,now);self._score_cache[key]=value
        self.tune_counts['exact_score_cache_misses']+=1
        return value

def policy(parameters):
    previous.old.ACTIVE=dict(parameters)
    return previous.old.ShortB if parameters['preview_cycles']==0 else MemoPreviewB
