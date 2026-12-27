import io
from PIL import Image
from openpyxl import load_workbook
from fastapi.testclient import TestClient
from app.main import app
from app.core import storage
from app.parsers import llm_client
client=TestClient(app)
BASE='/api/projects/test-project/material-summary'
def add(**values):
    r=client.post(BASE+'/records',json=values); assert r.status_code==200, r.text
    return r.json()
def test_month_range_and_batch_operations():
    a=add(batch_date='2026-11-10',quantity='1',unit_price='2'); b=add(batch_date='2026-12-20',quantity='2',unit_price='3'); c=add(batch_date='2027-01-01',quantity='1',unit_price='4')
    rows=client.get(BASE,params={'start_month':'2026-12','end_month':'2027-01'}).json()['records']; assert {x['id'] for x in rows}=={b['id'],c['id']}
    assert client.get(BASE,params={'start_month':'2026-13'}).status_code==422
    ids=[a['id'],b['id']]; r=client.post(BASE+'/records/batch-update',json={'record_ids':ids,'updates':{'quantity':'3.125','unit_price':'1.239','category':'自定义','payment_status':'paid'}}); assert r.status_code==200 and r.json()['updated_count']==2
    rows=client.get(BASE).json()['records']; assert all(x['total_amount']=='3.87' and x['paid_amount']=='3.87' and x['payment_status']=='paid' and x['paid_at'] for x in rows[:2])
    client.post(BASE+'/records/batch-update',json={'record_ids':ids,'updates':{'payment_status':'unpaid'}}); rows=client.get(BASE).json()['records']; assert all(x['paid_amount']=='0.00' and not x['paid_at'] for x in rows[:2])
    assert client.post(BASE+'/records/batch-delete',json={'record_ids':ids}).json()['deleted_count']==2
    assert len(client.get(BASE).json()['records'])==1

def test_batch_update_application_date():
    first=add(batch_date='2026-12-01',area='一区')
    second=add(batch_date='2026-12-02',area='二区')
    other=add(batch_date='2026-12-03',area='三区')
    endpoint=BASE+'/records/batch-update'
    ids=[first['id'],second['id']]
    response=client.post(endpoint,json={'record_ids':ids,'updates':{'batch_date':'2027-01-05'}})
    assert response.status_code==200 and response.json()['updated_count']==2
    rows={r['id']:r for r in client.get(BASE).json()['records']}
    assert rows[first['id']]['batch_date']==rows[second['id']]['batch_date']=='2027-01-05'
    assert rows[other['id']]['batch_date']=='2026-12-03'
    assert client.get(BASE,params={'start_date':'2027-01-05','end_date':'2027-01-05'}).json()['filtered_summary']['record_count']==2
    assert client.post(endpoint,json={'record_ids':ids,'updates':{'batch_date':'2027-02-30'}}).status_code==422
    assert client.post(endpoint,json={'record_ids':ids,'updates':{'batch_date':'','remark':'已核对'}}).status_code==200
    assert client.get(BASE).json()['records'][0]['batch_date']=='2027-01-05'

def test_batch_update_area_only_selected_and_blank_keeps_value():
    first=add(area='一区',quantity='1',unit_price='20')
    second=add(area='二区',quantity='1',unit_price='30')
    other=add(area='三区',quantity='1',unit_price='40')
    endpoint=BASE+'/records/batch-update'
    response=client.post(endpoint,json={'record_ids':[first['id'],second['id']],'updates':{'area':'地埋管件'}})
    assert response.status_code==200 and response.json()['updated_count']==2
    rows={r['id']:r for r in client.get(BASE).json()['records']}
    assert rows[first['id']]['area']==rows[second['id']]['area']=='地埋管件'
    assert rows[other['id']]['area']=='三区' and rows[first['id']]['total_amount']=='20.00'
    response=client.post(endpoint,json={'record_ids':[first['id']],'updates':{'area':'  ','remark':'已核对'}})
    assert response.status_code==200
    assert client.get(BASE).json()['records'][0]['area']=='地埋管件'

