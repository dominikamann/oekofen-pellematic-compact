"""What the state number of a heating circuit, hot water, buffer or solar circuit says.

These components report `L_state` as a number and `L_statetext` as a text in
the language set on the Touch, e.g. 1056 and "Heizbetrieb aktiv|Außentemp über
Heizgrenze". The number is a bit mask: every set bit stands for one part of
the text, in ascending order of the bits. This module turns the bits into
flags that do not depend on the language, with a text in English, German and
French.

Source: the bit tables of Ökofen's "HomeAutomation Interface V2.08" (Modbus,
2016), which lists the heating circuit bits 0-24, hot water 0-20, buffer 0-13
and solar circuit 0-18 in English, checked against the `L_state` /
`L_statetext` pairs of the real responses in `tests/fixtures`. A bit is in a
table when the official list names it and no response contradicts it.

Limits:
  * Only some bits were seen set in a real response (marked "seen" below).
    The others rest on the official list alone.
  * The list is from 2016. Bits added since are not known and are skipped.
  * Solar bits 10 and 11 are left out: the list gives both the same name
    ("Priority Function: Scavening active"), so at least one of them means
    something the list does not tell.
  * Two official names are sloppy and the wording of the controller was
    followed instead: hot water bit 9 ("Source Temp below Pump Temp", the
    controller says "Quellentemp unterhalb Warmwassertemp") and buffer bit 7
    ("Source Temp below Release Temp", next to bit 6 "below Pump Release
    Temp"; the controller says "Quellentemp unterhalb Puffertemp").
  * The German and French texts are those of the controller where a response
    showed them, otherwise a translation of the official English name. No
    response in English has been seen, so the English texts follow the list
    and not the controller.
  * The boiler (`pe`) is not covered: its state is an index on most firmware
    (see `decode_state()` in `diagnosis.py`). Heat pump, circulation and
    Smart PV have no official table.

Index or bit mask: in every response seen the state of these four kinds is a
bit mask, with metadata (never with a `format`) and as a bare value on old
firmware alike. A state whose metadata carries a `format` would be an index
as on the boiler and gives no flags.

Plain Python, no Home Assistant imports.
"""

from __future__ import annotations

import re
from typing import Any, Optional

HEATING_CIRCUIT = "hk"
HOT_WATER = "ww"
BUFFER = "pu"
SOLAR = "sk"

CHECK_ALARM = "check_alarm"
SOURCE_OVERHEATING = "source_overheating"
MODE_OFF = "mode_off"
MODE_ON = "mode_on"
FROST_PROTECTION = "frost_protection"
PUMP_FLUSHING = "pump_flushing"
FROST_FLUSHING = "frost_flushing"
SOURCE_BELOW_PUMP_RELEASE = "source_below_pump_release"
EXTERNAL_DEMAND = "external_demand"
WAITING_FOR_EXTERNAL_DEMAND = "waiting_for_external_demand"
SOLAR_HEATING = "solar_heating"
GOOD_WEATHER_REDUCED = "good_weather_reduced"
BAD_WEATHER_NO_SOLAR_HEATING = "bad_weather_no_solar_heating"
RUN_ON = "run_on"
DEMAND_ON = "demand_on"
DEMAND_OFF = "demand_off"

# Heating circuit
DHW_PRIORITY = "dhw_priority"
SETBACK = "setback"
HEATING = "heating"
SCREED_PROGRAM = "screed_program"
VACATION = "vacation"
PARTY = "party"
ABOVE_HEATING_LIMIT = "above_heating_limit"
ROOM_TEMP_REACHED = "room_temp_reached"
ABOVE_SETBACK_HEATING_LIMIT = "above_setback_heating_limit"
PUMP_RUN_ON = "pump_run_on"
LEAD_TIME = "lead_time"
SOLAR_HEATING_OFF_ROOM_REACHED = "solar_heating_off_room_reached"
SOURCE_ABOVE_FLOW_MAX = "source_above_flow_max"
COMFORT_TEMP = "comfort_temp"

