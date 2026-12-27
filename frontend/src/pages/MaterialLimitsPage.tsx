import MaterialLimitImportModal from '../components/MaterialLimitImportModal';
import ReviewDrawer from '../components/ReviewDrawer';
import AuditLogDrawer from '../components/AuditLogDrawer';
import CategoryAutoComplete from '../components/CategoryAutoComplete';
import React, {useEffect, useMemo, useRef, useState} from 'react';
import {AutoComplete, Button, Card, Cascader, Col, DatePicker, Form, Input, InputNumber, Modal, Popconfirm, Row, Select, Space, Switch, Table, Tabs, Tag, Typography, Tooltip, message} from 'antd';
import {DownloadOutlined, PlusOutlined, ReloadOutlined} from '@ant-design/icons';
import dayjs from 'dayjs';
import Decimal from 'decimal.js';
import {api,ApiError} from '../api/client';
import {formatNumber} from '../utils/format';
import {vaultUrl} from '../utils/vault';
import {chinaRegions} from '../constants/chinaRegions';

type Quote = {id:string; item_id:string; project_id:string; project_name:string; supplier:string; province:string; city:string; price:string; tax_included_price:string; tax_rate:string; is_tax_included:boolean; inquirer:string; inquired_at:string; created_at:string; remark:string; brand_region:string; lead_time?:string; source_file?:string; rank?:number};
type Material = {id:string; project_id:string; project_name:string; category:string; name:string; spec:string; special_attr:string; unit:string; labor_unit_price:string; min_price:string; min_supplier:string; total_cost_tax_included:string; quotes:Quote[]; top_suppliers:Quote[]; supplier_quotes:{supplier:string; rank:number; history_count:number; active_quote:Quote; min_quote:Quote; latest_quote:Quote; is_price_increased:boolean; price_diff:string}[]};
type Summary = {kpi:Record<string,any>; categories:string[]; suppliers:{name:string; province:string; city:string}[]; inquirers:string[]; rows:Material[]};
const empty:Summary={kpi:{},categories:[],suppliers:[],inquirers:[],rows:[]};
const fields=[['category','材料分类'],['name','分项名称'],['spec','规格'],['special_attr','特殊属性'],['unit','单位'],['labor_unit_price','劳务单价']];
const num = (title:string, dataIndex:string) => ({title,dataIndex,align:'right' as const,className:'num-cell',render:(v:string)=>v===''?'—':formatNumber(v)});
const json = (method:string,body?:unknown):RequestInit=>({method,headers:{'Content-Type':'application/json'},...(body===undefined?{}:{body:JSON.stringify(body)})});
const regionText=(q:{province:string;city:string})=>[q.province,q.city].filter(Boolean).join('·')||'—';
const taxText=(q:Quote)=>q.is_tax_included?'含'+formatNumber(q.tax_rate)+'%':'不含税'+formatNumber(q.tax_rate)+'%折算';

