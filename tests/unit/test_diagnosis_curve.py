"""Tests for the heating-curve analysis of the diagnosis (pure Python)."""

import csv
import glob
import re
from pathlib import Path

import pytest

from custom_components.oekofen_pellematic_compact import diagnosis
from custom_components.oekofen_pellematic_compact.diagnosis import (
    CURVE_DETERMINED,
    CURVE_LEARNING,
    CURVE_UNDETERMINABLE,
    CurveHealth,
    Diagnosis,
    has_curve_inputs,
    seed_curve_from_history,
    source_temperature,
)
from tests.conftest import load_fixture

FIXTURES = Path(__file__).parents[1] / "fixtures"
HOUR = 3600.0


def _flow_set(ambient, room_set, slope=1.0, offset=10.0, flow_max=None, flow_min=None):
    value = room_set + offset + slope * (room_set - ambient)
    if flow_max is not None:
        value = min(value, flow_max)
    if flow_min is not None:
        value = max(value, flow_min)
    return value


def _feed(curve, ambients, hours_each=6, room_set=21.0, surplus=0.0, source_above=None, pump=True, **shape):
    """Hourly samples for each outdoor temperature; the flow sits `surplus` above its set point."""
    for _ in range(hours_each):  # the weather comes mixed, not one temperature after the other
        for ambient in ambients:
            flow_set = _flow_set(ambient, room_set, **shape)
            source = None if source_above is None else flow_set + source_above
            curve.add_sample(HOUR, ambient, room_set, flow_set, flow_set + surplus, source, pump)


WINTER = [-8, -6, -4, -2, 0, 2, 4, 6, 8, 10, 12, 14]


# --- curve ---------------------------------------------------------------


def test_curve_is_recovered_from_the_set_points():
    curve = CurveHealth()
    _feed(curve, WINTER, room_set=21.0)
    _feed(curve, WINTER, room_set=17.0)

    assert curve.curve_status == CURVE_DETERMINED
    assert curve.slope == pytest.approx(1.0, abs=0.01)
    assert curve.offset == pytest.approx(10.0, abs=0.1)
    assert curve.scatter == pytest.approx(0.0, abs=0.05)
    assert curve.flow_at(0) == pytest.approx(17 + 10 + 17, abs=0.3)  # for the last room set seen
    low, high = curve.outdoor_range
    assert low <= -6 and high >= 12


def test_other_slopes_and_offsets_are_recovered_too():
    curve = CurveHealth()
    _feed(curve, WINTER, slope=0.6, offset=4.0)
    assert (curve.slope, curve.offset) == (pytest.approx(0.6, abs=0.01), pytest.approx(4.0, abs=0.2))


def test_curve_keeps_learning_without_enough_data():
    short = CurveHealth()
    _feed(short, WINTER, hours_each=1)  # 12 h in total
    assert short.curve_status == CURVE_LEARNING
    assert short.slope is None and short.offset is None and short.flow_at(0) is None

    narrow = CurveHealth()
    _feed(narrow, [4, 5, 6, 7], hours_each=12)  # 48 h, but only 3 K of weather
    assert narrow.curve_status == CURVE_LEARNING

    few_bins = CurveHealth()
    _feed(few_bins, [-8, 0, 8], hours_each=12)  # wide, but three points only
    assert few_bins.curve_status == CURVE_LEARNING


def test_learning_progress_names_what_is_missing():
    fresh = CurveHealth()
    assert fresh.learn_progress == 0.0 and fresh.classes == 0 and fresh.spread == 0.0

    short = CurveHealth()
    _feed(short, [-8, -6, -4, -2, 0, 2], hours_each=2)  # 12 h over 10 K: time is what is missing
    assert short.classes == 6 and short.spread == pytest.approx(10.0)
    assert short.learn_progress == pytest.approx(100 * short.heating_hours / 24, abs=0.1)
    assert 45 < short.learn_progress < 50

    narrow = CurveHealth()
    _feed(narrow, [4, 5, 6, 7], hours_each=12)  # 48 h, but 2 classes about 2-3 K apart
    assert narrow.classes == 2
    assert narrow.learn_progress == pytest.approx(100 * narrow.spread / 6, abs=0.1)
    assert narrow.learn_progress < 50

    few_bins = CurveHealth()
    _feed(few_bins, [-8, 0, 8], hours_each=12)
    assert few_bins.classes == 3 and few_bins.learn_progress == pytest.approx(75.0)

    done = CurveHealth()
    _feed(done, WINTER)
    assert done.curve_status == CURVE_DETERMINED and done.learn_progress == 100.0


def test_the_minimum_flow_temperature_is_shown_once_recognised():
    curve = CurveHealth()
    curve.add_sample(HOUR, 14.0, 21.0, 40.0, 40.0, None)
    assert curve.min_flow_limit is None  # one kind of weather: could still be the curve
    curve.add_sample(HOUR, 12.5, 21.0, 40.0, 40.0, None)
    assert curve.min_flow_limit == 40.0
    assert CurveHealth(curve.as_dict()).min_flow_limit == 40.0
    assert CurveHealth().min_flow_limit is None


@pytest.mark.parametrize(
    "shape",
    [{"flow_max": 50.0}, {"flow_max": 45.0, "flow_min": 45.0}],
    ids=["clipped at max", "constant"],
)
def test_clipped_curve_is_not_reported(shape):
    curve = CurveHealth()
    _feed(curve, WINTER, **shape)
    assert curve.curve_status == CURVE_UNDETERMINABLE
    assert curve.slope is None
    assert curve.undeterminable_reasons  # the attribute says why


def test_a_curve_cut_off_only_at_the_upper_edge_is_not_reported_either():
    """Two of twelve weather classes clipped: the slope would read 4 % low."""
    curve = CurveHealth()
    _feed(curve, WINTER, flow_max=58.0)
    assert curve.curve_status == CURVE_UNDETERMINABLE
    assert curve.undeterminable_reasons == ("scatter",)  # too few clipped classes to bend the halves


def _learned_share(curve):
    """Heating time that went into the curve, as a share of all heating time."""
    return curve.heating_hours * 3600 / curve._surplus[0]


@pytest.mark.parametrize("flow_min", [40.0, 45.0, 48.0])
def test_set_points_at_the_minimum_flow_temperature_are_left_out(flow_min):
    """In mild weather the set point stays at the limit: the rest still is the curve."""
    curve = CurveHealth()
    _feed(curve, WINTER, flow_min=flow_min)
    assert curve.curve_status == CURVE_DETERMINED
    assert curve.slope == pytest.approx(1.0, abs=0.01)
    assert curve.offset == pytest.approx(10.0, abs=0.2)


def test_the_limit_is_still_known_after_a_restart():
    curve = CurveHealth()
    _feed(curve, WINTER, flow_min=45.0)
    restored = CurveHealth(curve.as_dict())
    hours = restored.heating_hours
    restored.add_sample(HOUR, 13.0, 21.0, 45.0, 45.0, None)
    assert restored.heating_hours == pytest.approx(hours)  # nothing added


