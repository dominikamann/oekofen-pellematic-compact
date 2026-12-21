"""The boiler's own log of a day (`daily_log.py`) and how the diagnosis fetches it.

`tests/fixtures/log_yesterday_2026_12_05.csv` is a real `log_yesterday` response
of a Pellematic Condens on Touch V4.02b: 1437 minutes of one day, six ignitions, one
suction run of four minutes at 18:19.
"""

from __future__ import annotations

import asyncio
from datetime import date, datetime
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.oekofen_pellematic_compact import daily_log, log_url
from custom_components.oekofen_pellematic_compact.daily_log import (
    DAILY_FILL_MISSED,
    FILL_MIN_BURN_MINUTES,
    FULL_DAY_MINUTES,
    KEEP_DAYS,
    SUCTION_LONG,
    SUCTION_LONG_FACTOR,
    SUCTION_LONG_MIN_MINUTES,
    DailyLogHealth,
    boilers,
    parse,
    summarize,
)
from custom_components.oekofen_pellematic_compact.diagnosis import (
    LOG_MAX_ATTEMPTS,
    LOG_OLD_DAY_RETRY_SECONDS,
    LOG_RELOAD_DELAY_SECONDS,
    MESSAGES,
    NOTIFICATION_TITLES,
    Diagnosis,
    DiagnosisMonitor,
)

REAL = (Path(__file__).parent.parent / "fixtures" / "log_yesterday_2026_12_05.csv").read_text(encoding="utf-8")
HELP_PAGE = "Oekofen JSON Interface   V4.02b   http://www.oekofen.at\n\nusage:\nhttp://touch_ip:JSON_port/password/command\n"

HEADER = (
    "Datum ;Zeit ;AT [°C];KT Ist [°C];x1;x2;x3;x4;x5;x6;PE1 Status;PE1 Motor TURBINE;"
    "PE1 Motor ZUEND;PE1 Motor RM;PE1 Ashfill[kg];PE1 Fuellstand ZWB[kg];"
)


def _log(states, day="05.12.2026", turbine=(), igniter=None, ash="2,0", header=HEADER, boiler_columns=True):
    """A log with one line per entry of `states`; `turbine` holds the minutes it runs."""
    lines = [header]
    for minute, state in enumerate(states):
        clock = f"{minute // 60:02d}:{minute % 60:02d}:33"
        ign = (1 if state == 2 else 0) if igniter is None else igniter[minute]
        tail = f"{state};{1 if minute in turbine else 0};{ign};0;{ash};24;" if boiler_columns else ""
        lines.append(f"{day};{clock};-1,2;62,8;0;0;0;0;0;0;{tail}")
    return "\n".join(lines) + "\n"


def _day(burn=600, suctions=((1000, 4),), minutes=1440, day="05.12.2026", ash="2,0"):
    """A whole day: off, one long burn, off; suction runs as (start minute, length)."""
    states = [99] * 100 + [2] * 15 + [3] * 5 + [4] * (burn - 5) + [5] * 30
    states += [99] * (minutes - len(states))
    turbine = {start + i for start, length in suctions for i in range(length)}
    return _log(states, day=day, turbine=turbine, ash=ash)


# ------------------------------------------------------------------ parsing


def test_the_real_log_is_read():
    columns, rows = parse(REAL)

    assert len(columns) == 69 and len(rows) == 1438
    assert boilers(columns) == ["pe1"]
    assert "pe1 motor zuend" in columns and "pe1 ashfill" in columns  # units are stripped


def test_summary_of_the_real_day():
    summary = summarize(*parse(REAL), "pe1")

    assert summary["date"] == "2026-12-05"
    assert summary["minutes"] == 1437  # the 1438th line already belongs to the next day
    assert summary["ignitions"] == 6 and summary["ignitions_failed"] == 0
    assert summary["ignition_minutes"] == [27, 16, 21, 17, 27, 14]
    assert summary["ignition_average"] == 20.3 and summary["ignition_longest"] == 27
    assert summary["igniter_minutes"] == 122
    assert summary["suctions"] == 1 and summary["suction_longest"] == 4
    assert summary["suction_times"] == ["18:19"]
    assert summary["cleanings"] == 4
    assert summary["ash_kg"] == 2.1 and summary["hopper_kg"] == 24.0
    assert summary["burn_minutes"] == 736


def test_a_touch_set_to_french_writes_the_same_german_log():
    """Discussion #218: Pellematic Condens 18 kW, Touch V4.04b set to French.

    The column names are German all the same, the file comes with CRLF line
    ends and a `?` for the degree sign. Four of the 16 ignitions take only
    1-2 minutes; all four start right after a run-down (three other such
    restarts take the full time).
    """
    text = (Path(__file__).parent.parent / "fixtures" / "log_touch_v404b_fr_2026_12_09.csv").read_bytes()
    columns, rows = parse(text.decode("iso-8859-1"))
    assert boilers(columns) == ["pe1"]

    summary = summarize(columns, rows, "pe1")
    assert summary["date"] == "2026-12-09"
    assert summary["ignitions"] == 16 and summary["ignitions_failed"] == 0
    assert summary["ignition_minutes"] == [8, 9, 9, 9, 10, 2, 1, 8, 2, 2, 8, 7, 9, 9, 7, 8]
    assert summary["ignition_average"] == 6.8 and summary["ignition_longest"] == 10
    assert summary["igniter_minutes"] == 108
    assert summary["suctions"] == 1 and summary["suction_times"] == ["19:01"]
    assert summary["suction_longest"] == 4
    assert summary["cleanings"] == 1
    assert summary["ash_kg"] == 3.6


@pytest.mark.parametrize(
    "text",
    [None, 5, "", "\n\n", HELP_PAGE, '{"pe1": {}}', "a;b;c\n1;2;3\n", HEADER, HEADER + "\nnot a date;00:00;1;\n"],
)
def test_anything_else_is_no_log(text):
    assert parse(text) is None


def test_lines_that_are_cut_off_are_dropped():
    text = _log([99] * 10) + "05.12.2026;00:10:33;-1,2\n"

    assert len(parse(text)[1]) == 10


