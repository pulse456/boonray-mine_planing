"""Resume the frozen experiment while allowing new analysis/report tools."""
from pathlib import Path
import study

def frozen_design():
    d=study.read(study.W/'inputs/design.json')
    for relative,digest in d['source_hashes'].items():
        assert study.sha(study.W/relative)==digest, 'Frozen scientific source changed: '+relative
    return d

study.freeze=frozen_design
if __name__=='__main__':study.main()
