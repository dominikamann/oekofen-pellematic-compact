"""Solar circuit without function and heat pump return too cold.

Solar: on-site checks of 344 small systems in Switzerland found 16 % without
function; the rule tested there is an alarm after 14 days without operation,
the weather alone giving 7 to 9 days at most (BFE/EnergieSchweiz 2017).
Heat pump: the GreenFOX data sheet asks for a return of at least 20 °C in
heating (message 1023 when undershot); Fraunhofer "WP-QS im Bestand" recommends
showing compressor runs under 10 minutes separately.

Chosen after a review: the return has to stay cold for 2 hours (a system
warming up from 19.0 to 19.8 °C over 40 minutes each morning is no finding),
heating is read from the flow being warmer than the return, a collector at
90 °C or more is stagnation and not idle time, and with several solar circuits
the finding needs all of them to stand still.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from custom_components.oekofen_pellematic_compact.diagnosis import (
    DAY,
    HEAT_PUMP_RETURN_COLD,
    MESSAGES,
    NOTIFICATION_TITLES,
    SOLAR_IDLE,
    SOLAR_IDLE_DAYS,
    SOLAR_MAX_SAMPLE_SECONDS,
    SOLAR_RESTART_GAP_SECONDS,
    SOLAR_STAGNATION_C,
    STATUS_NOTICE,
    WP_COOLING_MIN_W,
    WP_MAX_GAP_SECONDS,
    WP_RETURN_COLD_SECONDS,
    WP_SHORT_RUN_SECONDS,
    Diagnosis,
    HeatPumpHealth,
    SolarHealth,
)
from custom_components.oekofen_pellematic_compact.diagnosis_entities import create_diagnosis_sensors
from tests.conftest import load_fixture

FIXTURES = sorted(p.name for p in (Path(__file__).parents[1] / "fixtures").glob("*.json"))
NEW_CODES = {SOLAR_IDLE, HEAT_PUMP_RETURN_COLD}
TWO_WEEKS = SOLAR_IDLE_DAYS * DAY


def _at(month, day, hour=0, minute=0, year=2026):
    return datetime(year, month, day, hour, minute, tzinfo=timezone.utc).timestamp()


def _field(value, factor=0.1, **extra):
    return {"val": round(value / factor), "factor": factor, **extra}


def _restored(health):
    """The same object after a restart of Home Assistant: through JSON and back."""
    return type(health)(json.loads(json.dumps(health.as_dict())))


# ================================================================== solar


def _sk(pump=0, collector=31.0, mode=1):
    return {
        "L_koll_temp": _field(collector, min=-32768, max=32767),
        "L_spu": _field(48.0, min=-32768, max=32767),
        "L_pump": _field(pump, 1, unit="%", min=0, max=100),
        "mode": {"val": mode, "format": "0:Aus|1:Ein"},
    }


class _Circuit:
    """Feeds a solar circuit a reading every `step` seconds."""

    def __init__(self, start, solar=None, step=600):
        self.solar = solar or SolarHealth()
        self.now = start
        self.step = step

    def run(self, seconds, reading=None, **values):
        """Readings from `now` up to and including `now + seconds`."""
        end = self.now + seconds
        while True:
            self.solar.update(reading if reading is not None else _sk(**values), self.now)
            if self.now + self.step > end:
                return self
            self.now += self.step

    def skip(self, seconds):
        """No readings for this long (Home Assistant down, boiler unreachable)."""
        self.now += seconds
        return self

    def restart(self):
        self.solar = _restored(self.solar)
        return self

    def codes(self):
        return [f["code"] for f in self.solar.findings()]


def test_a_circuit_that_runs_raises_nothing():
    circuit = _Circuit(_at(4, 1))
    for _ in range(30):  # a month: the pump runs four hours a day
        circuit.run(10 * 3600).skip(600).run(4 * 3600, pump=60).skip(600).run(10 * 3600 - 1800).skip(600)

    assert circuit.codes() == []
    assert circuit.solar.idle_days == 0


def test_fourteen_days_without_operation_are_a_notice():
    circuit = _Circuit(_at(4, 1)).run(TWO_WEEKS - 600)
    assert circuit.codes() == []  # ten minutes short of 14 days

    circuit.skip(600).run(0)
    (finding,) = circuit.solar.findings()
    assert finding == {"code": SOLAR_IDLE, "status": STATUS_NOTICE, "value": 14, "experimental": True}


def test_the_finding_names_the_days_as_they_grow():
    circuit = _Circuit(_at(4, 1)).run(17 * DAY + 3600)

    assert circuit.solar.findings()[0]["value"] == 17


def test_the_pump_running_once_starts_the_count_anew():
    circuit = _Circuit(_at(4, 1)).run(13 * DAY).skip(600).run(0, pump=35).skip(600).run(13 * DAY)
    assert circuit.codes() == []

    circuit.skip(600).run(DAY)
    assert circuit.codes() == [SOLAR_IDLE]


def test_the_pump_running_clears_the_finding():
    circuit = _Circuit(_at(4, 1)).run(TWO_WEEKS)
    assert circuit.codes() == [SOLAR_IDLE]

    circuit.skip(600).run(0, pump=1)
    assert circuit.codes() == []


# ------------------------------------------------------------------ season


def test_winter_does_not_count():
    """Idle since January: the count starts on 1 March, the finding comes on the 15th."""
    circuit = _Circuit(_at(1, 10)).run(_at(3, 14, 23, 50) - _at(1, 10))
    assert circuit.codes() == []
    assert circuit.solar.idle_seconds == TWO_WEEKS - 600

    circuit.skip(600).run(0)
    assert circuit.codes() == [SOLAR_IDLE]


@pytest.mark.parametrize(
    "when,inside",
    [
        (_at(2, 28, 23, 59), False),
        (_at(3, 1), True),
        (_at(10, 31, 23, 59), True),
        (_at(11, 1), False),
        (_at(7, 15, 12), True),
        (_at(12, 24, 12), False),
        (_at(2, 29, 12, year=2028), False),
    ],
)
def test_season_is_march_to_october(when, inside):
    assert SolarHealth.in_season(when) is inside


def test_nothing_is_counted_before_march():
    circuit = _Circuit(_at(2, 1)).run(_at(2, 28, 23, 50) - _at(2, 1))

    assert circuit.solar.idle_seconds == 0


def test_the_finding_ends_with_october():
    circuit = _Circuit(_at(10, 10)).run(_at(10, 31, 23, 50) - _at(10, 10))
    assert circuit.codes() == [SOLAR_IDLE]

    circuit.skip(600).run(0)  # 1 November, 00:00
    assert circuit.codes() == []
    assert circuit.solar.idle_seconds == 0


def test_a_start_in_late_october_never_alarms():
    """Fresh install or first reading on 18 October: 14 days are not reached in the season."""
    circuit = _Circuit(_at(10, 18, 0, 10))
    while circuit.now < _at(12, 1):
        circuit.run(0)
        assert circuit.codes() == []
        circuit.skip(600)


def test_the_count_of_one_year_is_not_carried_into_the_next():
    circuit = _Circuit(_at(10, 20), step=1800).run(_at(10, 31, 23, 30) - _at(10, 20))
    assert circuit.solar.idle_days == 11

    circuit.skip(1800).run(_at(3, 10, year=2027) - circuit.now)
    assert circuit.codes() == []
    assert circuit.solar.idle_days == 9  # 1 to 10 March


# ------------------------------------------- observation time, gaps, restarts


def test_a_fresh_install_needs_fourteen_watched_days():
    circuit = _Circuit(_at(6, 1))
    assert circuit.run(0).codes() == []
    assert circuit.skip(600).run(13 * DAY).codes() == []


def test_home_assistant_down_for_days_is_not_idle_time():
    """Ten days watched, ten days down: nobody saw whether the pump ran."""
    circuit = _Circuit(_at(5, 1)).run(10 * DAY).restart().skip(10 * DAY).run(0)
    assert circuit.codes() == []
    assert circuit.solar.idle_seconds == 0  # and what was counted before is no longer trusted

    circuit.skip(600).run(TWO_WEEKS - 1200)
    assert circuit.codes() == []
    circuit.skip(600).run(0)
    assert circuit.codes() == [SOLAR_IDLE]


def test_downtime_alone_never_alarms():
    circuit = _Circuit(_at(5, 1)).run(0).restart().skip(40 * DAY).run(3600)

    assert circuit.codes() == []
    assert circuit.solar.idle_seconds == 3600


def test_a_short_restart_keeps_the_count():
    circuit = _Circuit(_at(5, 1)).run(13 * DAY).restart().skip(1800).run(DAY - 1800)

    assert circuit.solar.idle_seconds == TWO_WEEKS
    assert circuit.codes() == [SOLAR_IDLE]


@pytest.mark.parametrize(
    "gap,counted",
    [
        (SOLAR_MAX_SAMPLE_SECONDS, 7 * DAY + SOLAR_MAX_SAMPLE_SECONDS),  # still watched
        (SOLAR_MAX_SAMPLE_SECONDS + 1, 7 * DAY),  # not counted, the count stays
        (SOLAR_RESTART_GAP_SECONDS, 7 * DAY),
        (SOLAR_RESTART_GAP_SECONDS + 1, 0),  # too long: start over
    ],
)
def test_gap_limits(gap, counted):
    circuit = _Circuit(_at(5, 1)).run(7 * DAY).skip(gap).run(0)

    assert circuit.solar.idle_seconds == counted


def test_gaps_of_a_few_hours_delay_the_finding_by_their_length():
    circuit = _Circuit(_at(5, 1))
    for _ in range(14):  # every night two hours without readings
        circuit.run(22 * 3600).skip(2 * 3600)
    assert circuit.codes() == []
    assert circuit.solar.idle_seconds == 14 * 22 * 3600

    circuit.run(2 * DAY)
    assert circuit.codes() == [SOLAR_IDLE]


def test_a_clock_set_back_starts_over():
    circuit = _Circuit(_at(5, 1)).run(5 * DAY)
    circuit.solar.update(_sk(), circuit.now - 3 * DAY)

    assert circuit.solar.idle_seconds == 0


def test_the_solar_count_survives_a_restart():
    circuit = _Circuit(_at(5, 1)).run(TWO_WEEKS)
    stored = json.loads(json.dumps(circuit.solar.as_dict()))

    assert stored == {"idle_seconds": TWO_WEEKS, "last_update": circuit.now}
    assert [f["code"] for f in SolarHealth(stored).findings()] == [SOLAR_IDLE]


# ------------------------------------------------------- keys and firmware


def test_solar_works_on_bare_values():
    """The pump state needs no scaling; bare firmware sends it as a number or a string."""
    for pump in (0, "0"):
        bare = {"L_koll_temp": 385, "L_spu": 547, "L_pump": pump, "mode": 1}
        assert _Circuit(_at(4, 1)).run(TWO_WEEKS, reading=bare).codes() == [SOLAR_IDLE]

    running = {"L_koll_temp": 385, "L_spu": 547, "L_pump": "45", "mode": 1}
    assert _Circuit(_at(4, 1)).run(TWO_WEEKS, reading=running).codes() == []


@pytest.mark.parametrize("raw,counted", [(899, True), (900, False), (1250, False)])
def test_a_bare_collector_temperature_is_in_tenths(raw, counted):
    """38.5 °C arrives as 385: taken as it stands, every lukewarm collector would be 'stagnating'."""
    bare = {"L_koll_temp": raw, "L_pump": 0, "mode": 1}
    circuit = _Circuit(_at(4, 1)).run(TWO_WEEKS, reading=bare)

    assert circuit.codes() == ([SOLAR_IDLE] if counted else [])


# --------------------------------------------------------------- stagnation


@pytest.mark.parametrize("collector,counted", [(89.9, True), (90.0, False), (128.0, False)])
def test_time_with_the_collector_in_stagnation_is_not_idle_time(collector, counted):
    """A full store keeps the pump off; the collector then sits at 90 °C and more."""
    assert SOLAR_STAGNATION_C == 90
    circuit = _Circuit(_at(6, 1)).run(TWO_WEEKS, collector=collector)

    assert circuit.solar.idle_seconds == (TWO_WEEKS if counted else 0)
    assert circuit.codes() == ([SOLAR_IDLE] if counted else [])


def test_a_day_with_stagnation_is_left_out_whole_but_does_not_start_the_count_anew():
    """A full store: hot around noon, and the night after does not count either."""
    circuit = _Circuit(_at(6, 1)).run(5 * DAY)
    counted = circuit.solar.idle_seconds
    for _ in range(21):  # three weeks away in summer, four hours of stagnation every noon
        circuit.run(20 * 3600 - 600).skip(600).run(4 * 3600 - 600, collector=104).skip(600)
    assert circuit.codes() == []
    assert counted <= circuit.solar.idle_seconds < 6 * DAY  # only the first morning was added

    circuit.run(10 * DAY)  # no more stagnation: a day after the last hot reading it counts again
    assert circuit.codes() == [SOLAR_IDLE]


def test_stagnation_does_not_clear_a_finding():
    circuit = _Circuit(_at(6, 1)).run(TWO_WEEKS).skip(600).run(6 * 3600, collector=115)

    assert circuit.codes() == [SOLAR_IDLE]


def test_a_dead_pump_under_a_collector_that_boils_all_day_is_knowingly_not_found():
    """The price of not alarming on a full store: this fault looks the same from here."""
    circuit = _Circuit(_at(6, 1)).run(60 * DAY, collector=118)

    assert circuit.codes() == []
    assert circuit.solar.judged is True


def test_string_values_with_metadata_are_read():
    reading = {
        "L_koll_temp": {"val": "297", "factor": "0.1", "min": "-32768", "max": "32767"},
        "L_pump": {"val": "0", "unit": "%", "factor": "1", "min": "0.0", "max": "100.0"},
        "mode": {"val": "1", "format": "0:Aus|1:Ein"},
    }
    assert _Circuit(_at(4, 1)).run(TWO_WEEKS, reading=reading).codes() == [SOLAR_IDLE]

    reading["L_pump"]["val"] = "100"
    assert _Circuit(_at(4, 1)).run(TWO_WEEKS, reading=reading).codes() == []


@pytest.mark.parametrize(
    "change",
    [
        {"L_pump": None},  # key missing
        {"L_koll_temp": None},
        {"L_pump": {"val": -32768, "factor": 1}},  # "not available"
        {"L_koll_temp": {"val": -32768, "factor": 0.1, "min": -32768, "max": 32767}},
        {"L_koll_temp": {"val": 32767, "factor": 0.1, "min": -32768, "max": 32767}},
        {"L_pump": "n/a"},
        {"mode": {"val": 0, "format": "0:Aus|1:Ein"}},  # switched off on purpose
        {"mode": 0},
    ],
)
def test_a_circuit_without_usable_readings_or_switched_off_is_not_judged(change):
    reading = _sk()
    for key, value in change.items():
        if value is None:
            del reading[key]
        else:
            reading[key] = value
    circuit = _Circuit(_at(4, 1)).run(30 * DAY, reading=reading)

    assert circuit.codes() == []
    assert circuit.solar.idle_seconds == 0


def test_a_missing_mode_is_taken_as_switched_on():
    reading = _sk()
    del reading["mode"]

    assert _Circuit(_at(4, 1)).run(TWO_WEEKS, reading=reading).codes() == [SOLAR_IDLE]


def test_switching_the_circuit_off_clears_the_finding():
    circuit = _Circuit(_at(4, 1)).run(TWO_WEEKS)
    assert circuit.codes() == [SOLAR_IDLE]

    circuit.skip(600).run(0, mode=0)
    assert circuit.codes() == []
    assert circuit.skip(600).run(13 * DAY).codes() == []  # switched on again: 14 days anew


# -------------------------------------------------------------- Diagnosis


def _replay(diagnosis, data, start, seconds, step=600):
    now = start
    while now <= start + seconds:
        diagnosis.update(data, now, "iso")
        now += step
    return now - step


def _new_findings(diagnosis):
    return [f for f in diagnosis.findings() if f["code"] in NEW_CODES]


def test_diagnosis_reports_the_idle_circuit_by_its_component():
    diagnosis = Diagnosis()
    _replay(diagnosis, {"sk1": _sk()}, _at(4, 1), TWO_WEEKS)

    (finding,) = _new_findings(diagnosis)
    assert finding["component"] == "sk1" and finding["code"] == SOLAR_IDLE
    assert finding["status"] == STATUS_NOTICE and finding["experimental"] is True
    assert finding["message"] == MESSAGES["en"][SOLAR_IDLE].format(value=14)
    assert diagnosis.status == STATUS_NOTICE


def _no_pump_key():
    reading = _sk()
    del reading["L_pump"]
    return reading


def test_with_two_circuits_one_running_is_enough():
    """A second store on the same collector can go without heat for weeks."""
    diagnosis = Diagnosis()
    _replay(diagnosis, {"sk1": _sk(), "sk2": _sk(pump=80)}, _at(4, 1), 30 * DAY)

    assert diagnosis.solar["sk1"].findings() != []  # idle by itself
    assert _new_findings(diagnosis) == []
    assert diagnosis.status != STATUS_NOTICE


def test_with_two_circuits_both_idle_are_reported():
    diagnosis = Diagnosis()
    _replay(diagnosis, {"sk1": _sk(), "sk2": _sk()}, _at(4, 1), TWO_WEEKS)

    assert [(f["component"], f["code"], f["value"]) for f in _new_findings(diagnosis)] == [
        ("sk1", SOLAR_IDLE, 14),
        ("sk2", SOLAR_IDLE, 14),
    ]


def test_the_finding_waits_for_the_last_circuit_to_stand_still_for_two_weeks():
    diagnosis = Diagnosis()
    last = _replay(diagnosis, {"sk1": _sk(), "sk2": _sk(pump=80)}, _at(4, 1), 10 * DAY)
    last = _replay(diagnosis, {"sk1": _sk(), "sk2": _sk()}, last + 600, TWO_WEEKS - 1200)
    assert _new_findings(diagnosis) == []

    diagnosis.update({"sk1": _sk(), "sk2": _sk()}, last + 600, "iso")
    assert [f["component"] for f in _new_findings(diagnosis)] == ["sk1", "sk2"]


@pytest.mark.parametrize("other", [_sk(mode=0), _no_pump_key()], ids=["switched off", "no pump reading"])
def test_a_circuit_that_is_not_judged_has_no_say(other):
    """A pool circuit switched off for the season must not hide the dead main circuit."""
    diagnosis = Diagnosis()
    _replay(diagnosis, {"sk1": _sk(), "sk2": other}, _at(4, 1), TWO_WEEKS)

    assert [f["component"] for f in _new_findings(diagnosis)] == ["sk1"]


def test_no_circuit_judged_means_no_finding():
    diagnosis = Diagnosis()
    _replay(diagnosis, {"sk1": _sk(mode=0), "sk2": _no_pump_key()}, _at(4, 1), 30 * DAY)

    assert _new_findings(diagnosis) == []


def test_a_running_circuit_that_disappears_no_longer_covers_the_idle_one():
    diagnosis = Diagnosis()
    last = _replay(diagnosis, {"sk1": _sk(), "sk2": _sk(pump=80)}, _at(4, 1), TWO_WEEKS)
    assert _new_findings(diagnosis) == []

    diagnosis.update({"sk1": _sk()}, last + 600, "iso")
    assert [f["component"] for f in _new_findings(diagnosis)] == ["sk1"]


def test_a_circuit_starting_to_run_clears_the_finding_of_all():
    diagnosis = Diagnosis()
    last = _replay(diagnosis, {"sk1": _sk(), "sk2": _sk()}, _at(4, 1), TWO_WEEKS)

    _, changes = diagnosis.update({"sk1": _sk(), "sk2": _sk(pump=30)}, last + 600, "iso")
    assert _new_findings(diagnosis) == []
    assert sorted(c["component"] for c in changes if not c["active"]) == ["sk1", "sk2"]


def test_diagnosis_state_survives_a_restart_without_a_second_announcement():
    data = {"sk1": _sk()}
    diagnosis = Diagnosis()
    last = _replay(diagnosis, data, _at(4, 1), TWO_WEEKS)
    restored = Diagnosis(json.loads(json.dumps(diagnosis.as_dict())))

    _, changes = restored.update(data, last + 600, "iso")
    assert changes == []
    assert [f["code"] for f in _new_findings(restored)] == [SOLAR_IDLE]


def test_a_circuit_gone_from_the_response_takes_its_finding_along():
    diagnosis = Diagnosis()
    last = _replay(diagnosis, {"sk1": _sk(), "system": {}}, _at(4, 1), TWO_WEEKS)

    diagnosis.update({}, last + 600, "iso")  # boiler unreachable: nothing is known
    assert [f["code"] for f in _new_findings(diagnosis)] == [SOLAR_IDLE]

    _, changes = diagnosis.update({"system": {}}, last + 1200, "iso")
    assert _new_findings(diagnosis) == []
    assert changes == [{"component": "sk1", "code": SOLAR_IDLE, "active": False}]
    assert diagnosis.as_dict()["solar"] == {}


def test_state_stored_before_these_checks_existed_loads():
    old = {
        "messages": {"history": [], "count": 0, "seen": [], "faulted": []},
        "heaters": {},
        "heat_pumps": {"wp1": {"cycling": [[0.0, 1150.0]], "cycle_avg": 73.0}},
        "ambient": {"sun_days": []},
        "curves": {},
        "announced": [],
    }
    diagnosis = Diagnosis(json.loads(json.dumps(old)))
    pump = diagnosis.heat_pump("wp1")

    assert diagnosis.solar == {}
    assert pump.cycle_avg == 73.0
    assert (pump.run_count, pump.short_run_count, pump.short_run_share) == (0, 0, None)
    assert pump.cold_return_day_count == 0
    assert SolarHealth({}).as_dict() == {"idle_seconds": 0.0, "last_update": None}
    diagnosis.update({"wp1": _wp(), "sk1": _sk()}, _at(4, 1), "iso")
    assert _new_findings(diagnosis) == []


def test_the_new_state_only_adds_keys():
    """An older version reads the keys it knows and leaves the rest alone."""
    diagnosis = Diagnosis()
    diagnosis.update({"wp1": _wp(), "sk1": _sk()}, _at(4, 1), "iso")
    stored = diagnosis.as_dict()

    assert {"messages", "heaters", "heat_pumps", "ambient", "curves", "announced"} < set(stored)
    assert "solar" in stored
    assert {"cycling", "cycle_avg"} < set(stored["heat_pumps"]["wp1"])


# ============================================================== heat pump


def _wp(compressor=45.0, ret=31.0, cooling=0.0, starts=None, spread=6.0):
    """A reading with metadata; `compressor` in %, `ret` in °C, `cooling` in W.

    The flow sits `spread` K above the return, as it does while heating.
    """
    wp = {
        "L_compressor_act": {"val": compressor / 67, "unit": "%", "factor": 67},
        "L_temp_return_is": {"val": ret, "unit": "°C", "factor": 1},
        "L_temp_flow_is": {"val": round(ret + spread, 3), "unit": "°C", "factor": 1},
        "L_temp_cooler": {"val": cooling, "unit": "W", "factor": 1},
    }
    if starts is not None:
        wp["L_activation_count"] = {"val": starts, "factor": 1}
    return wp


COLD = WP_RETURN_COLD_SECONDS
LONG = COLD + 600  # a stretch that clearly counts
SHORT = COLD - 1800  # one that clearly does not


def _day(*when):
    return int(_at(*when) // DAY)


class _HeatPump:
    """Feeds a heat pump a reading every `step` seconds."""

    def __init__(self, start=_at(1, 10), pump=None, step=60):
        self.pump = pump or HeatPumpHealth()
        self.now = start
        self.step = step

    def run(self, seconds, reading=None, **values):
        """Readings from `now` up to and including `now + seconds`; then one step on."""
        end = self.now + seconds
        while self.now <= end:
            self.pump.update(reading if reading is not None else _wp(**values), self.now)
            self.now += self.step
        return self

    def skip(self, seconds):
        self.now += seconds
        return self

    def to(self, when):
        self.now = when
        return self

    def restart(self):
        self.pump = _restored(self.pump)
        return self

    def cold_day(self):
        """One cold stretch that counts, then a warm return."""
        return self.run(LONG, ret=15).run(300, ret=32)

    def codes(self):
        return [f["code"] for f in self.pump.findings()]


def test_a_warm_return_raises_nothing():
    pump = _HeatPump().run(2 * DAY)

    assert pump.pump.cold_return_days == []
    assert pump.codes() == []


def test_two_hours_below_twenty_degrees_count_as_one_day():
    assert COLD == 2 * 3600
    pump = _HeatPump().run(COLD - 60, ret=15)
    assert pump.pump.cold_return_day_count == 0  # a minute short

    pump.run(0, ret=15)
    assert pump.pump.cold_return_day_count == 1
    assert pump.codes() == []  # one day is a cold start, not a finding


def test_a_system_warming_up_every_morning_is_no_finding():
    """Low-temperature heating after the night setback: 19.0 to 19.8 °C over 40 minutes, then above."""
    pump = _HeatPump(_at(1, 10, 5))
    for morning in range(5):
        pump.to(_at(1, 10 + morning, 5))
        for minute in range(41):
            pump.run(0, ret=19.0 + 0.02 * minute, spread=4)
        pump.run(3 * 3600, ret=24)

    assert pump.pump.cold_return_days == []
    assert pump.codes() == []


@pytest.mark.parametrize("ret,days", [(19.9, 1), (20.0, 0), (25.0, 0), (0.0, 0), (-4.0, 0)])
def test_return_threshold(ret, days):
    """Below 20 °C counts; 0 and below is no water temperature."""
    pump = _HeatPump().run(LONG, ret=ret)

    assert pump.pump.cold_return_day_count == days


def test_a_cold_return_with_the_compressor_off_is_normal():
    pump = _HeatPump().run(3 * LONG, ret=12, compressor=0)

    assert pump.pump.cold_return_day_count == 0


# ---------------------------------------------------------- heating or not


@pytest.mark.parametrize("spread,days", [(0.1, 1), (6.0, 1), (0.0, 0), (-0.1, 0), (-5.0, 0)])
def test_only_a_flow_warmer_than_the_return_is_heating(spread, days):
    """While cooling or defrosting the flow is the colder of the two."""
    pump = _HeatPump().run(LONG, ret=15, spread=spread)

    assert pump.pump.cold_return_day_count == days


def test_without_a_flow_temperature_nothing_is_judged():
    reading = _wp(ret=12)
    del reading["L_temp_flow_is"]

    assert _HeatPump().run(LONG, reading=reading).pump.cold_return_day_count == 0


def test_a_flow_temperature_without_metadata_is_not_compared():
    reading = _wp(ret=12)
    reading["L_temp_flow_is"] = 18.0

    assert _HeatPump().run(LONG, reading=reading).pump.cold_return_day_count == 0


def test_a_defrost_in_between_ends_the_stretch():
    pump = _HeatPump().run(SHORT, ret=15).run(0, ret=15, spread=-4).run(SHORT, ret=15)

    assert pump.pump.cold_return_day_count == 0


def test_a_summer_of_cooling_raises_nothing():
    """Return 18 °C, flow 12 °C, all day for weeks - and the cooling output reads 0 for all we know."""
    pump = _HeatPump(_at(7, 1), step=600).run(21 * DAY, ret=18, spread=-6, cooling=0)

    assert pump.pump.cold_return_days == []
    assert pump.codes() == []


@pytest.mark.parametrize(
    "cooling,days",
    [(4200, 0), (WP_COOLING_MIN_W, 0), (WP_COOLING_MIN_W - 1, 1), (4.1e-38, 1)],  # the last: idle output as sent
)
def test_a_cooling_output_is_not_judged_either(cooling, days):
    pump = _HeatPump().run(LONG, ret=14, cooling=cooling)

    assert pump.pump.cold_return_day_count == days


def test_a_missing_cooling_output_does_not_stop_the_check():
    reading = _wp(ret=12)
    del reading["L_temp_cooler"]

    assert _HeatPump().run(LONG, reading=reading).pump.cold_return_day_count == 1


# ------------------------------------------------------ stretches and days


def test_a_warm_reading_in_between_ends_the_stretch():
    pump = _HeatPump().run(SHORT, ret=15).run(0, ret=20.5).run(SHORT, ret=15)

    assert pump.pump.cold_return_day_count == 0


def test_the_compressor_stopping_ends_the_stretch():
    pump = _HeatPump().run(SHORT, ret=15).run(0, ret=15, compressor=0).run(SHORT, ret=15)

    assert pump.pump.cold_return_day_count == 0


def test_one_long_stretch_within_a_day_is_one_day():
    pump = _HeatPump(_at(1, 10, 1)).run(20 * 3600, ret=12)

    assert pump.pump.cold_return_days == [_day(1, 10)]


def test_two_stretches_on_one_day_are_one_day():
    pump = _HeatPump(_at(1, 10, 1)).cold_day().skip(3 * 3600).cold_day()

    assert pump.pump.cold_return_days == [_day(1, 10)]


def test_three_days_within_seven_are_a_notice():
    pump = _HeatPump(_at(1, 10, 6)).cold_day().to(_at(1, 13, 6)).cold_day()
    assert pump.codes() == []  # two days

    pump.to(_at(1, 16, 6)).cold_day()  # the seventh day, counting the first
    (finding,) = pump.pump.findings()
    assert finding == {"code": HEAT_PUMP_RETURN_COLD, "status": STATUS_NOTICE, "value": 3, "experimental": True}


def test_three_days_spread_over_more_than_a_week_are_not():
    pump = _HeatPump(_at(1, 10, 6)).cold_day().to(_at(1, 13, 6)).cold_day().to(_at(1, 17, 6)).cold_day()

    assert pump.pump.cold_return_day_count == 2
    assert pump.codes() == []


def test_the_finding_clears_once_the_days_are_a_week_old():
    pump = _HeatPump(_at(1, 10, 6)).cold_day().to(_at(1, 11, 6)).cold_day().to(_at(1, 12, 6)).cold_day()
    assert pump.codes() == [HEAT_PUMP_RETURN_COLD]

    pump.to(_at(1, 16, 23)).run(0)
    assert pump.codes() == [HEAT_PUMP_RETURN_COLD]
    pump.to(_at(1, 17)).run(0)  # the first day is out
    assert pump.codes() == []
    assert pump.pump.cold_return_days == [_day(1, 11), _day(1, 12)]


@pytest.mark.parametrize(
    "start,hours,days",
    [
        ((23, 0), 2, [_day(1, 11)]),  # 23:00 to 01:00: one stretch, one day - the one it reached 2 hours on
        ((22, 30), 2, [_day(1, 11)]),
        ((21, 0), 6, [_day(1, 10)]),  # reached at 23:00, goes on until 03:00: still one
        ((21, 0), 25.9, [_day(1, 10)]),
        ((21, 0), 26, [_day(1, 10), _day(1, 11)]),  # a further full 24 hours
        ((23, 0), 26, [_day(1, 11), _day(1, 12)]),
    ],
)
def test_a_stretch_across_midnight_is_counted_once(start, hours, days):
    """Days are UTC days, so midnight falls somewhere in the local night; it must not split a stretch."""
    pump = _HeatPump(_at(1, 10, *start)).run(hours * 3600, ret=15)

    assert pump.pump.cold_return_days == days


def test_a_return_cold_for_days_counts_again_every_24_hours():
    """A compressor that never stops is no single cold start: it must still reach three."""
    begin = _at(1, 10, 12)
    pump = _HeatPump(begin, step=300).run(COLD + 2 * DAY - 300, ret=14)
    assert pump.pump.cold_return_days == [_day(1, 10), _day(1, 11)]
    assert pump.codes() == []

    pump.run(0, ret=14)  # two hours and twice 24 hours
    assert pump.pump.cold_return_days == [_day(1, 10), _day(1, 11), _day(1, 12)]
    assert pump.codes() == [HEAT_PUMP_RETURN_COLD]


def test_the_day_a_stretch_reached_two_hours_counts_even_if_polled_later():
    """Readings 7 minutes apart from 21:58: two hours are reached at 23:58, the next reading is at 00:04."""
    pump = _HeatPump(_at(1, 10, 21, 58), step=420).run(COLD + 420, ret=15)

    assert pump.pump.cold_return_days == [_day(1, 10)]


def test_a_restart_in_the_middle_of_a_cold_stretch_counts_it_once():
    pump = _HeatPump(_at(1, 10, 6)).run(LONG, ret=15).restart().skip(120).run(LONG, ret=15)

    assert pump.pump.cold_return_days == [_day(1, 10)]


def test_a_restart_does_not_join_two_short_stretches():
    pump = _HeatPump(_at(1, 10, 6)).run(SHORT, ret=15).restart().skip(120).run(SHORT, ret=15)

    assert pump.pump.cold_return_day_count == 0


def test_a_polling_gap_ends_the_stretch():
    pump = _HeatPump().run(SHORT, ret=15).skip(WP_MAX_GAP_SECONDS).run(SHORT, ret=15)

    assert pump.pump.cold_return_day_count == 0


@pytest.mark.parametrize("step,days", [(WP_MAX_GAP_SECONDS, 1), (WP_MAX_GAP_SECONDS + 1, 0)])
def test_readings_up_to_the_gap_limit_apart_are_one_stretch(step, days):
    pump = _HeatPump(_at(1, 10, 6), step=step).run(2 * COLD, ret=15)

    assert pump.pump.cold_return_day_count == days


@pytest.mark.parametrize("interval", [10, 30, 60, 300, 600])
def test_the_return_check_works_at_every_usual_scan_interval(interval):
    pump = _HeatPump(_at(1, 10, 6), step=interval).run(COLD - interval, ret=15)
    assert pump.pump.cold_return_day_count == 0

    pump.run(0, ret=15)
    assert pump.pump.cold_return_day_count == 1


def test_bare_values_are_not_judged():
    """Without metadata nothing says how the reading is scaled."""
    bare = {"L_compressor_act": 0.45, "L_temp_return_is": 12.0, "L_temp_flow_is": 18.0, "L_temp_cooler": 0.0}
    pump = _HeatPump().run(3 * LONG, reading=bare)

    assert pump.pump.cold_return_day_count == 0

    reading = _wp(ret=12)
    reading["L_temp_return_is"] = 12.0  # the return alone bare
    assert _HeatPump().run(LONG, reading=reading).pump.cold_return_day_count == 0


@pytest.mark.parametrize("key", ["L_temp_return_is", "L_compressor_act"])
def test_a_missing_key_means_no_check(key):
    reading = _wp(ret=12)
    del reading[key]
    pump = _HeatPump().run(3 * LONG, reading=reading)

    assert pump.pump.cold_return_day_count == 0
    assert pump.codes() == []


def test_a_missing_compressor_reading_ends_the_stretch():
    lost = _wp(ret=15)
    del lost["L_compressor_act"]
    pump = _HeatPump().run(SHORT, ret=15).run(0, reading=lost).run(SHORT, ret=15)

    assert pump.pump.cold_return_day_count == 0


def test_cold_days_survive_a_restart():
    pump = _HeatPump(_at(1, 10, 6)).cold_day().to(_at(1, 11, 6)).cold_day().to(_at(1, 12, 6)).cold_day()
    restored = pump.restart().run(0)

    assert restored.pump.as_dict()["cold_return_days"] == [_day(1, 10), _day(1, 11), _day(1, 12)]
    assert restored.codes() == [HEAT_PUMP_RETURN_COLD]


def test_diagnosis_reports_the_cold_return():
    diagnosis = Diagnosis(language="de")
    now = _at(1, 10, 6)
    for day in range(3):
        for minute in range(COLD // 60 + 1):
            diagnosis.update({"wp1": _wp(ret=16)}, now + day * DAY + minute * 60, "iso")

    (finding,) = _new_findings(diagnosis)
    assert finding["component"] == "wp1" and finding["value"] == 3
    assert finding["message"] == MESSAGES["de"][HEAT_PUMP_RETURN_COLD].format(value=3)
    assert "2 Stunden" in finding["message"]


# -------------------------------------------------------------- short runs


def _cycle(pump, minutes, pause=20):
    """Compressor off, on for `minutes`, off again."""
    return pump.run(pause * 60, compressor=0).run(minutes * 60 - pump.step).run(0, compressor=0)


def test_no_runs_no_share():
    pump = _HeatPump().run(3600, compressor=0)

    assert (pump.pump.run_count, pump.pump.short_run_count, pump.pump.short_run_share) == (0, 0, None)


def test_runs_under_ten_minutes_are_counted_separately():
    pump = _HeatPump(_at(1, 10, 6))
    for minutes in (45, 9, 30):
        _cycle(pump, minutes)

    assert (pump.pump.run_count, pump.pump.short_run_count) == (3, 1)
    assert pump.pump.short_run_share == 33.3
    assert pump.codes() == []  # a figure, no finding


@pytest.mark.parametrize("seconds,short", [(WP_SHORT_RUN_SECONDS - 60, 1), (WP_SHORT_RUN_SECONDS, 0)])
def test_short_run_threshold(seconds, short):
    """A run is measured from the first reading with the compressor on to the first with it off."""
    pump = _HeatPump().run(600, compressor=0).run(seconds - 60).run(0, compressor=0)

    assert (pump.pump.run_count, pump.pump.short_run_count) == (1, short)


def test_a_run_already_going_at_the_first_reading_is_not_counted():
    pump = _HeatPump().run(300).run(600, compressor=0)

    assert pump.pump.run_count == 0


def test_a_run_with_a_restart_inside_is_not_counted():
    pump = _HeatPump().run(600, compressor=0).run(300).restart().run(120).run(600, compressor=0)

    assert pump.pump.run_count == 0


@pytest.mark.parametrize("where", ["start", "middle", "end"])
def test_a_run_spanning_a_polling_gap_is_not_counted(where):
    """Its length is unknown: it began, went on or ended somewhere in the gap."""
    pump = _HeatPump().run(600, compressor=0)
    if where == "start":
        pump.skip(WP_MAX_GAP_SECONDS)
    pump.run(120)
    if where == "middle":
        pump.skip(WP_MAX_GAP_SECONDS)
    pump.run(120)
    if where == "end":
        pump.skip(WP_MAX_GAP_SECONDS)
    pump.run(600, compressor=0)

    assert pump.pump.run_count == 0
    assert pump.pump.short_run_share is None


def test_a_run_read_at_exactly_the_gap_limit_is_counted():
    pump = _HeatPump(step=WP_MAX_GAP_SECONDS).run(1800, compressor=0).run(1800).run(0, compressor=0)

    assert (pump.pump.run_count, pump.pump.short_run_count) == (1, 0)


def test_the_run_after_a_gap_is_counted_again():
    pump = _HeatPump().run(600, compressor=0).run(120).skip(3600).run(120)
    _cycle(pump, 5)

    assert (pump.pump.run_count, pump.pump.short_run_count) == (1, 1)


def test_runs_fall_out_of_the_window_after_a_week():
    pump = _HeatPump(_at(1, 10, 6))
    _cycle(pump, 5)
    _cycle(pump.to(_at(1, 13, 6)), 30)
    assert (pump.pump.run_count, pump.pump.short_run_share) == (2, 50.0)

    pump.to(_at(1, 16, 23)).run(0, compressor=0)
    assert pump.pump.run_count == 2
    pump.to(_at(1, 17)).run(0, compressor=0)
    assert (pump.pump.run_count, pump.pump.short_run_count, pump.pump.short_run_share) == (1, 0, 0.0)


def test_runs_survive_a_restart():
    pump = _HeatPump(_at(1, 10, 6))
    for minutes in (5, 5, 40, 40):
        _cycle(pump, minutes)
    restored = pump.restart().run(0, compressor=0)

    assert restored.pump.as_dict()["run_days"] == [[int(_at(1, 10) // DAY), 4, 2]]
    assert restored.pump.short_run_share == 50.0


def test_the_runtime_per_cycle_is_still_averaged():
    pump = _HeatPump()
    _cycle(pump, 30)

    assert pump.pump.cycle_avg == 30.0


def test_the_figures_are_attributes_of_the_runtime_sensor():
    monitor = MagicMock()
    monitor.diagnosis = Diagnosis()
    data = load_fixture("api_response_base_csta.json")
    sensors = create_diagnosis_sensors("Pellematic", MagicMock(), {}, monitor, data)
    (runtime,) = [s for s in sensors if s.entity_id == "sensor.pellematic_wp1_compressor_runtime_per_cycle"]

    assert runtime.extra_state_attributes == {
        "experimental": True,
        "runs_last_7_days": 0,
        "short_runs_last_7_days": 0,
        "short_run_share": None,
    }

    pump = _HeatPump(_at(1, 10, 6), pump=monitor.diagnosis.heat_pump("wp1"))
    for minutes in (8, 25, 25, 25):
        _cycle(pump, minutes)
    assert runtime.extra_state_attributes == {
        "experimental": True,
        "runs_last_7_days": 4,
        "short_runs_last_7_days": 1,
        "short_run_share": 25.0,
    }
    assert len(sensors) == len(create_diagnosis_sensors("Pellematic", MagicMock(), {}, monitor, data))


# ------------------------------------------------------- texts and fixtures


@pytest.mark.parametrize("language", sorted(MESSAGES))
def test_messages_in_every_language(language):
    marker = {"en": "(experimental)", "de": "(experimentell)", "fr": "(expérimental)"}[language]
    for code in NEW_CODES:
        text = MESSAGES[language][code]
        assert "{value}" in text and text.format(value=14).count("14") == 1
        assert text.endswith(marker)
        assert NOTIFICATION_TITLES[language][code]
    assert "20 °C" in MESSAGES[language][HEAT_PUMP_RETURN_COLD]
    assert {"en": "2 hours", "de": "2 Stunden", "fr": "2 heures"}[language] in MESSAGES[language][HEAT_PUMP_RETURN_COLD]
    for word in {"en": ("pump", "pressure", "air", "sensors", "controller"),
                 "de": ("Pumpe", "druck", "Luft", "Fühler", "Regler"),
                 "fr": ("circulateur", "pression", "air", "sondes", "régulation")}[language]:
        assert word in MESSAGES[language][SOLAR_IDLE]


@pytest.mark.parametrize("language", sorted(MESSAGES))
def test_findings_are_worded_in_the_language_of_the_installation(language):
    diagnosis = Diagnosis(language=language)
    _replay(diagnosis, {"sk1": _sk()}, _at(4, 1), TWO_WEEKS)

    (finding,) = _new_findings(diagnosis)
    assert finding["message"] == MESSAGES[language][SOLAR_IDLE].format(value=14)


@pytest.mark.parametrize("start", [_at(1, 10, 6), _at(7, 10, 6)], ids=["winter", "summer"])
@pytest.mark.parametrize("fixture", FIXTURES)
def test_real_responses_raise_none_of_the_new_findings(fixture, start):
    """80 identical readings a minute apart, as in a quiet hour of that installation."""
    data = load_fixture(fixture)
    diagnosis = Diagnosis()
    for minute in range(80):
        diagnosis.update(data, start + minute * 60, "iso")

    assert _new_findings(diagnosis) == []
    for pump in diagnosis.heat_pumps.values():
        assert pump.cold_return_days == [] and pump.run_days == []
    json.dumps(diagnosis.as_dict())


def test_the_fixtures_have_the_keys_the_checks_read():
    """Solar circuits and heat pumps with the keys used here do exist in real responses."""
    solar = [
        sk
        for fixture in FIXTURES
        for name, sk in load_fixture(fixture).items()
        if name.startswith("sk") and name[2:].isdigit() and isinstance(sk, dict)
    ]
    assert solar and all({"L_pump", "L_koll_temp", "mode"} <= set(sk) for sk in solar)
    for fixture in ("api_response_base_csta.json", "api_response_greenmode.json"):
        wp = load_fixture(fixture)["wp1"]
        assert {"L_compressor_act", "L_temp_return_is", "L_temp_flow_is", "L_temp_cooler"} <= set(wp)
        assert wp["L_temp_flow_is"]["factor"] == 1
        assert wp["L_temp_return_is"]["factor"] == 1 and wp["L_temp_cooler"]["unit"] == "W"