def test_a_log_without_the_columns_of_a_boiler():
    columns, rows = parse(_log([99] * 10, header="Datum ;Zeit ;a;b;c;d;e;f;g;h;", boiler_columns=False))

    assert boilers(columns) == []
    assert summarize(columns, rows, "pe1") is None


def test_boilers_are_sorted_by_number():
    assert boilers(["pe10 status", "pe2 status", "pe1 status", "pe1 motor rm", "hk1 status", "spe1 x"]) == [
        "pe1", "pe2", "pe10"
    ]


def test_figures_whose_column_is_missing_are_none():
    """Another firmware or boiler: what is there is used, the rest stays open."""
    header = "Datum ;Zeit ;a;b;c;d;e;f;g;h;PE1 Status;x;y;z;u;v;"
    summary = summarize(*parse(_log([99, 2, 2, 3, 4, 99], header=header)), "pe1")

    assert summary["ignitions"] == 1 and summary["ignition_minutes"] == [2]
    assert summary["suctions"] is None and summary["suction_longest"] is None
    assert summary["igniter_minutes"] is None and summary["ash_kg"] is None


# ----------------------------------------------------------------- summary


def test_an_ignition_that_does_not_reach_softstart_failed():
    states = [99] * 5 + [2] * 30 + [99] * 5 + [2] * 12 + [3] * 3 + [4] * 20 + [99] * 5
    summary = summarize(*parse(_log(states)), "pe1")

    assert summary["ignitions"] == 2 and summary["ignitions_failed"] == 1
    assert summary["ignition_minutes"] == [30, 12]


def test_an_ignition_interrupted_by_a_suction_is_one_ignition_and_no_failure():
    """The hopper ran empty while igniting: the boiler sucks and ignites anew."""
    states = [99] * 5 + [2] * 6 + [7] * 4 + [99] * 2 + [2] * 15 + [3] * 3 + [4] * 20 + [99] * 5
    summary = summarize(*parse(_log(states)), "pe1")

    assert summary["ignitions"] == 1 and summary["ignitions_failed"] == 0
    assert summary["ignition_minutes"] == [15]


def test_an_ignition_that_goes_straight_to_full_burn_succeeded():
    summary = summarize(*parse(_log([99] * 5 + [2] * 9 + [4] * 20 + [99] * 5)), "pe1")

    assert summary["ignitions"] == 1 and summary["ignitions_failed"] == 0


def test_lines_of_the_neighbouring_day_are_left_out():
    """The real file ends with a line of the next day."""
    text = _log([4] * 3, day="04.12.2026") + "\n".join(_log([99] * 50).splitlines()[1:]) + "\n"
    summary = summarize(*parse(text), "pe1")

    assert summary["date"] == "2026-12-05" and summary["minutes"] == 50 and summary["burn_minutes"] == 0
    assert summarize(*parse(REAL), "pe1")["minutes"] == 1437


@pytest.mark.parametrize("day", ["05.12.2026", "2026-12-05"])
def test_date_formats(day):
    assert summarize(*parse(_log([99] * 20, day=day)), "pe1")["date"] == "2026-12-05"


def test_a_date_with_slashes_is_not_guessed():
    """01/02/2027 is the first of February or the second of January."""
    assert parse(_log([99] * 20, day="01/02/2027")) is None


def test_an_ignition_cut_off_by_midnight_counts_but_has_no_length():
    states = [2] * 8 + [3] * 3 + [4] * 20 + [99] * 5 + [2] * 6
    summary = summarize(*parse(_log(states)), "pe1")

    assert summary["ignitions"] == 2
    assert summary["ignition_minutes"] == [] and summary["ignition_average"] is None
    assert summary["ignitions_failed"] == 0


def test_suction_runs_are_counted_with_time_and_length():
    summary = summarize(*parse(_log([99] * 600, turbine={10, 11, 12, 300, 301, 302, 303, 304, 599})), "pe1")

    assert summary["suctions"] == 3
    assert summary["suction_times"] == ["00:10", "05:00", "09:59"]
    assert summary["suction_longest"] == 5 and summary["suction_minutes"] == 9


def _with_midnight(text, next_day, suction):
    """A log followed by the one line of the next day at 00:00 that every real file ends with."""
    return text + _log([99], day=next_day, turbine={0} if suction else ()).split("\n", 1)[1]


def _midnight_days(*fills, first=1, **day):
    """Logs of consecutive days; fills[i] says whether the line at 00:00 after day i shows a suction."""
    return [
        _with_midnight(_day(day=f"{first + i:02d}.12.2026", **day), f"{first + i + 1:02d}.12.2026", fill)
        for i, fill in enumerate(fills)
    ]


def test_every_real_file_ends_with_one_line_of_the_next_day_at_midnight():
    for name in (
        "log_yesterday_2026_12_05.csv",
        "log_touch_v300b_2026_12_08.csv",
        "log_touch_v404b_fr_2026_12_09.csv",
        "log_touch_v310d_2026_12_10.csv",
    ):
        text = (Path(__file__).parent.parent / "fixtures" / name).read_text(encoding="iso-8859-1")
        last = [line for line in text.splitlines() if line.strip()][-1]
        assert last.split(";")[1].startswith("00:00"), name


def test_a_suction_at_midnight_is_handed_to_the_next_day():
    """Discussion #218: a hopper filled at 00:00 shows only in the last line of the day before."""
    first, second = _midnight_days(True, False, suctions=())
    summary = summarize(*parse(first), "pe1")
    assert summary["suctions"] == 0  # 00:00 of the next day is not this day's
    assert summary["next_day"] == {
        "date": "2026-12-02", "suction_times": ["00:00"], "suction_lengths": [1], "until_end": True, "continues": False,
    }

    health = _health(first, second)
    assert [d["suctions"] for d in health.days] == [0, 1]
    assert health.days[1]["suction_times"] == ["00:00"] and health.days[1]["suction_minutes"] == 1


