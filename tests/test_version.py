"""Tests for release metadata consistency."""

import json
import tomllib
from pathlib import Path

import yaml

from custom_components.annual_events.const import EXPIRED_REMINDERS, PROACTIVE_MODES, VERSION

_ROOT = Path(__file__).resolve().parents[1]


def test_release_versions_are_consistent():
    """Keep package, manifest, diagnostics, and frontend cache versions aligned."""
    manifest = json.loads(
        (_ROOT / "custom_components" / "annual_events" / "manifest.json").read_text(
            encoding="utf-8"
        )
    )
    pyproject = tomllib.loads((_ROOT / "pyproject.toml").read_text(encoding="utf-8"))

    assert manifest["version"] == VERSION == pyproject["project"]["version"]


def test_translations_cover_actions_options_and_repairs():
    """Catch missing translations when the schema or the panel changes."""
    source = _ROOT / "custom_components" / "annual_events"
    translations = source / "translations"
    services = yaml.safe_load((source / "services.yaml").read_text(encoding="utf-8"))

    def keys(node):
        if isinstance(node, dict):
            return {k: keys(v) for k, v in node.items()}
        assert isinstance(node, str) and node.strip()
        return True

    english = json.loads((translations / "en.json").read_text(encoding="utf-8"))
    german = json.loads((translations / "de.json").read_text(encoding="utf-8"))
    assert keys(english) == keys(german)
    assert services.keys() == english["services"].keys()
    for service, schema in services.items():
        fields = schema["fields"]
        assert fields.keys() == english["services"][service]["fields"].keys()
        if "proactive_mode" in fields:
            select = fields["proactive_mode"]["selector"]["select"]
            expected = english["selector"][select["translation_key"]]["options"]
            assert set(select["options"]) == set(PROACTIVE_MODES) == expected.keys()
    assert english["selector"]["expired_reminders"]["options"].keys() == set(EXPIRED_REMINDERS)
    assert (
        english["options"]["step"]["init"]["data"].keys()
        == english["options"]["step"]["init"]["data_description"].keys()
    )
