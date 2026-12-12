"""The Ökofen Pellematic Compact Integration."""
import asyncio
import logging
import re
import time
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Optional, Callable, Any, Dict, Set
from collections.abc import Awaitable
import json
import urllib
import urllib.error
import urllib.parse
import urllib.request
import http.client

import voluptuous as vol

import homeassistant.helpers.config_validation as cv
from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.const import CONF_NAME, CONF_HOST, CONF_SCAN_INTERVAL
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse
from homeassistant.core import callback
from homeassistant.exceptions import ConfigEntryNotReady, HomeAssistantError, ServiceValidationError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import async_track_time_interval
from .migration import async_migrate_entity_ids, async_check_and_warn_entity_changes, entity_warning_notification_id, ENTITY_WARNING_SHOWN_KEY, MIGRATION_NOTIFICATION_SHOWN_KEY
from .const import (
    CONF_CHARSET,
    DEFAULT_CHARSET,
    CONF_API_SUFFIX,
    DEFAULT_API_SUFFIX,
    CONF_OLD_FIRMWARE,
    CONF_NOTIFICATIONS,
    DEFAULT_OLD_FIRMWARE,
    DEFAULT_NOTIFICATIONS,
    DEFAULT_HOST,
    DOMAIN,
    DEFAULT_NAME,
    DEFAULT_SCAN_INTERVAL,
    CONF_NUM_OF_HEATING_CIRCUIT,
    CONF_NUM_OF_HOT_WATER,
    CONF_NUM_OF_PELLEMATIC_HEATER,
    CONF_NUM_OF_SMART_PV_SE,
    CONF_NUM_OF_SMART_PV_SK,
    CONF_NUM_OF_HEAT_PUMPS,
    CONF_NUM_OF_WIRELESS_SENSORS,
    CONF_NUM_OF_BUFFER_STORAGE,
    CONF_SOLAR_CIRCUIT,
    CONF_CIRCULATOR,
    CONF_SMART_PV,
    CONF_STIRLING,
    DEFAULT_NUM_OF_HEATING_CIRCUIT,
    DEFAULT_NUM_OF_HOT_WATER,
    DEFAULT_NUM_OF_PELLEMATIC_HEATER,
    DEFAULT_NUM_OF_SMART_PV_SE,
    DEFAULT_NUM_OF_SMART_PV_SK,
    DEFAULT_NUM_OF_HEAT_PUMPS,
    DEFAULT_NUM_OF_WIRELESS_SENSORS,
    DEFAULT_NUM_OF_BUFFER_STORAGE,
    ApiUsagePageError,
    is_api_usage_page,
)

_LOGGER = logging.getLogger(__name__)

# Current config version
CONFIG_VERSION = 2

PELLEMATIC_SCHEMA = vol.Schema(
    {
        vol.Optional(CONF_NAME, default=DEFAULT_NAME): cv.string,
        vol.Optional(CONF_HOST, default=DEFAULT_HOST): cv.string,
        vol.Optional(CONF_CHARSET, default=DEFAULT_CHARSET): cv.string,
        vol.Optional(
            CONF_SCAN_INTERVAL, default=DEFAULT_SCAN_INTERVAL
        ): cv.positive_int,
    }
)

CONFIG_SCHEMA = vol.Schema(
    {DOMAIN: vol.Schema({cv.slug: PELLEMATIC_SCHEMA})}, extra=vol.ALLOW_EXTRA
)

PLATFORMS = ["sensor", "binary_sensor", "select", "number", "climate", "button", "switch", "lock"]


@dataclass
class PellematicData:
    """What one installation keeps while it is loaded (ConfigEntry.runtime_data)."""

    hub: "PellematicHub"
    diagnosis: Any = None  # DiagnosisMonitor, once started
    dashboard: dict = field(default_factory=lambda: {"lock": None})  # shared by switch and lock


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    """Set up the Ökofen Pellematic component: the actions exist once, for every installation."""
    await async_setup_services(hass)
    return True


def _api_response_has_metadata(data: dict) -> bool:
    """Check if API response contains metadata (val, unit, factor).
    
    Args:
        data: Parsed JSON data from API
        
    Returns:
        True if response contains metadata, False if simple values only
    """
    for section_key, section_value in data.items():
        if isinstance(section_value, dict):
            for field_key, field_value in section_value.items():
                if isinstance(field_value, dict):
                    if any(key in field_value for key in ['val', 'unit', 'factor', 'format']):
                        return True
    return False


def _charset_from_raw(raw_data: bytes) -> str:
    """Pick 'utf-8' or 'iso-8859-1' for a raw API response.

    Handles mixed-encoding responses (mostly UTF-8 with a few ISO-8859-1 bytes)
    by preferring UTF-8 unless more than 20% of the non-ASCII characters are
    undecodable.
    """
    try:
        raw_data.decode('utf-8')
        return 'utf-8'
    except UnicodeDecodeError:
        decoded_utf8_replace = raw_data.decode('utf-8', errors='replace')
        replacement_count = decoded_utf8_replace.count('�')
        non_ascii_count = sum(1 for char in decoded_utf8_replace if ord(char) > 127)
        if non_ascii_count > 0 and replacement_count / non_ascii_count < 0.2:
            return 'utf-8'
        return 'iso-8859-1'


def _probe_api_url(url: str, timeout: int = 10) -> Optional[tuple[Dict[str, Any], str]]:
    """Fetch and parse one API URL, returning (data, charset) or None on failure.

    Never raises for connection/parse problems so callers can transparently try
    the other suffix. Empty or non-dict responses are treated as failures.
    """
    req = urllib.request.Request(url)
    response = None
    try:
        response = urllib.request.urlopen(req, timeout=timeout)
        raw_data = response.read()
    except Exception as e:
        _LOGGER.debug("API probe failed for suffix on %s: %s", url[-2:], e)
        return None
    finally:
        if response is not None:
            response.close()

    if not raw_data:
        return None

    charset = _charset_from_raw(raw_data)
    try:
        str_response = raw_data.decode(charset, 'ignore')
        str_response = str_response.replace("L_statetext:", 'L_statetext":')
        data = json.loads(str_response, strict=False)
    except Exception as e:
        _LOGGER.debug("API probe parse failed: %s", e)
        return None

    if not isinstance(data, dict) or not data:
        return None
    return data, charset


