"""The signed package, not the host, names each action in all panel languages."""
import json
from pathlib import Path


def test_welcome_action_labels_and_settings():
    provides = json.loads((Path(__file__).resolve().parents[1] / 'agent-extension.json').read_text())['provides']
    assert provides['settings_section']['title'] == 'mintbot Demo'
    welcome = provides['welcome']
    texts = {'en': welcome, **welcome['localized']}
    assert set(texts) == set('bn da de en es et fa fi fr hi hu id ja lv nl ru sv tl tr uk zh'.split())
    for key in ('button', 'telegram_button', 'order_button'):
        labels = [locale[key] for locale in texts.values()]
        assert len(set(labels)) == len(texts)
        assert all(label.strip() and len(label) <= 40 and '<' not in label for label in labels)
    assert texts['et']['button'] == 'Vestle siin paneelis'
    assert texts['en']['button'] == 'Chat here in the panel'
    assert texts['et']['order_button'] == 'Telli privaatne agent'
