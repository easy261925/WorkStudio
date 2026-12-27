from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Literal, Optional
from uuid import uuid4
from pathlib import Path
from contextlib import ExitStack
from tempfile import TemporaryDirectory
from urllib.parse import quote as urlquote
import unicodedata
import re
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field, field_validator, ValidationError
from filelock import FileLock
from ..core import storage
from ..core.audit import add_log
from ..core.vault import Vault, safe_name
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

router = APIRouter()
KEYS = ('category', 'name', 'spec', 'special_attr', 'unit')

def money(value):
    try:
        n = Decimal(str(value))
        if not n.is_finite() or n < 0 or n > Decimal('1e18'):
            raise ValueError()
        return format(n.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP), 'f')
    except (InvalidOperation, ValueError):
        raise HTTPException(422, '请输入有效的非负金额或税率')

class Quote(BaseModel):
    supplier: str = Field(min_length=1)
    province: str = ''
    city: str = ''
    phone: str = ''
    address: str = ''
    tax_id: str = ''
    bank_name: str = ''
    bank_account: str = ''
    lead_time: str = ''
    brand_region: str = ''
    price: str
    is_tax_included: bool = True
    tax_rate: str = '13'
    inquirer: str = ''
    inquired_at: date = Field(default_factory=date.today)
    remark: str = ''
    source_file: str = ''
    sha256: str = ''

    @field_validator('supplier')
    @classmethod
    def required_supplier(cls, value):
        if not value.strip():
            raise ValueError('报价公司不能为空')
        return value.strip()

    @field_validator('price', 'tax_rate')
    @classmethod
    def numeric(cls, value):
        money(value)
        return value

class Item(BaseModel):
    category: str = ''
    name: str = Field(min_length=1)
    spec: str = ''
    special_attr: str = ''
    unit: str = ''
    labor_unit_price: str = '0.00'
    quote: Optional[Quote] = None

class ItemPatch(BaseModel):
    category: Optional[str] = None
    name: Optional[str] = None
    spec: Optional[str] = None
    special_attr: Optional[str] = None
    unit: Optional[str] = None
    labor_unit_price: Optional[str] = None
    merge_if_exists: bool = False

def path_for(pid):
    pid = storage.resolve_project_id(pid)
    if not pid or pid in ('.', '..') or '/' in pid or chr(92) in pid:
        raise HTTPException(422, '项目标识无效')
    path = storage.PROJECTS_DIR / pid / 'material_limits.json'
    path.parent.mkdir(parents=True, exist_ok=True)
    return path

def load(path):
    return storage.read_json(path, {'items': []})

def key(item):
    return tuple(' '.join(unicodedata.normalize('NFKC', item.get(k, '')).split()).casefold() for k in KEYS)

def find(data, item_id):
    item = next((x for x in data['items'] if x['id'] == item_id), None)
    if not item:
        raise HTTPException(404, '物料不存在')
    return item

def merge_quotes(target, source):
    quotes = target.setdefault('quotes', [])
    known_ids = {quote.get('id') for quote in quotes if quote.get('id')}
    for quote in source.get('quotes', []):
        quote_id = quote.get('id')
        if not quote_id or quote_id not in known_ids:
            quotes.append(quote)
            if quote_id:
                known_ids.add(quote_id)

def make_quote(model):
    q = model.model_dump(mode='json')
    original = Decimal(q['price'])
    q['price'] = format(original, 'f')
    q['tax_rate'] = format(Decimal(q['tax_rate']), 'f')
    q['tax_included_price'] = money(original * (1 + Decimal(q['tax_rate']) / 100)) if not q['is_tax_included'] else q['price']
    q.update(id=str(uuid4()), created_at=datetime.now(timezone.utc).isoformat())
    return q

def save_supplier(q, update_region=False):
    path = storage.DATA_ROOT / 'suppliers.json'
    path.parent.mkdir(parents=True, exist_ok=True)
    with FileLock(str(path) + '.transaction.lock'):
        data = storage.read_json(path, {})
        info = data.setdefault(q['supplier'], {})
        for k in ('province', 'city', 'brand_region', 'phone', 'address', 'tax_id', 'bank_name', 'bank_account'):
            if q.get(k) or (update_region and k in ('province', 'city')): info[k] = q.get(k, '')
            else: info.setdefault(k, '')
        data[q['supplier']]['updated_at'] = q['created_at']
        storage.write_json(path, data)

