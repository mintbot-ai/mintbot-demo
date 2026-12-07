import subprocess
from pathlib import Path

import pytest

from mintbot_demo import plugin_selection


@pytest.fixture
def switch(tmp_path):
    host = plugin_selection.LOCAL_API
    python = host / 'venv/bin/python3'
    if not python.is_file() or not (host / 'config_yaml.py').is_file():
        pytest.skip('integration test needs the provisioned mintbot VPS config editor')
    script = Path(plugin_selection.__file__).resolve()
    return lambda verb: subprocess.run([str(python), '-I', str(script), str(tmp_path), verb],
                                       capture_output=True, text=True, timeout=10)


def test_offline_round_trip_uses_the_host_editor(switch, tmp_path):
    path = tmp_path / 'config.yaml'
    path.write_text('# operator note\nmodel: keep\nplugins:\n  enabled: [mintbot]\n'
                    '  disabled: [other, mintbot_demo, mintbot_demo]\n')
    path.chmod(0o600)
    for verb, expected in [('enable', ('[mintbot, mintbot_demo]', '[other]')),
                           ('disable', ('[mintbot]', '[other, mintbot_demo]'))]:
        result = switch(verb)
        assert result.returncode == 0, result.stderr
        text = path.read_text()
        assert '# operator note\nmodel: keep' in text
        assert f'enabled: {expected[0]}' in text and f'disabled: {expected[1]}' in text
        assert path.stat().st_mode & 0o777 == 0o600
        inode = path.stat().st_ino
        assert switch(verb).returncode == 0 and path.stat().st_ino == inode


@pytest.mark.parametrize('bad', ['plugins: [', 'plugins: broken', 'plugins: {disabled: broken}'])
def test_invalid_config_is_not_overwritten(switch, tmp_path, bad):
    path = tmp_path / 'config.yaml'
    path.write_text(bad)
    assert switch('enable').returncode != 0
    assert path.read_text() == bad
