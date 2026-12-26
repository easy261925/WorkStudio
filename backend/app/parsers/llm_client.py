"""模型传输与可读诊断；不保存密钥或完整上游响应。"""
import base64
import os
import re
from urllib.parse import urlsplit, urlunsplit
import httpx

TIMEOUT = 180


def ollama_root():
    base = os.getenv('WORKSTUDIO_LOCAL_LLM_BASE_URL', 'http://127.0.0.1:11434/v1').rstrip('/')
    if base.endswith('/v1'):
        base = base[:-3]
    return base


def strip_thinking(content):
    content = re.sub(r'<think>.*?</think>', '', content, flags=re.S | re.I)
    return re.sub(r'<think>.*$', '', content, flags=re.S | re.I).strip()


def brief(value):
    text = ' '.join(str(value).split())
    for name in ('WORKSTUDIO_LLM_API_KEY',):
        secret = os.getenv(name)
        if secret:
            text = text.replace(secret, '[已隐藏]')
    return text[:240]


def diagnostic(exc, model_id):
    provider, _, model = model_id.partition(':')
    if isinstance(exc, httpx.TimeoutException):
        return f'模型 {model} 响应超时（已等待 {TIMEOUT}s），建议切换更快的模型重试'
    if isinstance(exc, httpx.ConnectError) and provider == 'local':
        parts = urlsplit(ollama_root())
        origin = urlunsplit((parts.scheme, parts.netloc, '', '', ''))
        return f'本地 Ollama 服务未启动（无法连接 {origin}），请先启动 Ollama 或切换云端模型'
    if isinstance(exc, httpx.HTTPStatusError):
        status = exc.response.status_code
        if status == 404 and provider == 'local':
            return f'本地未安装模型 {model}，请先执行 ollama pull {model} 或切换其他模型'
        try:
            body = exc.response.json()
            detail = body.get('error', body.get('detail', ''))
            if isinstance(detail, dict):
                detail = detail.get('message', str(detail))
        except ValueError:
            detail = exc.response.text
        return f'模型 {model} 请求失败（HTTP {status}）：{brief(detail) or "上游未提供错误详情"}'
    if isinstance(exc, httpx.RequestError):
        return f'模型 {model} 网络请求失败：{brief(exc)}'
    return f'模型 {model} 返回内容无效：{brief(exc)}'


def request_model(model_id, prompt, text, images=()):
    provider, _, model = model_id.partition(':')
    try:
        if provider == 'local':
            is_qwen3 = 'qwen3' in model.lower()
            user = {'role': 'user', 'content': text + '\n/no_think' if is_qwen3 else text}
            if images:
                user['images'] = [base64.b64encode(data).decode('ascii') for _, data in images]
            body = {'model': model, 'stream': False, 'options': {'temperature': 0.1, 'num_ctx': 8192, 'num_predict': 4096}, 'messages': [{'role': 'system', 'content': prompt}, user]}
            if is_qwen3:
                body['think'] = False
            else:
                body['format'] = 'json'
            response = httpx.post(ollama_root() + '/api/chat', json=body, timeout=TIMEOUT)
            response.raise_for_status()
            data = response.json()
            if data.get('error'):
                raise ValueError(brief(data['error']))
            content = data.get('message', {}).get('content', '')
        elif provider == 'cloud':
            token = os.getenv('WORKSTUDIO_LLM_API_KEY', '')
            if not token:
                raise ValueError('未配置云端模型密钥')
            base = os.getenv('WORKSTUDIO_LLM_BASE_URL', 'https://api.openai.com/v1').split(',')[0].rstrip('/')
            content = [{'type': 'text', 'text': text}] + [{'type': 'image_url', 'image_url': {'url': 'data:' + mime + ';base64,' + base64.b64encode(data).decode('ascii')}} for mime, data in images]
            response = httpx.post(base + '/chat/completions', headers={'Authorization': 'Bearer ' + token}, json={'model': model, 'temperature': 0, 'messages': [{'role': 'system', 'content': prompt}, {'role': 'user', 'content': content}]}, timeout=TIMEOUT)
            response.raise_for_status()
            content = response.json()['choices'][0]['message']['content']
        else:
            raise ValueError('未知模型提供方')
        content = strip_thinking(content) if isinstance(content, str) else ''
        if not content:
            detail = ''
            if provider == 'local':
                reason = data.get('done_reason', '未知')
                count = data.get('eval_count', '未知')
                detail = f'（done_reason={brief(reason)}，eval_count={brief(count)}）'
                if reason == 'length':
                    detail += '，输出超长被截断'
            raise ValueError(f'模型返回空正文{detail}')
        return content
    except (httpx.HTTPError, ValueError, KeyError, TypeError, IndexError) as exc:
        raise ValueError(diagnostic(exc, model_id)) from exc
