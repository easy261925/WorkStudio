from fastapi.testclient import TestClient
from app.main import app
from app.core import storage


def client():
    return TestClient(app)


def create(c, pid='p', supplier='甲公司', price='100', **kwargs):
    quote = dict(supplier=supplier, price=price, inquired_at='2026-06-01', **kwargs)
    response = c.post(f'/api/projects/{pid}/material-limits/items', json={
        'category': '管材', 'name': '保温管', 'spec': 'DN200', 'unit': '米',
        'labor_unit_price': '12.34', 'quote': quote,
    })
    assert response.status_code == 200, response.text
    return response.json()


def summary(c, pid='p', **params):
    response = c.get(f'/api/projects/{pid}/material-limits/summary', params=params)
    assert response.status_code == 200, response.text
    return response.json()


def test_tax_decimal_and_supplier_archive(isolate_data):
    c = client()
    item = create(c, price='100.005', is_tax_included=False, province='河北省', city='唐山市')
    assert item['quotes'][0]['price'] == '100.005'
    assert item['quotes'][0]['tax_included_price'] == '113.01'
    same = create(c, supplier='乙公司', price='100', is_tax_included=False, tax_rate='9')
    assert same['id'] == item['id']
    assert same['quotes'][-1]['tax_included_price'] == '109.00'
    same = create(c, supplier='丙公司', price='23.45')
    assert same['quotes'][-1]['tax_included_price'] == '23.45'
    archive = c.get('/api/material-limits/suppliers').json()
    assert archive[0]['name'] == '甲公司'
    assert archive[0]['province'] == '河北省'
    assert (isolate_data['DATA_ROOT'] / 'suppliers.json').exists()


def test_latest_lowest_top_n_and_delete(isolate_data):
    c = client()
    item = create(c, price='80')
    result = c.post(f"/api/projects/p/material-limits/items/{item['id']}/quotes", json={
        'supplier': '甲公司', 'price': '120', 'inquired_at': '2026-07-01', 'inquirer': '张三',
    })
    assert result.status_code == 200
    newest = result.json()
    create(c, supplier='乙公司', price='90')
    create(c, supplier='丙公司', price='110')
    latest = summary(c, top_n=2)['rows'][0]
    assert latest['min_price'] == '90'
    assert [q['supplier'] for q in latest['top_suppliers']] == ['乙公司', '丙公司']
    assert [q['rank'] for q in latest['top_suppliers']] == [1, 2]
    assert latest['total_cost_tax_included'] == '102.34'
    lowest = summary(c, compare_mode='lowest')['rows'][0]
    assert lowest['min_price'] == '80'
    assert lowest['supplier_quotes'][0]['history_count'] == 2
    old = lowest['supplier_quotes'][0]['lowest_quote']
    assert c.delete(f"/api/projects/p/material-limits/items/{item['id']}/quotes/{old['id']}").status_code == 200
    assert summary(c, compare_mode='lowest')['rows'][0]['min_price'] == '90'
    assert c.delete(f"/api/projects/p/material-limits/items/{item['id']}/quotes/{newest['id']}").status_code == 200
    assert summary(c)['kpi']['total_quotes'] == 2


def test_cross_project_normalization_and_region_filter(isolate_data):
    c = client()
    storage.write_json(storage.PROJECTS_DIR / 'index.json', [{'id': 'p', 'name': '甲项目'}, {'id': 'q', 'name': '乙项目'}])
    create(c, supplier='河北供应商', price='100', province='河北省', city='唐山市')
    item = create(c, pid='q', supplier='辽宁供应商', price='70', province='辽宁省', city='沈阳市')
    assert c.patch(f"/api/projects/q/material-limits/items/{item['id']}", json={'name': ' 保温管 ', 'spec': 'ＤＮ２００', 'labor_unit_price': '20'}).status_code == 200
    result = summary(c, scope='all')
    assert len(result['rows']) == 1
    assert result['kpi']['total_quotes'] == 2
    row = result['rows'][0]
    assert row['min_price'] == '70'
    assert row['total_cost_tax_included'] == '82.34'
    assert row['top_suppliers'][0]['project_name'] == '乙项目'
    filtered = summary(c, scope='all', province='河北省', city='唐山市')
    assert filtered['rows'][0]['min_supplier'] == '河北供应商'
    assert filtered['kpi']['total_quotes'] == 1
    assert len(summary(c)['rows'][0]['quotes']) == 1


