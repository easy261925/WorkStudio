import {useState} from 'react';
import {Alert, Button, Col, Drawer, Input, Radio, Row, Space, Table, Upload, message} from 'antd';
import {UploadOutlined} from '@ant-design/icons';
import Decimal from 'decimal.js';
import {api} from '../api/client';
import {formatNumber} from '../utils/format';
import FilePreviewModal from './FilePreviewModal';
import RecognitionModelSelect from './RecognitionModelSelect';

type Props={open:boolean;project:string;onClose:()=>void;onDone:()=>void};
export default function ReceiptReviewDrawer({open,project,onClose,onDone}:Props){
 const [source,setSource]=useState<any>(),[receipt,setReceipt]=useState<any>({}),[model,setModel]=useState(''),[matches,setMatches]=useState<any>({matched_records:[],all_unpaid_before_date:[]}),[selected,setSelected]=useState<React.Key[]>([]),[all,setAll]=useState(false),[busy,setBusy]=useState(false);
 const [previewOpen,setPreviewOpen]=useState(false);
 const base=`/projects/${encodeURIComponent(project)}/material-summary/receipts`;
 const upload=async(file:File)=>{setBusy(true);try{const body=new FormData();body.append('file',file);setSource(await api(base+'/upload',{method:'POST',body}));setReceipt({});setMatches({matched_records:[],all_unpaid_before_date:[]});setSelected([])}finally{setBusy(false)}};
 const recognize=async()=>{setBusy(true);try{const res=await api<any>(base+'/reparse',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({...source,model})});setReceipt(res.receipt);setMatches(res);setSelected(res.suggested_record_ids||[])}finally{setBusy(false)}};
 const match=async()=>{const res=await api<any>(base+'/match',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(receipt)});setMatches(res);setSelected(res.suggested_record_ids||[])};
 const rows=all?matches.all_unpaid_before_date:matches.matched_records;
 const number=(v:any)=>{try{return new Decimal(v||0)}catch{return new Decimal(0)}};
 const selectedRows=(matches.all_unpaid_before_date||[]).filter((r:any)=>selected.includes(r.id));const total=selectedRows.reduce((sum:Decimal,r:any)=>sum.plus(number(r.unpaid_amount)),new Decimal(0));const amount=number(receipt.amount);const diff=amount.minus(total);
 const confirm=async()=>{if(!source||!receipt.pay_date||!receipt.amount||!selected.length){message.warning('请填写付款日期、金额并选择待付材料');return}setBusy(true);try{await api(base,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({...source,...receipt,linked_record_ids:selected})});message.success('电子回执已核销');setSource(undefined);setReceipt({});setSelected([]);onDone();onClose()}finally{setBusy(false)}};
 const cols:any[]=[['batch_date','申请批次'],['category','类别'],['area','区域'],['material_name','材料名称'],['spec','规格型号'],['quantity','数量'],['unit_price','单价'],['total_amount','合价'],['unpaid_amount','待付金额'],['supplier','供应商']].map(([dataIndex,title])=>({title,dataIndex,align:['quantity','unit_price','total_amount','unpaid_amount'].includes(dataIndex)?'right':'left',render:['quantity','unit_price','total_amount','unpaid_amount'].includes(dataIndex)?formatNumber:undefined}));
 return <Drawer title="上传电子回执并核销" width="75%" open={open} maskClosable={false} zIndex={1050} onClose={onClose} footer={<Space wrap style={{width:'100%',justifyContent:'space-between'}}><span>回执金额：¥ {amount.toFixed(2)} ｜ 已勾选待付合计：¥ {total.toFixed(2)}（差额 ¥ {diff.toFixed(2)}）</span><Space><Button onClick={onClose}>取消</Button><Button type="primary" loading={busy} onClick={confirm}>确认核销并标记为已付款</Button></Space></Space>}>
 <div className="application-upload"><Upload.Dragger accept=".pdf,.png,.jpg,.jpeg,.webp" showUploadList={false} beforeUpload={file=>{upload(file);return false}}><UploadOutlined/> 点击或拖拽上传回执截图或 PDF（不会自动识别）</Upload.Dragger></div>
 {source&&<div style={{margin:'8px 0'}}>{source.original_filename}　<Button type="link" size="small" onClick={()=>setPreviewOpen(true)}>快速预览</Button></div>}
 <Space style={{margin:'12px 0'}}><RecognitionModelSelect open={open} value={model} onChange={setModel}/><Button type="primary" disabled={!source} loading={busy} onClick={recognize}>开始智能识别</Button></Space>
 <Row gutter={[12,12]}>{[['pay_date','付款日期'],['supplier','收款方户名'],['amount','付款金额（元）'],['receipt_no','凭证号/流水号'],['payer','付款方户名'],['remark','用途/摘要']].map(([key,label])=><Col span={8} key={key}><label>{label}</label><Input placeholder={key==='pay_date'?'YYYY-MM-DD':label} value={receipt[key]||''} onChange={e=>setReceipt({...receipt,[key]:e.target.value})}/></Col>)}</Row>
 <Space wrap style={{margin:'16px 0'}}><Button onClick={match}>重新匹配待付材料</Button><Radio.Group value={all?'all':'matched'} onChange={e=>setAll(e.target.value==='all')} options={[{value:'matched',label:`仅看同收款方（${matches.matched_records?.length||0}条）`},{value:'all',label:`查看该付款日期前全部未付材料（${matches.all_unpaid_before_date?.length||0}条）`}]}/></Space>
 {matches.match_summary&&<Alert style={{marginBottom:12}} type={matches.suggested_record_ids?.length?'success':'info'} showIcon message={matches.match_summary}/>}
 <Table pagination={{pageSize:20,showSizeChanger:true,pageSizeOptions:[20,50,100]}} size="small" bordered rowKey="id" scroll={{x:'max-content'}} dataSource={rows} columns={cols} rowSelection={{selectedRowKeys:selected,preserveSelectedRowKeys:true,onChange:setSelected}}/>
 <FilePreviewModal file={previewOpen&&source?{source:source.source_file,name:source.original_filename,action:"回执核销"}:undefined} onClose={()=>setPreviewOpen(false)}/>
 </Drawer>
}
