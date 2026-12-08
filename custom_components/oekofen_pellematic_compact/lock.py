"""Lock platform: an optional PIN in front of the controls of the generated dashboard.

A child lock for a wall tablet, not a security feature: it hides the control
tiles of the generated dashboard (`dashboard/view.yaml`) until the PIN is
entered. Whoever may call actions in Home Assistant can still change every
setting directly.

The lock exists only once a PIN was given to the `generate_dashboard` action.
Home Assistant's own dialog asks for the code when a lock entity has a
`code_format`, so the dashboard needs no input field and no automation. Home
Assistant asks for the code on locking too, which is why the dashboard does not
lock through the lock: it collapses the controls, and the switch closes the
lock (`switch.py`). The lock also closes by itself after a while and at every
start.

Switch and lock find each other through `hass.data`, and the action takes the
lock's entity ID from the entity itself: both may be renamed by the user, and
the registry may have given them another ID than the one asked for.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import secrets
from datetime import timedelta
from typing import Any, Optional

from homeassistant.components.lock import LockEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_NAME, EntityCategory
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.storage import Store
from homeassistant.util import slugify

from .const import ATTR_MANUFACTURER, ATTR_MODEL, DOMAIN

KEY = "dashboard_controls"
PIN_PATTERN = r"^\d{4,8}$"
RELOCK_AFTER = timedelta(minutes=10)
ADD_TIMEOUT = 10  # seconds to wait for Home Assistant to register a new lock
STORE_VERSION = 1


def unique_id(hub_name: str) -> str:
    return f"{hub_name.lower()}_{KEY}"


def store_key(entry_id: str) -> str:
    return f"{DOMAIN}.dashboard_lock.{entry_id}"


def _digest(pin: str, salt: str) -> str:
    return hashlib.sha256(f"{salt}:{pin}".encode()).hexdigest()


class PinStore:
    """The PIN of one installation, kept as a salted hash."""

    def __init__(self, hass: HomeAssistant, entry_id: str) -> None:
        self._store: Store = Store(hass, STORE_VERSION, store_key(entry_id))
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


def dashboard_state(hass: HomeAssistant, hub_name: str) -> dict:
    """What switch and lock of one installation share."""
    return hass.data[DOMAIN][hub_name].setdefault("dashboard", {"switch": None, "lock": None})


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    hub_name = entry.data[CONF_NAME]
    pins = PinStore(hass, entry.entry_id)
    await pins.async_load()
    state = dashboard_state(hass, hub_name)
    state.update({"pins": pins, "add": async_add_entities})
    if pins.has_pin:
        _add_lock(hub_name, state)


def _add_lock(hub_name: str, state: dict) -> "DashboardControlsLock":
    device_info = {
        "identifiers": {(DOMAIN, hub_name)},
        "name": hub_name,
        "manufacturer": ATTR_MANUFACTURER,
        "model": ATTR_MODEL,
    }
    entity = DashboardControlsLock(hub_name, device_info, state)
    state["add"]([entity])
    return entity


def _registry_entry(hass: HomeAssistant, hub_name: str) -> Optional[er.RegistryEntry]:
    registry = er.async_get(hass)
    entity_id = registry.async_get_entity_id("lock", DOMAIN, unique_id(hub_name))
    return registry.async_get(entity_id) if entity_id else None


def async_check_lock_usable(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Raise if a PIN cannot work right now. Changes nothing."""
    existing = _registry_entry(hass, entry.data[CONF_NAME])
    if existing is not None and existing.disabled_by is not None:
        raise ServiceValidationError(
            f"The lock for the controls ({existing.entity_id}) is disabled. Enable it, wait until "
            "Home Assistant has reloaded the integration, and call the action again."
        )


def planned_lock_entity_id(hass: HomeAssistant, entry: ConfigEntry) -> str:
    """The lock's entity ID as far as it is known before the lock exists."""
    hub_name = entry.data[CONF_NAME]
    existing = _registry_entry(hass, hub_name)
    return existing.entity_id if existing else f"lock.{slugify(hub_name)}_{KEY}"


async def async_set_pin(hass: HomeAssistant, entry: ConfigEntry, pin: str) -> str:
    """Set or change the PIN, create the lock if there is none. Returns its real entity ID."""
    hub_name = entry.data[CONF_NAME]
    async_check_lock_usable(hass, entry)
    state = dashboard_state(hass, hub_name)
    await state["pins"].async_set(pin)
    entity: Optional[DashboardControlsLock] = state.get("lock")
    if entity is None:
        entity = _add_lock(hub_name, state)
        try:
            await asyncio.wait_for(entity.added.wait(), ADD_TIMEOUT)
        except asyncio.TimeoutError as err:
            raise ServiceValidationError(
                "Home Assistant did not register the lock for the controls; reload the integration and try again"
            ) from err
    else:
        entity.close()
    return entity.entity_id


async def async_remove_pin(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Forget the PIN and remove the lock."""
    hub_name = entry.data[CONF_NAME]
    state = dashboard_state(hass, hub_name)
    await state["pins"].async_remove()
    existing = _registry_entry(hass, hub_name)
    if existing is not None:
        er.async_get(hass).async_remove(existing.entity_id)


async def async_remove_store(hass: HomeAssistant, entry_id: str) -> None:
    """The installation is removed: its PIN goes with it."""
    await Store(hass, STORE_VERSION, store_key(entry_id)).async_remove()


class DashboardControlsLock(LockEntity):
    """Locked: the control tiles of the generated dashboard stay hidden."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_entity_category = EntityCategory.CONFIG
    _attr_translation_key = KEY
    _attr_code_format = PIN_PATTERN

    def __init__(self, hub_name: str, device_info: dict, state: dict) -> None:
        self._state = state
        self._attr_unique_id = unique_id(hub_name)
        self.entity_id = f"lock.{slugify(hub_name)}_{KEY}"
        self._attr_device_info = device_info
        self._attr_is_locked = True
        self._relock: Optional[CALLBACK_TYPE] = None
        self.added = asyncio.Event()

    async def async_added_to_hass(self) -> None:
        self._state["lock"] = self
        self.added.set()

    async def async_will_remove_from_hass(self) -> None:
        self._cancel_relock()
        if self._state.get("lock") is self:
            self._state["lock"] = None

    @callback
    def _cancel_relock(self) -> None:
        if self._relock is not None:
            self._relock()
            self._relock = None

    @callback
    def close(self, _now: Any = None) -> None:
        """Lock without asking: the timer, the switch and a new PIN do this."""
        self._cancel_relock()
        if self.hass is None:
            return
        self._attr_is_locked = True
        self.async_write_ha_state()

    async def async_lock(self, **kwargs: Any) -> None:
        self.close()

    async def async_unlock(self, **kwargs: Any) -> None:
        if not self._state["pins"].matches(kwargs.get("code")):
            raise ServiceValidationError("Wrong PIN")
        self._cancel_relock()
        self._attr_is_locked = False
        self._relock = async_call_later(self.hass, RELOCK_AFTER, self.close)
        self.async_write_ha_state()
