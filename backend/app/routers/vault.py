"""安全查看和下载原稿库中的归档文件。"""
import csv
from datetime import date, datetime
from decimal import Decimal
from html import escape
import mimetypes
from pathlib import Path
import re
from urllib.parse import quote

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, HTMLResponse
from openpyxl import load_workbook
from docx import Document
from docx.table import Table
from docx.text.paragraph import Paragraph

from ..core import storage

router = APIRouter(prefix='/vault', tags=['vault'])


def find_file(name: str) -> Path:
    if not name or '..' in name or '/' in name or '\\' in name:
        raise HTTPException(404, '原稿不存在')
    root = storage.VAULT_DIR.resolve()
    candidates = [root / name]
    if re.match(r'^[0-9a-fA-F]{64}_', name):
        candidates.append(root / name[:2].lower() / name)
    for candidate in candidates:
        path = candidate.resolve()
        if path.is_relative_to(root) and path.is_file():
            return path
    raise HTTPException(404, '原稿不存在')


def display_name(name: str) -> str:
    return re.sub(r'^[0-9a-fA-F]{64}_(?:[0-9a-fA-F]{32}_|[0-9a-fA-F]{8}-[0-9a-fA-F-]{27,28}_)?', '', name)


def download_link(name: str) -> str:
    return '/api/vault/download/' + quote(name, safe='')


def page(name: str, body: str) -> HTMLResponse:
    title = escape(display_name(name))
    html = f'''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{title}</title><style>
*{{box-sizing:border-box}}body{{margin:0;font:14px system-ui,sans-serif;background:#f3f5f7;color:#252c35}}header{{position:sticky;top:0;z-index:2;display:flex;align-items:center;justify-content:space-between;gap:16px;padding:12px 20px;background:white;border-bottom:1px solid #ddd}}header strong{{overflow-wrap:anywhere}}a{{color:#1677ff;white-space:nowrap}}main{{padding:16px;overflow:auto}}table{{border-collapse:collapse;width:auto;min-width:100%;font-size:13px;background:white}}td,th{{border:1px solid #d9d9d9;padding:6px 10px;min-width:44px;vertical-align:middle;white-space:pre-wrap;word-break:break-word}}td:not([colspan]),th:not([colspan]){{max-width:320px}}.numeric{{text-align:right;font-variant-numeric:tabular-nums}}th{{background:#f4f5f7}}.sheet{{margin-bottom:24px;overflow:auto}}.sheet h2{{font-size:15px}}.tabs{{display:flex;gap:12px;flex-wrap:wrap;margin-bottom:12px}}.paper{{max-width:850px;min-height:80vh;margin:auto;padding:42px;background:white;box-shadow:0 2px 8px #0002;overflow:auto}}.paper p{{white-space:pre-wrap}}
</style></head><body><header><strong>{title}</strong><a href="{download_link(name)}">下载原文件</a></header><main>{body}</main></body></html>'''
    return HTMLResponse(html, headers={'Content-Security-Policy': "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'", 'X-Content-Type-Options': 'nosniff'})


def cell(value):
    if isinstance(value, (date, datetime)):
        value = value.strftime('%Y-%m-%d')
    return escape(str(value)) if value is not None else ''


def table(rows):
    return '<table>' + ''.join('<tr>' + ''.join(render_cell(v, i == 0) for v in row) + '</tr>' for i, row in enumerate(rows)) + '</table>'


def trim_rows(rows):
    occupied = [(r, c) for r, row in enumerate(rows) for c, value in enumerate(row) if value not in (None, '')]
    if not occupied:
        return []
    first_row, last_row = min(r for r, _ in occupied), max(r for r, _ in occupied)
    first_col, last_col = min(c for _, c in occupied), max(c for _, c in occupied)
    return [row[first_col:last_col + 1] for row in rows[first_row:last_row + 1]]


def render_cell(value, header=False, colspan=1, rowspan=1):
    tag = 'th' if header else 'td'
    attrs = (f' colspan="{colspan}"' if colspan > 1 else '') + (f' rowspan="{rowspan}"' if rowspan > 1 else '')
    if isinstance(value, (int, float, Decimal)) and not isinstance(value, bool):
        attrs += ' class="numeric"'
    return f'<{tag}{attrs}>{cell(value)}</{tag}>'


