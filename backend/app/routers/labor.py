from fastapi import APIRouter,HTTPException
from typing import Optional
from fastapi.responses import FileResponse
from pathlib import Path
from decimal import Decimal
from datetime import date
from uuid import uuid4
from openpyxl import Workbook
from ..core.storage import read_json,write_json,PROJECTS_DIR,resolve_project_id
from ..core.audit import add_log
router=APIRouter()
def file(pid):
 p=PROJECTS_DIR/pid/'labor.json'; alt=Path.cwd()/'data'/'projects'/pid/'labor.json'; p=alt if alt.parent.exists() else p; d=read_json(p,{'workers':{},'monthly_records':{}}); return p,(d if isinstance(d,dict) else {'workers':{},'monthly_records':{}})
def recompute_worker_exit_status(data: dict):
    latest = {}
    for month, types in sorted(data.get('monthly_records', {}).items()):
        for bucket in types.values():
            records = bucket if isinstance(bucket, list) else ([bucket] if 'id_card' in bucket else bucket.values())
            for rec in records:
                cid = str(rec.get('id_card', '')).strip().upper()
                exit_date = str(rec.get('exit_date') or '').strip()
                if cid and exit_date: latest[cid] = exit_date
    for cid, worker in data.get('workers', {}).items():
        manual_date = str(worker.get('manual_exit_date') or '').strip()
        worker['exit_date'] = manual_date or latest.get(cid.upper(), '')
        worker['status'] = '离职' if worker['exit_date'] or worker.get('manual_status') == '离职' else '在职'

def summary_data(pid, year: Optional[str]=None):
 _,d=file(pid); all_months=sorted(d['monthly_records']); years=sorted({m[:4] for m in all_months if len(m)>=4 and m[:4].isdigit()}); months=[m for m in all_months if not year or year=='all' or m.startswith(f'{year}-')]; rows=[]; totals={k:Decimal('0.00') for k in ['days','wage','overtime','paid','exit']}
 for card in d['workers'].values():
  card=dict(card); card.setdefault('settlement_records', []); card['status']='离职' if str(card.get('exit_date','')).strip() else card.get('status','在职')
  m={}; vals={k:Decimal('0.00') for k in totals}; total_hours=Decimal('0.00'); total_otdays=Decimal('0.00')
  for month,types in d['monthly_records'].items():
   if month not in months: continue
   for typ, bucket in types.items():
    for r in (bucket if isinstance(bucket,list) else [bucket]):
     if not isinstance(r,dict) or str(r.get('id_card','')).upper()!=card['id_card'].upper():continue
     is_overtime=typ=='overtime' or r.get('sheet_type')=='overtime'
     raw_days=Decimal(str(r.get('days','0.00') or '0.00'))
     raw_wage=Decimal(str(r.get('wage',r.get('payable','0.00')) or '0.00'))
     if is_overtime:
      a=Decimal('0.00'); w=Decimal('0.00')
      overtime_days=Decimal(str(r.get('overtime_days',raw_days) or '0.00'))
      o=Decimal(str(r.get('overtime_wage',raw_wage) or '0.00'))
     else:
      a=raw_days; w=raw_wage
      overtime_days=Decimal(str(r.get('overtime_days','0.00') or '0.00'))
      o=Decimal(str(r.get('overtime_wage','0.00') or '0.00'))
     hours=Decimal(str(r.get('overtime_hours','0.00') or '0.00')); p=Decimal(str(r.get('paid','0.00') or '0.00'))
     vals['days']+=a;vals['wage']+=w;vals['overtime']+=o;vals['paid']+=p; total_hours+=hours; total_otdays+=overtime_days
     prev=m.get(month,{'days':'0.00','paid':'0.00','payable':'0.00','overtime_hours':'0.00','overtime_days':'0.00','overtime_wage':'0.00'})
     m[month]={'days':str(Decimal(prev['days'])+a),'paid':str(Decimal(prev['paid'])+p),'payable':str(Decimal(prev['payable'])+w),'overtime_hours':str(Decimal(prev['overtime_hours'])+hours),'overtime_days':str(Decimal(prev['overtime_days'])+overtime_days),'overtime_wage':str(Decimal(prev['overtime_wage'])+o),'exit_date':str(r.get('exit_date') or prev.get('exit_date','')).strip(),'remark':r.get('remark') or prev.get('remark','')}
  exit_allowed=not year or year=='all' or str(card.get('exit_date','')).startswith(f'{year}-'); vals['exit']=Decimal(card.get('exit_settlement_paid','0.00')) if exit_allowed else Decimal('0.00'); [totals.__setitem__(k,totals[k]+vals[k]) for k in totals]; rows.append({**card,'total_overtime_hours':str(total_hours),'total_overtime_days':str(total_otdays),'total_days':str(vals['days']),'total_wage':str(vals['wage']),'total_overtime_wage':str(vals['overtime']),'total_paid':str(vals['paid']),'total_exit_paid':str(vals['exit']),'total_arrears':str(vals['wage']+vals['overtime']-vals['paid']-vals['exit']),'monthly':m})
 rows.sort(key=lambda x:x.get('status')=='离职'); return {'years':years,'months':months,'kpi':{'total_workers':len(rows),'active_workers':sum(x.get('status')!='离职' for x in rows),'exited_workers':sum(x.get('status')=='离职' for x in rows),'total_days':str(totals['days']),'total_wage':str(totals['wage']),'total_overtime_wage':str(totals['overtime']),'total_paid':str(totals['paid']),'total_exit_paid':str(totals['exit']),'total_arrears':str(totals['wage']+totals['overtime']-totals['paid']-totals['exit'])},'rows':rows}
