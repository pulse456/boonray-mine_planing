"""Create local copies with narrow integration hooks. Original files stay frozen."""
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent / "research_extensions_20261118"


def apply(source, changes):
    for before, after in changes:
        if source.count(before) != 1:
            raise ValueError(f"Expected one matching source location: {before}")
        source = source.replace(before, after, 1)
    return source


def build():
    common = (SOURCE / "meso_traffic_prototype.py").read_text(encoding="utf8")
    (HERE / "original_traffic.py").write_text(common, encoding="utf8")
    traffic = apply(common, [
        ("def add(self,vid,route,start=0,speed_mps=5):",
         "def add(self,vid,route,start=0,speed_mps=5,hold_s=0):"),
        ("'start':start,'finish':None}", "'start':start,'finish':None,'hold_s':hold_s}"),
        ("self.event(start,'request',vid)", "self.event(start+hold_s,'request',vid)"),
    ])
    start = traffic.index("     if r.narrow and any")
    end = traffic.index("     cross=step", start)
    traffic = traffic[:start] + """     if not self.admit_extra(p, v, step):continue
""" + traffic[end:]
    traffic = apply(traffic, [
        ("else p['ready']\n     self.release(u,t);self.order+=1",
         "else v['start']\n     waiting=self.wait_breakdown(p,v,step,t,earliest)\n     self.release(u,t);self.order+=1"),
        ("'order':self.order,**{k:z", "'order':self.order,**waiting,**{k:z"),
        ("self.pending.remove(p);self.event(exit_time,'ready',u);changed=True",
         "self.pending.remove(p);self.after_admission(p,v,step,rec);self.event(exit_time,'ready',u);changed=True"),
    ])
    (HERE / "traffic_event_base.py").write_text(traffic, encoding="utf8")
    network = (SOURCE / "network_research.py").read_text(encoding="utf8")
    # Preserve a common physical graph across reference and the interventions.
    network = apply(network, [
        ("from meso_traffic_prototype import Road,Traffic", "from original_traffic import Road,Traffic"),
        ("def __init__(self,mode='ordinary',narrow_m=300):",
         "def __init__(self,mode='ordinary',narrow_m=300,paired_geometry=False):"),
        ("enumerate([nlo,nhi])", "enumerate([nlo,nhi]+([(nlo+nhi)/2-15,(nlo+nhi)/2+15] if paired_geometry else []))"),
    ])
    (HERE / "frozen_network.py").write_text(network, encoding="utf8")
    verifier = (SOURCE / "verify_network_archive.py").read_text(encoding="utf8")
    verifier = apply(verifier, [
        ("def audit(file):", "def audit(file, manifest_file=None):"),
        ("m=json.loads(raw.read_text(encoding='utf8'))", "m=json.loads((manifest_file or raw).read_text(encoding='utf8'))"),
    ])
    (HERE / "physical_replay.py").write_text(verifier, encoding="utf8")


if __name__ == "__main__":
    build()
