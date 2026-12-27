from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4
from typing import Optional
import re
import json
from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from filelock import FileLock
from ..core import storage
from ..core.audit import add_log
from ..core.vault import Vault, safe_name

router = APIRouter()
MONEY = Decimal('0.01')

def pid_for(project_id): return storage.resolve_project_id(project_id)
def data_path(project_id):
    pid = pid_for(project_id)
    if not pid or '/' in pid or chr(92) in pid or pid in ('.','..'): raise HTTPException(422, '项目标识无效')
    path = storage.PROJECTS_DIR / pid / 'material_summary.json'; path.parent.mkdir(parents=True, exist_ok=True); return path
def load_data(path):
    value = storage.read_json(path, {'records': [], 'receipts': []}) or {}
    value.setdefault('records', []); value.setdefault('receipts', []); return value
def dec(value, default='0.00'):
    try: return Decimal(str(value or default).replace(',','')).quantize(MONEY, rounding=ROUND_HALF_UP)
    except Exception: return Decimal(default)
def money(value): return format(dec(value), 'f')
def date_text(value):
    if not value: return ''
    if hasattr(value, 'strftime'): return value.strftime('%Y-%m-%d')
    text = str(value).strip().replace('/', '-')
    return text[:10]
def normalize_record(row, source=None):
    quantity=strict_decimal(row.get('quantity') or '0'); unit_price=strict_decimal(row.get('unit_price') or '0'); raw_total=row.get('total_amount')
    total=dec(raw_total) if raw_total not in (None,'') else (quantity*unit_price).quantize(MONEY, rounding=ROUND_HALF_UP)
    paid=dec(row.get('paid_amount')); status='paid' if paid >= total and total > 0 else ('partial' if paid > 0 else 'unpaid')
    now=datetime.now().isoformat(timespec='seconds')
    return {'id':row.get('id') or uuid4().hex, 'batch_date':date_text(row.get('batch_date')), 'category':str(row.get('category') or '').strip(), 'building':str(row.get('building') or ''), 'area':str(row.get('area') or ''), 'material_name':str(row.get('material_name') or ''), 'unit':str(row.get('unit') or ''), 'spec':str(row.get('spec') or ''), 'quantity':format(quantity,'f') if row.get('quantity') not in (None,'') else '', 'unit_price':format(unit_price,'f') if row.get('unit_price') not in (None,'') else '', 'total_amount':format(total,'f'), 'limit_price':money(row.get('limit_price')), 'supplier':str(row.get('supplier') or ''), 'applicant':str(row.get('applicant') or ''), 'remark':str(row.get('remark') or ''), 'payment_status':str(row.get('payment_status') or status), 'paid_amount':format(paid,'f'), 'paid_at':date_text(row.get('paid_at')), 'receipt_ids':list(row.get('receipt_ids') or []), 'source_file':(source or {}).get('source_file', row.get('source_file','')), 'source_original_name':(source or {}).get('original_filename', row.get('source_original_name','')), 'sha256':(source or {}).get('sha256', row.get('sha256','')), 'created_at':row.get('created_at') or now, 'updated_at':now}
def stats(records, year):
    annual=[r for r in records if r.get('batch_date','').startswith(str(year))]; months=[]
    for month in range(1,13):
        label=f'{year}-{month:02d}'; applied=sum((dec(r['total_amount']) for r in annual if r.get('batch_date','').startswith(label)), Decimal()); paid=sum((dec(r['paid_amount']) for r in annual if (r.get('paid_at') or r.get('batch_date')).startswith(label)), Decimal())
        month_records=[r for r in annual if r.get('batch_date','').startswith(label)]
        counts={'paid_count':0,'partial_count':0,'unpaid_count':0}
        for r in month_records:
            status=r.get('payment_status') or 'unpaid'
            if status=='paid': counts['paid_count']+=1
            elif status=='partial': counts['partial_count']+=1
            else: counts['unpaid_count']+=1
        months.append({'month':month,'month_label':label,'applied_amount':format(applied,'f'),'paid_amount':format(paid,'f'),'unpaid_amount':format(applied-paid,'f'),'record_count':len(month_records),**counts})
    applied=sum((dec(r['total_amount']) for r in annual),Decimal()); paid=sum((dec(r['paid_amount']) for r in annual),Decimal())
    return {'year':year,'annual':{'applied_amount':format(applied,'f'),'paid_amount':format(paid,'f'),'unpaid_amount':format(applied-paid,'f'),'record_count':len(annual)},'monthly':months}

def _clean_model_json(text):
    text = re.sub(r'^```(?:json)?\s*|\s*```$', '', str(text).strip(), flags=re.I)
    match = re.search(r'\{.*\}|\[.*\]', text, flags=re.S)
    return json.loads(match.group(0) if match else text)

