# Final learned Layer12 stress-test summary

## Protocol

- Full matrix: 21 operating cells, five paired seeds, two policies, 210 runs.
- Scale: 100, 140, 180 and 220 trucks.
- Battery inventory: 2, 5 and 8 packs per station across five stations.
- Disturbances: nominal operation; 15% travel-time and 12% energy increases with slower service; compound truck, shovel and swap-station outages with stronger travel, energy and service degradation.
- Focused confirmation: 100 trucks and five packs per station, three profiles, 20 new paired seeds, 120 runs.
- Every run was checked using simulator hard-constraint KPIs and an independent replay audit.

## Main findings

1. The tested nominal all-safe envelope was 140 trucks with five packs per station, or at least 220 trucks with eight packs per station. Two packs per station did not provide an all-safe envelope even at 100 trucks. At 180 trucks and five packs, the system was already at its production plateau and some trucks could not complete the required return within the shift.
2. At the calibrated 100-truck/five-pack setting, all 120 focused-confirmation runs passed the safety and time audits.
3. Under nominal conditions, learned clearing reduced clearing epochs by 951.4 per shift (34.3%) and cumulative decision time by 61.8 ms (3.6%) relative to fixed 0.050-min clearing. Mean production was 468 t lower (-0.22%; 95% CI [-890, -46] t).
4. Under travel and energy degradation, production was effectively tied: +3 t (95% CI [-3,176, 3,182] t). Learned clearing still used 784.9 fewer clearing epochs.
5. Under compound disruption, the initial five-seed advantage did not replicate. The 20-seed estimate was -2,871 t (95% CI [-5,762, 20] t), so no statistically supported production advantage over the fixed baseline was detected. All focused runs remained safe.
6. Learned clearing lowers cumulative computation by making substantially fewer clearing decisions, although its p95 cost per individual clearing epoch is higher. Wall-clock elapsed time is not used for the policy contrast because parallel execution and warm-up order add process-level noise.

## Claim boundary

These experiments stress simulation inputs outside the 100-truck calibration scope. They identify tested feasibility boundaries, not field capacity guarantees or economic optima. Road topology was held fixed; only operational load, energy, service capacity and resource availability were stressed.
