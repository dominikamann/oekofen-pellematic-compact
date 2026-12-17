"""Tests for the diagnosis checks (pure Python, no Home Assistant)."""

import pytest

from custom_components.oekofen_pellematic_compact.diagnosis import (
    BASELINE_LEARN_SECONDS,
    DAY,
    STATUS_CLEANING_DUE,
    STATUS_CLEANING_SOON,
    STATUS_FAULT,
    STATUS_INEFFICIENT,
    STATUS_LEARNING,
    STATUS_MAINTENANCE_DUE,
    STATUS_NOTICE,
    STATUS_OK,
    STATUS_WARNING,
    AmbientHealth,
    CircuitHealth,
    Diagnosis,
    notification_for,
    HeaterHealth,
    HeatPumpHealth,
    MessageLog,
    baseline_from_history,
    decode_state,
    is_problem,
    overall_status,
    parse_message,
)
from tests.conftest import load_fixture

STEP = 30  # seconds between polls

START = {"val": 2, "factor": 1}
IGNITION = {"val": 4, "factor": 1}
SOFTSTART = {"val": 8, "factor": 1}
FULL_BURN = {"val": 16, "factor": 1}
SUCTION = {"val": 128, "factor": 1}
OFF = {"val": 2147483648, "factor": 1}
FAULT_STATE = {"val": 2048, "factor": 1}


def _pe(state, fan=41, modulation=100, starts=None, runtime=None):
    pe = {
        "L_state": state,
        "L_fluegas": {"val": fan, "unit": "%", "factor": 1},
        "L_modulation": {"val": modulation, "unit": "%", "factor": 1},
    }
    if starts is not None:
        pe["L_starts"] = {"val": starts, "factor": 1}
        pe["L_runtime"] = {"val": runtime, "unit": "h", "factor": 1}
    return pe


def _burn(heater, seconds, fan, start=0.0, modulation=100):
    """Feed `seconds` of full-load polls; return the next timestamp."""
    t = start
    while t < start + seconds:
        heater.update(_pe(FULL_BURN, fan, modulation), t)
        t += STEP
    return t


def _codes(findings):
    return [f["code"] for f in findings]


# -- decoding -------------------------------------------------------------


@pytest.mark.parametrize(
    "raw, expected",
    [
        ({"val": 16, "factor": 1}, {4}),  # bit mask firmware: Leistungsbrand
        ({"val": 4, "factor": 1}, {2}),  # bit mask: Zündung
        ({"val": 268435472, "factor": 1}, {4, 28}),  # Leistungsbrand + flag
        ({"val": 2048, "factor": 1}, {11}),  # Störung
        ({"val": 4, "format": "0:Dauerlauf|1:Start|2:Zuendung|3:Softstart|4:Leistungsbrand"}, {4}),
        (5, {5}),  # bare value, old firmware: index
        (99, {99}),
        ("2415919104", {28, 31}),  # bare value beyond the index range
        (None, set()),
    ],
)
def test_decode_state(raw, expected):
    assert decode_state(raw) == expected


def test_decode_state_matches_statetext_in_fixtures():
    """Every fixture whose state text says Leistungsbrand decodes to index 4."""
    for name in (
        "api_response_base_da.json",
        "api_response_basic.json",
        "api_response_be72.json",
        "api_response_fren.json",
        "api_response_will.json",
        "api_v352_r49.json",
        "api_response_with_sk_dash.json",
    ):
        pe = load_fixture(name)["pe1"]
        assert "Leistungsbrand" in pe["L_statetext"], name
        assert 4 in decode_state(pe["L_state"]), name


def test_parse_message_from_fixture():
    raw = load_fixture("api_response_base_da.json")["error"]["error_1"]
    assert parse_message(raw) == {
        "time": "2026-01-29T18:21:32",
        "text": "PE 1 Aschebox in Kürze voll Bitte in den nächsten Tagen entleeren",
        "code": 5050,
    }


def test_parse_message_without_code_or_time():
    assert parse_message("") is None
    assert parse_message(None) is None
    assert parse_message("Something odd") == {"time": None, "text": "Something odd", "code": None}


# -- flue-gas fan ---------------------------------------------------------


def test_baseline_is_learned_from_full_load_only():
    heater = HeaterHealth()
    t = _burn(heater, BASELINE_LEARN_SECONDS / 2, fan=41)
    for _ in range(500):  # part load and other states must not count
        heater.update(_pe(FULL_BURN, fan=90, modulation=50), t)
        heater.update(_pe(OFF, fan=90), t + 1)
        t += STEP
    assert heater.baseline is None
    assert heater.learning
    _burn(heater, BASELINE_LEARN_SECONDS / 2 + 10 * STEP, fan=41, start=t)
    assert heater.baseline == pytest.approx(41)
    assert heater.flue_gas_index == pytest.approx(100, abs=0.5)
    assert heater.findings() == []


