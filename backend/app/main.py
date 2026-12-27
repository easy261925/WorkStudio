from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from .core.storage import read_json, write_json, DATA_ROOT, PROJECTS_DIR, STAGING_FILE
from .routers import projects, staging, materials, labor, quotes, changes, files, ingest, audit, system, material_limits, vault, material_summary
from .parsers.vision_parser import available_models

@asynccontextmanager
async def lifespan(_app):
    (DATA_ROOT / 'staging').mkdir(parents=True, exist_ok=True)
    PROJECTS_DIR.mkdir(parents=True, exist_ok=True)
    index = PROJECTS_DIR / 'index.json'
    if not read_json(index, []):
        write_json(index, [{'id': 'shenyang-xuanxing-silu', 'name': '沈阳轩兴四路项目'}, {'id': 'weifang-logistics', 'name': '潍坊数字物流中心项目'}])
    pending = STAGING_FILE
    if not pending.exists(): write_json(pending, [])
    yield

app = FastAPI(title='WorkStudio API', version='0.1.1', lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=['*'], allow_methods=['*'], allow_headers=['*'])
@app.exception_handler(Exception)
async def errors(_request: Request, exc: Exception):
    return JSONResponse(status_code=500, content={'detail': str(exc)})
@app.get('/api/files/preview/{path:path}')
def preview(path: str):
    p = Path(path)
    if not p.exists(): raise HTTPException(404, 'file not found')
    return FileResponse(p)
app.include_router(system.router, prefix='/api'); app.include_router(ingest.router, prefix='/api'); app.include_router(audit.router, prefix='/api');
@app.get('/api/models')
@app.get('/api/ingest/models')
def models(): return available_models()
app.include_router(projects.router, prefix='/api'); app.include_router(staging.router, prefix='/api'); app.include_router(materials.router, prefix='/api'); app.include_router(labor.router, prefix='/api'); app.include_router(quotes.router, prefix='/api'); app.include_router(changes.router, prefix='/api'); app.include_router(files.router, prefix='/api')

app.include_router(material_limits.router, prefix='/api')

app.include_router(vault.router, prefix='/api')
app.include_router(material_summary.router, prefix='/api')

from .routers import drawings
app.include_router(drawings.router, prefix='/api')

