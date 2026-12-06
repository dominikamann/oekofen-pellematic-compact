"""Early warnings from the boiler's own fault logic (Ökofen fault list PE781).

Below 120 °C in full burn the boiler starts a recovery of 12 minutes and stops
with fault 5037 after the third failure; a negative pressure it cannot reach
ends in fault 5042; a pressure reading that does not move while the fan runs
is a defective sensor. Thresholds and margins were checked against 20 days of
one installation (12,000 minutes of full burn): chamber never below 231 °C,
pressure never more than 2 minutes more than 1 unit below its set point,
reading never still for more than 4 minutes.
"""

from __future__ import annotations

import pytest

from custom_components.oekofen_pellematic_compact.diagnosis import (
    BURN_SETTLE_SECONDS,
    COMBUSTION_MAX_GAP_SECONDS,
    DAY,
    FLAME_UNSTABLE,
    MESSAGES,
    NEGATIVE_PRESSURE_LOW,
    PRESSURE_SENSOR_STUCK,
    PRESSURE_STUCK_SECONDS,
    PRESSURE_VARIES_AFTER,
    STATE_FULL_BURN,
    STATE_IGNITION,
    STATUS_NOTICE,
    Diagnosis,
    HeaterHealth,
)

STEP = 30
OFF = 6


def _field(value, factor=0.1):
    return {"val": round(value / factor), "unit": "x", "factor": factor}


def _pe(state=STATE_FULL_BURN, chamber=600.0, pressure=80.2, target=80.0, fan=42):
    return {
        "L_state": {"val": state, "format": "0:a|1:b"},
        "L_frt_temp_act": _field(chamber),
        "L_lowpressure": _field(pressure),
        "L_lowpressure_set": _field(target),
        "L_fluegas": _field(fan, 1),
        "L_modulation": _field(100, 1),
    }