def test_what_was_learned_at_the_limit_is_taken_back_once_it_shows():
    """Hours of still weather at the limit look like the curve at first."""
    curve = CurveHealth()
    for ambient in [14.0, 14.2] * 5:
        curve.add_sample(HOUR, ambient, 21.0, 40.0, 40.0, None)
    assert curve.heating_hours == pytest.approx(10, abs=0.3)
    curve = CurveHealth(curve.as_dict())  # a restart in between does not lose track of them
    curve.add_sample(HOUR, 12.5, 21.0, 40.0, 40.0, None)  # the same set point in other weather
    assert curve.heating_hours == pytest.approx(0, abs=0.01)
    curve.add_sample(HOUR, 14.0, 21.0, 40.0, 40.0, None)
    assert curve.heating_hours == pytest.approx(0, abs=0.01)


def test_a_lower_set_point_shows_that_the_lowest_one_was_no_limit():
    curve = CurveHealth()
    for ambient in [14.0, 14.2] * 5:
        curve.add_sample(HOUR, ambient, 21.0, 40.0, 40.0, None)
    curve.add_sample(HOUR, 16.0, 21.0, 36.0, 36.0, None)
    curve.add_sample(HOUR, 12.5, 21.0, 40.0, 40.0, None)  # no limit: nothing is taken back
    assert curve.heating_hours == pytest.approx(12, abs=0.3)


def test_an_unlimited_curve_loses_nothing():
    """Its lowest set point comes with one kind of weather only, also when the weather drifts."""
    curve = CurveHealth()
    _feed(curve, WINTER)
    assert _learned_share(curve) == pytest.approx(1.0)
    assert curve.outdoor_range[1] == pytest.approx(14.0)

    drifting = CurveHealth()
    for step in range(600):  # 0.1 K steps up and down between -8 and 14 degrees
        ambient = -8 + abs(step % 440 - 220) / 10
        drifting.add_sample(HOUR / 4, ambient, 21.0, round(_flow_set(ambient, 21.0), 1), 50.0, None)
    assert _learned_share(drifting) == pytest.approx(1.0)
    assert drifting.slope == pytest.approx(1.0, abs=0.01)


def test_a_circuit_mostly_at_its_limit_has_no_curve_to_read():
    curve = CurveHealth()
    _feed(curve, [6, 8, 10, 12, 14], flow_min=60.0)
    assert curve.curve_status == CURVE_UNDETERMINABLE
    assert curve.undeterminable_reasons == ("min_flow",)


def test_a_limit_raised_on_the_controller_starts_the_curve_over():
    """Until the old limit is forgotten, readings at the new one pass for the curve."""
    curve = CurveHealth()
    _feed(curve, WINTER, flow_min=40.0)
    assert curve.slope == pytest.approx(1.0, abs=0.01)
    statuses = set()
    for _ in range(40):  # the same weather goes on, the limit now is 46
        _feed(curve, WINTER, hours_each=1, flow_min=46.0)
        if curve.slope is not None:
            statuses.add(round(curve.slope, 2))
    assert curve.curve_status == CURVE_DETERMINED
    assert curve.slope == pytest.approx(1.0, abs=0.01)
    assert all(slope == pytest.approx(1.0, abs=0.02) for slope in statuses)


def test_a_lowest_set_point_that_merely_came_twice_is_no_limit_to_have_been_raised():
    """With a room sensor the same lowest value can come in different weather by chance."""
    curve = CurveHealth()
    _feed(curve, WINTER)
    for ambient in (15.0, 15.6):
        curve.add_sample(60.0, ambient, 21.0, 36.0, 36.0, None)
    _feed(curve, [-8, -6, -4, -2, 0, 2], hours_each=60)  # 15 days: that value is forgotten
    hours = curve.heating_hours
    for ambient in (15.0, 15.6):
        curve.add_sample(60.0, ambient, 21.0, 37.0, 37.0, None)
    assert curve.heating_hours == pytest.approx(hours, abs=1)
    assert curve.slope == pytest.approx(1.0, abs=0.01)


def test_the_same_limit_found_again_after_a_cold_spell_keeps_the_curve():
    curve = CurveHealth()
    _feed(curve, WINTER, flow_min=40.0)
    _feed(curve, [-8, -6, -4, -2, 0, 2], hours_each=60)  # 15 days of heating far above it
    hours = curve.heating_hours
    _feed(curve, WINTER, hours_each=2, flow_min=40.0)
    assert curve.heating_hours > hours * 0.9
    assert curve.slope == pytest.approx(1.0, abs=0.01)


def test_state_stored_before_limits_were_known_starts_over_unless_it_was_determined():
    clipped = CurveHealth()
    _feed(clipped, WINTER, flow_max=50.0)
    clipped.history_checked = True
    stored = clipped.as_dict()
    del stored["version"], stored["floor"]
    restored = CurveHealth(stored)
    assert "version" not in restored.as_dict()  # a restart before the first reading asks again
    restored.update(_hk_reading(0), 0.0, 62.0, 0.0)
    assert restored.history_checked is False
    assert restored.curve_status == CURVE_LEARNING
    again = CurveHealth({**restored.as_dict(), "history_checked": True})
    again.update(_hk_reading(0), 0.0, 62.0, 0.0)
    assert again.history_checked is True  # only once

    fine = CurveHealth()
    _feed(fine, WINTER)
    fine.history_checked = True
    stored = fine.as_dict()
    del stored["version"], stored["floor"]
    restored = CurveHealth(stored)
    restored.update(_hk_reading(0), 0.0, 62.0, 0.0)
    assert restored.history_checked is True
    assert restored.slope == pytest.approx(1.0, abs=0.01)


def test_a_curve_that_rests_on_the_configured_room_influence_survives_the_update():
    """The configured influence only arrives with the first reading."""
    curve = CurveHealth()
    hk = {**_hk_reading(205), "L_cfg_room_influence": {"val": 5, "factor": 1}}
    curve.update(hk, 0.0, 62.0, 0.0)
    _feed_with_room(curve, deviations=[x / 8 for x in WINTER])  # follows the weather: not separable
    assert curve.curve_status == CURVE_DETERMINED
    stored = {**curve.as_dict(), "history_checked": True}
    del stored["version"]
    restored = CurveHealth(stored)
    restored.update(hk, 0.0, 62.0, 0.0)
    assert restored.history_checked is True
    assert restored.curve_status == CURVE_DETERMINED


def test_a_limit_outside_the_weather_seen_does_not_disturb():
    curve = CurveHealth()
    _feed(curve, WINTER, flow_max=60.0, flow_min=38.0)
    assert curve.curve_status == CURVE_DETERMINED
    assert curve.slope == pytest.approx(1.0, abs=0.01)


