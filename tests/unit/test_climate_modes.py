"""The thermostat of a heating circuit maps the circuit's mode to Home Assistant (#275).

The circuit knows four modes (mode_auto): 0 off, 1 auto, 2 heat, 3 setback.
Off is off in both directions. Setback heats to the setback temperature, so it
shows as heat; the attribute `mode` tells it apart, and a temperature set
then is the setback temperature.
"""

import copy
from unittest.mock import patch

import pytest
from homeassistant.helpers import entity_registry as er

from custom_components.oekofen_pellematic_compact.const import DOMAIN
from tests.conftest import load_fixture
from tests.unit.test_dashboard_service import _setup

FIXTURE = "api_response_base_da.json"


def _entity_id(hass):
    entity_id = er.async_get(hass).async_get_entity_id("climate", DOMAIN, "pellematic_hk1_climate")
    assert entity_id
    return entity_id


async def _setup_with_mode(hass, mode):
    data = copy.deepcopy(load_fixture(FIXTURE))
    data["hk1"]["mode_auto"]["val"] = mode
    with patch("tests.unit.test_dashboard_service.load_fixture", return_value=data):
        entry = await _setup(hass, FIXTURE)
    return entry, data


@pytest.mark.parametrize(
    ("mode", "hvac_mode", "name"),
    [(0, "off", "off"), (1, "auto", "auto"), (2, "heat", "heat"), (3, "heat", "setback")],
)
async def test_the_mode_shows_right_after_setup(hass, enable_custom_integrations, mode, hvac_mode, name):
    """No poll needed: the data fetched during setup is shown at once."""
    await _setup_with_mode(hass, mode)
    state = hass.states.get(_entity_id(hass))
    assert state.state == hvac_mode
    assert state.attributes["mode"] == name


@pytest.mark.parametrize(("hvac_mode", "written"), [("off", 0), ("auto", 1), ("heat", 2)])
async def test_switching_writes_the_matching_mode(hass, enable_custom_integrations, hvac_mode, written):
    entry, _ = await _setup_with_mode(hass, 1)
    hub = entry.runtime_data.hub
    with patch.object(hub, "send_pellematic_data") as send:
        await hass.services.async_call(
            "climate", "set_hvac_mode", {"entity_id": _entity_id(hass), "hvac_mode": hvac_mode}, blocking=True
        )
    send.assert_called_once_with(written, "hk1", "mode_auto")
    assert hass.states.get(_entity_id(hass)).state == hvac_mode


@pytest.mark.parametrize(("mode", "key"), [(3, "temp_setback"), (2, "temp_heat"), (1, "temp_heat")])
async def test_a_temperature_goes_to_the_active_setting(hass, enable_custom_integrations, mode, key):
    entry, data = await _setup_with_mode(hass, mode)
    hub = entry.runtime_data.hub
    with patch.object(hub, "send_pellematic_data") as send:
        await hass.services.async_call(
            "climate", "set_temperature", {"entity_id": _entity_id(hass), "temperature": 18.5}, blocking=True
        )
    value, prefix, written = send.call_args.args
    assert (prefix, written) == ("hk1", key)
    if key == "temp_setback":
        assert value == 185
