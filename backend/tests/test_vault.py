from datetime import datetime

from docx import Document
from fastapi.testclient import TestClient
from openpyxl import Workbook

from app.main import app


def test_view_archived_files_and_download(isolate_data):
    root = isolate_data['VAULT_DIR']
    digest = 'a' * 64
    folder = root / 'aa'
    folder.mkdir(parents=True)
    filename = digest + '_报价.xlsx'
    wb = Workbook()
    ws = wb.active
    ws.title = '材料'
    ws.append(['名称', '单价'])
    ws.append(['<测试物料>', 12])
    second = wb.create_sheet('其他')
    second.append(['第二张表'])
    wb.save(folder / filename)
    client = TestClient(app)
    response = client.get('/api/vault/view/' + filename)
    assert response.status_code == 200
    assert response.headers['content-type'].startswith('text/html')
    assert '&lt;测试物料&gt;' in response.text and '第二张表' in response.text
    assert '<title>报价.xlsx</title>' in response.text
    assert '/api/vault/download/' in response.text
    response = client.get('/api/vault/download/' + filename)
    assert response.status_code == 200 and 'attachment' in response.headers['content-disposition']
    for ext, content in [('pdf', b'%PDF-1.4'), ('png', b'\x89PNG\r\n\x1a\n')]:
        name = f'test.{ext}'
        (root / name).write_bytes(content)
        response = client.get('/api/vault/view/' + name)
        assert response.status_code == 200 and response.content == content
        assert 'inline' in response.headers['content-disposition']
        assert response.headers['content-type'].startswith({'pdf':'application/pdf','png':'image/png'}[ext])


def test_excel_preview_limits_and_invalid_files(isolate_data):
    root=isolate_data['VAULT_DIR']; root.mkdir(parents=True)
    wb=Workbook(); ws=wb.active; ws.title='测试'; ws['AE301']='末尾'; ws['A1']=datetime(2026,12,27)
    wb.save(root/'test.xlsx')
    client=TestClient(app); response=client.get('/api/vault/preview-excel/test.xlsx')
    assert response.status_code==200
    sheet=response.json()['sheets'][0]
    assert sheet['total_rows']==301 and sheet['truncated'] and len(sheet['rows'])==300 and len(sheet['rows'][0])==30
    assert sheet['rows'][0][0]=='2026-12-27' and sheet['rows'][0][1]==''
    assert client.get('/api/vault/preview-excel/missing.xlsx').status_code==404
    assert client.get('/api/vault/preview-excel/..%5csecret.xlsx').status_code in (400,404)


def test_csv_docx_and_unknown_formats(isolate_data):
    root = isolate_data['VAULT_DIR']
    root.mkdir(parents=True)
    (root / 'test.csv').write_text('名称,价格\n物料,12\n', encoding='utf-8')
    doc = Document()
    doc.add_paragraph('报价说明')
    doc.add_table(rows=1, cols=1).cell(0, 0).text = '表格内容'
    doc.save(root / 'test.docx')
    (root / 'test.bin').write_bytes(b'other')
    client = TestClient(app)
    assert '物料' in client.get('/api/vault/view/test.csv').text
    word = client.get('/api/vault/view/test.docx').text
    assert '报价说明' in word and '表格内容' in word
    assert '下载原文件' in client.get('/api/vault/view/test.bin').text


def test_excel_merges_wrapping_and_trim(isolate_data):
    root = isolate_data['VAULT_DIR']
    root.mkdir(parents=True)
    wb = Workbook()
    ws = wb.active
    ws.merge_cells('B2:D2')
    ws['B2'] = '标题\n第二行'
    ws.merge_cells('B3:B4')
    ws['B3'] = '跨行'
    ws['C3'] = datetime(2026, 6, 15)
    ws['D3'] = 123.5
    ws['C4'] = '内容'
    ws['Z100'].number_format = '0.00'
    wb.save(root / 'merged.xlsx')
    html = TestClient(app).get('/api/vault/view/merged.xlsx').text
    assert 'colspan="3"' in html and 'rowspan="2"' in html
    assert '标题\n第二行' in html and 'white-space:pre-wrap' in html
    assert '2026-06-15' in html and '00:00:00' not in html
    assert 'class="numeric">123.5' in html
    assert html.count('<tr>') == 3
    assert html.count('<th') == 1 and html.count('<td') == 5


def test_vault_blocks_traversal_and_symlink_escape(isolate_data, tmp_path):
    root = isolate_data['VAULT_DIR']
    root.mkdir(parents=True)
    secret = tmp_path / 'secret.txt'
    secret.write_text('secret')
    client = TestClient(app)
    paths = ['%2e%2e%2fsecret.txt', '..%5csecret.txt', '..secret.txt']
    try:
        (root / 'link.txt').symlink_to(secret)
    except OSError as exc:
        if getattr(exc, 'winerror', None) != 1314:
            raise
    else:
        paths.append('link.txt')
    for name in paths:
        assert client.get('/api/vault/view/' + name).status_code in (400, 404)
        assert client.get('/api/vault/download/' + name).status_code in (400, 404)
