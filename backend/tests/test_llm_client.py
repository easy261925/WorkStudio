import httpx
import pytest
from app.parsers import llm_client as client


def test_qwen_think_disabled_and_strip(monkeypatch):
    def post(url, **kwargs):
        assert url.endswith('/api/chat')
        assert kwargs['timeout'] == 180
        assert kwargs['json']['think'] is False
        assert kwargs['json']['stream'] is False
        assert 'format' not in kwargs['json']
        assert kwargs['json']['messages'][-1]['content'] == '正文\n/no_think'
        assert kwargs['json']['options'] == {'temperature': 0.1, 'num_ctx': 8192, 'num_predict': 4096}
        return httpx.Response(200, json={'message': {'content': '<think>内部思考</think>{"items": []}'}}, request=httpx.Request('POST', url))
    monkeypatch.setattr(client.httpx, 'post', post)
    assert client.request_model('local:qwen3-vl:8b', '提示', '正文') == '{"items": []}'


@pytest.mark.parametrize('content', ['', '<think>只有思考内容</think>'])
def test_empty_qwen_response_reports_truncation(monkeypatch, content):
    def post(url, **kwargs):
        return httpx.Response(200, json={'message': {'content': content}, 'done_reason': 'length', 'eval_count': 4096}, request=httpx.Request('POST', url))
    monkeypatch.setattr(client.httpx, 'post', post)
    with pytest.raises(ValueError, match=r'done_reason=length.*eval_count=4096.*输出超长被截断'):
        client.request_model('local:qwen3-vl:8b', '提示', '正文')


def test_other_local_models_keep_json_format(monkeypatch):
    def post(url, **kwargs):
        assert kwargs['json']['format'] == 'json'
        assert 'think' not in kwargs['json']
        assert kwargs['json']['messages'][-1]['content'] == '正文'
        return httpx.Response(200, json={'message': {'content': '{}'}}, request=httpx.Request('POST', url))
    monkeypatch.setattr(client.httpx, 'post', post)
    assert client.request_model('local:other:latest', '提示', '正文') == '{}'


@pytest.mark.parametrize('kind,expected', [('connect','Ollama 服务未启动'),('timeout','已等待 180s'),('missing','ollama pull qwen3-vl:8b'),('http','HTTP 500'),('json','返回内容无效')])
def test_diagnostics(monkeypatch, kind, expected):
    def post(url, **kwargs):
        request = httpx.Request('POST',url)
        if kind=='connect': raise httpx.ConnectError('connection refused',request=request)
        if kind=='timeout': raise httpx.ReadTimeout('timed out',request=request)
        if kind=='json': return httpx.Response(200,text='bad json',request=request)
        return httpx.Response(404 if kind=='missing' else 500,json={'error':'具体服务错误'},request=request)
    monkeypatch.setattr(client.httpx,'post',post)
    with pytest.raises(ValueError,match=expected):
        client.request_model('local:qwen3-vl:8b','提示','正文')


def test_dynamic_models_and_offline(monkeypatch):
    from app.parsers import vision_parser as vision
    monkeypatch.setattr(vision,'load_dotenv',lambda *a,**k:None)
    monkeypatch.setenv('WORKSTUDIO_LOCAL_LLM_MODEL','not-installed')
    monkeypatch.setenv('WORKSTUDIO_LLM_MODEL','gemini')
    monkeypatch.setenv('WORKSTUDIO_LLM_API_KEY','test-key')
    def get(url,**kwargs):
        assert url.endswith('/api/tags') and kwargs['timeout']==2
        return httpx.Response(200,json={'models':[{'name':'actual:latest'}]},request=httpx.Request('GET',url))
    monkeypatch.setattr(httpx,'get',get)
    models=vision.available_models()
    assert [m['model_id'] for m in models]==['local:actual:latest','cloud:gemini']
    assert not models[0]['is_default'] and models[1]['is_default']
    monkeypatch.setattr(httpx,'get',lambda *a,**k: (_ for _ in ()).throw(httpx.ConnectError('offline')))
    assert [m['model_id'] for m in vision.available_models()]==['cloud:gemini']
    monkeypatch.delenv('WORKSTUDIO_LLM_API_KEY')
    assert vision.available_models()==[]