export default function MaterialLimitsPage({project,refreshKey}:{project:string;refreshKey?:number}) {
  const [summary,setSummary]=useState<Summary>(empty),[busy,setBusy]=useState(false),[saving,setSaving]=useState(false),[exporting,setExporting]=useState(false);
  const [scope,setScope]=useState('project'),[mode,setMode]=useState('lowest'),[topN,setTopN]=useState(3),[region,setRegion]=useState<string[]>([]);
  const [category,setCategory]=useState('all'),[search,setSearch]=useState(''),[inquirer,setInquirer]=useState<string>();
  const [catalog,setCatalog]=useState<any[]>([]),[editor,setEditor]=useState<{mode:'create'|'quote'|'edit'|'editQuote';item?:Material;quote?:Quote}>();
  const [historyKey,setHistoryKey]=useState<string>(),[historySupplier,setHistorySupplier]=useState<string>();
  const [importOpen,setImportOpen]=useState(false),[auditOpen,setAuditOpen]=useState(false),[review,setReview]=useState<any>();
  const [selected,setSelected]=useState<React.Key[]>([]),[batchOpen,setBatchOpen]=useState(false);
  const [batchForm]=Form.useForm();
  const [categoryList,setCategoryList]=useState<{name:string;count:number;total_count:number}[]>([]),[categoryOpen,setCategoryOpen]=useState(false),[newCategory,setNewCategory]=useState(''),[renaming,setRenaming]=useState<string>(),[renameValue,setRenameValue]=useState('');
  const [allOptions,setAllOptions]=useState<Summary>(empty);
  const [batchValues,setBatchValues]=useState<Record<string,string[]>>({});
  const batchInitial=useRef<Record<string,string>>({});
  const [form]=Form.useForm(); const request=useRef(0);
  const tableContainer=useRef<HTMLDivElement>(null);
  const [containerWidth,setContainerWidth]=useState(0);
  useEffect(()=>{const element=tableContainer.current;if(!element)return;const observer=new ResizeObserver(entries=>setContainerWidth(entries[0].contentRect.width));observer.observe(element);return()=>observer.disconnect()},[]);
  const quotePrice=Form.useWatch('price',form),taxRate=Form.useWatch('tax_rate',form),included=Form.useWatch('is_tax_included',form);
  const base=(pid:string)=>'/projects/'+encodeURIComponent(pid)+'/material-limits';
  async function load(notify=false){
    const seq=++request.current;setBusy(true);
    try {const params=new URLSearchParams({scope,compare_mode:mode,top_n:String(topN),province:region[0]||'',city:region[1]||''});
      const data=await api<Summary>(base(project)+'/summary?'+params);
      if(seq===request.current){setSummary(data);if(notify)message.success('数据已刷新');}
    } finally {if(seq===request.current)setBusy(false);}
  }
  useEffect(()=>{setSummary(empty);setHistoryKey(undefined);setEditor(undefined);load().catch(()=>{});return()=>{request.current++}},[project,refreshKey,scope,mode,topN,region.join('|')]);
  useEffect(()=>{api<any[]>('/material-limits/suppliers').then(setCatalog).catch(()=>{})},[]);
  async function loadOptions(){const [data,list]=await Promise.all([api<Summary>(base(project)+'/summary?scope=all'),api<{name:string;count:number;total_count:number}[]>('/material-limits/categories?project_id='+encodeURIComponent(project))]);setAllOptions(data);setCategoryList(list)}
  useEffect(()=>{setAllOptions(empty);loadOptions().catch(()=>{})},[project,refreshKey]);
  const rows=useMemo(()=>summary.rows.filter(r=>(category==='all'||r.category===category)&&(!inquirer||r.quotes.some(q=>q.inquirer===inquirer))&&[r.name,r.spec,r.special_attr,...r.quotes.flatMap(q=>[q.supplier,q.inquirer])].join(' ').toLowerCase().includes(search.trim().toLowerCase())),[summary,category,inquirer,search]);
  useEffect(()=>{const valid=new Set(rows.map(r=>r.project_id+':'+r.id));setSelected(old=>old.filter(k=>valid.has(String(k))))},[rows]);
  const categories=categoryList.map(c=>c.name);
  const units=[...new Set(['米','个','块','吨','套','台','kg','㎡',...summary.rows.map(r=>r.unit),...allOptions.rows.map(r=>r.unit)])].filter(Boolean);
  const inquirers=[...new Set([...summary.inquirers,...allOptions.inquirers])].filter(Boolean);
  const options=(values:string[])=>values.map(value=>({value}));
  const filterOption=(input:string,option?:{value:string})=>String(option?.value||'').toLowerCase().includes(input.toLowerCase());
  function quickValue(target:typeof form,name:string,value:string){target.setFields([{name,value,touched:true}])}
  function openBatch(){const chosen=rows.filter(r=>selected.includes(r.project_id+':'+r.id));const keys=['category','unit','labor_unit_price'] as const;const current:Record<string,string[]>={};const initial:Record<string,string>={};keys.forEach(key=>{current[key]=[...new Set(chosen.map(r=>String(r[key]??'')))];if(current[key].length===1)initial[key]=current[key][0]});batchForm.resetFields();batchForm.setFieldsValue(initial);batchInitial.current=initial;setBatchValues(current);setBatchOpen(true)}
  const history=summary.rows.find(r=>r.project_id+':'+r.id===historyKey);
  const converted=useMemo(()=>{try {const p=new Decimal(quotePrice||0);return formatNumber(p.mul(included===false?new Decimal(1).plus(new Decimal(taxRate||0).div(100)):1).toDecimalPlaces(2,Decimal.ROUND_HALF_UP).toFixed(2));}catch{return '—'}},[quotePrice,taxRate,included]);
  function openEditor(mode:'create'|'quote'|'edit',item?:Material){form.resetFields();form.setFieldsValue({...item,price:undefined,supplier:undefined,region:[],brand_region:'',is_tax_included:true,tax_rate:'13',inquirer:localStorage.getItem('material-limits-inquirer')||'',inquired_at:dayjs(),remark:''});setEditor({mode,item});}
  function openQuoteEdit(q:Quote){if(!history)return;form.resetFields();form.setFieldsValue({...q,region:[q.province,q.city].filter(Boolean),inquired_at:q.inquired_at?dayjs(q.inquired_at):undefined});setEditor({mode:'editQuote',item:history,quote:q})}
  async function changeCategory(method:'POST'|'PATCH'|'DELETE',name:string){
    const next=method==='PATCH'?renameValue.trim():newCategory.trim();
    if(method!=='DELETE'&&!next){message.warning('请输入分类名称');return}
    setSaving(true);try{await api('/material-limits/categories'+(method==='DELETE'?'/'+encodeURIComponent(name):''),json(method,method==='POST'?{name:next}:method==='PATCH'?{old_name:name,new_name:next}:undefined));
      if(category===name)setCategory(method==='PATCH'?next:'all');setNewCategory('');setRenaming(undefined);message.success('分类已更新');await afterMutation();
    }catch{}finally{setSaving(false)}
  }
  async function afterMutation(){await load();await Promise.all([api<any[]>('/material-limits/suppliers').then(setCatalog),loadOptions()]);}
  async function exportExcel(){
    setExporting(true);
    try{const result=await api<{filename:string;stored_filename:string}>(base(project)+'/export',{method:'POST'});
      const link=document.createElement('a');link.href=vaultUrl(result.stored_filename,'download');link.download=result.filename;document.body.appendChild(link);link.click();link.remove();
      message.success(`已导出 ${result.filename}，可在导入导出记录中随时重新下载`);
    }catch{}finally{setExporting(false)}
  }
  async function save(){
    let values:any;try{values=await form.validateFields()}catch{return} if(!editor)return;
    setSaving(true);
    try{const item=Object.fromEntries(fields.map(([k])=>[k,String(values[k]??'')]));item.labor_unit_price=String(values.labor_unit_price||'0.00');
      const quote={supplier:values.supplier,province:values.region?.[0]||'',city:values.region?.[1]||'',brand_region:values.brand_region||'',lead_time:values.lead_time||'',price:String(values.price),tax_rate:String(values.tax_rate??13),is_tax_included:values.is_tax_included,inquirer:values.inquirer||'',inquired_at:values.inquired_at?.format('YYYY-MM-DD'),remark:values.remark||''};
      if(editor.mode==='edit'){
        const url=base(editor.item!.project_id)+'/items/'+editor.item!.id;
        try{await api(url,json('PATCH',item),{silentError:e=>e.status===409&&typeof e.detail==='object'&&e.detail!==null&&'code' in e.detail&&e.detail.code==='DUPLICATE_ITEM'});}
        catch(e){
          if(e instanceof ApiError&&e.status===409&&typeof e.detail==='object'&&e.detail!==null&&'code' in e.detail&&e.detail.code==='DUPLICATE_ITEM'){
            const detail=e.detail as {code:unknown;source_quote_count?:number};
            Modal.confirm({centered:true,zIndex:1100,title:'发现相同物料，是否合并报价？',content:`系统中已存在完全相同的物料。确认合并后，将把当前物料的 ${detail.source_quote_count} 条报价合并到已有物料中进行横向比价，并自动移除重复行。`,okText:'确认合并',cancelText:'取消',onOk:async()=>{await api(url,json('PATCH',{...item,merge_if_exists:true}));setEditor(undefined);message.success('已合并到相同物料，可横向对比价格');await afterMutation()}});
            return;
          }
          throw e;
        }
      }
      else if(editor.mode==='editQuote')await api(base(editor.quote!.project_id)+'/items/'+editor.quote!.item_id+'/quotes/'+editor.quote!.id,json('PATCH',quote));
      else if(editor.mode==='quote')await api(base(editor.item!.project_id)+'/items/'+editor.item!.id+'/quotes',json('POST',quote));
      else await api(base(project)+'/items',json('POST',{...item,...(values.supplier?{quote}:{})}));
      if(editor.mode!=='edit'&&values.supplier)localStorage.setItem('material-limits-inquirer',values.inquirer||'');
      setEditor(undefined);message.success('保存成功');await afterMutation();
    }catch{}finally{setSaving(false)}
  }
  async function removeItem(item:Material){setSaving(true);try{await api(base(item.project_id)+'/items/'+item.id,json('DELETE'));message.success('已删除物料');await afterMutation()}catch{}finally{setSaving(false)}}
  async function removeQuote(q:Quote){setSaving(true);try{await api(base(q.project_id)+'/items/'+q.item_id+'/quotes/'+q.id,json('DELETE'));message.success('已删除报价，排行已重算');await afterMutation()}catch{}finally{setSaving(false)}}
  async function batchAction(action:'batch-update'|'batch-delete'){
    const values=action==='batch-update'?await batchForm.validateFields():{};
    const changes=Object.fromEntries(Object.entries(values).filter(([k,v])=>v!==undefined&&v!==null&&String(v).trim()!==''&&String(v)!==String(batchInitial.current[k]??'')));
    if(action==='batch-update'&&!Object.keys(changes).length){message.warning('请至少填写一个修改字段');return}
    const groups=new Map<string,string[]>();
    rows.filter(r=>selected.includes(r.project_id+':'+r.id)).forEach(r=>groups.set(r.project_id,[...(groups.get(r.project_id)||[]),r.id]));
    setSaving(true);
    try{let mergedCount=0;for(const [pid,item_ids] of groups){const result=await api<{merged_count?:number}>(base(pid)+'/items/'+action,json('POST',{item_ids,...changes}));mergedCount+=result.merged_count||0;}
      message.success(action==='batch-update'?(mergedCount?`批量修改成功，并自动合并了 ${mergedCount} 条重复物料的报价`:'批量修改成功'):'批量删除成功');setSelected([]);setBatchOpen(false);batchForm.resetFields();
    }catch{}finally{await Promise.all([load(),loadOptions()]).catch(()=>{});setSaving(false)}
  }
  function openHistory(item:Material,supplier?:string){setHistoryKey(item.project_id+':'+item.id);setHistorySupplier(supplier)}
  const baseWidth=40+50+120+90+90+120+54+130+summary.suppliers.length*130+90+140+140;
  const tableWidth=Math.max(baseWidth,Math.floor(containerWidth));
  const scale=tableWidth/baseWidth;
  const colWidth=(base:number)=>base*scale;
  const ellipsisText=(value:string)=><Tooltip title={value||undefined} placement="topLeft"><span className="material-ellipsis">{value||'—'}</span></Tooltip>;
  const columns:any[]=[
    {title:'序号',key:'index',fixed:'left',width:colWidth(50),align:'center',render:(_:any,__:any,i:number)=>i+1},
    {title:'分项名称',dataIndex:'name',fixed:'left',width:colWidth(120),ellipsis:{showTitle:false},render:(v:string)=>ellipsisText(v)},
    ...[['category','所属分类',90],['spec','规格',90],['special_attr','特殊属性',120]].map(([dataIndex,title,width])=>({title,dataIndex,width:colWidth(Number(width)),ellipsis:{showTitle:false},align:'left',render:ellipsisText})),
    {title:'单位',dataIndex:'unit',width:colWidth(54),align:'center',render:(v:string)=>v||'—'},
    {title:'材料采购最低价',key:'min',width:colWidth(130),align:'right',className:'num-cell',render:(_:any,r:Material)=>r.min_price===''?'—':<Tooltip title={<div><div>最低价公司：{r.min_supplier}</div>{r.top_suppliers.map(q=><div key={q.id}>第 {q.rank} 名：{q.supplier} · ¥ {formatNumber(q.tax_included_price)}</div>)}</div>}><button type="button" className="material-price material-min-price" onClick={()=>openHistory(r)}>¥ {formatNumber(r.min_price)}</button></Tooltip>},
    ...summary.suppliers.map(s=>({title:<div><Tooltip title={<div><div>{s.name}</div>{(()=>{const info=catalog.find(x=>x.name===s.name);return info?<div>联系电话：{info.phone||'—'}<br/>详细地址：{info.address||'—'}</div>:null})()}</div>} placement="topLeft"><span className="material-ellipsis">{s.name}</span></Tooltip><div className="material-ellipsis">{regionText(s)}</div></div>,key:s.name,width:colWidth(130),ellipsis:{showTitle:false},align:'right',className:'num-cell',render:(_:any,r:Material)=>{const c=r.supplier_quotes.find(x=>x.supplier===s.name);if(!c)return '—';const q=c.active_quote;return <Tooltip title={<div><div>历史最低价：¥ {formatNumber(c.min_quote.tax_included_price)}（{c.min_quote.inquired_at||'—'} / {taxText(c.min_quote)}）</div>{(c.history_count>1||c.is_price_increased)&&<div>最新报价：¥ {formatNumber(c.latest_quote.tax_included_price)}（{c.latest_quote.inquired_at||'—'}）</div>}{c.is_price_increased&&<div style={{color:'#ff7875'}}>较最低价上涨 +¥ {formatNumber(c.price_diff)}</div>}<div>询价人：{q.inquirer||'—'}</div><div>货期：{q.lead_time||'—'}</div><div>所属项目：{q.project_name||'—'}</div></div>}><div className={'material-quote '+(c.is_price_increased?'quote-increased':c.rank===1?'quote-first':c.rank<=topN?'quote-top':'')}>
      {c.rank===1&&<span className="material-rank">1</span>}<button type="button" className="material-price" onClick={()=>openHistory(r,s.name)}>¥ {formatNumber(q.tax_included_price)}{c.is_price_increased&&' ↑'}</button>{c.history_count>1&&<span className="material-history-count">({c.history_count})</span>}
    </div></Tooltip>}})),
    {...num('劳务单价','labor_unit_price'),width:colWidth(90)},
    {...num('成本合价（含税）','total_cost_tax_included'),width:colWidth(140),render:(v:string)=><strong style={{fontWeight:600,fontVariantNumeric:'tabular-nums'}}>{v===''?'—':'¥ '+formatNumber(v)}</strong>},
    {title:'操作',key:'actions',fixed:'right',width:colWidth(140),align:'center',render:(_:any,r:Material)=><Space size={4} wrap={false} className="material-actions"><Button type="link" size="small" onClick={()=>openEditor('quote',r)}>录价</Button><Button type="link" size="small" onClick={()=>openHistory(r)}>历史</Button><Button type="link" size="small" onClick={()=>openEditor('edit',r)}>编辑</Button><Popconfirm title="确认删除物料及其全部报价？" onConfirm={()=>removeItem(r)}><Button type="link" size="small" danger disabled={saving}>删除</Button></Popconfirm></Space>},
  ];
  return <div className="material-limits-page"><MaterialLimitImportModal open={importOpen} onClose={()=>setImportOpen(false)} project={project} categories={categories} onDone={x=>{setReview(x);window.dispatchEvent(new Event('workstudio-staging-changed'))}}/><ReviewDrawer item={review} open={!!review} onClose={()=>setReview(undefined)} onUpdate={setReview} onApproved={()=>{afterMutation().catch(()=>{});window.dispatchEvent(new Event('workstudio-staging-changed'))}}/><AuditLogDrawer open={auditOpen} onClose={()=>setAuditOpen(false)} project={project} defaultModule="material_limits" onReview={async id=>{const queue=await api<any[]>('/staging');const found=queue.find(x=>x.id===id);if(found)setReview(found);else message.warning('该单据已处理或已失效，无需重复核验')}}/>
    <div className="material-page-heading"><Typography.Title level={4} style={{margin:0}}>材料限定表</Typography.Title></div>
    <div className="material-kpis">{[['已收录物料','total_items'],['报价公司数','total_suppliers'],['累计报价条数','total_quotes'],['最近询价日期','latest_inquired_at']].map(([label,k])=><Card size="small" key={k}><div className="material-meta">{label}</div><strong>{summary.kpi[k]||(k==='latest_inquired_at'?'—':0)}</strong></Card>)}</div>
    <Card size="small"><Tabs tabBarExtraContent={<Space wrap><Button onClick={()=>setCategoryOpen(true)}>管理分类</Button><Button type="primary" onClick={()=>setImportOpen(true)}>智能导入</Button><Button icon={<PlusOutlined/>} onClick={()=>openEditor('create')}>手动录入</Button><Button icon={<DownloadOutlined/>} loading={exporting} onClick={exportExcel}>导出 Excel</Button><Button onClick={()=>setAuditOpen(true)}>导入导出记录</Button><Button icon={<ReloadOutlined/>} loading={busy} onClick={()=>{load(true).catch(()=>{});loadOptions().catch(()=>{})}}>刷新</Button></Space>} activeKey={category} onChange={setCategory} items={[{key:'all',label:'全部材料'},...categories.map(c=>({key:c,label:c}))]}/>
    <Space wrap size="small" style={{marginBottom:12}}>
      <Select aria-label="数据范围" value={scope} onChange={setScope} options={[{value:'project',label:'当前项目'},{value:'all',label:'跨项目比价'}]} style={{width:125}}/>
      <Select aria-label="比价口径" value={mode} onChange={setMode} options={[{value:'latest',label:'按最新报价'},{value:'lowest',label:'按历史最低价'}]} style={{width:140}}/>
      <Select aria-label="最便宜前几家" value={topN} onChange={setTopN} options={[3,5,10].map(value=>({value,label:'前 '+value+' 家'}))} style={{width:95}}/>
      <Cascader options={chinaRegions} value={region} onChange={v=>setRegion((v||[]) as string[])} changeOnSelect showSearch allowClear placeholder="报价公司地区" style={{width:190}}/>
      <Input allowClear value={search} onChange={e=>setSearch(e.target.value)} placeholder="搜索分项名称 / 规格 / 特殊属性 / 报价公司 / 询价人" style={{width:330}}/>
      <Select allowClear showSearch value={inquirer} onChange={setInquirer} placeholder="我方询价人" options={summary.inquirers.map(value=>({value,label:value}))} style={{width:130}}/>
      <span>共 {rows.length} 条</span><Button size="small" onClick={()=>{setScope('project');setMode('lowest');setTopN(3);setRegion([]);setSearch('');setInquirer(undefined);setCategory('all')}}>重置</Button>
    </Space>
    {selected.length>0&&<div style={{background:'#e6f4ff',padding:'8px 12px',marginBottom:12,borderRadius:4}}><Space><span>已选 {selected.length} 项</span><Button size="small" type="primary" onClick={openBatch}>批量修改</Button><Popconfirm title="确认删除所选物料及其全部报价？" onConfirm={()=>batchAction('batch-delete')}><Button danger size="small" loading={saving}>批量删除</Button></Popconfirm><Button size="small" onClick={()=>setSelected([])}>取消选择</Button></Space></div>}
    <Modal title="管理材料分类" open={categoryOpen} centered maskClosable={false} zIndex={1100} footer={null} onCancel={()=>setCategoryOpen(false)}>
      <Space.Compact style={{width:'100%',marginBottom:12}}><Input value={newCategory} onChange={e=>setNewCategory(e.target.value)} onPressEnter={()=>changeCategory('POST','')} placeholder="输入分类名称"/><Button type="primary" loading={saving} onClick={()=>changeCategory('POST','')}>添加分类</Button></Space.Compact>
      <Table size="small" rowKey="name" dataSource={categoryList} pagination={false} scroll={{y:360}} columns={[
        {title:'分类名称',dataIndex:'name',render:(name:string)=>renaming===name?<Input size="small" value={renameValue} onChange={e=>setRenameValue(e.target.value)} onPressEnter={()=>changeCategory('PATCH',name)}/>:name},
        {title:'本项目物料数',dataIndex:'count',width:120},
        {title:'操作',width:165,render:(_:unknown,row:{name:string;count:number;total_count:number})=><Space>{renaming===row.name?<><Button type="link" size="small" onClick={()=>changeCategory('PATCH',row.name)}>保存</Button><Button type="link" size="small" onClick={()=>setRenaming(undefined)}>取消</Button></>:<Button type="link" size="small" onClick={()=>{setRenaming(row.name);setRenameValue(row.name)}}>重命名</Button>}<Popconfirm title={row.total_count?`删除后所有项目关联的 ${row.total_count} 条物料将变为未分类，确认删除？`:'确认删除此分类？'} onConfirm={()=>changeCategory('DELETE',row.name)}><Button danger type="link" size="small">删除</Button></Popconfirm></Space>},
      ]}/>
    </Modal>
    <Modal title="批量修改物料" open={batchOpen} centered maskClosable={false} onCancel={()=>setBatchOpen(false)} onOk={()=>batchAction('batch-update')} confirmLoading={saving}><Form form={batchForm} layout="vertical" size="small">
      {([['category','材料分类'],['unit','单位'],['labor_unit_price','劳务单价']] as const).map(([name,label])=><Form.Item key={name} name={name} label={<span>{label} {batchValues[name]?.length===1&&<Typography.Text type="secondary">（当前一致）</Typography.Text>}</span>} extra={<>{batchValues[name]?.length>1&&<Typography.Text type="secondary">当前包含：{batchValues[name].map(v=>v||'空').join('、')}</Typography.Text>}{name==='unit'&&<div>{units.map(unit=><Tag key={unit} style={{cursor:'pointer',marginBottom:4}} onClick={()=>quickValue(batchForm,'unit',unit)}>{unit}</Tag>)}</div>}</>}>
        {name==='labor_unit_price'?<InputNumber stringMode min="0" placeholder="留空则不修改" style={{width:'100%'}}/>:name==='category'?<CategoryAutoComplete categories={categories} placeholder="留空则不修改"/>:<AutoComplete options={options(units)} filterOption={filterOption} placeholder="留空则不修改"/>}
      </Form.Item>)}
    </Form></Modal>
    <div ref={tableContainer} style={{width:'100%',minWidth:0}}><Table className="material-main-table" style={{width:'100%'}} size="small" loading={busy} rowSelection={{fixed:true,columnWidth:colWidth(40),selectedRowKeys:selected,onChange:setSelected}} rowKey={r=>r.project_id+':'+r.id} dataSource={rows} columns={columns} tableLayout="fixed" scroll={{x:tableWidth>containerWidth&&containerWidth>0?tableWidth:'100%'}} pagination={{pageSize:20,showSizeChanger:false}}/></div>
    </Card>
    <Modal title={editor?.mode==='edit'?'编辑物料':editor?.mode==='editQuote'?'编辑报价':editor?.mode==='quote'?'新增报价':'录入物料 / 新增报价'} open={!!editor} centered maskClosable={false} width={680} zIndex={1100} styles={{body:{maxHeight:'72vh',overflowY:'auto',paddingTop:8,paddingRight:8}}} onCancel={()=>!saving&&setEditor(undefined)} onOk={save} confirmLoading={saving} cancelButtonProps={{disabled:saving}}>
      <Form form={form} layout="vertical" size="small">
        {(editor?.mode==='quote'||editor?.mode==='editQuote')&&editor.item&&<div style={{background:'#e6f4ff',borderRadius:4,padding:'8px 12px',marginBottom:12,whiteSpace:'nowrap',overflow:'hidden',textOverflow:'ellipsis'}} title={[editor.item.name,editor.item.spec,editor.item.special_attr,editor.item.unit].filter(Boolean).join(' | ')}>{[editor.item.name,editor.item.spec||'—',editor.item.special_attr||'—',editor.item.unit||'—'].join(' | ')}</div>}
        {editor?.mode!=='quote'&&editor?.mode!=='editQuote'&&<Row gutter={[14,0]}>{fields.map(([name,label])=><Col span={12} key={name}><Form.Item name={name} label={label} style={{marginBottom:12}} rules={name==='name'?[{required:true,whitespace:true,message:'请输入分项名称'}]:[]} extra={name==='unit'?<div>{units.map(unit=><Tag key={unit} style={{cursor:'pointer',marginBottom:4}} onClick={()=>quickValue(form,'unit',unit)}>{unit}</Tag>)}</div>:undefined}>
          {name==='labor_unit_price'?<InputNumber stringMode min="0" style={{width:'100%'}}/>:name==='category'?<CategoryAutoComplete categories={categories}/>:name==='unit'?<AutoComplete options={options(units)} filterOption={filterOption}/>:<Input/>}
        </Form.Item></Col>)}</Row>}
        {editor?.mode!=='edit'&&<><Typography.Title level={5}>报价信息{editor?.mode==='create'?'（可选）':''}</Typography.Title>
          <Row gutter={[14,0]}><Col span={12}><Form.Item name="supplier" label="报价公司" required={editor?.mode!=='create'} dependencies={['price']} rules={[({getFieldValue})=>({validator:(_,v)=>(editor?.mode!=='create'||getFieldValue('price')!=null)&&!String(v||'').trim()?Promise.reject(new Error('请输入报价公司')):Promise.resolve()})]}><AutoComplete options={catalog.map(s=>({value:s.name}))} filterOption={(input,option)=>String(option?.value).includes(input)} onSelect={value=>{const s=catalog.find(x=>x.name===value);form.setFieldsValue({region:[s.province,s.city].filter(Boolean),brand_region:s.brand_region||''})}}><Input placeholder="输入或选择公司" autoFocus={editor?.mode==='quote'||editor?.mode==='editQuote'}/></AutoComplete></Form.Item></Col>
          <Col span={12}><Form.Item name="price" label="报价单价（原始单价）" required={editor?.mode!=='create'} dependencies={['supplier']} rules={[({getFieldValue})=>({validator:(_,v)=>{if((editor?.mode!=='create'||getFieldValue('supplier'))&&(v===undefined||v===null||v===''))return Promise.reject(new Error('请输入报价单价'));try{if(v!==undefined&&v!==null&&v!==''&&(!new Decimal(v).isFinite()||!new Decimal(v).gt(0)))return Promise.reject(new Error('报价单价须大于零'))}catch{return Promise.reject(new Error('请输入有效报价单价'))}return Promise.resolve()}})]}><InputNumber stringMode min="0" prefix="¥" placeholder="请输入单价，如 57.00" style={{width:'100%'}}/></Form.Item></Col>
          <Col span={12}><Form.Item name="region" label="公司所在地"><Cascader options={chinaRegions} changeOnSelect showSearch placeholder="选择省 / 市"/></Form.Item></Col>
          <Col span={12}><Form.Item name="brand_region" label="品牌 / 地区备注"><Input/></Form.Item></Col>
          <Col span={24}><Form.Item name="lead_time" label="货期 / 是否现货" extra={<div>{['现货','3天','7天','15天'].map(value=><Tag key={value} style={{cursor:'pointer'}} onClick={()=>quickValue(form,'lead_time',value)}>{value}</Tag>)}</div>}><Input/></Form.Item></Col>
          <Col span={12}><Form.Item name="is_tax_included" label="原价是否含税" valuePropName="checked"><Switch checkedChildren="含税" unCheckedChildren="不含税"/></Form.Item></Col>
          <Col span={12}><Form.Item name="tax_rate" label="税点（%）" extra={<div>{['13','9','6','3','1'].map(rate=><Tag key={rate} style={{cursor:'pointer'}} onClick={()=>quickValue(form,'tax_rate',rate)}>{rate}%</Tag>)}</div>} rules={[{required:true,message:'请输入税点'}]}><InputNumber stringMode min="0" style={{width:'100%'}}/></Form.Item></Col>
          <Col span={24}><div className="material-converted">折算含税价：¥ {converted}</div></Col>
          <Col span={12}><Form.Item name="inquirer" label="我方询价人"><AutoComplete options={options(inquirers)} filterOption={filterOption}/></Form.Item></Col>
          <Col span={12}><Form.Item name="inquired_at" label="询价日期" rules={[{required:true,message:'请选择询价日期'}]}><DatePicker format="YYYY-MM-DD" style={{width:'100%'}} getPopupContainer={trigger=>trigger.parentElement!}/></Form.Item></Col>
          <Col span={24}><Form.Item name="remark" label="报价备注"><Input.TextArea rows={2}/></Form.Item></Col></Row>
        </>}
      </Form>
    </Modal>
    <Modal title={'历史价格与比价详情'+(history?' · '+history.name:'')} open={!!historyKey&&!!history} onCancel={()=>setHistoryKey(undefined)} footer={null} width={860} centered maskClosable={false} zIndex={1050} styles={{body:{maxHeight:'72vh',overflowY:'auto'}}}>
      <Typography.Title level={5}>最便宜前 {topN} 家报价公司</Typography.Title>
      <Table size="small" rowKey="id" pagination={false} scroll={{x:'max-content'}} dataSource={history?.top_suppliers||[]} columns={[
        {title:'排名',dataIndex:'rank',align:'center'}, {title:'报价公司',dataIndex:'supplier'}, {title:'所在省市',render:(_,q)=>regionText(q)},num('含税单价','tax_included_price'),
        {title:'较最低价差额',align:'right',className:'num-cell',render:(_,q)=>formatNumber(new Decimal(q.tax_included_price).minus(history?.min_price||0).toFixed())}, {title:'询价人',dataIndex:'inquirer'},{title:'询价日期',dataIndex:'inquired_at',align:'center'},{title:'所属项目',dataIndex:'project_name'}, {title:'操作',render:(_,q)=><Button type="link" size="small" onClick={()=>openQuoteEdit(q)}>编辑</Button>},
      ]}/>
      <Space style={{margin:'16px 0 10px'}}><Typography.Text strong>全部历史报价流水</Typography.Text><Select allowClear showSearch placeholder="全部报价公司" value={historySupplier} onChange={setHistorySupplier} style={{width:200}} options={[...new Set(history?.quotes.map(q=>q.supplier))].map(value=>({value,label:value}))}/></Space>
      <Table size="small" rowKey="id" scroll={{x:'max-content'}} dataSource={(history?.quotes||[]).filter(q=>!historySupplier||q.supplier===historySupplier)} pagination={{pageSize:8,showSizeChanger:false}} columns={[
        {title:'报价日期',dataIndex:'inquired_at',align:'center'},{title:'报价公司',dataIndex:'supplier'},{title:'省市',render:(_,q)=>regionText(q)},num('原始报价','price'),{title:'含税 / 税点',render:(_,q)=>taxText(q)},num('折算含税价','tax_included_price'),{title:'询价人',dataIndex:'inquirer'},{title:'所属项目',dataIndex:'project_name'},{title:'货期 / 现货',dataIndex:'lead_time'},{title:'备注',dataIndex:'remark'},
        {title:'操作',align:'center',render:(_,q)=><Space><Button type="link" size="small" onClick={()=>openQuoteEdit(q)}>编辑</Button>{q.source_file&&<a href={vaultUrl(q.source_file,'view')} target="_blank" rel="noopener noreferrer">查看原稿</a>}<Popconfirm title="确认删除这条历史报价？" onConfirm={()=>removeQuote(q)}><Button danger size="small" loading={saving}>删除</Button></Popconfirm></Space>},
      ]}/>
    </Modal>
  </div>;
}
