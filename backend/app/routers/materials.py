from fastapi import APIRouter
router=APIRouter()
@router.get('/materials/{project_id}')
def list_materials(project_id:str): return []