def _detect_api_config(host: str) -> tuple[str, str, bool]:
    """Detect charset and API suffix from API response (blocking function for executor).

    Suffix and metadata are *independent* (issue #191). Some firmware returns
    bare values (no metadata) yet only works with a single '?' (US 3.10 drops
    the connection on '??'); other old firmware (Euro v3.10d) exposes richer
    metadata via '??'. So we choose the suffix empirically, preferring '?':

    - '?' has metadata            → modern firmware:      '?',  old_firmware=False
    - '?' bare, '??' has metadata → Euro old firmware:    '??', old_firmware=True
    - '?' bare, '??' worse/broken → US-style old firmware: '?', old_firmware=True
    - '?' unusable, '??' works    → old firmware:          '??', old_firmware=True

    The old_firmware flag now purely reflects "response has no metadata" (bare
    data format) and no longer forces the suffix.

    Args:
        host: The API host URL (without ? or ??)

    Returns:
        Tuple of (charset, api_suffix, old_firmware)

    Raises:
        Exception: If API is unreachable/invalid with both '?' and '??'
    """
    if not host or host == DEFAULT_HOST:
        raise ValueError(f"Invalid host: {host}")

    clean_host = host.strip().rstrip('?')

    _LOGGER.debug("Detecting API config: probing '?'...")
    single = _probe_api_url(clean_host + '?')
    if single is not None:
        data, charset = single
        if _api_response_has_metadata(data):
            _LOGGER.info("API '?' response has metadata - modern firmware, suffix '?'")
            return charset, '?', False

        # Bare data on '?'. Probe '??' and only switch if it is strictly richer.
        _LOGGER.debug("API '?' returned bare data - probing '??' for richer metadata...")
        double = _probe_api_url(clean_host + '??')
        if double is not None and _api_response_has_metadata(double[0]):
            _LOGGER.info("API '??' response has metadata - old firmware, suffix '??'")
            return double[1], '??', True

        _LOGGER.info(
            "API '?' returns bare data and '??' is not richer/available "
            "- old firmware, keeping suffix '?'"
        )
        return charset, '?', True

    # '?' unusable - fall back to '??'
    _LOGGER.debug("API '?' unusable - probing '??'...")
    double = _probe_api_url(clean_host + '??')
    if double is not None:
        _LOGGER.info("API '?' unusable but '??' works - old firmware, suffix '??'")
        return double[1], '??', True

    raise ConnectionError(
        f"Could not fetch usable data from {host} with either '?' or '??'"
    )


def _detect_api_charset(host: str) -> str:
    """Detect charset from API response (blocking function for executor).
    
    Args:
        host: The API host URL
        
    Returns:
        Detected charset ('utf-8' or 'iso-8859-1')
        
    Raises:
        Exception: If API is unreachable or invalid
    """
    if not host or host == DEFAULT_HOST:
        # Don't try to connect to placeholder/invalid hosts
        raise ValueError(f"Invalid host: {host}")
    
    url = host.strip()
    if not url.endswith('?'):
        url += '?'
    
    req = urllib.request.Request(url)
    response = None
    
    try:
        response = urllib.request.urlopen(req, timeout=5)
        raw_data = response.read()
        
        if not raw_data:
            raise ValueError("Empty API response")
        
        # Try UTF-8 first with strict decoding and mixed encoding support
        try:
            decoded_utf8 = raw_data.decode('utf-8')
            # Check if it contains any non-ASCII characters
            if any(ord(char) > 127 for char in decoded_utf8):
                return 'utf-8'
            # Only ASCII characters - default to UTF-8 (modern standard)
            return 'utf-8'
        except UnicodeDecodeError:
            # Try UTF-8 with replace to detect mixed encoding
            decoded_utf8_replace = raw_data.decode('utf-8', errors='replace')
            replacement_count = decoded_utf8_replace.count('�')
            non_ascii_count = sum(1 for char in decoded_utf8_replace if ord(char) > 127)
            
            # If less than 20% of non-ASCII chars are problematic, prefer UTF-8
            # This handles mixed encoding where most content is UTF-8 but some fields have ISO-8859-1 bytes
            # Increased threshold from 10% to 20% to handle smaller responses
            if non_ascii_count > 0 and replacement_count / non_ascii_count < 0.2:
                return 'utf-8'
            else:
                return 'iso-8859-1'
    finally:
        if response is not None:
            response.close()


