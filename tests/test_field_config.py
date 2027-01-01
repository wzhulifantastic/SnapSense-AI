"""Unit tests for field mapping suggestions, plan migration and validation."""
from addon.field_config import field_plan, mapping_problem, suggest_mapping


def test_suggest_mapping_english_and_chinese():
    assert suggest_mapping(['Front', 'Context', 'Notes']) == {
        'text': 'Front',
        'context': 'Context',
        'date': None,
        'screenshot': None,
    }
    assert suggest_mapping(['目标词', '完整原句', '截图']) == {
        'text': '目标词',
        'context': '完整原句',
        'date': None,
        'screenshot': None,
    }


def test_field_plan_migrates_legacy_dict_and_defaults_first_manual():
    plan = field_plan(['Term', 'Sentence', 'Extra'], {'text': 'Term', 'context': 'Sentence'})
    assert plan == [
        {'name': 'Term', 'source': 'text', 'prompt': ''},
        {'name': 'Sentence', 'source': 'context', 'prompt': ''},
        {'name': 'Extra', 'source': 'unused', 'prompt': ''},
    ]

    fallback = field_plan(['Alpha', 'Beta'], None)
    assert fallback[0] == {'name': 'Alpha', 'source': 'manual', 'prompt': ''}
    assert fallback[1] == {'name': 'Beta', 'source': 'unused', 'prompt': ''}


def test_field_plan_preserves_saved_order_and_appends_new_fields():
    saved = [
        {'name': 'Back', 'source': 'ai', 'prompt': '中文释义'},
        {'name': 'Removed', 'source': 'manual', 'prompt': ''},
        {'name': 'Front', 'source': 'text', 'prompt': ''},
    ]
    plan = field_plan(['Front', 'Back', 'Notes'], saved)
    assert [row['name'] for row in plan] == ['Back', 'Front', 'Notes']
    assert plan[2] == {'name': 'Notes', 'source': 'unused', 'prompt': ''}


def test_mapping_problem_validation_rules():
    fields = ['Front', 'Back', 'Date']
    assert mapping_problem([
        {'name': 'Front', 'source': 'unused', 'prompt': ''},
        {'name': 'Back', 'source': 'manual', 'prompt': ''},
        {'name': 'Date', 'source': 'date', 'prompt': ''},
    ], fields) is not None

    assert mapping_problem([
        {'name': 'Front', 'source': 'text', 'prompt': ''},
        {'name': 'Back', 'source': 'text', 'prompt': ''},
        {'name': 'Date', 'source': 'date', 'prompt': ''},
    ], fields) is not None

    assert mapping_problem([
        {'name': 'Front', 'source': 'ai', 'prompt': '   '},
        {'name': 'Back', 'source': 'manual', 'prompt': ''},
        {'name': 'Date', 'source': 'date', 'prompt': ''},
    ], fields) is not None

    assert mapping_problem([
        {'name': 'Front', 'source': 'date', 'prompt': ''},
        {'name': 'Back', 'source': 'unused', 'prompt': ''},
        {'name': 'Date', 'source': 'unused', 'prompt': ''},
    ], fields) is not None

    assert mapping_problem([
        {'name': 'Front', 'source': 'text', 'prompt': ''},
        {'name': 'Back', 'source': 'ai', 'prompt': '用一句中文解释'},
        {'name': 'Date', 'source': 'date', 'prompt': ''},
    ], fields) is None
