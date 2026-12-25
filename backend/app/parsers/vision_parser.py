from pathlib import Path
from dotenv import load_dotenv
REPO_ROOT=Path(__file__).resolve().parents[3]
load_dotenv(REPO_ROOT / ".env", override=True)
import os
from pathlib import Path
from .base import ParseResult

def _split(name): return [x.strip() for x in os.getenv(name,'').split(',') if x.strip()]
def available_models():
    load_dotenv(REPO_ROOT / ".env", override=True)
    load_dotenv(Path.cwd() / ".env", override=True)
    local=_split('WORKSTUDIO_LOCAL_LLM_MODEL') or ['qwen3-vl:8b']; cloud=_split('WORKSTUDIO_LLM_MODEL')
    out=[{'provider':'local','label':f'本地免费: {m}','model_id':f'local:{m}','is_default':i==0} for i,m in enumerate(local)]
    key=bool(os.getenv('WORKSTUDIO_LLM_API_KEY')); out += [{'provider':'cloud','label':f'云端: {m}'+(' (未配置Key)' if not key else ''),'model_id':f'cloud:{m}','is_default':False} for m in cloud]
    return out
def parse(path: Path, model_id=None) -> ParseResult:
    model_id=model_id or available_models()[0]['model_id']; provider,_,model=model_id.partition(':')
    if provider=='local':
        base=os.getenv('WORKSTUDIO_LOCAL_LLM_BASE_URL','http://localhost:11434/v1')
        try:
            import httpx
            httpx.get(base.rstrip('/')+'/models',timeout=1.5)
        except Exception:
            return ParseResult(module='adhoc', uncertain_fields=['date','supplier','amount','items'], validation_warnings=[f'本地 Ollama 模型 {model} 不可用，请启动 Ollama 或切换云端模型后重试'], confidence=0.0, source_anchors=[{'page':1}])
    elif provider=='cloud' and not os.getenv('WORKSTUDIO_LLM_API_KEY'):
        return ParseResult(module='adhoc', uncertain_fields=['date','supplier','amount','items'], validation_warnings=['未配置云端 API Key，已降级为人工补录'], confidence=0.0, source_anchors=[{'page':1}])
    return ParseResult(module='adhoc', uncertain_fields=['date','supplier','amount','items'], validation_warnings=[f'模型 {model_id} 返回待人工确认草稿'], confidence=0.1, source_anchors=[{'page':1}])
