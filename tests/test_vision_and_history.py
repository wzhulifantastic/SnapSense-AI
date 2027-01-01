"""Tests for vision HTTP protocol, prompt assembly, local OpenAI-compatible mock server, and history logs."""
import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from addon import history, vision

TINY_PNG = (
    b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01'
    b'\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc```\x00\x00'
    b'\x00\x04\x00\x01\xf6\x178U\x00\x00\x00\x00IEND\xaeB`\x82'
)


@pytest.fixture
def mock_openai_server():
    state = {'requests': [], 'handler': None}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            pass

        def _dispatch(self, method):
            length = int(self.headers.get('Content-Length') or 0)
            body = json.loads(self.rfile.read(length).decode('utf-8')) if length else None
            state['requests'].append({
                'method': method,
                'path': self.path,
                'auth': self.headers.get('Authorization', ''),
                'body': body,
            })
            status, headers, payload = state['handler'](method, self.path, body)
            self.send_response(status)
            for k, v in (headers or {}).items():
                self.send_header(k, v)
            if isinstance(payload, (dict, list)):
                raw = json.dumps(payload).encode('utf-8')
                self.send_header('Content-Type', 'application/json')
            else:
                raw = (payload or '').encode('utf-8')
            self.send_header('Content-Length', str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self):
            self._dispatch('GET')

        def do_POST(self):
            self._dispatch('POST')

    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f'http://127.0.0.1:{port}/v1', state
    finally:
        server.shutdown()
        server.server_close()


def test_base_url_validation():
    assert vision.base_url('https://api.example.com') == 'https://api.example.com/v1'
    assert vision.base_url('https://api.example.com/v1/chat/completions/') == 'https://api.example.com/v1'
    assert vision.base_url('http://127.0.0.1:8080/v1') == 'http://127.0.0.1:8080/v1'
    assert vision.base_url('http://localhost:11434') == 'http://localhost:11434/v1'

    with pytest.raises(ValueError):
        vision.base_url('http://example.com/v1')
    with pytest.raises(ValueError):
        vision.base_url('https://user:pass@api.example.com/v1')
    with pytest.raises(ValueError):
        vision.base_url('https://api.example.com/v1?key=123')


def test_prompt_extract_and_ask():
    extract_prompt = vision.prompt(
        {
            'kind': 'extract',
            'marks': [{'tool': 'highlight'}, {'tool': 'rect'}],
            'mapping': [
                {'name': 'Front', 'source': 'text', 'prompt': ''},
                {'name': 'Meaning', 'source': 'ai', 'prompt': '用一句中文解释'},
            ],
            'keys': {'Front': 'f0', 'Meaning': 'f1'},
            'values': {'Notes': 'handwritten'},
        },
        {'extract': '默认词句规则', 'json_rule': ''},
    )
    assert vision.MATERIAL_BOUNDARY in extract_prompt
    assert '红色矩形框' in extract_prompt and '黄色荧光笔' in extract_prompt
    assert '默认词句规则' in extract_prompt
    assert '"f1"' in extract_prompt and '用一句中文解释' in extract_prompt

    ask_prompt = vision.prompt(
        {
            'kind': 'ask',
            'question': '这个词在这里怎么理解？',
            'fields': {'Front': 'core components', 'Notes': ''},
        },
        {},
    )
    assert vision.MATERIAL_BOUNDARY in ask_prompt
    assert '这个词在这里怎么理解？' in ask_prompt
    assert 'core components' in ask_prompt


