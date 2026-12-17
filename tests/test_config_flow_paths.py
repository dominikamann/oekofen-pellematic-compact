"""Every way through the setup and reconfigure dialogs, run through Home Assistant's flow manager.

The heater is replaced by `_fetch_api_data`; everything else - form, errors,
recovery, entry creation, reconfiguration - is Home Assistant's real flow
handling. The quality scale's config-flow-test-coverage rule asks that each
error also shows the user can recover from it.
"""

from unittest.mock import patch

import pytest
from homeassistant import config_entries
from homeassistant.const import CONF_HOST, CONF_NAME, CONF_SCAN_INTERVAL
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.oekofen_pellematic_compact.config_flow import (
    OekofenPellematicCompactConfigFlow,
    host_valid,
)
from custom_components.oekofen_pellematic_compact.const import (
    CONF_API_SUFFIX,
    CONF_CHARSET,
    CONF_NOTIFICATIONS,
    CONF_OLD_FIRMWARE,
    DEFAULT_HOST,
    DOMAIN,
)
from custom_components.oekofen_pellematic_compact.const import ApiUsagePageError
from tests.conftest import load_fixture

URL = "http://192.168.1.50:4321/pw12/all"
HEATER = load_fixture("api_response_base_da.json")


@pytest.fixture(autouse=True)
def _custom_integrations(enable_custom_integrations):
    """Let Home Assistant load the integration from custom_components."""


@pytest.fixture
async def no_setup(hass):
    """Creating or reloading an entry must not start the integration."""
    with patch("custom_components.oekofen_pellematic_compact.async_setup_entry", return_value=True), patch(
        "custom_components.oekofen_pellematic_compact.async_unload_entry", return_value=True
    ):
        yield
        for entry in hass.config_entries.async_entries(DOMAIN):
            await hass.config_entries.async_unload(entry.entry_id)


def _heater(answer=None, error=None):
    """Replace the request to the heater: (data, charset, suffix, old firmware) or an exception."""
    if error is not None:
        return patch.object(OekofenPellematicCompactConfigFlow, "_fetch_api_data", side_effect=error)
    return patch.object(
        OekofenPellematicCompactConfigFlow,
        "_fetch_api_data",
        return_value=answer or (HEATER, "utf-8", "?", False),
    )


async def _start(hass):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "user"
    assert result["errors"] == {}
    return result


async def _submit(hass, result, **fields):
    return await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_HOST: URL, CONF_NAME: "pellematic", **fields})


def _entry(hass, **data):
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=2,
        unique_id=URL,
        title="pellematic",
        data={CONF_NAME: "pellematic", CONF_HOST: URL, CONF_SCAN_INTERVAL: 30, CONF_CHARSET: "utf-8",
              CONF_API_SUFFIX: "?", CONF_OLD_FIRMWARE: False, CONF_NOTIFICATIONS: True, **data},
    )
    entry.add_to_hass(hass)
    return entry


# --- setup -----------------------------------------------------------------


async def test_setup_creates_the_entry_with_what_it_detected(hass, no_setup):
    result = await _start(hass)
    with _heater():
        result = await _submit(hass, result, **{CONF_HOST: URL + "??"})

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "pellematic"
    data = result["data"]
    assert data[CONF_HOST] == URL  # the suffix is stored apart
    assert data[CONF_API_SUFFIX] == "?" and data[CONF_CHARSET] == "utf-8" and data[CONF_OLD_FIRMWARE] is False
    assert data["num_of_heating_circuits"] >= 1
    assert result["result"].unique_id == URL


async def test_setup_keeps_a_charset_the_user_chose(hass, no_setup):
    result = await _start(hass)
    with _heater():
        result = await _submit(hass, result, **{CONF_CHARSET: "windows-1252"})
    assert result["data"][CONF_CHARSET] == "windows-1252"


