"""The Ökofen Pellematic Compact integration."""

import logging
import numbers
from typing import Optional, Any, Dict

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from .const import (
    DOMAIN,
    ATTR_MANUFACTURER,
    ATTR_MODEL,
    get_api_value,
)
from .dynamic_discovery import discover_all_entities, is_fraction_percent
from .diagnosis_entities import create_diagnosis_sensors
from . import state_bits

from homeassistant.const import (
    CONF_NAME,
    PERCENTAGE,
    UnitOfEnergy,
    UnitOfPower,
    UnitOfTemperature,
    UnitOfMass,
    UnitOfTime,
    UnitOfVolumeFlowRate,
    UnitOfPressure
)

from homeassistant.components.sensor import (
    SensorEntity,
    SensorDeviceClass,
    SensorStateClass,
)

from homeassistant.core import callback
from homeassistant.core import HomeAssistant
from homeassistant.config_entries import ConfigEntry
from homeassistant.helpers.entity_platform import AddEntitiesCallback

_LOGGER = logging.getLogger(__name__)


# Ökofen reports "no sensor connected / value unavailable" as the int16
# extremes. Observed in real responses: 32765, 32766, 32767 and -32768.
_SENTINEL_HIGH_MIN = 32765
_SENTINEL_HIGH_MAX = 32767
_SENTINEL_LOW_MIN = -32768
_SENTINEL_LOW_MAX = -32766


def _as_number(value: Any) -> Optional[float]:
    """Coerce API metadata to a number, or None.

    Old firmware ships `min`/`max` as strings ("-32768"), which used to switch
    the sentinel filter off entirely — `L_ext_temp` then showed -3276.8 °C.
    """
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, numbers.Number):
        return value
    if isinstance(value, str):
        try:
            return float(value) if ("." in value or "e" in value.lower()) else int(value)
        except ValueError:
            return None
    return None


def _is_sentinel_value(
    value: numbers.Number, min_v: Optional[float], max_v: Optional[float]
) -> bool:
    """True for the int16 "not available" markers, and only for those.

    A key whose declared range reaches past the int16 edge can hold such a
    number as a real reading (times in ms go up to 14400000), so the band is
    only treated as a sentinel while the range stays inside int16.

    The two bands are not symmetric on purpose:

    * The **high** band needs a declared `max`. Without one there is no way to
      tell a marker from a monotonic counter, and counters do reach it — real
      responses carry `L_counter` = 69391, `L_starts` = 16381, `L_runtime`
      = 17780 h and `L_total_runtime` with no `min`/`max` at all. Filtering
      those would blank the reading until the counter moves on and tear a hole
      in the long-term statistics, so a metadata-less high value is kept.
    * The **low** band fires without metadata as well: counters never go
      negative, and -32768 raw is the marker for an absent sensor whatever the
      unit. That is `pe1.L_ext_temp` on firmware that sends no metadata.
    """
    if _SENTINEL_HIGH_MIN <= value <= _SENTINEL_HIGH_MAX:
        return max_v is not None and max_v <= _SENTINEL_HIGH_MAX
    if _SENTINEL_LOW_MIN <= value <= _SENTINEL_LOW_MAX:
        return min_v is None or min_v >= _SENTINEL_LOW_MIN
    return False


def _is_out_of_scale(
    value: numbers.Number, min_v: Optional[float], max_v: Optional[float]
) -> bool:
    """True for readings more than a full range beyond the declared limits.

    Firmware glitches produce values of a different magnitude altogether
    (`L_storage_max` = 304366 kg for a declared 150…30000 kg store). Settings
    that merely sit slightly outside their advertised range are real user data
    (`solarheat_off_tmp` = 810 with max 800) and must survive.
    """
    if min_v is None or max_v is None:
        return False
    range_size = max_v - min_v
    if range_size <= 0:
        return False
    return value > max_v + range_size or value < min_v - range_size


def _sanitize_oekofen_value(raw_data: Any, value: Any) -> Optional[Any]:
    """Sanitize value from Ökofen API.

    `raw_data` is the API entry the value came from: the metadata dict of modern
    firmware, or the bare value itself on firmware <= v3.10d — callers on both
    platforms pass whatever the response held, so it must not be assumed to be
    a dict.
    """
    # Drop clearly invalid/sentinel values coming from the Ökofen JSON API
    if value is None:
        return None

    # Common HA string states
    if isinstance(value, str):
        v = value.strip().lower()
        if v in ("unknown", "unavailable", "none", ""):
            return None
        # try parsing numeric string
        try:
            value = float(value) if ("." in value or "e" in v) else int(value)
        except Exception:
            # keep non-numeric strings for text sensors
            return value

    # Drop sentinels and physically impossible readings — but nothing else.
    # "Close to min/max" is *not* a usable criterion: many keys have a genuine
    # range whose limit is a normal setting (issue #193), e.g. times delivered
    # in ms (`factor` 1/60000), where `L_cfg_uw_runon` sits exactly at its
    # max 7200000 = 120 min.
    if isinstance(value, numbers.Number) and not isinstance(value, bool):
        metadata = raw_data if isinstance(raw_data, dict) else {}
        min_v = _as_number(metadata.get("min"))
        max_v = _as_number(metadata.get("max"))
        if _is_sentinel_value(value, min_v, max_v) or _is_out_of_scale(
            value, min_v, max_v
        ):
            return None

    return value

