from datetime import datetime
from uuid import uuid4
from .storage import read_json,write_json,PROJECTS_DIR
def _path(pid): return PROJECTS_DIR/pid/'audit_logs.json'
def add_log(project_id, **kwargs):
 p=_path(project_id); logs=read_json(p,[]) or []; item={'log_id':uuid4().hex[:12],'timestamp':datetime.now().strftime('%Y-%m-%d %H:%M:%S'),'action':'import','module':'adhoc','source_channel':'web','file_name':'','file_sha256':'','vault_path':'','model_used':'','status':'pending_review','record_count':0,'summary':'','review_id':''};item.update(kwargs);logs.insert(0,item);write_json(p,logs);return item
def update_log(project_id, review_id, **kwargs):
 p=_path(project_id);logs=read_json(p,[]) or []
 for x in logs:
  if x.get('review_id')==review_id:x.update(kwargs)
 write_json(p,logs)
def list_logs(project_id, action=None,module=None,status=None):
 logs=read_json(_path(project_id),[]) or []; return [x for x in logs if (not action or x['action']==action) and (not module or x['module']==module) and (not status or x['status']==status)]