# Hot water
OUTSIDE_TIME_PROGRAM = "outside_time_program"
WITHIN_TIME_PROGRAM = "within_time_program"
LEGIONELLA_PROTECTION = "legionella_protection"
SOURCE_BELOW_DHW_TEMP = "source_below_dhw_temp"
DHW_BOOST = "dhw_boost"
PRIORITY_FUNCTION = "priority_function"
SMART_DHW = "smart_dhw"

# Buffer
SYSTEM_TEMP_MAX = "system_temp_max"
SOURCE_BELOW_BUFFER_TEMP = "source_below_buffer_temp"
STIRLING_POWER_DEMAND = "stirling_power_demand"
TIME_PROGRAM = "time_program"

# Solar circuit
CYLINDER_MAX = "cylinder_max"
LIMIT_MAX = "limit_max"
COLLECTOR_OVERHEATING = "collector_overheating"
COLLECTOR_DIFFERENCE_LOW = "collector_difference_low"
PRIORITY_RUN_TIME = "priority_run_time"
PRIORITY_REST_TIME = "priority_rest_time"
PARALLEL_OPERATION = "parallel_operation"
PUMP_FOR_DIVERTER_VALVE = "pump_for_diverter_valve"
FLUSHING = "flushing"
COLLECTOR_BELOW_MIN = "collector_below_min"
SOLAR_PRIORITY = "solar_priority"
GOOD_WEATHER_SOLAR_COOLING = "good_weather_solar_cooling"

# bit -> flag. "seen": set in at least one real response, text compared.
STATE_BITS: dict[str, dict[int, str]] = {
    HEATING_CIRCUIT: {
        0: CHECK_ALARM,
        1: DHW_PRIORITY,
        2: SOURCE_OVERHEATING,
        3: MODE_OFF,  # seen
        4: SETBACK,  # seen
        5: HEATING,  # seen
        6: SCREED_PROGRAM,
        7: VACATION,
        8: PARTY,
        9: FROST_PROTECTION,
        10: ABOVE_HEATING_LIMIT,  # seen
        11: ROOM_TEMP_REACHED,  # seen
        12: FROST_FLUSHING,
        13: SOURCE_BELOW_PUMP_RELEASE,
        14: EXTERNAL_DEMAND,
        15: WAITING_FOR_EXTERNAL_DEMAND,
        16: ABOVE_SETBACK_HEATING_LIMIT,  # seen
        17: SOLAR_HEATING,
        18: GOOD_WEATHER_REDUCED,
        19: BAD_WEATHER_NO_SOLAR_HEATING,
        20: PUMP_RUN_ON,
        21: LEAD_TIME,
        22: SOLAR_HEATING_OFF_ROOM_REACHED,
        23: SOURCE_ABOVE_FLOW_MAX,
        24: COMFORT_TEMP,  # seen
    },
    HOT_WATER: {
        0: CHECK_ALARM,
        1: SOURCE_OVERHEATING,
        2: MODE_OFF,  # seen
        3: OUTSIDE_TIME_PROGRAM,  # seen
        4: WITHIN_TIME_PROGRAM,  # seen
        5: LEGIONELLA_PROTECTION,
        6: FROST_PROTECTION,
        7: RUN_ON,
        8: SOURCE_BELOW_PUMP_RELEASE,
        9: SOURCE_BELOW_DHW_TEMP,  # seen
        10: DHW_BOOST,
        11: FROST_FLUSHING,
        12: PRIORITY_FUNCTION,
        13: DEMAND_OFF,  # seen
        14: DEMAND_ON,  # seen
        15: EXTERNAL_DEMAND,
        16: WAITING_FOR_EXTERNAL_DEMAND,
        17: SOLAR_HEATING,
        18: BAD_WEATHER_NO_SOLAR_HEATING,
        19: SMART_DHW,
        20: GOOD_WEATHER_REDUCED,
    },
    BUFFER: {
        0: CHECK_ALARM,
        1: SOURCE_OVERHEATING,
        2: FROST_PROTECTION,
        3: SYSTEM_TEMP_MAX,
        4: RUN_ON,  # seen
        5: FROST_FLUSHING,
        6: SOURCE_BELOW_PUMP_RELEASE,  # seen
        7: SOURCE_BELOW_BUFFER_TEMP,  # seen
        8: DEMAND_ON,  # seen
        9: DEMAND_OFF,  # seen
        10: EXTERNAL_DEMAND,
        11: WAITING_FOR_EXTERNAL_DEMAND,
        12: STIRLING_POWER_DEMAND,
        13: TIME_PROGRAM,
    },
    # Without bits 10 and 11, see above.
    SOLAR: {
        0: CHECK_ALARM,
        1: MODE_OFF,  # seen
        2: CYLINDER_MAX,
        3: LIMIT_MAX,
        4: COLLECTOR_OVERHEATING,
        5: COLLECTOR_DIFFERENCE_LOW,  # seen
        6: MODE_ON,
        7: FROST_PROTECTION,
        8: PRIORITY_RUN_TIME,  # seen
        9: PRIORITY_REST_TIME,
        12: PUMP_FLUSHING,
        13: PARALLEL_OPERATION,
        14: PUMP_FOR_DIVERTER_VALVE,
        15: FLUSHING,
        16: COLLECTOR_BELOW_MIN,
        17: SOLAR_PRIORITY,
        18: GOOD_WEATHER_SOLAR_COOLING,
    },
}

