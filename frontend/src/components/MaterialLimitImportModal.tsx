import {orderRecognitionModels,defaultRecognitionModel} from './modelOrder';
import {useEffect,useState} from 'react';
import {AutoComplete,Button,Cascader,Col,DatePicker,Form,Input,InputNumber,Modal,Row,Select,Space,Switch,Upload,message} from 'antd';
import {FileOutlined,InboxOutlined} from '@ant-design/icons';
import dayjs from 'dayjs';
import {api,API} from '../api/client';
import {chinaRegions} from '../constants/chinaRegions';
import CategoryAutoComplete from './CategoryAutoComplete';
export default function MaterialLimitImportModal({open,onClose,project,categories,onDone}:{open:boolean;onClose:()=>void;project:string;categories:string[];onDone:(item:any)=>void}){
 const [form]=Form.useForm(),[file,setFile]=useState<File>(),[models,setModels]=useState<any[]>([]),[suppliers,setSuppliers]=useState<any[]>([]),[loading,setLoading]=useState(false);
 useEffect(()=>{if(open){form.resetFields();setFile(undefined);form.setFieldsValue({default_is_tax_included:true,default_tax_rate:'13',inquirer:localStorage.getItem('material-limits-inquirer')||'',inquired_at:dayjs()});api<any[]>('/ingest/models').then(x=>{setModels(orderRecognitionModels(x));form.setFieldValue('model',defaultRecognitionModel(x))}).catch(()=>{});api<any[]>('/material-limits/suppliers').then(setSuppliers).catch(()=>{});}else{setFile(undefined);form.resetFields()}},[open]);
 const submit=async()=>{let values;try{values=await form.validateFields()}catch{return}if(!file){message.warning('请先选择询价单附件');return}setLoading(true);try{const data=new FormData();data.append('file',file);for(const k of ['model','default_category','default_supplier','default_tax_rate','inquirer'])data.append(k,String(values[k]??''));data.append('default_is_tax_included',String(values.default_is_tax_included));data.append('default_province',values.region?.[0]||'');data.append('default_city',values.region?.[1]||'');data.append('inquired_at',values.inquired_at.format('YYYY-MM-DD'));const r=await fetch(API+'/projects/'+encodeURIComponent(project)+'/material-limits/ingest',{method:'POST',body:data});const item=await r.json();if(!r.ok)throw new Error(typeof item.detail==='string'?item.detail:'识别失败，请稍后重试');localStorage.setItem('material-limits-inquirer',values.inquirer||'');setFile(undefined);form.resetFields();onClose();onDone(item)}catch(e){message.error(e instanceof Error?e.message:'识别失败')}finally{setLoading(false)}};
 return <Modal title="智能导入询价单" open={open} centered maskClosable={false} width={640} styles={{body:{maxHeight:'72vh',overflowY:'auto',paddingTop:8,paddingRight:8}}} onCancel={()=>!loading&&onClose()} onOk={submit} okText="开始识别" confirmLoading={loading} cancelButtonProps={{disabled:loading}} closable={!loading}>
 <Form form={form} layout="vertical" size="small"><Row gutter={[14,0]}>
 <Col span={12}><Form.Item label="解析模型" name="model" rules={[{required:true,message:'请选择解析模型'}]}><Select options={orderRecognitionModels(models).map(m=>({value:m.model_id,label:m.label+(m.is_free&&!m.label.includes('免费')?'（免费）':'')}))}/></Form.Item></Col>
 <Col span={12}><Form.Item label="默认材料分类" name="default_category"><CategoryAutoComplete categories={categories}/></Form.Item></Col>
 <Col span={12}><Form.Item label="默认报价公司" name="default_supplier"><AutoComplete options={suppliers.map(s=>({value:s.name}))} filterOption={(v,o)=>String(o?.value).includes(v)} onSelect={v=>{const s=suppliers.find(x=>x.name===v);form.setFieldValue('region',[s.province,s.city].filter(Boolean))}}><Input/></AutoComplete></Form.Item></Col>
 <Col span={12}><Form.Item label="公司所在地" name="region"><Cascader options={chinaRegions} changeOnSelect showSearch allowClear placeholder="选择省 / 市"/></Form.Item></Col>
 <Col span={12}><Form.Item label="默认原价含税" name="default_is_tax_included" valuePropName="checked"><Switch checkedChildren="含税" unCheckedChildren="不含税"/></Form.Item></Col>
 <Col span={12}><Form.Item label="税点（%）" name="default_tax_rate" rules={[{required:true,message:'请输入税点'}]}><InputNumber stringMode min="0" style={{width:'100%'}}/></Form.Item></Col>
 <Col span={12}><Form.Item label="我方询价人" name="inquirer"><Input/></Form.Item></Col>
 <Col span={12}><Form.Item label="询价日期" name="inquired_at" rules={[{required:true,message:'请选择询价日期'}]}><DatePicker format="YYYY-MM-DD" style={{width:'100%'}}/></Form.Item></Col>
 </Row></Form>
 <div className="compact-upload-wrap"><Upload.Dragger disabled={loading} accept=".xlsx,.xls,.csv,.pdf,.docx,.png,.jpg,.jpeg,.webp" maxCount={1} fileList={[]} showUploadList={false} beforeUpload={f=>{setFile(f);return false}}><InboxOutlined style={{fontSize:24,color:'#1677ff'}}/><div>点击或拖拽询价单到此处</div><small>支持表格、文档、PDF 和图片</small></Upload.Dragger></div>
 {file&&<div style={{marginTop:8,padding:'6px 10px',background:'#fafafa',borderRadius:6,display:'flex',alignItems:'center',gap:8}}><FileOutlined/><span style={{flex:1,minWidth:0,overflowWrap:'anywhere'}}>{file.name}</span><small>{(file.size/1024).toFixed(1)} KB</small><Button size="small" disabled={loading} onClick={()=>setFile(undefined)}>移除</Button></div>}
 </Modal>
}