def test_fouling_raises_cleaning_findings_and_recovers():
    heater = HeaterHealth()
    t = _burn(heater, BASELINE_LEARN_SECONDS + STEP, fan=41)
    for fan in (44, 46, 48):  # fan speed creeps up over weeks of full load
        t = _burn(heater, 12 * 3600, fan, start=t)
    assert _codes(heater.findings()) == ["cleaning_soon"]
    for fan in (55, 60):
        t = _burn(heater, 12 * 3600, fan, start=t)
    assert _codes(heater.findings()) == ["cleaning_due"]
    assert heater.baseline == pytest.approx(41, abs=1.5)  # fouling is not learned
    _burn(heater, 30 * 3600, fan=41, start=t)
    assert heater.findings() == []


def test_maintenance_button_clears_cleaning_warning_at_once():
    heater = HeaterHealth()
    t = _burn(heater, BASELINE_LEARN_SECONDS + STEP, fan=41)
    t = _burn(heater, 48 * 3600, fan=65, start=t)
    assert _codes(heater.findings()) == ["cleaning_due"]
    heater.maintenance_done(t)
    _burn(heater, 10 * STEP, fan=41, start=t)
    assert heater.findings() == []
    assert heater.baseline == pytest.approx(41, abs=1.5)


def _history(fans, modulation=100, start=0.0):
    """Hourly (start, mean) rows for fan and modulation."""
    times = [start + i * 3600 for i in range(len(fans))]
    return list(zip(times, fans)), [(t, modulation) for t in times]


def test_history_baseline_stays_clean_while_fouling():
    # Half a year clean at ~41 %, then weeks of fouling up to 65 %.
    fans = [41 + (i % 5) * 0.3 for i in range(200)] + [45 + i * 0.25 for i in range(80)]
    fan_rows, modulation_rows = _history(fans)
    baseline, recent, hours = baseline_from_history(fan_rows, modulation_rows, fan_rows[-1][0])
    assert hours == 280
    assert baseline == pytest.approx(41.3, abs=0.5)
    assert recent == pytest.approx(64.5, abs=0.5)


def test_history_counts_full_load_hours_only():
    fan_rows, _ = _history([90] * 30 + [41] * 10)
    modulation_rows = [(t, 50 if i < 30 else 100) for i, (t, _) in enumerate(fan_rows)]
    assert baseline_from_history(fan_rows, modulation_rows, fan_rows[-1][0]) is None
    fan_rows, modulation_rows = _history([41] * 25)
    assert baseline_from_history(fan_rows, modulation_rows, fan_rows[-1][0])[0] == pytest.approx(41)


def test_history_recent_only_when_fresh():
    fan_rows, modulation_rows = _history([41] * 25)
    result = baseline_from_history(fan_rows, modulation_rows, fan_rows[-1][0] + 30 * DAY)
    assert result[1] is None


def test_seed_from_history_warns_at_once_on_a_fouled_boiler():
    heater = HeaterHealth()
    t = _burn(heater, 3600, fan=60)  # installed on a fouled boiler: still learning
    assert heater.learning
    assert heater.seed_from_history(41.0, None)
    assert heater.baseline_source == "history" and not heater.learning
    _burn(heater, 3600, fan=60, start=t)
    assert _codes(heater.findings()) == ["cleaning_due"]


def test_seed_from_history_replaces_a_baseline_learned_while_fouling():
    heater = HeaterHealth()
    _burn(heater, BASELINE_LEARN_SECONDS + STEP, fan=50)
    assert heater.baseline == pytest.approx(50)
    assert not heater.seed_from_history(48.5, None)  # within 5 %: keep the learned one
    assert heater.seed_from_history(41.0, None)
    assert heater.baseline == 41.0 and heater.history_checked
    restored = HeaterHealth(heater.as_dict())
    assert restored.baseline_source == "history" and restored.history_checked


def test_baseline_follows_a_cleaner_boiler_faster():
    heater = HeaterHealth()
    t = _burn(heater, BASELINE_LEARN_SECONDS + STEP, fan=50)  # learned while fouled
    _burn(heater, 50 * 3600, fan=41, start=t)  # cleaned, without pressing the button
    assert heater.baseline < 45


# -- ignition -------------------------------------------------------------


def test_ignition_time_and_gaps():
    heater = HeaterHealth()
    heater.update(_pe(OFF), 0)
    heater.update(_pe(IGNITION), 30)
    heater.update(_pe(SOFTSTART), 630)
    assert heater.ignition_last == 10.0
    assert heater.ignition_count == 1
    heater.update(_pe(IGNITION), 1000)  # hours of polling gap: not an ignition time
    heater.update(_pe(FULL_BURN), 1000 + 5 * 3600)
    assert heater.ignition_count == 1


