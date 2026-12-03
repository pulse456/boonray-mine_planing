"""Apply the registered local FIFO rule and retain the inherited replay result."""
import json
from pathlib import Path

from flow import HERE,CORRIDOR,PLATOON_CAP,hash_file
from tyre_replay import read_archive


def review(row, log):
    checks={**log["guard_checks"]}
    inherited=checks.pop("platoon_rule",0)
    arrivals={(v["vehicle"],v["reserved_s"]):v["node_ready_s"] for v in row["road_events"]}
    case=[]
    if row["arm"]=="platoon":
        for event in row["zone_entries"]:
            if event["block"].startswith(CORRIDOR+":"):
                first=event["oldest_opposite_s"]
                ready=arrivals[event["vehicle"],event["time_s"]]
                if first is not None and first+1.e-9<ready:
                    checks["focal_fifo_order"]=checks.get("focal_fifo_order",0)+1
                if event["committed_with_opposition"]>PLATOON_CAP:
                    case.append({"event":event,"request_ready_s":ready})
            elif event["committed_with_opposition"]>PLATOON_CAP:
                checks["platoon_cap_elsewhere"]=checks.get("platoon_cap_elsewhere",0)+1
    return dict(log,passed=not(log["error_counts"] or checks),
                guard_checks=checks,inherited_global_platoon_flag=inherited,
                focal_fifo_entries_above_inherited_cap=case,
                local_rule="At S00077@102 use oldest request under opposing demand; elsewhere preserve the inherited cap.")


if __name__=="__main__":
    revised=[]
    plan=json.loads((HERE/"run_plan.json").read_text(encoding="utf8"))
    previous_dir=HERE/"replay_inherited_rule"
    previous_dir.mkdir(exist_ok=True)
    for arm,seed in plan["jobs"]:
        stem=f"{arm}_{seed}"
        path=HERE/"replay"/(stem+".json")
        before=previous_dir/(stem+".json")
        if not before.exists():
            before.write_bytes(path.read_bytes())
        row=read_archive(HERE/"runs"/(stem+".json.gz"))
        assert row["flow_sha256"]==plan["flow_sha256"]
        old=json.loads(before.read_text(encoding="utf8"))
        fresh=review(row,old)
        path.write_text(json.dumps(fresh,indent=2),encoding="utf8")
        revised.append({"arm":arm,"seed":seed,"audit_passed":fresh["passed"],"old_audit_passed":old["passed"],
                        "guard_checks":fresh["guard_checks"],"physical_errors":fresh["error_counts"],
                        "focal_fifo_entries_above_inherited_cap":fresh["focal_fifo_entries_above_inherited_cap"]})
    (HERE/"replay_rule_review.json").write_text(json.dumps(revised,indent=2),encoding="utf8")
    print(f"Independent audit: {sum(z['audit_passed'] for z in revised)} / {len(revised)}")
