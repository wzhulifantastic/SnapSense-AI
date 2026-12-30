"""Native collection access.

The standalone editor uses AnkiConnect. Inside Anki we can use the
collection directly, so no HTTP bridge or second add-on is required.
"""
from aqt import mw
PACKAGE = __name__.split(".")[0]
from html import escape
from datetime import datetime
from .field_config import mapping_problem, suggest_mapping


def _name(item):
    if isinstance(item, dict):
        return item.get("name") or item.get("nm") or ""
    return getattr(item, "name", str(item))


def _field_name(field):
    if isinstance(field, dict):
        return field.get("name") or ""
    return getattr(field, "name", "")


class NativeBackend:
    def profile(self):
        return getattr(getattr(mw, "pm", None), "name", "") or ""

    def decks(self):
        col = getattr(mw, "col", None)
        if col is None:
            raise RuntimeError("Anki 档案尚未打开")
        try:
            items = col.decks.all_names_and_ids()
        except AttributeError:
            items = col.decks.all()
        return sorted(name for name in map(_name, items) if name)

    def models(self):
        col = getattr(mw, "col", None)
        if col is None:
            raise RuntimeError("Anki 档案尚未打开")
        try:
            items = col.models.all_names_and_ids()
        except AttributeError:
            items = col.models.all_names()
        return sorted(name for name in map(_name, items) if name)

    def fields(self, model_name):
        col = getattr(mw, "col", None)
        if col is None or not model_name:
            raise RuntimeError("Anki 档案尚未打开，或尚未选择笔记类型")
        model = col.models.by_name(model_name)
        if model is None:
            raise ValueError(f"找不到笔记类型「{model_name}」")
        fields = model.get("flds") if isinstance(model, dict) else getattr(model, "flds", [])
        return [name for name in map(_field_name, fields or []) if name]

    def snapshot(self):
        config = mw.addonManager.getConfig(PACKAGE) or {}
        profile = self.profile()
        prefs = config.get('profiles', {}).get(profile, {})
        return dict(profile=profile, models=self.models(), decks=self.decks(), prefs=prefs)

    def mapping(self, model):
        fields = self.fields(model)
        config = mw.addonManager.getConfig(PACKAGE) or {}
        prefs = config.get('profiles', {}).get(self.profile(), {})
        saved = prefs.get('maps', {}).get(model)
        return dict(fields=fields, mapping=saved or suggest_mapping(fields), saved=bool(saved))

    def configure(self, deck, model, mapping):
        if deck not in self.decks():
            raise ValueError('请先选择牌组。')
        if set(mapping) != {'text','context','date','screenshot'}:
            raise ValueError('请检查映射。')
        if mw.col.decks.by_name(deck).get('dyn'):
            raise ValueError('筛选牌组不能直接添加笔记，请选择普通牌组。')
        issue = mapping_problem(mapping, self.fields(model))
        if issue:
            raise ValueError(issue)
        config = mw.addonManager.getConfig(PACKAGE) or {}
        prefs = config.setdefault('profiles', {}).setdefault(self.profile(), {})
        prefs.update(deck=deck, model=model)
        prefs.setdefault('maps', {})[model] = mapping
        mw.addonManager.writeConfig(PACKAGE, config)


def add_draft(col, deck, model, mapping, word, context, jpeg):
    from hashlib import sha256
    target = col.decks.by_name(deck)
    kind = col.models.by_name(model)
    if not target or target.get('dyn') or not kind:
        raise ValueError('请选择有效的普通牌组和笔记类型。')
    if kind.get('type') == 1:
        raise ValueError('当前仅支持普通笔记，请选择非填空类型。')
    issue = mapping_problem(mapping, [field['name'] for field in kind['flds']])
    if issue:
        raise ValueError(issue)
    if not word or not context:
        raise ValueError('请补齐目标词和原句。')
    note = col.new_note(kind)
    note[mapping['text']] = escape(word)
    note[mapping['context']] = escape(context).replace(chr(10), '<br>')
    if mapping['date']:
        note[mapping['date']] = datetime.now().isoformat(timespec='milliseconds')
    image = mapping['screenshot']
    if image:
        if not jpeg:
            raise ValueError('请选择剪贴板图片或关闭保存截图。')
        filename = 'anki-shot-' + sha256(jpeg).hexdigest() + '.jpg'
        note[image] = f'<img src="{filename}">'
    note.tags = ['anki_shot']
    check = note.fields_check()
    state = getattr(check, 'value', check)
    first = kind['flds'][0]['name']
    if state == 1:
        raise ValueError(f'首字段「{first}」为空，请检查制卡设置。')
    if state == 2:
        raise ValueError(f'该笔记类型已有相同的首字段「{first}」，请在 Anki 浏览器核对。未重复写入。')
    if state != 0:
        raise ValueError('笔记未通过 Anki 字段检查，请检查笔记类型和映射。')
    if image:
        actual = col.media.write_data(filename, jpeg)
        note[image] = f'<img src="{escape(actual, quote=True)}">'
    changes = col.add_note(note, target['id'])
    return changes, note.id
