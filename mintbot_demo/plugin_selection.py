"""Switch only this plugin using the provisioned mintbot VPS config editor."""
import sys
from pathlib import Path

LOCAL_API = Path('/opt/mintbot-agent/local-api')
PLUGIN = 'mintbot_demo'


def select(editor, on):
    with editor.locked():
        data = editor.read()
        plugins = data.setdefault('plugins', {})
        if not isinstance(plugins, dict):
            raise ValueError('plugins must be a mapping')
        target, other = ('enabled', 'disabled') if on else ('disabled', 'enabled')
        if not all(isinstance(plugins.get(key, []), list) for key in (target, other)):
            raise ValueError('plugin selections must be lists')
        selected = plugins.setdefault(target, [])
        opposite = plugins.get(other, [])
        if selected is opposite:
            raise ValueError('enabled and disabled plugin lists cannot be the same list')
        if PLUGIN in selected and PLUGIN not in opposite:
            return
        while PLUGIN in opposite:
            opposite.remove(PLUGIN)
        if PLUGIN not in selected:
            selected.append(PLUGIN)
        editor.write_atomic(data)


if __name__ == '__main__':
    # -I excludes PYTHONPATH and the working directory. Load the editor and
    # its already-installed dependencies from the host, never from a registry.
    sys.path.insert(0, str(LOCAL_API))
    import config_yaml

    home, verb = sys.argv[1:]
    if verb not in ('enable', 'disable') or not Path(home).is_absolute():
        sys.exit('Expected an absolute Hermes home and enable or disable')
    config_yaml.CONFIG_PATH = Path(home) / 'config.yaml'
    try:
        select(config_yaml, verb == 'enable')
    except (ValueError, OSError, config_yaml.ConfigError) as exc:
        sys.exit(f'Cannot {verb} demo plugin: {exc}')
