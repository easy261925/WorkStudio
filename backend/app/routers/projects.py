from fastapi import APIRouter
from pathlib import Path
from ..core.storage import read_json,PROJECTS_DIR,ensure_projects_index
router=APIRouter()
@router.get('/projects')
def list_projects(): return ensure_projects_index()
@router.get('/projects/{project_id}/summary')
def summary(project_id): return {'project_id':project_id,'materials_amount':'0.00','labor_amount':'0.00','profit':'0.00'}
