import MaterialLimitImportModal from '../components/MaterialLimitImportModal';
import ReviewDrawer from '../components/ReviewDrawer';
import AuditLogDrawer from '../components/AuditLogDrawer';
import React, {useEffect, useMemo, useRef, useState} from 'react';
import {AutoComplete, Button, Card, Cascader, Col, DatePicker, Form, Input, InputNumber, Modal, Popconfirm, Row, Select, Space, Switch, Table, Tabs, Tag, Typography, Tooltip, message} from 'antd';
import {PlusOutlined, ReloadOutlined} from '@ant-design/icons';
import dayjs from 'dayjs';
import Decimal from 'decimal.js';
import {api} from '../api/client';
import {formatNumber} from '../utils/format';
import {chinaRegions} from '../constants/chinaRegions';

type Quote = {id:string; item_id:string; project_id:string; project_name:string; supplier:string; province:string; city:string; price:string; tax_included_price:string; tax_rate:string; is_tax_included:boolean; inquirer:string; inquired_at:string; created_at:string; remark:string; brand_region:string; rank?:number};
type Material = {id:string; project_id:string; project_name:string; category:string; name:string; spec:string; special_attr:string; unit:string; labor_unit_price:string; min_price:string; min_supplier:string; total_cost_tax_included:string; quotes:Quote[]; top_suppliers:Quote[]; supplier_quotes:{supplier:string; rank:number; history_count:number; active_quote:Quote}[]};
type Summary = {kpi:Record<string,any>; categories:string[]; suppliers:{name:string; province:string; city:string}[]; inquirers:string[]; rows:Material[]};
const empty:Summary={kpi:{},categories:[],suppliers:[],inquirers:[],rows:[]};
const fields=[['category','材料分类'],['name','分项名称'],['spec','规格'],['special_attr','特殊属性'],['unit','单位'],['labor_unit_price','劳务单价']];
const num = (title:string, dataIndex:string) => ({title,dataIndex,align:'right' as const,className:'num-cell',render:(v:string)=>v===''?'—':formatNumber(v)});
const json = (method:string,body?:unknown):RequestInit=>({method,headers:{'Content-Type':'application/json'},...(body===undefined?{}:{body:JSON.stringify(body)})});
const regionText=(q:{province:string;city:string})=>[q.province,q.city].filter(Boolean).join('·')||'—';
const taxText=(q:Quote)=>q.is_tax_included?'含'+formatNumber(q.tax_rate)+'%':'不含税'+formatNumber(q.tax_rate)+'%折算';