def test_samples_outside_heating_are_ignored():
    curve = CurveHealth()
    _feed(curve, WINTER, room_set=12.0)  # frost protection level
    assert curve.heating_hours == 0
    for pump in (False, 0, "false", "0", {"val": "false"}, {"val": 0}):
        assert curve.add_sample(HOUR, 0, 21, 52, 52, None, pump) is False
    assert curve.add_sample(HOUR, 0, 21, 18, 18, None, True) is False  # flow set below 20
    assert curve.add_sample(HOUR, 30, 24, 22, 22, None, True) is False  # cooling: flow set below room set
    assert curve.add_sample(HOUR, None, 21, 52, 52, None, True) is False
    assert curve.heating_hours == 0


@pytest.mark.parametrize(
    "pump", [True, 1, "1", "true", "True", {"val": "true"}, {"val": 1}, {"val": "1"}, None, -32768, {"val": 32767}]
)
def test_every_pump_shape_of_the_api_counts(pump):
    curve = CurveHealth()
    assert curve.add_sample(HOUR, 0, 21, 52, 52, None, pump) is True


def test_a_changed_curve_takes_over():
    """Changed on the controller: start over rather than show a blend of old and new."""
    curve = CurveHealth()
    _feed(curve, WINTER, hours_each=30)
    _feed(curve, [0], hours_each=12, slope=1.4)  # half a day on the new curve
    assert curve.curve_status == CURVE_LEARNING
    assert curve.slope is None
    _feed(curve, WINTER, hours_each=4, slope=1.4)
    assert curve.curve_status == CURVE_DETERMINED
    assert curve.slope == pytest.approx(1.4, abs=0.02)


def _noisy_circuit(curve, hours_each, noise, offset=10.0):
    """A circuit whose readings sit `noise` K above and below the curve in turn."""
    for index in range(hours_each * len(WINTER)):
        ambient = WINTER[index % len(WINTER)]
        flow_set = _flow_set(ambient, 21.0, offset=offset) + (noise if index % 2 else -noise)
        curve.add_sample(HOUR, ambient, 21.0, flow_set, flow_set, None)


def test_what_counts_as_a_changed_curve_follows_the_scatter_of_the_readings():
    exact, noisy = CurveHealth(), CurveHealth()
    _feed(exact, WINTER, hours_each=30)
    _noisy_circuit(noisy, 30, 0.2)
    assert noisy.scatter == pytest.approx(0.2, abs=0.02)
    for curve in (exact, noisy):  # the base point goes up by 0.45 K
        hours = curve.heating_hours
        _noisy_circuit(curve, 3, 0.2 if curve is noisy else 0.0, offset=10.45)
        curve.restarted = curve.heating_hours < hours / 2
    assert exact.restarted  # 0.45 K is far from a curve the readings sat on exactly
    assert not noisy.restarted  # but within three times a scatter of 0.2 K
    _noisy_circuit(noisy, 3, 0.2, offset=11.5)
    assert noisy.heating_hours < 36  # 1 K more is not: only hours after the restart are left


def test_readings_scattering_more_than_a_controller_does_give_no_curve():
    """Controllers sit within 0.1 K of their curve; two curves blended scatter by 0.34 K and more."""
    curve = CurveHealth()
    _noisy_circuit(curve, 6, 0.3)
    assert curve.curve_status == CURVE_UNDETERMINABLE
    assert curve.undeterminable_reasons == ("scatter",)


def test_state_of_this_version_is_kept_whatever_its_status():
    unclear = CurveHealth()
    _noisy_circuit(unclear, 6, 0.35)
    unclear.history_checked = True
    restored = CurveHealth(unclear.as_dict())
    restored.update(_hk_reading(0), 0.0, 62.0, 0.0)
    assert restored.heating_hours == pytest.approx(unclear.heating_hours)
    assert restored.history_checked is True


def test_the_yardstick_for_a_change_survives_a_restart_of_home_assistant():
    curve = CurveHealth()
    _feed(curve, WINTER, hours_each=30)
    curve.add_sample(HOUR, 0.0, 21.0, _flow_set(0.0, 21.0) + 0.5, 50.0, None)  # widens the fit a little
    restored = CurveHealth(curve.as_dict())
    assert restored._reference == pytest.approx(curve._reference, abs=1e-3)
    assert restored._reference[3] < 0.01  # still the scatter before that reading


def test_readings_a_little_off_the_curve_are_learned_and_those_far_off_are_not():
    curve = CurveHealth()
    _feed(curve, WINTER, hours_each=30)
    hours = curve.heating_hours
    curve.add_sample(HOUR, 0.0, 21.0, _flow_set(0.0, 21.0) + 0.5, 50.0, None)
    assert curve.heating_hours > hours  # within twice the limit of 0.3 K
    hours = curve.heating_hours
    curve.add_sample(HOUR, 0.0, 21.0, _flow_set(0.0, 21.0) + 0.7, 50.0, None)
    assert curve.heating_hours == pytest.approx(hours)  # beyond it


def test_watching_for_a_change_goes_on_after_a_restart_of_home_assistant():
    curve = CurveHealth()
    _feed(curve, WINTER, hours_each=30)
    for _ in range(3):  # restarted three times while the new curve shows
        curve = CurveHealth(curve.as_dict())
        _feed(curve, [0], hours_each=4, slope=1.4)
    assert curve.curve_status == CURVE_LEARNING
    assert curve.heating_hours < 4


def test_a_curve_changed_within_the_history_starts_over_there():
    """Hourly statistics of 30 days on curve 1.0 and 10 days on curve 1.3."""
    rows = {key: [] for key in ("ambient", "room_set", "flow_set", "flow_act")}
    for hour in range(40 * 24):
        ambient = WINTER[hour % len(WINTER)]
        flow_set = _flow_set(ambient, 21.0, slope=1.0 if hour < 30 * 24 else 1.3)
        for key, value in (("ambient", ambient), ("room_set", 21.0), ("flow_set", flow_set), ("flow_act", flow_set)):
            rows[key].append((hour * HOUR, value))
    curve = CurveHealth()
    seed_curve_from_history(curve, rows)
    assert curve.curve_status == CURVE_DETERMINED
    assert curve.slope == pytest.approx(1.3, abs=0.01)
    assert curve.scatter < 0.05


def test_history_that_fits_no_single_curve_is_not_kept():
    """Changed from 1.5 to 1.2 after too few hours to tell where: live readings are quicker."""
    rows = {key: [] for key in ("ambient", "room_set", "flow_set", "flow_act")}
    for hour in range(48):
        ambient = [8, 9, 10, 11][hour % 4]
        flow_set = _flow_set(ambient, 21.0, slope=1.5, offset=-2.5) if hour < 20 else _flow_set(ambient, 21.0, 1.2, -1.0)
        for key, value in (("ambient", ambient), ("room_set", 21.0), ("flow_set", flow_set), ("flow_act", flow_set)):
            rows[key].append((hour * HOUR, value))
    curve = CurveHealth()
    assert seed_curve_from_history(curve, rows) == 0
    assert curve.heating_hours == 0
    assert curve.fits_one_curve()

    one = {key: values[20:] for key, values in rows.items()}
    assert seed_curve_from_history(curve, one) == 26
    assert curve.heating_hours > 20


