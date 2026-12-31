"""Per-note-type field mapping and user-facing validation."""
import re


TEXT_NAMES = {
    'text', 'word', 'expression', 'target', 'targetword', 'term', 'phrase',
    'vocabulary', 'vocab', '单词', '词汇', '目标词', '词组', '正面', 'front',
}
CONTEXT_NAMES = {
    'context', 'sentence', 'example', 'examplesentence', 'fullsentence',
    'original', 'source', '原句', '完整原句', '例句', '句子', '上下文', '背面', 'back',
}
DATE_NAMES = {'date', 'time', 'created', 'createdat', 'added', '日期', '时间', '创建时间'}
IMAGE_NAMES = {
    'screenshot', 'image', 'picture', 'pic', 'img', 'photo',
    '截图', '图片', '图像', '图片截图',
}


def _key(name):
    return re.sub(r'[\s_\-]+', '', name).casefold()


def _match(fields, names, used):
    for field in fields:
        if field not in used and _key(field) in names:
            return field
    return None


def suggest_mapping(fields):
    """Suggest text/context targets. Optional fields stay disabled until chosen."""
    used = set()
    text = _match(fields, TEXT_NAMES, used)
    if text:
        used.add(text)
    context = _match(fields, CONTEXT_NAMES, used)
    if context:
        used.add(context)
    return {'text': text, 'context': context, 'date': None, 'screenshot': None}


BUILTINS = {'text', 'context', 'screenshot', 'date'}
EDITABLE = {'text', 'context', 'manual', 'ai'}


def field_plan(fields, saved):
    """Keep legacy maps intact until the user explicitly saves a plan."""
    if isinstance(saved, list):
        by_name = {row['name']: row for row in saved}
        return [row for row in saved if row['name'] in fields] + [
            dict(name=name, source='unused', prompt='') for name in fields if name not in by_name]
    legacy = saved or suggest_mapping(fields)
    sources = {name: key for key, name in legacy.items() if name in fields and key in BUILTINS}
    if not saved and fields:
        sources.setdefault(fields[0], 'manual')
    return [dict(name=name, source=sources.get(name, 'unused'), prompt='') for name in fields]


def mapping_problem(mapping, fields):
    if not fields or not isinstance(mapping, list) or len(mapping) != len(fields):
        return '请重新读取笔记类型字段。'
    names, used = set(), set()
    for row in mapping:
        name, source = row['name'], row['source']
        if name not in fields or name in names or source not in BUILTINS | {'manual','ai','unused'}:
            return '字段方案与笔记类型不一致，请重新配置。'
        names.add(name)
        if name == fields[0] and source == 'unused':
            return f'请为首字段「{name}」选择内容来源。'
        if source in BUILTINS and source in used:
            return f'「{name}」选择的来源已被其他字段使用。'
        used.add(source)
        if source == 'ai' and not row['prompt'].strip():
            return f'请填写「{name}」的生成要求。'
    if not used.intersection(EDITABLE | {'screenshot'}):
        return '日期之外至少需要一项学习内容。'
    return None
