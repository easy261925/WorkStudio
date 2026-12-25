from fastapi import APIRouter
router=APIRouter()
@router.get('/quotes/{project_id}')
def list_quotes(project_id:str): return []
