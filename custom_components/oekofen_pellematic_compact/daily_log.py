"""The boiler's own log of a day, one line per minute.

Besides `/all` the Touch offers `log_yesterday`: a CSV file with one line per
minute and about 70 columns (its own help page lists the request; seen on
Touch V4.02b). It holds what the JSON interface does not report: whether the
igniter, the suction turbine and the cleaning motor ran, the ash the boiler
believes to be in the ash box, and the state of every minute. From one request
a day this module works out what a 30 second poll can only estimate:

* every ignition with its length and whether it led to a fire,
* every suction run with its time of day and length,
* the minutes the igniter was on,
* the calculated ash in the ash box,
* the suction counter (`Saug-Int`) and the minutes the stoker auger ran.

Older firmware (Touch V3.00b) answers `log_yesterday` with its help page but
serves the same file from its web server (`fetch_log_file` in `__init__.py`).
That file has no `Ashfill` column.

Format, from the installations seen (one boiler each: Condens on V3.00b and
V4.02b set to German and on V4.04b set to French, Compact on V4.02b,
Pellematic 32 kW on V4.04b - the column names are German all the same):

    Datum ;Zeit ;AT [°C];...;PE1 Status;...;PE1 Motor TURBINE;PE1 Motor ZUEND;...
    05.12.2026;00:03:33;-1,2;...

Semicolons, decimal commas, date and time in the first two columns, values of
boiler n in columns starting with "PEn ". `Status` is the state as a number:
1 start, 2 ignition, 3 softstart, 4 full burn, 5 run-down, 7 suction, 99 off.
Column names may still differ on other firmware or boilers, so every figure
is worked out only from the columns that are there.

Findings (both experimental, no real case seen yet):

* A suction run at least twice as long as this boiler's usual one, and at
  least 10 minutes. The fault list (PE781) raises fault 5043 after three
  suction cycles of 14 minutes that did not fill the hopper; the installation
  seen needs 4 minutes. The length of a cycle is a setting (one manual gives
  13 minutes as the factory value), so a fixed number of minutes would be
  wrong for boilers that always suck that long: the yardstick is the boiler's
  own usual run.
* No suction on a day the boiler burned, after three days on which it sucked
  at the same time of day. A Touch can be set to fill the hopper at a fixed
  time; one owner's schedule stopped unnoticed until the hopper ran empty
  (discussion #194). Boilers that suck on demand show no common time and are
  not judged.

Every file seen starts at about 00:03 and ends with one line of the next day
at 00:00; the minutes in between are in no file. A hopper filled by the clock
at midnight (discussion #218, Touch V3.10) shows only in that last line, so a
suction there is kept with the day and handed to the next day's summary when
that arrives (`DailyLogHealth.add`); a run going on at 00:03 is the same run.

The ash figure is the boiler's own count (`Ashfill`). A drop from one day to
the next is taken as the count having been reset ("Asche rücksetzen" on the
Touch, usually pressed when the box is emptied; emptying alone does not reset
it). With the ash measurement switched off the column stays at 0, and so
does the entity.

Plain Python, no Home Assistant imports.
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from typing import Any, Optional

SUCTION_LONG = "suction_long"
DAILY_FILL_MISSED = "daily_fill_missed"

STATE_IGNITION = 2
STATE_SOFTSTART = 3
STATE_FULL_BURN = 4
STATE_SUCTION = 7

MIN_COLUMNS = 10
FULL_DAY_MINUTES = 1200  # fewer lines: the Touch was off for part of the day
SUCTION_LONG_MIN_MINUTES = 10  # shorter is never called long
SUCTION_LONG_FACTOR = 2  # times the usual longest run of this boiler
SUCTION_USUAL_DAYS = 3  # earlier days with a suction needed to know what is usual
FILL_MIN_BURN_MINUTES = 120  # a day with less burning needs no pellets
FILL_USUAL_DAYS = 3  # days in a row with a suction at the same time before a day without counts
FILL_SAME_TIME_MINUTES = 20  # how far apart "the same time of day" may be
ASH_EMPTIED_DROP_KG = 0.5  # the count fell by this much: it was reset (box emptied)
FILE_START_LATEST_MINUTE = 5  # files start at about 00:03; a later first line follows a gap
MAX_AGE_DAYS = 2  # a finding lives as long as the log it comes from is this fresh
KEEP_DAYS = 14

MESSAGES = {
    "en": {
        SUCTION_LONG: "A pellet suction run took {value} min, much longer than usual for this boiler - three runs that do not fill the hopper end in a fault. Check the store, the suction hoses and the hopper (experimental)",
        DAILY_FILL_MISSED: "No pellet suction on {value} although the boiler burned and had sucked at the same time on the days before - check the filling time on the Touch before the hopper runs empty (experimental)",
    },
    "de": {
        SUCTION_LONG: "Ein Sauglauf hat {value} min gedauert, deutlich länger als bei diesem Kessel üblich - drei Läufe, die den Zwischenbehälter nicht füllen, enden in einer Störung. Lager, Saugschläuche und Zwischenbehälter prüfen (experimentell)",
        DAILY_FILL_MISSED: "Am {value} wurde nicht gesaugt, obwohl der Kessel gebrannt hat und an den Tagen davor zur selben Zeit gesaugt hatte - die Befüllzeit am Touch prüfen, bevor der Zwischenbehälter leerläuft (experimentell)",
    },
    "fr": {
        SUCTION_LONG: "Une aspiration de granulés a duré {value} min, bien plus que d'habitude pour cette chaudière - trois aspirations qui ne remplissent pas la trémie finissent en défaut. Vérifier le silo, les tuyaux d'aspiration et la trémie (expérimental)",
        DAILY_FILL_MISSED: "Aucune aspiration de granulés le {value} alors que la chaudière a fonctionné et aspirait à la même heure les jours précédents - vérifier l'heure de remplissage sur le Touch avant que la trémie ne se vide (expérimental)",
    },
}

NOTIFICATION_TITLES = {
    "en": {SUCTION_LONG: "Pellet suction takes long", DAILY_FILL_MISSED: "Scheduled filling did not run"},
    "de": {SUCTION_LONG: "Saugen dauert lange", DAILY_FILL_MISSED: "Geplante Befüllung ausgefallen"},
    "fr": {SUCTION_LONG: "Aspiration longue", DAILY_FILL_MISSED: "Remplissage programmé manqué"},
}

_UNIT_RE = re.compile(r"\[.*?\]")
_BOILER_RE = re.compile(r"pe(\d+)[ _]")


def _name(header: str) -> str:
    """Column name without its unit, lower case: 'PE1 FRT Ist[°C]' -> 'pe1 frt ist'."""
    return " ".join(_UNIT_RE.sub("", header).lower().split())


def _float(cell: Optional[str]) -> Optional[float]:
    try:
        return float(cell.strip().replace(",", "."))
    except (AttributeError, ValueError):
        return None


def parse(text: Any) -> Optional[tuple[list[str], list[list[str]]]]:
    """(column names, rows) of a log file, `None` for anything else.

    Rows that do not have a cell for every column are dropped; the Touch ends
    each line with a semicolon, so one empty trailing cell is normal.
    """
    if not isinstance(text, str):
        return None
    lines = [line for line in text.splitlines() if line.strip()]
    if len(lines) < 2 or lines[0].count(";") < MIN_COLUMNS:
        return None
    columns = [_name(cell) for cell in lines[0].split(";")]
    while columns and not columns[-1]:
        columns.pop()
    rows = []
    for line in lines[1:]:
        cells = line.split(";")
        if len(cells) >= len(columns) and _day(cells[0]) is not None:
            rows.append(cells[: len(columns)])
    return (columns, rows) if rows else None


# Only the first was seen. Dates with slashes are left alone: day and month
# cannot be told apart there, and a wrong guess puts a log months ahead.
_DATE_FORMATS = ("%d.%m.%Y", "%Y-%m-%d")


def _day(cell: str) -> Optional[date]:
    for pattern in _DATE_FORMATS:
        try:
            return datetime.strptime(cell.strip(), pattern).date()
        except ValueError:
            continue
    return None


def _minute_of_day(clock: str) -> Optional[int]:
    try:
        return int(clock[:2]) * 60 + int(clock[3:5])
    except (TypeError, ValueError):
        return None


def boilers(columns: list[str]) -> list[str]:
    """Names of the boilers a log has columns for: ['pe1', ...]."""
    found = {f"pe{match.group(1)}" for match in map(_BOILER_RE.match, columns) if match}
    return sorted(found, key=lambda name: int(name[2:]))


def _runs(values: list[Optional[bool]]) -> list[tuple[int, int]]:
    """(first index, length) of each stretch of True."""
    runs, start = [], None
    for index, value in enumerate(values + [False]):
        if value and start is None:
            start = index
        elif not value and start is not None:
            runs.append((start, index - start))
            start = None
    return runs


def summarize(columns: list[str], rows: list[list[str]], boiler: str) -> Optional[dict]:
    """What one boiler did on the day of the log, `None` without its state column.

    A figure whose column is missing is `None`. One line is taken as one
    minute. The file can hold a line or two of the neighbouring day; the
    figures are those of the day most lines belong to. Only the suction column
    of the next day's lines is read: a run going on from the last minute of
    the day into them is this day's run, any other is kept as `next_day` for
    `DailyLogHealth.add`. An ignition that touches the first
    or the last line of the day is cut off, so its length is not known: it
    counts as an ignition but not for a length. An ignition that a suction run
    interrupts is not an ignition of its own and no failure: the boiler ignites
    anew once the hopper is full (as in `HeaterHealth._track_ignition`).
    """
    dates = [_day(row[0]) for row in rows]
    day = max(set(dates), key=dates.count)
    next_rows = [row for row, row_day in zip(rows, dates) if row_day == day + timedelta(days=1)]
    rows = [row for row, row_day in zip(rows, dates) if row_day == day]

    def column(*names: str, lines: Optional[list[list[str]]] = None) -> Optional[list[Optional[float]]]:
        for name in names:
            wanted = f"{boiler} {name}"
            if wanted in columns:
                index = columns.index(wanted)
                return [_float(row[index]) for row in (rows if lines is None else lines)]
        return None

    states = column("status")
    if states is None:
        return None
    times = [row[1].strip()[:5] for row in rows]
    last = len(rows) - 1

    def whole(run: tuple[int, int]) -> bool:
        return run[0] > 0 and run[0] + run[1] - 1 < last

    summary: dict[str, Any] = {
        "date": day.isoformat(),
        "minutes": len(rows),
        "burn_minutes": sum(1 for state in states if state in (STATE_SOFTSTART, STATE_FULL_BURN)),
    }

    ignitions = _runs([state == STATE_IGNITION for state in states])
    lengths, failed, interrupted = [], 0, 0
    for run in ignitions:
        if not whole(run):
            continue
        after = states[run[0] + run[1]]
        if after == STATE_SUCTION:
            interrupted += 1
            continue
        lengths.append(run[1])
        if after not in (STATE_SOFTSTART, STATE_FULL_BURN):
            failed += 1
    summary["ignitions"] = len(ignitions) - interrupted
    summary["ignitions_failed"] = failed
    summary["ignition_minutes"] = lengths
    summary["ignition_average"] = round(sum(lengths) / len(lengths), 1) if lengths else None
    summary["ignition_longest"] = max(lengths) if lengths else None

    igniter = column("motor zuend")
    summary["igniter_minutes"] = sum(1 for value in igniter if value) if igniter is not None else None

    turbine = column("motor turbine")
    if turbine is None:
        summary["suctions"] = summary["suction_longest"] = summary["suction_minutes"] = None
        summary["suction_times"] = None
    else:
        runs = _runs([bool(value) for value in turbine])
        after = _runs([bool(value) for value in column("motor turbine", lines=next_rows) or []])
        continues = False  # a run of this day still going at the last line of the file
        if runs and after and runs[-1][0] + runs[-1][1] == len(rows) and after[0][0] == 0:
            joined = after.pop(0)[1]
            runs[-1] = (runs[-1][0], runs[-1][1] + joined)  # one run over midnight
            continues = joined == len(next_rows)
        summary["suctions"] = len(runs)
        summary["suction_minutes"] = sum(length for _, length in runs)
        summary["suction_longest"] = max((length for _, length in runs), default=0)
        summary["suction_times"] = [times[start] for start, _ in runs]
        summary["suction_lengths"] = [length for _, length in runs]
        # From the file's first line, and that line is the usual one a few minutes after midnight
        # (a Touch restarted at night starts its file later).
        first = _minute_of_day(times[0]) if times else None
        summary["suction_from_start"] = (
            bool(runs) and runs[0][0] == 0 and first is not None and first <= FILE_START_LATEST_MINUTE
        )
        if after or continues:
            summary["next_day"] = {
                "date": (day + timedelta(days=1)).isoformat(),
                "suction_times": [next_rows[start][1].strip()[:5] for start, _ in after],
                "suction_lengths": [length for _, length in after],
                "until_end": bool(after) and after[-1][0] + after[-1][1] == len(next_rows),
                "continues": continues,
            }

    cleaning = column("motor rm")
    summary["cleanings"] = len(_runs([bool(value) for value in cleaning])) if cleaning is not None else None

    # The suction counter (`Saug-Int`) goes down by one in every minute the stoker
    # auger runs, so it counts pellets burned, not time; a suction sets it back to
    # the interval set on the Touch (discussion #194).
    counter = [
        int(value) if value == int(value) else value for value in (column("saug-int") or []) if value is not None
    ]
    summary["suction_counter"] = counter[-1] if counter else None
    resets = [after for before, after in zip(counter, counter[1:]) if after > before]
    summary["suction_counter_reset_to"] = resets[-1] if resets else None
    auger = column("motor es")
    summary["auger_minutes"] = sum(1 for value in auger if value) if auger is not None else None

    for key, name in (("ash_kg", "ashfill"), ("hopper_kg", "fuellstand zwb")):
        values = [value for value in (column(name) or []) if value is not None]
        summary[key] = values[-1] if values else None
    return summary


class DailyLogHealth:
    """What the daily logs say about one boiler; keeps the last two weeks."""

    def __init__(self, stored: Optional[dict] = None) -> None:
        self.days: list[dict] = list((stored or {}).get("days", []))
        self.ash_emptied: Optional[str] = (stored or {}).get("ash_emptied")  # day the count dropped
        self._today: Optional[date] = None

    def as_dict(self) -> dict:
        return {"days": self.days, "ash_emptied": self.ash_emptied}

    @property
    def latest(self) -> Optional[dict]:
        return self.days[-1] if self.days else None

    def add(self, summary: dict) -> None:
        """Take in the summary of a day; a day already known is replaced.

        Suctions the day before saw at 00:00 of this day are added to it, and
        this day's own are added to the day after if that is known already.
        """
        self.days = [day for day in self.days if day.get("date") != summary["date"]]
        for day in self.days:
            carry = day.get("next_day")
            if isinstance(carry, dict) and carry.get("date") == summary["date"]:
                _carry_over(carry, summary)
            elif isinstance(summary.get("next_day"), dict) and summary["next_day"].get("date") == day.get("date"):
                _carry_over(summary["next_day"], day)
        self.days.append(summary)
        self.days.sort(key=lambda day: day.get("date") or "")
        index = self.days.index(summary)
        before = self.days[index - 1].get("ash_kg") if index else None
        ash = summary.get("ash_kg")
        if before is not None and ash is not None and ash <= before - ASH_EMPTIED_DROP_KG:
            if (self.ash_emptied or "") < summary["date"]:
                self.ash_emptied = summary["date"]
        del self.days[:-KEEP_DAYS]  # last: a day older than all that are kept goes again here

    @property
    def current(self) -> dict:
        """The latest day while it is fresh enough to be shown as the day before, else nothing."""
        day = self.latest
        return day if day is not None and self._fresh(day) else {}

    @property
    def ash_per_day(self) -> Optional[float]:
        """kg of ash a day since the count was reset (or over the days kept)."""
        days = [
            d for d in self.days
            if d.get("ash_kg") is not None and (self.ash_emptied or "") <= (d.get("date") or "")
        ]
        try:
            span = (date.fromisoformat(days[-1]["date"]) - date.fromisoformat(days[0]["date"])).days
        except (IndexError, KeyError, TypeError, ValueError):
            return None
        gained = days[-1]["ash_kg"] - days[0]["ash_kg"]
        return round(gained / span, 2) if span > 0 and gained >= 0 else None

    def set_today(self, today: date) -> None:
        self._today = today

    def _fresh(self, day: dict) -> bool:
        if self._today is None:
            return False
        try:
            age = (self._today - date.fromisoformat(day["date"])).days
        except (KeyError, TypeError, ValueError):
            return False
        return 0 <= age <= MAX_AGE_DAYS

    def _fill_missed(self) -> bool:
        day = self.latest
        if (
            day.get("suctions") != 0
            or (day.get("minutes") or 0) < FULL_DAY_MINUTES
            or (day.get("burn_minutes") or 0) < FILL_MIN_BURN_MINUTES
        ):
            return False
        before = self.days[-1 - FILL_USUAL_DAYS : -1]
        if len(before) < FILL_USUAL_DAYS or not all((d.get("suctions") or 0) > 0 for d in before):
            return False
        # The usual days have to be the days right before, not weeks ago.
        try:
            first = date.fromisoformat(before[0]["date"])
            if date.fromisoformat(day["date"]) - first != timedelta(days=FILL_USUAL_DAYS):
                return False
        except (KeyError, TypeError, ValueError):
            return False
        # A filling by the clock shows as a suction at the same time on each of
        # those days. A boiler that sucks when its hopper is empty has no such time.
        clocks = [
            [m for m in map(_minute_of_day, d.get("suction_times") or []) if m is not None] for d in before
        ]
        return any(
            all(any(_minutes_apart(other, start) <= FILL_SAME_TIME_MINUTES for other in times) for times in clocks[1:])
            for start in clocks[0]
        )

    def _suction_long(self) -> bool:
        day = self.latest
        longest = day.get("suction_longest") or 0
        usual = sorted(
            d["suction_longest"] for d in self.days[:-1] if (d.get("suctions") or 0) > 0 and d.get("suction_longest")
        )
        if longest < SUCTION_LONG_MIN_MINUTES or len(usual) < SUCTION_USUAL_DAYS:
            return False
        return longest >= SUCTION_LONG_FACTOR * usual[len(usual) // 2]

    def findings(self) -> list[dict]:
        day = self.latest
        if day is None or not self._fresh(day):
            return []
        found = []
        if self._suction_long():
            found.append(
                {"code": SUCTION_LONG, "status": "notice", "value": day["suction_longest"], "experimental": True}
            )
        if self._fill_missed():
            found.append(
                {"code": DAILY_FILL_MISSED, "status": "notice", "value": day["date"], "experimental": True}
            )
        return found


def _minutes_apart(first: int, second: int) -> int:
    """Minutes between two times of day, over midnight too: 23:55 and 00:05 are 10 apart."""
    apart = abs(first - second) % 1440
    return min(apart, 1440 - apart)


def _carry_over(carry: dict, summary: dict) -> None:
    """Add the suctions a log saw at 00:00 of the next day to that day's summary.

    Once only, and not to a summary without its run lengths (stored before
    they were kept). A run at the very end of the carried lines and one at the
    very start of the day are one run: the minutes between are in no file. If
    the day before's own last run reached that end (`continues`), the day's
    first run is its continuation and was counted there.
    """
    times, lengths = summary.get("suction_times"), summary.get("suction_lengths")
    carried_times, carried_lengths = carry.get("suction_times"), carry.get("suction_lengths")
    if (
        summary.get("carried_over")
        or not _runs_list(times, lengths)
        or not _runs_list(carried_times, carried_lengths)
        or not (carried_times or carry.get("continues") is True)
    ):
        return
    times, lengths = list(times), list(lengths)
    carried_times, carried_lengths = list(carried_times), list(carried_lengths)
    if summary.get("suction_from_start") and lengths:
        if carry.get("continues") is True:
            del times[0], lengths[0]
        elif carry.get("until_end") and carried_times:
            times[0] = carried_times.pop()
            lengths[0] += carried_lengths.pop()
    times, lengths = carried_times + times, carried_lengths + lengths
    summary.update(
        suctions=len(times),
        suction_times=times,
        suction_lengths=lengths,
        suction_minutes=sum(lengths),
        suction_longest=max(lengths, default=0),
        carried_over=True,
    )


def _runs_list(times: Any, lengths: Any) -> bool:
    """Times and lengths of suction runs as a summary keeps them; anything else is left alone."""
    return (
        isinstance(times, list)
        and isinstance(lengths, list)
        and len(times) == len(lengths)
        and all(isinstance(t, str) for t in times)
        and all(isinstance(n, int) and not isinstance(n, bool) for n in lengths)
    )
