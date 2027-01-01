"""Create new notes through the active Anki collection."""
try:
    from aqt import mw
except ImportError:
    mw = None
PACKAGE = __name__.split(".")[0]
from html import escape
from datetime import datetime
from .field_config import mapping_problem, field_plan, EDITABLE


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
        saved = prefs.get('plans', {}).get(model) or prefs.get('maps', {}).get(model)
        mapping = field_plan(fields, saved)
        valid = bool(saved) and not mapping_problem(mapping, fields)
        if isinstance(saved, list):
            valid = valid and saved == mapping
        elif saved:
            valid = valid and all(not name or name in fields for name in saved.values())
        return dict(fields=fields, mapping=mapping, saved=valid)


    def configure(self, deck, model, mapping):
        if deck not in self.decks():
            raise ValueError('请先选择牌组。')
        if mw.col.decks.by_name(deck).get('dyn'):
            raise ValueError('筛选牌组不能直接添加笔记，请选择普通牌组。')
        if (mw.col.models.by_name(model) or {}).get('type') == 1:
            raise ValueError('请选择非填空笔记类型。')
        issue = mapping_problem(mapping, self.fields(model))
        if issue:
            raise ValueError(issue)
        config = mw.addonManager.getConfig(PACKAGE) or {}
        prefs = config.setdefault('profiles', {}).setdefault(self.profile(), {})
        prefs.update(deck=deck, model=model)
        prefs.setdefault('plans', {})[model] = mapping
        mw.addonManager.writeConfig(PACKAGE, config)


def _can_render_a_card(col, note, kind):
    """Ask Anki's template renderer whether this unsaved note can make a card.

    ``kind['req']`` is legacy cached data and can be stale, so it is not used.
    Other failures fail open here; saving still goes through ``add_note``.
    """
    try:
        backend = getattr(col, '_backend', None)
        render = getattr(backend, 'render_uncommitted_card', None)
        if render is None:
            return True
        proto = backend.get_notetype(kind['id'])
        templates = getattr(proto, 'templates', [])
        if not templates:
            return True
        backend_note = note._to_backend_note()
        for template in templates:
            try:
                response = render(
                    note=backend_note,
                    card_ord=int(getattr(template, 'ord', 0) or 0),
                    template=template,
                    fill_empty=False,
                    partial_render=False,
                )
            except Exception:
                return True
            if not getattr(response, 'is_empty', True):
                return True
        return False
    except Exception:
        return True




def add_draft(col, deck, model, mapping, values, jpeg):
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
    note = col.new_note(kind)
    image = None
    has_content = False
    for row in mapping:
        name, source = row['name'], row['source']
        if source in EDITABLE:
            value = values.get(name, '').strip()
            has_content |= bool(value)
            note[name] = escape(value).replace('\n', '<br>')
        elif source == 'date':
            note[name] = datetime.now().isoformat(timespec='milliseconds')
        elif source == 'screenshot':
            image = name
    if not image and not has_content:
        raise ValueError('请至少填写一项学习内容或保存截图。')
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
    if not _can_render_a_card(col, note, kind):
        raise ValueError('当前内容无法生成卡片，请检查正面模板所需字段。')
    created = False
    if image:
        existed = col.media.have(filename)
        actual = col.media.write_data(filename, jpeg)
        note[image] = f'<img src="{escape(actual, quote=True)}">'
        created = not existed and actual == filename
    try:
        changes = col.add_note(note, target['id'])
    except Exception:
        # Never remove reused files, or media referenced by a partially saved note.
        if created and not note.id:
            try:
                if not col.db.scalar('select 1 from notes where instr(flds, ?) > 0 limit 1', filename):
                    col.media.trash_files([filename])
            except Exception:
                pass  # Leave uncertain files for Anki's Check Media.
        raise
    return changes, note.id
