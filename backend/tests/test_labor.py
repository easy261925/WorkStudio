from pathlib import Path
from openpyxl import Workbook
from app.parsers.labor_parser import parse
from app.routers.labor import summary_data
from app.core.storage import write_json

def test_labor_parse_and_summary(tmp_path,monkeypatch):
 monkeypatch.chdir(tmp_path); (tmp_path/'data/projects/p').mkdir(parents=True); w=Workbook();s=w.active;s.title='2026年6月考勤';s.append(['姓名','身份证号','考勤（天）','合同日工资（元）','本月工资（元）','付款金额（元）']);s.append(['张三','ab12',33,100,3300,3000]);f=tmp_path/'a.xlsx';w.save(f);r=parse(f);assert r.extracted_records[0]['id_card']=='AB12';assert r.extracted_records[0]['days']=='33.00';write_json(tmp_path/'data/projects/p/labor.json',{'workers':{'AB12':{'id_card':'AB12','name':'张三','status':'在职','exit_settlement_paid':'0.00'}},'monthly_records':{'2026-06':{'AB12':r.extracted_records[0]}}});x=summary_data('p');assert x['kpi']['total_wage']=='3300.00';assert x['rows'][0]['total_arrears']=='300.00'

def test_labor_header_cleanup_and_attendance(tmp_path, monkeypatch):
 monkeypatch.chdir(tmp_path); from openpyxl import Workbook
 w=Workbook(); s=w.active; s.title='2026年度考勤表（   5  月份）'; s.append(['姓名','身份证号','考勤（天）','合同\n日工资（元）','本月\n工资（元）','付款\n金额（元）','加班']); s.append(['李四','xx99',20,100,2000,1500,'']); s['G3']='上午'; s['H2']='退场时间'; s['H3']=46154
 f=tmp_path/'考勤.xlsx';w.save(f); from app.parsers.labor_parser import parse
 r=parse(f); rec=r.extracted_records[0]; assert rec['sheet_type']=='attendance'; assert rec['month']=='2026-05'; assert rec['daily_wage']=='100.00' and rec['wage']=='2000.00' and rec['paid']=='1500.00'; assert '46154' not in rec.get('remark','')

def test_worker_monthly_details(tmp_path, monkeypatch):
 monkeypatch.chdir(tmp_path); (tmp_path/'data/projects/p').mkdir(parents=True)
 write_json(tmp_path/'data/projects/p/labor.json', {'workers':{'A':{'id_card':'A','name':'甲','status':'在职','exit_settlement_paid':'10.00'}},'monthly_records':{'2026-05':{'attendance':[{'id_card':'A','days':'2.00','wage':'200.00','paid':'100.00','sheet_type':'attendance'}]}}})
 from app.routers.labor import worker_details
 x=worker_details('p','A'); assert x['monthly_details'][0]['unpaid_diff']=='100.00'; assert x['kpi']['total_arrears']=='90.00'

def test_batch_settle_zeroes_arrears(tmp_path, monkeypatch):
 monkeypatch.chdir(tmp_path); (tmp_path/'data/projects/p').mkdir(parents=True); write_json(tmp_path/'data/projects/p/labor.json',{'workers':{'A':{'id_card':'A','name':'甲','trade':'','exit_settlement_paid':'0.00'}},'monthly_records':{'2026-05':{'attendance':[{'id_card':'A','days':'1.00','wage':'100.00','paid':'20.00'}]}}})
 from app.routers.labor import batch_settle
 out=batch_settle('p',{'id_cards':['A']}); assert out['rows'][0]['total_arrears']=='0.00'; assert out['rows'][0]['trade']==''