TEXTS: dict[str, dict[str, str]] = {
    "en": {
        CHECK_ALARM: "Check the alarm message",
        SOURCE_OVERHEATING: "Source overheating / collector protection active",
        MODE_OFF: "Operating mode off",
        MODE_ON: "Operating mode on",
        FROST_PROTECTION: "Frost protection active",
        PUMP_FLUSHING: "Pump flushing active",
        FROST_FLUSHING: "Pump flushing / frost flushing active",
        SOURCE_BELOW_PUMP_RELEASE: "Source temperature below pump release temperature",
        EXTERNAL_DEMAND: "External demand active",
        WAITING_FOR_EXTERNAL_DEMAND: "Waiting for external demand",
        SOLAR_HEATING: "Solar heating active",
        GOOD_WEATHER_REDUCED: "Good weather forecast, temperature reduced",
        BAD_WEATHER_NO_SOLAR_HEATING: "Bad weather forecast, solar heating inactive",
        RUN_ON: "Run-on active",
        DEMAND_ON: "Demand on",
        DEMAND_OFF: "Demand off",
        DHW_PRIORITY: "Hot water priority",
        SETBACK: "Setback mode active",
        HEATING: "Heating mode active",
        SCREED_PROGRAM: "Screed programme active",
        VACATION: "Holiday function active",
        PARTY: "Party function active",
        ABOVE_HEATING_LIMIT: "Outdoor temperature above heating limit",
        ROOM_TEMP_REACHED: "Room temperature reached",
        ABOVE_SETBACK_HEATING_LIMIT: "Outdoor temperature above heating limit for setback",
        PUMP_RUN_ON: "Pump run-on active",
        LEAD_TIME: "Lead time active",
        SOLAR_HEATING_OFF_ROOM_REACHED: "Solar heating blocked, room temperature reached",
        SOURCE_ABOVE_FLOW_MAX: "Source temperature above maximum flow temperature",
        COMFORT_TEMP: "Comfort temperature active",
        OUTSIDE_TIME_PROGRAM: "Time outside time programme",
        WITHIN_TIME_PROGRAM: "Time within time programme",
        LEGIONELLA_PROTECTION: "Legionella protection active",
        SOURCE_BELOW_DHW_TEMP: "Source temperature below hot water temperature",
        DHW_BOOST: "Hot water boost active",
        PRIORITY_FUNCTION: "Priority function active",
        SMART_DHW: "Intelligent hot water heating active",
        SYSTEM_TEMP_MAX: "Maximum system temperature reached",
        SOURCE_BELOW_BUFFER_TEMP: "Source temperature below buffer temperature",
        STIRLING_POWER_DEMAND: "Power demand of the Stirling engine active",
        TIME_PROGRAM: "Time programme active",
        CYLINDER_MAX: "Maximum cylinder temperature reached",
        LIMIT_MAX: "Maximum limit reached",
        COLLECTOR_OVERHEATING: "Collector overheating",
        COLLECTOR_DIFFERENCE_LOW: "Difference collector - cylinder too low",
        PRIORITY_RUN_TIME: "Priority switching: run time active",
        PRIORITY_REST_TIME: "Priority switching: rest time active",
        PARALLEL_OPERATION: "Parallel operation active",
        PUMP_FOR_DIVERTER_VALVE: "Pump active because of the diverter valve",
        FLUSHING: "Flushing active",
        COLLECTOR_BELOW_MIN: "Minimum collector temperature not reached",
        SOLAR_PRIORITY: "Solar circuit with priority active",
        GOOD_WEATHER_SOLAR_COOLING: "Good weather forecast, solar cooling active",
    },
    "de": {
        CHECK_ALARM: "Störmeldung beachten",
        SOURCE_OVERHEATING: "Quellenüberhitzung / Kollektorschutz aktiv",
        MODE_OFF: "Betriebsart Aus",
        MODE_ON: "Betriebsart Ein",
        FROST_PROTECTION: "Frostschutz aktiv",
        PUMP_FLUSHING: "Freilaufspülen aktiv",
        FROST_FLUSHING: "Freilaufspülen / Frostspülen aktiv",
        SOURCE_BELOW_PUMP_RELEASE: "Quellentemp unterhalb Pumpenfreigabetemp",
        EXTERNAL_DEMAND: "Externe Anforderung aktiv",
        WAITING_FOR_EXTERNAL_DEMAND: "Warten auf externe Anforderung",
        SOLAR_HEATING: "Solares Heizen aktiv",
        GOOD_WEATHER_REDUCED: "Schönwetterprognose, Temperatur abgesenkt",
        BAD_WEATHER_NO_SOLAR_HEATING: "Schlechtwetterprognose, solares Heizen inaktiv",
        RUN_ON: "Nachlauf aktiv",
        DEMAND_ON: "Anforderung Ein",
        DEMAND_OFF: "Anforderung Aus",
        DHW_PRIORITY: "Warmwasservorrang",
        SETBACK: "Absenkbetrieb aktiv",
        HEATING: "Heizbetrieb aktiv",
        SCREED_PROGRAM: "Estrichprogramm aktiv",
        VACATION: "Urlaubsfunktion aktiv",
        PARTY: "Partyfunktion aktiv",
        ABOVE_HEATING_LIMIT: "Außentemp über Heizgrenze",
        ROOM_TEMP_REACHED: "Raumtemperatur erreicht",
        ABOVE_SETBACK_HEATING_LIMIT: "Außentemp über Heizgrenze absenken",
        PUMP_RUN_ON: "Pumpennachlauf aktiv",
        LEAD_TIME: "Vorhaltezeit aktiv",
        SOLAR_HEATING_OFF_ROOM_REACHED: "Solares Heizen gesperrt, Raumtemperatur erreicht",
        SOURCE_ABOVE_FLOW_MAX: "Quellentemp über maximaler Vorlauftemp",
        COMFORT_TEMP: "Komforttemperatur aktiv",
        OUTSIDE_TIME_PROGRAM: "Zeit außerhalb Zeitprogramm",
        WITHIN_TIME_PROGRAM: "Zeit innerhalb Zeitprogramm",
        LEGIONELLA_PROTECTION: "Legionellenschutz aktiv",
        SOURCE_BELOW_DHW_TEMP: "Quellentemp unterhalb Warmwassertemp",
        DHW_BOOST: "Warmwasser-Boost aktiv",
        PRIORITY_FUNCTION: "Prioritätenschaltung aktiv",
        SMART_DHW: "Intelligente Warmwasserbereitung aktiv",
        SYSTEM_TEMP_MAX: "Maximale Systemtemperatur erreicht",
        SOURCE_BELOW_BUFFER_TEMP: "Quellentemp unterhalb Puffertemp",
        STIRLING_POWER_DEMAND: "Leistungsanforderung Stirling aktiv",
        TIME_PROGRAM: "Zeitprogramm aktiv",
        CYLINDER_MAX: "Maximale Speichertemperatur erreicht",
        LIMIT_MAX: "Maximalbegrenzung erreicht",
        COLLECTOR_OVERHEATING: "Kollektorüberhitzung",
        COLLECTOR_DIFFERENCE_LOW: "Differenz Kollektor-Speicher zu niedrig",
        PRIORITY_RUN_TIME: "Prioritätenschaltung: Laufzeit aktiv",
        PRIORITY_REST_TIME: "Prioritätenschaltung: Pausenzeit aktiv",
        PARALLEL_OPERATION: "Parallelbetrieb aktiv",
        PUMP_FOR_DIVERTER_VALVE: "Pumpe wegen Umschaltventil aktiv",
        FLUSHING: "Spülen aktiv",
        COLLECTOR_BELOW_MIN: "Minimale Kollektortemperatur nicht erreicht",
        SOLAR_PRIORITY: "Solarkreis mit Vorrang aktiv",
        GOOD_WEATHER_SOLAR_COOLING: "Schönwetterprognose, solare Kühlung aktiv",
    },
    "fr": {
        CHECK_ALARM: "Voir le message de défaut",
        SOURCE_OVERHEATING: "Surchauffe de la source / protection du capteur solaire active",
        MODE_OFF: "Mode arrêt",
        MODE_ON: "Mode marche",
        FROST_PROTECTION: "Protection antigel active",
        PUMP_FLUSHING: "Rinçage de dégommage actif",
        FROST_FLUSHING: "Rinçage de dégommage / rinçage antigel actif",
        SOURCE_BELOW_PUMP_RELEASE: "T source inférieure à la T de démarrage pompe",
        EXTERNAL_DEMAND: "Demande externe active",
        WAITING_FOR_EXTERNAL_DEMAND: "En attente de la demande externe",
        SOLAR_HEATING: "Chauffage solaire actif",
        GOOD_WEATHER_REDUCED: "Prévision de beau temps, température abaissée",
        BAD_WEATHER_NO_SOLAR_HEATING: "Prévision de mauvais temps, chauffage solaire inactif",
        RUN_ON: "Temporisation active",
        DEMAND_ON: "Demande marche on",
        DEMAND_OFF: "Demande marche off",
        DHW_PRIORITY: "Priorité eau chaude sanitaire",
        SETBACK: "Mode réduit actif",
        HEATING: "Mode confort actif",
        SCREED_PROGRAM: "Programme de séchage de chape actif",
        VACATION: "Fonction vacances active",
        PARTY: "Fonction party active",
        ABOVE_HEATING_LIMIT: "T extérieure au-dessus de la limite de chauffe",
        ROOM_TEMP_REACHED: "T ambiante atteinte",
        ABOVE_SETBACK_HEATING_LIMIT: "T extérieure au-dessus de la limite de chauffe en réduit",
        PUMP_RUN_ON: "Temporisation de la pompe active",
        LEAD_TIME: "Anticipation active",
        SOLAR_HEATING_OFF_ROOM_REACHED: "Chauffage solaire bloqué, T ambiante atteinte",
        SOURCE_ABOVE_FLOW_MAX: "T source supérieure à la T départ maximale",
        COMFORT_TEMP: "Température de confort active",
        OUTSIDE_TIME_PROGRAM: "t hors prog horaire",
        WITHIN_TIME_PROGRAM: "t dans prog horaire",
        LEGIONELLA_PROTECTION: "Protection anti-légionelles active",
        SOURCE_BELOW_DHW_TEMP: "T source inférieure à la T eau chaude",
        DHW_BOOST: "Boost eau chaude actif",
        PRIORITY_FUNCTION: "Bascule de priorité active",
        SMART_DHW: "Préparation intelligente de l'eau chaude active",
        SYSTEM_TEMP_MAX: "T maximale de l'installation atteinte",
        SOURCE_BELOW_BUFFER_TEMP: "T source inférieure à la T accu",
        STIRLING_POWER_DEMAND: "Demande de puissance Stirling active",
        TIME_PROGRAM: "Programme horaire actif",
        CYLINDER_MAX: "T maximale accu atteinte",
        LIMIT_MAX: "Limite maximale atteinte",
        COLLECTOR_OVERHEATING: "Surchauffe du capteur solaire",
        COLLECTOR_DIFFERENCE_LOW: "Dif PanSol Accu trop faible",
        PRIORITY_RUN_TIME: "bascule prio : t marche actif",
        PRIORITY_REST_TIME: "bascule prio : t pause actif",
        PARALLEL_OPERATION: "Fonctionnement en parallèle actif",
        PUMP_FOR_DIVERTER_VALVE: "Pompe active à cause de la vanne d'inversion",
        FLUSHING: "Rinçage actif",
        COLLECTOR_BELOW_MIN: "T minimale du capteur solaire non atteinte",
        SOLAR_PRIORITY: "Circuit solaire prioritaire actif",
        GOOD_WEATHER_SOLAR_COOLING: "Prévision de beau temps, refroidissement solaire actif",
    },
}