@router.get('/material-limits/suppliers')
def suppliers():
    storage.DATA_ROOT.mkdir(parents=True, exist_ok=True)
    return [{'name': name, **info} for name, info in storage.read_json(storage.DATA_ROOT / 'suppliers.json', {}).items()]

class CategoryCreate(BaseModel):
    name: str

class CategoryRename(BaseModel):
    old_name: str
    new_name: str

def category_path():
    storage.DATA_ROOT.mkdir(parents=True, exist_ok=True)
    return storage.DATA_ROOT / 'material_categories.json'

def ensure_categories_registered(categories: list[str]):
    path = category_path()
    with FileLock(str(path) + '.transaction.lock'):
        names = storage.read_json(path, []) or []
        updated = list(dict.fromkeys(name.strip() for name in names if isinstance(name, str) and name.strip()))
        for category in categories:
            name = category.strip() if isinstance(category, str) else ''
            if name and name not in updated:
                updated.append(name)
        if updated != names:
            storage.write_json(path, updated)

def category_names(paths):
    names = list(storage.read_json(category_path(), []) or [])
    for path in paths:
        for item in load(path)['items']:
            name = item.get('category', '')
            if name and name not in names:
                names.append(name)
    return names

def category_paths():
    return sorted(storage.PROJECTS_DIR.glob('*/material_limits.json'))

@router.get('/material-limits/categories')
def categories(project_id: str = ''):
    paths = category_paths()
    pid = storage.resolve_project_id(project_id) if project_id else ''
    names = category_names(paths)
    counts = {}
    if pid:
        for item in load(path_for(pid))['items']:
            name = item.get('category', '')
            counts[name] = counts.get(name, 0) + 1
    totals = {}
    for item_path in paths:
        for item in load(item_path)['items']:
            name = item.get('category', '')
            totals[name] = totals.get(name, 0) + 1
    return [{'name': name, 'count': counts.get(name, 0), 'total_count': totals.get(name, 0)} for name in names]

@router.post('/material-limits/categories')
def create_category(body: CategoryCreate):
    name = body.name.strip()
    if not name:
        raise HTTPException(422, '分类名称不能为空')
    path = category_path()
    with FileLock(str(path) + '.transaction.lock'):
        if name in category_names(category_paths()):
            raise HTTPException(409, '分类已存在')
        names = storage.read_json(path, []) or []
        names.append(name)
        storage.write_json(path, names)
    return {'name': name}

def change_category(old, new):
    path = category_path()
    with FileLock(str(path) + '.transaction.lock'):
        paths = category_paths()
        with ExitStack() as locks:
            for item_path in paths:
                locks.enter_context(FileLock(str(item_path) + '.transaction.lock'))
            names = category_names(paths)
            if old not in names:
                raise HTTPException(404, '分类不存在')
            if new and new != old and new in names:
                raise HTTPException(409, '分类已存在')
            if old == new:
                return 0
            changes, count = [], 0
            for item_path in paths:
                data = load(item_path)
                affected = 0
                for item in data['items']:
                    if item.get('category') == old:
                        item['category'] = new
                        affected += 1
                keys = [key(item) for item in data['items']]
                if affected and len(keys) != len(set(keys)):
                    raise HTTPException(409, '操作后存在相同物料，请先处理重复物料')
                if affected:
                    changes.append((item_path, data))
                    count += affected
            custom = storage.read_json(path, []) or []
            custom = [new if name == old and new else name for name in custom if name != old or new]
            if new and new not in custom:
                custom.append(new)
            for item_path, data in changes:
                storage.write_json(item_path, data)
            storage.write_json(path, custom)
            return count

@router.patch('/material-limits/categories')
def rename_category(body: CategoryRename):
    old, new = body.old_name.strip(), body.new_name.strip()
    if not old or not new:
        raise HTTPException(422, '分类名称不能为空')
    return {'updated_count': change_category(old, new)}

@router.delete('/material-limits/categories/{name}')
def delete_category(name: str):
    return {'updated_count': change_category(name.strip(), '')}

