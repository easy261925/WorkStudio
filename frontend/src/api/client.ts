import {message} from 'antd';
export const API='http://localhost:8000/api';
export class ApiError extends Error { constructor(public status:number,public detail:unknown){super(typeof detail==='string'?detail:typeof detail==='object'&&detail!==null&&'message' in detail?String(detail.message):'请求失败')} }
export async function api<T>(path:string, init?:RequestInit, options?:{silentError?:(error:ApiError)=>boolean}):Promise<T>{const r=await fetch(API+path,init);if(!r.ok){const e=await r.json().catch(()=>({detail:'请求失败'}));const error=new ApiError(r.status,e.detail);if(!options?.silentError?.(error))message.error(error.message);throw error}return r.json()}
export function debounce<T extends(...a:any[])=>any>(fn:T,wait=300){let t:number|undefined;return(...a:Parameters<T>)=>{window.clearTimeout(t);t=window.setTimeout(()=>fn(...a),wait)}}
