"""Offline boundary tests. No network, no app imports. Python 3.12 + jsonschema 4.x."""
from pathlib import Path
from copy import deepcopy
import json, math
from jsonschema import Draft202012Validator, ValidationError
BASE=Path(__file__).resolve().parent
def load(name):
    return json.loads((BASE/(name+'.json')).read_text(encoding='utf-8-sig'))
def require(ok, msg):
    if not ok: raise ValueError(msg)
def index(rows):
    out={r['id']:r for r in rows}
    require(len(out)==len(rows),'duplicate ID')
    return out
def verify(req,ans):
    for name,data in [('input',req),('output',ans)]:
        schema=load(name+'.schema')
        Draft202012Validator.check_schema(schema)
        Draft202012Validator(schema).validate(data)
        json.dumps(data,allow_nan=False)
    facts=index(req['facts']);pool=index(req['candidates'])
    for f in facts.values():
        a,b=(f['scope'][k] for k in ('start_s','end_s'))
        require((a is None and b is None) or (a is not None and b is not None and a<=b),'time')
    for c in pool.values():
        require(c['facts'] and set(c['facts'])<=facts.keys() and c['options'] and c['tests'],'bad candidate')
    require(req['request_id']==ans['request_id'] and req['gaps']==ans['gaps'],'request or gaps')
    mode=ans['mode'];items=ans['priorities']
    if req['audit']!='pass': require(mode=='blocked','audit')
    elif req['focus']=='compare' and req['paired']!='compatible': require(mode=='insufficient','pair')
    else: require(mode!='blocked','wrong mode')
    require((mode!='review' or items) and (mode!='insufficient' or not items),'mode')
    seen=set();rank=0
    for it in items:
        k=it['candidate'];require(k in pool and k not in seen,'candidate')
        seen.add(k);c=pool[k]
        require(c['rank']>=rank,'order');rank=c['rank']
        require(it['test'] in c['tests'] and it['option'] in c['options'] and it['gaps']==c['gaps'],'action')
        ids=it['evidence']
        require(ids[0]==c['facts'][0] and ids==[e for e in c['facts'] if e in ids] and len(set(ids))==len(ids),'evidence')
        if mode=='blocked':require(c['kind']=='safety' and it['option']=='inspect_only','safety')
    return True
if __name__=='__main__':
    q=load('example.input');a=load('example.output')
    verify(q,a)
    for field,bad in [('candidate','FAKE'),('test','check_exit'),('option','compare_loader'),('evidence',['E6']),('gaps',[]),('gain_t',870)]:
        v=deepcopy(a);v['priorities'][0][field]=bad
        try:verify(q,v)
        except (ValueError,ValidationError):pass
        else:raise RuntimeError(field)
    for change,mode in [({'audit':'fail'},'blocked'),({'audit':'unknown'},'blocked'),({'focus':'compare'},'insufficient')]:
        x=dict(q,**change)
        try:verify(x,a)
        except (ValueError,ValidationError):pass
        else:raise RuntimeError(mode)
        verify(x,dict(a,mode=mode,priorities=[]))
    print('PASS: 4 accepted, 9 rejected')
