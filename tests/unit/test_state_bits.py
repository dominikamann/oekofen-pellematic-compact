"""State bits of heating circuit, hot water, buffer and solar circuit (`state_bits`).

The real responses are the yardstick: the `L_statetext` of a component is the
'|'-joined list of the texts of the bits set in `L_state`, in ascending order
of the bits.

What the fixtures can and cannot show:
  * No fixture is excluded from the count check (parts of the text = set
    bits); every set bit in every fixture is in the tables.
  * The text check runs against German and French. `api_response_nl_bare_
    wireless.json` is Dutch, a language the module has no texts for, so only
    its count is checked. No fixture is English, so the English texts cannot
    be compared with a controller.
  * Three fixtures carry damaged umlauts (`api_response_be72.json`,
    `api_response_fren.json`, `api_response_mg.json`: "au?erhalb",
    "auﬂerhalb") and one is double-encoded (`api_response_greenmode.json`).
    Texts are therefore compared on their ASCII letters and digits only.
"""

from __future__ import annotations

import glob
import os
import re
from types import SimpleNamespace

import pytest

from custom_components.oekofen_pellematic_compact import state_bits
from custom_components.oekofen_pellematic_compact.const import get_api_value
from custom_components.oekofen_pellematic_compact.dynamic_discovery import (
    discover_all_entities,
)
from custom_components.oekofen_pellematic_compact.sensor import PellematicSensor
from custom_components.oekofen_pellematic_compact.state_bits import (
    STATE_BITS,
    TEXTS,
    describe,
    flags,
    kind_of,
    unknown_bits,
)
from tests.conftest import load_fixture

FIXTURES = os.path.join(os.path.dirname(__file__), "..", "fixtures")

# Dutch: counted, texts not compared.
OTHER_LANGUAGE = {"api_response_nl_bare_wireless.json"}


def _states():
    """(fixture, component, raw L_state, L_statetext) of every hk/ww/pu/sk."""
    found = []
    for path in sorted(glob.glob(os.path.join(FIXTURES, "*.json"))):
        name = os.path.basename(path)
        for component, values in load_fixture(name).items():
            if kind_of(component) is None or not isinstance(values, dict):
                continue
            if "L_state" not in values or "L_statetext" not in values:
                continue
            found.append(
                (name, component, values["L_state"], get_api_value(values["L_statetext"]))
            )
    return found


STATES = _states()
IDS = [f"{name}:{component}" for name, component, _, _ in STATES]


def _plain(text: str) -> str:
    """ASCII letters and digits in lower case; survives damaged umlauts."""
    return re.sub(r"[^a-z0-9]", "", text.encode("ascii", "ignore").decode().lower())


def test_fixtures_cover_all_four_kinds():
    assert len(STATES) > 100
    assert {kind_of(component) for _, component, _, _ in STATES} == set(STATE_BITS)


def test_no_state_of_these_kinds_carries_a_format():
    """With a `format` the state would be an index, as on the boiler."""
    for name, component, raw, _ in STATES:
        assert not (isinstance(raw, dict) and "format" in raw), (name, component)


@pytest.mark.parametrize("name,component,raw,text", STATES, ids=IDS)
def test_every_set_bit_is_known_and_matches_the_number_of_text_parts(
    name, component, raw, text
):
    assert unknown_bits(component, raw) == []
    value = int(get_api_value(raw))
    found = flags(component, raw)
    assert len(found) == bin(value).count("1")
    assert len(text.split("|")) == len(found)


@pytest.mark.parametrize(
    "name,component,raw,text",
    [state for state in STATES if state[0] not in OTHER_LANGUAGE],
    ids=[i for i, state in zip(IDS, STATES) if state[0] not in OTHER_LANGUAGE],
)
def test_texts_match_the_controller_in_german_or_french(name, component, raw, text):
    parts = [_plain(part) for part in text.split("|")]
    german = [_plain(t) for t in describe(component, raw, "de")]
    french = [_plain(t) for t in describe(component, raw, "fr")]
    assert parts in (german, french)


def test_both_languages_occur_in_the_fixtures():
    """Guards the check above against comparing with one language only."""
    seen = set()
    for name, component, raw, text in STATES:
        parts = [_plain(part) for part in text.split("|")]
        for language in ("de", "fr"):
            if parts == [_plain(t) for t in describe(component, raw, language)]:
                seen.add(language)
    assert seen == {"de", "fr"}


def test_official_example():
    """Interface V2.08: 1056 = heating mode on + outdoor above heating limit."""
    assert flags("hk", 1056) == [state_bits.HEATING, state_bits.ABOVE_HEATING_LIMIT]
    assert describe("hk", 1056, "de") == ["Heizbetrieb aktiv", "Außentemp über Heizgrenze"]
    assert describe("hk1", {"val": "1056", "factor": 1}, "en") == [
        "Heating mode active",
        "Outdoor temperature above heating limit",
    ]


def test_every_flag_has_a_text_in_every_language():
    used = {flag for table in STATE_BITS.values() for flag in table.values()}
    assert set(TEXTS) == {"en", "de", "fr"}
    for language, texts in TEXTS.items():
        assert set(texts) == used, language
        assert all(text.strip() for text in texts.values()), language


