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


def suggest_enabled_field(fields, mapping, key, names):
    used = {mapping.get(k) for k in ('text', 'context', 'date', 'screenshot')
            if mapping.get(k) and k != key}
    match = _match(fields, names, used)
    if match:
        return match
    return ''


def mapping_problem(mapping, fields):
    """Return a concise, actionable problem, or None when the mapping is writable."""
    if len(fields or []) == 1:
        return f'当前只有「{fields[0]}」一个字段。截图制卡至少需要两个字段，分别保存目标词和原句。请换用基础等双字段笔记类型。'
    if not mapping:
        return '尚未配置这个笔记类型的字段映射。'
    if not fields:
        return '还没有读取到笔记类型字段。'
    first = fields[0]
    text, context = mapping.get('text'), mapping.get('context')
    if first not in mapping.values():
        if _key(first) in DATE_NAMES:
            return f'首字段「{first}」不能为空。若这里存日期，请勾选「保存日期」并选择「{first}」。'
        if _key(first) in IMAGE_NAMES:
            return f'首字段「{first}」不能为空。若这里存图片，请勾选「保存截图」并选择「{first}」。'
        if _key(first) in CONTEXT_NAMES:
            return f'首字段「{first}」不能为空。可在「完整原句」中选择「{first}」，将目标词放到另一个字段。'
        return f'首字段「{first}」不能为空。可在「目标词」或「完整原句」中选择「{first}」。如果用途不符，请换用其他笔记类型。'
    if not text or not context:
        return '请选择两个不同字段，分别保存目标词和原句。'
    for key, label in [('date','日期'), ('screenshot','截图')]:
        if mapping.get(key) == '':
            if len(fields) <= len(set(filter(None, mapping.values()))):
                return f'没有空闲字段保存{label}，请取消勾选或换用字段更多的笔记类型。'
            return f'请为{label}选择保存字段，或取消勾选。'
    destinations = [(key, mapping.get(key)) for key in ('text', 'context', 'date', 'screenshot')
                    if mapping.get(key)]
    for key, field in destinations:
        if field not in fields:
            label = {'text': '目标词', 'context': '原句', 'date': '日期', 'screenshot': '截图'}[key]
            return f'“{label}”原先选择的字段「{field}」已不存在，请重新选择。'
    seen = {}
    for key, field in destinations:
        label = {'text': '目标词', 'context': '原句', 'date': '日期', 'screenshot': '截图'}[key]
        if field in seen:
            return f'“{seen[field]}”和“{label}”不能同时保存到「{field}」。请改用不同字段或关闭其中一项。'
        seen[field] = {'text': '目标词', 'context': '原句', 'date': '日期', 'screenshot': '截图'}[key]
    return None