async def async_migrate_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Migrate old config entry to new version."""
    _LOGGER.debug("Migrating config entry from version %s", entry.version)

    if entry.version > CONFIG_VERSION:
        # Recovery path for users who installed an intermediate broken release
        # that bumped the entry to a higher version. Strip the obsolete pending
        # flag (if present) and set the version back to the current one. Without
        # this, HA's async_migrate keeps calling us on every restart because
        # entry.version != handler.VERSION.
        new_data = {
            k: v for k, v in entry.data.items()
            if k != "pending_binary_sensor_domain_migration"
        }
        hass.config_entries.async_update_entry(
            entry, data=new_data, version=CONFIG_VERSION
        )
        _LOGGER.info(
            "Recovered config entry from intermediate version %s → %s",
            entry.version, CONFIG_VERSION,
        )
        return True

    if entry.version == 1:
        # Migrate from version 1 to version 2
        new_data = {**entry.data}
        
        # Add missing config values with defaults if not present
        new_data.setdefault(CONF_STIRLING, False)
        new_data.setdefault(CONF_SMART_PV, False)
        new_data.setdefault(CONF_CIRCULATOR, False)
        new_data.setdefault(CONF_NUM_OF_HOT_WATER, DEFAULT_NUM_OF_HOT_WATER)
        new_data.setdefault(CONF_NUM_OF_PELLEMATIC_HEATER, DEFAULT_NUM_OF_PELLEMATIC_HEATER)
        new_data.setdefault(CONF_NUM_OF_SMART_PV_SE, DEFAULT_NUM_OF_SMART_PV_SE)
        new_data.setdefault(CONF_NUM_OF_SMART_PV_SK, DEFAULT_NUM_OF_SMART_PV_SK)
        new_data.setdefault(CONF_NUM_OF_HEAT_PUMPS, DEFAULT_NUM_OF_HEAT_PUMPS)
        new_data.setdefault(CONF_NUM_OF_WIRELESS_SENSORS, DEFAULT_NUM_OF_WIRELESS_SENSORS)
        new_data.setdefault(CONF_NUM_OF_BUFFER_STORAGE, DEFAULT_NUM_OF_BUFFER_STORAGE)
        new_data.setdefault(CONF_SOLAR_CIRCUIT, False)
        
        # Auto-detect charset and API suffix if not present
        if CONF_CHARSET not in new_data or CONF_API_SUFFIX not in new_data or CONF_OLD_FIRMWARE not in new_data:
            try:
                host = new_data.get(CONF_HOST, DEFAULT_HOST).rstrip('?')
                detected_charset, detected_suffix, detected_old_firmware = await hass.async_add_executor_job(
                    _detect_api_config, host
                )
                new_data[CONF_CHARSET] = detected_charset
                new_data[CONF_API_SUFFIX] = detected_suffix
                new_data[CONF_OLD_FIRMWARE] = detected_old_firmware
                _LOGGER.info(
                    "Migration V1→V2: Auto-detected charset '%s', API suffix '%s', old_firmware=%s for %s",
                    detected_charset, detected_suffix, detected_old_firmware, host
                )
            except Exception as e:
                _LOGGER.warning(
                    "Migration V1→V2: Failed to auto-detect config, using defaults: %s",
                    e
                )
                new_data[CONF_CHARSET] = DEFAULT_CHARSET
                new_data[CONF_API_SUFFIX] = DEFAULT_API_SUFFIX
                new_data[CONF_OLD_FIRMWARE] = DEFAULT_OLD_FIRMWARE
        
        hass.config_entries.async_update_entry(entry, data=new_data, version=2)
        _LOGGER.info("Migration to version 2 successful")

    # V2→V3 was previously used for a cross-domain entity_id rename of binary
    # sensors. That was unsound — HA's entity registry rejects cross-domain
    # renames (raises ValueError "New entity ID should be same domain"). The
    # cleanup is now surfaced via the Repairs platform on each async_setup_entry
    # (see async_refresh_legacy_binary_sensor_repair_issue in migration.py).

    return True


# Constants for retry setup
RETRY_INTERVAL_SECONDS = 60
RETRY_WARNING_MESSAGE = (
    "Initial {platform} setup incomplete. Will retry every {interval} seconds until successful. "
    "You can also manually trigger rediscovery using the 'oekofen_pellematic_compact.rediscover_components' service."
)


async def setup_platform_with_retry(
    hass: HomeAssistant,
    hub: 'PellematicHub',
    hub_name: str,
    device_info: Dict[str, Any],
    platform_name: str,
    entity_factory: Callable[[Dict[str, Any]], Any],
    async_add_entities: Callable[[list], None],
) -> None:
    """Common setup logic for all platforms with retry mechanism.
    
    Args:
        hass: Home Assistant instance
        hub: PellematicHub instance
        hub_name: Name of the hub
        device_info: Device information dictionary
        platform_name: Platform name for logging (e.g., "sensor", "number")
        entity_factory: Function that creates entities from discovery data
        async_add_entities: Callback to add entities to Home Assistant
    """
    # Track which entities have been added to avoid duplicates
    added_entity_ids: Set[str] = set()
    
    async def setup_entities_from_data() -> bool:
        """Discover and add entities from current API data."""
        entities = []
        
        # Get API data
        data = await hub.async_get_data()
        
        if not data:
            _LOGGER.debug("No API data available yet for %s discovery", platform_name)
            return False
        
        try:
            # Create entities using the provided factory function
            new_entities = entity_factory(data)
            
            # Track and add only new entities
            for entity in new_entities:
                entity_id = getattr(entity, '_entity_id_key', None)
                if entity_id and entity_id in added_entity_ids:
                    continue
                
                entities.append(entity)
                if entity_id:
                    added_entity_ids.add(entity_id)
            
            if entities:
                _LOGGER.debug("Adding %i new %s entities", len(entities), platform_name)
                async_add_entities(entities)
                return True
            else:
                _LOGGER.debug("No new %s entities to add", platform_name)
                return len(added_entity_ids) > 0  # Success if we added entities before
                
        except Exception as e:
            _LOGGER.error("Error during %s discovery: %s", platform_name, e)
            return False
    
    # Try initial setup
    success = await setup_entities_from_data()
    
    if not success and len(added_entity_ids) == 0:
        _LOGGER.warning(
            RETRY_WARNING_MESSAGE.format(
                platform=platform_name,
                interval=RETRY_INTERVAL_SECONDS
            )
        )
        
        # Set up retry mechanism
        async def retry_setup(now: Any) -> None:
            """Retry entity setup periodically."""
            success = await setup_entities_from_data()
            if success:
                _LOGGER.info("%s entity setup completed successfully after retry", platform_name.capitalize())
                # Cancel further retries
                if hasattr(retry_setup, 'cancel'):
                    retry_setup.cancel()
        
        # Track the interval so we can cancel it later
        retry_setup.cancel = async_track_time_interval(
            hass, retry_setup, timedelta(seconds=RETRY_INTERVAL_SECONDS)
        )


def discover_components_from_api(data: Dict[str, Any]) -> Dict[str, Any]:
    """Auto-discover available components from API response.
    
    Args:
        data: The API response data
        
    Returns:
        Dictionary with discovered component counts
    """
    discovered = {}
    
    # Count heating circuits (hk1, hk2, ...)
    hk_count = len([k for k in data.keys() if k.startswith('hk') and k[2:].isdigit()])
    if hk_count > 0:
        discovered[CONF_NUM_OF_HEATING_CIRCUIT] = hk_count
        _LOGGER.debug("Discovered %d heating circuit(s)", hk_count)
    
    # Count hot water circuits (ww1, ww2, ...)
    ww_count = len([k for k in data.keys() if k.startswith('ww') and k[2:].isdigit()])
    if ww_count > 0:
        discovered[CONF_NUM_OF_HOT_WATER] = ww_count
        _LOGGER.debug("Discovered %d hot water circuit(s)", ww_count)
    
    # Count pellematic heaters (pe1, pe2, ...)
    pe_count = len([k for k in data.keys() if k.startswith('pe') and k[2:].isdigit()])
    if pe_count > 0:
        discovered[CONF_NUM_OF_PELLEMATIC_HEATER] = pe_count
        _LOGGER.debug("Discovered %d pellematic heater(s)", pe_count)
    
    # Count solar collectors SK (sk1, sk2, ...)
    sk_count = len([k for k in data.keys() if k.startswith('sk') and k[2:].isdigit()])
    if sk_count > 0:
        discovered[CONF_NUM_OF_SMART_PV_SK] = sk_count
        discovered[CONF_SOLAR_CIRCUIT] = True
        _LOGGER.debug("Discovered %d solar collector(s) SK", sk_count)
    
    # Count solar collectors SE (se1, se2, ...)
    se_count = len([k for k in data.keys() if k.startswith('se') and k[2:].isdigit()])
    if se_count > 0:
        discovered[CONF_NUM_OF_SMART_PV_SE] = se_count
        if not discovered.get(CONF_SOLAR_CIRCUIT):
            discovered[CONF_SOLAR_CIRCUIT] = True
        _LOGGER.debug("Discovered %d solar collector(s) SE", se_count)
    
    # Count heat pumps (wp1, wp2, ...)
    wp_count = len([k for k in data.keys() if k.startswith('wp') and k[2:].isdigit()])
    if wp_count > 0:
        discovered[CONF_NUM_OF_HEAT_PUMPS] = wp_count
        _LOGGER.debug("Discovered %d heat pump(s)", wp_count)
    
    # Count buffer storage (pu1, pu2, ...)
    pu_count = len([k for k in data.keys() if k.startswith('pu') and k[2:].isdigit()])
    if pu_count > 0:
        discovered[CONF_NUM_OF_BUFFER_STORAGE] = pu_count
        _LOGGER.debug("Discovered %d buffer storage(s)", pu_count)
    
    # Count wireless sensors (wireless1, wireless2, ...)
    wireless_count = len([k for k in data.keys() if k.startswith('wireless') and k[8:].isdigit()])
    if wireless_count > 0:
        discovered[CONF_NUM_OF_WIRELESS_SENSORS] = wireless_count
        _LOGGER.debug("Discovered %d wireless sensor(s)", wireless_count)
    
    # Detect special components
    if 'stirling' in data:
        discovered[CONF_STIRLING] = True
        _LOGGER.debug("Discovered Stirling engine")
    
    if 'circ1' in data:
        discovered[CONF_CIRCULATOR] = True
        _LOGGER.debug("Discovered circulator")
    
    if 'power' in data:
        discovered[CONF_SMART_PV] = True
        _LOGGER.debug("Discovered Smart PV")
    
    return discovered

def _heater_address(host: str) -> str:
    """IP and port of the JSON URL, without the password in its path."""
    try:
        parsed = urllib.parse.urlparse(host)
        return parsed.netloc or "the configured URL"
    except ValueError:
        return "the configured URL"


def _without_password(text: str, host: str) -> str:
    """Error texts may quote the URL; the JSON password is its first path segment."""
    try:
        password = urllib.parse.urlparse(host).path.strip("/").split("/")[0]
    except ValueError:
        return text
    return text.replace(password, "***") if password else text


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up a Ökofen Pellematic Component."""
    host = entry.data[CONF_HOST].rstrip('?')  # Remove any existing suffix
    name = entry.data[CONF_NAME]
    scan_interval = entry.data.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
    
    asked_heater = False  # the detection below asks the heater itself
    # CRITICAL: Auto-detect and save charset/api_suffix/old_firmware if missing
    # This is a fallback for installations that were migrated before auto-detection was added
    if CONF_CHARSET not in entry.data or CONF_API_SUFFIX not in entry.data or CONF_OLD_FIRMWARE not in entry.data:
        _LOGGER.warning(
            "Setup %s: CONF_CHARSET, CONF_API_SUFFIX, or CONF_OLD_FIRMWARE missing! Attempting auto-detection...",
            name
        )
        asked_heater = True
        try:
            detected_charset, detected_suffix, detected_old_firmware = await hass.async_add_executor_job(
                _detect_api_config, host
            )
            # Update the config entry with detected values
            new_data = {
                **entry.data,
                CONF_CHARSET: detected_charset,
                CONF_API_SUFFIX: detected_suffix,
                CONF_OLD_FIRMWARE: detected_old_firmware
            }
            hass.config_entries.async_update_entry(entry, data=new_data)
            charset = detected_charset
            api_suffix = detected_suffix
            _LOGGER.info(
                "Setup %s: Auto-detected and saved charset '%s', API suffix '%s', old_firmware=%s",
                name, detected_charset, detected_suffix, detected_old_firmware
            )
        except Exception as e:
            _LOGGER.error(
                "Setup %s: Failed to auto-detect config, using defaults: %s",
                name, e
            )
            charset = DEFAULT_CHARSET
            api_suffix = DEFAULT_API_SUFFIX
    else:
        charset = entry.data[CONF_CHARSET]
        api_suffix = entry.data[CONF_API_SUFFIX]

    _LOGGER.debug("Setup Pellematic Hub %s, %s (charset: %s, API suffix: %s)", 
                  DOMAIN, name, charset, api_suffix)
    _LOGGER.info("Setting up Ökofen Pellematic integration '%s' at %s", name, _heater_address(host))

    hub = PellematicHub(hass, name, host, scan_interval, charset, api_suffix)
    if asked_heater:
        # the detection has just asked the heater: give the first fetch its 2.5 s
        hub.note_request()

    # The heater must answer before anything starts: otherwise Home Assistant
    # keeps the entry in "retrying setup", shows why and tries again by itself.
    _LOGGER.debug("Pre-fetching API data for %s", name)
    if not await hub.fetch_pellematic_data() or not hub.data:
        reason = _without_password(str(hub.last_error or "empty answer"), host)
        raise ConfigEntryNotReady(f"The heater at {_heater_address(host)} did not answer: {reason}")
    _LOGGER.info("Successfully pre-fetched API data for '%s' - %d top-level keys found", name, len(hub.data))

    # Register the hub.
    entry.runtime_data = PellematicData(hub=hub)

    from .diagnosis import DiagnosisMonitor

    diagnosis = DiagnosisMonitor(
        hass, hub, entry.entry_id, name,
        notify=entry.data.get(CONF_NOTIFICATIONS, DEFAULT_NOTIFICATIONS),
    )
    await diagnosis.async_start()
    entry.runtime_data.diagnosis = diagnosis

    # Run one-time entity ID migration and entity ID warning check.
    # Flags are persisted in entry.data so each check runs at most once.
    # Both flags are written in a single async_update_entry call at the end
    # to prevent a failed first write from causing the second write to silently
    # drop the first flag (which would make the migration re-run on every restart).
    flags_to_persist = {}

    if not entry.data.get(MIGRATION_NOTIFICATION_SHOWN_KEY, False):
        try:
            migrated = await async_migrate_entity_ids(hass, entry.entry_id, name)
            if migrated > 0:
                _LOGGER.info("Preserved %d entity IDs for backwards compatibility", migrated)
        except Exception as e:
            _LOGGER.warning("Entity ID migration failed (non-critical): %s", e)
        # Always mark as done — even on failure — so the notification is never
        # re-sent on subsequent restarts regardless of what went wrong above.
        flags_to_persist[MIGRATION_NOTIFICATION_SHOWN_KEY] = True
    else:
        _LOGGER.debug("Entity ID migration already completed for %s, skipping", name)

    if not entry.data.get(ENTITY_WARNING_SHOWN_KEY, False):
        try:
            found = await async_check_and_warn_entity_changes(hass, entry.entry_id, name)
            if found:
                _LOGGER.info(
                    "%s: %d entity IDs contain words in the language of the boiler. That is normal "
                    "and needs no action; the IDs stay as they are. Details at debug level.",
                    name, len(found),
                )
            for line in found:
                _LOGGER.debug(line)
        except Exception as e:
            _LOGGER.debug("Entity ID check failed (non-critical): %s", e)
        flags_to_persist[ENTITY_WARNING_SHOWN_KEY] = True
    else:
        _LOGGER.debug("Entity ID check already completed for %s, skipping", name)

    # Versions up to 4.8.1 put that list into a notification that read like a
    # warning about a normal state. Take it away where it is still shown.
    try:
        from homeassistant.components import persistent_notification

        persistent_notification.async_dismiss(hass, entity_warning_notification_id(name))
    except Exception as e:  # noqa: BLE001 - never worth failing the setup
        _LOGGER.debug("Could not dismiss the old entity ID notification: %s", e)

    if flags_to_persist:
        hass.config_entries.async_update_entry(
            entry, data={**entry.data, **flags_to_persist}
        )

    # Strip the obsolete pending-migration flag if a user came from an
    # intermediate broken release that persisted it but stayed on V2 somehow.
    # (The V3-stranded path is handled by async_migrate_entry above.)
    if "pending_binary_sensor_domain_migration" in entry.data:
        hass.config_entries.async_update_entry(
            entry,
            data={
                k: v for k, v in entry.data.items()
                if k != "pending_binary_sensor_domain_migration"
            },
        )

    # Sync Repairs issue for orphan sensor.* entries that should be under the
    # binary_sensor.* domain. The Repairs flow lets the user opt into deleting
    # them (binary_sensor.py then recreates them under the right domain). Auto-
    # clears once the user has cleaned them up.
    from .migration import async_refresh_legacy_binary_sensor_repair_issue

    try:
        orphan_count = await async_refresh_legacy_binary_sensor_repair_issue(hass, entry)
        if orphan_count:
            _LOGGER.info(
                "%d binary-sensor entities still under sensor.* — Repairs issue raised",
                orphan_count,
            )
    except Exception as e:
        _LOGGER.debug("Repairs sync failed (non-critical): %s", e)

    _LOGGER.info("Ökofen Pellematic '%s': Starting platform setup (%s)", name, ", ".join(PLATFORMS))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    diagnosis.async_load_history()  # needs the registered entities
    _LOGGER.info("Ökofen Pellematic '%s': Setup complete - entities should be available within 1 minute", name)
    return True


