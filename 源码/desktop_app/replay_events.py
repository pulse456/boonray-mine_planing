"""Read-only waiting intervals for the two saved replay formats."""
from dataclasses import dataclass


QUEUE_NAMES = {
    'queue_load': '装载排队',
    'queue_dump': '卸载排队',
    'queue_unload': '卸载排队',
    'queue_swap': '换电排队',
    'dispatch_hold': '待派等待',
    'risk_delay': '风险等待',
}


@dataclass(frozen=True, slots=True)
class WaitEvent:
    start: float
    end: float
    vehicle: str
    kind: str
    location: str

    @property
    def seek_time(self):
        # Stay inside short events while avoiding rounding back across a boundary.
        return self.start + min(.001, (self.end-self.start)/2)


def replay_clock(seconds):
    hours, rest = divmod(int(seconds*10+1e-6), 36000)
    minutes, tenths = divmod(rest, 600)
    return f'{hours:02d}:{minutes:02d}:{tenths/10:04.1f}'


def legacy_wait_events(log):
    end_of_shift = log['shift_min']
    return [
        WaitEvent(row['start']*60, min(row['end'], end_of_shift)*60, str(row['truck_id']),
                  QUEUE_NAMES[row['state']], row.get('target_id') or row.get('from') or '—')
        for row in log['trace_segments']
        if row['state'] in QUEUE_NAMES and min(row['end'], end_of_shift)>row['start']
    ]
