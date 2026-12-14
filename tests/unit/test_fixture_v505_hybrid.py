"""Touch V5.05 with a Pellematic Compact ZeroFlame 14 kW and a GreenFOX 9/14 (discussion #215).

The first hybrid in the tests that reports the boiler (`pe1`) and the heat pump (`wp1`)
side by side, set to German. The response was taken while the compressor ran; the
boiler stood by, and its pellet counters carry the firmware's placeholder 32765.

Its daily log (12 December 2026, 0 °C on average) is the first one with heat pump
columns ("WP1 ..."): the boiler did not burn that day, the heat pump heated alone.
"""
from pathlib import Path

import pytest

from custom_components.oekofen_pellematic_compact.const import get_api_value
from custom_components.oekofen_pellematic_compact.daily_log import boilers, parse, summarize
from custom_components.oekofen_pellematic_compact.diagnosis import Diagnosis
from custom_components.oekofen_pellematic_compact.dynamic_discovery import discover_all_entities
from custom_components.oekofen_pellematic_compact.sensor import PellematicSensor
from tests.conftest import load_fixture

FIXTURE = "api_response_v505_hybrid_zeroflame.json"
LOG = Path(__file__).parent.parent / "fixtures" / "log_hybrid_greenfox_v505_2026_12_12.csv"


class _Hub:
    def __init__(self, data):
        self.data = data


def _state(data, component, key):
    definition = next(
        d for d in discover_all_entities(data)["sensors"] if d["component"] == component and d["key"] == key
    )
    return PellematicSensor(hub_name="Pellematic", hub=_Hub(data), device_info={}, sensor_definition=definition).state


def test_boiler_and_heat_pump_are_both_there():
    components = {entity["component"] for found in discover_all_entities(load_fixture(FIXTURE)).values() for entity in found}
    assert {"pe1", "wp1", "wp_data1", "hk1", "pu1", "ww1"} <= components


def test_the_heat_pump_figures_read_right():
    data = load_fixture(FIXTURE)
    wp = data["wp1"]
    # Superheat in kelvin although the firmware declares factor 0.1 (see test_heat_pump_superheat_scale).
    assert _state(data, "wp1", "L_overheat_is") == pytest.approx(
        get_api_value(wp["L_compressor_in"]) - get_api_value(wp["L_temp_vap"]), abs=0.2
    )
    # Flow rate times spread gives the reported heating power: 12.4 l/min x 5.8 K = 5.0 kW.
    flow = _state(data, "wp1", "L_flowrate")
    spread = _state(data, "wp1", "L_temp_flow_is") - _state(data, "wp1", "L_temp_return_is")
    assert flow == pytest.approx(12.4, abs=0.1)
    assert flow / 60 * 4.18 * spread * 1000 == pytest.approx(_state(data, "wp1", "L_temp_heater"), rel=0.05)
    assert _state(data, "wp1", "L_fan") == pytest.approx(37.1, abs=0.1)


def test_the_idle_boilers_placeholders_are_no_values():
    data = load_fixture(FIXTURE)
    assert data["pe1"]["L_pellets_today"]["val"] == 32765
    assert _state(data, "pe1", "L_pellets_today") is None
    assert _state(data, "pe1", "L_pellets_yesterday") is None
    assert _state(data, "pe1", "L_ext_temp") is None


def test_the_heat_pump_columns_of_the_daily_log_are_no_boiler():
    columns, rows = parse(LOG.read_bytes().decode("iso-8859-1"))
    assert boilers(columns) == ["pe1"]
    assert "wp1 p_heiz" in columns and "wp1 p_elekt" in columns


def test_a_day_on_which_only_the_heat_pump_heated():
    summary = summarize(*parse(LOG.read_bytes().decode("iso-8859-1")), "pe1")
    assert summary["date"] == "2026-12-12" and summary["minutes"] == 1438
    assert summary["burn_minutes"] == 0 and summary["ignitions"] == 0 and summary["igniter_minutes"] == 0
    assert summary["suctions"] == 0 and summary["cleanings"] == 0
    assert summary["ash_kg"] is None and summary["hopper_kg"] == 17.0


def test_a_day_without_burning_raises_no_finding():
    diagnosis = Diagnosis({}, "de")
    assert diagnosis.add_daily_log(LOG.read_bytes().decode("iso-8859-1"))
    diagnosis.update({}, 0.0, "2026-12-13T08:00:00+01:00")
    assert diagnosis.daily_logs["pe1"].findings() == []


@pytest.mark.parametrize(
    "fixture, pump",
    [(FIXTURE, 37), ("api_response_base_csta.json", 43), ("api_response_v505a_greenfox.json", 47)],
)
def test_the_heat_pump_circulation_pump_is_a_percentage_like_the_buffer_pump(fixture, pump):
    """`L_uwp` comes as a fraction without unit; the buffer pump reports the same pump in percent."""
    data = load_fixture(fixture)
    assert data["pu1"]["L_pump"]["val"] == pump
    definition = next(d for d in discover_all_entities(data)["sensors"] if d["component"] == "wp1" and d["key"] == "L_uwp")
    assert definition["unit"] == "%" and definition["state_class"] == "measurement"
    assert _state(data, "wp1", "L_uwp") == pytest.approx(pump, abs=1)


def test_only_the_unitless_fraction_is_turned_into_percent():
    stopped = {"wp1": {"L_uwp": {"val": 0.0, "factor": 1, "text": "Umwaelzpumpe"}}}
    assert _state(stopped, "wp1", "L_uwp") == 0
    # A firmware that one day sends percent with its unit keeps what it says.
    declared = {"wp1": {"L_uwp": {"val": 37, "unit": "%", "factor": 1, "text": "Umwaelzpumpe"}}}
    assert _state(declared, "wp1", "L_uwp") == 37
    # Not a heat pump: left alone.
    other = {"pu1": {"L_uwp": {"val": 0.5, "factor": 1, "text": "x"}}}
    assert _state(other, "pu1", "L_uwp") == 0.5


def test_a_bare_value_keeps_its_scale_and_gets_no_unit():
    """Firmware without metadata: nothing shows the scale, so discovery and sensor both leave it."""
    bare = {"wp1": {"L_uwp": 0.43}}
    definition = next(d for d in discover_all_entities(bare)["sensors"] if d["key"] == "L_uwp")
    assert not definition["unit"]
    assert _state(bare, "wp1", "L_uwp") == 0.43