_COMPONENT_RE = re.compile(r"([a-z]+)\d*$")


def kind_of(component: Any) -> Optional[str]:
    """Kind of a component key ("hk1" -> "hk"), `None` if it has no bit table."""
    if not isinstance(component, str):
        return None
    match = _COMPONENT_RE.match(component.strip().lower())
    if not match or match.group(1) not in STATE_BITS:
        return None
    return match.group(1)


def _mask(raw_state: Any) -> Optional[int]:
    """The bit mask in an `L_state` entry, `None` where it is not one for certain.

    `raw_state` is what the response held: the metadata dict of modern
    firmware or the bare value of old firmware. Numbers arrive as int or as a
    string of digits ("16912").
    """
    if isinstance(raw_state, dict):
        if "format" in raw_state:
            return None  # an index, as on the boiler
        raw_state = raw_state.get("val")
    if isinstance(raw_state, bool):
        return None
    if isinstance(raw_state, str):
        raw_state = raw_state.strip()
        if not raw_state.isascii() or not raw_state.isdigit():
            return None
        return int(raw_state)
    if isinstance(raw_state, float):
        if raw_state != raw_state or raw_state in (float("inf"), float("-inf")):
            return None
        if not raw_state.is_integer():
            return None
        raw_state = int(raw_state)
    if not isinstance(raw_state, int) or raw_state < 0:
        return None
    return raw_state


