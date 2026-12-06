"""The heat pump superheat arrives in kelvin but with factor 0.1.

Both responses with metadata that contain a heat pump show it: the value of
`L_overheat_is` equals suction temperature minus evaporating temperature
(`L_compressor_in` - `L_temp_vap`, both factor 1) when it is NOT scaled.
Scaled by the declared factor the entity showed 1.1 K instead of 11.1 K.
"""

from __future__ import annotations

import pytest

from custom_components.oekofen_pellematic_compact.const import get_api_value
from custom_components.oekofen_pellematic_compact.dynamic_discovery import (
    discover_all_entities,
)
from custom_components.oekofen_pellematic_compact.sensor import PellematicSensor
from tests.conftest import load_fixture


class _StubHub:
    def __init__(self, data):
        self.data = data


def _sensor(api_data, component, key):
    definition = next(
        d
        for d in discover_all_entities(api_data)["sensors"]
        if d["component"] == component and d["key"] == key
    )
    return PellematicSensor(
        hub_name="Pellematic",
        hub=_StubHub(api_data),
        device_info={},
        sensor_definition=definition,
    )


@pytest.mark.parametrize(
    "fixture", ["api_response_base_csta.json", "api_response_greenmode.json"]
)
def test_superheat_matches_suction_minus_evaporating_temperature(fixture):
    api_data = load_fixture(fixture)
    wp = api_data["wp1"]
    assert wp["L_overheat_is"]["factor"] == 0.1  # what the firmware declares
    expected = get_api_value(wp["L_compressor_in"]) - get_api_value(wp["L_temp_vap"])

    assert _sensor(api_data, "wp1", "L_overheat_is").state == pytest.approx(expected, abs=0.2)


def test_superheat_set_point_is_kelvin_too():
    api_data = load_fixture("api_response_greenmode.json")

    assert _sensor(api_data, "wp1", "L_overheat_set").state == pytest.approx(8.0, abs=0.01)


def test_integer_tenths_would_still_be_scaled():
    """A firmware sending real tenths (an integer) keeps its factor."""
    api_data = {"wp1": {"L_overheat_is": {"val": 111, "unit": "K", "factor": 0.1}}}

    assert _sensor(api_data, "wp1", "L_overheat_is").state == pytest.approx(11.1)


def test_other_components_and_keys_keep_their_factor():
    api_data = {
        "pe1": {"L_overheat_is": {"val": 11.5, "unit": "K", "factor": 0.1}},
        "wp1": {"L_temp_flow_is": {"val": 351.0, "unit": "°C", "factor": 0.1}},
    }

    assert _sensor(api_data, "pe1", "L_overheat_is").state == pytest.approx(1.15)
    assert _sensor(api_data, "wp1", "L_temp_flow_is").state == pytest.approx(35.1)