def test_run_models_extract_ask_errors_and_redaction(mock_openai_server, tmp_path, monkeypatch):
    base, state = mock_openai_server
    monkeypatch.setattr(vision, 'ARCHIVE', tmp_path / 'Screenshots')
    secret = 'sk-test-secret-9999'

    # 1. /models
    state['handler'] = lambda m, p, b: (200, {}, {'data': [{'id': 'gpt-4o'}, {'id': 'claude-3'}]})
    res = vision.run((base, 'gpt-4o', secret), 'models', '', None)
    assert res == {'models': ['claude-3', 'gpt-4o']}
    assert state['requests'][-1]['auth'] == f'Bearer {secret}'

    # 2. extract with PNG bytes + archive + markdown-fenced JSON + shorthand reason
    reply_json = '```json\n{"f0": {"value": "core components"}, "f1": "not_found"}\n```'
    state['handler'] = lambda m, p, b: (
        200,
        {},
        {'choices': [{'message': {'content': reply_json}}], 'usage': {'prompt_tokens': 12, 'completion_tokens': 8}},
    )
    res = vision.run((base, 'gpt-4o', secret), 'extract', 'extract prompt', TINY_PNG, archive=True)
    assert 'error' not in res
    assert res['fields'] == {'f0': {'value': 'core components'}, 'f1': {'reason': 'not_found'}}
    assert res['imageId'] and res.get('archive', '').endswith('.png')
    assert (tmp_path / 'Screenshots' / res['archive']).is_file()
    sent_content = state['requests'][-1]['body']['messages'][-1]['content']
    assert sent_content[1]['image_url']['url'].startswith('data:image/png;base64,')

    # 3. ask with history + secret redaction in reply
    state['handler'] = lambda m, p, b: (
        200,
        {},
        {'choices': [{'message': {'content': f'回答里不小心回显了 {secret}'}}]},
    )
    hist = [{'role': 'user', 'content': '上一问'}, {'role': 'assistant', 'content': '上一答'}]
    res = vision.run((base, 'gpt-4o', secret), 'ask', '当前问题', None, history=hist)
    assert secret not in res['reply'] and '***' in res['reply']
    assert len(state['requests'][-1]['body']['messages']) == 3
    assert '我：上一问' in res['sent'] and '本次：当前问题' in res['sent']

    # 4. HTTP 429 error
    state['handler'] = lambda m, p, b: (429, {}, {'error': 'rate limited'})
    res = vision.run((base, 'gpt-4o', secret), 'ask', 'q', None)
    assert res['httpStatus'] == 429 and res['code'] == 'http_429' and 'HTTP 429' in res['error']

    # 5. Redirect is refused (allow_redirects=False -> 302 treated as non-200 error)
    state['handler'] = lambda m, p, b: (302, {'Location': 'https://evil.example/v1/chat/completions'}, '')
    res = vision.run((base, 'gpt-4o', secret), 'ask', 'q', None)
    assert res['httpStatus'] == 302 and 'error' in res

    # 6. Malformed JSON on extract
    state['handler'] = lambda m, p, b: (200, {}, {'choices': [{'message': {'content': 'not json'}}]})
    res = vision.run((base, 'gpt-4o', secret), 'extract', 'p', None)
    assert res['code'] == 'json' and 'error' in res


def test_history_append_load_describe_and_clear(tmp_path, monkeypatch):
    log_dir = tmp_path / 'logs'
    log_file = log_dir / 'ai-history.jsonl'
    archive_dir = tmp_path / 'Screenshots'
    monkeypatch.setattr(history, 'LOG_DIR', log_dir)
    monkeypatch.setattr(history, 'LOG_FILE', log_file)
    monkeypatch.setattr(vision, 'ARCHIVE', archive_dir)

    result = {'fields': {'f0': {'value': 'hello'}, 'f1': {'reason': 'unclear'}}, 'sent': 'secret-token data:image/png;base64,AAAA'}
    msg = {
        'kind': 'extract',
        'auto': False,
        'keys': {'Front': 'f0', 'Meaning': 'f1'},
        'mapping': [
            {'name': 'Front', 'source': 'text'},
            {'name': 'Meaning', 'source': 'ai'},
        ],
    }
    history.describe(result, msg)
    assert result['reason'] is True
    assert result['outcomes'] == ['✓ Front · 已生成', '× Meaning · 看不清']

    history.append(result, secret='secret-token')
    # Append a corrupt line to verify load tolerates it
    with log_file.open('a', encoding='utf-8') as f:
        f.write('{corrupt json line\n')

    loaded = history.load()
    assert len(loaded) == 1
    assert 'secret-token' not in loaded[0]['sent']
    assert '[图片]' in loaded[0]['sent']

    cleared = history.clear('logs')
    assert cleared == {'removed': 1, 'failed': 0}
    assert history.load() == []


@pytest.mark.skipif(
    not (os.getenv('SNAPSENSE_TEST_BASE_URL') and os.getenv('SNAPSENSE_TEST_MODEL')),
    reason='Optional live API smoke test (set SNAPSENSE_TEST_BASE_URL and SNAPSENSE_TEST_MODEL)',
)
def test_optional_live_api_smoke():
    url = vision.base_url(os.environ['SNAPSENSE_TEST_BASE_URL'])
    model = os.environ['SNAPSENSE_TEST_MODEL']
    key = os.getenv('SNAPSENSE_TEST_API_KEY', '')

    # 1. Text ask
    ask_res = vision.run((url, model, key), 'ask', 'Reply with exactly one word: OK', None)
    assert 'error' not in ask_res, f"ask failed ({ask_res.get('code')}): {ask_res.get('error')}"
    assert ask_res.get('reply')
    if key:
        assert key not in ask_res.get('reply', '')

    # 2. Vision JSON extract with a minimal PNG payload
    extract_prompt = vision.prompt(
        {
            'kind': 'extract',
            'marks': [],
            'mapping': [{'name': 'Front', 'source': 'ai', 'prompt': '如果图片没有可读文字，返回 not_found；否则返回文字。'}],
            'keys': {'Front': 'f0'},
            'values': {},
        },
        {'extract': '', 'json_rule': ''},
    )
    ext_res = vision.run((url, model, key), 'extract', extract_prompt, TINY_PNG)
    assert 'error' not in ext_res, f"extract failed ({ext_res.get('code')}): {ext_res.get('error')}"
    assert 'f0' in (ext_res.get('fields') or {})
