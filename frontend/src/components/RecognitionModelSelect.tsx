import {orderRecognitionModels,defaultRecognitionModel} from './modelOrder';
import {useEffect,useState} from 'react';
import {Select} from 'antd';
import {api} from '../api/client';

type Model = {model_id:string;label:string;provider?:string;is_local?:boolean;is_free?:boolean;is_available?:boolean};

export default function RecognitionModelSelect({open,value,onChange}:{open:boolean;value:string;onChange:(value:string)=>void}) {
  const [models,setModels]=useState<Model[]>([]);
  const [loading,setLoading]=useState(false);
  useEffect(()=>{
    if(!open)return;
    let active=true;
    setLoading(true);
    api<Model[]>('/ingest/models').then(list=>{
      if(!active)return;
      setModels(orderRecognitionModels(list));
      onChange(defaultRecognitionModel(list));
    }).catch(error=>console.error('加载识别模型列表失败：',error)).finally(()=>{if(active)setLoading(false)});
    return()=>{active=false};
  },[open]);
  return <Select aria-label="选择识别模型" value={value||undefined} onChange={onChange} placeholder="选择识别模型" loading={loading} style={{width:300,maxWidth:'100%'}} options={orderRecognitionModels(models).map(m=>({value:m.model_id,label:m.label,disabled:m.is_available===false}))} notFoundContent={loading?'正在加载模型':'暂无可用模型，请检查本地服务或云端配置'}/>;
}