def test_date_range_is_inclusive_and_independent_of_statistics():
    add(batch_date='2026-12-16',material_name='钢管')
    first=add(batch_date='2026-12-17',material_name='钢管',category='主材')
    last=add(batch_date='2027-01-03',material_name='钢管',category='主材')
    add(batch_date='2027-01-04',material_name='钢管')
    add(batch_date='',material_name='钢管')
    result=client.get(BASE,params={'start_date':'2026-12-17','end_date':'2027-01-03','category':'主材','keyword':'钢管','stats_year':'2026'})
    assert result.status_code==200
    assert {r['id'] for r in result.json()['records']}=={first['id'],last['id']}
    assert result.json()['stats']['year']=='2026' and result.json()['stats']['annual']['record_count']==2
    assert client.get(BASE,params={'start_date':'2026-02-30'}).status_code==422
    assert client.get(BASE,params={'start_date':'2027-01-01','end_date':'2026-12-31'}).status_code==422

def test_filtered_summary_and_export(isolate_data):
    add(batch_date='2026-12-17',category='主材',quantity='2',unit_price='50.05',payment_status='partial',paid_amount='30.25')
    add(batch_date='2026-12-18',category='主材',quantity='3',unit_price='2.123',total_amount='8.00',payment_status='paid',paid_amount='4.01')
    add(batch_date='2026-12-19',category='主材',material_name='运费',total_amount='0.10')
    add(batch_date='2026-12-20',category='辅材',quantity='1',unit_price='200')
    add(batch_date='2026-12-21',category='运费',total_amount='10')
    filters={'category':'主材','start_date':'2026-12-17','end_date':'2026-12-19'}
    result=client.get(BASE,params=filters).json()
    assert result['filtered_summary']=={'record_count':3,'total_amount':'108.20','paid_amount':'34.26','unpaid_amount':'73.94'}
    response=client.post(BASE+'/export',json=filters); assert response.status_code==200,response.text
    stored=response.json()['stored_filename']; path=isolate_data['VAULT_DIR']/stored[:2]/stored
    preview=client.get('/api/vault/preview-excel/'+stored)
    assert preview.status_code==200
    assert [sheet['name'] for sheet in preview.json()['sheets']]==['材料采购汇总表','月度年度统计']
    assert preview.json()['sheets'][0]['rows'][2][-2:]==['支付状态','已付金额']
    wb=load_workbook(path); ws=wb['材料采购汇总表']
    assert [c.value for c in ws[3]]==['序号','申请批次（时间）','类别','区域','材料名称','单位','规格型号','数量','单价','合价','供应商名称','支付状态','已付金额']
    assert '材料采购汇总表' in ws['A1'].value and '材料采购记录汇总表' not in ws['A1'].value
    assert '负责人：' in ws['A2'].value and '日期：' in ws['A2'].value
    assert '筛选条件' not in ws['A2'].value and '导出' not in ws['A2'].value
    assert all(ws.cell(row,col).number_format=='General' for row in (4,5) for col in (8,9))
    assert ws['J4'].number_format=='0.00' and ws['M4'].number_format=='0.00'
    assert ws.max_row==7 and [ws.cell(i,3).value for i in range(4,7)]==['主材']*3
    assert ws['J4'].value=='=ROUND(H4*I4,2)' and ws['J5'].value==8 and ws['J6'].value==0.1
    assert ws['H6'].value is None and ws['I6'].value is None
    assert [ws[f'L{i}'].value for i in (4,5,6)]==['部分支付','已支付','未支付']
    assert [ws[f'M{i}'].value for i in (4,5,6)]==[30.25,4.01,0]
    assert all(ws[f'M{i}'].number_format=='0.00' for i in (4,5,6,7))
    assert ws['A7'].value=='合计' and ws['J7'].value=='=SUM(J4:J6)' and ws['M7'].value=='=SUM(M4:M6)'
    assert ws.auto_filter.ref=='A3:M6' and ws.freeze_panes=='A4'
    assert wb['月度年度统计']['C14'].value=='=SUM(C2:C13)'
    log=storage.read_json(isolate_data['PROJECTS_DIR']/'test-project'/'audit_logs.json')[0]
    assert log['record_count']==3 and '108.20' in log['summary'] and '主材' in log['summary']
    assert log['id'] and log['timestamp'] and log['sha256']==log['file_sha256'] and log['source_file']==stored
    empty=client.post(BASE+'/export',json={'category':'无'}).json()['stored_filename']
    empty_ws=load_workbook(isolate_data['VAULT_DIR']/empty[:2]/empty).active
    assert empty_ws['A4'].value=='合计' and empty_ws['J4'].value==0 and empty_ws['M4'].value==0