@router.post('/projects/{project_id}/material-limits/items')
def create(project_id: str, body: Item):
    path = path_for(project_id)
    with FileLock(str(path) + '.transaction.lock'):
        data = load(path)
        value = body.model_dump(exclude={'quote'})
        value['category'] = value['category'].strip()
        if not value['name'].strip():
            raise HTTPException(422, '分项名称不能为空')
        value['labor_unit_price'] = money(value['labor_unit_price'])
        item = next((x for x in data['items'] if key(x) == key(value)), None)
        if item is None:
            item = dict(value, id=str(uuid4()), quotes=[])
            data['items'].append(item)
        if body.quote:
            q = make_quote(body.quote)
            item['quotes'].append(q)
            save_supplier(q)
        storage.write_json(path, data)
    ensure_categories_registered([item.get('category', '')])
    return item

class BatchItems(BaseModel):
    item_ids: list[str]

class BatchUpdate(BatchItems):
    category: Optional[str] = None
    unit: Optional[str] = None
    labor_unit_price: Optional[str] = None

@router.post('/projects/{project_id}/material-limits/items/batch-update')
def batch_update(project_id: str, body: BatchUpdate):
    values = {k: v.strip() for k, v in body.model_dump(exclude={'item_ids'}, exclude_none=True).items() if v.strip()}
    if 'labor_unit_price' in values:
        values['labor_unit_price'] = money(values['labor_unit_price'])
    path = path_for(project_id)
    with FileLock(str(path) + '.transaction.lock'):
        data = load(path)
        ids = set(body.item_ids)
        candidates = [{**item, **values} if item['id'] in ids else item for item in data['items']]
        count = sum(item['id'] in ids for item in data['items']) if values else 0
        changed_keys = {key(item) for item in candidates if item['id'] in ids} if values else set()
        merged = 0
        first_by_key = {}
        kept = []
        for candidate in candidates:
            candidate_key = key(candidate)
            if candidate_key in changed_keys and candidate_key in first_by_key:
                merge_quotes(first_by_key[candidate_key], candidate)
                merged += 1
            else:
                kept.append(candidate)
                if candidate_key in changed_keys:
                    first_by_key[candidate_key] = candidate
        data['items'] = kept
        storage.write_json(path, data)
    if count and 'category' in values:
        ensure_categories_registered([values['category']])
    return {'updated_count': count, 'merged_count': merged}

@router.post('/projects/{project_id}/material-limits/items/batch-delete')
def batch_delete(project_id: str, body: BatchItems):
    path = path_for(project_id)
    with FileLock(str(path) + '.transaction.lock'):
        data = load(path)
        ids = set(body.item_ids)
        remaining = [item for item in data['items'] if item['id'] not in ids]
        count = len(data['items']) - len(remaining)
        data['items'] = remaining
        storage.write_json(path, data)
    return {'deleted_count': count}

@router.patch('/projects/{project_id}/material-limits/items/{item_id}')
def edit(project_id: str, item_id: str, body: ItemPatch):
    path = path_for(project_id)
    with FileLock(str(path) + '.transaction.lock'):
        data = load(path)
        item = find(data, item_id)
        values = body.model_dump(exclude_none=True, exclude={'merge_if_exists'})
        if 'category' in values:
            values['category'] = values['category'].strip()
        if 'name' in values and not values['name'].strip():
            raise HTTPException(422, '分项名称不能为空')
        if 'labor_unit_price' in values:
            values['labor_unit_price'] = money(values['labor_unit_price'])
        candidate = {**item, **values}
        target = next((x for x in data['items'] if x['id'] != item_id and key(x) == key(candidate)), None)
        if target:
            if not body.merge_if_exists:
                raise HTTPException(409, {'code': 'DUPLICATE_ITEM', 'message': '已存在相同物料，是否将当前物料的报价合并到已有物料中？', 'target_item_id': target['id'], 'source_quote_count': len(item.get('quotes', []))})
            source_quote_count = len(item.get('quotes', []))
            merge_quotes(target, item)
            if 'labor_unit_price' in values and Decimal(values['labor_unit_price']) > 0 and Decimal(str(target.get('labor_unit_price') or '0')) == 0:
                target['labor_unit_price'] = values['labor_unit_price']
            data['items'].remove(item)
            result = {'merged': True, 'item': target, 'merged_quotes': source_quote_count}
        else:
            item.update(values)
            result = item
        storage.write_json(path, data)
    if 'category' in values:
        ensure_categories_registered([values['category']])
    return result