def test_cross_month_exit_updates_worker_status_and_kpi(tmp_path, monkeypatch):
 monkeypatch.chdir(tmp_path)
 project = tmp_path / 'data' / 'projects' / 'p'
 project.mkdir(parents=True)
 from app.routers.staging import approve
 from app.models.schemas import ApprovalRequest
 from app.core import storage
 from app.core.storage import write_json
 monkeypatch.setattr(storage, 'DATA_ROOT', tmp_path / 'data')
 monkeypatch.setattr(storage, 'PROJECTS_DIR', tmp_path / 'data' / 'projects')
 monkeypatch.setattr(storage, 'STAGING_FILE', tmp_path / 'data' / 'staging' / 'pending_review.json')
 monkeypatch.setattr(storage, 'resolve_project_id', lambda pid: pid)
 import app.routers.staging as staging_router
 monkeypatch.setattr(staging_router, 'PROJECTS_DIR', storage.PROJECTS_DIR)
 monkeypatch.setattr(staging_router, 'P', storage.STAGING_FILE)
 import app.routers.labor as labor_router
 monkeypatch.setattr(labor_router, 'PROJECTS_DIR', storage.PROJECTS_DIR)
 staging_path = tmp_path / 'data' / 'staging' / 'pending_review.json'
 write_json(staging_path, [
  {'id':'may-item','project_id':'p','module':'labor'},
  {'id':'june-item','project_id':'p','module':'labor'},
 ])

 approve('may-item', ApprovalRequest(payload={'records':[{
  'id_card':'ID-1','name':'跨月员工','month':'2026-05','sheet_type':'attendance',
  'days':'20.00','wage':'2000.00','paid':'1000.00',
 }]}))
 approve('june-item', ApprovalRequest(payload={'records':[{
  'id_card':'ID-1','name':'跨月员工','month':'2026-06','sheet_type':'attendance',
  'days':'10.00','wage':'1000.00','paid':'500.00','exit_date':'2026-06-30',
 }]}))

 summary = labor_router.summary_data('p')
 worker = next(row for row in summary['rows'] if row['id_card'] == 'ID-1')
 assert worker['status'] == '离职'
 assert summary['kpi']['exited_workers'] == 1

def test_overtime_mapping_and_summary_keep_wage_out_of_attendance(tmp_path, monkeypatch):
 monkeypatch.chdir(tmp_path)
 from openpyxl import Workbook
 from app.parsers.labor_parser import parse
 from app.core import storage
 import app.routers.staging as staging_router
 import app.routers.labor as labor_router
 monkeypatch.setattr(storage, 'DATA_ROOT', tmp_path / 'data')
 monkeypatch.setattr(storage, 'PROJECTS_DIR', tmp_path / 'data' / 'projects')
 monkeypatch.setattr(storage, 'STAGING_FILE', tmp_path / 'data' / 'staging' / 'pending_review.json')
 monkeypatch.setattr(staging_router, 'PROJECTS_DIR', storage.PROJECTS_DIR)
 monkeypatch.setattr(staging_router, 'P', storage.STAGING_FILE)
 monkeypatch.setattr(staging_router, 'update_log', lambda *args, **kwargs: None)
 monkeypatch.setattr(labor_router, 'PROJECTS_DIR', storage.PROJECTS_DIR)

 wb=Workbook(); ws=wb.active; ws.title='2026年6月加班'
 ws.append(['姓名','身份证号','合计加班(h)','考勤工日','合同日工资(元)','本月工资(元)','付款金额(元)','备注'])
 ws.append(['赵六','OT-6',2.5,5.83,150,750,200,'夜间加班'])
 source=tmp_path/'overtime.xlsx'; wb.save(source)
 parsed=parse(source); rec=parsed.extracted_records[0]
 assert rec['sheet_type']=='overtime'
 assert rec['days']=='0.00' and rec['wage']=='0.00' and rec['payable']=='0.00'
 assert rec['overtime_hours']=='2.50' and rec['overtime_days']=='5.83'
 assert rec['daily_wage']=='150.00' and rec['overtime_wage']=='750.00' and rec['paid']=='200.00'

 from app.core.storage import write_json
 from app.models.schemas import ApprovalRequest
 from app.routers.staging import approve
 write_json(storage.STAGING_FILE,[{'id':'ot-item','project_id':'p','module':'labor'}])
 approve('ot-item',ApprovalRequest(payload={'records':[rec]}))
 summary=labor_router.summary_data('p')
 assert summary['kpi']['total_wage']=='0.00'
 assert summary['kpi']['total_overtime_wage']=='750.00'
 month=summary['rows'][0]['monthly']['2026-06']
 assert month['overtime_days']=='5.83' and month['overtime_wage']=='750.00'

def test_settlement_record_add_and_delete_recalculates_arrears(tmp_path, monkeypatch):
 monkeypatch.chdir(tmp_path)
 from app.core import storage
 import app.routers.labor as labor_router
 monkeypatch.setattr(storage, 'PROJECTS_DIR', tmp_path/'data'/'projects')
 monkeypatch.setattr(labor_router, 'PROJECTS_DIR', storage.PROJECTS_DIR)
 path=storage.PROJECTS_DIR/'p'/'labor.json'
 write_json(path, {'workers':{'SET-1':{'id_card':'SET-1','name':'结算测试','status':'在职','exit_settlement_paid':'0.00'}},'monthly_records':{'2026-05':{'attendance':[{'id_card':'SET-1','days':'10.00','wage':'1000.00','paid':'200.00'}]}}})
 added=labor_router.edit('p','SET-1',{'new_settlement':{'amount':'300.00','settled_at':'2026-06-01','remark':'线下银行卡'}})
 worker=added['rows'][0]
 assert worker['total_arrears']=='500.00'
 assert worker['exit_settlement_paid']=='300.00'
 assert len(worker['settlement_records'])==1
 settlement_id=worker['settlement_records'][0]['id']
 removed=labor_router.edit('p','SET-1',{'delete_settlement_id':settlement_id})
 worker=removed['rows'][0]
 assert worker['total_arrears']=='800.00'
 assert worker['exit_settlement_paid']=='0.00'
 assert worker['settlement_records']==[]