async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Setup entry using dynamic discovery."""
    hub_name = entry.data[CONF_NAME]
    hub = entry.runtime_data.hub
            
    _LOGGER.debug("Setup entry %s %s", hub_name, hub)

    device_info = {
        "identifiers": {(DOMAIN, hub_name)},
        "name": hub_name,
        "manufacturer": ATTR_MANUFACTURER,
        "model": ATTR_MODEL,
    }

    discovery_logged = False

    def create_sensor_entities(data: Dict[str, Any]) -> list:
        """Factory function to create sensor entities from discovery data."""
        nonlocal discovery_logged
        entities = []
        discovered = discover_all_entities(data, hass.config.language)
        count = len(discovered['sensors'])

        # Log INFO once on first successful discovery, DEBUG on every retry tick
        # afterwards to avoid spamming the log every 60 s during boiler outages.
        if not discovery_logged and count > 0:
            _LOGGER.info("Dynamically discovered %d sensors", count)
            discovery_logged = True
        else:
            _LOGGER.debug("Discovery pass returned %d sensors", count)

        # Create sensor entities (binary sensors are handled by binary_sensor.py)
        for sensor_def in discovered['sensors']:
            try:
                sensor = PellematicSensor(
                    hub_name=hub_name,
                    hub=hub,
                    device_info=device_info,
                    sensor_definition=sensor_def,
                )
                sensor._entity_id_key = f"{sensor_def['component']}_{sensor_def['key']}"
                entities.append(sensor)
            except Exception as e:
                _LOGGER.error("Failed to create sensor %s_%s: %s",
                            sensor_def['component'], sensor_def['key'], e)

        # Add legacy error sensors
        for error_count in range(1, 6):
            try:
                sensor = PellematicSensor(
                    hub_name=hub_name,
                    hub=hub,
                    device_info=device_info,
                    sensor_definition={
                        'component': 'error',
                        'key': f'error_{error_count}',
                        'name': f'Error {error_count}',
                        'unit': None,
                        'icon': 'mdi:alert-circle',
                        'device_class': None,
                    }
                )
                sensor._entity_id_key = f"error_error_{error_count}"
                entities.append(sensor)
            except Exception as e:
                _LOGGER.error("Failed to create error sensor %d: %s", error_count, e)

        monitor = entry.runtime_data.diagnosis
        if monitor is not None:
            entities.extend(create_diagnosis_sensors(hub_name, hub, device_info, monitor, data))

        return entities
    
    # Use common setup logic with retry mechanism
    from . import setup_platform_with_retry
    await setup_platform_with_retry(
        hass, hub, hub_name, device_info, "sensor",
        create_sensor_entities, async_add_entities
    )



class PellematicBinarySensor(BinarySensorEntity):
    """Representation of a binary sensor entity."""

    _inverted = False

    def __init__(
        self,
        hub_name,
        hub,
        device_info,
        sensor_definition,
    ) -> None:
        """Initialize the binary sensor from dynamic definition."""
        self._platform_name = hub_name
        self._hub = hub
        self._prefix = sensor_definition['component']
        self._key = sensor_definition['key']
        self._name = f"{self._platform_name} {sensor_definition['name']}"
        self._attr_unique_id = (
            f"{self._platform_name.lower()}_{self._prefix}_{self._key}"
        )
        # Use component_key for entity_id instead of long human-readable name
        self._attr_object_id = f"{self._prefix}_{self._key}".lower()
        self._unit_of_measurement = sensor_definition.get('unit')
        self._icon = sensor_definition.get('icon')
        self._device_info = device_info

        # Set device class from definition (None is fine — HA will show a generic on/off)
        self._attr_device_class = sensor_definition.get('device_class') or None
        # Normally closed safety inputs (L_not, L_stb): 1 = OK, 0 = problem
        self._inverted = bool(sensor_definition.get('inverted'))

        _LOGGER.debug(
            "Adding dynamic PellematicBinarySensor: %s, %s",
            self._name, self._attr_unique_id,
        )

    @property
    def is_on(self) -> bool | None:
        """Return True when the sensor is on, False when off, None when unknown."""
        state = self._raw_is_on()
        if state is None or not self._inverted:
            return state
        return not state

    def _raw_is_on(self) -> bool | None:
        """Return the API value as a bool, None when unknown."""
        try:
            raw_data = self._hub.data[self._prefix][self._key.replace("#2", "")]
            current_value = get_api_value(raw_data)
            if current_value is None:
                return None
            # Firmware can deliver "true"/"false" as strings — bool("false") is True
            # in Python, so map them explicitly before falling back to bool().
            if isinstance(current_value, str):
                v = current_value.strip().lower()
                if v in ("true", "on", "1"):
                    return True
                if v in ("false", "off", "0"):
                    return False
                return None
            return bool(current_value)
        except Exception:
            return None

    async def async_added_to_hass(self):
        """Register callbacks."""
        self._hub.async_add_pellematic_sensor(self._api_data_updated)

    async def async_will_remove_from_hass(self) -> None:
        self._hub.async_remove_pellematic_sensor(self._api_data_updated)

    @callback
    def _api_data_updated(self):
        self.async_write_ha_state()

    @property
    def name(self):
        """Return the name."""
        return f"{self._name}"

    @property
    def icon(self):
        """Return the sensor icon."""
        return self._icon

    @property
    def extra_state_attributes(self):
        return None

    @property
    def should_poll(self) -> bool:
        """Data is delivered by the hub"""
        return False

    @property
    def device_info(self) -> Optional[dict[str, Any]]:
        return self._device_info


# Heat pump superheat: the firmware delivers kelvin as a float ("val": 11.06)
# but declares factor 0.1, so the reading showed 1.1 K instead of 11.1 K. In
# every response seen the value equals suction temperature minus evaporating
# temperature (L_compressor_in - L_temp_vap), both of which carry factor 1.
# Only a float is taken as it is: an integer keeps its factor, in case a
# firmware one day sends tenths. (That is no general rule of the API - other
# keys send tenths as a float - it only keeps this exception narrow.)
_MISDECLARED_FACTOR_KEYS = frozenset({"l_overheat_is", "l_overheat_set"})


def _factor_is_misdeclared(component: str, key: str, value: Any) -> bool:
    """True for the heat pump superheat keys whose value is already in kelvin."""
    return (
        isinstance(value, float)
        and str(component).lower().startswith("wp")
        and str(key).replace("#2", "").lower() in _MISDECLARED_FACTOR_KEYS
    )


class PellematicSensor(SensorEntity):
    """Representation of an Pellematic sensor."""

    def __init__(
        self,
        hub_name,
        hub,
        device_info,
        sensor_definition,
    ) -> None:
        """Initialize the sensor from dynamic definition."""
        self._platform_name = hub_name
        self._hub = hub
        self._prefix = sensor_definition['component']
        self._key = sensor_definition['key']
        self._name = f"{self._platform_name} {sensor_definition['name']}"
        self._attr_unique_id = (
            f"{self._platform_name.lower()}_{self._prefix}_{self._key}"
        )
        # Use component_key for entity_id instead of long human-readable name
        self._attr_object_id = f"{self._prefix}_{self._key}".lower()
        self._unit_of_measurement = sensor_definition.get('unit')
        self._icon = sensor_definition.get('icon')
        self._device_info = device_info
        self._state = None
        
        # Set device class from definition
        device_class = sensor_definition.get('device_class')
        if device_class:
            self._attr_device_class = device_class
        
        # Set state class from definition (preferred) or infer from device class
        state_class = sensor_definition.get('state_class')
        if state_class:
            # Use state class from dynamic discovery
            self._attr_state_class = state_class
        elif device_class and not sensor_definition.get('no_state_class'):
            # Fallback: Infer state class from device class if not provided
            # (not where discovery decided on none: a text such as a clock
            # time, or yesterday's energy in Wh, which is a fixed figure)
            if device_class in (SensorDeviceClass.TEMPERATURE, SensorDeviceClass.PRESSURE, 
                               SensorDeviceClass.POWER, SensorDeviceClass.VOLUME_FLOW_RATE,
                               SensorDeviceClass.WEIGHT, SensorDeviceClass.POWER_FACTOR):
                self._attr_state_class = SensorStateClass.MEASUREMENT
            elif device_class in (SensorDeviceClass.ENERGY, SensorDeviceClass.DURATION):
                # Energy should be total_increasing, but duration depends on the key
                if device_class == SensorDeviceClass.ENERGY:
                    self._attr_state_class = SensorStateClass.TOTAL_INCREASING
                else:
                    # For duration, hours are total_increasing, others are measurement
                    if self._unit_of_measurement == UnitOfTime.HOURS:
                        self._attr_state_class = SensorStateClass.TOTAL_INCREASING
                    else:
                        self._attr_state_class = SensorStateClass.MEASUREMENT
        
        # Some keys need special handling for state class (override if needed)
        # Use case-insensitive comparison to handle any API case variations
        key_normalized = self._key.replace("#2", "").lower()
        if key_normalized in (
            'l_state', 'mode_auto', 'oekomode', 'l_wireless_id',
            'l_jaz_all', 'l_jaz_heat', 'l_jaz_cool', 'l_az_all', 'l_az_heat', 
            'l_az_cool', 'l_cop',
        ):
            self._attr_state_class = SensorStateClass.MEASUREMENT
        
        _LOGGER.debug(
            "Adding dynamic PellematicSensor: %s, %s, %s, %s",
            self._name, self._attr_unique_id, self._unit_of_measurement, self._icon,
        )

    async def async_added_to_hass(self):
        """Register callbacks."""
        self._hub.async_add_pellematic_sensor(self._api_data_updated)

    async def async_will_remove_from_hass(self) -> None:
        self._hub.async_remove_pellematic_sensor(self._api_data_updated)

    @callback
    def _api_data_updated(self):
        self.async_write_ha_state()

    def _compute_state(self):
        """Compute the sensor state from the latest hub data.

        Returns None if the key is missing or the value was sanitized away.
        Non-numeric values (e.g. time-range strings like "00:00-00:00")
        bypass scaling and unit conversion and are returned as-is.
        """
        try:
            raw_data = self._hub.data[self._prefix][self._key.replace("#2", "")]
        except KeyError:
            return None

        current_value = get_api_value(raw_data)

        try:
            current_value = _sanitize_oekofen_value(raw_data, current_value)
        except Exception:
            pass
        if current_value is None:
            return None

        # Scale by 'factor' only for numeric values. String values (e.g.
        # heating-schedule "HH:MM-HH:MM") still ship with factor=1 in the
        # API metadata — silently skip them instead of warning every poll.
        if not isinstance(current_value, (int, float)) or isinstance(current_value, bool):
            return current_value

        factor = raw_data.get("factor") if isinstance(raw_data, dict) else None
        if factor is not None and _factor_is_misdeclared(self._prefix, self._key, current_value):
            factor = 1
        elif is_fraction_percent(self._prefix, self._key, raw_data):
            factor = 100
        if factor is not None:
            try:
                result = float(current_value) * float(factor)
                return int(result) if result.is_integer() else result
            except (ValueError, TypeError):
                pass
            return current_value

        # Unit-based fallback scaling for old firmware that has no 'factor'.
        # Raw values come as whole numbers (tenths of a degree). A decimal
        # number is already in its unit: the heat pump reports 12.2 for
        # 12.2 °C, and int() would have made 1.2 of it.
        if isinstance(current_value, float):
            return current_value
        try:
            if getattr(self, "_attr_device_class", None) == SensorDeviceClass.TEMPERATURE:
                return int(current_value) / 10
            if self._unit_of_measurement == UnitOfVolumeFlowRate.LITERS_PER_MINUTE:
                return int(current_value) * 60
            if self._unit_of_measurement == UnitOfPower.KILO_WATT:
                return int(current_value) / 10
            if self._unit_of_measurement == UnitOfEnergy.KILO_WATT_HOUR:
                divisor = 10 if self._prefix.lower().startswith("se") else 10000
                return int(current_value) / divisor
        except (ValueError, TypeError):
            pass

        return current_value

    @callback
    def _update_state(self):
        self._state = self._compute_state()

    @property
    def name(self):
        """Return the name."""
        return f"{self._name}"

    @property
    def unit_of_measurement(self):
        """Return the unit of measurement."""
        return self._unit_of_measurement

    @property
    def icon(self):
        """Return the sensor icon."""
        return self._icon

    @property
    def state(self):
        """Return the state of the sensor."""
        return self._compute_state()

    @property
    def extra_state_attributes(self):
        """Decoded state bits for `L_state` of hk, ww, pu and sk, else nothing."""
        if self._key.lower() != "l_state" or state_bits.kind_of(self._prefix) is None:
            return None
        try:
            raw_data = self._hub.data[self._prefix][self._key]
        except (KeyError, TypeError):
            return None
        hass = getattr(self, "hass", None)
        language = hass.config.language if hass is not None else "en"
        return {
            "flags": state_bits.flags(self._prefix, raw_data),
            "flags_text": state_bits.describe(self._prefix, raw_data, language),
        }

    @property
    def should_poll(self) -> bool:
        """Data is delivered by the hub"""
        return False

    @property
    def device_info(self) -> Optional[dict[str, Any]]:
        return self._device_info