@router.get('/projects/{project_id}/labor/summary')
def summary(project_id, year: Optional[str]=None):return summary_data(resolve_project_id(project_id),year)
@router.patch('/projects/{project_id}/labor/workers/{id_card}')
def edit(project_id,id_card,payload:dict):
 project_id=resolve_project_id(project_id)
 p,d=file(project_id); cid=id_card.upper(); w=d['workers'].setdefault(cid,{'id_card':cid,'trade':'','status':'在职','exit_settlement_paid':'0.00','settlement_records':[]}); w.setdefault('settlement_records',[])
 allowed=('name','trade','status','daily_wage','bank_account','entry_date','exit_date','remark')
 for key in allowed:
  if key in payload: w[key]=payload[key]
 if 'new_settlement' in payload:
  settlement=payload['new_settlement'] or {}; amount=Decimal(str(settlement.get('amount','0') or '0'))
  if amount>0:
   w['settlement_records'].append({'id':uuid4().hex[:12],'settled_at':settlement.get('settled_at') or date.today().isoformat(),'amount':format(amount,'f'),'remark':settlement.get('remark','')})
 if payload.get('delete_settlement_id'):
  sid=payload['delete_settlement_id']; w['settlement_records']=[r for r in w['settlement_records'] if r.get('id')!=sid]
 w['exit_settlement_paid']=format(sum((Decimal(str(r.get('amount','0') or '0')) for r in w['settlement_records']),Decimal('0.00')),'f')
 if payload.get('mark_exited'):
  w['manual_status']='离职'
  if str(payload.get('exit_date') or '').strip(): w['manual_exit_date']=payload['exit_date']
 elif 'exit_date' in payload:
  w['manual_exit_date']=str(payload.get('exit_date') or '').strip()
  w['manual_status']='离职' if w['manual_exit_date'] else ''
 elif payload.get('status')=='离职': w['manual_status']='离职'
 if payload.get('status')=='在职' and not payload.get('mark_exited') and not payload.get('exit_date'):
  w['manual_exit_date']=''; w['manual_status']=''
 recompute_worker_exit_status(d)
 write_json(p,d); add_log(project_id,action='import',module='labor',source_channel='web',status='completed',record_count=1,summary='员工档案/结算记录已更新'); return summary_data(project_id)
@router.get('/projects/{project_id}/labor/export')
def export(project_id, year: Optional[str]=None):
 project_id=resolve_project_id(project_id)
 data=summary_data(project_id,year); range_name=year if year and year != 'all' else '全部年份'; wb=Workbook();ws=wb.active;ws.title='劳务年度发放统计表';ws.freeze_panes='A2';ws.append(['身份证号','姓名','工种','状态','总出勤天','工资合计','加班费合计','已发放','退场费','总欠款']);[ws.append([r.get(k,'') for k in ['id_card','name','trade','status','total_days','total_wage','total_overtime_wage','total_paid','total_exit_paid','total_arrears']]) for r in data['rows']];out=PROJECTS_DIR / project_id / f'劳务年度发放统计表_{range_name}.xlsx';out.parent.mkdir(parents=True,exist_ok=True);wb.save(out); add_log(project_id,action='export',module='labor',source_channel='web',file_name=out.name,vault_path=out.as_posix(),status='completed',record_count=len(data['rows']),summary=f'劳务年度统计 · {len(data["rows"])}人 · 欠款 ¥{data["kpi"]["total_arrears"]}'); return FileResponse(out,filename=out.name)

