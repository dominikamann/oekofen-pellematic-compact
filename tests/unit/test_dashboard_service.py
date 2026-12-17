"""The generate_dashboard action against a running integration."""

import re
from unittest.mock import patch

import pytest
import yaml
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.oekofen_pellematic_compact import DASHBOARD_FILE, _dashboard_language, dashboard
from custom_components.oekofen_pellematic_compact.const import (
    CONF_API_SUFFIX,
    CONF_CHARSET,
    CONF_OLD_FIRMWARE,
    DOMAIN,
)
from tests.conftest import load_fixture

FETCH = "custom_components.oekofen_pellematic_compact.fetch_data"
ENTITY = re.compile(r"\b(?:sensor|binary_sensor|select|number|climate|button)\.[a-z0-9_]+\b")


@pytest.fixture
def expected_lingering_timers():
    """A platform without entities (no boiler: no button) keeps retrying its setup."""
    return True


async def _setup(hass, fixture, name="Pellematic", host="http://192.0.2.1:4321/pw/all"):
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=2,
        data={
            "host": host,
            "name": name,
            CONF_CHARSET: "utf-8",
            CONF_API_SUFFIX: "?",
            CONF_OLD_FIRMWARE: False,
            "migration_notification_shown": True,
            "entity_id_warning_shown": True,
        },
    )
    entry.add_to_hass(hass)
    with patch(FETCH, return_value=load_fixture(fixture)):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    return entry


async def _generate(hass, **data):
    return await hass.services.async_call(
        DOMAIN, "generate_dashboard", data, blocking=True, return_response=True
    )


def _own_entities(hass, entry):
    registry = er.async_get(hass)
    return {e.entity_id for e in er.async_entries_for_config_entry(registry, entry.entry_id)}


def _used(view):
    """Entity IDs in the view; button.press and the like are actions, not entities."""
    found = set(ENTITY.findall(dashboard.to_yaml(view)))
    return {e for e in found if not re.fullmatch(r"button\.press|[a-z_]+\.(turn_on|turn_off|toggle)", e)}


def _entity_id(hass, domain, unique_id):
    entity_id = er.async_get(hass).async_get_entity_id(domain, DOMAIN, unique_id)
    assert entity_id, unique_id
    return entity_id


async def test_view_uses_the_entities_of_the_installation(hass, enable_custom_integrations):
    entry = await _setup(hass, "api_response_base_da.json", name="Heizung Keller")
    view = await _generate(hass, language="de")

    assert view["type"] == "sections" and view["sections"]
    used = _used(view)
    # a fresh installation names its entities after the texts of the boiler,
    # so only the registry knows which one is the boiler temperature
    boiler = _entity_id(hass, "sensor", "heizung keller_pe1_L_temp_act")
    assert boiler != "sensor.heizung_keller_pe1_l_temp_act"
    assert boiler in used
    assert "sensor.heizung_keller_diagnosis" in used
    assert used <= _own_entities(hass, entry)
    assert ".pellematic_" not in dashboard.to_yaml(view)


async def test_renamed_entities_are_found_through_their_unique_id(hass, enable_custom_integrations):
    """Installations migrated from version 3, or renamed by hand, keep their own IDs."""
    await _setup(hass, "api_response_base_da.json")
    before = _entity_id(hass, "sensor", "pellematic_pe1_L_temp_act")
    er.async_get(hass).async_update_entity(before, new_entity_id="sensor.keller_heater_1_temperature")
    used = _used(await _generate(hass, language="en"))
    assert "sensor.keller_heater_1_temperature" in used
    assert before not in used


async def test_disabled_entities_are_left_out(hass, enable_custom_integrations):
    await _setup(hass, "api_response_base_da.json")
    once = _entity_id(hass, "select", "pellematic_ww1_heat_once")
    assert once in _used(await _generate(hass))
    er.async_get(hass).async_update_entity(once, disabled_by=er.RegistryEntryDisabler.USER)
    assert once not in _used(await _generate(hass))