async def async_setup_services(hass: HomeAssistant) -> None:
    """Set up services for the integration."""
    
    async def handle_rediscover_components(call) -> None:
        """Handle the rediscover_components service call."""
        config_entry_id = call.data.get("config_entry_id")

        if config_entry_id:
            entry = hass.config_entries.async_get_entry(config_entry_id)
            if entry is None or entry.domain != DOMAIN:
                raise ServiceValidationError(f"'{config_entry_id}' is no Ökofen config entry")
            if entry.state is not ConfigEntryState.LOADED:
                raise ServiceValidationError(
                    f"The installation '{entry.title or entry.data.get(CONF_NAME)}' is not loaded; "
                    "wait until it has started, or reload it"
                )
            entries = [entry]
        else:
            entries = [
                entry for entry in hass.config_entries.async_entries(DOMAIN)
                if entry.state is ConfigEntryState.LOADED
            ]
            if not entries:
                raise ServiceValidationError("There is no loaded Ökofen installation")
        for entry in entries:
            await rediscover_and_update_entry(hass, entry)
    
    # Register service only once
    if not hass.services.has_service(DOMAIN, "rediscover_components"):
        hass.services.async_register(
            DOMAIN,
            "rediscover_components",
            handle_rediscover_components,
        )

    async def handle_generate_dashboard(call: ServiceCall) -> ServiceResponse:
        """Return the dashboard view for an installation, optionally save it too."""
        from . import dashboard

        entry = _dashboard_entry(hass, call.data.get("config_entry_id"))
        if entry.state is not ConfigEntryState.LOADED:
            raise ServiceValidationError(
                f"The installation '{entry.title or entry.data.get(CONF_NAME)}' is not loaded; "
                "wait until it has started, or reload it"
            )
        available = await hass.async_add_executor_job(dashboard.languages)
        language = (call.data.get("language") or "").strip().lower() or _dashboard_language(
            hass.config.language, available
        )
        if language not in available:
            raise ServiceValidationError(
                f"no dashboard translation for '{language}', available: {', '.join(available)}"
            )
        entities = dashboard_entities(hass, entry)  # reads the registry: event loop only
        from . import lock as dashboard_lock

        # The PIN lock is part of the view only when a PIN comes with this call.
        hub_name = entry.data[CONF_NAME]
        lock = dashboard.canonical_id("lock", dashboard_lock.unique_id(hub_name), hub_name)
        switch = dashboard.canonical_id("switch", dashboard_lock.unique_id(hub_name), hub_name)
        entities.pop(lock, None)
        pin = call.data.get("pin")
        if pin and call.data.get("remove_pin"):
            raise ServiceValidationError("pin and remove_pin exclude each other")
        if pin:
            if switch not in entities:
                raise ServiceValidationError(
                    "The PIN needs the switch 'Dashboard: show controls' of this installation, "
                    "which is disabled or missing"
                )
            dashboard_lock.async_check_lock_usable(hass, entry)
            entities[lock] = dashboard_lock.planned_lock_entity_id(hass, entry)

        def build():
            return dashboard.generate(
                entities,
                language,
                pellet_price=call.data.get("pellet_price"),
                ash_box_kg=call.data.get("ash_box_kg"),
            )

        async def save(view) -> None:
            if call.data.get("save_file"):
                path = hass.config.path(DASHBOARD_FILE)
                await hass.async_add_executor_job(_write_text, path, dashboard.to_yaml(view))
                _LOGGER.info("Dashboard for '%s' written to %s", hub_name, path)

        try:
            view = await hass.async_add_executor_job(build)
            await save(view)
            # Only now, with the view built and written, is the PIN touched: a
            # call that fails leaves it as it was.
            if pin:
                real = await dashboard_lock.async_set_pin(hass, entry, pin)
                if real != entities[lock]:
                    # the lock got another entity ID than planned: the view follows it
                    entities[lock] = real
                    view = await hass.async_add_executor_job(build)
                    await save(view)
            elif call.data.get("remove_pin"):
                await dashboard_lock.async_remove_pin(hass, entry)
        except dashboard.DashboardError as err:
            raise ServiceValidationError(str(err)) from err
        except OSError as err:
            raise HomeAssistantError(f"could not write {DASHBOARD_FILE}: {err}") from err
        return view

    if not hass.services.has_service(DOMAIN, "generate_dashboard"):
        hass.services.async_register(
            DOMAIN,
            "generate_dashboard",
            handle_generate_dashboard,
            schema=GENERATE_DASHBOARD_SCHEMA,
            supports_response=SupportsResponse.ONLY,
        )


