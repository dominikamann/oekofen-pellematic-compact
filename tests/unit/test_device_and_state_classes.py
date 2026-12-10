"""Device and state classes that were wrong on real responses (discussions #41, #115).

`api_response_stirling_condens_e.json` is a Pellematic Condens_e with a Stirling
engine, `api_response_wireless_fr.json` a French Touch with a wireless room
sensor. The values themselves were already scaled right; what was missing:
the Stirling energy total was no counter (the energy dashboard did not offer
it), its energy of today and yesterday in Wh had no device class (and Home
Assistant allows no "measurement" for energy), the humidity
of the wireless sensor was no humidity, and texts (the name of the sensor, the
time of its last update, a clock time) had a state class.
"""

from __future__ import annotations

import pytest

from custom_components.oekofen_pellematic_compact.dynamic_discovery import discover_all_entities
from custom_components.oekofen_pellematic_compact.sensor import PellematicSensor

from tests.conftest import load_fixture


class _Hub:
    def __init__(self, data):
        self.data = data


def _sensors(fixture: str) -> dict[tuple[str, str], PellematicSensor]:
    data = load_fixture(fixture)
    return {
        (definition["component"], definition["key"]): PellematicSensor(
            hub_name="Pellematic", hub=_Hub(data), device_info={}, sensor_definition=definition
        )
        for definition in discover_all_entities(data)["sensors"]
    }


@pytest.mark.parametrize(
    "key,state,device_class,state_class",
    [
        ("L_power_totals", 2768.5313, "energy", "total_increasing"),
        ("L_power_today", 766.8, "energy", "total_increasing"),
        ("L_power_yesterday", 867.9, "energy", None),
        ("L_voltage", 237.5, "voltage", "measurement"),
        ("L_frequency", 50.03, "frequency", "measurement"),
    ],
)
def test_stirling(key, state, device_class, state_class):
    sensor = _sensors("api_response_stirling_condens_e.json")[("stirling", key)]
    assert sensor.state == pytest.approx(state)
    assert sensor.device_class == device_class
    assert sensor.state_class == state_class


def test_wireless_sensor():
    sensors = _sensors("api_response_wireless_fr.json")
    humidity = sensors[("wireless1", "L_wireless_hum")]
    assert humidity.state == pytest.approx(47.1)
    assert humidity.device_class == "humidity"
    assert humidity.state_class == "measurement"
    for key in ("L_wireless_name", "L_wireless_update"):
        assert sensors[("wireless1", key)].state_class is None, key


def test_humidity_without_a_unit_is_left_alone():
    """Bare-value firmware gives no unit: nothing tells whether it is scaled."""
    sensor = _sensors("api_response_nl_bare_wireless.json")[("wireless1", "L_wireless_hum")]
    assert sensor.device_class is None


def test_a_clock_time_has_no_state_class():
    sensor = _sensors("api_response_4hk_jba.json")[("pe1", "suction_clean_time")]
    assert isinstance(sensor.state, str)
    assert sensor.state_class is None