async def test_setup_passes_a_forced_old_firmware_to_the_request(hass, no_setup):
    result = await _start(hass)
    with _heater((HEATER, "utf-8", "??", True)) as fetch:
        result = await _submit(hass, result, **{CONF_OLD_FIRMWARE: True})
    assert fetch.call_args.args[-1] is True
    assert result["data"][CONF_OLD_FIRMWARE] is True and result["data"][CONF_API_SUFFIX] == "??"


async def test_an_unknown_charset_is_reported_and_can_be_corrected(hass, no_setup):
    result = await _start(hass)
    with _heater() as fetch:
        result = await _submit(hass, result, **{CONF_CHARSET: "klingon"})
        assert result["type"] is FlowResultType.FORM and result["errors"] == {CONF_CHARSET: "invalid_charset"}
        fetch.assert_not_called()

        result = await _submit(hass, result, **{CONF_CHARSET: "utf-8"})
    assert result["type"] is FlowResultType.CREATE_ENTRY


@pytest.mark.parametrize("url", [DEFAULT_HOST, "192.168.1.50:4321/pw12/all", "ftp://192.168.1.50/pw12/all", "http:///all", ""])
async def test_a_url_that_cannot_be_the_heater_is_reported_and_can_be_corrected(hass, no_setup, url):
    result = await _start(hass)
    with _heater() as fetch:
        result = await _submit(hass, result, **{CONF_HOST: url})
        assert result["type"] is FlowResultType.FORM and result["errors"] == {CONF_HOST: "invalid_host_ip"}
        fetch.assert_not_called()

        result = await _submit(hass, result)
    assert result["type"] is FlowResultType.CREATE_ENTRY


@pytest.mark.parametrize(
    ("error", "code"),
    [(OSError("timed out"), "cannot_connect"), (ApiUsagePageError("help page"), "usage_page")],
)
async def test_a_heater_that_does_not_answer_is_reported_and_setup_can_be_retried(hass, no_setup, error, code):
    result = await _start(hass)
    with _heater(error=error):
        result = await _submit(hass, result)
    assert result["type"] is FlowResultType.FORM and result["errors"] == {"base": code}

    with _heater():
        result = await _submit(hass, result)
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_an_answer_without_any_component_is_reported_as_no_connection(hass, no_setup):
    result = await _start(hass)
    with _heater(({"foo": {}}, "utf-8", "?", False)):
        result = await _submit(hass, result)
    assert result["type"] is FlowResultType.FORM and result["errors"] == {"base": "cannot_connect"}


async def test_the_same_url_twice_is_refused(hass, no_setup):
    _entry(hass)
    result = await _start(hass)
    with _heater() as fetch:
        result = await _submit(hass, result)
    assert result["type"] is FlowResultType.FORM and result["errors"] == {CONF_HOST: "already_configured"}
    fetch.assert_not_called()


async def test_the_same_heater_with_a_suffix_is_refused_as_already_configured(hass, no_setup):
    """The URL differs only by '??'; the unique ID check must abort, not report a failed connection."""
    _entry(hass)
    result = await _start(hass)
    with _heater():
        result = await _submit(hass, result, **{CONF_HOST: URL + "??"})
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "already_configured"
    assert len(hass.config_entries.async_entries(DOMAIN)) == 1


# --- reconfigure -----------------------------------------------------------


async def _reconfigure(hass, entry):
    result = await entry.start_reconfigure_flow(hass)
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "reconfigure"
    return result


async def _change(hass, result, **fields):
    return await hass.config_entries.flow.async_configure(result["flow_id"], fields)