DASHBOARD_FILE = "oekofen_pellematic_dashboard.yaml"

GENERATE_DASHBOARD_SCHEMA = vol.Schema({
    vol.Optional("config_entry_id"): cv.string,
    vol.Optional("language"): cv.string,
    vol.Optional("pellet_price"): vol.All(vol.Coerce(float), vol.Range(min=0, max=1000)),
    vol.Optional("ash_box_kg"): vol.All(vol.Coerce(float), vol.Range(min=0, max=1000, min_included=False)),
    vol.Optional("pin"): vol.All(cv.string, vol.Match(r"^\d{4,8}$", msg="the PIN must be 4 to 8 digits")),
    vol.Optional("remove_pin", default=False): cv.boolean,
    vol.Optional("save_file", default=False): cv.boolean,
})


def _write_text(path: str, text: str) -> None:
    with open(path, "w", encoding="utf-8") as file:
        file.write(text)


def _dashboard_entry(hass: HomeAssistant, entry_id: Optional[str]) -> ConfigEntry:
    """The installation a dashboard is asked for; the only one if none is named."""
    if entry_id:
        entry = hass.config_entries.async_get_entry(entry_id)
        if entry is None or entry.domain != DOMAIN:
            raise ServiceValidationError(f"'{entry_id}' is no Ökofen config entry")
        return entry
    entries = hass.config_entries.async_entries(DOMAIN)
    if len(entries) != 1:
        raise ServiceValidationError(
            "config_entry_id is needed: there is "
            + ("no Ökofen installation" if not entries else "more than one Ökofen installation")
        )
    return entries[0]


