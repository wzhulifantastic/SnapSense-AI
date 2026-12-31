"""Persistent, append-only AI request history.

The JSONL file is never rotated or truncated automatically. Only the small
subset useful for diagnosis is stored; image payloads stay out of the text log.
"""
import json
import re
from uuid import uuid4
from datetime import datetime

from . import vision


LOG_FILE = vision.LOG_FILE
LOG_DIR = LOG_FILE.parent
SHOT_NAME = vision.SHOT_NAME
ENTRY_KEYS = (
    'id', 'time', 'kind', 'host', 'model', 'elapsed', 'code', 'stage',
    'httpStatus', 'image', 'imageId', 'archive', 'archiveError', 'sent',
    'reply', 'fields', 'fieldMap', 'outcomes', 'reason', 'error', 'usage',
)


def redact(value, secret=''):
    if isinstance(value, dict):
        return {redact(str(k), secret): redact(v, secret) for k, v in value.items()}
    if isinstance(value, list):
        return [redact(v, secret) for v in value]
    if isinstance(value, str):
        value = re.sub(r'data:image/[^;,]+;base64,[A-Za-z0-9+/=]+', '[图片]', value)
    if isinstance(value, str) and secret:
        return value.replace(secret, '***')
    return value


def append(entry, secret=''):
    """Append one sanitized request to disk, without trimming old entries."""
    clean = {key: entry[key] for key in ENTRY_KEYS if key in entry}
    clean = redact(clean, secret)
    clean.setdefault('timestamp', datetime.now().astimezone().isoformat(timespec='seconds'))
    vision.check_directory(LOG_DIR)
    if LOG_FILE.is_symlink():
        raise OSError('日志文件不可用')
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    line = json.dumps(clean, ensure_ascii=False, separators=(',', ':')) + '\n'
    with LOG_FILE.open('a+b') as stream:
        if stream.tell():
            stream.seek(-1, 2)
            if stream.read(1) != b'\n':
                stream.write(b'\n')
        stream.write(line.encode('utf-8'))


def load(limit=200, max_bytes=4 * 1024 * 1024):
    """Return newest-first entries, tolerating partial or corrupt JSONL lines."""
    vision.check_directory(LOG_DIR)
    if not LOG_FILE.is_file() or LOG_FILE.is_symlink():
        return []
    try:
        with LOG_FILE.open('rb') as stream:
            stream.seek(0, 2)
            size = stream.tell()
            start = max(0, size - max_bytes)
            stream.seek(start)
            raw = stream.read()
    except OSError:
        return []
    lines = raw.splitlines()
    if start and lines:
        lines = lines[1:]
    entries = []
    for line in reversed(lines):
        try:
            item = json.loads(line.decode('utf-8'))
        except (ValueError, RecursionError):
            continue
        if isinstance(item, dict) and isinstance(item.get("time"), str) and isinstance(item.get("kind"), str):
            entries.append({key: item[key] for key in ENTRY_KEYS if key in item})
            if len(entries) >= limit:
                break
    return entries


def clear(which):
    folder = LOG_DIR if which == 'logs' else vision.ARCHIVE
    removed = failed = 0
    if not folder.exists():
        return dict(removed=0, failed=0)
    for root in (folder, folder.parent):
        if getattr(root.lstat(), 'st_file_attributes', 0) & 0x400 or root.is_symlink():
            raise ValueError('不能通过链接目录删除文件。')
    paths = [LOG_FILE] if which == 'logs' else folder.iterdir()
    for path in paths:
        if which != 'logs' and not SHOT_NAME.fullmatch(path.name):
            continue
        try:
            if path.is_symlink():
                failed += 1
            elif path.is_file():
                path.unlink()
                removed += 1
        except OSError:
            failed += 1
    return dict(removed=removed, failed=failed)


REASONS = {'not_found':'未找到', 'unclear':'看不清', 'unclear_instruction':'生成要求不明确，请编辑提示词', 'unsupported':'无法处理'}


def status():
    try:
        screenshot_count = sum(1 for path in vision.ARCHIVE.iterdir() if path.is_file() and SHOT_NAME.fullmatch(path.name)) if vision.ARCHIVE.exists() else 0
    except OSError:
        screenshot_count = 0
    try:
        log_bytes = LOG_FILE.stat().st_size if LOG_FILE.is_file() else 0
    except OSError:
        log_bytes = 0
    return dict(
        shotFolder=str(vision.ARCHIVE),
        logFolder=str(LOG_DIR),
        logFile=str(LOG_FILE),
        screenshotCount=screenshot_count,
        logBytes=log_bytes,
    )


def describe(result, msg):
    result.update(time=datetime.now().strftime('%Y-%m-%d %H:%M:%S'), id=uuid4().hex)
    if msg['kind'] == 'ask':
        result['kind'] = '快速提问' if msg.get('quick') else '提问'
        return
    result['kind'] = '填充并制卡' if msg.get('auto') else 'AI 填充'
    result['fieldMap'] = {msg['keys'][r['name']]: dict(field=r['name'], source=r['source'])
                          for r in msg['mapping'] if r['name'] in msg['keys']}
    if result.get('error'):
        return
    fields = result.get('fields', {})
    result['outcomes'] = []
    for key, row in result['fieldMap'].items():
        item = fields.get(key)
        error = result.get('error')
        if not error:
            if key not in fields:
                error = '模型遗漏了此字段'
            elif isinstance(item, dict) and set(item) == {'value'} and isinstance(item['value'], str):
                error = '' if item['value'].strip() else '模型返回了空文字'
            elif isinstance(item, dict) and set(item) == {'reason'} and isinstance(item['reason'], str):
                error = REASONS.get(item['reason'], '未知错误码')
            else:
                error = '返回格式不正确'
        if error:
            result['reason'] = True
        result['outcomes'].append(('× ' if error else '✓ ') + row['field'] + ' · ' + (error or '已生成'))
