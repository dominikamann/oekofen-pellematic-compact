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
async def test_a_silent_heater_leaves_the_entry_retrying(hass, error):
    entry = _entry(hass)
    with patch(FETCH, side_effect=error):
        assert not await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.SETUP_RETRY
    assert "did not answer" in entry.reason
    assert PASSWORD not in entry.reason  # the reason is shown in the UI and the log
    assert not hass.states.async_entity_ids()  # no entity was created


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
