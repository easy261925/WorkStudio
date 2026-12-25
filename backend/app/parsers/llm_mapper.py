import json, os, string
from pathlib import Path
SCHEMAS={'labor':{'name':'姓名','id_card':'身份证号','days':'出勤天数','daily_wage':'日工资','payable':'应发工资','paid':'实付金额'},'materials':{'name':'材料名称','specification':'规格','quantity':'数量','unit_price':'单价','amount':'金额'},'quotes':{'name':'材料名称','supplier':'供应商','unit_price':'报价'},'changes':{'date':'日期','drawing_no':'图号','content':'变更内容','amount':'金额'},'adhoc':{'content':'原文内容'}}
def _fallback(rows,module):
 keys=SCHEMAS.get(module,SCHEMAS['adhoc']); mapping={}
 for row in rows:
  for cell,val in row.items():
   text=str(val or '').replace(' ','')
   for key,label in keys.items():
    if label in text or key in text.lower(): mapping[key]=cell.rstrip('0123456789')
 return {'module':module,'sheet_type':module,'header_row':1,'data_start_row':2,'rows_per_record':1,'column_map':mapping,'uncertain_fields':[],'validation_warnings':['mapping_fallback']}
def infer_excel_mapping(sheet_preview_rows,module_hint='adhoc',model_id=None):
 model_id=model_id or 'local:'+os.getenv('WORKSTUDIO_LOCAL_LLM_MODEL','qwen3-vl:8b').split(',')[0].strip()
 try:
  import httpx
  if model_id.startswith('local:'): base=os.getenv('WORKSTUDIO_LOCAL_LLM_BASE_URL','http://localhost:11434/v1')
  else: base=os.getenv('WORKSTUDIO_LLM_BASE_URL','').split(',')[0]
  if not base: raise RuntimeError('no base url')
  prompt=json.dumps({'schema':SCHEMAS.get(module_hint,SCHEMAS['adhoc']),'preview':sheet_preview_rows},ensure_ascii=False)
  r=httpx.post(base.rstrip('/')+'/chat/completions',json={'model':model_id.split(':',1)[-1],'messages':[{'role':'user','content':prompt}], 'response_format':{'type':'json_object'}},timeout=5)
  data=r.json(); content=data['choices'][0]['message']['content']; return json.loads(content)
 except Exception:
  return _fallback(sheet_preview_rows,module_hint)

def preview_workbook(path:Path):
 from openpyxl import load_workbook
 wb=load_workbook(path,data_only=True);out={}
 for ws in wb.worksheets:
  rows=[]
  for r in range(1,min(ws.max_row,12)+1):
   vals=[]
   for c in range(1,ws.max_column+1):
    val=ws.cell(r,c).value
    if val not in (None,''): vals.append({'cell':f'{string.ascii_uppercase[c-1]}{r}','value':str(val)})
   if vals: rows.append({'row':r,'cells':vals})
  out[ws.title]=rows
 return out