def test_receipt_match_allocate_and_audit(isolate_data,monkeypatch):
    a=add(batch_date='2026-12-01',supplier='潍坊裕通管业有限公司',quantity='1',unit_price='1000'); b=add(batch_date='2026-12-19',supplier='潍坊裕通管业',quantity='1',unit_price='1343')
    add(batch_date='2026-12-21',supplier='潍坊裕通管业有限公司',quantity='1',unit_price='8'); add(batch_date='2026-12-10',supplier='其他',quantity='1',unit_price='9')
    monkeypatch.setattr(llm_client,'request_model',lambda *args:'{"pay_date":"2026-12-20","supplier":"潍坊裕通管业有限公司","amount":"2343.00"}')
    image=io.BytesIO(); Image.new('RGB',(20,20),'white').save(image,format='PNG')
    r=client.post(BASE+'/receipts/parse',data={'model':'local:mock'},files={'file':('receipt.png',image.getvalue(),'image/png')}); assert r.status_code==200,r.text
    parsed=r.json(); assert {x['id'] for x in parsed['matched_records']}=={a['id'],b['id']} and set(parsed['suggested_record_ids'])=={a['id'],b['id']}
    assert len(parsed['all_unpaid_before_date'])==3 and (isolate_data['VAULT_DIR']/parsed['sha256'][:2]/parsed['source_file']).exists()
    receipt=client.post(BASE+'/receipts',json={**{k:parsed[k] for k in ('source_file','original_filename','sha256','review_id')},**parsed['receipt'],'linked_record_ids':parsed['suggested_record_ids']}); assert receipt.status_code==200,receipt.text
    assert all(r['payment_status']=='paid' for r in client.get(BASE).json()['records'][:2])
    logs=storage.read_json(isolate_data['PROJECTS_DIR']/'test-project'/'audit_logs.json',[]); assert logs[0]['action']=='receipt_import' and logs[0]['file_sha256']==parsed['sha256']
    assert storage.read_json(isolate_data['STAGING_FILE'],[])==[]
def test_partial_payment_and_receipt_deletion():
    row=add(batch_date='2026-01-01',quantity='1',unit_price='100',supplier='甲')
    first=client.post(BASE+'/receipts',json={'pay_date':'2026-01-02','amount':'30','linked_record_ids':[row['id']]}).json(); second=client.post(BASE+'/receipts',json={'pay_date':'2026-01-03','amount':'50','linked_record_ids':[row['id']]}).json()
    assert client.get(BASE).json()['records'][0]['paid_amount']=='80.00'
    client.delete(BASE+'/receipts/'+first['id']); result=client.get(BASE).json()['records'][0]
    assert result['paid_amount']=='50.00' and result['paid_at']=='2026-01-03' and result['receipt_ids']==[second['id']]


def test_exact_blank_supplier_batch_priority(isolate_data,monkeypatch):
    add(batch_date='2026-12-16',supplier='潍坊裕通管业有限公司',quantity='1',unit_price='18897')
    rows=[add(batch_date='2026-12-17',supplier='',quantity='1',unit_price='260.00') for _ in range(8)]
    rows.append(add(batch_date='2026-12-17',supplier='',quantity='1',unit_price='263.00'))
    monkeypatch.setattr(llm_client,'request_model',lambda *args:'{"pay_date":"2026-12-20","supplier":"潍坊裕通管业有限公司","amount":"2343.00"}')
    image=io.BytesIO(); Image.new('RGB',(10,10),'white').save(image,format='PNG')
    res=client.post(BASE+'/receipts/parse',data={'model':'local:test'},files={'file':('receipt.png',image.getvalue(),'image/png')}); assert res.status_code==200,res.text
    result=res.json(); ids={r['id'] for r in rows}
    assert set(result['suggested_record_ids'])==ids
    assert {r['id'] for r in result['matched_records'][:9]}==ids
    assert '2026-12-17' in result['match_summary']
    matched=client.post(BASE+'/receipts/match',json=result['receipt']).json(); assert set(matched['suggested_record_ids'])==ids
    receipt=client.post(BASE+'/receipts',json={**result['receipt'],'linked_record_ids':result['suggested_record_ids']}); assert receipt.status_code==200,receipt.text
    final=[r for r in client.get(BASE).json()['records'] if r['id'] in ids]
    assert all(r['payment_status']=='paid' and r['supplier']=='潍坊裕通管业有限公司' for r in final)

