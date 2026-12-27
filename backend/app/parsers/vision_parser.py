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
    import httpx
    from .llm_client import ollama_root
    out = []
    try:
        response = httpx.get(ollama_root() + '/api/tags', timeout=2)
        response.raise_for_status()
        installed = response.json().get('models', [])
        names = list(dict.fromkeys(m.get('name') or m.get('model') for m in installed if isinstance(m, dict) and (m.get('name') or m.get('model'))))
        out = [{'provider':'local','label':f'本地免费: {m}','model_id':f'local:{m}','is_free':True,'is_local':True,'is_available':True,'is_default':False} for m in names]
    except (httpx.HTTPError, ValueError, TypeError, AttributeError):
        pass
    key = bool(os.getenv('WORKSTUDIO_LLM_API_KEY'))
    if key:
        out += [{'provider':'cloud','label':('云端免费: ' if m in _split('WORKSTUDIO_FREE_LLM_MODELS') else '云端: ')+m,'model_id':'cloud:'+m,'is_free':m in _split('WORKSTUDIO_FREE_LLM_MODELS'),'is_local':False,'is_available':True,'is_default':False} for m in _split('WORKSTUDIO_LLM_MODEL')]
    if out:
        try:
            selected = default_model_id(out)
            next(m for m in out if m['model_id'] == selected)['is_default'] = True
        except ValueError:
            pass
    return out
def parse(path: Path, model_id=None) -> ParseResult:
    if not model_id:
        try: model_id=default_model_id()
        except ValueError: return ParseResult(module='adhoc', uncertain_fields=['date','supplier','amount','items'], validation_warnings=['未配置可用的云端识别模型，请配置 GLM 或手动选择模型'], confidence=0.0, source_anchors=[{'page':1}])
    provider,_,model=model_id.partition(':')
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


def default_model_id(models=None):
    models = available_models() if models is None else models
    available = [m for m in models if m.get('is_available', True) and not (m.get('is_local') or m.get('provider') == 'local' or m.get('model_id','').startswith('local:'))]
    preferred = next((m for m in available if 'glm' in m.get('model_id','').lower()), None)
    preferred = preferred or (available[0] if available else None)
    if preferred is None:
        raise ValueError('没有可用的云端识别模型，请配置 GLM 或手动选择模型')
    return preferred['model_id']