async def test_language_and_options(hass, enable_custom_integrations):
    await _setup(hass, "api_response_base_da.json")
    hass.config.language = "fr-CA"
    assert (await _generate(hass))["title"] == (await _generate(hass, language="fr"))["title"]
    hass.config.language = "pt"
    assert (await _generate(hass))["title"] == (await _generate(hass, language="en"))["title"]
    text = dashboard.to_yaml(await _generate(hass, pellet_price=0.31, ash_box_kg=6))
    assert "const price = 0.31;" in text  # the ash card only exists once a daily log has arrived
    with pytest.raises(Exception):
        await _generate(hass, ash_box_kg=0)
    with pytest.raises(ServiceValidationError):
        await _generate(hass, language="xx")


def test_language_fallback():
    assert _dashboard_language("de-AT", ["de", "en", "fr"]) == "de"
    assert _dashboard_language("it", ["de", "en", "fr"]) == "en"
    assert _dashboard_language(None, ["de", "en", "fr"]) == "en"


async def test_file_is_written_on_request(hass, enable_custom_integrations, tmp_path):
    await _setup(hass, "api_response_base_da.json")
    target = tmp_path / DASHBOARD_FILE
    with patch.object(hass.config, "path", return_value=str(target)):
        view = await _generate(hass, language="de")
        assert not target.exists()
        view = await _generate(hass, language="de", save_file=True)
    assert yaml.safe_load(target.read_text(encoding="utf-8")) == view


async def test_two_installations_need_the_entry(hass, enable_custom_integrations):
    first = await _setup(hass, "api_response_base_da.json", name="Haus")
    second = await _setup(hass, "api_response_green_kn.json", name="Halle", host="http://192.0.2.2:4321/pw/all")
    with pytest.raises(ServiceValidationError):
        await _generate(hass)
    with pytest.raises(ServiceValidationError):
        await _generate(hass, config_entry_id="nope")
    house = _used(await _generate(hass, config_entry_id=first.entry_id))
    hall = _used(await _generate(hass, config_entry_id=second.entry_id))
    assert house <= _own_entities(hass, first) and hall <= _own_entities(hass, second)
    assert not house & hall


@pytest.mark.parametrize("fixture", ["api_response_us310.json", "api_response_green_kn.json", "api_response_fren.json"])
async def test_other_installations(hass, enable_custom_integrations, fixture):
    entry = await _setup(hass, fixture)
    view = await _generate(hass)
    assert _used(view) <= _own_entities(hass, entry)


async def test_boiler_only_installation_gets_no_heating_circuit(hass, enable_custom_integrations):
    """The thermostat entity the integration creates by default is no heating circuit."""
    entry = await _setup(hass, "api_response_us310.json")
    assert any(e.startswith("climate.") for e in _own_entities(hass, entry))
    text = dashboard.to_yaml(await _generate(hass, language="de"))
    assert "Heizkreis" not in text and "Vorlauf" not in text and "null, 'Vorlauf" not in text
    assert "Kessel" in text


async def test_registry_entries_without_an_entity_behind_them_are_ignored(hass, enable_custom_integrations):
    entry = await _setup(hass, "api_response_base_da.json")
    er.async_get(hass).async_get_or_create(
        "sensor", DOMAIN, "pellematic_hk2_L_flowtemp_act", config_entry=entry, suggested_object_id="gone_circuit"
    )
    text = dashboard.to_yaml(await _generate(hass, language="de"))
    assert "gone_circuit" not in text and "Heizkreis 2" not in text


async def test_before_the_first_values_there_is_a_message_instead_of_an_empty_view(hass, enable_custom_integrations):
    entry = await _setup(hass, "api_response_base_da.json")
    for entity_id in _own_entities(hass, entry):
        hass.states.async_remove(entity_id)
    with pytest.raises(ServiceValidationError):
        await _generate(hass)


async def test_language_is_checked_and_another_integration_is_not_ours(hass, enable_custom_integrations):
    await _setup(hass, "api_response_base_da.json")
    assert (await _generate(hass, language="FR"))["title"] == (await _generate(hass, language="fr"))["title"]
    with pytest.raises(ServiceValidationError):
        await _generate(hass, language="../translations/en")
    other = MockConfigEntry(domain="other", data={})
    other.add_to_hass(hass)
    with pytest.raises(ServiceValidationError):
        await _generate(hass, config_entry_id=other.entry_id)
    with pytest.raises(Exception):
        await _generate(hass, pellet_price=float("inf"))


