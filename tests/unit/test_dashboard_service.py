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