export default function MaterialLimitsPage({project,refreshKey}:{project:string;refreshKey?:number}) {
  const [summary,setSummary]=useState<Summary>(empty),[busy,setBusy]=useState(false),[saving,setSaving]=useState(false);
  const [scope,setScope]=useState('project'),[mode,setMode]=useState('latest'),[topN,setTopN]=useState(3),[region,setRegion]=useState<string[]>([]);
  const [category,setCategory]=useState('all'),[search,setSearch]=useState(''),[inquirer,setInquirer]=useState<string>();
  const [catalog,setCatalog]=useState<any[]>([]),[editor,setEditor]=useState<{mode:'create'|'quote'|'edit';item?:Material}>();
  const [historyKey,setHistoryKey]=useState<string>(),[historySupplier,setHistorySupplier]=useState<string>();
  const [importOpen,setImportOpen]=useState(false),[auditOpen,setAuditOpen]=useState(false),[review,setReview]=useState<any>();
  const [form]=Form.useForm(); const request=useRef(0);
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
  const rows=useMemo(()=>summary.rows.filter(r=>(category==='all'||r.category===category)&&(!inquirer||r.quotes.some(q=>q.inquirer===inquirer))&&[r.name,r.spec,r.special_attr,...r.quotes.flatMap(q=>[q.supplier,q.inquirer])].join(' ').toLowerCase().includes(search.trim().toLowerCase())),[summary,category,inquirer,search]);
  const history=summary.rows.find(r=>r.project_id+':'+r.id===historyKey);
  const converted=useMemo(()=>{try {const p=new Decimal(quotePrice||0);return formatNumber(p.mul(included===false?new Decimal(1).plus(new Decimal(taxRate||0).div(100)):1).toDecimalPlaces(2,Decimal.ROUND_HALF_UP).toFixed(2));}catch{return '—'}},[quotePrice,taxRate,included]);
  function openEditor(mode:'create'|'quote'|'edit',item?:Material){form.resetFields();form.setFieldsValue({...item,price:undefined,supplier:undefined,region:[],brand_region:'',is_tax_included:true,tax_rate:'13',inquirer:localStorage.getItem('material-limits-inquirer')||'',inquired_at:dayjs(),remark:''});setEditor({mode,item});}
  async function afterMutation(){await load();await api<any[]>('/material-limits/suppliers').then(setCatalog);}
  async function save(){
    let values:any;try{values=await form.validateFields()}catch{return} if(!editor)return;
    setSaving(true);
    try{const item=Object.fromEntries(fields.map(([k])=>[k,String(values[k]??'')]));item.labor_unit_price=String(values.labor_unit_price||'0.00');
      const quote={supplier:values.supplier,province:values.region?.[0]||'',city:values.region?.[1]||'',brand_region:values.brand_region||'',price:String(values.price),tax_rate:String(values.tax_rate??13),is_tax_included:values.is_tax_included,inquirer:values.inquirer||'',inquired_at:values.inquired_at.format('YYYY-MM-DD'),remark:values.remark||''};
      if(editor.mode==='edit')await api(base(editor.item!.project_id)+'/items/'+editor.item!.id,json('PATCH',item));
      else if(editor.mode==='quote')await api(base(editor.item!.project_id)+'/items/'+editor.item!.id+'/quotes',json('POST',quote));
      else await api(base(project)+'/items',json('POST',{...item,...(values.supplier?{quote}:{})}));
      if(editor.mode!=='edit'&&values.supplier)localStorage.setItem('material-limits-inquirer',values.inquirer||'');
      setEditor(undefined);message.success('保存成功');await afterMutation();
    }catch{}finally{setSaving(false)}
  }
  async function removeItem(item:Material){setSaving(true);try{await api(base(item.project_id)+'/items/'+item.id,json('DELETE'));message.success('已删除物料');await afterMutation()}catch{}finally{setSaving(false)}}
  async function removeQuote(q:Quote){setSaving(true);try{await api(base(q.project_id)+'/items/'+q.item_id+'/quotes/'+q.id,json('DELETE'));message.success('已删除报价，排行已重算');await afterMutation()}catch{}finally{setSaving(false)}}
  function openHistory(item:Material,supplier?:string){setHistoryKey(item.project_id+':'+item.id);setHistorySupplier(supplier)}
  const columns:any[]=[
    {title:'序号',key:'index',fixed:'left',width:60,align:'center',render:(_:any,__:any,i:number)=>i+1},
    {title:'分项名称',dataIndex:'name',fixed:'left',width:180},
    ...[['spec','规格'],['special_attr','特殊属性'],['unit','单位']].map(([dataIndex,title])=>({title,dataIndex,fixed:'left',width:dataIndex==='spec'?190:dataIndex==='special_attr'?130:60,align:dataIndex==='unit'?'center':'left'})),
    {title:'材料采购最低价',key:'min',fixed:'left',width:175,align:'right',className:'num-cell',render:(_:any,r:Material)=><div><strong style={{color:'#237804'}}>{r.min_price===''?'—':formatNumber(r.min_price)}</strong><div className="material-meta">{r.min_supplier||'暂无报价'} {r.top_suppliers.length>0&&<Button size="small" type="link" onClick={()=>openHistory(r)}>前 {topN} 家</Button>}</div></div>},
    ...summary.suppliers.map(s=>({title:<div><Tooltip title={(()=>{const info=catalog.find(x=>x.name===s.name);return info?<div>联系电话：{info.phone||'—'}<br/>详细地址：{info.address||'—'}</div>:'暂无联系方式'})()}>{s.name}</Tooltip><div><Tag>{regionText(s)}</Tag></div></div>,key:s.name,align:'right',className:'num-cell',render:(_:any,r:Material)=>{const c=r.supplier_quotes.find(x=>x.supplier===s.name);if(!c)return '—';const q=c.active_quote;return <div className={c.rank===1?'quote-first':c.rank<=topN?'quote-top':''}><Space size={4}><strong>{formatNumber(q.tax_included_price)}</strong><Button type="link" size="small" onClick={()=>openHistory(r,s.name)}>历史({c.history_count})</Button></Space><div className="material-meta">{taxText(q)}</div><div className="material-meta">{q.inquirer||'—'} · {q.inquired_at}</div></div>}})),
    {...num('劳务单价','labor_unit_price'),fixed:'right',width:100},
    {...num('成本合价(含税)','total_cost_tax_included'),fixed:'right',width:130},
    {title:'操作',key:'actions',fixed:'right',width:240,align:'center',render:(_:any,r:Material)=><Space size={4} wrap={false}><Button size="small" onClick={()=>openEditor('quote',r)}>录价</Button><Button size="small" onClick={()=>openHistory(r)}>历史价格</Button><Button size="small" onClick={()=>openEditor('edit',r)}>编辑</Button><Popconfirm title="确认删除物料及其全部报价？" onConfirm={()=>removeItem(r)}><Button size="small" danger disabled={saving}>删除</Button></Popconfirm></Space>},
  ];
  return <div className="material-limits-page"><MaterialLimitImportModal open={importOpen} onClose={()=>setImportOpen(false)} project={project} categories={summary.categories} onDone={x=>{setReview(x);window.dispatchEvent(new Event('workstudio-staging-changed'))}}/><ReviewDrawer item={review} open={!!review} onClose={()=>setReview(undefined)} onUpdate={setReview} onApproved={()=>{afterMutation().catch(()=>{});window.dispatchEvent(new Event('workstudio-staging-changed'))}}/><AuditLogDrawer open={auditOpen} onClose={()=>setAuditOpen(false)} project={project} defaultModule="material_limits" onReview={async id=>{const queue=await api<any[]>('/staging');const found=queue.find(x=>x.id===id);if(found)setReview(found);else message.warning('该单据已处理或已失效，无需重复核验')}}/>
    <div className="material-page-heading"><Typography.Title level={4} style={{margin:0}}>材料限定表</Typography.Title><Space><Button type="primary" onClick={()=>setImportOpen(true)}>智能导入</Button><Button icon={<PlusOutlined/>} onClick={()=>openEditor('create')}>手动录入</Button><Button onClick={()=>setAuditOpen(true)}>导入记录</Button><Button icon={<ReloadOutlined/>} loading={busy} onClick={()=>load(true).catch(()=>{})}>刷新</Button></Space></div>
    <div className="material-kpis">{[['已收录物料','total_items'],['报价公司数','total_suppliers'],['累计报价条数','total_quotes'],['最近询价日期','latest_inquired_at']].map(([label,k])=><Card size="small" key={k}><div className="material-meta">{label}</div><strong>{summary.kpi[k]||(k==='latest_inquired_at'?'—':0)}</strong></Card>)}</div>
    <Card size="small"><Tabs activeKey={category} onChange={setCategory} items={[{key:'all',label:'全部材料'},...summary.categories.map(c=>({key:c,label:c}))]}/>
    <Space wrap size="small" style={{marginBottom:12}}>
      <Select aria-label="数据范围" value={scope} onChange={setScope} options={[{value:'project',label:'当前项目'},{value:'all',label:'跨项目比价'}]} style={{width:125}}/>
      <Select aria-label="比价口径" value={mode} onChange={setMode} options={[{value:'latest',label:'按最新报价'},{value:'lowest',label:'按历史最低'}]} style={{width:130}}/>
      <Select aria-label="最便宜前几家" value={topN} onChange={setTopN} options={[3,5,10].map(value=>({value,label:'前 '+value+' 家'}))} style={{width:95}}/>
      <Cascader options={chinaRegions} value={region} onChange={v=>setRegion((v||[]) as string[])} changeOnSelect showSearch allowClear placeholder="报价公司地区" style={{width:190}}/>
      <Input allowClear value={search} onChange={e=>setSearch(e.target.value)} placeholder="搜索分项名称 / 规格 / 特殊属性 / 报价公司 / 询价人" style={{width:330}}/>
      <Select allowClear showSearch value={inquirer} onChange={setInquirer} placeholder="我方询价人" options={summary.inquirers.map(value=>({value,label:value}))} style={{width:130}}/>
      <span>共 {rows.length} 条</span><Button size="small" onClick={()=>{setScope('project');setMode('latest');setTopN(3);setRegion([]);setSearch('');setInquirer(undefined);setCategory('all')}}>重置</Button>
    </Space>
    <Table size="small" loading={busy} rowKey={r=>r.project_id+':'+r.id} dataSource={rows} columns={columns} tableLayout="auto" scroll={{x:'max-content'}} pagination={{pageSize:20,showSizeChanger:false}}/>
    </Card>
    <Modal title={editor?.mode==='edit'?'编辑物料':editor?.mode==='quote'?'新增报价':'录入物料 / 新增报价'} open={!!editor} centered maskClosable={false} width={680} zIndex={1100} styles={{body:{maxHeight:'72vh',overflowY:'auto',paddingTop:8,paddingRight:8}}} onCancel={()=>!saving&&setEditor(undefined)} onOk={save} confirmLoading={saving} cancelButtonProps={{disabled:saving}}>
      <Form form={form} layout="vertical" size="small">
        {editor?.item&&<div className="material-meta" style={{marginBottom:10}}>所属项目：{editor.item.project_name}</div>}
        <Row gutter={[14,0]}>{fields.map(([name,label])=><Col span={12} key={name}><Form.Item name={name} label={label} style={{marginBottom:12}} rules={name==='name'?[{required:true,whitespace:true,message:'请输入分项名称'}]:[]}>
          {name==='labor_unit_price'?<InputNumber stringMode min="0" style={{width:'100%'}} disabled={editor?.mode==='quote'}/>:<Input disabled={editor?.mode==='quote'}/>}
        </Form.Item></Col>)}</Row>
        {editor?.mode!=='edit'&&<><Typography.Title level={5}>报价信息{editor?.mode==='create'?'（可选）':''}</Typography.Title>
          <Row gutter={[14,0]}><Col span={12}><Form.Item name="supplier" label="报价公司" dependencies={['price']} rules={[({getFieldValue})=>({validator:(_,v)=>(editor?.mode==='quote'||(getFieldValue('price')!==undefined&&getFieldValue('price')!==null&&getFieldValue('price')!==''))&&!String(v||'').trim()?Promise.reject(new Error('请输入报价公司')):Promise.resolve()})]}><AutoComplete options={catalog.map(s=>({value:s.name}))} filterOption={(input,option)=>String(option?.value).includes(input)} onSelect={value=>{const s=catalog.find(x=>x.name===value);form.setFieldsValue({region:[s.province,s.city].filter(Boolean),brand_region:s.brand_region||''})}}><Input placeholder="输入或选择公司"/></AutoComplete></Form.Item></Col>
          <Col span={12}><Form.Item name="region" label="公司所在地"><Cascader options={chinaRegions} changeOnSelect showSearch placeholder="选择省 / 市"/></Form.Item></Col>
          <Col span={12}><Form.Item name="brand_region" label="品牌 / 地区备注"><Input/></Form.Item></Col>
          <Col span={12}><Form.Item name="price" label="原始单价" dependencies={['supplier']} rules={[({getFieldValue})=>({validator:(_,v)=>getFieldValue('supplier')&&(v===undefined||v===null||v==='')?Promise.reject(new Error('请输入原始单价')):Promise.resolve()})]}><InputNumber stringMode min="0" style={{width:'100%'}}/></Form.Item></Col>
          <Col span={12}><Form.Item name="is_tax_included" label="原价是否含税" valuePropName="checked"><Switch checkedChildren="含税" unCheckedChildren="不含税"/></Form.Item></Col>
          <Col span={12}><Form.Item name="tax_rate" label="税点（%）" rules={[{required:true,message:'请输入税点'}]}><InputNumber stringMode min="0" style={{width:'100%'}}/></Form.Item></Col>
          <Col span={24}><div className="material-converted">折算含税价：¥ {converted}</div></Col>
          <Col span={12}><Form.Item name="inquirer" label="我方询价人"><Input/></Form.Item></Col>
          <Col span={12}><Form.Item name="inquired_at" label="询价日期" rules={[{required:true,message:'请选择询价日期'}]}><DatePicker format="YYYY-MM-DD" style={{width:'100%'}} getPopupContainer={trigger=>trigger.parentElement!}/></Form.Item></Col>
          <Col span={24}><Form.Item name="remark" label="报价备注"><Input.TextArea rows={2}/></Form.Item></Col></Row>
        </>}
      </Form>
    </Modal>
    <Modal title={'历史价格与比价详情'+(history?' · '+history.name:'')} open={!!historyKey&&!!history} onCancel={()=>setHistoryKey(undefined)} footer={null} width={860} centered maskClosable={false} zIndex={1050} styles={{body:{maxHeight:'72vh',overflowY:'auto'}}}>
      <Typography.Title level={5}>最便宜前 {topN} 家报价公司</Typography.Title>
      <Table size="small" rowKey="id" pagination={false} scroll={{x:'max-content'}} dataSource={history?.top_suppliers||[]} columns={[
        {title:'排名',dataIndex:'rank',align:'center'}, {title:'报价公司',dataIndex:'supplier'}, {title:'所在省市',render:(_,q)=>regionText(q)},num('含税单价','tax_included_price'),
        {title:'较最低价差额',align:'right',className:'num-cell',render:(_,q)=>formatNumber(new Decimal(q.tax_included_price).minus(history?.min_price||0).toFixed())}, {title:'询价人',dataIndex:'inquirer'},{title:'询价日期',dataIndex:'inquired_at',align:'center'},{title:'所属项目',dataIndex:'project_name'},
      ]}/>
      <Space style={{margin:'16px 0 10px'}}><Typography.Text strong>全部历史报价流水</Typography.Text><Select allowClear showSearch placeholder="全部报价公司" value={historySupplier} onChange={setHistorySupplier} style={{width:200}} options={[...new Set(history?.quotes.map(q=>q.supplier))].map(value=>({value,label:value}))}/></Space>
      <Table size="small" rowKey="id" scroll={{x:'max-content'}} dataSource={(history?.quotes||[]).filter(q=>!historySupplier||q.supplier===historySupplier)} pagination={{pageSize:8,showSizeChanger:false}} columns={[
        {title:'报价日期',dataIndex:'inquired_at',align:'center'},{title:'报价公司',dataIndex:'supplier'},{title:'省市',render:(_,q)=>regionText(q)},num('原始报价','price'),{title:'含税 / 税点',render:(_,q)=>taxText(q)},num('折算含税价','tax_included_price'),{title:'询价人',dataIndex:'inquirer'},{title:'所属项目',dataIndex:'project_name'},{title:'货期 / 现货',dataIndex:'lead_time'},{title:'备注',dataIndex:'remark'},
        {title:'操作',align:'center',render:(_,q)=><Popconfirm title="确认删除这条历史报价？" onConfirm={()=>removeQuote(q)}><Button danger size="small" loading={saving}>删除</Button></Popconfirm>},
      ]}/>
    </Modal>
  </div>;
}
