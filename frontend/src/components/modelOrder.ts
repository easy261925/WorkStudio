export type RecognitionModel = {model_id:string;label:string;is_local?:boolean;is_free?:boolean;provider?:string;is_available?:boolean;is_default?:boolean};
export function orderRecognitionModels(models: RecognitionModel[]): RecognitionModel[] {
  return [...models].sort((a,b) => Number(Boolean(a.is_local || a.provider === 'local') && a.is_free) - Number(Boolean(b.is_local || b.provider === 'local') && b.is_free));
}

export function defaultRecognitionModel(models: RecognitionModel[]): string {
 const available=models.filter(m=>m.is_available!==false&&!m.is_local&&m.provider!=='local'&&!m.model_id.startsWith('local:'));
 return (available.find(m=>/glm/i.test(m.model_id))||available[0])?.model_id||'';
}
