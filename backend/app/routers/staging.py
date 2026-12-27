from fastapi import APIRouter,HTTPException
from pathlib import Path
from filelock import FileLock
from functools import wraps
from pydantic import BaseModel
from ..core.storage import read_json,write_json,PROJECTS_DIR,STAGING_FILE,resolve_project_id
from ..models.schemas import ApprovalRequest
from ..parsers import parse_file
from ..core.audit import update_log
router=APIRouter(); P=STAGING_FILE
def queue_transaction(fn):
 @wraps(fn)
 def wrapped(*args, **kwargs):
  P.parent.mkdir(parents=True,exist_ok=True)
  with FileLock(str(P)+'.transaction.lock'):
   return fn(*args, **kwargs)
 return wrapped
class ReparseRequest(BaseModel): model:str
@router.get('/staging')
def pending(): return read_json(P,[])
@router.post('/staging/{item_id}/approve')
@queue_transaction
def approve(item_id:str, req:ApprovalRequest):
 items=read_json(P,[]) or []; item=next((x for x in items if x['id']==item_id),None)
 if not item: raise HTTPException(404,'pending item not found')
 if item.get('module') == 'drawings': raise HTTPException(400, '请在图纸与变更页面核验并确认入账')
 if item.get('module') == 'material_summary_receipt': raise HTTPException(400, '请在电子回执核验页面确认入账')
 try:
  item['project_id']=resolve_project_id(item['project_id'])
  if item.get('module')=='material_limits':
   from .material_limits import approve_import
   count=approve_import(item,req.payload)
   write_json(P,[x for x in items if x['id']!=item_id])
   update_log(item['project_id'],item_id,status='approved',record_count=count,summary=f'入账 {count} 条物料报价')
   return {'summary':{'count':count}}
  project=PROJECTS_DIR/item['project_id']; project.mkdir(parents=True,exist_ok=True)
  payload=req.payload or {}; raw=payload.get('records',payload.get('payload',{}).get('records',payload if isinstance(payload,dict) else {})); records=raw if isinstance(raw,list) else [raw]
  record={**payload,'source_files':item.get('source_files',[])}; target=project/f"{item['module']}.json"; rows=read_json(target,[]) or []
  if item.get('module')=='labor':
   data=read_json(project/'labor.json',{'workers':{},'monthly_records':{}})
   if not isinstance(data, dict):
    data={'workers':{},'monthly_records':{}}
   data.setdefault('workers', {})
   data.setdefault('monthly_records', {})
   for rec in records:
    if not isinstance(rec,dict): continue
    cid=str(rec.get('id_card') or rec.get('name') or '').strip().upper()
    if not cid: raise ValueError('劳务记录缺少 id_card 或 name')
    data['workers'].setdefault(cid,{'id_card':cid,'name':rec.get('name',''),'trade':rec.get('trade',''),'status':'离职' if rec.get('exit_date') else '在职','daily_wage':rec.get('daily_wage','0.00'),'exit_settlement_paid':'0.00'}); w=data['workers'][cid]; w.update({k:rec[k] for k in ['name','entry_date','exit_date','bank_account','remark'] if rec.get(k)}); w['status']='离职' if str(w.get('exit_date','')).strip() else w.get('status','在职'); month=rec.get('month','unknown'); st=rec.get('sheet_type','attendance'); data['monthly_records'].setdefault(month,{}).setdefault(st,[]); bucket=data['monthly_records'][month][st]; bucket[:]=[x for x in bucket if str(x.get('id_card','')).upper()!=cid]; bucket.append({**rec,'id_card':cid,'exit_date':rec.get('exit_date') or '', 'remark':rec.get('remark') or ''})
   from .labor import recompute_worker_exit_status
   recompute_worker_exit_status(data)
   write_json(project/'labor.json',data)
  if item.get('module')=='labor':
   result_count=len(data['workers'])
  else:
   rows=read_json(target,[]) or []; rows.append(record); write_json(target,rows); result_count=len(rows)
  write_json(P,[x for x in items if x['id']!=item_id]); update_log(item['project_id'], item_id, status='approved', summary=f'{len(records)}条记录已入账'); return {'record':record,'summary':{'count':result_count}}
 except HTTPException: raise
 except Exception as exc: raise HTTPException(400,detail=f'核验入账失败：{exc}')
@router.delete('/staging/{item_id}')
@queue_transaction
def delete_pending(item_id: str):
 items=read_json(P,[]) or []
 item=next((x for x in items if x.get('id')==item_id),None)
 if not item: raise HTTPException(404,'pending item not found')
 new_items=[x for x in items if x.get('id')!=item_id]
 write_json(P,new_items)
 if item.get('project_id'): update_log(item['project_id'], item_id, status='discarded', summary='已手动删除/放弃入账')
 return {'ok':True,'deleted_id':item_id,'remaining':len(new_items)}

@router.post('/staging/{item_id}/reparse')
@queue_transaction
def reparse(item_id:str, req:ReparseRequest):
 items=read_json(P,[]) or []; item=next((x for x in items if x['id']==item_id),None)
 if not item: raise HTTPException(404,'pending item not found')
 if item.get('module')=='material_limits':
  from ..parsers.material_limit_parser import parse
  source=Path(item['vault_path'])
  if not source.is_file(): raise HTTPException(404,'原稿不存在')
  item.update(parse(source,item['project_id'],req.model,item.get('defaults',{})))
  write_json(P,items)
  return item
 source=Path(item.get('vault_path','')); result=parse_file(source, req.model) if source.exists() else None
 if result is None: raise HTTPException(404,'source file not found')
 item.update(payload={'records':result.extracted_records},uncertain_fields=result.uncertain_fields,validation_warnings=result.validation_warnings,confidence=result.confidence,source_anchors=result.source_anchors,parsed_by_model=req.model); write_json(P,items); return item