@router.delete('/projects/{project_id}/material-limits/items/{item_id}')
def delete_item(project_id: str, item_id: str):
    path = path_for(project_id)
    with FileLock(str(path) + '.transaction.lock'):
        data = load(path)
        data['items'].remove(find(data, item_id))
        storage.write_json(path, data)
    return {'ok': True}

@router.post('/projects/{project_id}/material-limits/items/{item_id}/quotes')
def append_quote(project_id: str, item_id: str, body: Quote):
    path = path_for(project_id)
    with FileLock(str(path) + '.transaction.lock'):
        data = load(path)
        item = find(data, item_id)
        q = make_quote(body)
        item['quotes'].append(q)
        save_supplier(q)
        storage.write_json(path, data)
        return q

class QuotePatch(BaseModel):
    supplier: Optional[str] = None
    province: Optional[str] = None
    city: Optional[str] = None
    brand_region: Optional[str] = None
    price: Optional[str] = None
    is_tax_included: Optional[bool] = None
    tax_rate: Optional[str] = None
    lead_time: Optional[str] = None
    inquirer: Optional[str] = None
    inquired_at: Optional[date] = None
    remark: Optional[str] = None

@router.patch('/projects/{project_id}/material-limits/items/{item_id}/quotes/{quote_id}')
def edit_quote(project_id: str, item_id: str, quote_id: str, body: QuotePatch):
    path = path_for(project_id)
    with FileLock(str(path) + '.transaction.lock'):
        data = load(path)
        item = find(data, item_id)
        original = next((q for q in item.get('quotes', []) if q['id'] == quote_id), None)
        if original is None:
            raise HTTPException(404, '报价记录不存在')
        try:
            model = Quote(**{**original, **body.model_dump(exclude_none=True)})
        except ValidationError:
            raise HTTPException(422, '报价信息无效')
        calculated = make_quote(model)
        calculated.update(id=original['id'], created_at=original['created_at'], source_file=original.get('source_file', ''), sha256=original.get('sha256', ''), updated_at=datetime.now(timezone.utc).isoformat())
        original.update(calculated)
        save_supplier(original, update_region=True)
        storage.write_json(path, data)
        return original

@router.delete('/projects/{project_id}/material-limits/items/{item_id}/quotes/{quote_id}')
def delete_quote(project_id: str, item_id: str, quote_id: str):
    path = path_for(project_id)
    with FileLock(str(path) + '.transaction.lock'):
        data = load(path)
        item = find(data, item_id)
        q = next((q for q in item['quotes'] if q['id'] == quote_id), None)
        if q is None:
            raise HTTPException(404, '报价记录不存在')
        item['quotes'].remove(q)
        storage.write_json(path, data)
    return {'ok': True}