def worksheet_table(ws):
    # Styled empty cells and merged placeholders should not extend the used area.
    occupied = [c for c in ws._cells.values() if c.value not in (None, '')]
    if not occupied:
        return ''
    min_row = min(c.row for c in occupied)
    max_row = max(c.row for c in occupied)
    min_col = min(c.column for c in occupied)
    max_col = max(c.column for c in occupied)
    anchors, covered = {}, set()
    for merged in ws.merged_cells.ranges:
        anchor = ws.cell(merged.min_row, merged.min_col)
        if anchor.value in (None, '') and (merged.max_row < min_row or merged.min_row > max_row or merged.max_col < min_col or merged.min_col > max_col):
            continue
        min_row = min(min_row, merged.min_row)
        min_col = min(min_col, merged.min_col)
        max_row = max(max_row, merged.max_row)
        max_col = max(max_col, merged.max_col)
        anchors[(merged.min_row, merged.min_col)] = (merged.max_col - merged.min_col + 1, merged.max_row - merged.min_row + 1)
        covered.update((r, c) for r in range(merged.min_row, merged.max_row + 1) for c in range(merged.min_col, merged.max_col + 1) if (r, c) != (merged.min_row, merged.min_col))
    rows = []
    for r in range(min_row, max_row + 1):
        cells = []
        for c in range(min_col, max_col + 1):
            if (r, c) not in covered:
                colspan, rowspan = anchors.get((r, c), (1, 1))
                cells.append(render_cell(ws.cell(r, c).value, r == min_row, colspan, rowspan))
        rows.append('<tr>' + ''.join(cells) + '</tr>')
    return '<table>' + ''.join(rows) + '</table>'


def excel(path: Path):
    sheets = []
    if path.suffix.lower() == '.xlsx':
        wb = load_workbook(path, data_only=True)
        try:
            for ws in wb.worksheets:
                rendered = worksheet_table(ws)
                if rendered:
                    sheets.append((ws.title, rendered))
        finally:
            wb.close()
    elif path.suffix.lower() == '.xls':
        import xlrd
        wb = xlrd.open_workbook(path)
        for ws in wb.sheets():
            rows = trim_rows([ws.row_values(i) for i in range(ws.nrows)])
            if rows:
                sheets.append((ws.name, table(rows)))
    else:
        raw = path.read_bytes()
        try:
            text = raw.decode('utf-8-sig')
        except UnicodeDecodeError:
            text = raw.decode('gb18030')
        rows = trim_rows(list(csv.reader(text.splitlines())))
        if rows:
            sheets.append(('数据', table(rows)))
    tabs = '<nav class="tabs">' + ''.join(f'<a href="#sheet-{i}">{cell(name)}</a>' for i, (name, _) in enumerate(sheets)) + '</nav>'
    return tabs + ''.join(f'<section class="sheet" id="sheet-{i}"><h2>{cell(name)}</h2>{rendered}</section>' for i, (name, rendered) in enumerate(sheets)) if sheets else '没有可显示的表格数据'


def word(path: Path):
    doc = Document(path)
    blocks = []
    for element in doc.element.body.iterchildren():
        if element.tag.endswith('}p'):
            blocks.append('<p>' + cell(Paragraph(element, doc).text) + '</p>')
        elif element.tag.endswith('}tbl'):
            blocks.append(table([[c.text for c in row.cells] for row in Table(element, doc).rows]))
    return '<article class="paper">' + ''.join(blocks) + '</article>'


@router.get('/preview-excel/{stored_filename}')
def preview_excel(stored_filename: str):
    path = find_file(stored_filename)
    if path.suffix.lower() not in {'.xlsx', '.xlsm'}:
        raise HTTPException(415, '该格式暂不支持快速预览，请下载原文件查看')
    try:
        wb = load_workbook(path, data_only=True, read_only=True)
        try:
            sheets = []
            for ws in wb.worksheets:
                total_rows = ws.max_row or 0
                total_columns = ws.max_column or 0
                rows = [[v.strftime('%Y-%m-%d %H:%M:%S') if isinstance(v, datetime) and v.time() != datetime.min.time() else v.strftime('%Y-%m-%d') if isinstance(v, (date, datetime)) else '' if v is None else str(v) for v in row] for row in ws.iter_rows(min_row=1, max_row=min(total_rows, 300), max_col=min(total_columns, 30), values_only=True)] if total_rows and total_columns else []
                sheets.append({'name': ws.title, 'total_rows': total_rows, 'truncated': total_rows > 300 or total_columns > 30, 'rows': rows})
            return {'filename': display_name(stored_filename), 'sheets': sheets}
        finally:
            wb.close()
    except Exception:
        raise HTTPException(422, '表格无法预览，请下载原文件查看')


@router.get('/download/{stored_filename}')
def download(stored_filename: str):
    path = find_file(stored_filename)
    return FileResponse(path, filename=display_name(stored_filename), content_disposition_type='attachment', headers={'X-Content-Type-Options': 'nosniff'})


@router.get('/view/{stored_filename}')
def view(stored_filename: str):
    path = find_file(stored_filename)
    suffix = path.suffix.lower()
    if suffix in {'.png', '.jpg', '.jpeg', '.webp', '.gif', '.pdf'}:
        return FileResponse(path, media_type=mimetypes.guess_type(path.name)[0] or 'application/octet-stream', filename=display_name(stored_filename), content_disposition_type='inline', headers={'X-Content-Type-Options': 'nosniff'})
    try:
        if suffix in {'.xlsx', '.xls', '.csv'}:
            return page(stored_filename, excel(path))
        if suffix == '.docx':
            return page(stored_filename, word(path))
    except Exception:
        return page(stored_filename, '<p>文件无法在线预览，请下载原文件查看。</p>')
    return page(stored_filename, '<p>此文件格式暂不支持在线预览，请下载原文件查看。</p>')