def test_failed_ignitions_warn():
    heater = HeaterHealth()
    t = 0
    for _ in range(3):
        heater.update(_pe(START), t)
        heater.update(_pe(IGNITION), t + 30)
        heater.update(_pe(START), t + 630)  # ignition gave up, no softstart
        t += 3600
    assert heater.failed_ignitions() == 3
    assert heater.ignition_count == 0
    finding = heater.findings()[0]
    assert finding["code"] == "ignition_failures" and finding["status"] == STATUS_WARNING
    # A week later they have aged out.
    heater.update(_pe(OFF), t + 8 * DAY)
    assert heater.findings() == []


def test_suction_during_ignition_is_not_a_failure():
    # Seen on a Pellematic: the hopper refill pauses the ignition, the flame
    # catches during the suction and the boiler goes straight to softstart.
    heater = HeaterHealth()
    heater.update(_pe(OFF), 0)
    heater.update(_pe(IGNITION), 30)
    heater.update(_pe(SUCTION), 240)
    heater.update(_pe(SUCTION), 270)
    heater.update(_pe(SOFTSTART), 360)
    heater.update(_pe(FULL_BURN), 420)
    assert heater.failed_ignitions() == 0
    assert heater.ignition_count == 0  # the time would include the suction


def test_suction_then_new_ignition_is_judged_on_the_new_one():
    heater = HeaterHealth()
    heater.update(_pe(OFF), 0)
    heater.update(_pe(IGNITION), 30)
    heater.update(_pe(SUCTION), 240)
    heater.update(_pe(START), 600)
    heater.update(_pe(IGNITION), 630)
    heater.update(_pe(SOFTSTART), 870)
    assert heater.failed_ignitions() == 0
    assert heater.ignition_last == 4.0
    assert heater.ignition_count == 1


def test_suction_then_giving_up_is_a_failure():
    heater = HeaterHealth()
    heater.update(_pe(OFF), 0)
    heater.update(_pe(IGNITION), 30)
    heater.update(_pe(SUCTION), 240)
    heater.update(_pe(OFF), 420)
    assert heater.failed_ignitions() == 1


def test_suction_then_new_ignition_that_fails_counts_once():
    heater = HeaterHealth()
    heater.update(_pe(IGNITION), 0)
    heater.update(_pe(SUCTION), 210)
    heater.update(_pe(START), 400)
    heater.update(_pe(IGNITION), 430)
    heater.update(_pe(START), 1030)  # second ignition gave up
    assert heater.failed_ignitions() == 1


def test_polling_gap_after_suction_gives_no_verdict():
    heater = HeaterHealth()
    heater.update(_pe(IGNITION), 0)
    heater.update(_pe(SUCTION), 210)
    heater.update(_pe(OFF), 210 + 2 * 3600)
    assert heater.failed_ignitions() == 0


def test_slow_ignition_against_reference():
    heater = HeaterHealth()
    t = 0

    def ignite(minutes):
        nonlocal t
        heater.update(_pe(OFF), t)
        heater.update(_pe(IGNITION), t + 30)
        heater.update(_pe(SOFTSTART), t + 30 + minutes * 60)
        t += 3600

    for _ in range(20):
        ignite(10)
    assert heater.ignition_reference == 10
    for _ in range(20):
        ignite(17)
    assert "ignition_slow" in _codes(heater.findings())
    heater.maintenance_done(t)
    assert heater.ignition_reference is None


# -- cycling --------------------------------------------------------------


def _feed_counters(heater, days, starts_per_day, minutes_per_start):
    starts, runtime_h = 4000, 8000.0
    for hour in range(int(days * 24) + 1):
        heater.update(_pe(OFF, starts=starts, runtime=round(runtime_h)), hour * 3600)
        starts += starts_per_day / 24
        runtime_h += starts_per_day / 24 * minutes_per_start / 60
    return heater


def test_healthy_cycling_has_no_finding():
    heater = _feed_counters(HeaterHealth(), 7, starts_per_day=5, minutes_per_start=100)
    assert heater.starts_per_day == pytest.approx(5, abs=0.3)
    assert heater.runtime_per_start == pytest.approx(100, abs=10)
    assert "short_cycling" not in _codes(heater.findings())


@pytest.mark.parametrize(
    "starts, minutes, status",
    [(12, 70, STATUS_NOTICE), (6, 45, STATUS_NOTICE), (20, 25, STATUS_INEFFICIENT), (17, 70, STATUS_INEFFICIENT)],
)
def test_short_cycling(starts, minutes, status):
    heater = _feed_counters(HeaterHealth(), 7, starts_per_day=starts, minutes_per_start=minutes)
    finding = next(f for f in heater.findings() if f["code"] == "short_cycling")
    assert finding["status"] == status


def test_cycling_needs_two_days():
    heater = _feed_counters(HeaterHealth(), 1, starts_per_day=30, minutes_per_start=10)
    assert heater.starts_per_day is None
    assert heater.findings() == []


# -- maintenance ----------------------------------------------------------