def test_a_run_from_midnight_into_the_file_of_the_day_is_one_run():
    first = _midnight_days(True, suctions=())[0]
    second = _day(day="02.12.2026", suctions=((0, 3), (1000, 4)))
    day = _health(first, second).days[1]

    assert day["suctions"] == 2
    assert day["suction_times"] == ["00:00", "16:40"] and day["suction_lengths"] == [4, 4]
    assert day["suction_longest"] == 4 and day["suction_minutes"] == 8


def test_the_midnight_suction_is_added_once_in_whatever_order_the_days_arrive():
    first, second = _midnight_days(True, False)
    for order in ((first, second), (second, first), (first, second, second), (first, second, first)):
        day = _health(*order).days[1]
        assert day["date"] == "2026-12-02" and day["suctions"] == 2, order
        assert day["suction_times"] == ["00:00", "16:40"]


def test_a_file_that_starts_late_is_not_joined_with_midnight():
    """A Touch restarted at night starts its file later; its first run is no continuation."""
    first = _midnight_days(True, suctions=())[0]
    states = [99] * 1080
    second = "\n".join(
        line.replace(f";{m // 60:02d}:{m % 60:02d}:33;", f";{(m + 360) // 60:02d}:{(m + 360) % 60:02d}:33;", 1)
        for m, line in enumerate(_log(states, day="02.12.2026", turbine={0, 1, 2, 700, 701}).splitlines(), start=-1)
    ) + "\n"
    day = _health(first, second).days[1]

    assert day["suction_times"] == ["00:00", "06:00", "17:40"] and day["suction_lengths"] == [1, 3, 2]


def test_a_run_over_midnight_counts_for_the_day_it_started_on():
    first = _with_midnight(_day(day="01.12.2026", suctions=((1438, 2),)), "02.12.2026", True)
    second = _day(day="02.12.2026", suctions=((0, 2), (1000, 4)))
    health = _health(first, second)

    assert health.days[0]["suction_times"] == ["23:58"] and health.days[0]["suction_lengths"] == [3]
    assert health.days[0]["next_day"]["suction_times"] == [] and health.days[0]["next_day"]["continues"]
    assert health.days[1]["suction_times"] == ["16:40"]  # its first run went on from the day before


def test_a_run_still_going_after_midnight_is_not_counted_again_the_next_day():
    first = _with_midnight(_day(day="01.12.2026", suctions=((1435, 5),)), "02.12.2026", True)
    second = _day(day="02.12.2026", suctions=((0, 5), (1000, 4)))
    health = _health(first, second)

    assert health.days[0]["suction_times"] == ["23:55"] and health.days[0]["suction_lengths"] == [6]
    assert health.days[1]["suction_times"] == ["16:40"] and health.days[1]["suctions"] == 1
    assert _health(second, first).days[1]["suction_times"] == ["16:40"]


def test_stored_garbage_in_a_carry_loses_no_day():
    first, second = _midnight_days(True, False)
    stored = summarize(*parse(first), "pe1")
    stored["next_day"]["suction_lengths"] = [None]
    health = DailyLogHealth({"days": [stored]})
    health.add(summarize(*parse(second), "pe1"))

    assert [d["date"] for d in health.days] == ["2026-12-01", "2026-12-02"]
    assert health.days[1]["suctions"] == 1


def test_a_day_stored_before_run_lengths_were_kept_gets_nothing_added():
    first, second = _midnight_days(True, False)
    stored = summarize(*parse(second), "pe1")
    del stored["suction_lengths"]
    health = DailyLogHealth({"days": [stored]})
    health.add(summarize(*parse(first), "pe1"))

    assert health.days[1]["suctions"] == 1 and "carried_over" not in health.days[1]


def test_a_daily_filling_at_midnight_is_watched_too():
    """Before, a filling at 00:00 counted for no day, so it could not be missed either."""
    days = _midnight_days(True, True, True, False, suctions=())
    last = _day(day="05.12.2026", suctions=())
    assert DAILY_FILL_MISSED in _codes(_health(*days, last))

    days = _midnight_days(True, True, True, True, suctions=())
    assert _codes(_health(*days, last)) == []


def test_the_same_time_of_day_reaches_over_midnight():
    days = [
        _day(day="02.12.2026", suctions=((1435, 4),)),
        _day(day="03.12.2026", suctions=((2, 3),)),
        _day(day="04.12.2026", suctions=((1438, 2),)),
    ]
    assert DAILY_FILL_MISSED in _codes(_health(*days, _day(suctions=())))


def test_a_day_without_suction_is_zero_not_unknown():
    summary = summarize(*parse(_log([99] * 100)), "pe1")

    assert summary["suctions"] == 0 and summary["suction_longest"] == 0 and summary["suction_times"] == []


# ---------------------------------------------------------------- findings


def _health(*texts, today=date(2026, 12, 6)):
    health = DailyLogHealth()
    for text in texts:
        health.add(summarize(*parse(text), "pe1"))
    health.set_today(today)
    return health


def _codes(health):
    return [f["code"] for f in health.findings()]


def test_a_normal_day_raises_nothing():
    assert _codes(_health(_day())) == []
    assert _codes(_health(REAL)) == []


def _usual_then(longest, usual=4, days=3):
    before = [_day(day=f"{d:02d}.12.2026", suctions=((1000, usual),)) for d in range(5 - days, 5)]
    return _health(*before, _day(suctions=((1000, longest),)))


@pytest.mark.parametrize(
    "longest,usual,found",
    [
        (SUCTION_LONG_MIN_MINUTES, 4, True),
        (SUCTION_LONG_MIN_MINUTES - 1, 4, False),  # never called long below ten minutes
        (13, 13, False),  # a boiler that always sucks for 13 minutes
        (25, 13, False),
        (13 * SUCTION_LONG_FACTOR, 13, True),
        (14, 5, True),
    ],
)
def test_a_suction_run_much_longer_than_usual(longest, usual, found):
    health = _usual_then(longest, usual)

    assert (SUCTION_LONG in _codes(health)) is found
    if found:
        (finding,) = health.findings()
        assert finding["value"] == longest and finding["status"] == "notice" and finding["experimental"] is True


