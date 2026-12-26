import subprocess
from datetime import datetime
from pathlib import Path
from fastapi import APIRouter, HTTPException
from ..core.storage import REPO_ROOT
router=APIRouter()
def run(args, timeout=8): return subprocess.run(args,cwd=REPO_ROOT,capture_output=True,text=True,timeout=timeout,check=False)
def local_version(): return (REPO_ROOT/'VERSION').read_text(encoding='utf-8').strip()
@router.get('/system/version')
def version():
    local=local_version(); remote=''; error=''; local_commit=''; remote_commit=''
    try:
        run(['git','fetch','--quiet'])
        upstream=run(['git','rev-parse','--abbrev-ref','--symbolic-full-name','@{u}']).stdout.strip() or 'origin/main'
        remote=(run(['git','show',f'{upstream}:VERSION']).stdout.strip())
        local_commit=run(['git','rev-parse','--short=7','HEAD']).stdout.strip()
        remote_commit=run(['git','rev-parse','--short=7',upstream]).stdout.strip()
    except Exception as exc: error=f'版本检查失败：{exc}'
    def sem(v):
        try:return tuple(int(x) for x in v.lstrip('v').split('.')[:3])
        except:return (0,0,0)
    return {'local_version':local,'remote_version':remote or local,'has_update':bool(remote) and sem(remote)>sem(local),'local_commit':local_commit,'remote_commit':remote_commit,'checked_at':datetime.now().strftime('%Y-%m-%d %H:%M:%S'),'error':error}
@router.post('/system/update')
def update():
    status=run(['git','status','--porcelain'])
    changed=[]
    for line in status.stdout.splitlines():
        path=line[3:].strip().strip('"')
        if path and not path.replace('\\','/').startswith('.run/'):
            changed.append(path)
    if changed:
        preview='、'.join(changed[:8])
        suffix='等' if len(changed)>8 else ''
        raise HTTPException(400,f'检测到本地代码有未提交修改：{preview}{suffix}。请先提交或暂存后再更新')
    result=run(['git','pull','--ff-only'])
    if result.returncode!=0: raise HTTPException(500, f'更新失败：{(result.stderr or result.stdout).strip()}')
    return {'ok':True,'updated_version':local_version(),'output':result.stdout,'need_restart':True}
