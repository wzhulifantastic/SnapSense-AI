"""Headless browser E2E tests for addon/editor.html using Playwright."""
import json
from pathlib import Path
from string import Template

import pytest

playwright_sync = pytest.importorskip('playwright.sync_api')
sync_playwright = playwright_sync.sync_playwright

ADDON = Path(__file__).resolve().parent.parent / 'addon'
TINY_PNG_DATA_URL = (
    'data:image/png;base64,'
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGP4z8AAAAMBAQDJ/pLvAAAAAElFTkSuQmCC'
)


def _render_editor_html():
    page = (ADDON / 'editor.html').read_text(encoding='utf-8')
    html = Template(page).substitute(
        version='0.2.0',
        profile='TestProfile',
        info='1 个牌组 · 1 种笔记类型',
        providerPath='C:/mock/provider.json',
        settingsPath='C:/mock/meta.json',
        decks='<option value="">请选择</option><option value="Default" selected>Default</option>',
        models='<option value="">请选择</option><option value="Basic" selected>Basic</option>',
    )
    libs = (
        (ADDON / 'markdown-it.min.js').read_text(encoding='utf-8')
        + '\n;'
        + (ADDON / 'Sortable.min.js').read_text(encoding='utf-8')
    )
    return f'<!doctype html><html><head><meta charset="utf-8"><script>{libs}\n</script></head><body>{html}</body></html>'


def _launch_browser(p):
    try:
        return p.chromium.launch()
    except Exception:
        for channel in ('msedge', 'chrome'):
            try:
                return p.chromium.launch(channel=channel)
            except Exception:
                continue
        raise


@pytest.fixture(scope='module')
def browser():
    with sync_playwright() as p:
        b = _launch_browser(p)
        try:
            yield b
        finally:
            b.close()


@pytest.fixture
def editor_page(browser):
    page = browser.new_page(viewport={'width': 1280, 'height': 840})
    sent_commands = []
    ai_seqs = []

    mapping = [
        {'name': 'Front', 'source': 'text', 'prompt': ''},
        {'name': 'Context', 'source': 'context', 'prompt': ''},
        {'name': 'Meaning', 'source': 'ai', 'prompt': '用一句中文解释'},
        {'name': 'Notes', 'source': 'manual', 'prompt': ''},
    ]

    def handle_pycmd(raw):
        assert raw.startswith('shot:')
        msg = json.loads(raw[5:])
        sent_commands.append(msg)
        seq = msg['seq']
        action = msg['action']
        if action == 'fields':
            return {'seq': seq, 'reply': {'fields': [r['name'] for r in mapping], 'mapping': mapping, 'saved': True}}
        if action == 'preferences':
            return {
                'seq': seq,
                'reply': {
                    'base': 'https://api.example.com/v1',
                    'model': 'gpt-4o',
                    'stored': True,
                    'prompts': {'extract': '默认规则', 'json_rule': '', 'quick': '快速解释'},
                    'defaultRule': '',
                },
            }
        if action == 'ai':
            ai_seqs.append((seq, msg))
            return None
        if action == 'config':
            return {'seq': seq, 'reply': {'ok': True}}
        return None

    page.expose_function('_pycmdBridge', handle_pycmd)
    bridge_script = (
        '<script>window.pycmd = cmd => {'
        ' Promise.resolve(window._pycmdBridge(cmd)).then(res => {'
        '   if (res && typeof res.seq === "number") window.shotReply(res.seq, res.reply);'
        ' });'
        '};</script>'
    )
    page.set_content(_render_editor_html().replace('<head>', '<head>' + bridge_script, 1), wait_until='domcontentloaded')

    page.wait_for_function('() => window.__snapsenseTest && !window.__snapsenseTest.state().controlsDisabled && Object.keys(window.__snapsenseTest.state().draft).length === 4')
    page.evaluate(
        f'window.receiveShot({json.dumps({"count": 0, "skipped": 0, "message": "", "photo": {"url": TINY_PNG_DATA_URL, "width": 100, "height": 100}})})'
    )
    page.wait_for_function('() => !document.getElementById("extract").disabled')

    try:
        yield page, sent_commands, ai_seqs
    finally:
        page.close()


