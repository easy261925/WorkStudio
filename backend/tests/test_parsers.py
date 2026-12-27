from pathlib import Path
from openpyxl import Workbook
from fastapi.testclient import TestClient
from app.parsers.excel_parser import parse
from app.main import app

def test_excel_multisheet_and_mismatch(tmp_path, monkeypatch):
 from app.parsers import llm_client
 def unavailable(*args, **kwargs):
  raise ValueError('测试环境未启用模型')
 monkeypatch.setattr(llm_client, 'request_model', unavailable)
 monkeypatch.chdir(tmp_path); (tmp_path/'data/projects').mkdir(parents=True); (tmp_path/'data/staging').mkdir(); (tmp_path/'data/projects/index.json').write_text('[{"id":"p1","name":"沈阳轩兴四路项目"}]',encoding='utf-8')
 f=tmp_path/'x.xlsx'; wb=Workbook(); ws=wb.active; ws.title='材料清单'; ws.append(['供应商','名称','数量','单价','金额']); ws.append(['甲公司','水泥',2,3,'5.00']); ws.merge_cells('A3:A4'); ws['A3']='乙公司'; ws.append(['','砂',1,2,'2.00']); ws2=wb.create_sheet('工资表'); ws2.append(['姓名','应发']); ws2.append(['张三','100.00']); wb.save(f)
 r=parse(f); assert len(r.extracted_records)==4; assert 'amount' in r.uncertain_fields; assert any(a['sheet']=='工资表' for a in r.source_anchors); assert r.extracted_records[2]['supplier']=='乙公司'

def test_upload_image_degrades(tmp_path, monkeypatch):
 monkeypatch.chdir(tmp_path); (tmp_path/'data/projects').mkdir(parents=True); (tmp_path/'data/projects/index.json').write_text('[{"id":"p1","name":"沈阳轩兴四路项目"}]',encoding='utf-8'); (tmp_path/'data/staging').mkdir(); c=TestClient(app); r=c.post('/api/ingest/upload',files={'file':('x.png',b'fake','image/png')},data={'project':'沈阳轩兴四路项目'}); assert r.status_code==200; assert 'amount' in r.json()['uncertain_fields']

def test_models_and_reparse(tmp_path, monkeypatch):
 monkeypatch.chdir(tmp_path); (tmp_path/'data/projects').mkdir(parents=True); (tmp_path/'data/staging').mkdir(); (tmp_path/'data/projects/index.json').write_text('[{"id":"p1","name":"沈阳轩兴四路项目"}]',encoding='utf-8'); monkeypatch.setenv('WORKSTUDIO_LOCAL_LLM_MODEL','qwen3-vl:8b, minicpm-v')
 from app.core.storage import write_json
 write_json(Path('data/staging/pending_review.json'), [{'id':'i1','project_id':'p1','module':'adhoc','vault_path':str(tmp_path/'x.png'),'payload':{}}]); (tmp_path/'x.png').write_bytes(b'x')
 import httpx
 monkeypatch.setattr(httpx,'get',lambda *a,**k:httpx.Response(200,json={'models':[{'name':'qwen3-vl:8b'},{'name':'minicpm-v'}]},request=httpx.Request('GET',a[0])))
 c=TestClient(app); models=c.get('/api/ingest/models').json(); assert models[0]['model_id']=='local:qwen3-vl:8b' and not models[0]['is_default']
 r=c.post('/api/staging/i1/reparse',json={'model':'local:minicpm-v'}); assert r.status_code==200 and r.json()['parsed_by_model']=='local:minicpm-v'

def test_models_load_all_cloud_from_env(tmp_path, monkeypatch):
 monkeypatch.chdir(tmp_path); (tmp_path/'.env').write_text('WORKSTUDIO_LOCAL_LLM_MODEL=qwen3-vl:8b\nWORKSTUDIO_LLM_MODEL=a,b,c,d\n',encoding='utf-8'); monkeypatch.delenv('WORKSTUDIO_LLM_API_KEY',raising=False)
 from app.parsers.vision_parser import available_models
 import app.parsers.vision_parser as vision
 monkeypatch.setattr(vision,'load_dotenv',lambda *a,**k:None)
 import httpx
 monkeypatch.setattr(httpx,'get',lambda *a,**k:httpx.Response(200,json={'models':[{'name':'installed:latest'}]},request=httpx.Request('GET',a[0])))
 models=available_models(); assert len(models)==1; assert models[0]['model_id']=='local:installed:latest'