class _Boiler:
    """Feeds readings every STEP seconds; the pressure wobbles so it never looks stuck."""

    def __init__(self, heater=None, start=0.0):
        self.heater = heater or HeaterHealth()
        self.now = start
        self._tick = 0

    def run(self, seconds, wobble=True, **values):
        for _ in range(int(seconds // STEP)):
            reading = dict(values)
            if wobble and "pressure" not in reading:
                self._tick += 1
                reading["pressure"] = 80.0 + (self._tick % 5) / 10
            self.heater.update(_pe(**reading), self.now)
            self.now += STEP
        return self

    def settled_burn(self):
        return self.run(BURN_SETTLE_SECONDS + STEP)

    def codes(self):
        return [f["code"] for f in self.heater.findings()]


# ------------------------------------------------------------------ flame


def test_a_healthy_burn_raises_nothing():
    boiler = _Boiler().run(6 * 3600)

    assert boiler.heater.flame_dips == []
    assert boiler.heater.pressure_shortfalls == []
    assert boiler.codes() == []


def test_one_dip_is_counted_once_however_long_it_lasts():
    boiler = _Boiler().settled_burn().run(12 * 60, chamber=95)

    assert len(boiler.heater.flame_dips) == 1
    assert FLAME_UNSTABLE not in boiler.codes()  # a single dip heals by itself


def test_two_dips_in_a_week_are_a_notice():
    boiler = _Boiler().settled_burn().run(300, chamber=95).run(600, chamber=400).run(300, chamber=110)

    (finding,) = [f for f in boiler.heater.findings() if f["code"] == FLAME_UNSTABLE]
    assert finding["status"] == STATUS_NOTICE and finding["value"] == 2


def test_a_dip_only_ends_once_the_chamber_is_clearly_warm_again():
    """Hovering around 120 °C is one dip, not one per crossing."""
    boiler = _Boiler().settled_burn()
    for chamber in (110, 125, 115, 130, 118, 140, 119):
        boiler.run(60, chamber=chamber)

    assert len(boiler.heater.flame_dips) == 1


@pytest.mark.parametrize("chamber,dips", [(119.9, 1), (120.0, 0), (0.0, 0), (-5.0, 0)])
def test_flame_threshold(chamber, dips):
    """Below 120 °C counts; 0 and below is no temperature of a burning boiler."""
    boiler = _Boiler().settled_burn().run(120, chamber=chamber)

    assert len(boiler.heater.flame_dips) == dips


def test_a_cold_chamber_right_after_ignition_is_no_dip():
    """Full burn begins around 120 °C; only a settled burn is judged."""
    boiler = _Boiler().run(600, state=STATE_IGNITION, chamber=90).run(BURN_SETTLE_SECONDS - STEP, chamber=110)

    assert boiler.heater.flame_dips == []


def test_a_cold_chamber_while_off_is_no_dip():
    boiler = _Boiler().settled_burn().run(3600, state=OFF, chamber=80, fan=0)

    assert boiler.heater.flame_dips == []


def test_dips_fall_out_of_the_window_after_a_week():
    boiler = _Boiler().settled_burn().run(300, chamber=95).run(600, chamber=400).run(300, chamber=95)
    assert FLAME_UNSTABLE in boiler.codes()

    boiler.now += 8 * DAY
    boiler.settled_burn()

    assert boiler.heater.flame_dip_count == 0
    assert FLAME_UNSTABLE not in boiler.codes()


def test_a_polling_gap_restarts_the_settling_time():
    """After a gap nobody knows how long the boiler has been burning."""
    boiler = _Boiler().settled_burn()
    boiler.now += 3600
    boiler.run(BURN_SETTLE_SECONDS - STEP, chamber=95)

    assert boiler.heater.flame_dips == []


def test_one_dip_with_a_polling_gap_inside_is_one_dip():
    boiler = _Boiler().settled_burn().run(300, chamber=100)
    boiler.now += 3600
    boiler.run(BURN_SETTLE_SECONDS + 300, chamber=100)

    assert len(boiler.heater.flame_dips) == 1


def test_one_dip_with_a_restart_inside_is_one_dip():
    boiler = _Boiler().settled_burn().run(300, chamber=100)
    restarted = _Boiler(HeaterHealth(boiler.heater.as_dict()), start=boiler.now + 120)
    restarted.run(BURN_SETTLE_SECONDS + 300, chamber=100)

    assert len(restarted.heater.flame_dips) == 1


def test_one_dip_with_the_boiler_leaving_full_burn_inside_is_one_dip():
    """The recovery may show another state; the chamber never got warm in between."""
    boiler = _Boiler().settled_burn().run(300, chamber=100)
    boiler.run(300, state=STATE_IGNITION, chamber=100).run(BURN_SETTLE_SECONDS + 300, chamber=100)

    assert len(boiler.heater.flame_dips) == 1


def test_a_missing_chamber_reading_does_not_end_a_dip():
    boiler = _Boiler().settled_burn().run(300, chamber=100)
    reading = _pe()
    del reading["L_frt_temp_act"]
    boiler.heater.update(reading, boiler.now)
    boiler.now += STEP
    boiler.run(300, chamber=100)

    assert len(boiler.heater.flame_dips) == 1


def test_a_second_dip_after_the_chamber_was_warm_counts_again():
    boiler = _Boiler().settled_burn().run(300, chamber=100).run(60, chamber=150).run(300, chamber=100)

    assert len(boiler.heater.flame_dips) == 2


@pytest.mark.parametrize("interval", [10, 60, 300, 301, 600, COMBUSTION_MAX_GAP_SECONDS])
def test_the_checks_work_at_every_usual_scan_interval(interval):
    heater, now = HeaterHealth(), 0.0
    for _ in range(int(3 * 3600 // interval)):
        heater.update(_pe(chamber=95, pressure=60.0), now)
        now += interval

    assert len(heater.flame_dips) == 1 and len(heater.pressure_shortfalls) == 1


def test_readings_further_apart_than_the_limit_are_not_judged():
    heater, now = HeaterHealth(), 0.0
    for _ in range(40):
        heater.update(_pe(chamber=95, pressure=60.0), now)
        now += COMBUSTION_MAX_GAP_SECONDS + 1

    assert heater.flame_dips == [] and heater.pressure_shortfalls == []


def test_bare_values_are_not_judged():
    """Old firmware sends raw tenths without metadata: 1100 is 110.0 °C, 115 would be 11.5 °C."""
    heater = HeaterHealth()
    for i in range(200):
        heater.update(
            {"L_state": STATE_FULL_BURN, "L_frt_temp_act": 115, "L_lowpressure": 100,
             "L_lowpressure_set": 800, "L_fluegas": 42, "L_modulation": 100},
            i * STEP,
        )

    assert heater.flame_dips == [] and heater.pressure_shortfalls == []
    assert heater.pressure_stuck is None


# ------------------------------------------------------- negative pressure


def test_pressure_wobbling_around_its_set_point_is_normal():
    boiler = _Boiler().settled_burn().run(3600, pressure=78.8)  # 1.2 below, the real minimum seen

    assert boiler.heater.pressure_shortfalls == []


def test_a_shortfall_needs_ninety_seconds():
    boiler = _Boiler().settled_burn().run(60, pressure=70.0).run(120, pressure=80.2)
    assert boiler.heater.pressure_shortfalls == []

    boiler.run(150, pressure=70.0)
    assert len(boiler.heater.pressure_shortfalls) == 1


def test_one_long_shortfall_is_counted_once():
    boiler = _Boiler().settled_burn().run(1800, pressure=70.0)

    assert len(boiler.heater.pressure_shortfalls) == 1


@pytest.mark.parametrize("pressure,count", [(75.9, 1), (76.0, 0), (76.1, 0)])
def test_shortfall_is_five_percent_of_the_set_point(pressure, count):
    boiler = _Boiler().settled_burn().run(300, pressure=pressure, target=80.0)

    assert len(boiler.heater.pressure_shortfalls) == count


def test_three_shortfalls_in_a_week_are_a_notice():
    boiler = _Boiler().settled_burn()
    for _ in range(2):
        boiler.run(300, pressure=70.0).run(300, pressure=80.1)
    assert NEGATIVE_PRESSURE_LOW not in boiler.codes()

    boiler.run(300, pressure=70.0)
    (finding,) = [f for f in boiler.heater.findings() if f["code"] == NEGATIVE_PRESSURE_LOW]
    assert finding["status"] == STATUS_NOTICE and finding["value"] == 3


def test_one_shortfall_with_restarts_inside_is_one_shortfall():
    boiler = _Boiler().settled_burn().run(300, pressure=70.0)
    for _ in range(3):
        boiler = _Boiler(HeaterHealth(boiler.heater.as_dict()), start=boiler.now + 60)
        boiler.run(BURN_SETTLE_SECONDS + 300, pressure=70.0)

    assert len(boiler.heater.pressure_shortfalls) == 1


def test_a_boiler_short_in_every_burn_is_counted_once_per_burn():
    """The fouled boiler: never back in its band, so only the end of the burn can end the event."""
    boiler = _Boiler()
    for burn in range(1, 4):
        boiler.run(BURN_SETTLE_SECONDS + 600, pressure=70.0).run(1800, state=OFF, pressure=50.0, fan=0)
        assert len(boiler.heater.pressure_shortfalls) == burn
    assert NEGATIVE_PRESSURE_LOW in boiler.codes()


def test_a_burn_that_ends_during_a_gap_does_not_end_the_shortfall():
    """Off was only seen after a gap: it may still be the same burn that was counted."""
    boiler = _Boiler().settled_burn().run(300, pressure=70.0)
    boiler.now += 3600
    boiler.run(STEP, state=OFF, pressure=50.0, fan=0)

    assert boiler.heater._deficit_counted is True


def test_a_shortfall_in_the_first_minutes_of_a_burn_is_not_judged():
    boiler = _Boiler().run(BURN_SETTLE_SECONDS - STEP, pressure=60.0)

    assert boiler.heater.pressure_shortfalls == []


def test_a_bare_set_point_is_not_compared():
    """Value with metadata, set point without: no common scale."""
    heater = HeaterHealth()
    for i in range(100):
        reading = _pe(pressure=70.0)
        reading["L_lowpressure_set"] = 800
        heater.update(reading, i * STEP)

    assert heater.pressure_shortfalls == []


def test_low_pressure_while_starting_or_off_is_no_shortfall():
    """The fan spins up and down there: 30 to 70 below the set point is normal."""
    boiler = _Boiler().run(1800, state=STATE_IGNITION, pressure=40.0).run(1800, state=OFF, pressure=50.0, fan=0)

    assert boiler.heater.pressure_shortfalls == []


def test_a_set_point_of_zero_is_ignored():
    boiler = _Boiler().settled_burn().run(600, pressure=-5.0, target=0.0)

    assert boiler.heater.pressure_shortfalls == []


# ------------------------------------------------------------ stuck sensor


def _varied(boiler):
    """A sensor that has been seen moving."""
    boiler.run((PRESSURE_VARIES_AFTER + 5) * STEP)
    assert boiler.heater._pressure_changes == PRESSURE_VARIES_AFTER
    return boiler


def test_a_still_reading_with_the_fan_running_is_a_stuck_sensor():
    boiler = _varied(_Boiler()).run(PRESSURE_STUCK_SECONDS + STEP, pressure=80.0)

    (finding,) = [f for f in boiler.heater.findings() if f["code"] == PRESSURE_SENSOR_STUCK]
    assert finding["status"] == STATUS_NOTICE and finding["value"] == PRESSURE_STUCK_SECONDS // 60


def test_the_stuck_finding_stays_through_the_pause_between_burns():
    """It only clears when the reading moves, so it does not come and go with every burn."""
    boiler = _varied(_Boiler()).run(PRESSURE_STUCK_SECONDS + STEP, pressure=80.0)
    boiler.run(3600, state=OFF, pressure=80.0, fan=0)
    assert PRESSURE_SENSOR_STUCK in boiler.codes()

    boiler.run(120, pressure=80.0)
    assert PRESSURE_SENSOR_STUCK in boiler.codes()
    boiler.run(STEP, pressure=79.9)
    assert PRESSURE_SENSOR_STUCK not in boiler.codes()


def test_the_stuck_finding_survives_a_restart():
    boiler = _varied(_Boiler()).run(PRESSURE_STUCK_SECONDS + STEP, pressure=80.0)
    restored = HeaterHealth(boiler.heater.as_dict())

    assert restored.pressure_stuck == 80.0
    assert restored._pressure_changes == PRESSURE_VARIES_AFTER
    assert PRESSURE_SENSOR_STUCK in [f["code"] for f in restored.findings()]


def test_maintenance_done_clears_the_stuck_finding():
    boiler = _varied(_Boiler()).run(PRESSURE_STUCK_SECONDS + STEP, pressure=80.0)
    boiler.heater.maintenance_done(boiler.now)

    assert boiler.heater.pressure_stuck is None


def test_a_gap_starts_the_still_time_anew():
    boiler = _varied(_Boiler()).run(PRESSURE_STUCK_SECONDS - 60, pressure=80.0)
    boiler.now += 3600
    boiler.run(PRESSURE_STUCK_SECONDS - 60, pressure=80.0)

    assert boiler.heater.pressure_stuck is None


def test_the_stuck_check_needs_no_set_point():
    boiler = _varied(_Boiler())
    for _ in range(int(PRESSURE_STUCK_SECONDS // STEP) + 2):
        reading = _pe(pressure=80.0)
        del reading["L_lowpressure_set"]
        boiler.heater.update(reading, boiler.now)
        boiler.now += STEP

    assert boiler.heater.pressure_stuck == 80.0


@pytest.mark.parametrize("state", [STATE_IGNITION, STATE_FULL_BURN])
def test_stuck_is_watched_while_igniting_and_burning(state):
    boiler = _varied(_Boiler()).run(PRESSURE_STUCK_SECONDS + STEP, state=state, pressure=80.0)

    assert boiler.heater.pressure_stuck == 80.0


def test_stuck_needs_the_full_time():
    boiler = _varied(_Boiler()).run(PRESSURE_STUCK_SECONDS - STEP, pressure=80.0)

    assert boiler.heater.pressure_stuck is None


def test_a_moving_reading_clears_the_finding():
    boiler = _varied(_Boiler()).run(PRESSURE_STUCK_SECONDS + STEP, pressure=80.0)
    assert PRESSURE_SENSOR_STUCK in boiler.codes()

    boiler.run(STEP, pressure=80.3)
    assert PRESSURE_SENSOR_STUCK not in boiler.codes()


def test_a_sensor_never_seen_moving_is_not_called_stuck():
    """A reading with a coarse resolution would stand still for good."""
    boiler = _Boiler().run(4 * PRESSURE_STUCK_SECONDS, pressure=80.0)

    assert boiler.heater.pressure_stuck is None


def test_still_reading_with_the_fan_off_is_normal():
    boiler = _varied(_Boiler()).run(4 * PRESSURE_STUCK_SECONDS, state=OFF, pressure=51.0, fan=0)

    assert boiler.heater.pressure_stuck is None


def test_few_readings_do_not_make_a_stuck_sensor():
    """Polled every five minutes, four equal readings span the time but prove little."""
    boiler = _varied(_Boiler())
    for _ in range(4):
        boiler.heater.update(_pe(pressure=80.0), boiler.now)
        boiler.now += 300

    assert boiler.heater.pressure_stuck is None


# ------------------------------------------------------- state and texts


def test_counts_survive_a_restart_and_maintenance_resets_them():
    boiler = _Boiler().settled_burn().run(300, chamber=95).run(600, chamber=400).run(300, chamber=95)
    boiler.run(300, pressure=70.0)

    restored = HeaterHealth(boiler.heater.as_dict())
    restored.update(_pe(), boiler.now)
    assert restored.flame_dip_count == 2 and restored.pressure_shortfall_count == 1

    restored.maintenance_done(boiler.now)
    assert restored.flame_dip_count == 0 and restored.pressure_shortfall_count == 0


def test_state_stored_by_an_older_version_loads():
    heater = HeaterHealth({"baseline": 40.0, "ignition_failures": [1.0]})

    assert heater.flame_dips == [] and heater.pressure_shortfalls == []
    heater.update(_pe(), 100.0)


@pytest.mark.parametrize("language", sorted(MESSAGES))
def test_messages_in_every_language(language):
    diagnosis = Diagnosis({}, language)
    boiler = _Boiler(diagnosis.heater("pe1")).settled_burn()
    boiler.run(300, chamber=95).run(600, chamber=400).run(300, chamber=95)

    diagnosis._state_texts["pe1"] = ""
    (finding,) = [f for f in diagnosis.findings() if f["code"] == FLAME_UNSTABLE]
    assert "2" in finding["message"] and "120 °C" in finding["message"]
    assert finding["component"] == "pe1"
    assert finding["experimental"] is True