def _visual_application(path, model):
    import fitz
    from ..parsers.llm_client import request_model
    images=[]
    if path.suffix.lower()=='.pdf':
        doc=fitz.open(path)
        for page in doc:
            pix=page.get_pixmap(matrix=fitz.Matrix(2,2), alpha=False)
            images.append(("image/png", pix.tobytes('png')))
        doc.close()
    else: images=[('image/png',path.read_bytes())]
    prompt='''你正在识别《材料采购申请单》表格。请逐行提取所有材料明细，严禁跳过行，严禁把“合计”或底部签字栏当材料行。严格区分申请数量、单价、合计金额。只返回 JSON，不要 Markdown。格式：{"header":{"batch_date":"YYYY-MM-DD","area":"","building":"","applicant":"","supplier":""},"items":[{"材料名称":"","单位":"","规格型号":"","申请数量":"","单价":"","合计金额":"","供应商名称":"","使用区域":"","类别":"","备注":""}]}'''
    from ..parsers.vision_parser import default_model_id
    return _clean_model_json(request_model(model or default_model_id(), prompt, '请识别图片中的材料采购申请单。', images))

def _normalize_draft(payload):
    aliases={'material_name':['material_name','材料名称','名称'],'spec':['spec','规格型号','规格'],'quantity':['quantity','申请数量','数量'],'unit_price':['unit_price','单价'],'total_amount':['total_amount','合计金额','合价','金额'],'supplier':['supplier','供应商名称','供应商'],'area':['area','使用区域'],'category':['category','类别'],'unit':['unit','单位'],'remark':['remark','备注']}
    header=payload.get('header') or {}; raw=payload.get('items') or payload.get('records') or payload.get('materials') or payload.get('data') or []
    if isinstance(raw,dict): raw=raw.get('items') or raw.get('records') or []
    items=[]
    for row in raw:
        item={}
        for key,names in aliases.items():
            item[key]=next((row.get(name) for name in names if row.get(name) not in (None,'')), '')
        item['batch_date']=header.get('batch_date') or row.get('batch_date') or ''
        item['building']=header.get('building') or row.get('building') or ''
        item['applicant']=header.get('applicant') or row.get('applicant') or ''
        item['area']=item['area'] or header.get('area',''); item['supplier']=item['supplier'] or header.get('supplier','')
        if item['material_name']:
            item['category']=item['category'] or ''
            if not item['total_amount'] and item['quantity'] not in ('',None) and item['unit_price'] not in ('',None): item['total_amount']=format(dec(item['quantity'])*dec(item['unit_price']),'f')
            items.append(item)
    return header,items

FILTER_KEYS = ('year','month','start_month','end_month','start_date','end_date','category','supplier','payment_status','keyword')

