from fastapi import APIRouter
from typing import Optional
from ..core.audit import list_logs
from ..core.storage import resolve_project_id
router=APIRouter()
@router.get('/projects/{project_id}/audit-logs')
def logs(project_id:str,action:Optional[str]=None,module:Optional[str]=None,status:Optional[str]=None):
 project_id=resolve_project_id(project_id); rows=list_logs(project_id,action,module,status);return {'logs':rows,'stats':{'total_imports':sum(x['action']=='import' for x in rows),'total_exports':sum(x['action']=='export' for x in rows)}}
