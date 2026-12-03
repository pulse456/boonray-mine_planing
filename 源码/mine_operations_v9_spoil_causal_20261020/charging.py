"""Scenario linear charging law, shared by simulation and configuration only."""
import math

def charging_minutes(arrival_soc_pct, *, reference_soc_pct=0., reference_minutes=75., target_soc_pct=100.):
    soc=float(arrival_soc_pct);ref=float(reference_soc_pct);duration=float(reference_minutes);target=float(target_soc_pct)
    if not all(math.isfinite(v) for v in [soc,ref,duration,target]):raise ValueError('Non-finite charging parameter')
    if not 0<=soc<=100 or not 0<=ref<target<=100 or duration<=0:raise ValueError('Invalid charging range')
    return duration*max(0.,target-soc)/(target-ref)
