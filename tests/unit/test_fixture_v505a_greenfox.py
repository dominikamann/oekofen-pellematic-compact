"""Touch V5.05a with a GreenFOX 13/18, a 1000 l buffer and a Power2Heat section (discussion #150).

The first firmware 5 response in the tests. It reports a section "pwrbox" ("data f
greenbox"): a heating rod run on PV surplus, with its mode, offset, switch-off temperature
and power.
"""
from tests.conftest import load_fixture
from custom_components.oekofen_pellematic_compact.dynamic_discovery import discover_all_entities

FIXTURE = "api_response_v505a_greenfox.json"


def _by_component(component: str) -> dict:
    entities = discover_all_entities(load_fixture(FIXTURE))
    return {
        entity["key"]: (kind, entity)
        for kind, found in entities.items()
        for entity in found
        if entity["component"] == component
    }


def test_the_power2heat_section_becomes_entities_with_a_readable_prefix():
    pwrbox = _by_component("pwrbox")
    assert {key: kind for key, (kind, _) in pwrbox.items()} == {
        "L_p2h_tmp": "sensors",
        "L_p2h_heaterpwr": "sensors",
        "p2h_mode": "selects",
        "p2h_heat_once": "selects",
        "p2h_offset": "numbers",
        "p2h_offtemp": "numbers",
        "p2h_hyst": "numbers",
        "p2h_max": "numbers",
    }
    for _, entity in pwrbox.values():
        assert entity["name"].startswith("Power2Heat "), entity["name"]
    assert pwrbox["p2h_offtemp"][1]["unit"] == "°C"


def test_the_mixed_charset_is_read_as_the_integration_reads_it():
    # Mostly UTF-8 with two ISO-8859-1 bytes: read as ISO-8859-1 the units became "Â°C"
    # and the temperatures lost their device class.
    pwrbox = _by_component("pwrbox")
    assert pwrbox["p2h_offtemp"][1].get("device_class") == "temperature"
    assert _by_component("system")["L_ambient"][1]["name"].endswith("Außentemperatur")


def test_the_heat_pump_and_its_seasonal_figures_are_there():
    assert len(_by_component("wp1")) > 40
    wp_data = _by_component("wp_data1")
    assert {"L_jaz_all", "L_jaz_heat", "L_total_electric", "L_total_therm"} <= set(wp_data)