@router.get('/projects/{project_id}/material-limits/summary')
def summary(project_id: str, scope: Literal['project', 'all'] = 'project', compare_mode: Literal['latest', 'lowest'] = 'lowest', top_n: int = Query(3, ge=1, le=100), province: str = '', city: str = ''):
    current = path_for(project_id)
    names = {p['id']: p['name'] for p in storage.ensure_projects_index()}
    paths = sorted(storage.PROJECTS_DIR.glob('*/material_limits.json')) if scope == 'all' else [current]
    paths.sort(key=lambda p: (p != current, p.parent.name))
    merged = {}
    for path in paths:
        pid = path.parent.name
        for item in load(path)['items']:
            k = key(item)
            if k not in merged:
                merged[k] = {**item, 'project_id': pid, 'project_name': names.get(pid, pid), 'quotes': []}
            merged[k]['quotes'].extend({**q, 'item_id': item['id'], 'project_id': pid, 'project_name': names.get(pid, pid)} for q in item.get('quotes', []) if (not province or q.get('province') == province) and (not city or q.get('city') == city))
    rows, supplier_info, inquirers, dates = [], {}, set(), []
    count = 0
    for item in merged.values():
        groups = {}
        for q in item['quotes']:
            groups.setdefault(q['supplier'], []).append(q)
            old = supplier_info.get(q['supplier'])
            if old is None or (q['inquired_at'], q['created_at']) > (old['inquired_at'], old['created_at']):
                supplier_info[q['supplier']] = q
            if q.get('inquirer'):
                inquirers.add(q['inquirer'])
            dates.append(q['inquired_at'])
            count += 1
        comparisons = []
        for supplier, history in groups.items():
            history.sort(key=lambda q: (q['inquired_at'], q['created_at'], q['id']), reverse=True)
            lowest = min(history, key=lambda q: Decimal(q['tax_included_price']))
            difference = Decimal(history[0]['tax_included_price']) - Decimal(lowest['tax_included_price'])
            price_diff = format(difference, 'f') if difference > 0 else ''
            if price_diff and '.' not in price_diff:
                price_diff += '.00'
            elif price_diff and len(price_diff.partition('.')[2]) < 2:
                price_diff += '0'
            comparisons.append({'supplier': supplier, 'latest_quote': history[0], 'min_quote': lowest, 'lowest_quote': lowest, 'is_price_increased': difference > 0, 'price_diff': price_diff, 'history_count': len(history), 'active_quote': history[0] if compare_mode == 'latest' else lowest})
        comparisons.sort(key=lambda x: (Decimal(x['active_quote']['tax_included_price']), x['supplier']))
        for rank, comparison in enumerate(comparisons, 1):
            comparison['rank'] = rank
        minimum = comparisons[0]['active_quote'] if comparisons else None
        item.update(supplier_quotes=comparisons, top_suppliers=[{**c['active_quote'], 'rank': c['rank']} for c in comparisons[:top_n]], min_price=minimum['tax_included_price'] if minimum else '', min_supplier=minimum['supplier'] if minimum else '', total_cost_tax_included=money(Decimal(minimum['tax_included_price']) + Decimal(item['labor_unit_price'])) if minimum else '')
        item['quotes'].sort(key=lambda q: (q['inquired_at'], q['created_at']), reverse=True)
        rows.append(item)
    return {'kpi': {'total_items': len(rows), 'total_suppliers': len(supplier_info), 'total_quotes': count, 'latest_inquired_at': max(dates, default='')}, 'categories': sorted({r['category'] for r in rows if r['category']}), 'suppliers': [{'name': name, 'province': q['province'], 'city': q['city']} for name, q in sorted(supplier_info.items())], 'inquirers': sorted(inquirers), 'rows': rows}

