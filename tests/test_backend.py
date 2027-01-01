"""Unit tests for backend.add_draft and card-rendering / media-rollback guards."""
from types import SimpleNamespace

import pytest

from addon.backend import add_draft


class FakeNote(dict):
    def __init__(self, check_state=0):
        super().__init__()
        self.id = 0
        self.tags = []
        self._check_state = check_state

    def fields_check(self):
        return self._check_state

    def _to_backend_note(self):
        return dict(self)


class FakeMedia:
    def __init__(self, existing=()):
        self.files = dict(existing)
        self.trashed = []

    def have(self, name):
        return name in self.files

    def write_data(self, name, data):
        self.files[name] = data
        return name

    def trash_files(self, names):
        self.trashed.extend(names)


class FakeCol:
    def __init__(
        self,
        *,
        check_state=0,
        render_empty=False,
        fail_add=False,
        existing_media=(),
        dyn=False,
        notetype=0,
    ):
        self._check_state = check_state
        self._fail_add = fail_add
        self.added = []
        self.media = FakeMedia(existing_media)
        self.db = SimpleNamespace(scalar=lambda *args: None)
        self.decks = SimpleNamespace(
            by_name=lambda name: {'id': 10, 'name': name, 'dyn': dyn} if name == 'Default' else None
        )
        self.models = SimpleNamespace(
            by_name=lambda name: {
                'id': 20,
                'name': name,
                'type': notetype,
                'flds': [{'name': 'Front'}, {'name': 'Back'}, {'name': 'Image'}],
            }
            if name == 'Basic'
            else None
        )
        self._backend = SimpleNamespace(
            get_notetype=lambda nid: SimpleNamespace(templates=[SimpleNamespace(ord=0)]),
            render_uncommitted_card=lambda **kwargs: SimpleNamespace(is_empty=render_empty),
        )

    def new_note(self, kind):
        return FakeNote(check_state=self._check_state)

    def add_note(self, note, deck_id):
        if self._fail_add:
            raise RuntimeError('db write failed')
        note.id = 12345
        self.added.append((note, deck_id))
        return SimpleNamespace(changes=1)


def _mapping():
    return [
        {'name': 'Front', 'source': 'text', 'prompt': ''},
        {'name': 'Back', 'source': 'manual', 'prompt': ''},
        {'name': 'Image', 'source': 'screenshot', 'prompt': ''},
    ]


def test_add_draft_escapes_html_and_writes_media():
    col = FakeCol()
    _, nid = add_draft(
        col,
        'Default',
        'Basic',
        _mapping(),
        {'Front': 'a < b\nline2', 'Back': 'note'},
        b'fake-jpeg-bytes',
    )
    assert nid == 12345
    note, deck_id = col.added[0]
    assert deck_id == 10
    assert note['Front'] == 'a &lt; b<br>line2'
    assert note['Image'].startswith('<img src="anki-shot-')
    assert note.tags == ['anki_shot']


def test_add_draft_rejects_duplicate_and_empty_card():
    with pytest.raises(ValueError, match='已有相同的首字段'):
        add_draft(FakeCol(check_state=2), 'Default', 'Basic', _mapping(), {'Front': 'dup'}, b'jpg')

    with pytest.raises(ValueError, match='无法生成卡片'):
        add_draft(FakeCol(render_empty=True), 'Default', 'Basic', _mapping(), {'Front': 'x'}, b'jpg')

    with pytest.raises(ValueError, match='非填空'):
        add_draft(FakeCol(notetype=1), 'Default', 'Basic', _mapping(), {'Front': 'x'}, b'jpg')


def test_add_draft_rolls_back_newly_created_media_on_failure():
    col = FakeCol(fail_add=True)
    with pytest.raises(RuntimeError, match='db write failed'):
        add_draft(col, 'Default', 'Basic', _mapping(), {'Front': 'x'}, b'new-image')
    assert len(col.media.trashed) == 1

    # Existing media must NOT be trashed on failure
    from hashlib import sha256

    existing_name = 'anki-shot-' + sha256(b'reused-image').hexdigest() + '.jpg'
    col2 = FakeCol(fail_add=True, existing_media=[(existing_name, b'reused-image')])
    with pytest.raises(RuntimeError, match='db write failed'):
        add_draft(col2, 'Default', 'Basic', _mapping(), {'Front': 'x'}, b'reused-image')
    assert col2.media.trashed == []
