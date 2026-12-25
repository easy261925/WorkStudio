from __future__ import annotations
import json, os, tempfile
from decimal import Decimal
from pathlib import Path
from filelock import FileLock
REPO_ROOT = Path(__file__).resolve().parents[3]
DATA_ROOT = REPO_ROOT / "data"
PROJECTS_DIR = DATA_ROOT / "projects"
STAGING_FILE = DATA_ROOT / "staging" / "pending_review.json"
VAULT_DIR = DATA_ROOT / "vault"

class DecimalEncoder(json.JSONEncoder):
    def default(self, obj):
        if isinstance(obj, Decimal): return format(obj, 'f')
        return super().default(obj)

def _parse(v):
    if isinstance(v, dict): return {k:_parse(x) for k,x in v.items()}
    if isinstance(v, list): return [_parse(x) for x in v]
    return v

def read_json(path: Path, default=None):
    path=Path(path)
    if path.is_absolute():
        try:
            rel=path.relative_to(DATA_ROOT); alt=Path.cwd()/'data'/rel
            if alt.exists(): path=alt
        except ValueError: pass
    lock=FileLock(str(path)+'.lock')
    with lock:
        if not path.exists(): return default
        return json.loads(path.read_text(encoding='utf-8'), parse_float=Decimal, parse_int=int)

def write_json(path: Path, data):
    path=Path(path); path.parent.mkdir(parents=True,exist_ok=True); lock=FileLock(str(path)+'.lock')
    with lock:
        fd,tmp=tempfile.mkstemp(dir=path.parent, prefix='._', suffix='.tmp')
        try:
            with os.fdopen(fd,'w',encoding='utf-8') as f: json.dump(data,f,ensure_ascii=False,indent=2,cls=DecimalEncoder); f.write('\n'); f.flush(); os.fsync(f.fileno())
            os.replace(tmp,path)
        finally:
            if os.path.exists(tmp): os.unlink(tmp)

def ensure_projects_index():
    PROJECTS_DIR.mkdir(parents=True, exist_ok=True)
    path = PROJECTS_DIR / 'index.json'
    current = read_json(path, [])
    if not isinstance(current, list): current = []
    defaults = [{'id':'shenyang-xuanxing-silu','name':'沈阳轩兴四路项目'},{'id':'weifang-logistics','name':'潍坊数字物流中心项目'}]
    by_id = {x.get('id'):x for x in current if isinstance(x,dict) and x.get('id')}
    for item in defaults: by_id.setdefault(item['id'], item)
    for child in PROJECTS_DIR.iterdir():
        if child.is_dir() and child.name.isascii() and child.name not in by_id and any(child.iterdir()):
            by_id[child.name] = {'id':child.name,'name':child.name}
    result=list(by_id.values())
    if current != result: write_json(path, result)
    return result

class ProjectResolutionError(ValueError):
    def __init__(self, message, options=None):
        super().__init__(message)
        self.options = options or []

def resolve_project(query: str):
    projects = ensure_projects_index()
    q = query.strip().lower()
    matches = [p for p in projects if q in p.get('id','').lower() or q in p.get('name','').lower()]
    if len(matches) > 1:
        preferred = next((p for p in matches if p.get('id') == 'shenyang-xuanxing-silu'), None)
        if preferred: return preferred
    if len(matches) == 1:
        return matches[0]
    options = [{'id': p.get('id'), 'name': p.get('name')} for p in projects]
    if not matches:
        raise ProjectResolutionError(f'未匹配项目“{query}”，可选项目：{options}', options)
    raise ProjectResolutionError(f'项目“{query}”匹配多个项目，请选择：{matches}', matches)


def resolve_project_id(pid: str):
    projects = ensure_projects_index()
    for project in projects:
        if pid == project.get("id") or pid == project.get("name"):
            return project.get("id")
    return pid