def test_a_blend_of_two_curves_stored_by_an_older_version_starts_over():
    """v4.6.2 kept learning across a change from 1.5 to 1.2 and stored the mix."""
    blend = CurveHealth()
    for _ in range(4):  # taken in turns, so that today's version does not notice the change either
        _feed(blend, WINTER, hours_each=1, slope=1.5, offset=-2.5)
        _feed(blend, WINTER, hours_each=1, slope=1.2, offset=-1.0)
    assert blend.curve_status == CURVE_UNDETERMINABLE  # scatters far more than a controller does
    stored = {**blend.as_dict(), "history_checked": True}
    del stored["version"], stored["reference"], stored["drift"]
    restored = CurveHealth(stored)
    restored.update(_hk_reading(0), 0.0, 62.0, 0.0)
    assert restored.heating_hours == 0
    assert restored.history_checked is True  # the history holds the same blend: live readings are quicker


def test_the_base_point_is_the_one_shown_on_the_controller():
    """Flow set point at 15 °C outdoors for a room set point of 20 °C."""
    for slope, offset, base_point in ((1.0, 10.0, 35.0), (1.2, -1.0, 25.0), (1.5, -2.5, 25.0)):
        curve = CurveHealth()
        _feed(curve, WINTER, slope=slope, offset=offset)
        assert curve.base_point == pytest.approx(base_point, abs=0.1)
    assert CurveHealth().base_point is None


def test_a_changed_curve_starts_as_learning_also_where_a_limit_is_known():
    curve = CurveHealth()
    _feed(curve, WINTER, hours_each=30, flow_min=45.0)  # days at the limit behind it
    _feed(curve, [0], hours_each=12, slope=1.4)
    assert curve.curve_status == CURVE_LEARNING


@pytest.mark.parametrize(("off", "hours"), [(10, 2), (7, 3), (5, 5)])
def test_a_few_stray_hours_neither_restart_nor_disturb_the_learning(off, hours):
    """A boost or a manual override for an evening."""
    curve = CurveHealth()
    _feed(curve, WINTER, hours_each=30)
    learned = curve.heating_hours
    for _ in range(hours):
        curve.add_sample(HOUR, 0.0, 21.0, 52.0 + off, 52.0 + off, None, True)
    assert curve.heating_hours == pytest.approx(learned, rel=0.02)  # still there, and not added to
    assert curve.curve_status == CURVE_DETERMINED
    assert curve.slope == pytest.approx(1.0, abs=0.01)
    assert curve.scatter < 0.1


def test_a_restart_keeps_what_is_known_about_the_circuit_and_learns_from_scratch():
    curve = CurveHealth()
    _feed(curve, WINTER, hours_each=30, surplus=9.0, source_above=10.0)
    assert curve.circuit_type == "unmixed"
    _feed(curve, [0], hours_each=12, slope=1.4, surplus=9.0, source_above=10.0)  # the curve was changed
    assert curve.curve_status == CURVE_LEARNING
    assert curve.heating_hours < 4  # only what came after the change was noticed
    assert curve.circuit_type == "unmixed"
    assert curve.flow_surplus == pytest.approx(9.0, abs=0.1)
    _feed(curve, WINTER[:4], hours_each=2, slope=1.4)  # enough classes, but far from a day of heating
    assert curve.curve_status == CURVE_LEARNING
    _feed(curve, WINTER, hours_each=2, slope=1.4)
    assert curve.curve_status == CURVE_DETERMINED
    assert curve.slope == pytest.approx(1.4, abs=0.02)


def test_update_reads_the_api_shape_and_weights_by_time():
    def hk(flow_set, pump="true"):
        return {
            "L_flowtemp_set": {"val": str(int(flow_set * 10)), "factor": 0.1},
            "L_flowtemp_act": {"val": str(int(flow_set * 10) + 50), "factor": 0.1},
            "L_roomtemp_set": {"val": "210", "factor": 0.1},
            "L_pump": {"val": pump},
        }

    curve = CurveHealth()
    curve.update(hk(52), 0.0, None, 0.0)
    assert curve.heating_hours == 0  # first poll has no duration yet
    curve.update(hk(52), 0.0, None, 30.0)
    assert curve.heating_hours == pytest.approx(30 / 3600)
    curve.update(hk(52), 0.0, None, 30.0 + 7200)  # a polling gap is capped
    assert curve.heating_hours == pytest.approx(330 / 3600, rel=0.01)


def test_state_survives_a_restart():
    curve = CurveHealth()
    _feed(curve, WINTER, surplus=6.0, source_above=10.0)
    curve.history_checked = True
    restored = CurveHealth(curve.as_dict())
    assert restored.curve_status == CURVE_DETERMINED
    assert restored.slope == pytest.approx(curve.slope)
    assert restored.circuit_type == curve.circuit_type == "unmixed"
    assert restored.flow_surplus == pytest.approx(curve.flow_surplus)
    assert restored.history_checked is True
    assert restored.flow_at(0) == pytest.approx(curve.flow_at(0))


# --- circuit type and surplus ---------------------------------------------


def test_flow_following_a_hot_source_is_unmixed():
    curve = CurveHealth()
    _feed(curve, [0, 2], hours_each=6, surplus=9.0, source_above=10.0)  # 12 hot hours
    assert curve.circuit_type == "unknown"
    _feed(curve, [0, 2], hours_each=7, surplus=9.0, source_above=10.0)  # the hours fade, so a few more
    assert curve.circuit_type == "unmixed"
    assert curve.circuit_type_source == "learned"
    assert curve.hot_source_hours == pytest.approx(25, abs=1)
    assert curve.surplus_with_hot_source == pytest.approx(9.0, abs=0.1)


def test_flow_held_at_its_set_point_below_a_hot_source_is_mixed():
    curve = CurveHealth()
    _feed(curve, WINTER, surplus=0.5, source_above=15.0)
    assert curve.circuit_type == "mixed"


def test_circuit_type_stays_unknown_when_the_evidence_is_unclear():
    between = CurveHealth()
    _feed(between, WINTER, surplus=3.5, source_above=15.0)
    assert between.circuit_type == "unknown"

    never_hot = CurveHealth()
    _feed(never_hot, WINTER, surplus=1.0, source_above=3.0)  # source close to the set point
    assert never_hot.circuit_type == "unknown"
    assert never_hot.hot_source_hours == 0

    no_source = CurveHealth()
    _feed(no_source, WINTER, surplus=6.0)
    assert no_source.circuit_type == "unknown"
    assert no_source.circuit_type_source is None


