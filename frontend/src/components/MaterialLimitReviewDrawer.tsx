import {orderRecognitionModels,defaultRecognitionModel} from './modelOrder';
import {useEffect,useRef,useState} from 'react';
import {Alert,Button,Cascader,DatePicker,Drawer,Input,InputNumber,Popconfirm,Select,Space,Switch,Table,Tag,message} from 'antd';
import dayjs from 'dayjs';
import Decimal from 'decimal.js';
import {api} from '../api/client';
import {vaultDisplayName,vaultUrl} from '../utils/vault';
import {formatNumber} from '../utils/format';
import {chinaRegions} from '../constants/chinaRegions';
import CategoryAutoComplete from './CategoryAutoComplete';
export default function MaterialLimitReviewDrawer({item,open,onClose,onUpdate,onApproved}:{item:any;open:boolean;onClose:()=>void;onUpdate:(x:any)=>void;onApproved?:()=>void}){
 const [payload,setPayload]=useState<any>({items:[]}),[models,setModels]=useState<any[]>([]),[model,setModel]=useState(''),[busy,setBusy]=useState(false),[batchCategory,setBatchCategory]=useState('');const lock=useRef(false);
 useEffect(()=>{setPayload(item?.payload||{items:[]});setModel('');},[item]);
 useEffect(()=>{if(open)api<any[]>('/ingest/models').then(x=>{setModels(orderRecognitionModels(x));setModel((current:string)=>current||defaultRecognitionModel(x))}).catch(()=>{})},[open]);
 const [registeredCategories,setRegisteredCategories]=useState<string[]>([]);
 useEffect(()=>{if(!open)return;let active=true;api<{name:string}[]>('/material-limits/categories').then(x=>{if(active)setRegisteredCategories(x.map(c=>c.name))}).catch(()=>{});return()=>{active=false}},[open]);
 const categories=[...new Set([...registeredCategories,...(payload.items||[]).map((row:any)=>String(row.category||'').trim()).filter(Boolean)])];
 const patch=(key:string,value:any)=>setPayload((p:any)=>({...p,[key]:value}));
 const rowPatch=(index:number,key:string,value:any)=>setPayload((p:any)=>({...p,items:p.items.map((r:any,i:number)=>i===index?{...r,[key]:value}:r)}));
 const mutate=async(action:()=>Promise<void>)=>{if(lock.current)return;lock.current=true;setBusy(true);try{await action()}catch(e){if(e instanceof Error&&e.message!=='request failed')message.error(e.message)}finally{lock.current=false;setBusy(false)}};
 const approve=()=>mutate(async()=>{if(!payload.supplier?.trim())throw new Error('请输入报价公司');if(!payload.inquired_at)throw new Error('请选择询价日期');if(!payload.items?.length)throw new Error('请至少保留一条物料明细');for(const r of payload.items){if(!r.name?.trim()||r.price===''||r.price==null)throw new Error('请补全所有物料的分项名称与原始单价')}const result=await api<any>('/staging/'+item.id+'/approve',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({payload})});message.success('已入账 '+result.summary.count+' 条物料报价');onApproved?.();onClose()});
 const reparse=()=>mutate(async()=>{const next=await api<any>('/staging/'+item.id+'/reparse',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({model})});onUpdate(next)});
 if(!item)return null;
 const source=item.vault_path||'';
 const cols:any[]=[{title:'匹配状态',key:'match',align:'center',render:(_:any,r:any)=><Tag color={r.match_status==='existing'?'blue':'green'}>{r.match_status==='existing'?'追加报价':'新物料'}</Tag>},
 ...[['category','材料分类'],['name','分项名称'],['spec','规格'],['special_attr','特殊属性'],['unit','单位'],['price','原始单价']].map(([key,title])=>({title,key,align:key==='price'?'right':'left',render:(_:any,r:any,i:number)=>key==='price'?<InputNumber stringMode min="0" value={r[key]} onChange={v=>rowPatch(i,key,v??'')} style={{width:115}}/>:key==='category'?<CategoryAutoComplete aria-label={title} categories={categories} value={r[key]||''} onChange={v=>rowPatch(i,key,v)} style={{minWidth:130}}/>:<Input aria-label={title} value={r[key]} style={{minWidth:key==='name'?150:100}} onChange={e=>rowPatch(i,key,e.target.value)}/>})),
 {title:'折算含税价',className:'num-cell',align:'right',render:(_:any,r:any)=>{try{if(r.price==='')return '—';return formatNumber(new Decimal(r.price).mul(payload.is_tax_included?1:new Decimal(1).plus(new Decimal(payload.tax_rate||0).div(100))).toDecimalPlaces(2,Decimal.ROUND_HALF_UP).toFixed())}catch{return '—'}}},
 ...[['brand_region','品牌 / 产地'],['lead_time','货期 / 现货'],['remark','备注']].map(([key,title])=>({title,key,render:(_:any,r:any,i:number)=><Input aria-label={title} value={r[key]} style={{minWidth:130}} onChange={e=>rowPatch(i,key,e.target.value)}/>})),
 {title:'操作',align:'center',render:(_:any,__:any,i:number)=><Button size="small" danger onClick={()=>patch('items',payload.items.filter((_:any,n:number)=>n!==i))}>删除行</Button>}];
 return <Drawer title="询价单核验分屏" open={open} width="96%" onClose={()=>!busy&&onClose()} maskClosable={false} closable={!busy} footer={<Space style={{display:'flex',justifyContent:'flex-end'}}><Popconfirm title="确认删除该待核验单据？删除后需重新上传才能入账" onConfirm={()=>mutate(async()=>{await api('/staging/'+item.id,{method:'DELETE'});message.success('已删除该待核验单据');onApproved?.();onClose()})}><Button danger disabled={busy}>删除此单据</Button></Popconfirm><Button disabled={busy} onClick={onClose}>取消</Button><Button type="primary" loading={busy} onClick={approve}>确认入账</Button></Space>}>
 <Space wrap style={{marginBottom:12}}><Tag>当前模型：{item.parsed_by_model||'未选择'}</Tag><Select value={model} onChange={setModel} options={orderRecognitionModels(models).map(m=>({value:m.model_id,label:m.label+(m.is_free&&!m.label.includes('免费')?'（免费）':'')}))} style={{width:220}}/><Button onClick={reparse} disabled={busy||!model}>重新解析</Button><TypographyFileName path={source}/>{source&&<><Button type="link" href={vaultUrl(source,'view')} target="_blank" rel="noopener noreferrer">新标签页查看原稿</Button><Button href={vaultUrl(source,'download')} target="_blank" rel="noopener noreferrer">下载原稿</Button></>}</Space>
 {item.validation_warnings?.map((w:string,i:number)=><Alert key={i} type="warning" showIcon message={w} style={{marginBottom:8}}/>)}
 <div style={{flex:1,minWidth:0}}><fieldset disabled={busy} style={{border:0,padding:0,minWidth:0}}><Space wrap style={{marginBottom:12}}>
 <label>报价公司 <Input value={payload.supplier} onChange={e=>patch('supplier',e.target.value)} style={{width:180}}/></label>
 <label>公司所在地 <Cascader options={chinaRegions} changeOnSelect showSearch value={[payload.province,payload.city].filter(Boolean)} onChange={v=>setPayload((p:any)=>({...p,province:v?.[0]||'',city:v?.[1]||''}))} style={{width:190}}/></label>
 {[['phone','联系电话'],['address','详细地址'],['tax_id','纳税人识别号'],['bank_name','开户行'],['bank_account','银行账号']].map(([key,label])=><label key={key}>{label} <Input value={payload[key]} onChange={e=>patch(key,e.target.value)} style={{width:key==='address'?260:160}}/></label>)}<label>我方询价人 <Input value={payload.inquirer} onChange={e=>patch('inquirer',e.target.value)} style={{width:110}}/></label>
 <label>询价日期 <DatePicker value={payload.inquired_at?dayjs(payload.inquired_at):null} onChange={v=>patch('inquired_at',v?.format('YYYY-MM-DD')||'')}/></label>
 <label>原价是否含税 <Switch checked={payload.is_tax_included} onChange={v=>patch('is_tax_included',v)} checkedChildren="含税" unCheckedChildren="不含税"/></label>
 <label>税点（%） <InputNumber stringMode min="0" value={payload.tax_rate} onChange={v=>patch('tax_rate',v??'')} style={{width:90}}/></label>
 </Space><Space style={{marginBottom:12}}><CategoryAutoComplete placeholder="统一材料分类" categories={categories} value={batchCategory} onChange={setBatchCategory} style={{width:180}}/><Button size="small" onClick={()=>patch('items',payload.items.map((r:any)=>({...r,category:batchCategory})))}>应用到所有行</Button></Space><Table size="small" tableLayout="auto" rowKey={(_,i)=>String(i)} dataSource={payload.items||[]} columns={cols} scroll={{x:'max-content'}} pagination={false}/><Button size="small" style={{marginTop:10}} onClick={()=>patch('items',[...payload.items,{category:'',name:'',spec:'',special_attr:'',unit:'',price:'',labor_unit_price:'0.00',brand_region:'',lead_time:'',remark:'',match_status:'new'}])}>+ 新增一行</Button></fieldset></div>
 </Drawer>
}

function TypographyFileName({path}:{path:string}){return <span>{vaultDisplayName(path)||'未找到原稿'}</span>}