def test_a_long_run_is_not_judged_before_the_usual_is_known():
    assert _codes(_usual_then(14, days=2)) == []
    assert _codes(_health(_day(suctions=((1000, 14),)))) == []


def test_the_usual_run_is_the_median_so_one_odd_day_does_not_move_it():
    days = [_day(day=f"{d:02d}.12.2026", suctions=((1000, n),)) for d, n in ((2, 4), (3, 30), (4, 4))]

    assert SUCTION_LONG in _codes(_health(*days, _day(suctions=((1000, 10),))))


def _days_then(last, usual=3):
    days = [_day(day=f"{d:02d}.12.2026") for d in range(5 - usual, 5)]
    return _health(*days, last)


def test_no_suction_after_days_with_suction_is_a_missed_filling():
    health = _days_then(_day(suctions=()))

    (finding,) = health.findings()
    assert finding["code"] == DAILY_FILL_MISSED and finding["value"] == "2026-12-05"


def test_a_boiler_that_sucks_on_demand_has_no_schedule_to_miss():
    """Suction at a different time each day: filled when empty, not by the clock."""
    days = [_day(day=f"{d:02d}.12.2026", suctions=((start, 4),)) for d, start in ((2, 400), (3, 1000), (4, 700))]

    assert _codes(_health(*days, _day(suctions=()))) == []


def test_the_same_time_may_differ_by_some_minutes_and_other_runs_do_not_matter():
    days = [
        _day(day="02.12.2026", suctions=((300, 4), (1040, 4))),
        _day(day="03.12.2026", suctions=((1055, 4),)),
        _day(day="04.12.2026", suctions=((1025, 4), (1300, 4))),
    ]
    assert DAILY_FILL_MISSED in _codes(_health(*days, _day(suctions=())))

    days[2] = _day(day="04.12.2026", suctions=((1070, 4),))  # half an hour off the first day
    assert _codes(_health(*days, _day(suctions=()))) == []


def test_missed_filling_needs_the_usual_days_before():
    assert _codes(_days_then(_day(suctions=()), usual=2)) == []
    assert _codes(_health(_day(suctions=()))) == []


def test_missed_filling_needs_the_days_right_before():
    """Three days with suction weeks ago say nothing about yesterday."""
    old = [_day(day=f"{d:02d}.11.2026") for d in (1, 2, 3)]

    assert _codes(_health(*old, _day(suctions=()))) == []


def test_a_day_before_without_suction_means_there_is_no_daily_filling():
    days = [_day(day="02.12.2026"), _day(day="03.12.2026", suctions=()), _day(day="04.12.2026")]

    assert _codes(_health(*days, _day(suctions=()))) == []


@pytest.mark.parametrize("burn,found", [(FILL_MIN_BURN_MINUTES - 1, False), (FILL_MIN_BURN_MINUTES, True)])
def test_missed_filling_only_on_a_day_the_boiler_burned(burn, found):
    assert (DAILY_FILL_MISSED in _codes(_days_then(_day(burn=burn, suctions=())))) is found


def test_a_day_the_touch_was_off_for_hours_is_not_judged():
    assert _codes(_days_then(_day(minutes=FULL_DAY_MINUTES - 1, suctions=()))) == []
    assert DAILY_FILL_MISSED in _codes(_days_then(_day(minutes=FULL_DAY_MINUTES, suctions=())))


def test_a_log_without_the_turbine_column_is_no_missed_filling():
    header = "Datum ;Zeit ;a;b;c;d;e;f;g;h;PE1 Status;x;y;z;u;v;"
    states = [99] * 100 + [2] * 15 + [3] * 5 + [4] * 600 + [99] * 720

    assert _codes(_days_then(_log(states, header=header))) == []


@pytest.mark.parametrize("today,found", [(date(2026, 12, 6), True), (date(2026, 12, 7), True), (date(2026, 12, 8), False)])
def test_a_finding_lives_as_long_as_its_log_is_fresh(today, found):
    health = _usual_then(14)
    health.set_today(today)

    assert bool(health.findings()) is found
    assert bool(health.current) is found  # the entities show nothing either once the log is old


def test_without_a_date_of_today_nothing_is_raised():
    health = _usual_then(14)
    health._today = None

    assert health.findings() == [] and health.current == {}


def test_the_same_day_twice_is_kept_once_and_only_two_weeks_are_kept():
    health = DailyLogHealth()
    for d in list(range(1, 25)) + [24]:
        health.add(summarize(*parse(_day(day=f"{d:02d}.11.2026")), "pe1"))

    assert len(health.days) == KEEP_DAYS
    assert [day["date"] for day in health.days][-2:] == ["2026-11-23", "2026-11-24"]
    assert DailyLogHealth(health.as_dict()).days == health.days


def _ash_days(*amounts, start=1):
    health = DailyLogHealth()
    for offset, amount in enumerate(amounts):
        text = _log([99] * 30, day=f"{start + offset:02d}.12.2026", ash=str(amount).replace(".", ","))
        health.add(summarize(*parse(text), "pe1"))
    return health


def test_a_drop_of_the_ash_count_is_the_box_being_emptied():
    health = _ash_days(4.0, 4.3, 4.6, 0.1, 0.4)

    assert health.ash_emptied == "2026-12-04"
    assert health.ash_per_day == 0.3  # since it was emptied
    assert DailyLogHealth(health.as_dict()).ash_emptied == "2026-12-04"


def test_ash_rate_without_an_emptying_and_with_too_little_to_tell():
    assert _ash_days(2.0, 2.1, 2.3).ash_per_day == 0.15 and _ash_days(2.0, 2.1, 2.3).ash_emptied is None
    assert _ash_days(2.0).ash_per_day is None
    assert _ash_days(2.0, 1.8).ash_emptied is None  # less than half a kilo is no emptying
    assert _ash_days(2.0, 1.8).ash_per_day is None


def test_a_day_older_than_all_that_are_kept_is_dropped_without_an_error():
    """The clock of the Touch was set back by weeks."""
    health = DailyLogHealth()
    for d in range(10, 10 + KEEP_DAYS):
        health.add(summarize(*parse(_day(day=f"{d:02d}.11.2026")), "pe1"))
    health.add(summarize(*parse(_day(day="01.10.2026")), "pe1"))

    assert len(health.days) == KEEP_DAYS and health.days[0]["date"] == "2026-11-10"


