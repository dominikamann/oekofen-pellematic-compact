"""Config-flow auto-detect must decouple suffix from metadata (issue #191).

The US firmware 3.10 case: '?' returns valid bare JSON, '??' drops the
connection. Auto-detection must keep '?' instead of forcing '??'.
"""
import http.client
import json

import pytest

import custom_components.oekofen_pellematic_compact.config_flow as cf


class _FakeResponse:
    def __init__(self, data: bytes):
        self._data = data

    def read(self):
        return self._data

    def close(self):
        pass


def _install_urlopen(monkeypatch, *, single=None, double=None, single_exc=None, double_exc=None):
    def _urlopen(req, timeout=None):
        url = req.full_url if hasattr(req, "full_url") else str(req)
        if url.endswith("??"):
            if double_exc is not None:
                raise double_exc
            if double is None:
                raise http.client.IncompleteRead(b"")
            return _FakeResponse(double)
        if single_exc is not None:
            raise single_exc
        if single is None:
            raise http.client.IncompleteRead(b"")
        return _FakeResponse(single)

    monkeypatch.setattr(cf.urllib.request, "urlopen", _urlopen)


HOST = "http://192.168.1.50:4321/passw/all"
_MODERN = json.dumps({"system": {"L_ambient": {"val": "98", "unit": "C", "factor": "0.1"}}}).encode()
_BARE = json.dumps({"system": {"L_ambient": "98"}, "pe1": {"L_temp_act": "813"}}).encode()


def _autodetect(flow):
    # detect_charset=True, detect_api_suffix=True, user_old_firmware=None (auto)
    return flow._fetch_api_data(HOST)


def test_flow_modern_uses_single(monkeypatch):
    _install_urlopen(monkeypatch, single=_MODERN)
    flow = cf.OekofenPellematicCompactConfigFlow()
    data, charset, suffix, old_fw = _autodetect(flow)
    assert suffix == "?"
    assert old_fw is False


def test_flow_us310_keeps_single_when_double_drops(monkeypatch):
    _install_urlopen(
        monkeypatch,
        single=_BARE,
        double_exc=http.client.IncompleteRead(b"", 3112),
    )
    flow = cf.OekofenPellematicCompactConfigFlow()
    data, charset, suffix, old_fw = _autodetect(flow)
    assert suffix == "?", "US 3.10 auto-detect must keep '?' - '??' drops the connection"
    assert old_fw is True


def test_flow_euro_old_prefers_double_metadata(monkeypatch):
    _install_urlopen(monkeypatch, single=_BARE, double=_MODERN)
    flow = cf.OekofenPellematicCompactConfigFlow()
    data, charset, suffix, old_fw = _autodetect(flow)
    assert suffix == "??"
    assert old_fw is True


def test_flow_both_suffixes_failing_raises(monkeypatch):
    _install_urlopen(monkeypatch, single_exc=OSError("no route"), double_exc=OSError("no route"))
    flow = cf.OekofenPellematicCompactConfigFlow()
    with pytest.raises(Exception):
        _autodetect(flow)


def test_flow_double_only_when_single_fails(monkeypatch):
    _install_urlopen(monkeypatch, single_exc=OSError("reset"), double=_BARE)
    flow = cf.OekofenPellematicCompactConfigFlow()
    data, charset, suffix, old_fw = _autodetect(flow)
    assert suffix == "??" and old_fw is True and "pe1" in data


@pytest.mark.parametrize(("forced", "suffix"), [(True, "??"), (False, "?")])
def test_flow_user_choice_forces_the_suffix(monkeypatch, forced, suffix):
    asked = []

    def _urlopen(req, timeout=None):
        asked.append(req.full_url)
        return _FakeResponse(_MODERN)

    monkeypatch.setattr(cf.urllib.request, "urlopen", _urlopen)
    data, charset, used, old_fw = cf.OekofenPellematicCompactConfigFlow()._fetch_api_data(HOST, forced)
    assert used == suffix and old_fw is forced
    assert asked == [HOST + suffix]  # no probing of the other suffix


@pytest.mark.parametrize(
    ("error", "message"),
    [
        (lambda: cf.urllib.error.HTTPError(HOST, 429, "Too Many Requests", None, None), "rate limiting"),
        (lambda: cf.urllib.error.HTTPError(HOST, 500, "Server Error", None, None), "HTTP error 500"),
        (lambda: cf.urllib.error.URLError("no route to host"), "Connection failed"),
    ],
)
def test_request_errors_are_told_apart(monkeypatch, error, message):
    def _urlopen(req, timeout=None):
        raise error()

    monkeypatch.setattr(cf.urllib.request, "urlopen", _urlopen)
    with pytest.raises(Exception, match=message):
        cf.OekofenPellematicCompactConfigFlow()._fetch_with_suffix(HOST, "?")


def test_request_without_detection_decodes_with_the_flow_charset(monkeypatch):
    _install_urlopen(monkeypatch, single=_MODERN)
    assert cf.OekofenPellematicCompactConfigFlow()._fetch_with_suffix(HOST, "?") == json.loads(_MODERN)


def test_the_flow_logs_no_password(monkeypatch, caplog):
    import logging

    secret = "Zz9secret"
    url = f"http://192.168.1.50:4321/{secret}/all"

    def _urlopen(req, timeout=None):
        raise ValueError(f"unknown url type: '{secret}/all?'")

    monkeypatch.setattr(cf.urllib.request, "urlopen", _urlopen)
    caplog.set_level(logging.DEBUG)
    with pytest.raises(Exception):
        cf.OekofenPellematicCompactConfigFlow()._fetch_api_data(url)
    assert caplog.text and secret not in caplog.text