def test_flow_far_below_its_set_point_is_not_a_mixer():
    """A stopped pump or a fault under a hot buffer must not read as "mixed"."""
    curve = CurveHealth()
    _feed(curve, WINTER, surplus=-12.0, source_above=10.0)
    assert curve.circuit_type == "unknown"


def test_configuration_values_follow_the_response():
    curve = CurveHealth()
    hk = {
        "L_flowtemp_set": {"val": 520, "factor": 0.1},
        "L_flowtemp_act": {"val": 520, "factor": 0.1},
        "L_roomtemp_set": {"val": 210, "factor": 0.1},
        "L_cfg_mixer": {"val": "1", "format": "0:direkt|1:gemischt"},
        "L_cfg_curve_slope": {"val": "12", "factor": "0.1"},
    }
    curve.update(hk, 0.0, None, 0.0)
    assert (curve.circuit_type, curve.configured_slope) == ("mixed", pytest.approx(1.2))
    del hk["L_cfg_mixer"], hk["L_cfg_curve_slope"]
    curve.update(hk, 0.0, None, 30.0)
    assert (curve.circuit_type, curve.circuit_type_source, curve.configured_slope) == ("unknown", None, None)


@pytest.mark.parametrize(("raw", "expected"), [(1, "mixed"), (0, "unmixed")])
def test_configured_mixer_decides_at_once(raw, expected):
    curve = CurveHealth()
    hk = {
        "L_flowtemp_set": {"val": 520, "factor": 0.1},
        "L_flowtemp_act": {"val": 600, "factor": 0.1},
        "L_roomtemp_set": {"val": 210, "factor": 0.1},
        "L_pump": {"val": 1},
        "L_cfg_mixer": {"val": raw, "format": "0:direkt|1:gemischt"},
        "L_cfg_curve_slope": {"val": 12, "factor": 0.1},
    }
    curve.update(hk, 0.0, 70.0, 0.0)
    assert (curve.circuit_type, curve.circuit_type_source) == (expected, "config")
    assert curve.configured_slope == pytest.approx(1.2)


def test_flow_surplus_needs_a_day_of_heating():
    curve = CurveHealth()
    _feed(curve, [0], hours_each=23, surplus=5.2)
    assert curve.flow_surplus is None
    _feed(curve, [0], hours_each=2, surplus=5.2)
    assert curve.flow_surplus == pytest.approx(5.2, abs=0.05)


def _temp(value):
    return {"val": str(int(value * 10)), "factor": 0.1, "unit": "°C"}


def test_source_is_the_coolest_buffer_when_there_is_one():
    data = {
        "pu1": {"L_tpo_act": _temp(50)},
        "pu2": {"L_tpo_act": _temp(62)},
        "pe1": {"L_temp_act": _temp(75)},
        "wp1": {"L_temp_flow_is": _temp(40)},
    }
    assert source_temperature(data) == pytest.approx(50)
    assert source_temperature({"pu1": {"L_tpo_act": _temp(50)}, "pe1": {"L_temp_act": _temp(75)}}) == pytest.approx(50)


def test_source_without_a_buffer_is_the_coolest_generator():
    assert source_temperature({"pe1": {"L_temp_act": _temp(70)}}) == pytest.approx(70)
    assert source_temperature(
        {"pe1": {"L_temp_act": _temp(70)}, "wp1": {"L_temp_flow_is": _temp(38)}}
    ) == pytest.approx(38)
    assert source_temperature({"hk1": {}, "system": {}}) is None


def test_source_ignores_bare_values_and_a_buffer_without_reading():
    assert source_temperature({"pu1": {"L_tpo_act": 713}, "pe1": {"L_temp_act": _temp(70)}}) is None
    assert source_temperature({"pe1": {"L_temp_act": 650}}) is None


# --- wiring into Diagnosis -------------------------------------------------


def _has_metadata_everywhere(data):
    ambient = (data.get("system") or {}).get("L_ambient")
    return isinstance(ambient, dict)


def test_every_fixture_runs_and_bare_value_firmware_learns_nothing():
    bare = []
    for path in sorted(glob.glob(str(FIXTURES / "*.json"))):
        data = load_fixture(Path(path).name)
        diagnosis = Diagnosis(language="en")
        diagnosis.update(data, 0.0, "t0")
        diagnosis.update(data, 30.0, "t1")
        Diagnosis(diagnosis.as_dict(), "en")  # what was stored loads again
        if not _has_metadata_everywhere(data):
            bare.append(Path(path).name)
            assert diagnosis.curves == {}, path
        else:
            circuits = {name for name in data if re.fullmatch(r"hk\d+", name)}
            assert set(diagnosis.curves) == circuits, path  # every circuit of modern firmware is followed
    assert "api_response_base_srqu.json" in bare and "api_response_green_kn.json" in bare


def test_fixture_with_configuration_values():
    data = load_fixture("api_response_v402b_jsonprops.json")
    diagnosis = Diagnosis(language="en")
    diagnosis.update(data, 0.0, "t0")
    curve = diagnosis.curves["hk1"]
    assert (curve.circuit_type, curve.circuit_type_source) == ("mixed", "config")
    assert curve.configured_slope == pytest.approx(1.0)


def test_component_order_in_the_response_does_not_matter():
    data = load_fixture("api_response_ext_zx.json")
    assert has_curve_inputs(data["hk1"], data["system"])
    reordered = {key: data[key] for key in reversed(list(data))}
    first, second = Diagnosis(language="en"), Diagnosis(language="en")
    for now in (0.0, 30.0, 60.0):
        first.update(data, now, "t")
        second.update(reordered, now, "t")
    assert first.as_dict()["curves"] == second.as_dict()["curves"]
    assert first.curves["hk1"].heating_hours > 0


def test_stored_state_from_before_the_feature_loads():
    old = Diagnosis(language="en").as_dict()
    del old["curves"]
    assert Diagnosis(old, "en").curves == {}


def test_curve_inputs_need_metadata():
    hk = {"L_flowtemp_set": _temp(50), "L_flowtemp_act": _temp(50), "L_roomtemp_set": _temp(21)}
    system = {"L_ambient": _temp(3)}
    assert has_curve_inputs(hk, system)
    assert not has_curve_inputs(dict(hk, L_flowtemp_set=500), system)
    assert not has_curve_inputs({k: v for k, v in hk.items() if k != "L_roomtemp_set"}, system)
    assert not has_curve_inputs(hk, {"L_ambient": 30})
    assert not has_curve_inputs(hk, None)


# --- seeding from the recorder's hourly statistics ---------------------------