def test_stored_garbage_does_not_raise():
    health = DailyLogHealth({"days": [{"date": None}, {"date": "x", "suctions": 0}, {}]})
    health.set_today(date(2026, 12, 6))

    assert health.findings() == []


# --------------------------------------------------------------- diagnosis


def test_diagnosis_takes_the_log_and_reports_per_boiler():
    diagnosis = Diagnosis({}, "de")

    assert diagnosis.add_daily_log(HELP_PAGE) is False
    for d in (2, 3, 4):
        assert diagnosis.add_daily_log(_day(day=f"{d:02d}.12.2026")) is True
    assert diagnosis.add_daily_log(_day(suctions=((1000, 14),))) is True
    diagnosis.update({}, 0.0, "2026-12-06T08:00:00+01:00")

    (finding,) = diagnosis.findings()
    assert finding["component"] == "pe1" and finding["code"] == SUCTION_LONG
    assert finding["message"].startswith("Ein Sauglauf hat 14 min gedauert, deutlich länger als")
    assert Diagnosis(diagnosis.as_dict(), "de").daily_logs["pe1"].latest["suction_longest"] == 14


def test_state_stored_by_an_older_version_loads():
    assert Diagnosis({"heaters": {}}, "en").daily_logs == {}


@pytest.mark.parametrize("language", sorted(MESSAGES))
def test_texts_and_titles_in_every_language(language):
    for code in (SUCTION_LONG, DAILY_FILL_MISSED):
        assert "{value}" in MESSAGES[language][code]
        assert NOTIFICATION_TITLES[language][code]


# ------------------------------------------------------------------ fetching


@pytest.mark.parametrize(
    "configured,expected",
    [
        ("http://10.0.0.5:4321/pw12/all", "http://10.0.0.5:4321/pw12/log_yesterday"),
        ("http://10.0.0.5:4321/pw12/all?", "http://10.0.0.5:4321/pw12/log_yesterday"),
        ("http://10.0.0.5:4321/pw12/all??", "http://10.0.0.5:4321/pw12/log_yesterday"),
        (" http://10.0.0.5:4321/pw12/ ", "http://10.0.0.5:4321/pw12/log_yesterday"),
        ("http://10.0.0.5:4321/pw12", "http://10.0.0.5:4321/pw12/log_yesterday"),
        ("http://10.0.0.5:4321/install/all", "http://10.0.0.5:4321/install/log_yesterday"),
        ("http://10.0.0.5:4321/pw12/all/", "http://10.0.0.5:4321/pw12/log_yesterday"),
        ("http://10.0.0.5:4321/pw12/ALL?", "http://10.0.0.5:4321/pw12/log_yesterday"),
        ("http://10.0.0.5:4321/small", "http://10.0.0.5:4321/small/log_yesterday"),
    ],
)
def test_log_url(configured, expected):
    assert log_url(configured) == expected


def _monitor(text=None, error=None, stored=None):
    hass = MagicMock()
    hass.config.language = "en"
    tasks = []
    hass.async_create_background_task = lambda coro, name: tasks.append(coro) or MagicMock(done=lambda: True)
    hub = MagicMock()
    hub.data = {}
    hub.fetch_daily_log = AsyncMock(return_value=text, side_effect=error)
    hub.fetch_daily_log_file = AsyncMock(return_value=text)  # older firmware: see test_daily_log_file.py
    with patch("homeassistant.helpers.storage.Store"):
        monitor = DiagnosisMonitor(hass, hub, "entry", "Pellematic", notify=False)
    monitor.diagnosis = Diagnosis(stored, "en")
    monitor._save_soon = MagicMock()
    monitor._log_enabled = True

    def tick(when):
        monitor._fetch_log_if_due(datetime.fromisoformat(when))
        while tasks:
            asyncio.run(tasks.pop(0))

    return monitor, hub, hass, tick


def test_the_log_is_fetched_once_a_day():
    monitor, hub, hass, tick = _monitor(_day())

    tick("2026-12-06T08:00:00")
    tick("2026-12-06T08:01:00")
    tick("2026-12-06T23:59:00")

    assert hub.fetch_daily_log.await_count == 1
    assert monitor.diagnosis.daily_logs["pe1"].latest["date"] == "2026-12-05"
    hub.async_notify_listeners.assert_called_once()


def test_the_first_log_reloads_the_entry_so_its_entities_appear():
    monitor, hub, hass, tick = _monitor(_day())
    tick("2026-12-06T08:00:00")
    hass.loop.call_later.assert_called_once_with(
        LOG_RELOAD_DELAY_SECONDS, hass.config_entries.async_schedule_reload, "entry"
    )

    hub.fetch_daily_log.return_value = _day(day="06.12.2026")
    tick("2026-12-07T08:00:00")
    assert hub.fetch_daily_log.await_count == 2
    hass.loop.call_later.assert_called_once()


def test_a_boiler_whose_clock_is_behind_is_asked_once_more_two_hours_later():
    """At ten past midnight it still hands out the day before yesterday."""
    monitor, hub, hass, tick = _monitor(_day(day="04.12.2026"))

    tick("2026-12-06T00:10:00")
    assert monitor._log_done_day is None
    monitor._log_last_attempt -= LOG_OLD_DAY_RETRY_SECONDS - 60
    tick("2026-12-06T02:09:00")
    assert hub.fetch_daily_log.await_count == 1  # not yet

    hub.fetch_daily_log.return_value = _day()
    monitor._log_last_attempt -= 120
    tick("2026-12-06T02:11:00")
    tick("2026-12-06T05:00:00")
    assert hub.fetch_daily_log.await_count == 2
    assert monitor.diagnosis.daily_logs["pe1"].latest["date"] == "2026-12-05"