def _dashboard_language(configured: Optional[str], available: list) -> str:
    """Home Assistant's language if the dashboard is translated to it, else English."""
    code = (configured or "").split("-")[0].lower()
    return code if code in available else "en"


def dashboard_entities(hass: HomeAssistant, entry: ConfigEntry) -> Dict[str, str]:
    """Template ID -> entity ID for every entity of an installation the dashboard can use.

    Goes through the unique IDs of the entity registry, so it finds entities
    that were renamed by hand or still carry their version 3 IDs. Left out:
    disabled entities, registry entries nothing stands behind any more (a
    removed component), and temperatures without a unit - firmware without
    metadata reports those as raw tenths, which a card would show as 638 °C.
    """
    from .dashboard import canonical_id, needs_unit

    hub_name = entry.data[CONF_NAME]
    registry = er.async_get(hass)
    entities: Dict[str, str] = {}
    for item in er.async_entries_for_config_entry(registry, entry.entry_id):
        state = hass.states.get(item.entity_id)
        if item.disabled_by is not None or state is None:
            continue
        canonical = canonical_id(item.domain, item.unique_id, hub_name)
        if not canonical:
            continue
        if item.domain == "sensor" and needs_unit(canonical) and not state.attributes.get("unit_of_measurement"):
            continue
        entities[canonical] = item.entity_id
    return entities


async def rediscover_and_update_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Re-discover components and update config entry."""
    try:
        hub_name = entry.data[CONF_NAME]
        hub = entry.runtime_data.hub
        
        # Fetch latest data; without an answer the old one would be "re-discovered"
        if not await hub.fetch_pellematic_data():
            raise HomeAssistantError(f"The heater of '{hub_name}' did not answer; try again in a moment")
        
        # Discover components
        discovered = hub.get_discovered_components()
        
        if discovered:
            # Update config entry with discovered values
            new_data = {**entry.data}
            new_data.update(discovered)
            
            hass.config_entries.async_update_entry(entry, data=new_data)
            _LOGGER.info("Re-discovered components for %s: %s", hub_name, discovered)
            
            # Reload the entry to apply changes
            await hass.config_entries.async_reload(entry.entry_id)
        else:
            _LOGGER.warning("No components discovered for %s", hub_name)
    except HomeAssistantError:
        raise
    except Exception as e:
        _LOGGER.error("Failed to re-discover components: %s", e)
        raise HomeAssistantError(f"Re-discovering the components failed: {e}") from e


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """The installation is removed for good: drop what was stored for its dashboard and diagnosis."""
    from homeassistant.helpers.storage import Store

    from .diagnosis import STORAGE_VERSION
    from .lock import async_remove_store

    await async_remove_store(hass, entry.entry_id)
    await Store(hass, STORAGE_VERSION, f"{DOMAIN}.diagnosis.{entry.entry_id}").async_remove()


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload Pellematic entry."""
    name = entry.data.get(CONF_NAME, DEFAULT_NAME)
    _LOGGER.info("Unloading Ökofen Pellematic integration '%s' - entities will become unavailable", name)
    
    unload_ok = all(
        await asyncio.gather(
            *[
                hass.config_entries.async_forward_entry_unload(entry, component)
                for component in PLATFORMS
            ]
        )
    )
    if not unload_ok:
        _LOGGER.error("Failed to unload some platforms for '%s'", name)
        return False

    diagnosis = entry.runtime_data.diagnosis
    if diagnosis is not None:
        await diagnosis.async_stop()
    _LOGGER.info("Successfully unloaded Ökofen Pellematic integration '%s'", name)
    return True