async def test_reconfigure_stores_new_settings_and_what_it_detected(hass, no_setup):
    entry = _entry(hass)
    result = await _reconfigure(hass, entry)
    with _heater((HEATER, "iso-8859-1", "?", False)):
        result = await _change(hass, result, **{CONF_HOST: "http://192.168.1.51:4321/pw12/all?", CONF_SCAN_INTERVAL: 60})

    assert result["type"] is FlowResultType.ABORT and result["reason"] == "reconfiguration_successful"
    assert entry.data[CONF_HOST] == "http://192.168.1.51:4321/pw12/all"
    assert entry.data[CONF_SCAN_INTERVAL] == 60
    assert entry.data[CONF_CHARSET] == "iso-8859-1"  # new host: detected again
    assert entry.data["num_of_heating_circuits"] >= 1


async def test_reconfigure_reports_an_unknown_charset_and_recovers(hass, no_setup):
    entry = _entry(hass)
    result = await _reconfigure(hass, entry)
    result = await _change(hass, result, **{CONF_CHARSET: "klingon"})
    assert result["type"] is FlowResultType.FORM and result["errors"] == {CONF_CHARSET: "invalid_charset"}

    with _heater():
        result = await _change(hass, result, **{CONF_CHARSET: "utf-8"})
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "reconfiguration_successful"


async def test_reconfigure_reports_a_wrong_url_and_recovers(hass, no_setup):
    entry = _entry(hass)
    result = await _reconfigure(hass, entry)
    result = await _change(hass, result, **{CONF_HOST: "192.168.1.50/pw12/all"})
    assert result["type"] is FlowResultType.FORM and result["errors"] == {CONF_HOST: "invalid_host_ip"}

    with _heater():
        result = await _change(hass, result, **{CONF_HOST: URL})
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "reconfiguration_successful"


@pytest.mark.parametrize(
    ("error", "code"),
    [(OSError("timed out"), "cannot_connect"), (ApiUsagePageError("help page"), "usage_page")],
)
async def test_reconfigure_reports_a_silent_heater_and_keeps_the_entry(hass, no_setup, error, code):
    entry = _entry(hass)
    before = dict(entry.data)
    result = await _reconfigure(hass, entry)
    with _heater(error=error):
        result = await _change(hass, result, **{CONF_SCAN_INTERVAL: 45})
    assert result["type"] is FlowResultType.FORM and result["errors"] == {"base": code}
    assert dict(entry.data) == before

    with _heater():
        result = await _change(hass, result, **{CONF_SCAN_INTERVAL: 45})
    assert result["type"] is FlowResultType.ABORT and entry.data[CONF_SCAN_INTERVAL] == 45


async def test_reconfigure_switches_notifications_without_asking_the_heater(hass, no_setup):
    entry = _entry(hass)
    result = await _reconfigure(hass, entry)
    with _heater(error=OSError("heater off")) as fetch:
        result = await _change(hass, result, **{CONF_NOTIFICATIONS: False})
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "reconfiguration_successful"
    assert entry.data[CONF_NOTIFICATIONS] is False
    fetch.assert_not_called()


# --- the URL check on its own ----------------------------------------------


@pytest.mark.parametrize(
    ("url", "valid"),
    [
        (URL, True),
        (URL + "?", True),
        ("  " + URL + "  ", True),
        ("https://heater.local:4321/pw12/all", True),
        ("http://[fd00::5]:4321/pw12/all", True),
        (DEFAULT_HOST, False),
        ("192.168.1.50:4321/pw12/all", False),
        ("ftp://192.168.1.50/pw12/all", False),
        ("http:///all", False),
        ("http://[broken/all", False),
        ("", False),
    ],
)
def test_host_valid(url, valid):
    assert host_valid(url) is valid


async def test_reconfigure_without_an_entry_aborts(hass):
    """Defensive aborts for a reconfigure flow started without (or with a vanished) entry."""
    flow = OekofenPellematicCompactConfigFlow()
    flow.hass = hass
    flow.context = {}
    assert (await flow.async_step_reconfigure())["reason"] == "missing_entry_id"

    flow.context = {"entry_id": "gone"}
    assert (await flow.async_step_reconfigure())["reason"] == "entry_not_found"
