from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Literal, Optional
from uuid import uuid4
from pathlib import Path
from contextlib import ExitStack
import unicodedata
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field, field_validator, ValidationError
from filelock import FileLock
from ..core import storage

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
        keys = [key(item) for item in candidates]
        if len(keys) != len(set(keys)):
            raise HTTPException(409, '修改后存在相同物料，请调整修改内容')
        count = sum(item['id'] in ids for item in data['items']) if values else 0
        data['items'] = candidates
        storage.write_json(path, data)
    return {'updated_count': count}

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
        values = body.model_dump(exclude_none=True)
        if 'name' in values and not values['name'].strip():
            raise HTTPException(422, '分项名称不能为空')
        if 'labor_unit_price' in values:
            values['labor_unit_price'] = money(values['labor_unit_price'])
        candidate = {**item, **values}
        if any(x['id'] != item_id and key(x) == key(candidate) for x in data['items']):
            raise HTTPException(409, '已存在相同物料，请在已有物料中追加报价')
        item.update(values)
        storage.write_json(path, data)
        return item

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
def summary(project_id: str, scope: Literal['project', 'all'] = 'project', compare_mode: Literal['latest', 'lowest'] = 'latest', top_n: int = Query(3, ge=1, le=100), province: str = '', city: str = ''):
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
            comparisons.append({'supplier': supplier, 'latest_quote': history[0], 'lowest_quote': lowest, 'history_count': len(history), 'active_quote': history[0] if compare_mode == 'latest' else lowest})
        comparisons.sort(key=lambda x: (Decimal(x['active_quote']['tax_included_price']), x['supplier']))
        for rank, comparison in enumerate(comparisons, 1):
            comparison['rank'] = rank
        minimum = comparisons[0]['active_quote'] if comparisons else None
        item.update(supplier_quotes=comparisons, top_suppliers=[{**c['active_quote'], 'rank': c['rank']} for c in comparisons[:top_n]], min_price=minimum['tax_included_price'] if minimum else '', min_supplier=minimum['supplier'] if minimum else '', total_cost_tax_included=money(Decimal(minimum['tax_included_price']) + Decimal(item['labor_unit_price'])) if minimum else '')
        item['quotes'].sort(key=lambda q: (q['inquired_at'], q['created_at']), reverse=True)
        rows.append(item)
    return {'kpi': {'total_items': len(rows), 'total_suppliers': len(supplier_info), 'total_quotes': count, 'latest_inquired_at': max(dates, default='')}, 'categories': sorted({r['category'] for r in rows if r['category']}), 'suppliers': [{'name': name, 'province': q['province'], 'city': q['city']} for name, q in sorted(supplier_info.items())], 'inquirers': sorted(inquirers), 'rows': rows}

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
