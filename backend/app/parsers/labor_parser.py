from pathlib import Path
from decimal import Decimal, ROUND_DOWN
from datetime import datetime, timedelta
import re
from openpyxl import load_workbook
from .base import ParseResult

def dec(v):
 try:return Decimal(str(v).replace(',','').replace('h','').replace('H','').replace('小时','')).quantize(Decimal('0.01'))
 except:return Decimal('0.00')
def clean_date(v):
 if isinstance(v,(datetime,)): return v.strftime('%Y-%m-%d')
 s=str(v or ''); m=re.search(r'(20\d{2})年(\d{1,2})月(\d{1,2})日',s)
 if m:return f'{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}',s
 if re.fullmatch(r'\d{5}',s):
  return (datetime(1899,12,30)+timedelta(days=int(s))).strftime('%Y-%m-%d'),''
 return (s[:10] if re.match(r'20\d{2}-\d{2}-\d{2}',s) else ''),s
def parse(path:Path)->ParseResult:
 wb=load_workbook(path,data_only=True); records=[]; warnings=[]; uncertain=[]
 for ws in wb.worksheets:
  rows=list(ws.iter_rows(values_only=True)); title=' '.join(str(x or '') for x in rows[:2]); month=(re.search(r'(20\d{2}).*?(\d{1,2})\s*月',ws.title+' '+path.name+' '+title) or None)
  month=f'{month.group(1)}-{int(month.group(2)):02d}' if month else ''
  if not month: uncertain.append('month')
  header=None; mp={}
  for ri,row in enumerate(rows[:10]):
   vals=[re.sub(r'\s+','',str(x or '')) for x in row]
   if any('姓名' in x for x in vals) and any('身份证' in x for x in vals): header=ri; break
  if header is None: continue
  normalized_title=re.sub(r'\s+','',ws.title+' '+' '.join(str(x or '') for row in rows[:header] for x in row))
  is_overtime='加班' in normalized_title
  for i,x in enumerate(rows[header]):
   x=re.sub(r'\s+','',str(x or ''))
   if is_overtime:
    mapping={'name':['姓名'],'id_card':['身份证号'],'overtime_hours':['合计加班','加班小时'],'overtime_days':['考勤工日','折算工日','加班工日'],'daily_wage':['合同日工资'],'overtime_wage':['本月工资','加班费','应发'],'paid':['付款金额','已发'],'bank_account':['付款账户'],'entry_date':['进场时间'],'exit_date':['退场时间'],'remark':['备注']}
   else:
    mapping={'name':['姓名'],'id_card':['身份证号'],'days':['考勤（天）','考勤天'],'overtime_hours':['合计加班','加班小时'],'daily_wage':['合同日工资'],'wage':['本月工资','应发'],'paid':['付款金额','已发'],'bank_account':['付款账户'],'entry_date':['进场时间'],'exit_date':['退场时间'],'remark':['备注']}
   for k,keys in mapping.items():
    if any(y in x for y in keys):mp[k]=i
  seen=set()
  for ri,row in enumerate(rows[header+1:],header+1):
   vals=[str(x or '') for x in row]; name=vals[mp['name']] if 'name' in mp and mp['name']<len(vals) else ''
   if not name or '合计' in name or '总计' in name or '签字' in name or '制表' in name: continue
   rec={'name':name,'id_card':str(vals[mp['id_card']]).strip().upper() if 'id_card' in mp else '', 'month':month,'sheet_type':'overtime' if is_overtime else 'attendance','source_anchor':{'sheet':ws.title,'row':ri+1}}
   if is_overtime: rec.update(days='0.00',wage='0.00',payable='0.00',overtime_hours='0.00',overtime_days='0.00',overtime_wage='0.00')
   for key in ['days','overtime_hours','overtime_days','daily_wage','wage','overtime_wage','paid']:
    if key in mp and mp[key]<len(vals):rec[key]=format(dec(vals[mp[key]]),'f')
   for key in ['entry_date','exit_date']:
    if key in mp and mp[key]<len(vals):rec[key],remark=clean_date(vals[mp[key]]); rec['remark']=remark if remark!=rec[key] else ''
   for key in ['bank_account','remark']:
    if key in mp and mp[key]<len(vals):rec[key]=vals[mp[key]]
   dedupe_key=rec['id_card'] or rec['name']
   if dedupe_key in seen: continue
   seen.add(dedupe_key)
   if not is_overtime and rec.get('days','0.00')=='0.00' and dec(rec.get('wage'))>0: rec['salary_mode']='fixed'; warnings.append(f'{name} 为固定月薪，考勤天为空或为0')
   if not is_overtime and dec(rec.get('days'))>0 and dec(rec.get('daily_wage'))>0 and dec(rec.get('wage')) != (dec(rec['days'])*dec(rec['daily_wage'])).quantize(Decimal('0.01')): uncertain.append('wage'); warnings.append(f'{name} 考勤天×日工资与本月工资不一致')
   if rec.get('overtime_hours') and dec(rec.get('overtime_days'))==0: rec['overtime_days']=format((dec(rec['overtime_hours'])/Decimal('6')).quantize(Decimal('0.01'),rounding=ROUND_DOWN),'f')
   records.append(rec)
 return ParseResult(module='labor',extracted_records=records,uncertain_fields=list(dict.fromkeys(uncertain)),validation_warnings=warnings,confidence=.9 if records else .2,source_anchors=[r['source_anchor'] for r in records])