async def test_pressure_without_unit_is_left_out(hass, enable_custom_integrations):
    """Firmware without metadata reports 491 for 49.1 and the integration cannot tell."""
    await _setup(hass, "api_response_nl_bare_wireless.json")
    text = dashboard.to_yaml(await _generate(hass, language="de"))
    assert "Unterdruck" not in text and "Kessel" in text and "Puffer" in text


async def test_a_file_that_cannot_be_written_is_an_error_with_a_reason(hass, enable_custom_integrations, tmp_path):
    from homeassistant.exceptions import HomeAssistantError

    await _setup(hass, "api_response_base_da.json")
    with patch.object(hass.config, "path", return_value=str(tmp_path / "missing" / DASHBOARD_FILE)):
        with pytest.raises(HomeAssistantError, match="could not write"):
            await _generate(hass, save_file=True)


async def test_the_switch_for_the_controls_exists_and_starts_off(hass, enable_custom_integrations):
    await _setup(hass, "api_response_base_da.json")
    switch = "switch.pellematic_dashboard_controls"
    assert hass.states.get(switch).state == "off"
    text = dashboard.to_yaml(await _generate(hass, language="de"))
    assert text.count(f"entity: {switch}") > 10 and "perform_action: switch.turn_on" in text

    await hass.services.async_call("switch", "turn_on", {"entity_id": switch}, blocking=True)
    assert hass.states.get(switch).state == "on"
    await hass.services.async_call("switch", "toggle", {"entity_id": switch}, blocking=True)
    assert hass.states.get(switch).state == "off"


async def test_the_switch_remembers_its_state_across_a_restart(hass, enable_custom_integrations):
    from homeassistant.core import State
    from pytest_homeassistant_custom_component.common import mock_restore_cache

    mock_restore_cache(hass, [State("switch.pellematic_dashboard_controls", "on")])
    await _setup(hass, "api_response_base_da.json")
    assert hass.states.get("switch.pellematic_dashboard_controls").state == "on"


async def test_a_disabled_switch_leaves_the_controls_open(hass, enable_custom_integrations):
    await _setup(hass, "api_response_base_da.json")
    er.async_get(hass).async_update_entity(
        "switch.pellematic_dashboard_controls", disabled_by=er.RegistryEntryDisabler.USER
    )
    await hass.async_block_till_done()
    text = dashboard.to_yaml(await _generate(hass, language="de"))
    assert "dashboard_controls" not in text and "Bedienung" in text


LOCK = "lock.pellematic_dashboard_controls"
SWITCH = "switch.pellematic_dashboard_controls"


async def _lock(hass, action, **data):
    await hass.services.async_call("lock", action, {"entity_id": LOCK, **data}, blocking=True)


async def test_a_pin_puts_a_lock_in_front_of_the_controls(hass, enable_custom_integrations, hass_storage):
    from datetime import timedelta

    from homeassistant.util import dt as dt_util
    from pytest_homeassistant_custom_component.common import async_fire_time_changed

    entry = await _setup(hass, "api_response_base_da.json")
    assert hass.states.get(LOCK) is None  # no PIN, no lock

    view = await _generate(hass, language="de", pin="4711")
    await hass.async_block_till_done()
    text = dashboard.to_yaml(view)
    assert "PIN eingeben zum Entsperren" in text and f"entity: {LOCK}" in text and "4711" not in text
    state = hass.states.get(LOCK)
    assert state.state == "locked" and state.attributes["code_format"] == r"^\d{4,8}$"
    stored = hass_storage[f"{DOMAIN}.dashboard_lock.{entry.entry_id}"]["data"]
    assert "4711" not in str(stored) and stored["hash"] and stored["salt"]

    with pytest.raises(ServiceValidationError):
        await _lock(hass, "unlock", code="0000")
    with pytest.raises(ServiceValidationError):
        await _lock(hass, "unlock")
    assert hass.states.get(LOCK).state == "locked"

    await _lock(hass, "unlock", code="4711")
    assert hass.states.get(LOCK).state == "unlocked"
    with pytest.raises(ServiceValidationError):
        await _lock(hass, "lock")  # Home Assistant wants a code here as well
    await _lock(hass, "lock", code="0000")  # any code locks
    assert hass.states.get(LOCK).state == "locked"

    # collapsing the controls locks them
    await hass.services.async_call("switch", "turn_on", {"entity_id": SWITCH}, blocking=True)
    await _lock(hass, "unlock", code="4711")
    await hass.services.async_call("switch", "turn_off", {"entity_id": SWITCH}, blocking=True)
    await hass.async_block_till_done()
    assert hass.states.get(LOCK).state == "locked"

    # and so does time (the poll of the boiler runs on the same clock)
    await _lock(hass, "unlock", code="4711")
    with patch(FETCH, return_value=load_fixture("api_response_base_da.json")):
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=9))
        await hass.async_block_till_done()
        assert hass.states.get(LOCK).state == "unlocked"
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=11))
        await hass.async_block_till_done()
        assert hass.states.get(LOCK).state == "locked"