def _history(flow_max=None):
    rows = {key: [] for key in ("ambient", "room_set", "flow_set", "flow_act", "source")}
    with open(FIXTURES / "history_hk_unmixed_2025_26.csv", newline="") as handle:
        for line in csv.DictReader(handle):
            from datetime import datetime, timezone

            start = datetime.strptime(line["hour_start_utc"], "%Y-%m-%dT%H:%MZ").replace(tzinfo=timezone.utc).timestamp()
            flow_set = float(line["flow_set"])
            rows["ambient"].append((start, float(line["ambient"])))
            rows["room_set"].append((start, float(line["room_set"])))
            rows["flow_set"].append((start, min(flow_set, flow_max) if flow_max else flow_set))
            rows["flow_act"].append((start, float(line["flow_act"])))
            if line["buffer_top"]:
                rows["source"].append((start, float(line["buffer_top"])))
    return rows


def test_a_real_heating_season_gives_the_curve_of_the_controller():
    """Unmixed circuit; the controller shows heating curve 1.0, mixer "direkt"."""
    curve = CurveHealth()
    used = seed_curve_from_history(curve, _history())

    assert used > 2000
    assert curve.curve_status == CURVE_DETERMINED
    assert curve.slope == pytest.approx(1.0, abs=0.03)
    assert curve.offset == pytest.approx(10.0, abs=0.3)
    assert curve.circuit_type == "unmixed"
    assert 4 <= curve.flow_surplus <= 7


def test_the_same_season_with_a_clipped_set_point_is_not_reported():
    curve = CurveHealth()
    assert seed_curve_from_history(curve, _history(flow_max=50.0)) == 0  # fits no single curve: not kept
    assert curve.slope is None


def test_an_hour_that_touched_the_limit_is_left_out_of_the_seeding():
    """The hourly mean lies above the limit, the hour's lowest set point on it."""
    hours = [(i * HOUR, ambient) for i, ambient in enumerate(a for _ in range(6) for a in WINTER)]
    rows = {key: [] for key in ("ambient", "room_set", "flow_set", "flow_act", "flow_set_min")}
    for start, ambient in hours:
        limited = _flow_set(ambient, 21.0, flow_min=42.0)
        half = _flow_set(ambient + 4, 21.0, flow_min=42.0)  # the hour began warmer
        rows["ambient"].append((start, ambient + 2))
        rows["room_set"].append((start, 21.0))
        rows["flow_set"].append((start, (limited + half) / 2))
        rows["flow_act"].append((start, limited))
        rows["flow_set_min"].append((start, min(limited, half)))
    with_minimum = CurveHealth()
    seed_curve_from_history(with_minimum, rows)
    assert with_minimum.curve_status == CURVE_DETERMINED
    assert with_minimum.slope == pytest.approx(1.0, abs=0.01)

    del rows["flow_set_min"]
    without = CurveHealth()
    seed_curve_from_history(without, rows)
    assert without.slope is None or without.slope < 0.97


def test_an_hour_in_which_the_circuit_was_partly_off_is_no_limit():
    hours = [(i * HOUR, ambient) for i, ambient in enumerate(a for _ in range(6) for a in WINTER)]
    rows = {key: [] for key in ("ambient", "room_set", "flow_set", "flow_act", "flow_set_min")}
    for index, (start, ambient) in enumerate(hours):
        flow_set = _flow_set(ambient, 21.0, flow_min=42.0)
        rows["ambient"].append((start, ambient))
        rows["room_set"].append((start, 21.0))
        rows["flow_set"].append((start, flow_set))
        rows["flow_act"].append((start, flow_set))
        rows["flow_set_min"].append((start, 8.0 if index % 10 == 3 else flow_set))
    curve = CurveHealth()
    used = seed_curve_from_history(curve, rows)
    assert used < len(hours) - 2 - 6
    assert curve.curve_status == CURVE_DETERMINED
    assert curve.slope == pytest.approx(1.0, abs=0.01)


def _minutes_of_a_mixed_circuit_with_room_sensor():
    from datetime import datetime, timezone

    with open(FIXTURES / "history_hk_mixed_room_2026_11.csv", newline="") as handle:
        for line in csv.DictReader(handle):
            start = datetime.strptime(line["minute_start_utc"], "%Y-%m-%dT%H:%MZ").replace(tzinfo=timezone.utc)
            yield start.timestamp(), {key: float(value) for key, value in line.items() if key != "minute_start_utc"}


CURVE_CHANGED = 1795564800.0  # 2026-11-25 00:00 UTC: the day before, the owner went from curve 1.5 to 1.2


def _replay_the_mixed_circuit(since=0.0, until=float("inf")):
    curve, seen = CurveHealth(), []
    for start, row in _minutes_of_a_mixed_circuit_with_room_sensor():
        if since <= start < until:
            curve.add_sample(
                60.0, row["ambient"], row["room_set"], row["flow_set"], row["flow_act"], None, None, row["room_act"]
            )
            seen.append((start, curve.curve_status, curve.slope))
    return curve, seen


def test_two_real_weeks_with_room_sensor_and_minimum_flow_temperature():
    """Mixed circuit, room influence on, base point 25 °C, minimum flow temperature 20 °C.

    The controller was set to curve 1.5; on 24 November the owner changed it to 1.2.
    A fifth of the heating time the set point sits at the limit.
    """
    at_limit = sum(row["flow_set"] <= 20.0 for _, row in _minutes_of_a_mixed_circuit_with_room_sensor())
    assert at_limit > 1500

    before, _ = _replay_the_mixed_circuit(until=CURVE_CHANGED - 86400)
    assert before.curve_status == CURVE_DETERMINED
    assert before.slope == pytest.approx(1.5, abs=0.02)
    assert before.base_point == pytest.approx(25.0, abs=0.2)
    assert before.room_influence == pytest.approx(6.0, abs=0.2)
    assert before.scatter < 0.1
    assert before.flow_surplus == pytest.approx(0.0, abs=0.5)  # a mixer holds the flow at its set point
    assert 1 - _learned_share(before) == pytest.approx(0.19, abs=0.05)

    after, _ = _replay_the_mixed_circuit(since=CURVE_CHANGED)
    assert after.curve_status == CURVE_DETERMINED
    assert after.slope == pytest.approx(1.2, abs=0.02)
    assert after.base_point == pytest.approx(25.0, abs=0.2)
    assert after.room_influence == pytest.approx(6.0, abs=0.2)


def test_the_curve_change_in_those_two_weeks_is_noticed_and_never_shown_as_a_blend():
    """From 1.5 to 1.2 the set points move by 0.6 to 1.5 K only."""
    curve, seen = _replay_the_mixed_circuit()
    slopes = [slope for _, _, slope in seen if slope is not None]
    assert min(slopes) > 1.47 and max(slopes) < 1.52
    restarted = next(start for start, status, _ in seen if start > CURVE_CHANGED - 86400 and status == CURVE_LEARNING)
    assert restarted < CURVE_CHANGED + 86400  # the day after the change
    assert curve.curve_status == CURVE_LEARNING  # the export ends 14 h of heating later