def test_normal_keyboard_editing_in_draft_and_question(editor_page):
    page, _, _ = editor_page

    front = page.locator('#draft textarea[aria-label="Front"]')
    front.click()
    front.type('core components')
    page.keyboard.press('ArrowLeft')
    page.keyboard.press('ArrowLeft')
    page.keyboard.press('Backspace')
    assert front.input_value() == 'core componets'

    # Shift+ArrowLeft selection + Delete
    page.keyboard.down('Shift')
    page.keyboard.press('ArrowLeft')
    page.keyboard.press('ArrowLeft')
    page.keyboard.up('Shift')
    page.keyboard.press('Delete')
    assert front.input_value() == 'core compots'

    # Question box editing
    q = page.locator('#question')
    q.click()
    q.type('abcd')
    page.keyboard.press('ArrowLeft')
    page.keyboard.press('Backspace')
    assert q.input_value() == 'abd'


def test_waiting_ai_locks_only_ai_fields_and_keeps_manual_editable(editor_page):
    page, _, ai_seqs = editor_page

    # Pre-fill Front (AI text) so anti-overwrite is also exercised
    front = page.locator('#draft textarea[aria-label="Front"]')
    front.fill('pre-existing term')

    # Trigger AI fill (stays pending until we call shotReply)
    page.locator('#extract').click()
    page.wait_for_function('() => window.__snapsenseTest.state().filling === true')

    state = page.evaluate('() => window.__snapsenseTest.state()')
    assert state['filling'] is True
    assert state['sortableDisabled'] is True
    assert state['controlsDisabled'] is False
    assert state['draft']['Front']['disabled'] is True
    assert state['draft']['Context']['disabled'] is True
    assert state['draft']['Meaning']['disabled'] is True
    assert state['draft']['Notes']['disabled'] is False

    # Manual field must remain fully editable (click, type, ArrowLeft, Backspace) during AI wait
    notes = page.locator('#draft textarea[aria-label="Notes"]')
    notes.click()
    notes.type('manual12')
    page.keyboard.press('ArrowLeft')
    page.keyboard.press('Backspace')
    assert notes.input_value() == 'manual2'

    # Question box remains editable while ask button is disabled
    assert page.locator('#ask').is_disabled()
    assert not page.locator('#question').is_disabled()

    # Deliver AI reply for missing AI fields (Context=f1, Meaning=f2)
    seq, msg = ai_seqs[-1]
    assert msg['kind'] == 'extract'
    assert 'Front' not in msg['keys']
    reply = {
        'fields': {
            msg['keys']['Context']: {'value': 'Full sentence from screenshot.'},
            msg['keys']['Meaning']: {'value': '核心组件'},
        },
        'sent': 'prompt',
        'reply': '{}',
    }
    page.evaluate(f'window.shotReply({seq}, {json.dumps(reply)})')
    page.wait_for_function('() => window.__snapsenseTest.state().filling === false')

    after = page.evaluate('() => window.__snapsenseTest.state()')
    assert after['sortableDisabled'] is False
    assert all(not item['disabled'] for item in after['draft'].values())
    assert after['draft']['Front']['value'] == 'pre-existing term'
    assert after['draft']['Context']['value'] == 'Full sentence from screenshot.'
    assert after['draft']['Meaning']['value'] == '核心组件'
    assert after['draft']['Notes']['value'] == 'manual2'
    assert after['fillNoticeHidden'] is False
    assert 'Front' in after['fillNoticeText']


def test_prompt_editor_dialog_and_multi_turn_chat(editor_page):
    page, _, ai_seqs = editor_page

    # Open settings -> custom AI prompt dialog -> edit with arrow/backspace -> apply
    page.locator('#cards').click()
    page.locator('#dest .promptEdit:not([hidden])').first.click()
    prompt_box = page.locator('#promptText')
    prompt_box.wait_for(state='visible')
    prompt_box.fill('测试提示词X')
    page.keyboard.press('Backspace')
    assert prompt_box.input_value() == '测试提示词'
    page.locator('#promptApply').click()
    page.locator('#closePanel').click()

    # Multi-turn AI chat
    q = page.locator('#question')
    q.fill('第一轮问题')
    page.locator('#ask').click()
    seq1, msg1 = ai_seqs[-1]
    assert msg1['kind'] == 'ask' and msg1['history'] == []
    page.evaluate(f'window.shotReply({seq1}, {json.dumps({"reply": "**第一轮回答**", "sent": "q1"})})')
    page.wait_for_function('() => window.__snapsenseTest.state().conversation.length === 2')

    q.fill('第二轮追问')
    page.locator('#ask').click()
    seq2, msg2 = ai_seqs[-1]
    assert len(msg2['history']) == 2
    assert msg2['history'][0]['content'] == '第一轮问题'
    page.evaluate(f'window.shotReply({seq2}, {json.dumps({"reply": "第二轮回答", "sent": "q2"})})')
    page.wait_for_function('() => window.__snapsenseTest.state().conversation.length === 4')