def test_item_crud_and_invalid_input(isolate_data):
    c = client()
    item = create(c)
    url = f"/api/projects/p/material-limits/items/{item['id']}"
    assert c.patch(url, json={'labor_unit_price': '0.105'}).json()['labor_unit_price'] == '0.11'
    assert c.post(url + '/quotes', json={'supplier': '非法报价', 'price': 'NaN'}).status_code == 422
    assert c.post(url + '/quotes', json={'supplier': '非法报价', 'price': '-1'}).status_code == 422
    assert c.post(url + '/quotes', json={'supplier': '非法报价', 'price': '1', 'inquired_at': '错误日期'}).status_code == 422
    assert c.get('/api/projects/p/material-limits/summary?top_n=0').status_code == 422
    assert c.delete(url).status_code == 200
    assert summary(c)['kpi']['total_items'] == 0
    assert c.delete(url).status_code == 404


def test_import_excel_review_approve_and_repeat(isolate_data, monkeypatch):
    import io
    import json
    import hashlib
    from openpyxl import Workbook
    from app.parsers import material_limit_parser as parser
    c = client()
    existing = create(c)
    model_result = {
        'supplier': '询价供应商', 'province': '河北省', 'city': '唐山市',
        'inquired_at': '2026-06-01', 'is_tax_included': True, 'tax_rate': '13',
        'items': [
            {'category': '管材', 'name': '保温管', 'spec': 'DN200', 'unit': '米', 'price': '100.005'},
            {'category': '管材', 'name': '新阀门', 'spec': 'DN50', 'unit': '台', 'price': '20.10'},
        ],
    }
    captured = []
    def mock_model(text, images, model_id, defaults):
        captured.append((text, images, defaults))
        return '模型输出：' + json.dumps(model_result, ensure_ascii=False)
    monkeypatch.setattr(parser, 'call_model', mock_model)
    wb = Workbook(); ws = wb.active; ws.title = '管材询价'
    ws.append(['分项名称', '规格', '报价']); ws.append(['保温管', 'DN200', '100.005'])
    stream = io.BytesIO(); wb.save(stream); raw = stream.getvalue()
    response = c.post('/api/projects/p/material-limits/ingest', files={'file': ('询价.xlsx', raw, 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')}, data={'inquirer': '李四', 'inquired_at': '2026-06-01'})
    assert response.status_code == 200, response.text
    pending = response.json()
    assert pending['module'] == 'material_limits'
    assert [r['match_status'] for r in pending['payload']['items']] == ['existing', 'new']
    assert '管材询价' in captured[0][0] and 'DN200' in captured[0][0]
    assert pending['sha256'] == hashlib.sha256(raw).hexdigest()
    assert pending['payload']['inquirer'] == '李四'
    reviewed = pending['payload']; reviewed['is_tax_included'] = False; reviewed['tax_rate'] = '9'
    approval = c.post('/api/staging/' + pending['id'] + '/approve', json={'payload': reviewed})
    assert approval.status_code == 200, approval.text
    assert approval.json()['summary']['count'] == 2
    data = storage.read_json(storage.PROJECTS_DIR / 'p' / 'material_limits.json')
    old = next(x for x in data['items'] if x['id'] == existing['id'])
    q = old['quotes'][-1]
    assert q['tax_included_price'] == '109.01'
    assert q['source_file'] == pending['vault_path'] and q['sha256'] == pending['sha256']
    from pathlib import Path
    assert Path(q['source_file']).is_relative_to(isolate_data['VAULT_DIR'])
    assert Path(q['source_file']).read_bytes() == raw
    assert next(x for x in c.get('/api/material-limits/suppliers').json() if x['name']=='询价供应商')['city'] == '唐山市'
    assert pending['id'] not in [x['id'] for x in c.get('/api/staging').json()]
    logs = storage.read_json(storage.PROJECTS_DIR / 'p' / 'audit_logs.json')
    assert logs[0]['status'] == 'approved' and logs[0]['record_count'] == 2
    assert logs[0]['original_filename'] == '询价.xlsx'
    assert logs[0]['source_file'] == Path(pending['vault_path']).name
    model_result['inquired_at'] = '2026-07-01'
    second = c.post('/api/projects/p/material-limits/ingest', files={'file': ('询价.xlsx', raw)}, data={'inquirer': '李四'}).json()
    assert c.post('/api/staging/' + second['id'] + '/approve', json={'payload': second['payload']}).status_code == 200
    after = storage.read_json(storage.PROJECTS_DIR / 'p' / 'material_limits.json')
    old = next(x for x in after['items'] if x['id'] == existing['id'])
    assert len(old['quotes']) == 3
    assert len({q['id'] for q in old['quotes']}) == 3


def test_image_reparse_delete_and_failure_preserves_draft(isolate_data, monkeypatch):
    import base64
    from app.parsers import material_limit_parser as parser
    c = client()
    png = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/l9sAAAAASUVORK5CYII=')
    seen = []
    def mock_model(text, images, model_id, defaults):
        seen.append((images, model_id))
        return {'items': [{'name': '阀门', 'price': 'NaN'}]}
    monkeypatch.setattr(parser, 'call_model', mock_model)
    result = c.post('/api/projects/p/material-limits/ingest', files={'file': ('询价.png', png)}, data={'default_supplier': '预填公司', 'default_category': '阀门', 'default_tax_rate': '9'}).json()
    assert seen[0][0][0] == ('image/png', png)
    assert result['payload']['supplier'] == '预填公司'
    assert result['payload']['items'][0]['price'] == ''
    assert result['validation_warnings']
    result['payload']['items'].insert(0, {'name': '有效材料', 'price': '1'})
    assert c.post('/api/staging/' + result['id'] + '/approve', json={'payload': result['payload']}).status_code == 422
    assert summary(c)['kpi']['total_items'] == 0
    monkeypatch.setattr(parser, 'call_model', lambda *args: {'items': [{'name': '阀门', 'price': '10'}]})
    reparsed = c.post('/api/staging/' + result['id'] + '/reparse', json={'model': 'local:test'}).json()
    assert reparsed['parsed_by_model'] == 'local:test'
    assert reparsed['payload']['items'][0]['price'] == '10'
    assert reparsed['payload']['tax_rate'] == '9'
    assert c.delete('/api/staging/' + result['id']).status_code == 200
    assert c.get('/api/staging').json() == []
    assert storage.read_json(storage.PROJECTS_DIR / 'p' / 'audit_logs.json')[0]['status'] == 'discarded'
    monkeypatch.setattr(parser, 'call_model', lambda *args: '无可用结构化结果')
    failed = c.post('/api/projects/p/material-limits/ingest', files={'file': ('失败.png', png)}).json()
    assert failed['payload']['items'] == [] and failed['validation_warnings']
    assert failed['id'] in [x['id'] for x in c.get('/api/staging').json()]


def test_text_extract_and_model_request(isolate_data, monkeypatch):
    from docx import Document
    from app.parsers import material_limit_parser as parser
    path = isolate_data['DATA_ROOT'].parent / '报价.csv'
    path.write_bytes('分项名称,单价\n保温管,123.45'.encode('gb18030'))
    assert '123.45' in parser.extract(path)[0]
    doc = Document(); doc.add_paragraph('河北供应商')
    table = doc.add_table(rows=1, cols=2); table.cell(0, 0).text = '保温管'; table.cell(0, 1).text = '123.45'
    path = path.with_suffix('.docx'); doc.save(path)
    assert '保温管' in parser.extract(path)[0]
    monkeypatch.setattr(parser, 'available_models', lambda: [{'model_id': 'local:test'}])
    def fake_post(url, **kwargs):
        assert url.endswith('/api/chat')
        assert kwargs['json']['model'] == 'test'
        assert kwargs['json']['messages'][1]['images'] == ['cG5n']
        class Response:
            def raise_for_status(self): pass
            def json(self): return {'message': {'content': '{"items": []}'}}
        return Response()
    monkeypatch.setattr(parser.httpx, 'post', fake_post)
    assert parser.call_model('报价正文', [('image/png', b'png')], 'local:test', {}) == '{"items": []}'


def test_pdf_text_and_scanned_page_conversion(isolate_data, monkeypatch):
    import sys
    from types import SimpleNamespace
    from app.parsers import material_limit_parser as parser
    class Context:
        def __init__(self, value): self.value = value
        def __enter__(self): return self.value
        def __exit__(self, *args): pass
    class Page:
        def __init__(self, text): self.text = text
        def extract_text(self): return self.text
        def extract_tables(self): return [[['材料', '报价'], ['管材', '100']]]
        def to_image(self, **kwargs):
            return SimpleNamespace(original=SimpleNamespace(save=lambda buffer, **kw: buffer.write(b'scanned-page-png')))
    pages = [Page('供应商报价明细 ' * 15), Page('')]
    monkeypatch.setitem(sys.modules, 'pdfplumber', SimpleNamespace(open=lambda path: Context(SimpleNamespace(pages=pages))))
    text, images = parser.extract(isolate_data['DATA_ROOT'].parent / '询价.pdf')
    assert '供应商报价明细' in text and '管材' in text
    assert images == [('image/png', b'scanned-page-png')]


def test_generic_document_metadata_and_reviewed_supplier_profile(isolate_data, monkeypatch):
    import io
    from openpyxl import Workbook
    from app.parsers import material_limit_parser as parser
    c = client()
    book = Workbook(); sheet = book.active; sheet.title = 'Sheet1'
    sheet.append(['材料名称', '规格', '采购数量', '含税单价', '含税合价', '品牌', '订货周期'])
    sheet.append(['通用组件（技术属性甲）', '型号乙', 12, '100.005', None, '品牌丙', '7天'])
    sheet.append(['合计', None, 12, None, None, None, None])
    sheet.append(['开票信息', '报价单位', '供应商丁', '联系电话', '0536-1234567'])
    sheet.append(['详细地址', '山东省潍坊市某路', '纳税人识别号', 'TAX-001'])
    stream = io.BytesIO(); book.save(stream)
    def model(text, images, model_id, defaults):
        assert 'Sheet1' in text and '通用询价' in text
        assert '开票信息' in text and '含税合价' in text
        # 语义拆分、非物料过滤均来自模型返回值，后端不按列名或行业做判断。
        return {'supplier':'供应商丁','phone':'0536-1234567','address':'山东省潍坊市某路',
                'province':'山东省','city':'潍坊市','tax_id':'TAX-001','bank_name':'开户银行',
                'bank_account':'000123456789','inquired_at':'2026-06-02', 'is_tax_included':True,
                'tax_rate':'13','items':[{'category':'通用组件','name':'核心组件','special_attr':'技术属性甲',
                                        'spec':'型号乙','unit':'件','price':'100.005','brand_region':'品牌丙','lead_time':'7天'}]}
    monkeypatch.setattr(parser,'call_model',model)
    pending=c.post('/api/projects/p/material-limits/ingest',files={'file':('通用询价.xlsx',stream.getvalue())}).json()
    assert len(pending['payload']['items'])==1
    assert pending['payload']['items'][0]['special_attr']=='技术属性甲'
    reviewed=pending['payload']; reviewed.update(phone='人工确认电话',is_tax_included=False,tax_rate='9')
    response=c.post('/api/staging/'+pending['id']+'/approve',json={'payload':reviewed})
    assert response.status_code==200, response.text
    q=summary(c)['rows'][0]['quotes'][0]
    assert q['lead_time']=='7天' and q['tax_included_price']=='109.01'
    profile=next(x for x in c.get('/api/material-limits/suppliers').json() if x['name']=='供应商丁')
    for field in ('address','tax_id','bank_name','bank_account'):
        assert profile[field]==reviewed[field]
    assert profile['phone']=='人工确认电话'
    # 后续缺失的字段不清掉已经确认的供应商档案。
    create(c,supplier='供应商丁')
    assert next(x for x in c.get('/api/material-limits/suppliers').json() if x['name']=='供应商丁')['phone']=='人工确认电话'


def test_free_model_default_and_blank_fallback(isolate_data):
    from app.parsers.vision_parser import default_model_id
    from app.parsers.material_limit_parser import clean
    models=[{'model_id':'cloud:paid','is_available':True,'is_free':False},
            {'model_id':'local:free','is_available':True,'is_free':True}]
    assert default_model_id(models)=='local:free'
    warnings=[]
    payload=clean({'items':[],'supplier':'','is_tax_included':False,'tax_rate':'0'}, {'supplier':'预填公司'}, warnings)
    assert payload['supplier']=='预填公司' and payload['inquired_at']==''
    assert payload['is_tax_included'] is False and payload['tax_rate']=='0'


def test_batch_update_and_delete(isolate_data):
    c = client()
    first = create(c)
    second = c.post('/api/projects/p/material-limits/items', json={'name': '阀门', 'unit': '台', 'labor_unit_price': '5'}).json()
    endpoint = '/api/projects/p/material-limits/items/'
    ids = [first['id'], second['id']]
    assert c.post(endpoint + 'batch-update', json={'item_ids': ids, 'labor_unit_price': 'NaN'}).status_code == 422
    assert c.post(endpoint + 'batch-update', json={'item_ids': ids, 'labor_unit_price': '-1'}).status_code == 422
    result = c.post(endpoint + 'batch-update', json={'item_ids': ids, 'category': '统一分类', 'unit': '', 'labor_unit_price': '0.105'})
    assert result.status_code == 200 and result.json()['updated_count'] == 2
    rows = summary(c)['rows']
    assert all(r['category'] == '统一分类' and r['labor_unit_price'] == '0.11' for r in rows)
    assert {r['unit'] for r in rows} == {'米', '台'}
    result = c.post(endpoint + 'batch-delete', json={'item_ids': [first['id'], 'missing']})
    assert result.status_code == 200 and result.json()['deleted_count'] == 1
    assert [r['id'] for r in summary(c)['rows']] == [second['id']]


def test_category_crud_cascades_across_projects(isolate_data):
    c = client()
    first = create(c)
    create(c, pid='q')
    url = '/api/material-limits/categories'
    assert c.post(url, json={'name': ' 阀门 '}).status_code == 200
    assert c.post(url, json={'name': '管材'}).status_code == 409
    listed = c.get(url, params={'project_id': 'p'}).json()
    assert next(x for x in listed if x['name'] == '管材')['count'] == 1
    result = c.patch(url, json={'old_name': '管材', 'new_name': '新管材'})
    assert result.status_code == 200 and result.json()['updated_count'] == 2
    assert summary(c)['rows'][0]['category'] == '新管材'
    assert summary(c, pid='q')['rows'][0]['category'] == '新管材'
    result = c.delete(url + '/新管材')
    assert result.status_code == 200 and result.json()['updated_count'] == 2
    assert summary(c)['rows'][0]['id'] == first['id']
    assert summary(c)['rows'][0]['category'] == ''
    assert summary(c, pid='q')['rows'][0]['category'] == ''
    assert c.delete(url + '/新管材').status_code == 404


def test_edit_quote_recalculates_and_preserves_provenance(isolate_data):
    c = client()
    item = create(c, price='100.005', source_file='vault/source.xlsx', sha256='abc')
    create(c, supplier='乙公司', price='105')
    original = item['quotes'][0]
    url = f"/api/projects/p/material-limits/items/{item['id']}/quotes/{original['id']}"
    result = c.patch(url, json={'price': '100.005', 'tax_rate': '9', 'is_tax_included': False, 'lead_time': '7天', 'province': '山东省'})
    assert result.status_code == 200, result.text
    quote = result.json()
    assert quote['tax_included_price'] == '109.01'
    assert quote['id'] == original['id'] and quote['created_at'] == original['created_at']
    assert quote['source_file'] == 'vault/source.xlsx' and quote['sha256'] == 'abc'
    assert quote['lead_time'] == '7天' and quote['updated_at']
    row = summary(c)['rows'][0]
    assert row['min_supplier'] == '乙公司' and row['min_price'] == '105'
    assert row['supplier_quotes'][1]['supplier'] == '甲公司'
    assert next(x for x in c.get('/api/material-limits/suppliers').json() if x['name']=='甲公司')['province'] == '山东省'
    assert c.patch(url, json={'price': 'NaN'}).status_code == 422