@router.get('/projects/{project_id}/labor/workers/{id_card}/details')
def worker_details(project_id: str, id_card: str):
    project_id=resolve_project_id(project_id)
    _, d = file(project_id); cid=id_card.upper(); worker=d.get('workers',{}).get(cid)
    if worker: worker=dict(worker); worker.setdefault('settlement_records', []); worker['status']='离职' if str(worker.get('exit_date','')).strip() else worker.get('status','在职')
    if not worker: raise HTTPException(404,'worker not found')
    monthly=[]; totals={k:Decimal('0.00') for k in ['days','wage','hours','otdays','otwage','paid']}
    for month, types in sorted(d.get('monthly_records',{}).items()):
        recs=[]
        for bucket in types.values(): recs.extend(bucket if isinstance(bucket,list) else [bucket])
        rec=next((x for x in recs if str(x.get('id_card','')).upper()==cid),{})
        days=Decimal(rec.get('days','0.00')); wage=Decimal(rec.get('wage',rec.get('payable','0.00'))); paid=Decimal(rec.get('paid','0.00')); hours=Decimal(rec.get('overtime_hours','0.00')); otdays=Decimal(rec.get('overtime_days','0.00')); otwage=Decimal(rec.get('overtime_wage','0.00')); diff=wage+otwage-paid
        totals['days']+=days;totals['wage']+=wage;totals['paid']+=paid;totals['hours']+=hours;totals['otdays']+=otdays;totals['otwage']+=otwage
        monthly.append({'month':month,'days':format(days,'f'),'payable':format(wage,'f'),'paid':format(paid,'f'),'overtime_hours':format(hours,'f'),'overtime_days':format(otdays,'f'),'overtime_wage':format(otwage,'f'),'unpaid_diff':format(diff,'f'),'remark':rec.get('remark',''),'attendance_source':rec.get('attendance_source',{}),'overtime_source':rec.get('overtime_source',{})})
    exit_fee=Decimal(worker.get('exit_settlement_paid','0.00')); arrears=totals['wage']+totals['otwage']-totals['paid']-exit_fee
    return {'worker':worker,'kpi':{'total_days':format(totals['days'],'f'),'total_wage':format(totals['wage'],'f'),'total_overtime_hours':format(totals['hours'],'f'),'total_overtime_days':format(totals['otdays'],'f'),'total_overtime_wage':format(totals['otwage'],'f'),'total_paid':format(totals['paid'],'f'),'exit_settlement_paid':format(exit_fee,'f'),'total_arrears':format(arrears,'f')},'monthly_details':monthly}

@router.post('/projects/{project_id}/labor/workers/batch-settle')
def batch_settle(project_id: str, payload: dict):
    project_id=resolve_project(project_id) if False else resolve_project_id(project_id); p,d=file(project_id); ids={str(x).upper() for x in payload.get('id_cards',[])}
    for cid,w in d.get('workers',{}).items():
        if cid.upper() not in ids: continue
        row=next((r for m in d.get('monthly_records',{}).values() for b in m.values() for r in (b if isinstance(b,list) else [b]) if str(r.get('id_card','')).upper()==cid.upper()),{})
        arrears=Decimal('0.00')
        for m in d.get('monthly_records',{}).values():
            for b in m.values():
                for r in (b if isinstance(b,list) else [b]):
                    if str(r.get('id_card','')).upper()==cid.upper(): arrears += Decimal(r.get('wage',r.get('payable','0.00')))+Decimal(r.get('overtime_wage','0.00'))-Decimal(r.get('paid','0.00'))
        arrears-=Decimal(w.get('exit_settlement_paid','0.00')); w['exit_settlement_paid']=format(Decimal(w.get('exit_settlement_paid','0.00'))+max(arrears,Decimal('0.00')),'f')
        if payload.get('mark_exited'): w.update(status='离职',exit_date=payload.get('exit_date',''))
        if payload.get('remark'): w['remark']=payload['remark']
    write_json(p,d); add_log(project_id,action='export',module='labor',source_channel='web',status='completed',record_count=len(ids),summary='批量结清归零'); return summary_data(project_id)
@router.post('/projects/{project_id}/labor/workers/batch-update')
def batch_update(project_id: str, payload: dict):
    project_id=resolve_project_id(project_id); p,d=file(project_id); ids={str(x).upper() for x in payload.get('id_cards',[])}
    for cid,w in d.get('workers',{}).items():
        if cid.upper() in ids:
            for k in ('trade','status'):
                if k in payload and payload[k] is not None: w[k]=payload[k]
    write_json(p,d); return summary_data(project_id)

@router.post('/projects/{project_id}/labor/clear')
def clear_labor(project_id: str, payload: dict):
    project_id=resolve_project_id(project_id); p,d=file(project_id); scope=payload.get('scope','all'); month=payload.get('month');
    if scope=='all': d={'workers':{},'monthly_records':{}}
    elif scope in {'month_all','month_attendance','month_overtime'}:
        if not month: raise HTTPException(400,'month is required')
        if scope=='month_all': d.get('monthly_records',{}).pop(month,None)
        else:
            d.get('monthly_records',{}).setdefault(month,{}).pop('attendance' if scope=='month_attendance' else 'overtime',None)
            if not d['monthly_records'].get(month): d['monthly_records'].pop(month,None)
        if payload.get('remove_orphan_workers'):
            ids={str(r.get('id_card','')).upper() for m in d.get('monthly_records',{}).values() for b in m.values() for r in (b if isinstance(b,list) else [b])}
            d['workers']={k:v for k,v in d.get('workers',{}).items() if k.upper() in ids}
    else: raise HTTPException(400,'invalid scope')
    recompute_worker_exit_status(d)
    write_json(p,d); add_log(project_id,action='clear',module='labor',source_channel='web',status='completed',summary='清除劳务数据'); return summary_data(project_id)