def test_maintenance_due_after_full_load_hours():
    heater = HeaterHealth()
    heater.update(_pe(FULL_BURN, modulation=50), 0)
    heater.full_load_seconds = 1799 * 3600
    _burn(heater, 3600, fan=41, start=STEP)
    assert heater.full_load_hours >= 1800
    assert _codes(heater.findings()) == ["maintenance_due"]
    heater.maintenance_done(10 * 3600)
    assert heater.full_load_hours == 0
    assert heater.findings() == []


def test_maintenance_due_after_a_year():
    heater = HeaterHealth()
    heater.update(_pe(OFF), 0)
    heater.update(_pe(OFF), 366 * DAY)
    assert _codes(heater.findings()) == ["maintenance_due"]


def test_full_load_hours_weight_modulation():
    heater = HeaterHealth()
    _burn(heater, 3600 + STEP, fan=41, modulation=50)
    assert heater.full_load_hours == pytest.approx(0.5, abs=0.02)


# -- heating circuit, outside sensor, heat pump -----------------------------


def _hk(actual, target, pump=1):
    return {
        "L_flowtemp_act": {"val": actual * 10, "factor": 0.1},
        "L_flowtemp_set": {"val": target * 10, "factor": 0.1},
        "L_pump": {"val": pump, "factor": 1},
    }


def test_flow_temperature_low_only_after_hours():
    circuit = CircuitHealth()
    circuit.update(_hk(30, 45), 0)
    circuit.update(_hk(30, 45), 3 * 3600)
    assert circuit.findings() == []
    circuit.update(_hk(30, 45), 4 * 3600)
    assert circuit.findings()[0]["value"] == 15
    circuit.update(_hk(30, 45, pump=0), 5 * 3600)  # pump off: no demand, no finding
    assert circuit.findings() == []


@pytest.mark.parametrize("pump", [1, "1", "true", True, {"val": "true"}, {"val": True}, {"val": "1"}])
def test_flow_temperature_low_understands_every_pump_shape(pump):
    """Some firmware reports the pump as "true" instead of 1."""
    circuit = CircuitHealth()
    for now in (0, 4 * 3600):
        circuit.update(dict(_hk(30, 45), L_pump=pump), now)
    assert circuit.findings()[0]["value"] == 15


@pytest.mark.parametrize("pump", [0, "0", "false", False, {"val": "false"}, {"val": 0}, None])
def test_flow_temperature_low_needs_a_running_pump(pump):
    circuit = CircuitHealth()
    hk = dict(_hk(30, 45), L_pump=pump)
    if pump is None:
        del hk["L_pump"]  # without a pump state there is no telling whether heat is being drawn
    for now in (0, 4 * 3600):
        circuit.update(hk, now)
    assert circuit.findings() == []


def test_flow_temperature_low_needs_scalable_values():
    """Old firmware sends tenths of a degree without a factor: 0.6 K must not read as 6 K."""
    circuit = CircuitHealth()
    for now in (0, 4 * 3600):
        circuit.update({"L_flowtemp_act": 262, "L_flowtemp_set": "268", "L_pump": "true"}, now)
    assert circuit.findings() == []


def _below_for_hours(actual, target, source, hours=5, step=300, start=0, circuit=None):
    """Flow below its set point from `start` on; `source` in °C, or a function of the time."""
    circuit = circuit or CircuitHealth()
    for now in range(start, start + hours * 3600 + 1, step):
        value = source(now) if callable(source) else source
        circuit.update(_hk(actual, target), now, None if value is None else ("pe1", value))
    return circuit


def _cause(circuit):
    finding = circuit.findings()[0]
    return finding["cause"], finding["source"]


def test_flow_low_with_a_hot_source_is_lost_on_the_way():
    """Discussion #207: set 53, flow 44, boiler 58 - the flow sensor read too low."""
    finding = _below_for_hours(44, 53, 58).findings()[0]
    assert finding["code"] == "flow_temperature_low"
    assert finding["value"] == 9
    assert finding["cause"] == "heat_not_arriving"
    assert finding["source"] == 58
    assert finding["source_component"] == "pe1"


def test_flow_low_with_a_cool_source_is_the_source():
    """Same installation with the curve too steep: set 56, flow 45, boiler hardly above the flow."""
    assert _cause(_below_for_hours(45, 56, 47)) == ("source_too_cold", 47)


@pytest.mark.parametrize(
    "source, cause",
    [
        (50, "heat_not_arriving"),  # just delivers the set point
        (49.5, None),  # cannot deliver it, but loses most on the way: both
        (47, None),
        (44.5, None),  # a bit below the middle between flow (40) and set point (50)
        (43.5, "source_too_cold"),
        (39.5, "source_too_cold"),  # a sensor may read a little below the flow
        (38, None),  # clearly cooler than the flow: this is not what feeds the circuit
        (3276.7, None),  # "not available" marker of the controller
        (-5, None),
    ],
)
def test_flow_low_cause_boundaries(source, cause):
    assert _cause(_below_for_hours(40, 50, source))[0] == cause


