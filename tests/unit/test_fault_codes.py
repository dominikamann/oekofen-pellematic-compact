"""Explanations for boiler messages by their number (`fault_codes`)."""

from __future__ import annotations

import glob
import os

import pytest

from custom_components.oekofen_pellematic_compact import fault_codes
from custom_components.oekofen_pellematic_compact.diagnosis import (
    Diagnosis,
    message_notification,
    parse_message,
)
from custom_components.oekofen_pellematic_compact.fault_codes import (
    ADVICE,
    CODE_TOPICS,
    HEAT_PUMP_CODE_TOPICS,
    explain,
    topic,
)
from tests.conftest import load_fixture

FIXTURES = os.path.join(os.path.dirname(__file__), "..", "fixtures")


def test_every_topic_has_a_text_in_every_language():
    used = set(CODE_TOPICS.values()) | set(HEAT_PUMP_CODE_TOPICS.values()) | {fault_codes.SENSOR}
    for language, texts in ADVICE.items():
        assert set(texts) == used, language
        assert all(text.strip() and text.endswith((".", "?")) for text in texts.values()), language


@pytest.mark.parametrize(
    "code,expected",
    [
        (5054, fault_codes.PELLETS_LOW),
        (5034, fault_codes.IGNITION),
        (5035, fault_codes.IGNITION),
        (5037, fault_codes.FLAME),
        (5042, fault_codes.NEGATIVE_PRESSURE),
        (5043, fault_codes.SUCTION),
        (5053, fault_codes.ASH),
        (5026, fault_codes.ROOM_DISCHARGE),  # the one motor with a text of its own
        (5025, fault_codes.MOTOR),
        (5027, fault_codes.MOTOR),
        (5073, fault_codes.NO_FLUSHING),
        (2003, fault_codes.SENSOR),
        (2020, fault_codes.SENSOR),
        (3003, fault_codes.CONTROLLER_INPUT),
        (3020, fault_codes.CONTROLLER_INPUT),
        (4006, fault_codes.BUS),
        (4025, fault_codes.RADIO),
        # One by one where a mix-up would mislead.
        (5019, fault_codes.MOTOR),  # igniter
        (5022, fault_codes.MOTOR),  # solenoid valve
        (5031, fault_codes.BALL_VALVE),
        (5045, fault_codes.NO_PELLETS_AT_BURNER),
        (5032, fault_codes.EMERGENCY_STOP),
        (5033, fault_codes.SAFETY_LIMITER),
        (5036, fault_codes.FLAME),
        (5041, fault_codes.NEGATIVE_PRESSURE),
        (5044, fault_codes.ASH),
        (5050, fault_codes.ASH),
        (5069, fault_codes.OUTPUT),
        (5070, fault_codes.WATER_PRESSURE),
        (5071, fault_codes.ASH_CHANNEL_HOT),
        (5072, fault_codes.CLEANING_JAMMED),
    ],
)
def test_boiler_numbers(code, expected):
    assert topic(code) == expected
    assert topic(code, heat_pump=True) == expected


@pytest.mark.parametrize(
    "code", [None, 0, 999, 5074, 6000, 5049, True, "5054", 5054.0, 4024, 5048]  # the last two: too little known
)
def test_unknown_numbers_get_no_text(code):
    assert explain(code, "en") is None
    assert explain(code, "en", heat_pump=True) is None


def test_heat_pump_numbers_need_a_heat_pump():
    assert explain(1037, "en") is None
    assert "Too little water" in explain(1037, "en", heat_pump=True)
    assert explain(1709, "de") is None
    assert explain(1709, "de", heat_pump=True).startswith("Störung in der Wärmepumpe")


@pytest.mark.parametrize(
    "code,expected",
    [
        (1043, fault_codes.HP_LOW_PRESSURE),
        (1044, fault_codes.HP_HIGH_PRESSURE),
        (1023, fault_codes.HP_RETURN_COLD),
        (1028, fault_codes.HP_BLOCKED),
        (1031, fault_codes.HP_DEFROST),
        (1047, fault_codes.HP_NO_HEAT),
        (1052, fault_codes.HP_HEAT_METER),
    ],
)
def test_heat_pump_numbers(code, expected):
    assert topic(code, heat_pump=True) == expected
    assert topic(code) is None


def test_boiler_numbers_never_take_a_heat_pump_text():
    assert not set(CODE_TOPICS) & set(HEAT_PUMP_CODE_TOPICS)
    assert all(not 1001 <= code <= 1020 for code in HEAT_PUMP_CODE_TOPICS)
    assert topic(5026, heat_pump=True) == fault_codes.ROOM_DISCHARGE


@pytest.mark.parametrize("text", ["HK1 Vorlauf FB", "Boiler sensor BS", "Sonde chaudière OUV"])
def test_a_sensor_message_in_the_shared_block_is_explained(text):
    """1001-1020 are a sensor at the controller or a heat pump message."""
    assert topic(1004, text) == fault_codes.SENSOR
    assert topic(1004, text, heat_pump=True) == fault_codes.SENSOR