def test_tables_stay_inside_the_official_ranges():
    highest = {"hk": 24, "ww": 20, "pu": 13, "sk": 18}
    for kind, table in STATE_BITS.items():
        assert min(table) >= 0 and max(table) <= highest[kind]
        assert len(set(table.values())) == len(table), kind
    # The official list names solar bits 10 and 11 alike.
    assert 10 not in STATE_BITS["sk"] and 11 not in STATE_BITS["sk"]


def test_language_falls_back_to_english():
    english = describe("pu", 512, "en")
    assert english == ["Demand off"]
    assert describe("pu", 512, "nl") == english
    assert describe("pu", 512, None) == english
    assert describe("pu", 512, "de-AT") == ["Anforderung Aus"]
    assert describe("pu", 512, "fr_CH") == ["Demande marche off"]


def test_unknown_bits_are_skipped():
    assert flags("hk", 1 << 30) == []
    assert flags("hk", (1 << 30) | 32) == [state_bits.HEATING]
    assert unknown_bits("hk", (1 << 30) | 32) == [30]
    assert flags("sk", (1 << 10) | (1 << 11) | 2) == [state_bits.MODE_OFF]


@pytest.mark.parametrize(
    "raw",
    [
        None,
        "",
        "Heizbetrieb aktiv",
        "32.5",
        "-32",
        "²",
        -1,
        -32768,
        32.5,
        float("nan"),
        float("inf"),
        True,
        False,
        [],
        {},
        {"val": None},
        {"val": "x"},
        {"val": True},
        {"val": -8},
        {"val": {"val": 32}},
        {"val": 32, "format": "0:Off|32:On"},
        object(),
    ],
)
def test_anything_that_is_no_bit_mask_gives_no_flags(raw):
    for kind in ("hk", "ww", "pu", "sk"):
        assert flags(kind, raw) == []
        assert describe(kind, raw, "de") == []
        assert unknown_bits(kind, raw) == []


@pytest.mark.parametrize("raw", [32, "32", " 32 ", 32.0, {"val": 32}, {"val": "32", "factor": 1}])
def test_the_shapes_a_response_uses(raw):
    assert flags("hk", raw) == [state_bits.HEATING]


@pytest.mark.parametrize("kind", [None, "", "pe", "pe1", "wp1", "circ1", "system", 5, "hk1x"])
def test_other_components_give_no_flags(kind):
    assert kind_of(kind) is None
    assert flags(kind, 32) == []
    assert describe(kind, 32, "en") == []


def test_kind_of():
    assert kind_of("hk") == "hk"
    assert kind_of("HK12") == "hk"
    assert kind_of("sk3") == "sk"


class _StubHub:
    def __init__(self, data):
        self.data = data


def _sensor(api_data, component, key, language=None):
    definition = next(
        d
        for d in discover_all_entities(api_data)["sensors"]
        if d["component"] == component and d["key"] == key
    )
    sensor = PellematicSensor(
        hub_name="Pellematic",
        hub=_StubHub(api_data),
        device_info={},
        sensor_definition=definition,
    )
    if language:
        sensor.hass = SimpleNamespace(config=SimpleNamespace(language=language))
    return sensor


def test_state_sensor_of_a_heating_circuit_carries_the_flags():
    api_data = load_fixture("api_response_greenmode.json")
    sensor = _sensor(api_data, "hk1", "L_state", "de")
    assert sensor.state == 1056
    assert sensor.extra_state_attributes == {
        "flags": ["heating", "above_heating_limit"],
        "flags_text": ["Heizbetrieb aktiv", "Außentemp über Heizgrenze"],
    }


def test_state_sensor_follows_the_language_and_new_data():
    api_data = load_fixture("api_response_poolandeco.json")
    sensor = _sensor(api_data, "sk2", "L_state", "fr")
    assert sensor.extra_state_attributes["flags_text"] == [
        "Mode arrêt",
        "bascule prio : t marche actif",
    ]
    api_data["sk2"]["L_state"]["val"] = 32
    assert sensor.extra_state_attributes["flags"] == ["collector_difference_low"]
    # Before the entity is added there is no language yet: English.
    assert _sensor(api_data, "pu1", "L_state").extra_state_attributes == {
        "flags": ["demand_off"],
        "flags_text": ["Demand off"],
    }


def test_state_sensor_on_bare_value_firmware():
    api_data = load_fixture("api_response_base_srqu.json")
    sensor = _sensor(api_data, "ww1", "L_state", "en")
    assert sensor.extra_state_attributes["flags"] == ["outside_time_program", "demand_off"]


def test_other_sensors_carry_no_flags():
    # Boiler, heat pump, circulation and Smart PV have a state but no table
    # here; other keys of a heating circuit are no state.
    for fixture, component, key in (
        ("api_response_basic.json", "pe1", "L_state"),
        ("api_response_greenmode.json", "wp1", "L_state"),
        ("api_response_greenmode.json", "circ1", "L_state"),
        ("api_response_greenmode.json", "power", "L_state"),
        ("api_response_greenmode.json", "hk1", "L_flowtemp_act"),
        ("api_response_greenmode.json", "hk1", "L_statetext"),
    ):
        sensor = _sensor(load_fixture(fixture), component, key, "de")
        assert sensor.extra_state_attributes is None, (component, key)


def test_missing_component_gives_no_attributes():
    api_data = load_fixture("api_response_greenmode.json")
    sensor = _sensor(api_data, "hk1", "L_state", "de")
    del api_data["hk1"]
    assert sensor.extra_state_attributes is None