def test_delete_pending_review_item(tmp_path, monkeypatch):
 monkeypatch.chdir(tmp_path)
 from app.core import storage
 import app.routers.staging as staging_router
 storage.STAGING_FILE=tmp_path/'data'/'staging'/'pending_review.json'
 staging_router.P=storage.STAGING_FILE
 write_json(staging_router.P,[{'id':'delete-me','project_id':'p','module':'labor'}])
 from app.main import app
 from fastapi.testclient import TestClient
 client=TestClient(app)
 response=client.delete('/api/staging/delete-me')
 assert response.status_code==200
 assert response.json()['deleted_id']=='delete-me'
 assert all(x.get('id')!='delete-me' for x in client.get('/api/staging').json())

def test_clear_exit_month_restores_active_status(isolate_data):
 from fastapi.testclient import TestClient
 from app.main import app
 import app.routers.staging as staging
 client=TestClient(app)
 for month, exit_date in [('2026-06',''),('2026-07','2026-07-15')]:
  write_json(staging.P,[{'id':month,'project_id':'p','module':'labor'}])
  rec={'id_card':'A','name':'员工A','month':month,'sheet_type':'attendance','days':'10.00','wage':'1000.00','paid':'0.00','exit_date':exit_date,'remark':month+'备注'}
  assert client.post(f'/api/staging/{month}/approve',json={'payload':{'records':[rec]}}).status_code==200
 summary=client.get('/api/projects/p/labor/summary').json()
 assert summary['kpi']['exited_workers']==1
 assert summary['rows'][0]['monthly']['2026-06']['exit_date']==''
 assert summary['rows'][0]['monthly']['2026-07']['exit_date']=='2026-07-15'
 response=client.post('/api/projects/p/labor/clear',json={'scope':'month_all','month':'2026-07','remove_orphan_workers':True})
 assert response.status_code==200
 worker=response.json()['rows'][0]
 assert worker['status']=='在职' and worker['exit_date']==''
 assert response.json()['kpi']['exited_workers']==0

def test_manual_exit_survives_clear(isolate_data):
 import app.routers.labor as labor
 write_json(labor.PROJECTS_DIR/'p'/'labor.json',{'workers':{'A':{'id_card':'A','exit_settlement_paid':'0.00'}},'monthly_records':{'2026-06':{'attendance':[{'id_card':'A','exit_date':''}]},'2026-07':{'attendance':[{'id_card':'A','exit_date':'2026-07-15'}]}}})
 labor.edit('p','A',{'exit_date':'2026-08-01'})
 result=labor.clear_labor('p',{'scope':'month_all','month':'2026-07'})
 assert result['rows'][0]['exit_date']=='2026-08-01'
 result=labor.edit('p','A',{'exit_date':''})
 assert result['rows'][0]['status']=='在职'

def test_summary_overtime_totals_follow_year(isolate_data):
 from app.routers import labor
 records={
  '2026-06':{'overtime':[{'id_card':'A','overtime_hours':'0.10','overtime_days':'0.20'}]},
  '2026-07':{'overtime':[{'id_card':'A','overtime_hours':'0.20','overtime_days':'5.83'}]},
  '2027-01':{'overtime':[{'id_card':'A','overtime_hours':'12.50','overtime_days':'2.50'}]},
 }
 write_json(labor.PROJECTS_DIR/'p'/'labor.json',{'workers':{'A':{'id_card':'A'}},'monthly_records':records})
 all_row=labor.summary_data('p')['rows'][0]
 assert all_row['total_overtime_hours']=='12.80'
 assert all_row['total_overtime_days']=='8.53'
 year_row=labor.summary_data('p','2026')['rows'][0]
 assert year_row['total_overtime_hours']=='0.30'
 assert year_row['total_overtime_days']=='6.03'
 assert list(year_row['monthly'])==['2026-06','2026-07']