async def test_pin_can_be_changed_survives_a_restart_and_is_optional_per_view(hass, enable_custom_integrations, hass_storage):
    entry = await _setup(hass, "api_response_base_da.json")
    await _generate(hass, pin="4711")
    await hass.async_block_till_done()
    await _lock(hass, "unlock", code="4711")

    await _generate(hass, pin="123456")
    await hass.async_block_till_done()
    assert hass.states.get(LOCK).state == "locked"  # a new PIN closes the lock
    with pytest.raises(ServiceValidationError):
        await _lock(hass, "unlock", code="4711")
    await _lock(hass, "unlock", code="123456")

    # a view generated without a PIN has no lock, the lock itself stays for older views
    text = dashboard.to_yaml(await _generate(hass, language="de"))
    assert "lock." not in text and hass.states.get(LOCK) is not None

    with patch(FETCH, return_value=load_fixture("api_response_base_da.json")):
        assert await hass.config_entries.async_reload(entry.entry_id)
        await hass.async_block_till_done()
    assert hass.states.get(LOCK).state == "locked"
    await _lock(hass, "unlock", code="123456")
    assert hass.states.get(LOCK).state == "unlocked"


@pytest.mark.parametrize("pin", ["12", "123", "123456789", "12ab", ""])
async def test_a_pin_is_four_to_eight_digits(hass, enable_custom_integrations, pin):
    await _setup(hass, "api_response_base_da.json")
    with pytest.raises(Exception):
        await _generate(hass, pin=pin)
    assert hass.states.get(LOCK) is None


async def test_a_pin_needs_the_switch(hass, enable_custom_integrations):
    await _setup(hass, "api_response_base_da.json")
    er.async_get(hass).async_update_entity(SWITCH, disabled_by=er.RegistryEntryDisabler.USER)
    await hass.async_block_till_done()
    with pytest.raises(ServiceValidationError):
        await _generate(hass, pin="4711")
    assert hass.states.get(LOCK) is None


def _dashboard_state(hass):
    return hass.config_entries.async_entries(DOMAIN)[0].runtime_data.dashboard


async def test_the_view_uses_the_lock_as_home_assistant_registered_it(hass, enable_custom_integrations, hass_storage):
    """Not as the integration asked for it: the ID may be taken, or renamed later."""
    await _setup(hass, "api_response_base_da.json")
    er.async_get(hass).async_get_or_create("lock", "other", "front-door", suggested_object_id="pellematic_dashboard_controls")
    text = dashboard.to_yaml(await _generate(hass, language="de", pin="4711"))
    real = er.async_get(hass).async_get_entity_id("lock", DOMAIN, "pellematic_dashboard_controls")
    assert real == "lock.pellematic_dashboard_controls_2"
    assert f"entity: {real}" in text and "entity: lock.pellematic_dashboard_controls\n" not in text
    assert hass.states.get(real).state == "locked"  # there when the view is pasted

    er.async_get(hass).async_update_entity(real, new_entity_id="lock.kids")
    await hass.async_block_till_done()
    text = dashboard.to_yaml(await _generate(hass, language="de", pin="4711"))
    assert "entity: lock.kids" in text and real not in text
    await hass.services.async_call("lock", "unlock", {"entity_id": "lock.kids", "code": "4711"}, blocking=True)
    assert hass.states.get("lock.kids").state == "unlocked"