def test_flow_low_cause_is_left_open_without_a_source():
    finding = _below_for_hours(40, 50, None).findings()[0]
    assert (finding["cause"], finding["source"], finding["source_component"]) == (None, None, None)


@pytest.mark.parametrize(
    "readable_hours, cause", [(3, "heat_not_arriving"), (2, "heat_not_arriving"), (1.5, None), (1, None)]
)
def test_flow_low_cause_needs_the_source_for_half_of_the_time(readable_hours, cause):
    """Of five hours, the last ones counting most: the last two make 55 %, the last one and a half 44 %."""

    def source(now):
        return 60 if now > (5 - readable_hours) * 3600 else None

    assert _cause(_below_for_hours(40, 50, source))[0] == cause


def test_flow_low_cause_is_the_mean_over_the_time_below():
    """A boiler that cycles is cool in between; what counts is the average."""

    def cycling(now):
        return 70 if (now // 1800) % 2 else 44

    cause, source = _cause(_below_for_hours(40, 50, cycling))
    assert cause == "heat_not_arriving" and 55 <= source <= 59


def test_flow_low_cause_follows_the_last_hours():
    """Hot for five hours, then cold for ten: no blend of the two, the cold source counts."""
    circuit = _below_for_hours(44, 53, lambda now: 58 if now <= 5 * 3600 else 45.5, hours=15)
    assert _cause(circuit) == ("source_too_cold", 46)


def test_flow_low_cause_weights_by_time():
    """An hour of readings every minute must not outweigh four hours of readings every five."""
    circuit = _below_for_hours(40, 50, 60, hours=1, step=60)
    _below_for_hours(40, 50, 42, hours=4, start=3900, circuit=circuit)
    cause, source = _cause(circuit)
    assert cause == "source_too_cold" and source <= 44


def test_flow_low_cause_caps_the_weight_of_a_reading_after_a_gap():
    """One reading after three hours without any counts like five minutes, not like three hours."""
    circuit = _below_for_hours(40, 50, 42, hours=2)
    circuit.update(_hk(40, 50), 5 * 3600, ("pe1", 60))
    cause, source = _cause(circuit)
    assert cause == "source_too_cold" and source <= 45


def test_flow_low_cause_ignores_the_reading_that_starts_the_time_below():
    """What the source did before the flow fell below is not part of it."""
    circuit = CircuitHealth()
    circuit.update(_hk(50, 50), 0, ("pe1", 90))
    circuit.update(_hk(40, 50), 300, ("pe1", 90))  # starts it: the five minutes before were fine
    circuit.update(_hk(40, 50), 600, ("pe1", 42))
    circuit.update(_hk(40, 50), 300 + 4 * 3600, ("pe1", 42))
    assert _cause(circuit) == ("source_too_cold", 42)


def test_flow_low_cause_fades_by_the_clock_also_with_rare_readings():
    """One reading an hour: a day of a hot source is forgotten ten hours after it turned cold."""
    circuit = _below_for_hours(44, 53, lambda now: 58 if now <= 24 * 3600 else 46, hours=34, step=3600)
    cause, source = _cause(circuit)
    assert cause == "source_too_cold" and source <= 47


def test_flow_low_cause_starts_over_with_every_time_below():
    circuit = _below_for_hours(40, 50, 60)
    circuit.update(_hk(50, 50), 5 * 3600 + 300, ("pe1", 60))  # reached: over
    _below_for_hours(40, 50, 42, start=6 * 3600, circuit=circuit)
    assert _cause(circuit) == ("source_too_cold", 42)


def test_flow_low_cause_survives_polling_gaps_and_a_clock_set_back():
    """Two readings four hours apart are enough for the finding and for its cause."""
    circuit = CircuitHealth()
    circuit.update(_hk(30, 45), 0, ("pe1", 60))
    circuit.update(_hk(30, 45), 4 * 3600, ("pe1", 60))
    assert _cause(circuit) == ("heat_not_arriving", 60)
    circuit.update(_hk(30, 45), 4 * 3600 - 600, ("pe1", 20))  # weighs nothing
    circuit.update(_hk(30, 45), 4 * 3600, ("pe1", 60))
    assert _cause(circuit) == ("heat_not_arriving", 60)


def _temperature(value):
    return {"val": value * 10, "factor": 0.1}


def _diagnosis_below(components, language="en", actual=44, target=53):
    diagnosis = Diagnosis(language=language)
    changes = []
    for now in range(0, 5 * 3600 + 1, 300):
        changes += diagnosis.update({"hk1": _hk(actual, target), **components}, now, "2026-12-06T00:00:00")[1]
    return diagnosis, changes


@pytest.mark.parametrize(
    "components, cause, source, component",
    [
        ({"pe1": {"L_temp_act": _temperature(58)}}, "heat_not_arriving", 58, "pe1"),
        ({"wp1": {"L_temp_flow_is": _temperature(45)}}, "source_too_cold", 45, "wp1"),
        # With a buffer the circuit draws from the buffer, not from the boiler charging it.
        ({"pe1": {"L_temp_act": _temperature(75)}, "pu1": {"L_tpo_act": _temperature(46)}}, "source_too_cold", 46, "pu1"),
        # ... also where the buffer cannot be read: the boiler does not stand in for it.
        ({"pe1": {"L_temp_act": _temperature(75)}, "pu1": {"L_tpo_act": 460}}, None, None, None),
        # Two sources and no telling which one feeds the circuit: no cause.
        ({"pu1": {"L_tpo_act": _temperature(70)}, "pu2": {"L_tpo_act": _temperature(40)}}, None, None, None),
        ({"pe1": {"L_temp_act": _temperature(70)}, "wp1": {"L_temp_flow_is": _temperature(30)}}, None, None, None),
        # A second buffer that cannot be read is still a second buffer.
        ({"pu1": {"L_tpo_act": _temperature(70)}, "pu2": {"L_tpo_act": 400}}, None, None, None),
        # A heat pump can feed the circuit past the buffer.
        ({"pu1": {"L_tpo_act": _temperature(46)}, "wp1": {"L_temp_flow_is": _temperature(50)}}, None, None, None),
        ({"pu1": {"L_tpo_act": _temperature(46)}, "wp1": "no component"}, "source_too_cold", 46, "pu1"),
        ({"pe1": {"L_temp_act": 580}}, None, None, None),  # bare value: scale unknown
        ({}, None, None, None),
    ],
)
def test_flow_low_cause_in_the_diagnosis(components, cause, source, component):
    diagnosis, _ = _diagnosis_below(components)
    finding = next(f for f in diagnosis.findings() if f["code"] == "flow_temperature_low")
    assert (finding["cause"], finding["source"], finding["source_component"]) == (cause, source, component)
    assert finding["component"] == "hk1"


@pytest.mark.parametrize(
    "language, sensor, curve, sources",
    [
        ("en", "flow sensor", "heating curve", ["the boiler has 58", "the buffer only has 46", "the heat pump only has 46"]),
        ("de", "Vorlauffühler", "Heizkurve", ["der Kessel 58", "der Puffer hat nur 46", "die Wärmepumpe hat nur 46"]),
        ("fr", "sonde de départ", "courbe de chauffe", ["la chaudière est à 58", "le ballon tampon n'atteint que 46", "la pompe à chaleur n'atteint que 46"]),
    ],
)
def test_flow_low_message_names_the_source_and_what_to_check(language, sensor, curve, sources):
    def message(components):
        return _diagnosis_below(components, language)[0].findings()[0]["message"]

    plain = message({})
    lost = message({"pe1": {"L_temp_act": _temperature(58)}})
    buffer = message({"pu1": {"L_tpo_act": _temperature(46)}})
    heat_pump = message({"wp1": {"L_temp_flow_is": _temperature(46)}})
    assert sensor in plain and sensor in lost and sensor not in buffer
    assert curve in buffer and curve in heat_pump
    for text, source in zip((lost, buffer, heat_pump), sources):
        assert f"{source} °C" in text
    everything = plain + lost + buffer + heat_pump
    assert "{" not in everything and "None" not in everything


def test_flow_low_event_carries_the_cause_and_keeps_its_code():
    """Automations filter on the code: it stays, the cause comes along."""
    _, changes = _diagnosis_below({"pe1": {"L_temp_act": _temperature(58)}})
    assert len(changes) == 1
    change = changes[0]
    assert (change["code"], change["component"], change["active"]) == ("flow_temperature_low", "hk1", True)
    assert (change["cause"], change["source"], change["source_component"]) == ("heat_not_arriving", 58, "pe1")
    assert "the boiler has 58 °C" in change["message"]
    notification = notification_for(change, "Pellematic", "en", "abc")
    assert notification[0].endswith("_hk1_flow_temperature_low") and "58 °C" in notification[2]


def test_outside_sensor_in_the_sun():
    ambient = AmbientHealth()
    for day in range(3):
        base = day * DAY + 7 * 3600
        ambient.update({"L_ambient": {"val": 50, "factor": 0.1}}, base)
        ambient.update({"L_ambient": {"val": 150, "factor": 0.1}}, base + 2400)  # +10 K in 40 min
    assert ambient.findings()[0]["value"] == 3
    # Normal weather: a sunny spring morning warms by a few kelvin per hour.
    calm = AmbientHealth()
    for minute in range(0, 600, 10):
        calm.update({"L_ambient": {"val": 50 + minute // 3, "factor": 0.1}}, minute * 60)
    assert calm.findings() == []


def _ambient(value):
    return {"L_ambient": {"val": round(value * 10), "factor": 0.1}}


def test_the_outside_range_of_the_last_48_hours():
    """For the split axis of the dashboard's 48 h chart (issue #244)."""
    ambient = AmbientHealth()
    assert (ambient.lowest_48h, ambient.highest_48h, ambient.range_48h) == (None, None, None)

    start = 100 * DAY
    for hour, value in enumerate([3.0] * 10 + [-4.5] + [1.0] * 30 + [6.3] + [2.0] * 10):
        ambient.update(_ambient(value), start + hour * 3600)
        ambient.update(_ambient(value + 0.5), start + hour * 3600 + 1800)
    # 52 hours: the first three are out of the window of 49 (the chart's 48 h reach into a 49th)
    assert (ambient.lowest_48h, ambient.highest_48h, ambient.range_48h) == (-4.5, 6.8, 11.3)
    assert len(ambient.hours) == 49

    later = 13 * 3600  # the -4.5 hour falls out, the 6.3 hour stays
    ambient.update(_ambient(2.0), start + 51 * 3600 + later)
    assert (ambient.lowest_48h, ambient.highest_48h) == (1.0, 6.8)


def test_the_outside_range_survives_a_restart_and_stored_garbage():
    ambient = AmbientHealth()
    for hour in range(5):
        ambient.update(_ambient(hour), DAY + hour * 3600)
    restored = AmbientHealth(ambient.as_dict())
    assert (restored.lowest_48h, restored.highest_48h) == (0.0, 4.0)  # before the first reading
    restored.update(_ambient(2), DAY + 5 * 3600)
    assert (restored.lowest_48h, restored.highest_48h) == (0.0, 4.0)

    for stored in ({"hours": "x"}, {"hours": [[1, None, 2], ["a", 1, 2], [1, 2], True]}, {"hours": [[1, True, 2]]}):
        assert AmbientHealth(stored).hours == []


def test_the_outside_range_leaves_out_sun_on_the_sensor():
    ambient = AmbientHealth()
    ambient.update(_ambient(8.0), DAY)
    ambient.update(_ambient(19.0), DAY + 1800)  # +11 K in half an hour
    ambient.update(_ambient(47.0), DAY + 2 * 3600)  # no weather here gives that
    ambient.update(_ambient(9.0), DAY + 3 * 3600)
    assert (ambient.lowest_48h, ambient.highest_48h) == (8.0, 9.0)
    assert ambient.sun_days == [1]


def test_bare_value_firmware_gets_no_outside_checks():
    """Its L_ambient is in tenths with nothing saying so: 50 -> 110 would read as a 6 K jump."""
    diagnosis = Diagnosis()
    for day in range(3):
        base = day * DAY + 7 * 3600
        diagnosis.update({"system": {"L_ambient": 50}}, base, "x")
        diagnosis.update({"system": {"L_ambient": 150}}, base + 2400, "x")
    assert not [f for f in diagnosis.findings() if f["component"] == "system"]
    assert diagnosis.ambient.range_48h is None

    diagnosis.update({"system": {"L_ambient": {"val": 50, "factor": 0.1}}}, 3 * DAY, "x")
    assert diagnosis.ambient.range_48h == 0.0


def test_the_outside_range_ignores_readings_that_are_no_temperature():
    ambient = AmbientHealth()
    ambient.update({"L_ambient": {"val": -32768, "factor": 0.1, "max": 32767}}, DAY)
    ambient.update({}, DAY + 60)
    assert ambient.range_48h is None


def test_the_outside_range_is_a_sensor_where_the_controller_reports_an_outside_temperature():
    from unittest.mock import MagicMock

    from custom_components.oekofen_pellematic_compact.diagnosis_entities import create_diagnosis_sensors

    monitor = MagicMock()
    monitor.diagnosis = Diagnosis()
    ambient = {"val": 30, "unit": "°C", "factor": 0.1}
    sensors = create_diagnosis_sensors("Pellematic", MagicMock(), {}, monitor, {"system": {"L_ambient": ambient}})
    (span,) = [s for s in sensors if s.entity_id == "sensor.pellematic_system_outside_range_48h"]
    assert span.unique_id == "pellematic_diagnosis_system_outside_range_48h"
    monitor.diagnosis.ambient.update(_ambient(-1.5), DAY)
    monitor.diagnosis.ambient.update(_ambient(6.0), DAY + 2 * 3600)
    assert span.native_value == 7.5 and span.extra_state_attributes == {"lowest": -1.5, "highest": 6.0}

    for system in ({}, {"L_ambient": 30}):  # none, or a bare value in tenths without anything saying so
        without = create_diagnosis_sensors("Pellematic", MagicMock(), {}, monitor, {"system": system})
        assert not [s for s in without if "outside_range" in s.entity_id]


def test_heat_pump_short_cycling():
    pump = HeatPumpHealth()
    count, t = 1000, 0.0
    for _ in range(3 * 24 * 2):  # 3 days, a 5-minute run every 30 minutes
        pump.update({"L_activation_count": count, "L_compressor_act": 0.5}, t)
        pump.update({"L_activation_count": count, "L_compressor_act": 0.0}, t + 300)
        count += 1
        t += 1800
    finding = pump.findings()[0]
    assert finding["code"] == "heat_pump_short_cycling"
    assert finding["status"] == STATUS_INEFFICIENT
    assert finding["experimental"] is True


def test_heat_pump_fixtures_have_the_keys():
    for name in ("api_response_base_csta.json", "api_response_greenmode.json"):
        wp = load_fixture(name)["wp1"]
        assert "L_activation_count" in wp and "L_compressor_act" in wp


# -- message log, status ----------------------------------------------------


def test_message_log_dedups_and_records_faults():
    log = MessageLog()
    heaters = {"pe1": HeaterHealth()}
    errors = {"error_1": "04-02-2026 16:12:43|PE 1 Pellets Warnung [5054]"}

    new = log.update(errors, heaters, {}, "2026-02-04T16:13:00+01:00")
    assert [m["code"] for m in new] == [5054]
    assert log.findings()[0]["status"] == STATUS_WARNING
    assert log.update(errors, heaters, {}, "later") == []
    assert log.count == 1

    heaters["pe1"].update(_pe(FAULT_STATE), 0)
    new = log.update({}, heaters, {"pe1": "Störung"}, "2026-02-05T08:00:00+01:00")
    assert new[0]["source"] == "pe1" and new[0]["text"] == "Störung"
    assert log.update({}, heaters, {"pe1": "Störung"}, "later") == []
    assert log.count == 2

    restored = MessageLog(log.as_dict())
    assert restored.update(errors, heaters, {"pe1": "Störung"}, "after restart") == []


def test_overall_status_ordering():
    assert overall_status([], learning=False) == STATUS_OK
    assert overall_status([], learning=True) == STATUS_LEARNING
    findings = [{"status": STATUS_NOTICE}, {"status": STATUS_CLEANING_DUE}, {"status": STATUS_MAINTENANCE_DUE}]
    assert overall_status(findings, learning=True) == STATUS_CLEANING_DUE
    assert not is_problem(STATUS_INEFFICIENT)
    assert is_problem(STATUS_CLEANING_SOON)
    assert is_problem(STATUS_FAULT)


def test_diagnosis_on_fixture_reports_changes_once():
    data = load_fixture("api_response_ext_zx.json")
    diagnosis = Diagnosis(language="de")
    messages, changes = diagnosis.update(data, 1000.0, "2026-02-04T16:13:00+01:00")
    assert [m["code"] for m in messages] == [5054]
    assert diagnosis.status == STATUS_WARNING
    finding = diagnosis.findings()[0]
    assert finding["message"] == (
        "Kesselmeldung: PE 1 Pellets Warnung - Das Pelletlager ist unter die eingestellte "
        "Warnmenge gefallen. Zeit, Pellets zu bestellen."
    )
    assert finding["advice"].startswith("Das Pelletlager ist unter")
    assert [(c["code"], c["active"]) for c in changes] == [("boiler_message", True)]

    _, changes = diagnosis.update(data, 1030.0, "later")
    assert changes == []

    data = dict(data, error={})
    _, changes = diagnosis.update(data, 1060.0, "later")
    assert [(c["code"], c["active"]) for c in changes] == [("boiler_message", False)]

    restored = Diagnosis(diagnosis.as_dict(), "de")
    assert restored.heater("pe1").maintenance_since == diagnosis.heater("pe1").maintenance_since


def test_every_fixture_runs_through_the_diagnosis():
    """No fixture may crash the checks, whatever keys it carries."""
    import glob
    from pathlib import Path

    for path in sorted(glob.glob(str(Path(__file__).parents[1] / "fixtures" / "*.json"))):
        diagnosis = Diagnosis(language="en")
        data = load_fixture(Path(path).name)
        diagnosis.update(data, 0.0, "t0")
        diagnosis.update(data, 30.0, "t1")
        assert diagnosis.status in {
            STATUS_OK, STATUS_LEARNING, STATUS_NOTICE, STATUS_WARNING, STATUS_FAULT, STATUS_CLEANING_SOON
        }, path


def test_figures_are_shown_before_they_are_judged():
    heater = HeaterHealth()
    heater.update(_pe(OFF, starts=4190, runtime=8394), 0)
    # Right after install: lifetime average from the boiler's own counters.
    assert heater.runtime_per_start_display == (120, "lifetime")
    assert heater.starts_per_day_display is None
    heater.update(_pe(OFF, starts=4194, runtime=8402), 0.6 * DAY)
    assert heater.starts_per_day_display == pytest.approx(6.7, abs=0.1)
    assert heater.runtime_per_start_display == (120, "7_days")
    assert heater.starts_per_day is None  # not judged before two days
    assert heater.findings() == []
