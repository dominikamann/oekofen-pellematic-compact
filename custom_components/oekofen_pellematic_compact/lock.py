"""Lock platform: an optional PIN in front of the controls of the generated dashboard.

A child lock for a wall tablet, not a security feature: it hides the control
tiles of the generated dashboard (`dashboard/view.yaml`) until the PIN is
entered. Whoever may call actions in Home Assistant can still change every
setting directly.

The lock exists only once a PIN was given to the `generate_dashboard` action.
Home Assistant's own dialog asks for the code when a lock entity has a
`code_format`, so the dashboard needs no input field and no automation. Home
Assistant asks for the code on locking too, which is why the dashboard does not
lock through the lock: it collapses the controls, and the lock follows. It also
closes by itself after a while and at every start.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import timedelta
from typing import Any, Optional

from homeassistant.components.lock import LockEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_NAME, STATE_OFF, EntityCategory
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.event import async_call_later, async_track_state_change_event
from homeassistant.helpers.storage import Store
from homeassistant.util import slugify

from .const import ATTR_MANUFACTURER, ATTR_MODEL, DOMAIN

KEY = "dashboard_controls"
PIN_PATTERN = r"^\d{4,8}$"
RELOCK_AFTER = timedelta(minutes=10)
STORE_VERSION = 1


def lock_entity_id(hub_name: str) -> str:
    return f"lock.{slugify(hub_name)}_{KEY}"


def switch_entity_id(hub_name: str) -> str:
    return f"switch.{slugify(hub_name)}_{KEY}"


def _digest(pin: str, salt: str) -> str:
    return hashlib.sha256(f"{salt}:{pin}".encode()).hexdigest()


class PinStore:
    """The PIN of one installation, kept as a salted hash."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self._store: Store = Store(hass, STORE_VERSION, f"{DOMAIN}.dashboard_lock.{entry.entry_id}")
        self._data: dict = {}

    async def async_load(self) -> None:
        self._data = await self._store.async_load() or {}

    @property
    def has_pin(self) -> bool:
        return bool(self._data.get("hash"))

    def matches(self, pin: Optional[str]) -> bool:
        if not self.has_pin or not pin:
            return False
        return hmac.compare_digest(_digest(pin, self._data["salt"]), self._data["hash"])

    async def async_set(self, pin: str) -> None:
        salt = secrets.token_hex(16)
        self._data = {"salt": salt, "hash": _digest(pin, salt)}
        await self._store.async_save(self._data)

    async def async_remove(self) -> None:
        self._data = {}
        await self._store.async_remove()


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    hub_name = entry.data[CONF_NAME]
    pins = PinStore(hass, entry)
    await pins.async_load()
    state = {"pins": pins, "add": async_add_entities, "entity": None}
    hass.data[DOMAIN][hub_name]["dashboard_lock"] = state
    if pins.has_pin:
        _add_lock(hub_name, state)


def _add_lock(hub_name: str, state: dict) -> None:
    device_info = {
        "identifiers": {(DOMAIN, hub_name)},
        "name": hub_name,
        "manufacturer": ATTR_MANUFACTURER,
        "model": ATTR_MODEL,
    }
    state["entity"] = DashboardControlsLock(hub_name, device_info, state["pins"])
    state["add"]([state["entity"]])


async def async_set_pin(hass: HomeAssistant, entry: ConfigEntry, pin: str) -> str:
    """Set or change the PIN; creates the lock the first time. Returns its entity ID."""
    hub_name = entry.data[CONF_NAME]
    state = hass.data[DOMAIN][hub_name]["dashboard_lock"]
    await state["pins"].async_set(pin)
    if state["entity"] is None:
        _add_lock(hub_name, state)
    else:
        await state["entity"].async_lock()
    return lock_entity_id(hub_name)


class DashboardControlsLock(LockEntity):
    """Locked: the control tiles of the generated dashboard stay hidden."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_entity_category = EntityCategory.CONFIG
    _attr_translation_key = KEY
    _attr_code_format = PIN_PATTERN

    def __init__(self, hub_name: str, device_info: dict, pins: PinStore) -> None:
        self._pins = pins
        self._attr_unique_id = f"{hub_name.lower()}_{KEY}"
        self.entity_id = lock_entity_id(hub_name)
        self._switch = switch_entity_id(hub_name)
        self._attr_device_info = device_info
        self._attr_is_locked = True
        self._relock: Optional[CALLBACK_TYPE] = None

    async def async_added_to_hass(self) -> None:
        @callback
        def collapsed(event) -> None:
            new = event.data.get("new_state")
            if new is not None and new.state == STATE_OFF and not self._attr_is_locked:
                self._close()

        self.async_on_remove(async_track_state_change_event(self.hass, [self._switch], collapsed))
        self.async_on_remove(self._cancel_relock)

    @callback
    def _cancel_relock(self) -> None:
        if self._relock is not None:
            self._relock()
            self._relock = None

    @callback
    def _close(self, _now: Any = None) -> None:
        self._cancel_relock()
        self._attr_is_locked = True
        self.async_write_ha_state()

    async def async_lock(self, **kwargs: Any) -> None:
        self._close()

    async def async_unlock(self, **kwargs: Any) -> None:
        if not self._pins.matches(kwargs.get("code")):
            raise ServiceValidationError("Wrong PIN")
        self._cancel_relock()
        self._attr_is_locked = False
        self._relock = async_call_later(self.hass, RELOCK_AFTER, self._close)
        self.async_write_ha_state()
