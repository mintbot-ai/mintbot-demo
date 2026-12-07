import json
import re
import subprocess
import tarfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def _artifact_files():
    text = (ROOT / "scripts" / "build-artifact.sh").read_text()
    block = re.search(r"FILES=\((.*?)\)", text, re.S).group(1)
    return set(block.split())


def test_artifact_ships_every_module_and_hook():
    files = _artifact_files()
    modules = {f"mintbot_demo/{p.name}" for p in (ROOT / "mintbot_demo").glob("*.py")}
    assert modules <= files
    lifecycle = json.loads((ROOT / "agent-extension.json").read_text())["targets"][0]["lifecycle"]
    assert set(lifecycle.values()) <= files
    assert {"plugin/plugin.yaml", "plugin/__init__.py"} <= files


def _tar_works(tmp_path):
    """Some agent sandboxes refuse tar's stat of nested files (ENOSYS)."""
    (tmp_path / "probe" / "sub").mkdir(parents=True)
    (tmp_path / "probe" / "sub" / "f").write_text("x")
    # Not -f /dev/null: GNU tar then skips reading the files at all.
    return subprocess.run(["tar", "-C", str(tmp_path / "probe"), "-cf", str(tmp_path / "probe.tar"),
                           "sub/f"], capture_output=True).returncode == 0


def test_build_is_reproducible(tmp_path):
    if not _tar_works(tmp_path):
        pytest.skip("tar cannot stat nested files in this sandbox")
    digests = []
    for out in ("a", "b"):
        result = subprocess.run(["bash", str(ROOT / "scripts" / "build-artifact.sh"), "0.1.0",
                                 str(tmp_path / out)], check=True, capture_output=True, text=True)
        digests.append(result.stdout.split()[0])
    assert digests[0] == digests[1]
    with tarfile.open(tmp_path / "a" / "mintbot-demo-0.1.0.tar.gz") as tar:
        assert set(tar.getnames()) == _artifact_files()


def test_versions_agree():
    manifest = json.loads((ROOT / "agent-extension.json").read_text())
    version = manifest["identity"]["version"]
    assert f'version = "{version}"' in (ROOT / "pyproject.toml").read_text()
    assert f'__version__ = "{version}"' in (ROOT / "mintbot_demo" / "__init__.py").read_text()
    assert f"version: {version}" in (ROOT / "plugin" / "plugin.yaml").read_text()
    assert f"/v{version}/mintbot-demo-{version}.tar.gz" in manifest["release"]["artifact"]["url"]


def test_manifest_opens_the_agent_and_reserves_removal_to_the_owner():
    """mintbot's host extensions (axp_host_extras): anyone may join at /join,
    the usage figures are public at /statistics, only the owner removes it."""
    manifest = json.loads((ROOT / "agent-extension.json").read_text())
    assert manifest["management"] == {"removal": "owner", "join": "open", "statistics": "public"}
    # The host refuses an open join without the text a visitor reads first.
    assert manifest["provides"]["welcome"]["body"]


def test_welcome_fits_the_host_limits():
    """The same limits as mintbot's axp_host_extras.validate_welcome."""
    welcome = json.loads((ROOT / "agent-extension.json").read_text())["provides"]["welcome"]
    assert welcome["audience"] == "co-users"
    assert welcome["actions"] == ["telegram"]
    # Snapshot of mintbot_languages.SUPPORTED_LANGS; English uses the base fields.
    locales = set("id da de et en es fa tl fr lv hu nl fi sv tr ru uk hi bn zh ja".split())
    assert set(welcome["localized"]) == locales - {"en"}
    for key in ("title", "button", "body"):
        values = [entry[key] for entry in [welcome, *welcome["localized"].values()]]
        assert all(value.strip() for value in values)
        assert len(set(values)) == len(locales), f"Repeated {key}: untranslated fallback?"
    assert welcome["localized"]["et"]["title"] == "Tere tulemast mintbot demo agenti proovima"
    address = "agent1234@mintbot.ai"
    for locale, entry in {"en": welcome, **welcome["localized"]}.items():
        paragraphs = entry["body"].split("\n\n")
        assert address not in str(entry) and "{agent_email}" not in entry["body"], locale
        assert entry["intro_with_email"].count("{agent_email}") == 1, locale
        warnings = "\n".join(paragraphs[1:-1]).casefold()
        assert all(word in warnings for word in ("root", "api")), locale
        assert not any(word in entry["body"].casefold() for word in ("telegram", "/join")), locale
        assert re.search(r"(?<![\w@./-])mintbot\.ai(?![\w/-])", paragraphs[-1]), locale
        assert len(paragraphs[-1]) <= 120, locale
    for texts in [welcome, *welcome["localized"].values()]:
        assert set(texts) >= {"title", "body", "button"}
        assert len(texts["title"]) <= 80 and len(texts["body"]) <= 2000
        assert len(texts["button"]) <= 40
        for field in ("title", "button"):
            assert not any(ord(c) < 32 for c in texts[field])
        assert not any(ord(c) < 32 and c != "\n" for c in texts["body"])


def test_manifest_declares_no_network():
    manifest = json.loads((ROOT / "agent-extension.json").read_text())
    assert manifest["permissions"]["network_egress"] == []
