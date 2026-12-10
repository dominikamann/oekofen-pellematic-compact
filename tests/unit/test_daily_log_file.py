"""The log file of older firmware, fetched from the Touch's web server (discussion #218).

A Touch V3.00b answers `log_yesterday` with its help page, but serves the same
CSV without a password at `http://<touch>/logfiles/pelletronic/touch_YYYYMMDD.csv`.
`tests/fixtures/log_touch_v300b_2026_12_08.csv` is such a file, untouched
(Latin-1): a Pellematic Condens, German, suction system, no `Ashfill` column,
five ignitions, one suction run of four minutes at 19:01.

A Touch V4.02b redirects that path to my.oekofen.info. The fallback must never
follow it, never read more than a day's log and never break the poll.
"""

from __future__ import annotations

import asyncio
import threading
import urllib.error
from datetime import date, datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import pytest_socket

from custom_components.oekofen_pellematic_compact import (
    LOG_FILE_MAX_BYTES,
    fetch_log_file,
    log_file_url,
)
from custom_components.oekofen_pellematic_compact import daily_log
from custom_components.oekofen_pellematic_compact.diagnosis import (
    LOG_MAX_ATTEMPTS,
    Diagnosis,
    DiagnosisMonitor,
)

FILE = Path(__file__).parent.parent / "fixtures" / "log_touch_v300b_2026_12_08.csv"
RAW = FILE.read_bytes()
TEXT = RAW.decode("iso-8859-1")
HELP_PAGE = "Oekofen JSON Interface   V3.00b   http://www.oekofen.at\n\nusage:\nhttp://touch_ip:JSON_port/password/command\n"
DAY = date(2026, 12, 8)


# ------------------------------------------------------------------ the file itself


def test_the_file_of_a_touch_v300b_is_read():
    columns, rows = daily_log.parse(TEXT)
    assert daily_log.boilers(columns) == ["pe1"]
    summary = daily_log.summarize(columns, rows, "pe1")
    assert summary["date"] == "2026-12-08"
    assert summary["ignitions"] == 5
    assert summary["ignitions_failed"] == 0
    assert summary["ignition_average"] == 6.2
    assert summary["suctions"] == 1
    assert summary["suction_times"] == ["19:01"]
    assert summary["suction_longest"] == 4
    assert summary["ash_kg"] is None  # no Ashfill column on this firmware


def test_the_file_is_latin_1():
    assert b"\xb0C" in RAW  # the degree sign as one byte
    with pytest.raises(UnicodeDecodeError):
        RAW.decode("utf-8")


# ------------------------------------------------------------------ the URL


@pytest.mark.parametrize(
    "configured,expected",
    [
        ("http://10.0.0.5:4321/pw12/all", "http://10.0.0.5/logfiles/pelletronic/touch_20261208.csv"),
        (" http://10.0.0.5:4321/pw12/all?? ", "http://10.0.0.5/logfiles/pelletronic/touch_20261208.csv"),
        ("https://touch.local:4321/pw12/all", "http://touch.local/logfiles/pelletronic/touch_20261208.csv"),
        ("http://[fe80::1]:4321/pw/all", "http://[fe80::1]/logfiles/pelletronic/touch_20261208.csv"),
        ("http://user:secret@10.0.0.5:4321/pw/all", "http://10.0.0.5/logfiles/pelletronic/touch_20261208.csv"),
    ],
)
def test_log_file_url(configured, expected):
    assert log_file_url(configured, DAY) == expected


@pytest.mark.parametrize("configured", ["", "10.0.0.5:4321/pw/all", "ftp://10.0.0.5/pw/all", "http://[broken/pw", None])
def test_no_log_file_url_without_a_host(configured):
    assert log_file_url(configured, DAY) is None


def test_the_password_never_goes_into_the_file_url():
    assert "pw12" not in log_file_url("http://10.0.0.5:4321/pw12/all", DAY)


def test_fetch_without_a_host_raises_and_does_not_touch_the_network():
    with patch("urllib.request.build_opener") as opener, pytest.raises(ValueError):
        fetch_log_file("not a url", DAY)
    opener.assert_not_called()


# ------------------------------------------------------------------ fetching from a web server


class _Touch(BaseHTTPRequestHandler):
    """Answers like a Touch: the file, a redirect to the cloud, or too much."""

    def do_GET(self):  # noqa: N802
        if self.path.endswith("redirect.csv"):
            self.send_response(301)
            self.send_header("Location", "https://my.oekofen.info/app/")
            self.end_headers()
        elif self.path.endswith("huge.csv"):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"x" * (LOG_FILE_MAX_BYTES + 10))
        elif self.path.endswith("missing.csv"):
            self.send_response(404)
            self.end_headers()
        else:
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.end_headers()
            self.wfile.write(RAW)

    def log_message(self, *args):
        pass


@pytest.fixture
def touch():
    """A web server on 127.0.0.1 that `log_file_url` is pointed at (the real one always uses port 80)."""
    pytest_socket.enable_socket()  # Home Assistant's test plugin blocks sockets; this test needs a local one
    server = HTTPServer(("127.0.0.1", 0), _Touch)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    yield lambda name: patch(
        "custom_components.oekofen_pellematic_compact.log_file_url", return_value=f"{base}/{name}"
    )
    server.shutdown()
    server.server_close()
    pytest_socket.socket_allow_hosts(["127.0.0.1"])
    pytest_socket.disable_socket(allow_unix_socket=True)


def test_the_file_is_fetched_and_decoded(touch):
    with touch("touch_20261208.csv"):
        assert fetch_log_file("http://10.0.0.5:4321/pw/all", DAY) == TEXT


