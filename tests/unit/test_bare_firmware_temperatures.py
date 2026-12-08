"""Firmware without metadata: temperatures whose key does not say "temp", and decimals.

Such firmware reports raw tenths ("638" for 63.8 °C) and no unit. The key of
buffer, solar tank and outside temperature does not contain "temp", so they
were passed on unscaled; a heat pump value with decimals (12.2) was cut to 1.2.
"""

import pytest
from homeassistant.helpers import entity_registry as er

from custom_components.oekofen_pellematic_compact.const import DOMAIN
from custom_components.oekofen_pellematic_compact.dynamic_discovery import (
    UNITLESS_TEMPERATURE_KEYS,
    infer_device_class,
)
from tests.unit.test_dashboard_service import _setup


@pytest.fixture
def expected_lingering_timers():
    return True


def _state(hass, unique_id):
    entity_id = er.async_get(hass).async_get_entity_id("sensor", DOMAIN, unique_id)
    assert entity_id, unique_id
    return hass.states.get(entity_id).state


async def test_buffer_and_outside_temperature_are_scaled(hass, enable_custom_integrations):
    await _setup(hass, "api_response_nl_bare_wireless.json")  # L_tpo_act 638, L_tpm_act 540, L_ambient 44
    assert float(_state(hass, "pellematic_pu1_L_tpo_act")) == 63.8
    assert float(_state(hass, "pellematic_pu1_L_tpm_act")) == 54.0
    assert float(_state(hass, "pellematic_system_L_ambient")) == 4.4
    assert float(_state(hass, "pellematic_hk1_L_flowtemp_act")) == 55.7  # as before


async def test_solar_tank_and_heat_pump_decimals(hass, enable_custom_integrations):
    await _setup(hass, "api_response_green_kn.json")  # L_spu 547, L_temp_flow_is 12.2, L_ambient -51
    assert float(_state(hass, "pellematic_sk1_L_spu")) == 54.7
    assert float(_state(hass, "pellematic_wp1_L_temp_flow_is")) == 12.2
    assert float(_state(hass, "pellematic_system_L_ambient")) == -5.1
    assert float(_state(hass, "pellematic_sk1_L_koll_temp")) == 38.5  # as before


async def test_firmware_with_metadata_is_untouched(hass, enable_custom_integrations):
    await _setup(hass, "api_response_base_da.json")
    from tests.conftest import load_fixture

    data = load_fixture("api_response_base_da.json")
    raw = data["pu1"]["L_tpo_act"]
    assert float(_state(hass, "pellematic_pu1_L_tpo_act")) == pytest.approx(float(raw["val"]) * float(raw["factor"]))


def test_only_values_without_unit_are_inferred():
    for key in ("L_tpo_act", "L_tpm_set", "L_spu", "L_ambient"):
        assert key.lower() in UNITLESS_TEMPERATURE_KEYS
        assert infer_device_class({}, key) == "temperature"
    assert infer_device_class({"unit": "%"}, "L_ambient") != "temperature"
    assert infer_device_class({}, "L_pump") is None
    assert infer_device_class({}, "ambient_mode") is None
