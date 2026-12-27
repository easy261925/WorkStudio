from datetime import datetime
from uuid import uuid4
from pathlib import Path
import re
from .storage import read_json,write_json,PROJECTS_DIR
def _path(pid): return PROJECTS_DIR/pid/'audit_logs.json'
def add_log(project_id, **kwargs):
 p=_path(project_id); logs=read_json(p,[]) or []; item={'project_id':project_id,'log_id':uuid4().hex[:12],'timestamp':datetime.now().strftime('%Y-%m-%d %H:%M:%S'),'action':'import','module':'adhoc','source_channel':'web','file_name':'','file_sha256':'','vault_path':'','model_used':'','status':'pending_review','record_count':0,'summary':'','review_id':''};item.update(kwargs); item['id']=item['log_id']; item['sha256']=item.get('file_sha256') or item.get('sha256') or ''; source=item.get('source_file') or item.get('vault_path') or ''; item['source_file']=Path(source).name if source else ''; item['original_filename']=item.get('original_filename') or item.get('file_name') or re.sub(r'^[a-fA-F0-9]{64}_(?:[a-fA-F0-9]{32}_)?', '', item['source_file']); logs.insert(0,item);write_json(p,logs);return item
def update_log(project_id, review_id, **kwargs):
 p=_path(project_id);logs=read_json(p,[]) or []
 for x in logs:
  if x.get('review_id')==review_id:
   x.update(kwargs); source=x.get('source_file') or x.get('vault_path') or ''; x['source_file']=Path(source).name if source else ''; x['original_filename']=x.get('original_filename') or x.get('file_name') or re.sub(r'^[a-fA-F0-9]{64}_(?:[a-fA-F0-9]{32}_)?', '', x['source_file'])
 write_json(p,logs)
def list_logs(project_id, action=None,module=None,status=None):
 logs=read_json(_path(project_id),[]) or []; return [x for x in logs if (not action or x['action']==action) and (not module or x['module']==module) and (not status or x['status']==status)]
