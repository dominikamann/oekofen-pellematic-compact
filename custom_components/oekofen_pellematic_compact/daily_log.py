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
* the calculated ash in the ash box.

Format, from the one installation seen (German Touch, one boiler):

    Datum ;Zeit ;AT [°C];...;PE1 Status;...;PE1 Motor TURBINE;PE1 Motor ZUEND;...
    05.12.2026;00:03:33;-1,2;...

Semicolons, decimal commas, date and time in the first two columns, values of
boiler n in columns starting with "PEn ". `Status` is the state as a number:
1 start, 2 ignition, 3 softstart, 4 full burn, 5 run-down, 7 suction, 99 off.
Column names may differ on a Touch set to another language or on other
firmware, so every figure is worked out only from the columns that are there.

Findings (both experimental, no real case seen yet):

* A suction run of 13 minutes or more. The boiler gives up a cycle after 14
  minutes and raises fault 5043 after three of them (Ökofen fault list PE781);
  the installation seen needs 4 minutes.
* No suction on a day the boiler burned, after days on which it always sucked.
  The Touch fills the hopper once a day at a set time, together with the
  cleaning; one owner's schedule stopped unnoticed until the hopper ran empty
  (discussion #194).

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

MIN_COLUMNS = 10
FULL_DAY_MINUTES = 1200  # fewer lines: the Touch was off for part of the day
SUCTION_LONG_MINUTES = 13  # the boiler aborts a cycle after 14
FILL_MIN_BURN_MINUTES = 120  # a day with less burning needs no pellets
FILL_USUAL_DAYS = 3  # days in a row with a suction before a day without counts
MAX_AGE_DAYS = 2  # a finding lives as long as the log it comes from is this fresh
KEEP_DAYS = 14

MESSAGES = {
    "en": {
        SUCTION_LONG: "A pellet suction run took {value} min yesterday - the boiler gives up after 14 and stops with a fault after three such runs. Check the store, the suction hoses and the hopper (experimental)",
        DAILY_FILL_MISSED: "No pellet suction on {value} although the boiler burned - the daily filling did not run. Check its time on the Touch before the hopper runs empty (experimental)",
    },
    "de": {
        SUCTION_LONG: "Ein Sauglauf hat gestern {value} min gedauert - nach 14 bricht der Kessel ab, nach drei solchen Läufen geht er in Störung. Lager, Saugschläuche und Zwischenbehälter prüfen (experimentell)",
        DAILY_FILL_MISSED: "Am {value} wurde nicht gesaugt, obwohl der Kessel gebrannt hat - die tägliche Befüllung ist ausgefallen. Die Uhrzeit am Touch prüfen, bevor der Zwischenbehälter leerläuft (experimentell)",
    },
    "fr": {
        SUCTION_LONG: "Une aspiration de granulés a duré {value} min hier - la chaudière abandonne après 14 et se met en défaut après trois aspirations de ce genre. Vérifier le silo, les tuyaux d'aspiration et la trémie (expérimental)",
        DAILY_FILL_MISSED: "Aucune aspiration de granulés le {value} alors que la chaudière a fonctionné - le remplissage quotidien n'a pas eu lieu. Vérifier son heure sur le Touch avant que la trémie ne se vide (expérimental)",
    },
}

NOTIFICATION_TITLES = {
    "en": {SUCTION_LONG: "Pellet suction takes long", DAILY_FILL_MISSED: "Daily filling did not run"},
    "de": {SUCTION_LONG: "Saugen dauert lange", DAILY_FILL_MISSED: "Tägliche Befüllung ausgefallen"},
    "fr": {SUCTION_LONG: "Aspiration longue", DAILY_FILL_MISSED: "Remplissage quotidien manqué"},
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


def _day(cell: str) -> Optional[date]:
    try:
        return datetime.strptime(cell.strip(), "%d.%m.%Y").date()
    except ValueError:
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
    minute. A run that touches the first or the last line of the day is cut
    off, so its length is not known: it counts as a run but not for a length.
    """

    def column(*names: str) -> Optional[list[Optional[float]]]:
        for name in names:
            wanted = f"{boiler} {name}"
            if wanted in columns:
                index = columns.index(wanted)
                return [_float(row[index]) for row in rows]
        return None

    states = column("status")
    if states is None:
        return None
    times = [row[1].strip()[:5] for row in rows]
    last = len(rows) - 1

    def whole(run: tuple[int, int]) -> bool:
        return run[0] > 0 and run[0] + run[1] - 1 < last

    summary: dict[str, Any] = {
        "date": _day(rows[0][0]).isoformat(),
        "minutes": len(rows),
        "burn_minutes": sum(1 for state in states if state in (STATE_SOFTSTART, STATE_FULL_BURN)),
    }

    ignitions = _runs([state == STATE_IGNITION for state in states])
    lengths, failed = [], 0
    for run in ignitions:
        if not whole(run):
            continue
        lengths.append(run[1])
        if states[run[0] + run[1]] != STATE_SOFTSTART:
            failed += 1
    summary["ignitions"] = len(ignitions)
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
        summary["suctions"] = len(runs)
        summary["suction_minutes"] = sum(length for _, length in runs)
        summary["suction_longest"] = max((length for _, length in runs), default=0)
        summary["suction_times"] = [times[start] for start, _ in runs]

    cleaning = column("motor rm")
    summary["cleanings"] = len(_runs([bool(value) for value in cleaning])) if cleaning is not None else None

    for key, name in (("ash_kg", "ashfill"), ("hopper_kg", "fuellstand zwb")):
        values = [value for value in (column(name) or []) if value is not None]
        summary[key] = values[-1] if values else None
    return summary


class DailyLogHealth:
    """What the daily logs say about one boiler; keeps the last two weeks."""

    def __init__(self, stored: Optional[dict] = None) -> None:
        self.days: list[dict] = list((stored or {}).get("days", []))
        self._today: Optional[date] = None

    def as_dict(self) -> dict:
        return {"days": self.days}

    @property
    def latest(self) -> Optional[dict]:
        return self.days[-1] if self.days else None

    def add(self, summary: dict) -> None:
        """Take in the summary of a day; a day already known is replaced."""
        self.days = [day for day in self.days if day.get("date") != summary["date"]]
        self.days.append(summary)
        self.days.sort(key=lambda day: day.get("date") or "")
        del self.days[:-KEEP_DAYS]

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
            return date.fromisoformat(day["date"]) - first == timedelta(days=FILL_USUAL_DAYS)
        except (KeyError, TypeError, ValueError):
            return False

    def findings(self) -> list[dict]:
        day = self.latest
        if day is None or not self._fresh(day):
            return []
        found = []
        if (day.get("suction_longest") or 0) >= SUCTION_LONG_MINUTES:
            found.append(
                {"code": SUCTION_LONG, "status": "notice", "value": day["suction_longest"], "experimental": True}
            )
        if self._fill_missed():
            found.append(
                {"code": DAILY_FILL_MISSED, "status": "notice", "value": day["date"], "experimental": True}
            )
        return found