async def test_a_renamed_switch_still_locks_when_it_collapses(hass, enable_custom_integrations, hass_storage):
    await _setup(hass, "api_response_base_da.json")
    await _generate(hass, pin="4711")
    er.async_get(hass).async_update_entity(SWITCH, new_entity_id="switch.show")
    await hass.async_block_till_done()
    await hass.services.async_call("switch", "turn_on", {"entity_id": "switch.show"}, blocking=True)
    await _lock(hass, "unlock", code="4711")
    assert hass.states.get(LOCK).state == "unlocked"
    await hass.services.async_call("switch", "turn_off", {"entity_id": "switch.show"}, blocking=True)
    assert hass.states.get(LOCK).state == "locked"


async def test_expanding_does_not_lock(hass, enable_custom_integrations, hass_storage):
    await _setup(hass, "api_response_base_da.json")
    await _generate(hass, pin="4711")
    await _lock(hass, "unlock", code="4711")
    await hass.services.async_call("switch", "turn_on", {"entity_id": SWITCH}, blocking=True)
    assert hass.states.get(LOCK).state == "unlocked"


async def test_a_disabled_lock_is_told_and_the_pin_stays(hass, enable_custom_integrations, hass_storage):
    entry = await _setup(hass, "api_response_base_da.json")
    await _generate(hass, pin="4711")
    before = dict(hass_storage[f"{DOMAIN}.dashboard_lock.{entry.entry_id}"]["data"])
    er.async_get(hass).async_update_entity(LOCK, disabled_by=er.RegistryEntryDisabler.USER)
    await hass.async_block_till_done()
    with pytest.raises(ServiceValidationError, match="disabled"):
        await _generate(hass, pin="9999")
    assert hass_storage[f"{DOMAIN}.dashboard_lock.{entry.entry_id}"]["data"] == before
    # and after a reload, when the lock entity was never added at all
    with patch(FETCH, return_value=load_fixture("api_response_base_da.json")):
        assert await hass.config_entries.async_reload(entry.entry_id)
        await hass.async_block_till_done()
    with pytest.raises(ServiceValidationError, match="disabled"):
        await _generate(hass, pin="9999")
    assert "lock." not in dashboard.to_yaml(await _generate(hass))  # without a PIN it still works


async def test_a_lock_removed_from_the_registry_is_created_again(hass, enable_custom_integrations, hass_storage):
    await _setup(hass, "api_response_base_da.json")
    await _generate(hass, pin="4711")
    er.async_get(hass).async_remove(LOCK)
    await hass.async_block_till_done()
    assert hass.states.get(LOCK) is None and _dashboard_state(hass)["lock"] is None
    text = dashboard.to_yaml(await _generate(hass, language="de", pin="2468"))
    assert f"entity: {LOCK}" in text and hass.states.get(LOCK).state == "locked"
    await _lock(hass, "unlock", code="2468")


async def test_a_failed_call_leaves_the_pin_alone(hass, enable_custom_integrations, hass_storage):
    await _setup(hass, "api_response_base_da.json")
    await _generate(hass, pin="4711")
    with patch.object(dashboard, "generate", side_effect=dashboard.DashboardError("broken")):
        with pytest.raises(ServiceValidationError):
            await _generate(hass, pin="9999")
    await _lock(hass, "unlock", code="4711")
    assert hass.states.get(LOCK).state == "unlocked"


async def test_the_same_pin_is_stored_differently_each_time(hass, enable_custom_integrations, hass_storage):
    entry = await _setup(hass, "api_response_base_da.json")
    key = f"{DOMAIN}.dashboard_lock.{entry.entry_id}"
    await _generate(hass, pin="4711")
    first = dict(hass_storage[key]["data"])
    await _generate(hass, pin="4711")
    second = hass_storage[key]["data"]
    assert first["salt"] != second["salt"] and first["hash"] != second["hash"]


