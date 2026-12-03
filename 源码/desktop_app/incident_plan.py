"""Project-local fault scenarios for the custom traffic preset."""
import random


LABELS = {'road_partial':'矿卡故障 · 单向可通行', 'road_full':'矿卡故障 · 临时封路',
          'swap_out':'换电站停运', 'crusher_out':'破碎站受料点停运'}
ROAD_KINDS = {'road_partial', 'road_full'}
FACILITY_KINDS = {'swap_out':'swap_station', 'crusher_out':'coal_unload'}


def incident_targets(mine, kind):
    if kind in ROAD_KINDS:
        return {r['id']: r.get('label') or r['id'] for r in mine['roads']
                if r.get('direction', 'both') != 'closed' and not r.get('blocked')
                and (kind != 'road_partial' or (r.get('direction', 'both') == 'both'
                     and r.get('traffic', {}).get('mode') != 'single'))}
    return {f['id']: f.get('label') or f['id'] for f in mine['facilities']
            if f['type'] == FACILITY_KINDS[kind]}


def validate_incidents(rows, mine, shift_min):
    if not isinstance(rows,list) or len(rows)>len(LABELS):
        raise ValueError('故障配置应为至多四条事件。')
    seen=set()
    result=[]
    for row in rows:
        kind=row.get('kind')
        if kind not in LABELS or kind in seen:
            raise ValueError('每类事件最多配置一条。')
        target=row.get('target')
        if target not in incident_targets(mine,kind):
            raise ValueError(f'{LABELS[kind]}的目标不适用于当前矿场版本。')
        for key, low, high in [('start_min',0,shift_min-1),('window_min',0,shift_min-1),
                               ('repair_min',1,240),('chance_pct',1,100)]:
            number=row.get(key)
            if type(number) is not int or not low<=number<=high:
                raise ValueError(f'{LABELS[kind]}的时间或概率超出范围。')
        if row['start_min']+row['window_min']>=shift_min:
            raise ValueError(f'{LABELS[kind]}的发生窗口必须位于班次内。')
        seen.add(kind)
        result.append({k:row[k] for k in ('kind','target','start_min','window_min','repair_min','chance_pct')})
    return result


def realize_incidents(rows, seed):
    result=[]
    for row in rows:
        rng=random.Random(f"mine-incidents.v1|{seed}|{row['kind']}")
        if rng.random()*100 >= row['chance_pct']:
            continue
        onset=(row['start_min']+rng.random()*row['window_min'])*60
        result.append(dict(row,eligible_s=onset))
    return result
