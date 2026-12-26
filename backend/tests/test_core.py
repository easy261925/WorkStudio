from decimal import Decimal
from pathlib import Path
from app.core.storage import read_json,write_json
from app.core.vault import Vault
def test_decimal_precision(tmp_path):
 p=tmp_path/'x.json'; write_json(p,{'amount':Decimal('0.10')+Decimal('0.20')}); assert read_json(p)['amount']=='0.30'
def test_atomic_and_hash(tmp_path):
 f=tmp_path/'a.txt'; f.write_text('hello'); v=Vault(tmp_path/'vault'); a=v.archive(f,'p','s','2026-12-25'); b=v.archive(f,'p','s','2026-12-25'); assert a['sha256']==b['sha256']; assert Path(a['vault_path']).exists()

def test_ingest_staging_approve(tmp_path, monkeypatch):
 import json, subprocess, sys
 monkeypatch.chdir(tmp_path); (tmp_path/'data/staging').mkdir(parents=True); (tmp_path/'data/projects').mkdir(); (tmp_path/'data/projects/index.json').write_text('[{"id":"p1","name":"测试项目"}]', encoding='utf-8')
 f=tmp_path/'receipt.pdf'; f.write_bytes(b'pdf')
 backend_dir=Path(__file__).resolve().parents[1]
 env={**__import__('os').environ,'PYTHONPATH':str(backend_dir)}
 out=subprocess.check_output([sys.executable,'-m','cli.ingest','--project','p1','--module','materials','--supplier','供应商A','--file',str(f),'--payload-json','{"amount":"12.30"}'],env=env,text=True)
 item=json.loads(out)['pending_review']; assert item['status']=='pending'
 from fastapi.testclient import TestClient
 from app.main import app
 c=TestClient(app); r=c.post(f"/api/staging/{item['id']}/approve",json={'payload':{'amount':'12.30'}}); assert r.status_code==200


def test_resolve_project_alias(tmp_path, monkeypatch):
 from app.core.storage import write_json, resolve_project
 monkeypatch.chdir(tmp_path); write_json(Path('data/projects/index.json'), [{'id':'shenyang-xuanxing-silu','name':'沈阳轩兴四路项目'},{'id':'weifang-logistics','name':'潍坊数字物流中心项目'}])
 assert resolve_project('轩兴四路')['id']=='shenyang-xuanxing-silu'; assert resolve_project('潍坊')['id']=='weifang-logistics'