class PellematicHub:
    """Thread safe wrapper class."""

    def __init__(
        self,
        hass: HomeAssistant,
        name: str,
        host: str,
        scan_interval: int,
        charset: str = DEFAULT_CHARSET,
        api_suffix: str = DEFAULT_API_SUFFIX,
    ) -> None:
        """Initialize the hub."""
        self._hass = hass
        self._host = host
        self._charset = charset
        self._api_suffix = api_suffix
        self._lock = asyncio.Lock()
        self._name = name
        self._scan_interval = timedelta(seconds=scan_interval)
        self._unsub_interval_method = None
        self._sensors = []
        self.data = {}
        self.last_error: Optional[Exception] = None  # of the last failed request
        self._last_fetch_time = 0.0  # Track last API call time for rate limiting
        # Ökofen requires >= 2500ms between requests; use a small margin so timing
        # jitter doesn't trip the boiler's "Wait at least 2500ms" 401 (issue #191).
        self._min_fetch_interval = 3.0  # Minimum seconds between API calls

    @callback
    def async_add_pellematic_sensor(self, update_callback) -> None:
        """Listen for data updates."""
        # This is the first sensor, set up interval.
        if not self._sensors:
            self._unsub_interval_method = async_track_time_interval(
                self._hass, self.async_refresh_api_data, self._scan_interval
            )

        self._sensors.append(update_callback)

    @callback
    def async_remove_pellematic_sensor(self, update_callback) -> None:
        """Remove data update."""
        self._sensors.remove(update_callback)

        if not self._sensors:
            # stop the interval timer upon removal of last sensor.
            self._unsub_interval_method()
            self._unsub_interval_method = None
            
    def send_pellematic_data(self, val: Any, prefix: str, key: str) -> None:
        """Send data update to API.
        
        Args:
            val: Value to set
            prefix: Component prefix (e.g., 'hk1')
            key: Parameter key
        """
        # Remove '/all' or '/all?' from the end of the host URL
        base_url = self._host.replace('/all?', '/').replace('/all', '/')
        urlsent = f"{base_url}{prefix}_{key}={val}"
        _LOGGER.debug("Sending API update: %s", _without_password(urlsent, self._host))
        result = send_data(urlsent, self._charset)

    async def async_refresh_api_data(self, _now: Optional[int] = None) -> None:
        """Time to update."""
        if not self._sensors:
            return

        try:
            update_result = await self.fetch_pellematic_data()
        except Exception as e:
            _LOGGER.exception("Error reading pellematic data")
            update_result = False

        if update_result:
            self.async_notify_listeners()

    @callback
    def async_notify_listeners(self) -> None:
        """Tell every listener that the data (or derived state) changed."""
        for update_callback in list(self._sensors):
            update_callback()

    @property
    def name(self) -> str:
        """Return the name of this hub."""
        return self._name

    def note_request(self) -> None:
        """Another code path just asked the heater: the next fetch waits its turn."""
        self._last_fetch_time = time.monotonic()

    async def fetch_pellematic_data(self) -> bool:
        """Get data from API with rate limiting.
        
        The Ökofen API requires at least 2500ms between requests.
        Returns HTTP 401 with 'Wait at least 2500ms during requests' if called too frequently.
        """
        async with self._lock:
            await self._wait_for_request_slot()
            try:
                result = await self._hass.async_add_executor_job(
                    fetch_data, self._host, self._charset, self._api_suffix
                )
                self.data = result
                self.last_error = None
                return True
            except Exception as e:
                self.last_error = e
                _LOGGER.error("Failed to fetch Pellematic data: %s", _without_password(str(e), self._host))
                # Keep existing data if available
                return False
    
    async def _wait_for_request_slot(self) -> None:
        """Wait out the boiler's minimum interval; call with the lock held."""
        time_since_last_fetch = time.monotonic() - self._last_fetch_time
        if time_since_last_fetch < self._min_fetch_interval:
            wait_time = self._min_fetch_interval - time_since_last_fetch
            _LOGGER.debug(
                "Rate limiting: waiting %.2fs before next API call (last call was %.2fs ago)",
                wait_time, time_since_last_fetch
            )
            await asyncio.sleep(wait_time)
        # Mark the attempt time before the request so even failures are rate-limited.
        self._last_fetch_time = time.monotonic()

    async def fetch_daily_log(self) -> str:
        """The boiler's log of yesterday as text (see `daily_log.py`).

        One more request to the Touch, so it takes the same lock and the same
        waiting time as the regular poll. Raises on a network or HTTP error.
        """
        async with self._lock:
            await self._wait_for_request_slot()
            return await self._hass.async_add_executor_job(fetch_log, self._host, self._charset)

    async def fetch_daily_log_file(self, day: Any) -> str:
        """The log file of `day` from the Touch's web server (older firmware, see `fetch_log_file`).

        Same lock and waiting time as every other request to the Touch.
        Raises on any failure.
        """
        async with self._lock:
            await self._wait_for_request_slot()
            return await self._hass.async_add_executor_job(fetch_log_file, self._host, day)

    async def async_get_data(self, force_refresh: bool = False) -> Optional[Dict[str, Any]]:
        """Get current API data, fetch if not available or forced.
        
        Args:
            force_refresh: If True, always fetch new data even if cached data exists
            
        Returns:
            Current API data dictionary or None if fetch fails
        """
        if force_refresh or not self.data:
            success = await self.fetch_pellematic_data()
            if not success and not self.data:
                # No cached data and fetch failed
                _LOGGER.warning("No data available and fetch failed")
                return None
        return self.data
    
    def get_discovered_components(self) -> dict:
        """Get auto-discovered components from current API data."""
        return discover_components_from_api(self.data)


# Networking tunables for the Ökofen API (see issue #191).
FETCH_TIMEOUT_SECONDS = 10  # Read timeout; old/US firmware is slow to respond.
FETCH_MAX_ATTEMPTS = 2  # One retry on a dropped connection (IncompleteRead).
FETCH_RETRY_DELAY_SECONDS = 3.0  # Wait out the boiler's min request interval before retrying.