def test_a_boiler_that_keeps_handing_out_an_old_day_costs_two_requests_a_day():
    monitor, hub, hass, tick = _monitor(_day(day="04.12.2026"))

    for hour in range(1, 24):
        monitor._log_last_attempt -= 7200
        tick(f"2026-12-06T{hour:02d}:00:00")
    assert hub.fetch_daily_log.await_count == 2

    monitor._log_last_attempt -= 7200
    tick("2026-12-07T01:00:00")
    assert hub.fetch_daily_log.await_count == 3  # a new day, a new try


def test_a_log_from_the_future_is_not_taken():
    """The clock of the Touch is ahead: its day would hide every real one."""
    monitor, hub, hass, tick = _monitor(_day(day="20.12.2026"))

    tick("2026-12-06T08:00:00")
    assert monitor.diagnosis.daily_logs == {}
    hass.loop.call_later.assert_not_called()

    held = Diagnosis({}, "en")
    held.add_daily_log(_day(day="20.12.2026"))  # stored by an earlier version
    monitor, hub, hass, tick = _monitor(_day(), stored=held.as_dict())
    tick("2026-12-06T08:00:00")
    assert hub.fetch_daily_log.await_count == 1


def test_a_log_that_cannot_be_digested_does_not_end_in_a_traceback():
    monitor, hub, hass, tick = _monitor(_day())
    monitor.diagnosis.add_daily_log = MagicMock(side_effect=ValueError("boom"))

    tick("2026-12-06T08:00:00")
    assert monitor._log_done_day == "2026-12-06"


def test_one_file_holds_every_boiler_so_a_boiler_that_is_gone_does_not_cause_requests():
    held = Diagnosis({}, "en")
    held.add_daily_log(_day())
    held.daily_logs["pe2"] = DailyLogHealth({"days": [{"date": "2026-11-01"}]})
    monitor, hub, hass, tick = _monitor(_day(), stored=held.as_dict())

    tick("2026-12-06T08:00:00")
    assert hub.fetch_daily_log.await_count == 0


def test_not_right_after_midnight():
    monitor, hub, hass, tick = _monitor(_day())

    tick("2026-12-06T00:09:00")
    assert hub.fetch_daily_log.await_count == 0
    tick("2026-12-06T00:10:00")
    assert hub.fetch_daily_log.await_count == 1


def test_a_log_already_held_is_not_fetched_again_after_a_restart():
    held = Diagnosis({}, "en")
    held.add_daily_log(_day())
    monitor, hub, hass, tick = _monitor(_day(), stored=held.as_dict())

    tick("2026-12-06T08:00:00")
    assert hub.fetch_daily_log.await_count == 0
    tick("2026-12-07T08:00:00")
    assert hub.fetch_daily_log.await_count == 1


def test_a_touch_without_the_log_is_asked_once():
    monitor, hub, hass, tick = _monitor(HELP_PAGE)

    for when in ("2026-12-06T08:00:00", "2026-12-06T09:00:00", "2026-12-07T08:00:00"):
        tick(when)

    assert hub.fetch_daily_log.await_count == 1
    assert monitor.diagnosis.daily_logs == {}
    hass.loop.call_later.assert_not_called()


def test_a_failed_request_is_repeated_later_but_not_endlessly():
    monitor, hub, hass, tick = _monitor(error=OSError("401"))

    tick("2026-12-06T08:00:00")
    tick("2026-12-06T08:01:00")
    assert hub.fetch_daily_log.await_count == 1  # not with the next poll

    for attempt in range(2, LOG_MAX_ATTEMPTS + 3):
        monitor._log_last_attempt -= 3600
        tick(f"2026-12-06T{8 + attempt:02d}:00:00")
    assert hub.fetch_daily_log.await_count == LOG_MAX_ATTEMPTS

    monitor._log_last_attempt -= 3600
    tick("2026-12-07T08:00:00")
    assert hub.fetch_daily_log.await_count == LOG_MAX_ATTEMPTS + 1


def test_an_unreadable_answer_changes_nothing():
    monitor, hub, hass, tick = _monitor("<html>busy</html>")

    tick("2026-12-06T08:00:00")

    assert monitor.diagnosis.daily_logs == {} and monitor._log_unsupported is False
    monitor._save_soon.assert_not_called()
    monitor._log_last_attempt -= 3600
    tick("2026-12-06T10:00:00")
    assert hub.fetch_daily_log.await_count == 1  # not again today: the answer will be the same


def test_a_monitor_that_was_not_started_fetches_nothing():
    monitor, hub, hass, tick = _monitor(_day())
    monitor._log_enabled = False

    tick("2026-12-06T08:00:00")
    assert hub.fetch_daily_log.await_count == 0


# ------------------------------------------------------------ hub, entities


def test_the_hub_fetches_the_log_under_its_rate_limit():
    from custom_components.oekofen_pellematic_compact import PellematicHub

    async def run():
        hass = MagicMock()

        async def job(function, *args):
            return function(*args)

        hass.async_add_executor_job = job
        hub = PellematicHub(hass, "Pellematic", "http://10.0.0.5:4321/pw12/all", 30)
        hub._min_fetch_interval = 0.05
        with patch("custom_components.oekofen_pellematic_compact.fetch_log", return_value="csv") as fetch, patch(
            "custom_components.oekofen_pellematic_compact.fetch_data", return_value={"pe1": {}}
        ):
            assert await hub.fetch_pellematic_data() is True
            before = hub._last_fetch_time
            assert await hub.fetch_daily_log() == "csv"
        fetch.assert_called_once_with("http://10.0.0.5:4321/pw12/all", hub._charset)
        assert hub._last_fetch_time - before >= 0.05  # it waited for its slot and took it

    asyncio.run(run())


def test_the_log_request_waits_for_a_poll_that_is_under_way():
    from custom_components.oekofen_pellematic_compact import PellematicHub

    async def run():
        hass = MagicMock()
        order = []

        async def job(function, *args):
            name = getattr(function, "__name__", "fetch_log")  # the log request is patched in tests
            order.append(f"start {name}")
            await asyncio.sleep(0.05)
            order.append(f"end {name}")
            return {"pe1": {}} if name == "fetch_data" else "csv"

        hass.async_add_executor_job = job
        hub = PellematicHub(hass, "Pellematic", "http://10.0.0.5:4321/pw12/all", 30)
        hub._min_fetch_interval = 0.0
        await asyncio.gather(hub.fetch_pellematic_data(), hub.fetch_daily_log())
        assert order == ["start fetch_data", "end fetch_data", "start fetch_log", "end fetch_log"]

    asyncio.run(run())


