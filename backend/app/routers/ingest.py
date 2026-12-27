import uuid
from filelock import FileLock
from pathlib import Path
from fastapi import APIRouter, File, Form, UploadFile, HTTPException
from typing import Optional
from ..core.storage import read_json, write_json, resolve_project, ProjectResolutionError, DATA_ROOT, STAGING_FILE
from ..core.audit import add_log
from ..core.vault import Vault
from ..parsers import parse_file
from ..parsers.validator import validate
router=APIRouter()
@router.post('/ingest/upload')
async def upload(file: UploadFile=File(...), project: str=Form(...), module: Optional[str]=Form(None), supplier: Optional[str]=Form(None), note: Optional[str]=Form(None), model: Optional[str]=Form(None)):
    try: proj=resolve_project(project)
    except ProjectResolutionError as e: raise HTTPException(400, detail={'message':str(e),'options':e.options})
    if not model:
        from ..parsers.vision_parser import default_model_id
        try: model=default_model_id()
        except ValueError: model=''
    tmp=DATA_ROOT / 'staging'; tmp.mkdir(parents=True,exist_ok=True); tmp=tmp/f'upload_{uuid.uuid4().hex}_{Path(file.filename or "file").name}'; tmp.write_bytes(await file.read())
    archived=Vault().archive(tmp,proj['id'],supplier or '未指定'); result=validate(parse_file(tmp, 'labor' if module=='labor' else model),proj,supplier)
    item={'id':uuid.uuid4().hex,'project_id':proj['id'],'module':module or result.module,'supplier':supplier or '未指定','source_path':tmp.as_posix(),**archived,'payload':{'records':result.extracted_records,'note':note or ''},'confidence':result.confidence,'uncertain_fields':result.uncertain_fields,'validation_warnings':result.validation_warnings,'source_anchors':result.source_anchors,'status':'pending','parsed_by_model':model or ''}
    p=STAGING_FILE
    with FileLock(str(p)+'.transaction.lock'):
        rows=read_json(p,[]) or []; rows.append(item); write_json(p,rows)
    add_log(proj['id'],action='import',module=item['module'],source_channel='web',file_name=file.filename or '',file_sha256=archived['sha256'],vault_path=archived['vault_path'],model_used=item['parsed_by_model'],status='pending_review',record_count=len(result.extracted_records),summary=f'{len(result.extracted_records)}条待核验',review_id=item['id']); tmp.unlink(missing_ok=True)
    return item
