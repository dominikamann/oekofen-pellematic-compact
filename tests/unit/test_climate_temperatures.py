"""The thermostat of a heating circuit reports its temperatures on every Home Assistant.

Home Assistant 2026.12 renamed the temperature members of climate entities
(issue #233); the entity defines the names the running version knows.
"""

import logging

import pytest
from homeassistant.components.climate import ClimateEntity
from homeassistant.helpers import entity_registry as er

from custom_components.oekofen_pellematic_compact.climate import NATIVE_TEMPERATURES, PellematicClimate
from custom_components.oekofen_pellematic_compact.const import DOMAIN
from tests.conftest import load_fixture
from tests.unit.test_dashboard_service import _setup


def _climate(hass):
    entity_id = er.async_get(hass).async_get_entity_id("climate", DOMAIN, "pellematic_hk1_climate")
    assert entity_id
    return hass.states.get(entity_id)


async def test_thermostat_shows_room_and_target_temperature(hass, enable_custom_integrations):
    await _setup(hass, "api_response_base_da.json")
    circuit = load_fixture("api_response_base_da.json")["hk1"]
    state = _climate(hass)
    target = float(circuit["L_roomtemp_set"]["val"]) / 10
    assert state.attributes["temperature"] == pytest.approx(target)
    if "L_roomtemp_act" in circuit:
        assert state.attributes["current_temperature"] == pytest.approx(float(circuit["L_roomtemp_act"]["val"]) / 10)
    assert state.attributes["min_temp"] < target < state.attributes["max_temp"]


async def test_thermostat_uses_no_deprecated_member(hass, enable_custom_integrations, caplog):
    with caplog.at_level(logging.WARNING):
        await _setup(hass, "api_response_base_da.json")
    assert _climate(hass) is not None
    assert "deprecated" not in caplog.text.lower()


def test_the_names_follow_the_running_home_assistant():
    assert NATIVE_TEMPERATURES == hasattr(ClimateEntity, "native_target_temperature")
    own = vars(PellematicClimate)
    if NATIVE_TEMPERATURES:
        assert "native_target_temperature" in own and "native_current_temperature" in own
        assert "target_temperature" not in own and "current_temperature" not in own
    else:
        assert "target_temperature" in own and "current_temperature" in own
        assert "native_target_temperature" not in own


async def test_room_temperature_is_scaled(hass, enable_custom_integrations):
    """The fixture reports a room temperature of 0; give it a real one."""
    import copy
    from unittest.mock import patch

    from tests.unit.test_dashboard_service import FETCH

    data = copy.deepcopy(load_fixture("api_response_base_da.json"))
    data["hk1"]["L_roomtemp_act"]["val"] = 213
    with patch("tests.unit.test_dashboard_service.load_fixture", return_value=data):
        await _setup(hass, "api_response_base_da.json")
    assert _climate(hass).attributes["current_temperature"] == pytest.approx(21.3)


def test_on_a_home_assistant_with_the_new_names_only_those_are_used():
    """The test environment may still run a version with the old names: build the class for both."""
    import importlib
    from unittest.mock import MagicMock, patch

    import homeassistant.components.climate as ha_climate

    from custom_components.oekofen_pellematic_compact import climate as module

    old = type("OldClimate", (), {"current_temperature": None, "target_temperature": None})
    new = type("NewClimate", (), {"native_current_temperature": None, "native_target_temperature": None})
    try:
        for base, native in ((old, False), (new, True)):
            with patch.object(ha_climate, "ClimateEntity", base):
                importlib.reload(module)
            assert module.NATIVE_TEMPERATURES is native
            own = vars(module.PellematicClimate)
            entity = module.PellematicClimate("Pellematic", MagicMock(data={}), {}, "hk1", 1)
            if native:
                assert {"native_current_temperature", "native_target_temperature"} <= set(own)
                assert not {"current_temperature", "target_temperature"} & set(own)
                assert "_attr_native_temperature_unit" in vars(entity) and "_attr_temperature_unit" not in vars(entity)
            else:
                assert {"current_temperature", "target_temperature"} <= set(own)
                assert not {"native_current_temperature", "native_target_temperature"} & set(own)
                assert "_attr_temperature_unit" in vars(entity) and "_attr_native_temperature_unit" not in vars(entity)
            assert not {"_attr_current_temperature", "_attr_target_temperature"} & set(vars(entity))
    finally:
        importlib.reload(module)


def test_config_flow_declares_no_connection_class():
    """CONN_CLASS_* is deprecated and goes in Home Assistant 2027.5; manifest.json has iot_class."""
    import json
    from pathlib import Path

    from custom_components.oekofen_pellematic_compact import config_flow

    assert "CONNECTION_CLASS" not in vars(config_flow.OekofenPellematicCompactConfigFlow)
    source = Path(config_flow.__file__).read_text(encoding="utf-8")
    assert "CONN_CLASS" not in source
    manifest = json.loads((Path(config_flow.__file__).parent / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["iot_class"] == "local_polling"
