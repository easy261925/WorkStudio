from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from openpyxl import load_workbook
from .base import ParseResult
from .llm_mapper import infer_excel_mapping, preview_workbook
HEADERS={'日期':'date','项目':'project','项目名':'project','供应商':'supplier','名称':'name','材料名称':'name','规格':'specification','单位':'unit','数量':'quantity','单价':'unit_price','金额':'amount','工时':'hours','应发':'payable','已发':'paid','欠款':'arrears','付款状态':'payment_status'}
def _dec(v):
    try: return Decimal(str(v).replace(',','')).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    except (InvalidOperation,ValueError,TypeError): return None
def parse(path: Path) -> ParseResult:
    wb=load_workbook(path, data_only=True); records=[]; uncertain=[]; warnings=[]; anchors=[]
    try:
        mappings=infer_excel_mapping(preview_workbook(path), 'materials')
        if 'mapping_fallback' in mappings.get('validation_warnings',[]): warnings.append('mapping_fallback')
    except Exception: mappings={}
    for ws in wb.worksheets:
        merged={}
        for rng in ws.merged_cells.ranges:
            val=ws.cell(rng.min_row,rng.min_col).value
            for row in ws.iter_rows(min_row=rng.min_row,max_row=rng.max_row,min_col=rng.min_col,max_col=rng.max_col):
                for c in row: merged[c.coordinate]=val
        header_row=None; mapping={}
        for r in range(1,min(ws.max_row,20)+1):
            for c in range(1,ws.max_column+1):
                key=HEADERS.get(str(ws.cell(r,c).value or merged.get(ws.cell(r,c).coordinate,'')).strip())
                if key: header_row=r; mapping[key]=c
            if mapping: break
        if not header_row: continue
        for r in range(header_row+1,ws.max_row+1):
            rec={}; has=False
            for key,c in mapping.items():
                v=ws.cell(r,c).value or merged.get(ws.cell(r,c).coordinate)
                if v not in (None,''): has=True; rec[key]=format(v,'f') if isinstance(v,Decimal) else str(v) if key in {'date','project','supplier','name','specification','unit','payment_status'} else v
            if not has: continue
            for k in ('quantity','unit_price','amount','payable','paid','arrears'):
                if k in rec and _dec(rec[k]) is not None: rec[k]=format(_dec(rec[k]),'f')
            if 'quantity' in rec and 'unit_price' in rec and 'amount' in rec:
                q,u,a=map(_dec,(rec['quantity'],rec['unit_price'],rec['amount']))
                if q and u and a and (q*u-a).copy_abs()>Decimal('0.00'):
                    uncertain.append('amount'); warnings.append(f'{ws.title} 第{r}行数量×单价与金额差额为 {(q*u-a).quantize(Decimal("0.01"))}')
            rec.update(sheet_name=ws.title,row_index=r); records.append(rec); anchors.append({'sheet':ws.title,'row':r})
    return ParseResult(module='materials',extracted_records=records,uncertain_fields=list(dict.fromkeys(uncertain)),validation_warnings=warnings,confidence=.9 if records else .2,source_anchors=anchors)