def test_a_redirect_to_the_cloud_is_not_followed(touch):
    with touch("redirect.csv"), pytest.raises(urllib.error.HTTPError) as error:
        fetch_log_file("http://10.0.0.5:4321/pw/all", DAY)
    assert error.value.code == 301


def test_an_answer_larger_than_a_day_is_refused(touch):
    with touch("huge.csv"), pytest.raises(ValueError):
        fetch_log_file("http://10.0.0.5:4321/pw/all", DAY)


def test_a_missing_file_raises(touch):
    with touch("missing.csv"), pytest.raises(urllib.error.HTTPError):
        fetch_log_file("http://10.0.0.5:4321/pw/all", DAY)


# ------------------------------------------------------------------ the diagnosis falls back to it


def _monitor(file_text=None, file_error=None):
    hass = MagicMock()
    hass.config.language = "en"
    tasks = []
    hass.async_create_background_task = lambda coro, name: tasks.append(coro) or MagicMock(done=lambda: True)
    hub = MagicMock()
    hub.data = {}
    hub.fetch_daily_log = AsyncMock(return_value=HELP_PAGE)
    hub.fetch_daily_log_file = AsyncMock(return_value=file_text, side_effect=file_error)
    with patch("homeassistant.helpers.storage.Store"):
        monitor = DiagnosisMonitor(hass, hub, "entry", "Pellematic", notify=False)
    monitor.diagnosis = Diagnosis(None, "en")
    monitor._save_soon = MagicMock()
    monitor._log_enabled = True

    def tick(when):
        monitor._fetch_log_if_due(datetime.fromisoformat(when))
        while tasks:
            asyncio.run(tasks.pop(0))

    return monitor, hub, hass, tick


def test_a_touch_without_log_yesterday_gets_the_file_of_yesterday():
    monitor, hub, hass, tick = _monitor(TEXT)

    tick("2026-12-09T08:00:00")

    hub.fetch_daily_log_file.assert_awaited_once_with(DAY)
    assert monitor.diagnosis.daily_logs["pe1"].latest["date"] == "2026-12-08"
    assert monitor._log_done_day == "2026-12-09"
    hass.loop.call_later.assert_called_once()  # the entities of the log appear


@pytest.mark.parametrize(
    "file_text,file_error",
    [
        (None, urllib.error.HTTPError("u", 301, "Moved", {}, None)),  # V4.02b: off to the cloud
        (None, urllib.error.HTTPError("u", 302, "Found", {}, None)),
        (None, ValueError("answer too large for a daily log")),
        (None, ValueError("no host in the configured URL")),
        ("<!DOCTYPE html><html>my.oekofen.info</html>", None),
        (HELP_PAGE, None),
        (None, None),
    ],
)
def test_a_definite_no_is_asked_once_and_never_breaks(file_text, file_error):
    monitor, hub, hass, tick = _monitor(file_text, file_error)

    for when in ("2026-12-09T08:00:00", "2026-12-09T12:00:00", "2026-12-10T08:00:00"):
        monitor._log_last_attempt -= 7200
        tick(when)

    assert hub.fetch_daily_log.await_count == 1
    assert hub.fetch_daily_log_file.await_count == 1
    assert monitor._log_unsupported
    assert monitor.diagnosis.daily_logs == {}
    hass.loop.call_later.assert_not_called()


@pytest.mark.parametrize(
    "file_error",
    [
        OSError("connection refused"),
        TimeoutError("timed out"),
        urllib.error.URLError("unreachable"),
        urllib.error.HTTPError("u", 404, "Not Found", {}, None),  # the Touch was off yesterday
        urllib.error.HTTPError("u", 500, "Error", {}, None),
        RuntimeError("anything else"),
    ],
)
def test_a_failure_is_retried_like_any_failed_request_but_not_endlessly(file_error):
    monitor, hub, hass, tick = _monitor(file_error=file_error)

    tick("2026-12-09T08:00:00")
    tick("2026-12-09T08:01:00")
    assert hub.fetch_daily_log_file.await_count == 1  # not with the next poll
    for attempt in range(LOG_MAX_ATTEMPTS + 2):
        monitor._log_last_attempt -= 7200
        tick(f"2026-12-09T{9 + attempt:02d}:00:00")
    assert hub.fetch_daily_log_file.await_count == LOG_MAX_ATTEMPTS
    assert not monitor._log_unsupported

    hub.fetch_daily_log_file.side_effect = None
    hub.fetch_daily_log_file.return_value = TEXT
    monitor._log_last_attempt -= 7200
    tick("2026-12-10T08:00:00")
    assert hub.fetch_daily_log.await_count == LOG_MAX_ATTEMPTS + 1  # every attempt asks log_yesterday first
    assert monitor.diagnosis.daily_logs["pe1"].latest["date"] == "2026-12-08"


def test_a_touch_with_log_yesterday_never_asks_for_the_file():
    monitor, hub, hass, tick = _monitor(TEXT)
    hub.fetch_daily_log.return_value = TEXT

    tick("2026-12-09T08:00:00")

    hub.fetch_daily_log_file.assert_not_awaited()
    assert monitor.diagnosis.daily_logs["pe1"].latest["date"] == "2026-12-08"


def test_a_log_yesterday_answer_too_large_is_not_asked_again_that_day():
    monitor, hub, hass, tick = _monitor(TEXT)
    hub.fetch_daily_log.side_effect = ValueError("answer too large for a daily log")

    tick("2026-12-09T08:00:00")
    monitor._log_last_attempt -= 7200
    tick("2026-12-09T10:00:00")

    assert hub.fetch_daily_log.await_count == 1
    hub.fetch_daily_log_file.assert_not_awaited()
    assert monitor._log_done_day == "2026-12-09"
