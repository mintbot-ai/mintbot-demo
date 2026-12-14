"""The signed package, not the host, names each action in all panel languages."""
import json
from pathlib import Path


def test_welcome_action_labels_and_settings():
    provides = json.loads((Path(__file__).resolve().parents[1] / 'agent-extension.json').read_text())['provides']
    assert 'settings_section' not in provides
    welcome = provides['welcome']
    texts = {'en': welcome, **welcome['localized']}
    assert set(texts) == set('bn da de en es et fa fi fr hi hu id ja lv nl ru sv tl tr uk zh'.split())
    for key in ('button', 'telegram_button', 'order_button'):
        labels = [locale[key] for locale in texts.values()]
        # Dutch reads "Open in Telegram" exactly as English does.
        assert len(set(labels)) == len(texts) - (key == 'telegram_button')
        assert all(label.strip() and len(label) <= 40 and '<' not in label for label in labels)
    assert all(0 < len(locale['language_label'].strip()) <= 40 for locale in texts.values())
    assert texts['et']['language_label'] == 'Keel'
    assert texts['et']['button'] == 'Vestle brauseris'
    assert texts['en']['button'] == 'Chat in your browser'
    assert texts['et']['order_button'] == 'Telli privaatne agent'


def test_the_panel_dialog_is_described_by_the_package():
    """The host draws a welcome with a ``lead`` in its short form and knows no
    package by name: the heading, the task to try, the shared-machine notice
    and the rules are this manifest's, in every panel language. The limits
    are the host's (axp_host_extras._WELCOME_TEXTS)."""
    welcome = json.loads((Path(__file__).resolve().parents[1] / 'agent-extension.json').read_text())['provides']['welcome']
    texts = {'en': welcome, **welcome['localized']}
    limits = {'kicker': 80, 'lead': 80, 'summary': 600, 'notice_title': 80, 'notice_body': 600,
              'notice_more_label': 40, 'notice_more': 600}
    for field, limit in limits.items():
        values = [locale[field] for locale in texts.values()]
        assert all(v.strip() and len(v) <= limit and '\n' not in v and '<' not in v for v in values), field
        if field != 'kicker':  # the brand reads the same in several languages
            assert len(set(values)) == len(texts), field
    assert texts['en']['lead'] == 'Give the agent a task'
    assert texts['et']['lead'] == 'Anna agendile ülesanne'
    assert texts['en']['notice_title'] == 'This demo is shared'
    # The long body, the title and the e-mail line stay: the join page reads them.
    for locale in texts.values():
        assert locale['title'] and locale['body'] and '{agent_email}' in locale['intro_with_email']


def test_package_owns_the_welcome_layout_and_actions():
    welcome = json.loads((Path(__file__).resolve().parents[1] / 'agent-extension.json').read_text())['provides']['welcome']
    layout = welcome['layout']
    assert layout['version'] == 1
    assert layout['title'] == 'kicker'
    trigger = layout['header']
    assert trigger['action'] == 'open' and trigger['label'] == 'language_label'
    assert [child['tag'] for child in trigger['children']] == ['flag']
    lead, example, actions, notice = layout['body']['children']
    assert (lead['text'], example['text']) == ('lead', 'summary')
    assert [button['action'] for button in actions['children']] == ['continue', 'telegram']
    assert actions['children'][0]['primary'] is True
    assert 'border-bottom' not in actions['style']
    dialog = layout['dialog']
    assert dialog['frame'] == 'panel' and trigger['variant'] == 'icon'
    header, grid = dialog['children']
    assert header['fallbackOnly'] is True
    # Only the language grid is inset; the header divider spans the dialog.
    assert 'padding' not in dialog.get('contentStyle', '')
    assert 'border-bottom:' in header['style'] and 'margin:' not in header['style']
    assert 'padding:' in grid['style']
    option, = grid['children']
    close = header['children'][-1]
    assert close['action'] == 'dismiss'
    for control in (trigger, close):
        assert 'width:1.7rem' in control['style']
        assert 'height:1.7rem' in control['style']
        assert 'border-radius:8px' in control['style']
        assert 'background-color' not in control['style']
    assert option['action'] == 'set-language' and option['repeat'] == 'languages'
    title, warning, rules = notice['children']
    assert (title['text'], warning['text']) == ('notice_title', 'notice_body')
    assert rules['tag'] == 'details'
    assert all(welcome.get(key) for key in ('lead', 'summary', 'notice_body', 'notice_more'))