def test_payment_status_patch():
    row=add(batch_date='2026-12-01',quantity='2',unit_price='50')
    endpoint=BASE+'/records/'+row['id']
    r=client.patch(endpoint,json={'payment_status':'partial','paid_amount':'30.25','paid_at':'2026-12-05'}); assert r.status_code==200 and r.json()['paid_amount']=='30.25'
    assert client.patch(endpoint,json={'payment_status':'partial','paid_amount':'101','paid_at':'2026-12-05'}).status_code==422
    r=client.patch(endpoint,json={'payment_status':'paid','paid_at':'2026-12-06'}); assert r.json()['paid_amount']=='100.00' and r.json()['paid_at']=='2026-12-06'
    r=client.patch(endpoint,json={'payment_status':'unpaid'}); assert r.json()['paid_amount']=='0.00' and r.json()['paid_at']==''

def test_paid_status_preserves_actual_amount_and_statistics():
    row=add(batch_date='2026-12-01',quantity='1',unit_price='26308.80',payment_status='partial',paid_amount='16900.00')
    endpoint=BASE+'/records/'+row['id']
    response=client.patch(endpoint,json={'payment_status':'paid','paid_amount':'16900.00','paid_at':'2026-12-27'})
    assert response.status_code==200
    assert response.json()['payment_status']=='paid' and response.json()['paid_amount']=='16900.00'
    summary=client.get(BASE,params={'stats_year':'2026'}).json()
    assert summary['records'][0]['payment_status']=='paid' and summary['records'][0]['paid_amount']=='16900.00'
    assert summary['stats']['annual']['paid_amount']=='16900.00'
    assert summary['stats']['monthly'][11]['paid_amount']=='16900.00'
    assert client.patch(endpoint,json={'payment_status':'paid','paid_amount':'-1'}).status_code==422

def test_batch_match_priorities_and_noncontiguous_groups():
    blank=add(batch_date='2026-12-19',supplier='',quantity='1',unit_price='100')
    company=add(batch_date='2026-12-18',supplier='甲有限公司',quantity='1',unit_price='100')
    r=client.post(BASE+'/receipts/match',json={'pay_date':'2026-12-20','supplier':'甲有限公司','amount':'100'}).json()
    assert r['suggested_record_ids']==[company['id']]
    a=add(batch_date='2026-12-15',supplier='乙',quantity='1',unit_price='30'); add(batch_date='2026-12-16',supplier='乙',quantity='1',unit_price='200'); b=add(batch_date='2026-12-17',supplier='乙',quantity='1',unit_price='40')
    r=client.post(BASE+'/receipts/match',json={'pay_date':'2026-12-20','supplier':'乙','amount':'70'}).json()
    assert set(r['suggested_record_ids'])=={a['id'],b['id']}

def test_monthly_status_counts_and_independent_year():
    paid=add(batch_date='2026-12-01',quantity='1',unit_price='100')
    partial=add(batch_date='2026-12-02',quantity='1',unit_price='100')
    add(batch_date='2026-12-03',quantity='1',unit_price='100')
    add(batch_date='2025-11-01',quantity='1',unit_price='100')
    client.patch(BASE+'/records/'+paid['id'],json={'payment_status':'paid','paid_at':'2027-01-01'})
    client.patch(BASE+'/records/'+partial['id'],json={'payment_status':'partial','paid_at':'2026-12-04','paid_amount':'25'})
    response=client.get(BASE,params={'stats_year':'2026','start_month':'2025-11','end_month':'2025-11'})
    assert response.status_code==200
    data=response.json(); assert data['stats']['year']=='2026' and len(data['records'])==1
    december=data['stats']['monthly'][11]
    assert (december['record_count'],december['paid_count'],december['partial_count'],december['unpaid_count'])==(3,1,1,1)
    november=data['stats']['monthly'][10]; assert november['record_count']==0 and november['paid_count']==0
    assert client.get(BASE,params={'stats_year':'bad'}).status_code==422
