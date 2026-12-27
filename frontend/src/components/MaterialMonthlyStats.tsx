import {Button, Select, Space, Table, Tag} from 'antd';
import {formatNumber} from '../utils/format';

type Props={data:any;year?:string;onYear:(year:string|undefined)=>void;month?:number;onMonth:(month:number|undefined)=>void};
export default function MaterialMonthlyStats({data,year,onYear,month,onMonth}:Props){
 const columns:any[]=[
  {title:'月份',dataIndex:'month_label',align:'center',render:(v:string)=><strong>{v}</strong>},
  {title:'申请条数',dataIndex:'record_count',align:'right',render:(v:number)=><span className="num-cell">{v}</span>},
  ...([['paid_count','已付条数','success'],['partial_count','部分支付','warning'],['unpaid_count','未付条数','error']] as const).map(([dataIndex,title,color])=>({title,dataIndex,align:'right',render:(v:number)=><Tag color={v?color:'default'}>{v} 条</Tag>})),
  ...([['applied_amount','申请金额'],['paid_amount','已付金额'],['unpaid_amount','未付金额']] as const).map(([dataIndex,title])=>({title,dataIndex,align:'right',render:(v:string)=><span className="num-cell">{formatNumber(v)}</span>}))
 ];
 return <div className="material-monthly"><div className="material-monthly-toolbar"><Space wrap><span className="material-monthly-label">统计年份</span><Select aria-label="统计年份" value={year||data.stats?.year} onChange={onYear} style={{width:130}} options={(data.available_years||[]).map((x:string)=>({value:x,label:`${x}年`}))}/><span className="material-monthly-label">月份</span><Select aria-label="统计月份" allowClear placeholder="全部月份" value={month} onChange={onMonth} style={{width:130}} options={Array.from({length:12},(_,i)=>({value:i+1,label:`${i+1}月`}))}/><Button onClick={()=>{onYear(undefined);onMonth(undefined)}}>重置</Button></Space><span className="material-monthly-hint">条数按申请月份和当前支付状态统计；金额按申请及付款月份统计</span></div><Table className="material-monthly-table" size="small" bordered pagination={false} scroll={{x:'max-content'}} dataSource={(data.stats?.monthly||[]).filter((r:any)=>!month||r.month===month)} rowKey="month" columns={columns}/></div>
}
