"""A heater that does not answer at start leaves the entry in 'retrying setup' (quality scale: test-before-setup).

Home Assistant then retries on its own and shows why; nothing of the
installation (diagnosis, migrations, platforms) starts half way.
"""

from unittest.mock import patch

import pytest
from homeassistant.config_entries import ConfigEntryState
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.oekofen_pellematic_compact.const import (
    CONF_API_SUFFIX,
    CONF_CHARSET,
    CONF_OLD_FIRMWARE,
    DOMAIN,
    ApiUsagePageError,
)
from tests.conftest import load_fixture

FETCH = "custom_components.oekofen_pellematic_compact.fetch_data"
PASSWORD = "s3cretPW"


@pytest.fixture(autouse=True)
def _custom_integrations(enable_custom_integrations):
    """Let Home Assistant load the integration from custom_components."""


@pytest.fixture
def expected_lingering_timers():
    """Platforms of a loaded installation keep their retry timers."""
    return True


def _entry(hass):
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=2,
        title="Pellematic",
        data={
            "host": f"http://192.0.2.1:4321/{PASSWORD}/all",
            "name": "Pellematic",
            CONF_CHARSET: "utf-8",
            CONF_API_SUFFIX: "?",
            CONF_OLD_FIRMWARE: False,
            "migration_notification_shown": True,
            "entity_id_warning_shown": True,
        },
    )
    entry.add_to_hass(hass)
    return entry


@pytest.mark.parametrize(
    "error",
    [
        OSError("timed out"),
        ApiUsagePageError("help page"),
        Exception(f"unknown url type: 'http://192.0.2.1:4321/{PASSWORD}/all?'"),
    ],
)
async def test_a_silent_heater_leaves_the_entry_retrying(hass, caplog, error):
    entry = _entry(hass)
    with patch(FETCH, side_effect=error):
        assert not await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.SETUP_RETRY
    assert "did not answer" in entry.reason
    assert PASSWORD not in entry.reason  # the reason is shown in the UI and the log
    assert not hass.states.async_entity_ids()  # no entity was created
    assert PASSWORD not in caplog.text  # nor in the log


async def test_an_empty_answer_leaves_the_entry_retrying(hass):
    entry = _entry(hass)
    with patch(FETCH, return_value={}):
        assert not await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_the_entry_loads_once_the_heater_answers(hass):
    entry = _entry(hass)
    with patch(FETCH, side_effect=OSError("timed out")):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_RETRY

    with patch(FETCH, return_value=load_fixture("api_response_ext_zx.json")):
        assert await hass.config_entries.async_reload(entry.entry_id)
        await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert entry.runtime_data.hub.data
    assert hass.states.async_entity_ids("sensor")


async def test_the_first_fetch_waits_after_the_detection_asked_the_heater(hass, caplog):
    """An entry without stored charset/suffix is detected first; the fetch right after must keep the 2.5 s."""
    entry = _entry(hass)
    data = {key: value for key, value in entry.data.items() if key not in (CONF_CHARSET, CONF_API_SUFFIX)}
    hass.config_entries.async_update_entry(entry, data=data)
    waits = []

    async def _sleep(seconds, *args, **kwargs):
        waits.append(seconds)

    with patch(
        "custom_components.oekofen_pellematic_compact._detect_api_config",
        return_value=("utf-8", "?", False),
    ), patch(FETCH, return_value=load_fixture("api_response_ext_zx.json")), patch(
        "custom_components.oekofen_pellematic_compact.asyncio.sleep", side_effect=_sleep
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    assert waits and waits[0] > 2.5
    assert entry.data[CONF_CHARSET] == "utf-8" and entry.data[CONF_API_SUFFIX] == "?"
    assert PASSWORD not in caplog.text


def test_the_password_is_masked():
    from custom_components.oekofen_pellematic_compact import _heater_address, _mask_urls

    url = f"http://192.0.2.1:4321/{PASSWORD}/all"
    assert _heater_address(url) == "192.0.2.1:4321"
    assert _mask_urls(f"unknown url type: '{url}?'") == "unknown url type: 'http://192.0.2.1:4321/***'"
    assert _mask_urls(f"failed {url}?? and HTTPS://heater.local/{PASSWORD}/pe1_x=1") == (
        "failed http://192.0.2.1:4321/*** and HTTPS://heater.local/***"
    )
    assert _mask_urls("no url here") == "no url here"
    # errors that quote only the path
    assert PASSWORD not in _mask_urls(f"URL can't contain control characters. '/{PASSWORD}/all?' (found at least ' ')")
    assert PASSWORD not in _mask_urls(f"unknown url type: '{PASSWORD}/all??'")
    assert _mask_urls("timed out") == "timed out"
    assert _mask_urls("http://192.0.2.1:4321") == "http://192.0.2.1:4321"