@router.post('/projects/{project_id}/material-limits/export')
def export_material_limits(project_id: str):
    path = path_for(project_id)
    pid = path.parent.name
    project = next((p for p in storage.ensure_projects_index() if p.get('id') == pid), None)
    project_name = (project or {}).get('name') or pid
    safe_project = safe_name(project_name).replace('..', '_').rstrip(' .') or '未指定'
    filename = f'{safe_project}-材料限定表-{date.today():%Y%m%d}.xlsx'
    with FileLock(str(path) + '.transaction.lock'):
        items = load(path)['items']
    suppliers = sorted({q['supplier'] for item in items for q in item.get('quotes', []) if q.get('supplier')})
    workbook = Workbook()
    workbook.remove(workbook.active)
    groups = {}
    for item in items:
        groups.setdefault(str(item.get('category') or '').strip() or '未分类', []).append(item)
    if not groups:
        groups['材料限定表'] = []
    used_names = set()
    thin = Side(style='thin', color='000000')
    outer = Side(style='medium', color='1F4E78')
    for category, group in groups.items():
        base_name = re.sub(r'[\\/?*\[\]:\x00-\x1f]', '_', category).strip().strip("'")[:31] or '未分类'
        name, number = base_name, 1
        while name.casefold() in used_names:
            suffix = f' ({number})'
            name = base_name[:31-len(suffix)] + suffix
            number += 1
        used_names.add(name.casefold())
        sheet = workbook.create_sheet(name)
        group_suppliers = sorted({q['supplier'] for item in group for q in item.get('quotes', []) if q.get('supplier')})
        last_col = 7 + len(group_suppliers)
        last_row = 3 + len(group)
        labor_col = get_column_letter(6 + len(group_suppliers))
        sheet.merge_cells(start_row=1, start_column=1, end_row=1, end_column=last_col)
        sheet.cell(1, 1, '公司成本测算限定表')
        headings = ['序号', '分项名称', '规格', '单位', '材料采购最低价', *group_suppliers, '劳务单价', '成本合价（含税）']
        for col, heading in enumerate(headings, 1):
            cell = sheet.cell(2, col, heading)
            cell.data_type = 's'
        sheet.cell(3, 1, '品牌/地区')
        for col, supplier in enumerate(group_suppliers, 6):
            history = sorted((q for item in group for q in item.get('quotes', []) if q.get('supplier') == supplier),
                             key=lambda q: (q.get('inquired_at', ''), q.get('created_at', ''), q.get('id', '')), reverse=True)
            brand = next((str(q.get('brand_region') or '').strip() for q in history if str(q.get('brand_region') or '').strip()), '')
            region = next(('·'.join(str(q.get(k) or '').strip() for k in ('province', 'city') if str(q.get(k) or '').strip()) for q in history if q.get('province') or q.get('city')), '')
            cell = sheet.cell(3, col, brand or region)
            cell.data_type = 's'
        for index, item in enumerate(group, 1):
            row = index + 3
            spec = '  '.join(str(item.get(k) or '').strip() for k in ('spec', 'special_attr') if str(item.get(k) or '').strip())
            for col, value in enumerate([index, item.get('name', ''), spec, item.get('unit', '')], 1):
                cell = sheet.cell(row, col, value)
                if isinstance(value, str):
                    cell.data_type = 's'
            prices = {}
            for q in item.get('quotes', []):
                supplier = q.get('supplier')
                if supplier:
                    price = Decimal(str(q['tax_included_price']))
                    if supplier not in prices or price < prices[supplier]:
                        prices[supplier] = price
            for col, supplier in enumerate(group_suppliers, 6):
                if supplier in prices:
                    sheet.cell(row, col, float(prices[supplier]))
            if group_suppliers:
                supplier_range = f'F{row}:{get_column_letter(5 + len(group_suppliers))}{row}'
                sheet.cell(row, 5, f'=IF(COUNT({supplier_range})>0,MIN({supplier_range}),"")')
            labor = Decimal(str(item.get('labor_unit_price') or '0'))
            if labor > 0:
                sheet.cell(row, 6 + len(group_suppliers), float(labor))
            sheet.cell(row, last_col, f'=IF(AND(E{row}="",{labor_col}{row}=""),"",N(E{row})+N({labor_col}{row}))')
        for row in range(1, last_row + 1):
            sheet.row_dimensions[row].height = 30 if row == 1 else 38 if row == 2 else 22
            for col in range(1, last_col + 1):
                cell = sheet.cell(row, col)
                cell.border = Border(left=outer if col == 1 else thin, right=outer if col == last_col else thin,
                                     top=outer if row == 1 else thin, bottom=outer if row == last_row else thin)
                cell.alignment = Alignment(horizontal='left' if row >= 4 and col == 2 else 'center', vertical='center', wrap_text=row == 2)
                cell.font = Font(name='等线', size=14 if row == 1 else 10, bold=row <= 2 or (row >= 4 and col >= 5), color='FFFFFF' if row <= 2 else '000000')
                if row <= 3:
                    color = '002060' if row == 1 else ('0070C0' if col <= 5 else '2F5597') if row == 2 else 'D9E1F2'
                    cell.fill = PatternFill('solid', fgColor=color)
                if row >= 4 and col >= 5:
                    cell.number_format = '0.00'
        widths = [8, 20, 24, 8, 16, *([18] * len(group_suppliers)), 14, 18]
        for col, width in enumerate(widths, 1):
            sheet.column_dimensions[get_column_letter(col)].width = width
        sheet.freeze_panes = 'A4'
        sheet.sheet_properties.pageSetUpPr.fitToPage = True
        sheet.page_setup.orientation = 'landscape'
        sheet.page_setup.fitToWidth = 1
        sheet.page_setup.fitToHeight = 0
    workbook.calculation.fullCalcOnLoad = True
    workbook.calculation.forceFullCalc = True
    storage.DATA_ROOT.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix='material-export-', dir=storage.DATA_ROOT) as directory:
        export_path = Path(directory) / filename
        workbook.save(export_path)
        archived = Vault(root=storage.VAULT_DIR).archive(export_path, pid)
    stored_filename = Path(archived['vault_path']).name
    add_log(pid, module='material_limits', action='export', status='completed',
            source_file=stored_filename, original_filename=filename, file_name=filename,
            file_sha256=archived['sha256'], vault_path=archived['vault_path'], record_count=len(items),
            summary=f'导出材料限定表（共 {len(items)} 条物料，{len(suppliers)} 家报价公司）')
    encoded = urlquote(stored_filename, safe='')
    return {'filename': filename, 'stored_filename': stored_filename,
            'download_url': f'/api/vault/download/{encoded}', 'view_url': f'/api/vault/view/{encoded}', 'item_count': len(items)}

