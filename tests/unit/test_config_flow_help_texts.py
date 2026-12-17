"""Every field of the setup and reconfigure dialogs has a help text in every language.

Home Assistant shows `data_description` below a field; the quality scale's
config-flow rule asks for it.
"""

import json
from pathlib import Path

import pytest

BASE = Path(__file__).parent.parent.parent / "custom_components" / "oekofen_pellematic_compact"
FILES = ("strings.json", "translations/en.json", "translations/de.json", "translations/fr.json")


def _steps(file):
    return json.loads((BASE / file).read_text(encoding="utf-8"))["config"]["step"]


@pytest.mark.parametrize("file", FILES)
def test_every_field_has_a_help_text(file):
    for name, step in _steps(file).items():
        fields = step.get("data", {})
        help_texts = step.get("data_description", {})
        assert set(help_texts) == set(fields), (file, name)
        for field, text in help_texts.items():
            assert text.strip(), (file, name, field)


def test_the_help_texts_name_the_same_fields_in_every_language():
    reference = {name: set(step.get("data_description", {})) for name, step in _steps("strings.json").items()}
    for file in FILES[1:]:
        assert {name: set(step.get("data_description", {})) for name, step in _steps(file).items()} == reference, file


def test_strings_and_english_agree():
    assert _steps("strings.json") == _steps("translations/en.json")


def test_the_setup_dialog_names_every_field_of_its_form():
    """A field of the form without an entry here shows up with its raw key and no help."""
    from custom_components.oekofen_pellematic_compact.config_flow import STEP_USER_DATA_SCHEMA

    fields = {str(key) for key in STEP_USER_DATA_SCHEMA.schema}
    assert fields == {"host", "name", "scan_interval", "charset", "old_firmware"}
    assert set(_steps("strings.json")["user"]["data"]) == fields


def test_the_reconfigure_dialog_names_every_field_of_its_form():
    """The reconfigure form is built inside the step; these are its fields."""
    assert set(_steps("strings.json")["reconfigure"]["data"]) == {
        "host", "scan_interval", "charset", "old_firmware", "notifications",
    }