async def test_the_pin_can_be_removed(hass, enable_custom_integrations, hass_storage):
    entry = await _setup(hass, "api_response_base_da.json")
    key = f"{DOMAIN}.dashboard_lock.{entry.entry_id}"
    await _generate(hass, pin="4711")
    with pytest.raises(ServiceValidationError):
        await _generate(hass, pin="4711", remove_pin=True)
    text = dashboard.to_yaml(await _generate(hass, language="de", remove_pin=True))
    await hass.async_block_till_done()
    assert "lock." not in text and hass.states.get(LOCK) is None
    assert er.async_get(hass).async_get(LOCK) is None and key not in hass_storage
    with patch(FETCH, return_value=load_fixture("api_response_base_da.json")):
        assert await hass.config_entries.async_reload(entry.entry_id)
        await hass.async_block_till_done()
    assert hass.states.get(LOCK) is None  # it does not come back
    await _generate(hass, remove_pin=True)  # nothing to remove is no error


async def test_removing_the_installation_removes_its_pin(hass, enable_custom_integrations, hass_storage):
    entry = await _setup(hass, "api_response_base_da.json")
    key = f"{DOMAIN}.dashboard_lock.{entry.entry_id}"
    await _generate(hass, pin="4711")
    assert key in hass_storage
    assert await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert key not in hass_storage


async def test_unlocking_again_restarts_the_ten_minutes_and_unloading_stops_the_clock(hass, enable_custom_integrations, hass_storage, freezer):
    from datetime import timedelta

    from homeassistant.util import dt as dt_util
    from pytest_homeassistant_custom_component.common import async_fire_time_changed

    async def advance(minutes):
        freezer.tick(timedelta(minutes=minutes))
        with patch(FETCH, return_value=load_fixture("api_response_base_da.json")):  # the poll runs too
            async_fire_time_changed(hass, dt_util.utcnow())
            await hass.async_block_till_done()

    entry = await _setup(hass, "api_response_base_da.json")
    await _generate(hass, pin="4711")
    await _lock(hass, "unlock", code="4711")
    await advance(8)
    await _lock(hass, "unlock", code="4711")  # at minute 8
    await advance(4)  # minute 12: the first timer would have locked at 10
    assert hass.states.get(LOCK).state == "unlocked"
    await advance(7)  # minute 19: ten minutes after the second unlock
    assert hass.states.get(LOCK).state == "locked"

    await _lock(hass, "unlock", code="4711")
    entity = _dashboard_state(hass)["lock"]
    assert entity._relock is not None
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert entity._relock is None


async def test_a_file_that_cannot_be_written_leaves_the_pin_alone(hass, enable_custom_integrations, hass_storage, tmp_path):
    from homeassistant.exceptions import HomeAssistantError

    await _setup(hass, "api_response_base_da.json")
    await _generate(hass, pin="4711")
    with patch.object(hass.config, "path", return_value=str(tmp_path / "missing" / DASHBOARD_FILE)):
        with pytest.raises(HomeAssistantError):
            await _generate(hass, pin="9999", save_file=True)
        with pytest.raises(HomeAssistantError):
            await _generate(hass, remove_pin=True, save_file=True)
    assert hass.states.get(LOCK) is not None
    await _lock(hass, "unlock", code="4711")


async def test_an_installation_that_is_not_loaded_is_told(hass, enable_custom_integrations, hass_storage):
    entry = await _setup(hass, "api_response_base_da.json")
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    for data in ({}, {"pin": "4711"}, {"remove_pin": True}):
        with pytest.raises(ServiceValidationError, match="not loaded"):
            await _generate(hass, **data)


async def test_no_notification_about_entity_ids_and_an_old_one_is_taken_away(hass, enable_custom_integrations):
    """Up to v4.8.1 a notification warned about entity IDs in the boiler's language (issue #229)."""
    from homeassistant.components import persistent_notification

    persistent_notification.async_create(hass, "old warning", "Ökofen Pellematic Entity Warning", "oekofen_entity_warning_Pellematic")
    persistent_notification.async_create(hass, "something else", "Other", "unrelated")
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=2,
        data={"host": "http://192.0.2.1:4321/pw/all", "name": "Pellematic", CONF_CHARSET: "utf-8", CONF_API_SUFFIX: "?", CONF_OLD_FIRMWARE: False, "migration_notification_shown": True},
    )
    entry.add_to_hass(hass)
    with patch(FETCH, return_value=load_fixture("api_response_base_da.json")):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    assert entry.data["entity_id_warning_shown"] is True
    shown = persistent_notification._async_get_or_create_notifications(hass)
    assert "oekofen_entity_warning_Pellematic" not in shown and "unrelated" in shown