class ImportPayload(BaseModel):
    phone: str = ''
    address: str = ''
    tax_id: str = ''
    bank_name: str = ''
    bank_account: str = ''
    supplier: str
    province: str = ''
    city: str = ''
    inquirer: str = ''
    inquired_at: date
    is_tax_included: bool = True
    tax_rate: str = '13'
    items: list[dict] = Field(min_length=1)


def approve_import(item, payload):
    # 先验证全部行，再一次性写入，避免后半段校验失败留下半笔入账。
    body = ImportPayload(**payload)
    prepared = []
    for row in body.items:
        material = Item(**{k: row[k] for k in (*KEYS, 'labor_unit_price') if k in row})
        if not material.name.strip():
            raise HTTPException(422, '分项名称不能为空')
        values = material.model_dump(exclude={'quote'})
        values['category'] = values['category'].strip()
        values['labor_unit_price'] = money(values['labor_unit_price'])
        quote = Quote(**{**body.model_dump(exclude={'items'}), 'price': row.get('price', ''), 'brand_region': row.get('brand_region', ''), 'remark': row.get('remark', ''), 'lead_time': row.get('lead_time', ''), 'source_file': item['vault_path'], 'sha256': item['sha256']})
        prepared.append((values, make_quote(quote)))
    path = path_for(item['project_id'])
    with FileLock(str(path) + '.transaction.lock'):
        data = load(path)
        for values, quote in prepared:
            material = next((x for x in data['items'] if key(x) == key(values)), None)
            if material is None:
                material = {**values, 'id': str(uuid4()), 'quotes': []}
                data['items'].append(material)
            material['quotes'].append(quote)
        storage.write_json(path, data)
    ensure_categories_registered([values['category'] for values, _ in prepared])
    save_supplier(prepared[-1][1])
    return len(prepared)


from fastapi import File, Form, UploadFile

@router.post('/projects/{project_id}/material-limits/ingest')
def ingest(project_id: str, file: UploadFile = File(...), model: Optional[str] = Form(None), default_category: str = Form(''), default_supplier: str = Form(''), default_province: str = Form(''), default_city: str = Form(''), default_is_tax_included: bool = Form(True), default_tax_rate: str = Form('13'), inquirer: str = Form(''), inquired_at: Optional[date] = Form(None)):
    from ..parsers import material_limit_parser as parser
    from ..core.vault import Vault
    from ..core.audit import add_log
    pid = path_for(project_id).parent.name
    filename = Path(file.filename or '询价单').name
    if Path(filename).suffix.lower() not in parser.EXTENSIONS:
        raise HTTPException(422, '不支持该询价单格式')
    money(default_tax_rate)
    folder = storage.DATA_ROOT / 'staging'
    folder.mkdir(parents=True, exist_ok=True)
    temp = folder / (uuid4().hex + '_' + filename)
    try:
        with temp.open('wb') as out:
            import shutil
            shutil.copyfileobj(file.file, out)
        archived = Vault(root=storage.VAULT_DIR).archive(temp, pid, default_supplier)
        defaults = {'category': default_category, 'supplier': default_supplier, 'province': default_province, 'city': default_city, 'is_tax_included': default_is_tax_included, 'tax_rate': default_tax_rate, 'inquirer': inquirer, 'inquired_at': (inquired_at or date.today()).isoformat()}
        result = parser.parse(Path(archived['vault_path']), pid, model, defaults)
        item = {'id': uuid4().hex, 'project_id': pid, 'module': 'material_limits', 'status': 'pending', 'file_name': filename, 'source_path': archived['vault_path'], 'defaults': defaults, **archived, **result}
        with FileLock(str(storage.STAGING_FILE) + '.transaction.lock'):
            pending = storage.read_json(storage.STAGING_FILE, [])
            pending.append(item)
            storage.write_json(storage.STAGING_FILE, pending)
        add_log(pid, action='import', module='material_limits', status='pending_review', file_name=filename, file_sha256=archived['sha256'], vault_path=archived['vault_path'], model_used=result['parsed_by_model'], record_count=len(result['payload']['items']), review_id=item['id'], summary='询价单待核验')
        return item
    finally:
        temp.unlink(missing_ok=True)