def _filter_records(records, *, year=None, month=None, start_month=None, end_month=None, start_date=None, end_date=None, category=None, supplier=None, payment_status=None, keyword=None):
    year=str(year) if year else None
    if year and not re.fullmatch(r'\d{4}', year): raise HTTPException(422, '年份格式无效')
    if month:
        if not re.fullmatch(r'(?:0?[1-9]|1[0-2])', str(month)): raise HTTPException(422, '月份格式无效')
        month=int(month)
    for value in (start_month, end_month):
        if value and not re.fullmatch(r'\d{4}-(0[1-9]|1[0-2])', str(value)): raise HTTPException(422, '月份格式应为 YYYY-MM')
    if start_month and end_month and start_month > end_month: raise HTTPException(422, '开始月份不能晚于结束月份')
    for value in (start_date, end_date):
        if value:
            try:
                if not isinstance(value,str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', value): raise ValueError()
                date.fromisoformat(value)
            except ValueError: raise HTTPException(422, '日期格式应为 YYYY-MM-DD')
    if start_date and end_date and start_date > end_date: raise HTTPException(422, '开始日期不能晚于结束日期')
    result=[]
    for r in records:
        batch=r.get('batch_date') or ''
        if year and not batch.startswith(year): continue
        if month and (len(batch)<7 or batch[5:7]!=f'{month:02d}'): continue
        if start_month and (len(batch)<7 or batch[:7]<start_month): continue
        if end_month and (len(batch)<7 or batch[:7]>end_month): continue
        if start_date and (len(batch)<10 or batch[:10]<start_date): continue
        if end_date and (len(batch)<10 or batch[:10]>end_date): continue
        if category and r.get('category')!=category: continue
        if supplier and r.get('supplier')!=supplier: continue
        if payment_status and r.get('payment_status')!=payment_status: continue
        if keyword and str(keyword).lower() not in ' '.join(str(r.get(k,'') or '') for k in ('material_name','spec','supplier','area','remark')).lower(): continue
        result.append(r)
    return result

def _filtered_summary(records):
    total=sum((dec(r.get('total_amount')) for r in records),Decimal('0.00'))
    paid=sum((dec(r.get('paid_amount')) for r in records),Decimal('0.00'))
    return {'record_count':len(records),'total_amount':format(total,'.2f'),'paid_amount':format(paid,'.2f'),'unpaid_amount':format(total-paid,'.2f')}

@router.get('/projects/{project_id}/material-summary')
def summary(project_id:str, year:Optional[str]=None, month:Optional[str]=None, category:Optional[str]=None, supplier:Optional[str]=None, payment_status:Optional[str]=None, keyword:Optional[str]=None, start_month:Optional[str]=None, end_month:Optional[str]=None, stats_year:Optional[str]=None, start_date:Optional[str]=None, end_date:Optional[str]=None):
    if stats_year and not re.fullmatch(r'\d{4}', stats_year): raise HTTPException(422, '统计年份格式无效')
    data=load_data(data_path(project_id)); years=sorted({r.get('batch_date','')[:4] for r in data['records'] if r.get('batch_date')}, reverse=True)
    selected=stats_year or year or (years[0] if years else str(date.today().year))
    records=_filter_records(data['records'],year=year,month=month,start_month=start_month,end_month=end_month,start_date=start_date,end_date=end_date,category=category,supplier=supplier,payment_status=payment_status,keyword=keyword)
    return {'records':records,'receipts':data['receipts'],'available_years':years or [str(date.today().year)],'stats':stats(data['records'],selected),'filtered_summary':_filtered_summary(records)}

@router.post('/projects/{project_id}/material-summary/parse-application')
def parse_application(project_id:str, file:UploadFile=File(...), model:Optional[str]=Form(None)):
    raw=file.file.read(); temp=Path(storage.DATA_ROOT/'staging'/f'{uuid4().hex}_{Path(file.filename or "申请单").name}'); temp.parent.mkdir(parents=True,exist_ok=True); temp.write_bytes(raw)
    archived=Vault(root=storage.VAULT_DIR).archive(temp,pid_for(project_id)); items=[]; header={}
    if temp.suffix.lower() in {'.pdf','.png','.jpg','.jpeg','.webp'}:
        try: header,items=_normalize_draft(_visual_application(temp,model))
        except Exception as exc: header,items={},[]
    elif temp.suffix.lower() in {'.xlsx','.xls'}:
        wb=load_workbook(temp,data_only=True,read_only=True); ws=wb.active; rows=list(ws.iter_rows(values_only=True)); wb.close()
        header_keys={'使用单位':'applicant','楼栋':'building','使用区域':'area','采购日期':'batch_date'}; row_index=None; mapping={}
        for i,row in enumerate(rows[:20]):
            for j,value in enumerate(row):
                if str(value or '').strip() in header_keys: header[header_keys[str(value).strip()]]=date_text(row[j+1] if j+1<len(row) else '') if str(value).strip()=='采购日期' else str(row[j+1] if j+1<len(row) else '')
            if any(x in [str(v or '').strip() for v in row] for x in ('材料名称','名称')): row_index=i; mapping={str(v).strip():j for j,v in enumerate(row) if v}
        if row_index is not None:
            for row in rows[row_index+1:]:
                values={k:(row[j] if j<len(row) else '') for k,j in mapping.items()}; name=values.get('材料名称',values.get('名称',''))
                if not name or '合计' in str(name) or '签字' in str(name): continue
                items.append({'material_name':str(name),'unit':str(values.get('单位','') or ''),'spec':str(values.get('规格型号',values.get('规格','')) or ''),'quantity':str(values.get('申请数量',values.get('数量','')) or ''),'unit_price':str(values.get('单价','') or ''),'total_amount':str(values.get('合计金额',values.get('金额','')) or ''),'limit_price':str(values.get('材料限定价','') or ''),'supplier':str(values.get('供应商名称',values.get('供应商','')) or ''),'remark':str(values.get('备注','') or ''),'category':str(values.get('类别','') or '')})
    temp.unlink(missing_ok=True); return {'header':header,'items':items,'source_file':Path(archived['vault_path']).name,'original_filename':file.filename,'sha256':archived['sha256'],'model':model or ''}

@router.post('/projects/{project_id}/material-summary/reparse-application')
def reparse_application(project_id:str, body:dict):
    name=Path(str(body.get('source_file',''))).name
    path=storage.VAULT_DIR / name[:2] / name
    if not path.is_file(): raise HTTPException(404,'原稿不存在')
    header,items=_normalize_draft(_visual_application(path,body.get('model')))
    return {'header':header,'items':items,'source_file':name,'original_filename':name.split('_',1)[-1],'model':body.get('model','')}

@router.post('/projects/{project_id}/material-summary/records/batch')
def batch_records(project_id:str, body:dict):
    path=data_path(project_id); data=load_data(path); source=body.get('source') or {}; rows=[normalize_record({**r,**(body.get('header') or {})},source) for r in body.get('items',[])]; data['records'].extend(rows); storage.write_json(path,data); add_log(pid_for(project_id),module='material_summary',action='import',status='approved',source_file=source.get('source_file',''),original_filename=source.get('original_filename',''),file_sha256=source.get('sha256',''),record_count=len(rows),summary=f"导入材料采购汇总（共 {len(rows)} 条；合计金额：{_filtered_summary(rows)['total_amount']}）"); return {'records':rows,'count':len(rows)}

@router.post('/projects/{project_id}/material-summary/records')
def create_record(project_id:str, body:dict):
    path=data_path(project_id); data=load_data(path); record=normalize_record(body); data['records'].append(record); storage.write_json(path,data); return record
@router.patch('/projects/{project_id}/material-summary/records/{record_id}')
def edit_record(project_id:str,record_id:str,body:dict):
    path=data_path(project_id); data=load_data(path); record=next((r for r in data['records'] if r['id']==record_id),None)
    if not record: raise HTTPException(404,'明细不存在')
    
    merged={**record,**body}
    if 'payment_status' in body:
        status=body['payment_status']; total=dec(merged.get('total_amount'))
        if status not in ('paid','partial','unpaid'): raise HTTPException(422,'支付状态无效')
        if status == 'paid':
            if total <= 0: raise HTTPException(422,'合价必须大于零才能标记为已支付')
            paid=strict_decimal(body['paid_amount']).quantize(MONEY,rounding=ROUND_HALF_UP) if 'paid_amount' in body else total
            merged['paid_amount']=format(paid,'f'); merged['paid_at']=normalize_pay_date(body.get('paid_at') or date.today())
        elif status == 'unpaid': merged['paid_amount']='0.00'; merged['paid_at']=''
        else:
            paid=strict_decimal(body.get('paid_amount') or '0').quantize(MONEY,rounding=ROUND_HALF_UP)
            if not (0 < paid < total): raise HTTPException(422,'部分支付金额必须大于零且小于合价')
            merged['paid_amount']=format(paid,'f'); merged['paid_at']=normalize_pay_date(body.get('paid_at'))
            if not merged['paid_at']: raise HTTPException(422,'请选择支付日期')
    if 'quantity' in body or 'unit_price' in body: merged['total_amount']=''
    record.update(normalize_record(merged))
    if ('quantity' in body or 'unit_price' in body) and body.get('payment_status') != 'paid':
        total=dec(record['total_amount']); paid=dec(record['paid_amount']); record['payment_status']='paid' if total>0 and paid>=total else 'partial' if paid>0 else 'unpaid'
    storage.write_json(path,data); return record
@router.delete('/projects/{project_id}/material-summary/records/{record_id}')
def delete_record(project_id:str,record_id:str):
    path=data_path(project_id); data=load_data(path); data['records']=[r for r in data['records'] if r['id']!=record_id]; storage.write_json(path,data); return {'ok':True}
@router.post('/projects/{project_id}/material-summary/records/batch-payment')
def batch_payment(project_id:str,body:dict):
    path=data_path(project_id); data=load_data(path); status=body.get('payment_status','paid'); paid=body.get('paid_amount');
    for r in data['records']:
        if r['id'] in body.get('record_ids',[]): r['payment_status']=status; r['paid_amount']=money(paid if paid is not None else (r['total_amount'] if status=='paid' else '0')); r['paid_at']=date_text(body.get('paid_at') or date.today())
    storage.write_json(path,data); return {'ok':True}

def strict_decimal(value):
    try:
        number = Decimal(str(value).replace(',', '').strip())
        if not number.is_finite() or number < 0: raise ValueError()
        return number
    except Exception: raise HTTPException(422, '请输入有效的非负数字')

def normalize_pay_date(value):
    value = str(value or '').strip().replace('年','-').replace('月','-').replace('日','').replace('/','-').replace('.','-')
    try: return date.fromisoformat(value).isoformat() if value else ''
    except ValueError: raise HTTPException(422, '付款日期格式无效')

def supplier_key(value):
    value = re.sub(r'[\s（）()，,、.．]', '', str(value or '')).casefold()
    return re.sub(r'(有限责任公司|股份有限公司|有限公司|集团公司|公司)$', '', value)

def match_receipt(data, receipt):
    pay_date = normalize_pay_date(receipt.get('pay_date'))
    supplier = supplier_key(receipt.get('supplier'))
    candidates = sorted([r for r in data['records'] if pay_date and r.get('batch_date') and r['batch_date'] <= pay_date and r.get('payment_status') != 'paid' and dec(r.get('total_amount')) > dec(r.get('paid_amount'))], key=lambda r:(r['batch_date'], r.get('created_at','')), reverse=True)
    matching = [r for r in candidates if supplier and supplier_key(r.get('supplier')) and (supplier in supplier_key(r['supplier']) or supplier_key(r['supplier']) in supplier)]
    blank = [r for r in candidates if not str(r.get('supplier') or '').strip()]
    amount = strict_decimal(receipt.get('amount') or '0').quantize(MONEY, rounding=ROUND_HALF_UP)
    def unpaid(r): return dec(r.get('total_amount')) - dec(r.get('paid_amount'))
    def groups(rows):
        result = {}
        for row in rows: result.setdefault(row['batch_date'], []).append(row)
        return list(result.items())
    hit = []; batch = ''; limited = False
    if amount > 0:
        for pool in (matching, blank):
            for day, rows in groups(pool):
                if sum((unpaid(r) for r in rows), Decimal('0')) == amount:
                    hit, batch = rows, day; break
            if hit: break
        if not hit:
            hit = next(([r] for r in candidates if (r in matching or r in blank) and unpaid(r) == amount), [])
            if hit: batch = hit[0]['batch_date']
        if not hit:
            # Treat each supplier batch as one indivisible unit when combining dates.
            totals = {Decimal('0'): []}
            for day, rows in groups(matching):
                value = sum((unpaid(r) for r in rows), Decimal('0'))
                for subtotal, chosen in list(totals.items()):
                    target = subtotal + value
                    if target <= amount and target not in totals: totals[target] = chosen + rows
                if amount in totals:
                    hit = totals[amount]; break
                if len(totals) > 100000:
                    limited = True; break
    suggested = [r['id'] for r in hit]; selected = set(suggested)
    ordered = hit + [r for r in matching if r['id'] not in selected]
    all_ordered = hit + [r for r in candidates if r['id'] not in selected]
    def enrich(rows): return [{**r, 'unpaid_amount':money(unpaid(r))} for r in rows]
    if hit:
        label = f'{batch} 批次' if batch else '跨批次组合'
        summary = f'已精准匹配 {label}（共 {len(hit)} 条，合计 ¥{amount:.2f}）'
    else:
        summary = '未找到金额完全一致的批次，请手动勾选' if not limited else '组合数量过多，请手动勾选待付明细'
    return {'matched_records':enrich(ordered),'all_unpaid_before_date':enrich(all_ordered),'suggested_record_ids':suggested,'match_summary':summary}

@router.post('/projects/{project_id}/material-summary/records/batch-update')
def batch_update(project_id:str, body:dict):
    path=data_path(project_id); ids=set(body.get('record_ids') or []); updates={k:v for k,v in (body.get('updates') or {}).items() if k in {'batch_date','category','area','spec','unit','unit_price','quantity','supplier','payment_status','paid_at','remark'} and v is not None and str(v).strip()}
    if not ids or not updates: raise HTTPException(422,'请选择明细并填写要修改的字段')
    if 'batch_date' in updates:
        try:
            value=str(updates['batch_date']).strip()
            if not re.fullmatch(r'\d{4}-\d{2}-\d{2}',value): raise ValueError()
            updates['batch_date']=date.fromisoformat(value).isoformat()
        except ValueError: raise HTTPException(422,'申请批次日期格式应为 YYYY-MM-DD')
    for k in ('quantity','unit_price'):
        if k in updates: updates[k]=format(strict_decimal(updates[k]),'f')
    if 'payment_status' in updates and updates['payment_status'] not in ('paid','unpaid'): raise HTTPException(422,'支付状态无效')
    with FileLock(str(path)+'.transaction.lock'):
        data=load_data(path); rows=[r for r in data['records'] if r['id'] in ids]
        if len(rows)!=len(ids): raise HTTPException(404,'部分材料明细不存在')
        for r in rows:
            r.update(updates)
            if 'quantity' in updates or 'unit_price' in updates:
                r['total_amount']=format((strict_decimal(r.get('quantity') or '0')*strict_decimal(r.get('unit_price') or '0')).quantize(MONEY,rounding=ROUND_HALF_UP),'f')
            if updates.get('payment_status')=='paid': r['paid_amount']=r['total_amount']; r['paid_at']=date_text(updates.get('paid_at') or date.today())
            elif updates.get('payment_status')=='unpaid': r['paid_amount']='0.00'; r['paid_at']=''
            elif 'quantity' in updates or 'unit_price' in updates:
                total=dec(r['total_amount']); paid=dec(r.get('paid_amount')); r['payment_status']='paid' if total>0 and paid>=total else 'partial' if paid>0 else 'unpaid'
            r['updated_at']=datetime.now().isoformat(timespec='seconds')
        storage.write_json(path,data)
    return {'updated_count':len(rows),'stats':stats(data['records'],str(body.get('year') or date.today().year))}

@router.post('/projects/{project_id}/material-summary/records/batch-delete')
def batch_delete(project_id:str, body:dict):
    path=data_path(project_id); ids=set(body.get('record_ids') or [])
    if not ids: raise HTTPException(422,'请选择材料明细')
    with FileLock(str(path)+'.transaction.lock'):
        data=load_data(path); count=len(data['records']); data['records']=[r for r in data['records'] if r['id'] not in ids]; storage.write_json(path,data)
    return {'deleted_count':count-len(data['records'])}

def receipt_source(file):
    from ..routers.drawings import archive
    import io
    suffix=Path(file.filename or '').suffix.lower()
    if suffix not in {'.pdf','.png','.jpg','.jpeg','.webp'}: raise HTTPException(422,'请选择图片或 PDF 文件')
    raw=file.file.read()
    try:
        if suffix=='.pdf':
            import fitz
            with fitz.open(stream=raw,filetype='pdf') as doc:
                if not len(doc): raise ValueError()
        else:
            from PIL import Image
            with Image.open(io.BytesIO(raw)) as image: image.verify()
    except Exception as exc: raise HTTPException(422,'文件无法读取') from exc
    name,digest=archive(raw,file.filename or '回执'+suffix)
    return {'source_file':name,'original_filename':file.filename or '', 'sha256':digest}

def receipt_vision(path,model):
    import fitz
    from ..parsers.llm_client import request_model
    text=''; images=[]
    if path.suffix.lower()=='.pdf':
        with fitz.open(path) as doc:
            text='\n'.join(page.get_text() for page in doc)
            images=[('image/png',doc[0].get_pixmap(matrix=fitz.Matrix(2,2),alpha=False).tobytes('png'))]
    else:
        import io
        from PIL import Image
        out=io.BytesIO()
        with Image.open(path) as im: im.convert('RGB').save(out,format='PNG')
        images=[('image/png',out.getvalue())]
    prompt='识别银行电子回执单，只依据原稿，缺失字段为空字符串，仅返回 JSON：pay_date（付款日期 YYYY-MM-DD）、receipt_no（凭证号或交易流水号）、amount（小写金额数字字符串）、supplier（收款方户名）、payer（付款方户名）、remark（用途或摘要）。'
    from ..parsers.vision_parser import default_model_id
    try: result=_clean_model_json(request_model(model or default_model_id(),prompt,text or '请识别电子回执。',images))
    except Exception as exc: raise HTTPException(502, f'回执识别失败：{exc}') from exc
    if not isinstance(result,dict): raise HTTPException(502,'模型返回的回执格式无效')
    result={k:str(result.get(k) or '').strip() for k in ('pay_date','receipt_no','amount','supplier','payer','remark')}
    result['pay_date']=normalize_pay_date(result['pay_date'])
    if result['amount']: result['amount']=format(strict_decimal(result['amount']).quantize(MONEY,rounding=ROUND_HALF_UP),'f')
    return result

@router.post('/projects/{project_id}/material-summary/receipts/upload')
def upload_receipt(project_id:str,file:UploadFile=File(...)):
    data_path(project_id); source=receipt_source(file)
    pending=storage.STAGING_FILE; pending.parent.mkdir(parents=True,exist_ok=True)
    review_id=uuid4().hex
    with FileLock(str(pending)+'.transaction.lock'):
        queue=storage.read_json(pending,[]) or []; queue.append({'id':review_id,'project_id':pid_for(project_id),'module':'material_summary_receipt','status':'pending','payload':source}); storage.write_json(pending,queue)
    add_log(pid_for(project_id),module='material_summary',action='receipt_upload',status='pending_review',source_file=source['source_file'],original_filename=source['original_filename'],file_sha256=source['sha256'],review_id=review_id,summary='电子回执待核验')
    return {**source,'review_id':review_id}

@router.post('/projects/{project_id}/material-summary/receipts/reparse')
def reparse_receipt(project_id:str,body:dict):
    from .vault import find_file
    source=str(body.get('source_file') or ''); path=find_file(source)
    receipt=receipt_vision(path,body.get('model'))
    return {**{k:body.get(k,'') for k in ('source_file','original_filename','sha256','review_id')},'receipt':receipt,**match_receipt(load_data(data_path(project_id)),receipt)}

@router.post('/projects/{project_id}/material-summary/receipts/parse')
def parse_receipt(project_id:str,file:UploadFile=File(...),model:Optional[str]=Form(None)):
    source=upload_receipt(project_id,file)
    return reparse_receipt(project_id,{**source,'model':model})

@router.post('/projects/{project_id}/material-summary/receipts/match')
def rematch_receipt(project_id:str,body:dict):
    return match_receipt(load_data(data_path(project_id)),body.get('receipt',body))

@router.post('/projects/{project_id}/material-summary/receipts')
def create_receipt(project_id:str,body:dict):
    path=data_path(project_id); amount=strict_decimal(body.get('amount') or '0').quantize(MONEY,rounding=ROUND_HALF_UP)
    pay_date=normalize_pay_date(body.get('pay_date')); ids=list(dict.fromkeys(body.get('linked_record_ids') or []))
    if not pay_date or amount<=0 or not ids: raise HTTPException(422,'请填写付款日期和金额并选择待付明细')
    receipt={**body,'id':uuid4().hex,'amount':format(amount,'f'),'pay_date':pay_date,'created_at':datetime.now().isoformat(timespec='seconds'),'linked_record_ids':ids}
    with FileLock(str(path)+'.transaction.lock'):
        data=load_data(path); by_id={r['id']:r for r in data['records']}; rows=[by_id.get(i) for i in ids]
        if any(r is None for r in rows): raise HTTPException(404,'所选材料明细不存在')
        rows.sort(key=lambda r:(r.get('batch_date',''),r.get('created_at','')))
        if any(not r.get('batch_date') or r['batch_date']>pay_date or r.get('payment_status')=='paid' or dec(r.get('total_amount'))<=dec(r.get('paid_amount')) for r in rows): raise HTTPException(422,'所选明细不符合待付款条件，请重新匹配')
        remaining=amount; allocations={}
        for r in rows:
            allocation=min(remaining,dec(r['total_amount'])-dec(r.get('paid_amount')))
            if allocation<=0: continue
            if not str(r.get('supplier') or '').strip() and str(receipt.get('supplier') or '').strip(): r['supplier']=str(receipt['supplier']).strip()
            r['paid_amount']=money(dec(r.get('paid_amount'))+allocation); r['paid_at']=pay_date; r.setdefault('receipt_ids',[]).append(receipt['id']); r['payment_status']='paid' if dec(r['paid_amount'])>=dec(r['total_amount']) else 'partial'; remaining-=allocation; allocations[r['id']]=format(allocation,'f')
        receipt['allocations']=allocations; receipt['linked_record_ids']=list(allocations); receipt['unallocated_amount']=format(remaining,'f'); data['receipts'].append(receipt); storage.write_json(path,data)
    add_log(pid_for(project_id),module='material_summary',action='receipt_import',status='completed',source_file=receipt.get('source_file',''),original_filename=receipt.get('original_filename',''),file_sha256=receipt.get('sha256',''),record_count=len(allocations),summary=f"电子回执核销（共 {len(allocations)} 条；金额：{receipt['amount']}）")
    review_id=body.get('review_id')
    if review_id:
        pending=storage.STAGING_FILE; pending.parent.mkdir(parents=True,exist_ok=True)
        with FileLock(str(pending)+'.transaction.lock'):
            queue=storage.read_json(pending,[]) or []; storage.write_json(pending,[x for x in queue if not(x.get('id')==review_id and x.get('project_id')==pid_for(project_id) and x.get('module')=='material_summary_receipt')])
    return receipt
@router.delete('/projects/{project_id}/material-summary/receipts/{receipt_id}')
def delete_receipt(project_id:str,receipt_id:str):
    path=data_path(project_id); data=load_data(path); receipt=next((x for x in data['receipts'] if x['id']==receipt_id),None)
    if not receipt: raise HTTPException(404,'回执不存在')
    for r in data['records']:
        if receipt_id in r.get('receipt_ids',[]):
            r['receipt_ids'].remove(receipt_id)
            amount=dec((receipt.get('allocations') or {}).get(r['id'],r.get('paid_amount')))
            r['paid_amount']=money(max(Decimal('0'),dec(r.get('paid_amount'))-amount))
            r['payment_status']='paid' if dec(r['paid_amount'])>=dec(r.get('total_amount')) and dec(r.get('total_amount'))>0 else 'partial' if dec(r['paid_amount'])>0 else 'unpaid'
            remaining=[x for x in data['receipts'] if x['id'] in r['receipt_ids']]
            r['paid_at']=max((x.get('pay_date','') for x in remaining),default='')
    data['receipts']=[x for x in data['receipts'] if x['id']!=receipt_id]; storage.write_json(path,data); return {'ok':True}

@router.post('/projects/{project_id}/material-summary/export')
def export_summary(project_id:str, body:Optional[dict]=None):
    body=body or {}; pid=pid_for(project_id); data=load_data(data_path(pid))
    filters={key:body.get(key) for key in FILTER_KEYS}; records=_filter_records(data['records'],**filters)
    project=next((p for p in storage.ensure_projects_index() if p['id']==pid),{'name':pid}); name=project.get('name') or pid
    labels={'year':'年份','month':'月份','start_month':'开始月份','end_month':'结束月份','start_date':'开始日期','end_date':'结束日期','category':'类别','supplier':'供应商','payment_status':'支付状态','keyword':'关键词'}
    status_labels={'paid':'已支付','partial':'部分支付','unpaid':'未支付'}
    conditions='；'.join(f"{labels[k]}：{status_labels.get(v,v) if k=='payment_status' else v}" for k,v in filters.items() if v not in (None,''))
    filename=f'{safe_name(name)}-材料采购汇总表-{date.today():%Y%m%d}.xlsx'
    wb=Workbook(); ws=wb.active; ws.title='材料采购汇总表'; ws.merge_cells('A1:M1'); ws.merge_cells('A2:M2')
    ws['A1']=f'{name}\n材料采购汇总表'; ws['A2']=f"负责人：{project.get('manager') or project.get('负责人') or ''}    日期：{date.today():%Y/%m/%d}"
    ws.row_dimensions[1].height=44; ws.row_dimensions[2].height=22
    headers=['序号','申请批次（时间）','类别','区域','材料名称','单位','规格型号','数量','单价','合价','供应商名称','支付状态','已付金额']
    for col,value in enumerate(headers,1): ws.cell(3,col,value)
    for i,r in enumerate(records,4):
        qty=r.get('quantity'); price=r.get('unit_price'); total=strict_decimal(r.get('total_amount') or '0')
        q=strict_decimal(qty) if qty not in (None,'') else None; p=strict_decimal(price) if price not in (None,'') else None
        value=f'=ROUND(H{i}*I{i},2)' if q is not None and p is not None and q*p==total else float(total)
        row=[i-3,str(r.get('batch_date') or '').replace('-','/'),r.get('category',''),r.get('area',''),r.get('material_name',''),r.get('unit',''),r.get('spec',''),float(q) if q is not None else None,float(p) if p is not None else None,value,r.get('supplier',''),status_labels.get(r.get('payment_status'),''),float(dec(r.get('paid_amount')))]
        for col,item in enumerate(row,1):
            cell=ws.cell(i,col,item)
            if col in (8,9) and item is not None: cell.number_format='General'
        ws.cell(i,10).number_format='0.00'; ws.cell(i,13).number_format='0.00'
    last=3+len(records); total_row=last+1; ws.cell(total_row,1,'合计'); ws.cell(total_row,10,f'=SUM(J4:J{last})' if records else 0); ws.cell(total_row,10).number_format='0.00'; ws.cell(total_row,13,f'=SUM(M4:M{last})' if records else 0); ws.cell(total_row,13).number_format='0.00'
    edge=Side(style='thin',color='000000'); border=Border(left=edge,right=edge,top=edge,bottom=edge)
    for row in ws.iter_rows(min_row=1,max_row=total_row,min_col=1,max_col=13):
        for cell in row:
            cell.border=border; cell.alignment=Alignment(horizontal='center',vertical='center',wrap_text=True); cell.font=Font(name='宋体',size=10,bold=cell.row in (3,total_row))
    ws['A1'].font=Font(name='黑体',size=16,bold=True); ws['A2'].font=Font(name='宋体',size=10)
    for idx,width in enumerate([9,20,14,18,25,10,22,15,15,18,32,14,18],1): ws.column_dimensions[get_column_letter(idx)].width=width
    ws.auto_filter.ref=f'A3:M{last}'; ws.freeze_panes='A4'; ws.sheet_properties.pageSetUpPr.fitToPage=True; ws.page_setup.orientation='landscape'; ws.page_setup.fitToWidth=1; ws.page_setup.fitToHeight=0
    st=wb.create_sheet('月度年度统计'); st.append(['月份','申请笔数','申请金额（元）','已付金额（元）','未付金额（元）','付款比例'])
    years=sorted({r.get('batch_date','')[:4] for r in data['records'] if r.get('batch_date')},reverse=True)
    info=stats(data['records'],body.get('stats_year') or body.get('year') or (years[0] if years else str(date.today().year)))
    for m in info['monthly']:
        n=st.max_row+1; st.append([m['month_label'],m['record_count'],float(dec(m['applied_amount'])),float(dec(m['paid_amount'])),float(dec(m['unpaid_amount'])),f'=IF(C{n}=0,0,D{n}/C{n})'])
    n=st.max_row+1; st.append(['全年合计', '=SUM(B2:B13)', '=SUM(C2:C13)', '=SUM(D2:D13)', '=SUM(E2:E13)', f'=IF(C{n}=0,0,D{n}/C{n})'])
    for row in st:
        for cell in row:
            cell.border=border; cell.font=Font(name='宋体',size=10,bold=cell.row in (1,n)); cell.alignment=Alignment(horizontal='center',vertical='center')
            if cell.row>1 and 3<=cell.column<=5: cell.number_format='0.00'
            if cell.row>1 and cell.column==6: cell.number_format='0.00%'
    for col in range(1,7): st.column_dimensions[get_column_letter(col)].width=20
    storage.DATA_ROOT.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(prefix='material-summary-export-',dir=storage.DATA_ROOT) as d:
        out=Path(d)/filename; wb.save(out); archived=Vault(root=storage.VAULT_DIR).archive(out,pid)
    stored=Path(archived['vault_path']).name; totals=_filtered_summary(records)
    add_log(pid,module='material_summary',action='export',status='completed',source_file=stored,original_filename=filename,file_sha256=archived['sha256'],record_count=len(records),summary=f"导出材料采购汇总（共 {len(records)} 条；筛选条件：{conditions or '无'}；合计金额：{totals['total_amount']}）")
    return {'filename':filename,'stored_filename':stored,'download_url':'/api/vault/download/'+stored,'view_url':'/api/vault/view/'+stored}
