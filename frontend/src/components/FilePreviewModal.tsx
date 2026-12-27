import {useEffect,useState} from 'react';
import {Alert,Button,Empty,Image,Modal,Space,Spin,Tabs,Tag} from 'antd';
import {api} from '../api/client';
import {vaultDisplayName,vaultFilename,vaultUrl} from '../utils/vault';

type Preview={source:string;name?:string;action?:string};
type Sheet={name:string;total_rows:number;truncated:boolean;rows:string[][]};
export default function FilePreviewModal({file,onClose}:{file?:Preview;onClose:()=>void}){
 const [sheets,setSheets]=useState<Sheet[]>([]),[loading,setLoading]=useState(false),[failed,setFailed]=useState(false);
 const source=file?.source||'',name=file?.name||vaultDisplayName(source),ext=(name.split('.').pop()||'').toLowerCase();
 const image=['png','jpg','jpeg','webp','gif'].includes(ext),pdf=ext==='pdf',excel=['xlsx','xlsm'].includes(ext);
 useEffect(()=>{let active=true;setSheets([]);setFailed(false);setLoading(false);if(file&&excel){setLoading(true);api<{sheets:Sheet[]}>(`/vault/preview-excel/${encodeURIComponent(vaultFilename(source))}`,undefined,{silentError:()=>true}).then(result=>{if(active)setSheets(result.sheets)}).catch(()=>{if(active)setFailed(true)}).finally(()=>{if(active)setLoading(false)})}return()=>{active=false}},[source,excel,!!file]);
 return <Modal open={!!file} onCancel={onClose} footer={null} centered maskClosable={false} width="82%" zIndex={1120} title={<Space wrap><span>{name}</span>{file?.action&&<Tag color="blue">{file.action}</Tag>}</Space>}><div style={{display:'flex',justifyContent:'flex-end',marginBottom:8}}><Space>{(image||pdf)&&<Button href={vaultUrl(source,'view')} target="_blank" rel="noopener noreferrer">新标签页打开</Button>}<Button href={vaultUrl(source,'download')}>下载原稿</Button></Space></div><div style={{height:'72vh',overflow:'auto',background:'#fafafa',textAlign:image?'center':'left'}}>{image?<Image src={vaultUrl(source,'view')} alt={name} style={{maxHeight:'68vh',objectFit:'contain'}}/>:pdf?<><iframe title={name} src={`${vaultUrl(source,'view')}#toolbar=1`} style={{width:'100%',height:'calc(100% - 32px)',border:0}}/><div style={{padding:6}}>若浏览器拦截内嵌 PDF，请点击右上角新标签页打开</div></>:excel?<Spin spinning={loading}>{failed?<Alert type="warning" message="表格无法预览，请下载原文件查看"/>:sheets.length?<Tabs items={sheets.map((sheet,index)=>({key:String(index),label:sheet.name,children:<>{sheet.truncated&&<Alert type="info" showIcon message="仅预览前 300 行、前 30 列，完整内容请下载查看"/>}<div style={{overflow:'auto',maxHeight:'60vh'}}><table className="vault-preview-table"><tbody>{sheet.rows.map((row,i)=><tr key={i}>{row.map((cell,j)=><td key={j}>{cell}</td>)}</tr>)}</tbody></table></div></>}))}/>:!loading&&<Empty description="暂无可预览内容"/>}</Spin>:<Empty description="该文件暂不支持快速预览，请下载原稿查看"/>}</div></Modal>
}
