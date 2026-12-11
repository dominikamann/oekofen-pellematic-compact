"""The actions exist once from the start, before and without any installation (quality scale: action-setup).

Registered in async_setup, they must check at call time whether the
installation they act on is loaded, and say so if not.
"""

from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.exceptions import ServiceValidationError
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.oekofen_pellematic_compact.const import (
    CONF_API_SUFFIX,
    CONF_CHARSET,
    CONF_OLD_FIRMWARE,
    DOMAIN,
)
from tests.conftest import load_fixture

FETCH = "custom_components.oekofen_pellematic_compact.fetch_data"
REDISCOVER = "custom_components.oekofen_pellematic_compact.rediscover_and_update_entry"
ACTIONS = ("rediscover_components", "generate_dashboard")


@pytest.fixture(autouse=True)
def _custom_integrations(enable_custom_integrations):
    """Let Home Assistant load the integration from custom_components."""


@pytest.fixture
def expected_lingering_timers():
    """Platforms of a loaded installation keep their retry timers."""
    return True


def _entry(hass, name="Pellematic"):
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=2,
        title=name,
        data={
            "host": f"http://192.0.2.1:4321/{name}/all",
            "name": name,
            CONF_CHARSET: "utf-8",
            CONF_API_SUFFIX: "?",
            CONF_OLD_FIRMWARE: False,
            "migration_notification_shown": True,
            "entity_id_warning_shown": True,
        },
    )
    entry.add_to_hass(hass)
    return entry


async def _load(hass, entry):
    with patch(FETCH, return_value=load_fixture("api_response_ext_zx.json")):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()


async def test_the_actions_exist_without_any_installation(hass):
    assert await async_setup_component(hass, DOMAIN, {})
    for action in ACTIONS:
        assert hass.services.has_service(DOMAIN, action), action


async def test_rediscover_without_a_loaded_installation_says_so(hass):
    assert await async_setup_component(hass, DOMAIN, {})
    with pytest.raises(ServiceValidationError, match="no loaded"):
        await hass.services.async_call(DOMAIN, "rediscover_components", {}, blocking=True)

    _entry(hass)  # added, never loaded
    with pytest.raises(ServiceValidationError, match="no loaded"):
        await hass.services.async_call(DOMAIN, "rediscover_components", {}, blocking=True)


async def test_rediscover_names_an_unknown_or_unloaded_installation(hass):
    assert await async_setup_component(hass, DOMAIN, {})
    entry = _entry(hass)
    with pytest.raises(ServiceValidationError, match="no Ökofen config entry"):
        await hass.services.async_call(
            DOMAIN, "rediscover_components", {"config_entry_id": "nope"}, blocking=True
        )
    with pytest.raises(ServiceValidationError, match="not loaded"):
        await hass.services.async_call(
            DOMAIN, "rediscover_components", {"config_entry_id": entry.entry_id}, blocking=True
        )


async def test_generate_dashboard_without_an_installation_says_so(hass):
    assert await async_setup_component(hass, DOMAIN, {})
    with pytest.raises(ServiceValidationError, match="no Ökofen installation"):
        await hass.services.async_call(DOMAIN, "generate_dashboard", {}, blocking=True, return_response=True)


async def test_rediscover_acts_on_the_loaded_installations_only(hass):
    loaded = _entry(hass, "Pellematic")
    await _load(hass, loaded)
    _entry(hass, "Other")  # added afterwards: setting up the integration would load it too

    with patch(REDISCOVER, new=AsyncMock()) as rediscover:
        await hass.services.async_call(DOMAIN, "rediscover_components", {}, blocking=True)
    assert [call.args[1] for call in rediscover.await_args_list] == [loaded]

    with patch(REDISCOVER, new=AsyncMock()) as rediscover:
        await hass.services.async_call(
            DOMAIN, "rediscover_components", {"config_entry_id": loaded.entry_id}, blocking=True
        )
    assert [call.args[1] for call in rediscover.await_args_list] == [loaded]


async def test_the_actions_stay_when_an_installation_is_unloaded(hass):
    entry = _entry(hass)
    await _load(hass, entry)
    assert await hass.config_entries.async_unload(entry.entry_id)
    for action in ACTIONS:
        assert hass.services.has_service(DOMAIN, action), action
    with pytest.raises(ServiceValidationError, match="not loaded"):
        await hass.services.async_call(DOMAIN, "generate_dashboard", {}, blocking=True, return_response=True)


async def test_rediscover_reports_a_heater_that_does_not_answer(hass):
    from homeassistant.exceptions import HomeAssistantError

    entry = _entry(hass)
    await _load(hass, entry)
    with patch(FETCH, side_effect=OSError("no route to host")), pytest.raises(HomeAssistantError, match="did not answer"):
        await hass.services.async_call(
            DOMAIN, "rediscover_components", {"config_entry_id": entry.entry_id}, blocking=True
        )