def fetch_data(url: str, charset: str = DEFAULT_CHARSET, api_suffix: str = DEFAULT_API_SUFFIX) -> Dict[str, Any]:
    """Get data from API.
    
    Args:
        url: API endpoint URL (without ? or ??)
        charset: Character encoding for response
        api_suffix: API suffix to use ("?" for modern firmware, "??" for old firmware)
        
    Returns:
        Parsed JSON data from API
    """
    # Strip any leading/trailing whitespace and existing suffix
    url = url.strip().rstrip('?')

    # Append the API suffix
    url += api_suffix

    req = urllib.request.Request(url)

    # Old/US firmware (e.g. 3.10) can be slow and occasionally drops the body
    # mid-transfer (IncompleteRead, 0 bytes). Use a generous read timeout and
    # retry a dropped connection once, waiting out the boiler's minimum request
    # interval so the retry doesn't hit a "Wait at least 2500ms" 401 (issue #191).
    str_response = None
    for attempt in range(FETCH_MAX_ATTEMPTS):
        response = None
        try:
            response = urllib.request.urlopen(req, timeout=FETCH_TIMEOUT_SECONDS)
            str_response = response.read().decode(charset, "ignore")
            break
        except http.client.IncompleteRead as e:
            _LOGGER.warning(
                "Incomplete read from Ökofen API (attempt %d/%d): %s",
                attempt + 1, FETCH_MAX_ATTEMPTS, e,
            )
            if attempt + 1 < FETCH_MAX_ATTEMPTS:
                time.sleep(FETCH_RETRY_DELAY_SECONDS)
                continue
            raise
        finally:
            if response is not None:
                response.close()

    if is_api_usage_page(str_response):
        raise ApiUsagePageError(
            "The heater returned its JSON interface help page instead of data - check the URL (must end with /all) and the JSON password"
        )

    # Hotfix for pellematic update 4.02 (invalid json)
    str_response = str_response.replace("L_statetext:", 'L_statetext":')
    
    # Fix for control characters (newlines, tabs) in string values from Ökofen API
    # The API sometimes returns error messages with actual newlines in JSON strings
    # which is invalid JSON. We need to escape them before parsing.
    # Find all string values and escape control characters within them
    def escape_control_chars(match):
        string_content = match.group(1)
        # Escape newlines, tabs, carriage returns
        string_content = string_content.replace('\n', '\\n')
        string_content = string_content.replace('\r', '\\r')
        string_content = string_content.replace('\t', '\\t')
        return f'"{string_content}"'
    
    # Match strings in JSON (handling escaped quotes)
    str_response = re.sub(r'"((?:[^"\\]|\\.)*)(?<!\\)"', escape_control_chars, str_response)
    
    result = json.loads(str_response, strict=False)
    return result


LOG_REQUEST = "log_yesterday"
LOG_TIMEOUT_SECONDS = 30  # a day is about 400 kB


def log_url(url: str) -> str:
    """URL of the daily log for the configured `/all` URL."""
    url = url.strip().rstrip("?").rstrip("/")
    if url.lower().endswith("/all"):
        url = url[: -len("/all")]
    return f"{url}/{LOG_REQUEST}"


def fetch_log(url: str, charset: str = DEFAULT_CHARSET) -> str:
    """Get yesterday's CSV log from the Touch as text."""
    response = urllib.request.urlopen(urllib.request.Request(log_url(url)), timeout=LOG_TIMEOUT_SECONDS)
    try:
        data = response.read(LOG_FILE_MAX_BYTES + 1)
    finally:
        response.close()
    if len(data) > LOG_FILE_MAX_BYTES:
        raise ValueError("answer too large for a daily log")
    return data.decode(charset, "ignore")


# Older firmware (seen: Touch V3.00b) answers `log_yesterday` with its help
# page, but its web server on port 80 hands out the same file without a
# password (discussion #218). A Touch V4.02b redirects that path to
# my.oekofen.info, so redirects are never followed: the request goes to the
# configured address of the Touch and nowhere else.
LOG_FILE_PATH = "/logfiles/pelletronic/touch_{day:%Y%m%d}.csv"
LOG_FILE_MAX_BYTES = 4_000_000  # a day is about 400 kB
LOG_FILE_TIMEOUT_SECONDS = 10  # holds the hub's lock: a port that drops packets must not stall the poll for long
LOG_FILE_CHARSET = "iso-8859-1"  # the file is Latin-1; decoding it never fails


def log_file_url(url: str, day: Any) -> Optional[str]:
    """URL of the log file of `day` on the Touch of the configured URL, `None` without a host."""
    try:
        parts = urllib.parse.urlsplit(url.strip())
        host = parts.hostname
    except (AttributeError, ValueError):
        return None
    if parts.scheme not in ("http", "https") or not host:
        return None
    if ":" in host:
        host = f"[{host}]"
    return f"http://{host}{LOG_FILE_PATH.format(day=day)}"


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Turn a redirect into an HTTP error instead of following it."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D102
        return None


def fetch_log_file(url: str, day: Any) -> str:
    """Get the log file of `day` from the Touch's web server as text.

    Raises on a missing host, a network or HTTP error, a redirect and a file
    larger than any day's log.
    """
    file_url = log_file_url(url, day)
    if file_url is None:
        raise ValueError("no host in the configured URL")
    opener = urllib.request.build_opener(_NoRedirect)
    try:
        response = opener.open(urllib.request.Request(file_url), timeout=LOG_FILE_TIMEOUT_SECONDS)
    except urllib.error.HTTPError as err:
        err.close()  # a redirect or 404 carries an open response
        raise
    try:
        data = response.read(LOG_FILE_MAX_BYTES + 1)
    finally:
        response.close()
    if len(data) > LOG_FILE_MAX_BYTES:
        raise ValueError("answer too large for a daily log")
    return data.decode(LOG_FILE_CHARSET)


def send_data(url: str, charset: str = DEFAULT_CHARSET) -> str:
    """Send data to API.
    
    Args:
        url: API endpoint URL
        charset: Character encoding for response
        
    Returns:
        Response text from API
        
    Raises:
        urllib.error.HTTPError: When API returns an error (e.g., 401 Unauthorized)
        Exception: For other network or communication errors
    """
    # Strip any leading/trailing whitespace
    url = url.strip()

    req = urllib.request.Request(url)
    response = None
    str_response = None
    try:
        response = urllib.request.urlopen(
            req, timeout=FETCH_TIMEOUT_SECONDS
        )
        str_response = response.read().decode(charset, "ignore")
    except urllib.error.HTTPError as err:
        _LOGGER.error(
            "HTTP Error %s when sending data to %s: %s",
            err.code,
            _heater_address(url),
            err.reason,
        )
        raise
    except Exception as err:
        _LOGGER.error("Error sending data to %s: %s", _heater_address(url), _without_password(str(err), url))
        raise
    finally:
        if response is not None:
            response.close()
    return str_response