def test_hours_next_to_a_gap_or_a_set_point_change_are_skipped():
    def rows(room_sets, starts=None):
        starts = starts or [i * HOUR for i in range(len(room_sets))]
        return {
            "ambient": [(t, 0.0) for t in starts],
            "room_set": list(zip(starts, room_sets)),
            "flow_set": [(t, _flow_set(0.0, r)) for t, r in zip(starts, room_sets)],
            "flow_act": [(t, _flow_set(0.0, r)) for t, r in zip(starts, room_sets)],
        }

    assert seed_curve_from_history(CurveHealth(), rows([21, 21, 21, 21, 21])) == 3  # the two ends lack a neighbour
    assert seed_curve_from_history(CurveHealth(), rows([21, 21, 21, 17, 17, 17])) == 2
    gap = [0, HOUR, 2 * HOUR, 5 * HOUR, 6 * HOUR, 7 * HOUR]
    assert seed_curve_from_history(CurveHealth(), rows([21] * 6, gap)) == 2
    assert seed_curve_from_history(CurveHealth(), {"ambient": [], "room_set": [], "flow_set": [], "flow_act": []}) == 0


# --- room influence (installations with an Ökofen room sensor) ---------------


def _feed_with_room(curve, slope=1.2, offset=3.0, influence=5.0, room_set=21.0, deviations=None, hours_each=4):
    """The controller raises the flow set by `influence` K per K the room is below its set point."""
    deviations = deviations or [-0.6, -0.2, 0.1, 0.4, 0.8, 0.3, -0.4, 0.0, 0.5, -0.1, 0.2, -0.3]
    for index, ambient in enumerate(WINTER):
        for hour in range(hours_each):
            deviation = deviations[(index + 3 * hour) % len(deviations)]  # room set - room actual
            flow_set = room_set + offset + slope * (room_set - ambient) + influence * deviation
            curve.add_sample(HOUR, ambient, room_set, flow_set, flow_set, None, True, room_set - deviation)


def test_room_influence_is_separated_from_the_curve():
    """Reference: an installation set to slope 1.2 and room influence 5."""
    curve = CurveHealth()
    _feed_with_room(curve)
    assert curve.curve_status == CURVE_DETERMINED
    assert curve.slope == pytest.approx(1.2, abs=0.02)
    assert curve.offset == pytest.approx(3.0, abs=0.3)
    assert curve.room_influence == pytest.approx(5.0, abs=0.2)
    # The curve itself, i.e. with the room exactly at its set point:
    assert curve.flow_at(0) == pytest.approx(21 + 3 + 1.2 * 21, abs=0.5)


def test_readings_scattered_by_something_the_model_lacks_are_not_reported():
    """Room influence without a room reading: the class means still fit, the single readings do not."""
    curve = CurveHealth()
    for index, ambient in enumerate(WINTER):
        for hour in range(4):
            deviation = [-0.6, 0.8, -0.4, 0.5][(index + hour) % 4]
            flow_set = 21 + 3 + 1.2 * (21 - ambient) + 5 * deviation
            curve.add_sample(HOUR, ambient, 21.0, flow_set, flow_set, None, True)  # no room reading
    assert curve.curve_status == CURVE_UNDETERMINABLE
    assert curve.room_influence is None
    assert "scatter" in curve.undeterminable_reasons


def test_no_room_influence_is_reported_as_zero_when_a_sensor_exists():
    curve = CurveHealth()
    _feed_with_room(curve, slope=1.0, offset=10.0, influence=0.0)
    assert curve.slope == pytest.approx(1.0, abs=0.01)
    assert curve.room_influence == pytest.approx(0.0, abs=0.05)


def test_room_influence_needs_a_room_that_actually_deviates():
    steady = CurveHealth()
    _feed_with_room(steady, slope=1.0, offset=10.0, influence=5.0, deviations=[0.0])
    assert steady.curve_status == CURVE_DETERMINED
    assert steady.slope == pytest.approx(1.0, abs=0.01)
    assert steady.room_influence is None  # nothing to tell it from


def test_a_room_reading_of_zero_means_no_sensor():
    curve = CurveHealth()
    for ambient in WINTER:
        for _ in range(6):
            flow_set = _flow_set(ambient, 21.0)
            curve.add_sample(HOUR, ambient, 21.0, flow_set, flow_set, None, True, 0.0)
    assert curve.slope == pytest.approx(1.0, abs=0.01)
    assert curve.room_influence is None


def test_room_deviation_that_only_follows_the_weather_cannot_be_separated():
    """Colder outside, cooler inside, perfectly in step: slope and influence are one number then."""
    curve = CurveHealth()
    for ambient in WINTER:
        deviation = (14 - ambient) * 0.04
        flow_set = 21 + 10 + (21 - ambient) + 5 * deviation
        for _ in range(6):
            curve.add_sample(HOUR, ambient, 21.0, flow_set, flow_set, None, True, 21.0 - deviation)
    # Fitting the weather alone would give slope 1.2 for a controller set to 1.0.
    assert curve.curve_status == CURVE_UNDETERMINABLE
    assert curve.slope is None and curve.room_influence is None


def test_room_that_mostly_follows_the_weather_is_still_separated_with_enough_readings():
    import random

    rng = random.Random(7)
    curve = CurveHealth()
    for _ in range(10):
        for ambient in WINTER:
            deviation = (14 - ambient) * 0.05 + rng.gauss(0, 0.1)
            flow_set = 21 + 3 + 1.2 * (21 - ambient) + 5 * deviation
            curve.add_sample(HOUR, ambient, 21.0, flow_set, flow_set, None, True, 21.0 - deviation)
    assert curve.curve_status == CURVE_DETERMINED
    assert curve.slope == pytest.approx(1.2, abs=0.05)
    assert curve.room_influence == pytest.approx(5.0, abs=0.5)


def test_a_known_influence_is_kept_while_the_room_sits_still():
    curve = CurveHealth()
    _feed_with_room(curve, hours_each=8)
    assert curve.room_influence == pytest.approx(5.0, abs=0.2)
    # Weeks with the room steadily 0.3 K below its set point: nothing to separate any more.
    _feed_with_room(curve, deviations=[0.3], hours_each=60)
    assert curve.curve_status == CURVE_DETERMINED
    assert curve.slope == pytest.approx(1.2, abs=0.03)
    assert curve.offset == pytest.approx(3.0, abs=0.3)  # not shifted by 5 x 0.3
    assert curve.room_influence == pytest.approx(5.0, abs=0.3)
    assert CurveHealth(curve.as_dict()).offset == pytest.approx(curve.offset, abs=0.05)


