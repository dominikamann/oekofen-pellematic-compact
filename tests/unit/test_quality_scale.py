"""quality_scale.yaml lists every Bronze rule with a valid status, and says why where it is not done.

The file is a checklist for a custom integration; manifest.json must not
claim a tier as long as rules are open.
"""

import json
from pathlib import Path

import yaml

BASE = Path(__file__).parent.parent.parent / "custom_components" / "oekofen_pellematic_compact"

BRONZE = {
    "action-setup", "appropriate-polling", "brands", "common-modules", "config-flow",
    "config-flow-test-coverage", "dependency-transparency", "docs-actions", "docs-conditions",
    "docs-high-level-description", "docs-installation-instructions", "docs-removal-instructions",
    "docs-triggers", "entity-event-setup", "entity-unique-id", "has-entity-name", "runtime-data",
    "test-before-configure", "test-before-setup", "unique-config-entry",
}


def _rules():
    return yaml.safe_load((BASE / "quality_scale.yaml").read_text(encoding="utf-8"))["rules"]


def _status(value):
    return value if isinstance(value, str) else value["status"]


def test_every_bronze_rule_is_listed():
    assert BRONZE <= set(_rules())


def test_each_status_is_valid_and_open_rules_say_why():
    for rule, value in _rules().items():
        assert _status(value) in ("done", "todo", "exempt"), rule
        if _status(value) != "done":
            assert isinstance(value, dict) and value.get("comment", "").strip(), rule


def test_the_manifest_claims_no_tier_while_bronze_is_open():
    manifest = json.loads((BASE / "manifest.json").read_text(encoding="utf-8"))
    open_rules = [rule for rule in BRONZE if _status(_rules()[rule]) == "todo"]
    if open_rules:
        assert "quality_scale" not in manifest, open_rules


def test_runtime_data_is_really_done():
    """A 'done' that the code contradicts would make the checklist worthless."""
    sources = "".join(path.read_text(encoding="utf-8") for path in BASE.glob("*.py"))
    assert _status(_rules()["runtime-data"]) == "done"
    assert "hass.data[DOMAIN][" not in sources
    assert "entry.runtime_data = PellematicData(" in sources


def test_the_setup_help_texts_back_config_flow_done():
    strings = json.loads((BASE / "strings.json").read_text(encoding="utf-8"))
    assert _status(_rules()["config-flow"]) == "done"
    for step in strings["config"]["step"].values():
        assert step["data_description"]


def test_a_poll_interval_field_keeps_appropriate_polling_open():
    """The rule wants a fixed interval; as long as the dialogs offer one, it is not done."""
    from custom_components.oekofen_pellematic_compact.config_flow import STEP_USER_DATA_SCHEMA

    if "scan_interval" in {str(key) for key in STEP_USER_DATA_SCHEMA.schema}:
        assert _status(_rules()["appropriate-polling"]) == "todo"


def test_action_setup_is_really_done():
    """The actions are registered in async_setup, not per installation."""
    source = (BASE / "__init__.py").read_text(encoding="utf-8")
    setup = source[source.index("async def async_setup(hass"):source.index("async def async_setup_entry(")]
    setup = setup[: setup.index("\n\n\n")]
    assert _status(_rules()["action-setup"]) == "done"
    assert "await async_setup_services(hass)" in setup
    assert source.count("await async_setup_services(hass)") == 1


def test_the_readme_backs_the_docs_rules():
    readme = (BASE.parent.parent / "README.md").read_text(encoding="utf-8")
    assert _status(_rules()["docs-removal-instructions"]) == "done"
    assert "## Removing the integration" in readme
    assert _status(_rules()["docs-actions"]) == "done"
    assert "## Actions" in readme
    for action in ("oekofen_pellematic_compact.rediscover_components", "oekofen_pellematic_compact.generate_dashboard"):
        assert action in readme


def test_test_before_setup_is_really_done():
    source = (BASE / "__init__.py").read_text(encoding="utf-8")
    setup = source[source.index("async def async_setup_entry("):]
    setup = setup[: setup.index("\nasync def ") if "\nasync def " in setup else len(setup)]
    assert _status(_rules()["test-before-setup"]) == "done"
    assert "raise ConfigEntryNotReady(" in setup
