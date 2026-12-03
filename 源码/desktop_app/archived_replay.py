"""Resolve matrix rows to read-only, content-addressed desktop runs."""
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path

from core import read, sha
from locations import PROJECTS_HOME
from traffic_runtime import VERSION


@dataclass(frozen=True)
class ReplayLink:
    project: Path
    project_name: str
    result: dict

    def verify(self):
        files = self.project.parent.resolve()
        meta = read(self.project)
        revision = self.result.get('mine_revision',0)
        model = 'models' if revision == 0 else meta['mine_revisions'][str(revision)]['directory']
        replay_file = (files/self.result['replay_file']).resolve()
        mine_file = (files/model/'mine.json').resolve()
        if (not replay_file.is_relative_to(files) or not mine_file.is_relative_to(files)
                or sha(replay_file) != self.result['replay_sha256']
                or sha(mine_file) != self.result['mine_model_sha256']):
            raise ValueError('归档回放或对应矿场版本校验失败')


class ReplayLibrary:
    def __init__(self, project, root=PROJECTS_HOME):
        self.project = project
        self.root = root

    @cached_property
    def by_digest(self):
        current = self.project.file
        index = {}
        for file in dict.fromkeys([current,*sorted(self.root.glob('*/project.json'))]):
            try:
                project = read(file)
            except (OSError,ValueError):
                continue
            if (project.get('schema')!='mine-desktop-project.v1'
                    or project.get('bundle_id')!=self.project.meta['bundle_id']):
                continue
            for path in sorted((file.parent/'runs').glob('*/result.json')):
                try:
                    result = read(path)
                    digest = result.get('replay_sha256')
                    revision = result.get('mine_revision',0)
                    model = 'models' if revision == 0 else project['mine_revisions'][str(revision)]['directory']
                    if (not digest or not result.get('mine_model_sha256') or result['run_id'] != path.parent.name
                            or result['bundle_id'] != project['bundle_id'] or not (file.parent/model/'mine.json').is_file()
                            or not (file.parent/result['replay_file']).is_file()
                            or (result.get('engine') is not None and result['engine'] != VERSION)):
                        continue
                    index.setdefault(digest,[]).append(ReplayLink(file,project['name'],result))
                except (KeyError,TypeError,OSError,ValueError):
                    continue
        return index

    def find(self, entry):
        if not entry.get('digest'):
            return None
        for link in self.by_digest.get(entry['digest'],()):
            result = link.result
            if ((entry.get('run_id') is None or entry['run_id']==result['run_id'])
                    and result['parameters']['seed']==entry['seed'] and result['kpi']['total_tons']==entry['tonnes']):
                return link
        return None
