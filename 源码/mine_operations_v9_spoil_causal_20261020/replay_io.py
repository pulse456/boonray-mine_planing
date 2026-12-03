"""Lossless path-catalog storage for repeated execution geometry.

This changes serialization only. Expand before passing the log to the
independent auditor. Coordinates and ordered segment lists are retained.
"""
from copy import deepcopy
from pathlib import Path
import gzip,hashlib,json

def compact(log):
    log=dict(log);catalog={};index={}
    for collection in ['trace_segments','road_travel_reservations']:
        log[collection]=[dict(row) for row in log.get(collection,[])]
        for row in log[collection]:
            shape={k:row.pop(k) for k in ['points','segment_ids'] if k in row}
            if shape:
                points=shape.get('points',[])
                hint=('points' in shape,tuple(shape.get('segment_ids',[])),tuple(points[0]) if points else None,tuple(points[-1]) if points else None)
                key=next((k for k in index.get(hint,[]) if catalog[k]==shape),None)
                if key is None:
                    key='P'+str(len(catalog)).zfill(5);catalog[key]=shape;index.setdefault(hint,[]).append(key)
                row['path_catalog_ref']=key
    return {'format':'lossless-path-catalog-replay.v1','catalog':catalog,'log':log}

def expand(data):
    if data.get('format')!='lossless-path-catalog-replay.v1':return data
    log=dict(data['log'])
    for collection in ['trace_segments','road_travel_reservations']:
        log[collection]=[dict(row) for row in log.get(collection,[])]
        for row in log[collection]:
            if 'path_catalog_ref' in row:row.update(data['catalog'][row.pop('path_catalog_ref')])
    return log

def load(path):
    with gzip.open(path,'rt',encoding='utf-8') as f:return expand(json.load(f))

def save(path,log):
    with gzip.open(path,'wt',encoding='utf-8',compresslevel=6) as f:json.dump(compact(log),f,ensure_ascii=False,separators=(',',':'))

if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('file');p.add_argument('--out');a=p.parse_args();log=load(a.file)
    assert expand(compact(log))==log
    if a.out:save(a.out,log)
    print(json.dumps({'lossless_roundtrip':True,'trace_count':len(log['trace_segments']),'catalog_entries':len(compact(log)['catalog'])}))