def test_a_started_monitor_fetches_and_a_stopped_one_cancels():
    async def run():
        hass = MagicMock()
        hass.config.language = "en"
        hub = MagicMock()
        hub.data = {}
        with patch("homeassistant.helpers.storage.Store") as store:
            store.return_value.async_load = AsyncMock(return_value=None)
            store.return_value.async_save = AsyncMock()
            monitor = DiagnosisMonitor(hass, hub, "entry", "Pellematic", notify=False)
            assert monitor._log_enabled is False
            await monitor.async_start()
            assert monitor._log_enabled is True
            monitor._log_task = MagicMock(done=lambda: False)
            await monitor.async_stop()
            monitor._log_task.cancel.assert_called_once()

    asyncio.run(run())


def _entities(diagnosis):
    from custom_components.oekofen_pellematic_compact.diagnosis_entities import create_diagnosis_sensors

    monitor = MagicMock()
    monitor.diagnosis = diagnosis
    created = create_diagnosis_sensors("Pellematic", MagicMock(), {}, monitor, {"pe1": {"L_state": 4}})
    return {entity.entity_id: entity for entity in created}


def test_log_entities_exist_once_a_log_is_there():
    assert not [e for e in _entities(Diagnosis({}, "en")) if "yesterday" in e or "ash" in e]

    diagnosis = Diagnosis({}, "en")
    diagnosis.add_daily_log(REAL)
    diagnosis.update({}, 0.0, "2026-12-06T08:00:00+01:00")
    entities = _entities(diagnosis)

    suctions = entities["sensor.pellematic_pe1_suctions_yesterday"]
    assert suctions.native_value == 1
    assert suctions.extra_state_attributes == {
        "date": "2026-12-05", "longest_minutes": 4, "total_minutes": 4, "times": ["18:19"],
        "cleanings": 4, "experimental": True,
    }
    igniter = entities["sensor.pellematic_pe1_igniter_minutes_yesterday"]
    assert igniter.native_value == 122
    assert igniter.extra_state_attributes["ignitions"] == 6
    assert igniter.extra_state_attributes["average_minutes"] == 20.3
    ash = entities["sensor.pellematic_pe1_ash_fill"]
    assert ash.native_value == 2.1
    assert ash.extra_state_attributes == {"date": "2026-12-05", "emptied": None, "per_day": None, "experimental": True}

    diagnosis.update({}, 0.0, "2026-12-09T08:00:00+01:00")  # no log for days
    assert suctions.native_value is None and igniter.native_value is None and ash.native_value is None
    assert suctions.extra_state_attributes["date"] is None


def test_no_ash_entity_without_the_ash_column():
    diagnosis = Diagnosis({}, "en")
    diagnosis.add_daily_log(_log([99] * 50, header=HEADER.replace("PE1 Ashfill[kg]", "x9")))

    assert "sensor.pellematic_pe1_ash_fill" not in _entities(diagnosis)
    assert "sensor.pellematic_pe1_suctions_yesterday" in _entities(diagnosis)


def test_a_pellematic_32_kw_with_four_circuits():
    """Discussion #218: Pellematic 32 kW, Touch V4.04b, German, suction system, no ash box.

    The widest log so far (four heating circuits, buffer, hot water, two
    feed pumps before the boiler's columns). No ash box, no hopper and no
    store set up: those columns stay constant, the ash at 0.
    """
    text = (Path(__file__).parent.parent / "fixtures" / "log_pellematic32_v404b_2026_12_09.csv").read_bytes()
    columns, rows = parse(text.decode("iso-8859-1"))
    assert boilers(columns) == ["pe1"]

    summary = summarize(columns, rows, "pe1")
    assert summary["date"] == "2026-12-09"
    assert summary["ignitions"] == 7 and summary["ignitions_failed"] == 0
    assert summary["ignition_minutes"] == [6, 4, 4, 3, 4, 4, 9]
    assert summary["igniter_minutes"] == 34 and summary["burn_minutes"] == 846
    assert summary["suctions"] == 3 and summary["suction_times"] == ["07:01", "14:33", "23:01"]
    assert summary["suction_longest"] == 5
    assert summary["cleanings"] == 2
    assert summary["ash_kg"] == 0.0


def test_a_day_with_a_negative_pressure_fault():
    """Discussion #218 (JB-Atari): the same Pellematic 32 kW, combustion chamber door left open after emptying the ash.

    The boiler reports the faults PE 1 Unterdruck 5041 and 5042 (status 11,
    Fehler1 5004100 and 5004200). The suction it started at 09:34 runs three
    times between the faults, and the ignition at 10:12 ends in the second
    fault: a failed ignition. After the door was shut it ignites at 10:25.
    """
    text = (Path(__file__).parent.parent / "fixtures" / "log_pellematic32_v404b_2026_12_12.csv").read_bytes()
    columns, rows = parse(text.decode("iso-8859-1"))
    summary = summarize(columns, rows, "pe1")
    assert summary["date"] == "2026-12-12"
    assert summary["ignitions"] == 9 and summary["ignitions_failed"] == 1
    assert summary["ignition_minutes"] == [5, 5, 4, 1, 2, 4, 4, 4, 4]
    assert summary["suctions"] == 6
    assert summary["suction_times"] == ["07:01", "09:34", "09:36", "09:39", "19:41", "23:01"]
    assert summary["suction_lengths"] == [3, 1, 1, 1, 5, 1]
    assert summary["cleanings"] == 2 and summary["ash_kg"] == 0.0


