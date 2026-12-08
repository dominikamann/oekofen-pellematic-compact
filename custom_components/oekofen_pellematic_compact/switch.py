"""Switch platform: whether the generated dashboard shows its controls.

Home Assistant has no collapsible dashboard section. The controls section of the
generated dashboard (`dashboard/view.yaml`) is therefore shown and hidden through
this switch: the heading carries a chevron that toggles it, the tiles are only
visible while it is on. It is off after installation, so the controls start
collapsed, and it remembers its state across restarts.
"""

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_NAME, STATE_ON, EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity
from homeassistant.util import slugify

from .const import ATTR_MANUFACTURER, ATTR_MODEL, DOMAIN

KEY = "dashboard_controls"


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Needs no data of the boiler, so it is there right away."""
    hub_name = entry.data[CONF_NAME]
    device_info = {
        "identifiers": {(DOMAIN, hub_name)},
        "name": hub_name,
        "manufacturer": ATTR_MANUFACTURER,
        "model": ATTR_MODEL,
    }
    from .lock import dashboard_state

    async_add_entities([DashboardControlsSwitch(hub_name, device_info, dashboard_state(hass, hub_name))])


class DashboardControlsSwitch(SwitchEntity, RestoreEntity):
    """On: the controls section of the generated dashboard is expanded."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_entity_category = EntityCategory.CONFIG
    _attr_translation_key = KEY
    _attr_icon = "mdi:tune-variant"

    def __init__(self, hub_name: str, device_info: dict, state: dict) -> None:
        self._state = state  # shared with the PIN lock of the installation, if there is one
        self._attr_unique_id = f"{hub_name.lower()}_{KEY}"
        self.entity_id = f"switch.{slugify(hub_name)}_{KEY}"
        self._attr_device_info = device_info
        self._attr_is_on = False

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last = await self.async_get_last_state()
        if last is not None:
            self._attr_is_on = last.state == STATE_ON

    async def async_turn_on(self, **kwargs: Any) -> None:
        self._attr_is_on = True
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs: Any) -> None:
        self._attr_is_on = False
        self.async_write_ha_state()
        lock = self._state.get("lock")
        if lock is not None:
            lock.close()  # collapsed controls are locked controls