def test_a_configured_room_influence_is_used_as_it_is():
    def hk(ambient, deviation, configured):
        flow_set = 21 + 3 + 1.2 * (21 - ambient) + 5 * deviation
        return {
            "L_flowtemp_set": {"val": round(flow_set * 10), "factor": 0.1},
            "L_flowtemp_act": {"val": round(flow_set * 10), "factor": 0.1},
            "L_roomtemp_set": {"val": 210, "factor": 0.1},
            "L_roomtemp_act": {"val": round((21 - deviation) * 10), "factor": 0.1},
            "L_cfg_room_influence": {"val": configured, "factor": 1, "min": 0, "max": 10},
        }

    curve, now = CurveHealth(), 0.0
    for _ in range(30):
        for ambient in WINTER:  # the room follows the weather exactly: not separable from readings
            for _ in range(12):
                now += 300
                curve.update(hk(ambient, (14 - ambient) * 0.04, 5), ambient, None, now)
    assert curve.curve_status == CURVE_DETERMINED
    assert curve.slope == pytest.approx(1.2, abs=0.02)
    assert curve.room_influence == 5

    off = CurveHealth()
    off.update(hk(0, 0.0, -1), 0.0, None, 0.0)  # -1: no room influence configured
    assert off._influence_config is None


def test_update_reads_the_room_temperature():
    curve = CurveHealth()
    hk = {
        "L_flowtemp_set": {"val": 520, "factor": 0.1},
        "L_flowtemp_act": {"val": 520, "factor": 0.1},
        "L_roomtemp_set": {"val": 210, "factor": 0.1},
        "L_roomtemp_act": {"val": 205, "factor": 0.1},
        "L_pump": {"val": 1},
    }
    curve.update(hk, 0.0, None, 0.0)
    curve.update(hk, 0.0, None, 300.0)
    (values,) = curve.as_dict()["bins"].values()
    assert values[0] == pytest.approx(300.0)
    assert values[4] == pytest.approx(300.0 * 0.5)  # time-weighted sum of room set - room


def _stored_by_v4_6_0():
    old = CurveHealth()
    _feed(old, WINTER, surplus=6.0, source_above=10.0)
    old.history_checked = True
    stored = old.as_dict()
    stored["bins"] = {key: values[:4] for key, values in stored["bins"].items()}  # sums only
    del stored["influence"]
    return stored


def _hk_reading(room):
    return {
        "L_flowtemp_set": {"val": 520, "factor": 0.1},
        "L_flowtemp_act": {"val": 580, "factor": 0.1},
        "L_roomtemp_set": {"val": 210, "factor": 0.1},
        "L_roomtemp_act": {"val": room, "factor": 0.1},
        "L_pump": {"val": 1},
    }


def test_state_stored_by_v4_6_0_continues_without_a_room_sensor():
    restored = CurveHealth(_stored_by_v4_6_0())
    assert restored.slope == pytest.approx(1.0, abs=0.01)
    restored.update(_hk_reading(0), 0.0, 62.0, 0.0)
    restored.update(_hk_reading(0), 0.0, 62.0, 300.0)
    assert restored.history_checked is True
    assert restored.curve_status == CURVE_DETERMINED
    assert restored.slope == pytest.approx(1.0, abs=0.01)
    assert restored.circuit_type == "unmixed"


def test_state_stored_by_v4_6_0_starts_over_where_a_room_sensor_moves_the_set_point():
    """It was learned without the room term; the history is read again, with the room."""
    restored = CurveHealth(_stored_by_v4_6_0())
    restored.update(_hk_reading(205), 0.0, 62.0, 0.0)
    assert restored.history_checked is False
    assert restored.curve_status == CURVE_LEARNING
    assert restored.circuit_type == "unmixed"  # what is known about the circuit stays
    restored.history_checked = True
    again = CurveHealth(restored.as_dict())
    again.update(_hk_reading(205), 0.0, 62.0, 0.0)
    assert again.history_checked is True  # only once


def test_room_influence_survives_a_restart_and_seeding_takes_the_room_series():
    curve = CurveHealth()
    _feed_with_room(curve)
    assert CurveHealth(curve.as_dict()).room_influence == pytest.approx(curve.room_influence)

    starts = [i * HOUR for i in range(len(WINTER) * 6)]
    ambients = [a for a in WINTER for _ in range(6)]
    deviations = [[-0.6, 0.8, -0.4, 0.5, 0.1, -0.2][i % 6] for i in range(len(starts))]
    rows = {
        "ambient": list(zip(starts, ambients)),
        "room_set": [(t, 21.0) for t in starts],
        "room_act": [(t, 21.0 - d) for t, d in zip(starts, deviations)],
        "flow_set": [(t, 21 + 3 + 1.2 * (21 - a) + 5 * d) for t, a, d in zip(starts, ambients, deviations)],
    }
    rows["flow_act"] = rows["flow_set"]
    seeded = CurveHealth()
    seed_curve_from_history(seeded, rows)
    assert seeded.slope == pytest.approx(1.2, abs=0.03)
    assert seeded.room_influence == pytest.approx(5.0, abs=0.3)


def test_a_curve_that_is_learning_or_determined_names_no_reason():
    learning, done = CurveHealth(), CurveHealth()
    _feed(learning, [5, 10], hours_each=2)
    _feed(done, WINTER)
    assert learning.curve_status == CURVE_LEARNING and learning.undeterminable_reasons == ()
    assert done.curve_status == CURVE_DETERMINED and done.undeterminable_reasons == ()


def test_state_of_discussion_264_is_undeterminable_because_the_readings_scatter_and_bend():
    """cperrier, 4.8.7b2: 100 % learned, room influence separated, yet no curve."""
    curve = CurveHealth({
        "bins": {
            "5": [101547.274, 1142117.132, 2416122.253, 1041149.226, 103615.278, 12862050.645,
                  1169111.415, 116515.197, 27205301.472, 2512819.411, 57748984.028],
            "6": [129892.863, 1642931.928, 3205338.818, 1137081.578, 139177.631, 20824629.179,
                  1752644.56, 195613.956, 40526044.24, 3680138.299, 80481221.823],
            "7": [63411.217, 920356.382, 1603181.41, 415188.071, 54932.07, 13374714.69,
                  803689.473, 69301.587, 23325734.127, 1525747.397, 41434704.097],
            "8": [128577.059, 2214354.964, 3934576.821, 549373.012, 156785.534, 38162772.863,
                  2689616.631, 203461.566, 67733131.292, 4849804.36, 120637373.557],
            "9": [39596.424, 719684.685, 1273461.959, 131638.392, 53736.607, 13080903.883,
                  976915.502, 76409.932, 23147211.131, 1745868.726, 41045480.857],
        },
        "room_set": 21.5, "influence": 5.4512799035878245,
        "floor": [42.6, 96939.915, 10.8, 10.8, 0.0, 0.0], "version": 2, "history_checked": True,
    })
    assert curve.curve_status == CURVE_UNDETERMINABLE and curve.learn_progress == 100.0
    assert curve.undeterminable_reasons == ("bent", "scatter")