def test_a_compact_with_the_ash_measurement_off():
    """Discussion #218: a Pellematic Compact on V4.02b, German, suction system.

    The ash column is there but stays at 0.0 all day although the boiler
    burned for almost seven hours: the measurement is off. The ash entity
    then shows 0 kg, like the boiler (kept simple on purpose: an entity that
    comes and goes is worse than a 0 nobody looks at).
    """
    text = (Path(__file__).parent.parent / "fixtures" / "log_compact_v402b_2026_12_09.csv").read_bytes()
    diagnosis = Diagnosis({}, "en")
    assert diagnosis.add_daily_log(text.decode("iso-8859-1"))
    summary = diagnosis.daily_logs["pe1"].latest
    assert summary["date"] == "2026-12-09"
    assert summary["ignitions"] == 12 and summary["ignitions_failed"] == 0
    assert summary["ignition_average"] == 7.2 and summary["burn_minutes"] == 408
    assert summary["suctions"] == 2 and summary["suction_times"] == ["13:01", "19:01"]
    assert summary["cleanings"] == 3
    assert summary["ash_kg"] == 0.0

    diagnosis.update({}, 0.0, "2026-12-10T08:00:00+01:00")
    entities = _entities(diagnosis)
    assert entities["sensor.pellematic_pe1_ash_fill"].native_value == 0.0
    assert entities["sensor.pellematic_pe1_suctions_yesterday"].native_value == 2


def test_a_touch_v310d_with_a_tank_of_another_make():
    """Discussion #218: Pellematic PE15, Touch V3.10d, German, suction from a tank not made by Ökofen.

    The log has no ash column, so the ash stays unknown (None) and no ash
    entity is created; the hopper weight column stays at 0.
    """
    text = (Path(__file__).parent.parent / "fixtures" / "log_touch_v310d_2026_12_10.csv").read_bytes()
    diagnosis = Diagnosis({}, "en")
    assert diagnosis.add_daily_log(text.decode("iso-8859-1"))
    summary = diagnosis.daily_logs["pe1"].latest
    assert summary["date"] == "2026-12-10"
    assert summary["ignitions"] == 4 and summary["ignitions_failed"] == 0
    assert summary["ignition_minutes"] == [13, 3, 3, 2]
    assert summary["ignition_average"] == 5.2 and summary["ignition_longest"] == 13
    assert summary["igniter_minutes"] == 21 and summary["burn_minutes"] == 231
    assert summary["suctions"] == 1 and summary["suction_times"] == ["15:01"]
    assert summary["suction_lengths"] == [2] and summary["suction_from_start"] is False
    assert summary["cleanings"] == 0
    assert summary["ash_kg"] is None and summary["hopper_kg"] == 0.0

    diagnosis.update({}, 0.0, "2026-12-11T08:00:00+01:00")
    entities = _entities(diagnosis)
    assert entities["sensor.pellematic_pe1_suctions_yesterday"].native_value == 1
    assert "sensor.pellematic_pe1_ash_fill" not in entities


def test_every_log_entity_has_a_name_in_every_language():
    import json

    base = Path(__file__).parent.parent.parent / "custom_components" / "oekofen_pellematic_compact"
    for file in ("strings.json", "translations/en.json", "translations/de.json", "translations/fr.json"):
        names = json.loads((base / file).read_text(encoding="utf-8"))["entity"]["sensor"]
        for key in ("suctions_yesterday", "igniter_minutes_yesterday", "ash_fill", "suction_counter_yesterday"):
            assert "{number}" in names[key]["name"], (file, key)


@pytest.mark.parametrize(
    ("fixture", "counter", "reset_to", "auger"),
    [
        ("log_yesterday_2026_12_05.csv", 239, 300, 250),
        ("log_compact_v402b_2026_12_09.csv", 152, 170, 152),
        ("log_pellematic32_v404b_2026_12_12.csv", 217, 250, 583),
        ("log_touch_v300b_2026_12_08.csv", 144, 180, 164),
        ("log_touch_v310d_2026_12_10.csv", 100, 175, 101),
        ("log_touch_v404b_fr_2026_12_09.csv", 487, 499, 163),
        ("log_hybrid_greenfox_v505_2026_12_12.csv", 386, None, 0),
    ],
)
def test_the_suction_counter_counts_auger_minutes(fixture, counter, reset_to, auger):
    """Discussion #194: `Saug-Int` goes down by one in every minute the stoker auger runs.

    A suction sets it back to the interval of the Touch (the minute logged can be
    one below it). The hybrid's boiler did not burn that day: no auger minute, no reset.
    """
    text = (Path(__file__).parent.parent / "fixtures" / fixture).read_bytes().decode("iso-8859-1")
    columns, rows = parse(text)
    summary = summarize(columns, rows, "pe1")
    assert summary["suction_counter"] == counter and isinstance(summary["suction_counter"], int)
    assert summary["suction_counter_reset_to"] == reset_to
    assert summary["auger_minutes"] == auger


def test_without_the_counter_column_there_is_no_counter():
    summary = summarize(*parse(_log([99, 99, 4, 4])), "pe1")
    assert summary["suction_counter"] is None and summary["suction_counter_reset_to"] is None
    assert summary["auger_minutes"] is None


def test_the_suction_counter_entity():
    text = (Path(__file__).parent.parent / "fixtures" / "log_touch_v404b_fr_2026_12_09.csv").read_bytes()
    diagnosis = Diagnosis({}, "en")
    assert diagnosis.add_daily_log(text.decode("iso-8859-1"))
    diagnosis.update({}, 0.0, "2026-12-10T08:00:00+01:00")
    entity = _entities(diagnosis)["sensor.pellematic_pe1_suction_counter_yesterday"]
    assert entity.native_value == 487
    attributes = entity.extra_state_attributes
    assert attributes["reset_to"] == 499 and attributes["auger_minutes"] == 163
    assert attributes["date"] == "2026-12-09"


def test_no_counter_entity_without_the_column():
    diagnosis = Diagnosis({}, "en")
    assert diagnosis.add_daily_log(_log([99] * FULL_DAY_MINUTES))
    diagnosis.update({}, 0.0, "2026-12-06T08:00:00+01:00")
    assert "sensor.pellematic_pe1_suction_counter_yesterday" not in _entities(diagnosis)