@pytest.mark.parametrize(
    "text",
    ["Max. Vorlauftemperatur", "Buitenvoeler onderbr.", "HK1 Vorlauf Fb", "SFBX", "", "Sonda esterna"],
)
@pytest.mark.parametrize("code", [1001, 1003, 1016, 1020])
def test_the_shared_block_stays_unexplained_where_the_text_does_not_settle_it(code, text):
    """Another language of the Touch, or a heat pump message: better no text than a wrong one."""
    assert topic(code, text) is None
    assert topic(code, text, heat_pump=True) is None


def test_unknown_language_falls_back_to_english():
    assert explain(5054, "it") == explain(5054, "en")


def test_every_message_in_the_fixtures_that_has_a_number_is_explained():
    """Real responses: a message with a number the list knows gets a text."""
    seen = 0
    for path in sorted(glob.glob(os.path.join(FIXTURES, "api_response_*.json"))):
        try:
            data = load_fixture(os.path.basename(path))
        except Exception:  # fixtures that are broken on purpose
            continue
        errors = data.get("error") if isinstance(data, dict) else None
        if not isinstance(errors, dict):
            continue
        heat_pump = any(k.startswith("wp") and k[2:].isdigit() for k in data)
        for raw in errors.values():
            message = parse_message(raw)
            if not message or message["code"] is None:
                continue
            if 6400 <= message["code"] <= 6499:
                continue  # Stirling engine: not in Ökofen's list, left unexplained on purpose
            seen += 1
            assert explain(message["code"], "en", message["text"], heat_pump), raw
    assert seen >= 1


def _with_message(language: str, raw: str, **extra) -> Diagnosis:
    diagnosis = Diagnosis({}, language)
    diagnosis.update({"error": {"error_1": raw}, **extra}, 0.0, "2026-12-06T12:00:00")
    return diagnosis


def test_finding_carries_the_advice():
    diagnosis = _with_message("en", "05-12-2026 18:21:32|PE 1 Zuendung [5035]")
    (finding,) = diagnosis.findings()

    assert finding["message_code"] == 5035
    assert finding["advice"].startswith("The pellets did not catch fire in three attempts.")
    assert finding["message"] == f"Boiler message: PE 1 Zuendung - {finding['advice']}"


def test_finding_without_a_known_number_stays_as_it_was():
    diagnosis = _with_message("en", "05-12-2026 18:21:32|Something new [9999]")
    (finding,) = diagnosis.findings()

    assert finding["advice"] is None
    assert finding["message"] == "Boiler message: Something new"


def test_the_finding_passes_the_text_on_for_the_shared_block():
    sensor = _with_message("de", "05-12-2026 18:21:32|HK1 Vorlauf FB [1001]", wp1={"L_state": 0})
    other = _with_message("de", "05-12-2026 18:21:32|Frostschutz [1001]", wp1={"L_state": 0})

    assert sensor.findings()[0]["advice"].startswith("Ein Temperaturfühler meldet")
    assert other.findings()[0]["advice"] is None


def test_a_boiler_in_a_warning_state_without_a_number_gets_no_advice():
    """`!Asche!` as a state is a boiler message too, but it has no number to look up."""
    diagnosis = Diagnosis({}, "en")
    diagnosis.update({"pe1": {"L_state": {"val": 8, "format": "0:a|1:b"}, "L_statetext": "Asche"}}, 0.0, "t")
    (finding,) = [f for f in diagnosis.findings() if f["code"] == "boiler_message"]

    assert finding["component"] == "pe1" and "advice" not in finding
    assert finding["message"] == "Boiler message: Asche"


def test_heat_pump_number_is_explained_once_a_heat_pump_is_there():
    raw = "05-12-2026 18:21:32|WP Durchfluss [1037]"

    assert _with_message("de", raw).findings()[0]["advice"] is None
    with_pump = _with_message("de", raw, wp1={"L_state": 0})
    assert with_pump.findings()[0]["advice"].startswith("Durch die Wärmepumpe fließt zu wenig Wasser")


def test_the_log_keeps_the_message_as_the_boiler_sent_it():
    """The advice is added when shown, so a change of language or table applies to old entries."""
    diagnosis = _with_message("de", "05-12-2026 18:21:32|PE 1 Pellets Warnung [5054]")

    assert "advice" not in diagnosis.messages.history[0]
    assert "advice" not in diagnosis.as_dict()["messages"]["history"][0]
    assert diagnosis.advice(5054).startswith("Das Pelletlager")


def test_notification_shows_the_advice_below_the_message():
    entry = {"source": "boiler", "code": 5054, "text": "PE 1 Pellets Warnung"}

    assert message_notification(entry, "Pellematic", "en", "abc")[2] == "PE 1 Pellets Warnung"
    with_advice = dict(entry, advice=explain(5054, "en"))
    assert message_notification(with_advice, "Pellematic", "en", "abc")[2] == (
        "PE 1 Pellets Warnung\n\nThe pellet store fell below the level you set as a warning. "
        "Time to order pellets."
    )
