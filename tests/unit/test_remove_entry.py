"""Deleting an installation removes what the integration stored for it, as the README promises."""

from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.oekofen_pellematic_compact.const import DOMAIN


async def test_deleting_an_installation_removes_its_stores(hass, hass_storage, enable_custom_integrations):
    entry = MockConfigEntry(domain=DOMAIN, version=2, data={"name": "Pellematic", "host": "http://192.0.2.1:4321/pw/all"})
    entry.add_to_hass(hass)
    other = f"{DOMAIN}.diagnosis.someone_else"
    for key in (f"{DOMAIN}.diagnosis.{entry.entry_id}", f"{DOMAIN}.dashboard_lock.{entry.entry_id}", other):
        hass_storage[key] = {"version": 1, "minor_version": 1, "key": key, "data": {"x": 1}}

    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()

    assert f"{DOMAIN}.diagnosis.{entry.entry_id}" not in hass_storage
    assert f"{DOMAIN}.dashboard_lock.{entry.entry_id}" not in hass_storage
    assert other in hass_storage  # another installation's history stays