def flags(kind: Any, raw_state: Any) -> list[str]:
    """Flags of the set bits, in ascending order of the bits.

    `kind` is "hk", "ww", "pu" or "sk"; a component key such as "hk2" works
    too. Bits without an entry in the table are skipped. Anything that is not
    a bit mask for certain gives an empty list.
    """
    table = STATE_BITS.get(kind_of(kind) or "")
    mask = _mask(raw_state)
    if not table or mask is None:
        return []
    found: list[str] = []
    for bit in sorted(table):
        if mask >> bit & 1 and table[bit] not in found:
            found.append(table[bit])
    return found


def unknown_bits(kind: Any, raw_state: Any) -> list[int]:
    """Set bits the table of this kind does not know."""
    table = STATE_BITS.get(kind_of(kind) or "")
    mask = _mask(raw_state)
    if not table or mask is None:
        return []
    return [bit for bit in range(mask.bit_length()) if mask >> bit & 1 and bit not in table]


def describe(kind: Any, raw_state: Any, language: Optional[str] = "en") -> list[str]:
    """Texts of the set bits in `language` ("de-AT" counts as "de"), English otherwise."""
    short = language.split("-")[0].split("_")[0].lower() if isinstance(language, str) else "en"
    texts = TEXTS.get(short, TEXTS["en"])
    return [texts[flag] for flag in flags(kind, raw_state)]
