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
    used = set(CODE_TOPICS.values()) | set(HEAT_PUMP_CODE_TOPICS.values())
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
        (3003, fault_codes.CONTROLLER_INPUT),
        (4006, fault_codes.BUS),
    ],
)
def test_boiler_numbers(code, expected):
    assert topic(code) == expected
    assert topic(code, heat_pump=True) == expected


@pytest.mark.parametrize("code", [None, 0, 999, 5074, 6000, 5049, True, "5054", 5054.0])
def test_unknown_numbers_get_no_text(code):
    assert explain(code, "en") is None
    assert explain(code, "en", heat_pump=True) is None


def test_heat_pump_numbers_need_a_heat_pump():
    assert explain(1037, "en") is None
    assert "Too little water" in explain(1037, "en", heat_pump=True)
    assert explain(1709, "de") is None
    assert explain(1709, "de", heat_pump=True).startswith("Störung in der Wärmepumpe")


@pytest.mark.parametrize("text", ["HK1 Vorlauf FB", "Boiler sensor BS", "Sonde chaudière OUV"])
def test_colliding_numbers_are_told_apart_by_the_text(text):
    """1001-1020 are a sensor at the controller or a heat pump message."""
    assert topic(1004, text) == fault_codes.SENSOR
    assert topic(1004, text, heat_pump=True) == fault_codes.SENSOR


def test_colliding_number_without_the_sensor_abbreviation():
    assert topic(1016, "Max. Vorlauftemperatur") is None
    assert topic(1016, "Max. Vorlauftemperatur", heat_pump=True) == fault_codes.HP_FLOW_TOO_HOT
    # "FB" inside a word is no abbreviation.
    assert topic(1016, "SFBX", heat_pump=True) == fault_codes.HP_FLOW_TOO_HOT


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
