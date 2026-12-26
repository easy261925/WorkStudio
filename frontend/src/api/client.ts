import {message} from 'antd';
export const API='http://localhost:8000/api';
export async function api<T>(path:string, init?:RequestInit):Promise<T>{const r=await fetch(API+path,init);if(!r.ok){const e=await r.json().catch(()=>({detail:'请求失败'}));const detail=typeof e.detail==='string'?e.detail:'请求失败';message.error(detail);throw new Error(detail)}return r.json()}
export function debounce<T extends(...a:any[])=>any>(fn:T,wait=300){let t:number|undefined;return(...a:Parameters<T>)=>{window.clearTimeout(t);t=window.setTimeout(()=>fn(...a),wait)}}
