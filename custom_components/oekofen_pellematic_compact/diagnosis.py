"""Diagnosis module: detects faults, coming problems and inefficient operation.

The boiler only raises a fault once it gives up. Before that it compensates —
a fouled heat exchanger shows up as a flue-gas fan spinning ever harder for the
same output (one installation: ~41 % → 97.5 % at full load over five weeks
before it stopped with "Störung"). Other problems never raise a fault at all:
a boiler that starts 20 times a day, an outside sensor in the morning sun, a
circuit that never reaches its flow temperature.

Every check runs on values the API already delivers and only where they exist.
The findings are combined into one status, published as entities and fired as
events. Reference values:

* Flue-gas fan at full load: learned per boiler; +15 % cleaning soon, +30 % due.
* Burner cycling: a well set up system starts 1-3 times a day and burns ~1 h or
  more per start; below 30 min per start counts as short cycling
  (heizungsforum.de, Paradigma).
* Maintenance: Ökofen asks for a cleaning after 1800 full-load hours, at least
  once a year (operating manual).
* Combustion: the boiler's own fault logic (Ökofen fault list PE781, 10/2026).
  Below 120 °C in the combustion chamber during full burn it starts a recovery of
  12 minutes (igniter on, more feed) and stops with fault 5037 after the third
  failure; a negative pressure not reached within 60 s after three attempts is
  fault 5042; a pressure value unchanged for 7 minutes is a defective sensor.
  What is counted here are the events before those faults. Margins from 20 days
  of one installation (12,000 minutes of full burn): chamber never below 231 °C,
  pressure never more than 2 minutes over 1 unit below its set point (set point
  73-80), reading never still for more than 4 minutes (ignition and softstart
  included). One response from another boiler sits 2.6 % below its set point with
  the fan at 89 %. The 5 % and 90 s of the pressure rule and the 15 minutes of
  the stuck sensor are chosen from that, not published. No real event of any of
  the three has been seen yet, so all are marked experimental.
* Boiler messages are explained by their number in `fault_codes.py`.
* The boiler's own log of a day is read once a day (`daily_log.py`, with its
  two findings and their sources).
* Flow below its set point: the temperature of the source tells where to look.
  One installation (boiler without buffer, mixed circuit, discussion #207): set
  point 50-56 °C, flow 42-46 °C all day, the boiler 5-10 K above the set point
  and the mixer wide open. The flow sensor sat on a multilayer (plastic) pipe and
  read 10-16 K too low; moved to a brass fitting the flow met its set point. With
  the source at or above the set point the heat is lost on the way (mixer, pump,
  air, sensor); with the source nearer to the flow than to the set point it falls
  short itself; in between both lose their part and no cause is named.
* Heat pump (experimental): 90 % of the Fraunhofer field test stayed below ~15
  compressor starts a day; runs shorter than ~6-10 min cost efficiency (BWP).
* Heat pump return too cold (experimental): the GreenFOX data sheet gives a
  minimum return temperature of 20 °C in heating, and the fault list has
  message 1023 "min. return temperature undershot". What is counted here are
  the days before that message: the return (`L_temp_return_is`) below 20 °C
  for 2 hours without a break while the compressor runs
  (`L_compressor_act` above 0), on 3 days within 7. The 20 °C are published;
  the 2 hours and the 3 days are chosen, so that a cold start after a power
  cut or a summer break does not alarm, nor a low-temperature system warming
  up for 40 minutes every morning. The limit is one of heating, and the API
  has no operating mode: heating is taken from the flow (`L_temp_flow_is`)
  being warmer than the return, as it is the other way round while cooling or
  defrosting. Readings with a cooling output (`L_temp_cooler`, a power in W
  despite its name) are left out as well, but no response shows what that key
  reports while cooling. A stretch counts once, for the day on which it
  reached the 2 hours, and again for every further 24 hours it lasts, so a
  return that is cold for days still reaches three. No real event has been
  seen yet. Fraunhofer ("WP-QS im
  Bestand") recommends showing compressor runs under 10 minutes separately;
  their number and share over 7 days are figures only, no finding. A run is
  what was seen from compressor on to off with readings no more than 15
  minutes apart.
* Solar circuit without function (experimental): on-site checks of 344 small
  systems in Switzerland found 16 % without any function, unnoticed for months
  because the main heater covers the demand (BFE/EnergieSchweiz, function
  control of solar thermal systems, 2017). The rule tested there is an alarm
  when flow and return of the solar circuit show no difference for 14 days; a
  simulation for three sites in the Swiss lowlands (Basel, Olten, Zürich) gave
  7 to 9 days as the longest standstill from the weather alone. That is a
  simulation for those sites, not a limit, and the rule here is not theirs:
  the API has flow and return only where a heat meter is fitted, so operation
  is the pump of the circuit (`sk.L_pump` above 0 %). The 14 days are
  published. Chosen: March to October only (in winter two weeks without sun
  on the collector are weather), only time that was watched counts (readings
  up to an hour apart), more than a day without readings starts the count
  anew, and a circuit switched off or without a collector reading is not
  judged. Time with the collector at 90 °C or more is not counted either: the
  report takes more than 90 °C as stagnation, and a full store keeps the pump
  off for good reason. The price is that a dead pump under a collector that
  boils every day is not found. The finding is only reported when every
  circuit that is judged has it: a second store on the same collector can go
  without heat for weeks while the first takes it all.
* Heating curve (experimental, figures only, no finding): the controller sets
  `flow set = room set + offset + slope * (room set - outdoor)`, so slope and
  offset can be read back from the set points alone. One installation over a
  heating season: slope 0.998 and offset 10.04 K against "Heizkurve 1.0" on the
  controller. Below a room set of 15 °C the set point leaves the curve (-6 to
  +17 K). A curve cut off at the flow limits fits a straight line with little
  scatter but different slopes in the lower and upper half of the weather
  (0.99 / 0.33 when cut at 50 °C), which is what the half-slope check catches.
  A curve cut off in the coldest weeks only shows as scatter (0.36 K when cut
  at 58 °C, slope already 5 % low) while an intact one stays below 0.2 K.
  With a room sensor the controller adds `influence * (room set - room)` to the
  set point (an installation set to 5 K per K reported the slope as not
  determinable without that term), so the deviation is fitted as a second
  variable wherever the room reading exists.
  A circuit without a mixer simply gets the source temperature: with the buffer
  8 K or more above the set point the flow sat 9.7 K above it on average and
  never below 3.4 K over any 48 such hours; a mixer holds it near the set point.

`*Health` classes and `MessageLog` are plain Python (no Home Assistant imports)
so they can be unit-tested; `DiagnosisMonitor` wires them to the hub, a `Store`
and the event bus.
"""

from __future__ import annotations

import logging
import math
import re
import time
import urllib.error
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from . import daily_log
from .const import DOMAIN, get_api_value, is_api_usage_page
from .daily_log import DailyLogHealth
from .fault_codes import explain

_LOGGER = logging.getLogger(__name__)

STORAGE_VERSION = 1
# Store.async_delay_save restarts its timer on every call, and the hub polls
# more often than any sensible delay - so the monitor saves on its own clock.
SAVE_INTERVAL_SECONDS = 300
EVENT_MESSAGE = f"{DOMAIN}_message"
EVENT_FINDING = f"{DOMAIN}_finding"
DAY = 86400.0

# Boiler state indices, as listed in the `format` of `pe.L_state` on firmware
# that ships one ("0:Dauerlauf|1:Start|2:Zuendung|...|11:Störung|..."). Newer
# firmware sends the same indices as a bit mask instead (16 = bit 4 =
# Leistungsbrand, 2048 = bit 11 = Störung) and drops the `format`.
STATE_START = 1
STATE_IGNITION = 2
STATE_SOFTSTART = 3
STATE_FULL_BURN = 4
STATE_SUCTION = 7
STATE_ASH = 8
STATE_PELLETS = 9
STATE_FAULT = 11
_MAX_STATE_INDEX = 101

MAX_SAMPLE_SECONDS = 300  # cap the weight of a sample after a polling gap

# Flue-gas fan index: samples only at (near) full load, so they are comparable.
FULL_LOAD_MODULATION = 95
RECENT_TAU_SECONDS = 8 * 3600  # EWMA time constant, counted in full-load time
BASELINE_LEARN_SECONDS = 5 * 3600  # full-load time before a baseline exists
BASELINE_TAU_SECONDS = 300 * 3600  # slow drift adaption once learned
BASELINE_ADAPT_BELOW = 105.0  # never learn a fouling boiler as the new normal
BASELINE_TAU_DOWN_SECONDS = 50 * 3600  # a cleaner boiler than learned is adopted faster
BASELINE_DOWN_BELOW = 95.0
# The recorder's hourly statistics give a baseline at once, even if the boiler
# is already fouling: a low quantile of a year of full-load hours stays at the
# clean level (one installation: 40.0-41.2 % at any date, also at 65 % fouled).
HISTORY_DAYS = 365
HISTORY_MIN_HOURS = 20
HISTORY_QUANTILE = 0.2
HISTORY_RECENT_HOURS = 3  # the latest full-load hours seed the current reading
HISTORY_RECENT_MAX_AGE = 7 * 86400
HISTORY_REPLACE_BELOW = 0.95  # a learned baseline only yields to a clearly lower one
INDEX_SOON = 115.0
INDEX_DUE = 130.0
INDEX_HYSTERESIS = 5.0

# Ignition
MAX_IGNITION_MINUTES = 60  # longer means a polling gap, not an ignition
IGNITION_AVG_ALPHA = 0.1
IGNITION_REFERENCE_COUNT = 20  # ignitions averaged into the reference
IGNITION_SLOW_FACTOR = 1.5
IGNITION_FAILURES_WARN = 3  # failed ignitions within the window
WINDOW_DAYS = 7

# Burner cycling (rolling WINDOW_DAYS average)
MIN_WINDOW_DAYS = 2  # before a cycling finding is raised
MIN_DISPLAY_DAYS = 0.5  # before the rate is shown at all
MIN_STARTS_FOR_RUNTIME = 3
STARTS_NOTICE = 10
STARTS_INEFFICIENT = 15
RUNTIME_NOTICE_MIN = 60
RUNTIME_INEFFICIENT_MIN = 30

# Maintenance (Ökofen: after 1800 full-load hours, at least yearly)
MAINTENANCE_HOURS = 1800
MAINTENANCE_DAYS = 365

# Combustion: what the boiler itself watches before it gives up (Ökofen fault list PE781)
FLAME_LOW_C = 120  # below in full burn the boiler starts a 12 min recovery, the third failure is fault 5037
FLAME_REARM_C = 150  # a dip is over once the chamber is this warm again
FLAME_DIPS_NOTICE = 2  # within WINDOW_DAYS
BURN_SETTLE_SECONDS = 600  # full burn has to last this long before a reading is judged
COMBUSTION_MAX_GAP_SECONDS = 900  # readings further apart are not taken as one burn
PRESSURE_DEFICIT_SHARE = 0.05  # negative pressure this far below its set point ...
PRESSURE_DEFICIT_SECONDS = 90  # ... for this long counts as one shortfall
PRESSURE_SHORTFALLS_NOTICE = 3  # within WINDOW_DAYS
PRESSURE_STUCK_SECONDS = 900  # Ökofen: 7 min unchanged means a defective sensor; twice that, to be sure
PRESSURE_STUCK_MIN_READINGS = 10
PRESSURE_VARIES_AFTER = 20  # changes seen before a still reading is taken as stuck

# Heating circuit: flow temperature clearly below its set point for hours
FLOW_DEFICIT_K = 5
FLOW_DEFICIT_SECONDS = 4 * 3600
FLOW_MIN_SET = 20
# What the source did over about the last FLOW_DEFICIT_SECONDS below tells the cause.
FLOW_CAUSE_BAND_K = 1  # source this far below the middle between flow and set point: it falls short
FLOW_CAUSE_MIN_SHARE = 0.5  # of the time below with a readable source
FLOW_SOURCE_RANGE = (0, 110)  # °C; at or beyond these, the reading is no water temperature

# Heating curve (experimental): read back from the set points, per circuit
CURVE_MIN_ROOM_SET = 15  # below, the set point follows frost protection, not the curve
CURVE_BIN_K = 2  # width of a class of (room set - outdoor)
CURVE_TAU_SECONDS = 14 * DAY  # counted in heating time, so summer does not erase it
CURVE_MIN_SECONDS = 24 * 3600
CURVE_MIN_BIN_SECONDS = 3600
CURVE_MIN_BINS = 4
CURVE_MIN_SPREAD_K = 6
CURVE_MAX_SCATTER_K = 0.3  # the set points are computed, not measured: a real curve fits almost exactly
CURVE_MAX_HALF_SLOPE_DIFF = 0.15  # lower vs. upper half: a curve cut off at a flow limit
CURVE_MIN_SLOPE = 0.1
# Single readings around the fit. Controllers follow their curve to a few hundredths of a K
# (0.00 and 0.03 K on two installations minute by minute, up to 0.09 K in hourly means);
# two curves blended after a change from 1.5 to 1.2 scatter by 0.34 to 0.45 K.
CURVE_MAX_SAMPLE_SCATTER_K = 0.25
# Room influence: K of flow set per K the room is below its set point
ROOM_SENSOR_MIN = 1.0  # the controller reports 0 °C when no room sensor is connected
ROOM_MIN_DEVIATION_K = 0.05  # below: the room sits still, there is nothing to separate
ROOM_MAX_INFLUENCE_ERROR = 0.5  # standard error up to which the fitted influence is trusted
# A curve changed on the controller: the readings leave the fit for good, so start over
# instead of showing a blend of old and new for weeks. How far "leaving" is depends on
# how closely the readings followed the curve: three times their scatter, at least
# CURVE_DRIFT_MIN_K (and at most 0.75 K, as more scatter gives no curve at all). A change
# from 1.5 to 1.2 that moves the set points by 0.6 to 1.5 K is plain to see that way. A reading twice that far off is not learned from (boost,
# manual override); to the drift each reading counts at most three times that far, so
# an evening of boost does not look like a new curve.
CURVE_DRIFT_TAU_SECONDS = 24 * 3600
CURVE_DRIFT_MIN_K = 0.3
CURVE_DRIFT_SCATTERS = 3
# The base point as set on the controller is the flow set point at 15 °C outdoors for a
# room set point of 20 °C (35 °C with curve 1.0, 25 °C with curves 1.2 and 1.5).
BASE_POINT_ROOM_SET = 20.0
BASE_POINT_OUTDOOR = 15.0
CURVE_HISTORY_DAYS = 90
# The controller never asks for less than its minimum flow temperature. The limit is
# not in the API: it is the lowest flow set point seen (within the band), once that
# same value has come with weather this far apart. Such readings are not the curve.
CURVE_LIMIT_BAND_K = 0.05
CURVE_LIMIT_MIN_SPAN_K = 0.5
# Mixed or not: what the flow does while the source is clearly hotter than asked for
SOURCE_HOT_K = 8
MIXED_MAX_SURPLUS_K = 2
UNMIXED_MIN_SURPLUS_K = 5

# Outside sensor in the sun
AMBIENT_MAX_PLAUSIBLE = 45
AMBIENT_MAX_RISE_PER_HOUR = 6
AMBIENT_SUN_DAYS = 3  # days with implausible readings within AMBIENT_WINDOW_DAYS
AMBIENT_WINDOW_DAYS = 30
AMBIENT_RANGE_HOURS = 49  # hours whose readings count: the 48 h of the dashboard's chart reach into a 49th

# Heat pump (experimental)
WP_STARTS_NOTICE = 15
WP_STARTS_INEFFICIENT = 30
WP_RUNTIME_NOTICE_MIN = 10
WP_RUNTIME_INEFFICIENT_MIN = 6
MAX_CYCLE_SECONDS = 24 * 3600
WP_MAX_GAP_SECONDS = COMBUSTION_MAX_GAP_SECONDS  # readings further apart are not taken as one run
WP_SHORT_RUN_SECONDS = 600  # Fraunhofer WP-QS: show runs under 10 minutes separately
WP_RETURN_MIN_C = 20  # GreenFOX data sheet: minimum return temperature in heating
WP_RETURN_COLD_SECONDS = 7200  # below it for this long without a break, compressor running
WP_RETURN_COLD_DAYS = 3  # days on which that happened, within WINDOW_DAYS
WP_COOLING_MIN_W = 100  # cooling output from which a reading is not one of heating

# Solar circuit (experimental): BFE function control, alarm after 14 days without operation
SOLAR_IDLE_DAYS = 14
SOLAR_SEASON_MONTHS = range(3, 11)  # March to October
SOLAR_MAX_SAMPLE_SECONDS = 3600  # readings up to this far apart count as watched time
SOLAR_RESTART_GAP_SECONDS = DAY  # unwatched for longer: the pump may well have run, start over
SOLAR_STAGNATION_C = 90  # collector this hot with the pump off: the store is full, not a fault
SOLAR_STAGNATION_HOLD_SECONDS = DAY  # after that, idle time is not counted for this long (the night that follows)

HISTORY_SIZE = 50
SEEN_KEYS_SIZE = 200

# Diagnosis status, ordered from harmless to severe. Findings carry one of
# these; the overall status is the most severe one. From PROBLEM_FROM on the
# problem binary sensor turns on.
STATUS_OK = "ok"
STATUS_LEARNING = "learning"
STATUS_NOTICE = "notice"
STATUS_INEFFICIENT = "inefficient"
STATUS_CLEANING_SOON = "cleaning_soon"
STATUS_MAINTENANCE_DUE = "maintenance_due"
STATUS_CLEANING_DUE = "cleaning_due"
STATUS_WARNING = "warning"
STATUS_FAULT = "fault"
STATUS_OPTIONS = [
    STATUS_OK,
    STATUS_LEARNING,
    STATUS_NOTICE,
    STATUS_INEFFICIENT,
    STATUS_CLEANING_SOON,
    STATUS_MAINTENANCE_DUE,
    STATUS_CLEANING_DUE,
    STATUS_WARNING,
    STATUS_FAULT,
]
PROBLEM_FROM = STATUS_CLEANING_SOON

# Finding codes
FAULT = "fault"
BOILER_MESSAGE = "boiler_message"
CLEANING_SOON = "cleaning_soon"
CLEANING_DUE = "cleaning_due"
MAINTENANCE_DUE = "maintenance_due"
IGNITION_FAILURES = "ignition_failures"
IGNITION_SLOW = "ignition_slow"
SHORT_CYCLING = "short_cycling"
FLAME_UNSTABLE = "flame_unstable"
NEGATIVE_PRESSURE_LOW = "negative_pressure_low"
PRESSURE_SENSOR_STUCK = "pressure_sensor_stuck"
FLOW_TEMPERATURE_LOW = "flow_temperature_low"
# Where a flow below its set point comes from, as `cause` of that finding.
FLOW_CAUSE_ON_THE_WAY = "heat_not_arriving"
FLOW_CAUSE_SOURCE = "source_too_cold"
OUTSIDE_SENSOR_SUN = "outside_sensor_sun"
HEAT_PUMP_SHORT_CYCLING = "heat_pump_short_cycling"
HEAT_PUMP_RETURN_COLD = "heat_pump_return_cold"
SOLAR_IDLE = "solar_idle"
NO_MESSAGES = "no_messages"  # text of the last-message sensor before the first one

CURVE_LEARNING = "learning"
CURVE_DETERMINED = "determined"
CURVE_UNDETERMINABLE = "undeterminable"
# Why a curve is undeterminable (attribute `undeterminable_reasons`):
CURVE_WHY_SCATTER = "scatter"  # the readings scatter more around the curve than a controller does
CURVE_WHY_BENT = "bent"  # mild and cold half differ in slope: cut off at a flow limit, or no straight curve
CURVE_WHY_FLAT = "flat"  # the set point hardly follows the weather
CURVE_WHY_ROOM = "room_influence"  # the room sensor's part cannot be told from the weather's
CURVE_WHY_MIN_FLOW = "min_flow"  # mostly at the minimum flow temperature
CIRCUIT_MIXED = "mixed"
CIRCUIT_UNMIXED = "unmixed"
CIRCUIT_UNKNOWN = "unknown"
# "unknown" is not offered as a sensor state: Home Assistant already has one of that name.
CIRCUIT_TYPES = [CIRCUIT_MIXED, CIRCUIT_UNMIXED]

MESSAGES = {
    "en": {
        FAULT: "Boiler in fault state: {value}",
        BOILER_MESSAGE: "Boiler message: {value}",
        CLEANING_SOON: "Flue-gas fan at {value} % of normal - plan a cleaning",
        CLEANING_DUE: "Flue-gas fan at {value} % of normal - clean the boiler soon to avoid a breakdown",
        MAINTENANCE_DUE: "Maintenance due ({value}) - press 'Maintenance done' afterwards",
        IGNITION_FAILURES: "{value} failed ignitions in 7 days - check igniter, pellet feed and ash",
        IGNITION_SLOW: "Ignition takes {value} min, much longer than usual - check igniter and burner plate",
        SHORT_CYCLING: "Short cycling ({value}) - check buffer hysteresis, minimum runtime and heating curve",
        FLAME_UNSTABLE: "The flame nearly went out {value} times in 7 days (combustion chamber below 120 °C while burning) - check that pellets reach the burner: store, hopper on the boiler, burner plate (experimental)",
        NEGATIVE_PRESSURE_LOW: "The boiler fell short of its negative pressure {value} times in 7 days - boiler door closed? cleaning due? enough fresh air? (experimental)",
        PRESSURE_SENSOR_STUCK: "The negative pressure reading stood still for more than {value} min while the fan ran and has not moved since - Ökofen takes that as a defective pressure sensor (experimental)",
        FLOW_TEMPERATURE_LOW: "Flow temperature {value} K below set point for hours - check mixer, pump, boiler and the flow sensor",
        OUTSIDE_SENSOR_SUN: "Outside sensor implausible on {value} days (sun?) - shade it or move it to the north side",
        HEAT_PUMP_SHORT_CYCLING: "Compressor cycling ({value}) - check flow rate, buffer and heating curve (experimental)",
        NO_MESSAGES: "No messages",
        SOLAR_IDLE: "Solar circuit without operation for {value} days (pump not seen running) - check pump, system pressure, air in the circuit, sensors and the controller settings (experimental)",
        HEAT_PUMP_RETURN_COLD: "Heat pump return below 20 °C for 2 hours or more while the compressor ran, on {value} of the last 7 days - Ökofen gives 20 °C as the minimum return temperature: check flow rate, buffer and setback (experimental)",
    },
    "de": {
        FAULT: "Kessel in Störung: {value}",
        BOILER_MESSAGE: "Kesselmeldung: {value}",
        CLEANING_SOON: "Saugzug bei {value} % des Normalwerts - Reinigung einplanen",
        CLEANING_DUE: "Saugzug bei {value} % des Normalwerts - Kessel bald reinigen, sonst droht ein Ausfall",
        MAINTENANCE_DUE: "Wartung fällig ({value}) - danach 'Wartung erledigt' drücken",
        IGNITION_FAILURES: "{value} Fehlzündungen in 7 Tagen - Zünder, Pelletzufuhr und Asche prüfen",
        IGNITION_SLOW: "Zündung dauert {value} min, deutlich länger als üblich - Zünder und Brennerteller prüfen",
        SHORT_CYCLING: "Kessel taktet ({value}) - Puffer-Hysterese, Mindestlaufzeit und Heizkurve prüfen",
        FLAME_UNSTABLE: "Die Flamme ist in 7 Tagen {value}-mal fast ausgegangen (Feuerraum im Betrieb unter 120 °C) - prüfen, ob Pellets am Brenner ankommen: Lager, Zwischenbehälter, Brennerteller (experimentell)",
        NEGATIVE_PRESSURE_LOW: "Der Kessel hat seinen Unterdruck in 7 Tagen {value}-mal nicht gehalten - Kesseltür zu? Reinigung fällig? Genug Frischluft? (experimentell)",
        PRESSURE_SENSOR_STUCK: "Der Unterdruck-Messwert stand bei laufendem Gebläse über {value} min still und hat sich seither nicht bewegt - Ökofen wertet das als defekte Unterdruckmessdose (experimentell)",
        FLOW_TEMPERATURE_LOW: "Vorlauf seit Stunden {value} K unter Soll - Mischer, Pumpe, Kessel und Vorlauffühler prüfen",
        OUTSIDE_SENSOR_SUN: "Außenfühler an {value} Tagen unplausibel (Sonne?) - beschatten oder an die Nordseite versetzen",
        HEAT_PUMP_SHORT_CYCLING: "Verdichter taktet ({value}) - Durchfluss, Puffer und Heizkurve prüfen (experimentell)",
        NO_MESSAGES: "Keine Meldungen",
        SOLAR_IDLE: "Solarkreis seit {value} Tagen ohne Betrieb (Pumpe lief in dieser Zeit nie) - Pumpe, Anlagendruck, Luft im Kreis, Fühler und Einstellungen am Regler prüfen (experimentell)",
        HEAT_PUMP_RETURN_COLD: "Rücklauf der Wärmepumpe an {value} der letzten 7 Tage bei laufendem Verdichter 2 Stunden oder länger unter 20 °C - Ökofen nennt 20 °C als Mindest-Rücklauftemperatur: Durchfluss, Puffer und Absenkung prüfen (experimentell)",
    },
    "fr": {
        FAULT: "Chaudière en défaut : {value}",
        BOILER_MESSAGE: "Message de la chaudière : {value}",
        CLEANING_SOON: "Extracteur de fumées à {value} % de la normale - prévoir un nettoyage",
        CLEANING_DUE: "Extracteur de fumées à {value} % de la normale - nettoyer bientôt pour éviter une panne",
        MAINTENANCE_DUE: "Entretien nécessaire ({value}) - appuyer ensuite sur 'Entretien effectué'",
        IGNITION_FAILURES: "{value} allumages ratés en 7 jours - vérifier l'allumeur, l'alimentation et les cendres",
        IGNITION_SLOW: "L'allumage dure {value} min, bien plus que d'habitude - vérifier l'allumeur et le brûleur",
        SHORT_CYCLING: "Cycles courts ({value}) - vérifier l'hystérésis du ballon, la durée minimale et la courbe de chauffe",
        FLAME_UNSTABLE: "La flamme a failli s'éteindre {value} fois en 7 jours (foyer sous 120 °C en fonctionnement) - vérifier que les granulés arrivent au brûleur : silo, trémie de la chaudière, assiette de combustion (expérimental)",
        NEGATIVE_PRESSURE_LOW: "La chaudière n'a pas tenu sa dépression {value} fois en 7 jours - porte fermée ? nettoyage à faire ? assez d'air frais ? (expérimental)",
        PRESSURE_SENSOR_STUCK: "La mesure de dépression est restée figée plus de {value} min alors que l'extracteur tournait et n'a pas bougé depuis - pour Ökofen, c'est un capteur de dépression défectueux (expérimental)",
        FLOW_TEMPERATURE_LOW: "Départ {value} K sous la consigne depuis des heures - vérifier vanne, circulateur, chaudière et sonde de départ",
        OUTSIDE_SENSOR_SUN: "Sonde extérieure incohérente {value} jours (soleil ?) - l'ombrager ou la déplacer au nord",
        HEAT_PUMP_SHORT_CYCLING: "Cycles courts du compresseur ({value}) - vérifier débit, ballon et courbe (expérimental)",
        NO_MESSAGES: "Aucun message",
        SOLAR_IDLE: "Circuit solaire sans fonctionnement depuis {value} jours (le circulateur n'a jamais tourné) - vérifier le circulateur, la pression, la présence d'air, les sondes et les réglages de la régulation (expérimental)",
        HEAT_PUMP_RETURN_COLD: "Retour de la pompe à chaleur sous 20 °C pendant 2 heures ou plus, compresseur en marche, {value} des 7 derniers jours - Ökofen indique 20 °C comme température de retour minimale : vérifier le débit, le ballon tampon et l'abaissement (expérimental)",
    },
}

# The same finding where the temperature of the source tells where to look, by `cause`.
FLOW_CAUSE_MESSAGES = {
    "en": {
        FLOW_CAUSE_ON_THE_WAY: "Flow temperature {value} K below set point for hours although {origin} has {source} °C - check mixer, pump (air?) and whether the flow sensor reads too low",
        FLOW_CAUSE_SOURCE: "Flow temperature {value} K below set point for hours, {origin} only has {source} °C - check there, or the heating curve asks for too much",
    },
    "de": {
        FLOW_CAUSE_ON_THE_WAY: "Vorlauf seit Stunden {value} K unter Soll, obwohl {origin} {source} °C hat - Mischer und Pumpe (Luft?) prüfen und ob der Vorlauffühler zu niedrig misst",
        FLOW_CAUSE_SOURCE: "Vorlauf seit Stunden {value} K unter Soll, {origin} hat nur {source} °C - dort nachsehen, oder die Heizkurve verlangt zu viel",
    },
    "fr": {
        FLOW_CAUSE_ON_THE_WAY: "Départ {value} K sous la consigne depuis des heures alors que {origin} est à {source} °C - vérifier vanne, circulateur (air ?) et si la sonde de départ mesure trop bas",
        FLOW_CAUSE_SOURCE: "Départ {value} K sous la consigne depuis des heures, {origin} n'atteint que {source} °C - vérifier de ce côté, ou la courbe de chauffe demande trop",
    },
}
# The source in those texts, by the prefix of its component.
SOURCE_NAMES = {
    "en": {"pe": "the boiler", "pu": "the buffer", "wp": "the heat pump"},
    "de": {"pe": "der Kessel", "pu": "der Puffer", "wp": "die Wärmepumpe"},
    "fr": {"pe": "la chaudière", "pu": "le ballon tampon", "wp": "la pompe à chaleur"},
}

# Titles of the persistent notifications, one short label per finding code.
NOTIFICATION_TITLES = {
    "en": {
        FAULT: "Fault",
        BOILER_MESSAGE: "Boiler message",
        CLEANING_SOON: "Cleaning due soon",
        CLEANING_DUE: "Cleaning due",
        MAINTENANCE_DUE: "Maintenance due",
        IGNITION_FAILURES: "Ignition problems",
        IGNITION_SLOW: "Slow ignition",
        SHORT_CYCLING: "Short cycling",
        FLAME_UNSTABLE: "Flame nearly lost",
        NEGATIVE_PRESSURE_LOW: "Negative pressure not held",
        PRESSURE_SENSOR_STUCK: "Pressure sensor stuck",
        FLOW_TEMPERATURE_LOW: "Flow temperature too low",
        OUTSIDE_SENSOR_SUN: "Outside sensor in the sun",
        HEAT_PUMP_SHORT_CYCLING: "Heat pump short cycling",
        SOLAR_IDLE: "Solar circuit not running",
        HEAT_PUMP_RETURN_COLD: "Heat pump return too cold",
    },
    "de": {
        FAULT: "Störung",
        BOILER_MESSAGE: "Kesselmeldung",
        CLEANING_SOON: "Reinigung bald fällig",
        CLEANING_DUE: "Reinigung fällig",
        MAINTENANCE_DUE: "Wartung fällig",
        IGNITION_FAILURES: "Zündprobleme",
        IGNITION_SLOW: "Langsame Zündung",
        SHORT_CYCLING: "Kessel taktet",
        FLAME_UNSTABLE: "Flamme fast erloschen",
        NEGATIVE_PRESSURE_LOW: "Unterdruck nicht gehalten",
        PRESSURE_SENSOR_STUCK: "Unterdruckmessung steht",
        FLOW_TEMPERATURE_LOW: "Vorlauf zu niedrig",
        OUTSIDE_SENSOR_SUN: "Außenfühler in der Sonne",
        HEAT_PUMP_SHORT_CYCLING: "Wärmepumpe taktet",
        SOLAR_IDLE: "Solaranlage ohne Betrieb",
        HEAT_PUMP_RETURN_COLD: "Rücklauf der Wärmepumpe zu kalt",
    },
    "fr": {
        FAULT: "Défaut",
        BOILER_MESSAGE: "Message de la chaudière",
        CLEANING_SOON: "Nettoyage bientôt nécessaire",
        CLEANING_DUE: "Nettoyage nécessaire",
        MAINTENANCE_DUE: "Entretien nécessaire",
        IGNITION_FAILURES: "Problèmes d'allumage",
        IGNITION_SLOW: "Allumage lent",
        SHORT_CYCLING: "Cycles courts",
        FLAME_UNSTABLE: "Flamme presque éteinte",
        NEGATIVE_PRESSURE_LOW: "Dépression non tenue",
        PRESSURE_SENSOR_STUCK: "Mesure de dépression figée",
        FLOW_TEMPERATURE_LOW: "Température de départ trop basse",
        OUTSIDE_SENSOR_SUN: "Sonde extérieure au soleil",
        HEAT_PUMP_SHORT_CYCLING: "Cycles courts de la pompe à chaleur",
        SOLAR_IDLE: "Circuit solaire à l'arrêt",
        HEAT_PUMP_RETURN_COLD: "Retour de la pompe à chaleur trop froid",
    },
}

# The findings of the daily log bring their texts along.
for _language in MESSAGES:
    MESSAGES[_language].update(daily_log.MESSAGES[_language])
    NOTIFICATION_TITLES[_language].update(daily_log.NOTIFICATION_TITLES[_language])

LOG_FETCH_AFTER_MINUTES = 10  # past midnight, so the boiler has closed the day
LOG_MAX_ATTEMPTS = 3  # a day
LOG_RETRY_SECONDS = 900
LOG_OLD_DAY_RETRY_SECONDS = 2 * 3600  # the boiler handed out an older day: its clock is behind
LOG_RELOAD_DELAY_SECONDS = 10  # after the first log; lets the Touch's waiting time pass

_MESSAGE_RE = re.compile(
    r"^\s*(?P<time>\d{2}-\d{2}-\d{4} \d{2}:\d{2}:\d{2})\s*\|(?P<text>.*?)(?:\[(?P<code>\d+)\])?\s*$",
    re.DOTALL,
)


def _number(raw: Any) -> Optional[float]:
    """Scaled numeric value of an API field (applies `factor`), or None."""
    value = get_api_value(raw)
    try:
        value = float(value)
    except (TypeError, ValueError):
        return None
    if value <= -32766 or 32765 <= value <= 32767 and isinstance(raw, dict) and "max" in raw:
        return None  # int16 "not available" markers
    factor = raw.get("factor") if isinstance(raw, dict) else None
    try:
        return value * float(factor) if factor is not None else value
    except (TypeError, ValueError):
        return value


def _is_number(value: Any) -> bool:
    """A finite int or float from a stored state (bool is no number here)."""
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _has_metadata(raw: Any) -> bool:
    """Modern firmware: the value comes with its `factor`, so it can be scaled."""
    return isinstance(raw, dict) and "val" in raw


def _is_on(raw: Any) -> Optional[bool]:
    """A switch state of the API: 0/1 or "true"/"false", bare or as `val`. None if absent."""
    value = raw.get("val") if isinstance(raw, dict) else raw
    if value is None:
        return None
    if isinstance(value, str):
        text = value.strip().lower()
        if text in ("true", "on"):
            return True
        if text in ("false", "off", ""):
            return False
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number <= -32766 or number >= 32765:
        return None  # int16 "not available" markers
    return number != 0


def decode_state(raw: Any) -> set[int]:
    """Return the set of state indices encoded in `pe.L_state`.

    A metadata dict with a `format` carries a plain index; one without carries
    a bit mask. Bare values (old firmware, no metadata) are indices. Anything
    beyond the highest documented index can only be a bit mask.
    """
    value = get_api_value(raw)
    try:
        value = int(float(value))
    except (TypeError, ValueError):
        return set()
    if value < 0:
        return set()
    bitmask = isinstance(raw, dict) and "format" not in raw
    if bitmask or value > _MAX_STATE_INDEX:
        return {bit for bit in range(value.bit_length()) if value >> bit & 1}
    return {value}


def parse_message(raw: Any) -> Optional[dict]:
    """Parse one `error.error_N` entry: "29-01-2026 18:21:32|PE 1 Pellets Warnung [5054]"."""
    if not isinstance(raw, str) or not raw.strip():
        return None
    match = _MESSAGE_RE.match(raw)
    if not match:
        return {"time": None, "text": " ".join(raw.split()), "code": None}
    try:
        when = datetime.strptime(match["time"], "%d-%m-%Y %H:%M:%S").isoformat()
    except ValueError:
        when = None
    return {
        "time": when,
        "text": " ".join(match["text"].split()),
        "code": int(match["code"]) if match["code"] else None,
    }


def baseline_from_history(
    fan_rows: list[tuple[float, float]], modulation_rows: list[tuple[float, float]], now: float
) -> Optional[tuple[float, Optional[float], int]]:
    """(baseline, recent, hours) from hourly means (start, mean) of fan and modulation.

    Only hours with a mean modulation at full load count. None with too few of them.
    """
    modulation = dict(modulation_rows)
    hours = sorted(
        (start, fan)
        for start, fan in fan_rows
        if fan and fan > 0 and (modulation.get(start) or 0) >= FULL_LOAD_MODULATION
    )
    if len(hours) < HISTORY_MIN_HOURS:
        return None
    values = sorted(fan for _, fan in hours)
    position = HISTORY_QUANTILE * (len(values) - 1)
    low, high = values[math.floor(position)], values[math.ceil(position)]
    baseline = low + (high - low) * (position - math.floor(position))
    latest = hours[-HISTORY_RECENT_HOURS:]
    recent = (
        sum(fan for _, fan in latest) / len(latest)
        if now - latest[-1][0] <= HISTORY_RECENT_MAX_AGE
        else None
    )
    return baseline, recent, len(hours)


def _finding(code: str, status: str, value: Any = None, **extra) -> dict:
    return {"code": code, "status": status, "value": value, **extra}


class CounterRate:
    """Per-day rate of monotonic counters over a rolling window.

    Keeps the first reading of each day for WINDOW_DAYS + 1 days and compares
    the current reading against the oldest one inside the window.
    """

    def __init__(self, stored: Optional[list] = None) -> None:
        self.snapshots: list[list[float]] = stored or []  # [t, counter1, counter2, ...]

    def update(self, now: float, *values: Optional[float]) -> None:
        if any(v is None for v in values):
            return
        # A counter that went backwards (board swap, reset) restarts the window.
        if self.snapshots and any(v < old for v, old in zip(values, self.snapshots[-1][1:])):
            self.snapshots = []
        if not self.snapshots or int(now // DAY) != int(self.snapshots[-1][0] // DAY):
            self.snapshots.append([now, *values])
        self.snapshots = [s for s in self.snapshots if now - s[0] <= (WINDOW_DAYS + 1) * DAY]
        self._current = [now, *values]

    @property
    def current(self) -> Optional[list[float]]:
        return getattr(self, "_current", None)

    def deltas(
        self, now: float, min_days: float = MIN_WINDOW_DAYS
    ) -> Optional[tuple[float, list[float]]]:
        """(days, [delta per counter]) over the window, or None while too short."""
        current = getattr(self, "_current", None)
        if current is None:
            return None
        inside = [s for s in self.snapshots if now - s[0] <= WINDOW_DAYS * DAY]
        if not inside:
            return None
        oldest = inside[0]
        days = (current[0] - oldest[0]) / DAY
        if days < min_days:
            return None
        return days, [c - o for c, o in zip(current[1:], oldest[1:])]


def _rate(window) -> Optional[float]:
    return round(window[1][0] / window[0], 1) if window else None


def _minutes_per_start(window) -> Optional[float]:
    if not window or window[1][0] < MIN_STARTS_FOR_RUNTIME:
        return None
    return round(60.0 * window[1][1] / window[1][0])


class HeaterHealth:
    """Health of one Pellematic (`pe1`, `pe2`, ...)."""

    def __init__(self, stored: Optional[dict] = None) -> None:
        stored = stored or {}
        # Flue-gas fan
        self.baseline: Optional[float] = stored.get("baseline")
        self.learn_seconds: float = stored.get("learn_seconds", 0.0)
        self.learn_sum: float = stored.get("learn_sum", 0.0)
        self.recent: Optional[float] = stored.get("recent")
        self.flue_level: int = stored.get("flue_level", 0)
        self.baseline_source: Optional[str] = stored.get(
            "baseline_source", "learned" if self.baseline else None
        )
        self.history_checked: bool = stored.get("history_checked", False)
        # Ignition
        self.ignition_last: Optional[float] = stored.get("ignition_last")
        self.ignition_avg: Optional[float] = stored.get("ignition_avg")
        self.ignition_count: int = stored.get("ignition_count", 0)
        self.ignition_reference: Optional[float] = stored.get("ignition_reference")
        self._ignition_ref_samples: list[float] = stored.get("ignition_ref_samples", [])
        self.ignition_failures: list[float] = stored.get("ignition_failures", [])
        # Combustion
        self.flame_dips: list[float] = stored.get("flame_dips", [])
        self.pressure_shortfalls: list[float] = stored.get("pressure_shortfalls", [])
        self._pressure_changes: int = stored.get("pressure_changes", 0)
        # Inside an event that is already counted; persisted, so a restart in
        # the middle of it does not count it a second time.
        self._flame_low: bool = stored.get("flame_low", False)
        self._deficit_counted: bool = stored.get("deficit_counted", False)
        self.pressure_stuck: Optional[float] = stored.get("pressure_stuck")  # the reading it stands at
        # Cycling
        self.cycling = CounterRate(stored.get("cycling"))
        # Maintenance
        self.maintenance_since: Optional[float] = stored.get("maintenance_since")
        self.full_load_seconds: float = stored.get("full_load_seconds", 0.0)

        self.has_flue_gas = False
        self.has_counters = False
        self.states: set[int] = set()
        self._ignition_start: Optional[float] = None
        # Set when an ignition was cut short by a pellet suction; the outcome
        # is decided by what the boiler does once the hopper is refilled.
        self._ignition_interrupted: Optional[float] = None
        self._burn_since: Optional[float] = None  # start of the current full burn
        self._deficit_since: Optional[float] = None
        self._pressure_value: Optional[float] = None
        self._pressure_since: Optional[float] = None  # the reading has stood still since
        self._pressure_readings = 0
        self._last_update: Optional[float] = None
        self._now: float = 0.0

    def as_dict(self) -> dict:
        return {
            "baseline": self.baseline,
            "learn_seconds": self.learn_seconds,
            "learn_sum": self.learn_sum,
            "recent": self.recent,
            "flue_level": self.flue_level,
            "baseline_source": self.baseline_source,
            "history_checked": self.history_checked,
            "ignition_last": self.ignition_last,
            "ignition_avg": self.ignition_avg,
            "ignition_count": self.ignition_count,
            "ignition_reference": self.ignition_reference,
            "ignition_ref_samples": self._ignition_ref_samples,
            "ignition_failures": self.ignition_failures,
            "flame_dips": self.flame_dips,
            "pressure_shortfalls": self.pressure_shortfalls,
            "pressure_changes": self._pressure_changes,
            "flame_low": self._flame_low,
            "deficit_counted": self._deficit_counted,
            "pressure_stuck": self.pressure_stuck,
            "cycling": self.cycling.snapshots,
            "maintenance_since": self.maintenance_since,
            "full_load_seconds": self.full_load_seconds,
        }

    # -- figures -----------------------------------------------------------

    @property
    def flue_gas_index(self) -> Optional[float]:
        """Fan speed at full load relative to the learned baseline, in %."""
        if not self.baseline or self.recent is None:
            return None
        return round(100.0 * self.recent / self.baseline, 1)

    @property
    def learn_progress(self) -> float:
        if self.baseline:
            return 100.0
        return round(min(100.0, 100.0 * self.learn_seconds / BASELINE_LEARN_SECONDS), 1)

    @property
    def starts_per_day(self) -> Optional[float]:
        """Starts per day over the window; None until it is long enough to judge."""
        return _rate(self.cycling.deltas(self._now))

    @property
    def runtime_per_start(self) -> Optional[float]:
        """Average burner minutes per start over the window."""
        return _minutes_per_start(self.cycling.deltas(self._now))

    @property
    def starts_per_day_display(self) -> Optional[float]:
        """Shown earlier than it is judged, so the sensor is not 'unknown' for days."""
        return _rate(self.cycling.deltas(self._now, MIN_DISPLAY_DAYS))

    @property
    def runtime_per_start_display(self) -> tuple[Optional[float], Optional[str]]:
        """(minutes, basis): the window once available, the lifetime counters before."""
        window = _minutes_per_start(self.cycling.deltas(self._now, MIN_DISPLAY_DAYS))
        if window is not None:
            return window, "7_days"
        current = self.cycling.current
        if current and current[1] > 0:
            return round(60.0 * current[2] / current[1]), "lifetime"
        return None, None

    @property
    def full_load_hours(self) -> float:
        return round(self.full_load_seconds / 3600.0, 1)

    @property
    def maintenance_days(self) -> Optional[int]:
        if self.maintenance_since is None:
            return None
        return int((self._now - self.maintenance_since) // DAY)

    def failed_ignitions(self) -> int:
        return sum(1 for t in self.ignition_failures if self._now - t <= WINDOW_DAYS * DAY)

    # -- updates -----------------------------------------------------------

    def update(self, pe: dict, now: float) -> None:
        """Feed one API response of this heater, taken at `now` (seconds)."""
        previous_states, self.states = self.states, decode_state(pe.get("L_state"))
        previous_update, self._last_update, self._now = self._last_update, now, now
        weight = (
            min(max(now - previous_update, 0.0), MAX_SAMPLE_SECONDS)
            if previous_update is not None
            else 0.0
        )
        if self.maintenance_since is None:
            self.maintenance_since = now

        self._track_ignition(previous_states, now)
        self.has_flue_gas = "L_fluegas" in pe
        modulation = _number(pe.get("L_modulation"))
        self._track_flue_gas(_number(pe.get("L_fluegas")), modulation, weight)
        if modulation and STATE_FULL_BURN in self.states:
            self.full_load_seconds += weight * min(modulation, 100.0) / 100.0

        self._track_combustion(pe, previous_update, now)

        starts, runtime = _number(pe.get("L_starts")), _number(pe.get("L_runtime"))
        self.has_counters = starts is not None and runtime is not None
        self.cycling.update(now, starts, runtime)

    def seed_from_history(self, baseline: float, recent: Optional[float]) -> bool:
        """Use a baseline from the recorder history; True if it was taken.

        Replaces live learning in progress, and a learned baseline only when the
        history shows a clearly cleaner boiler (it was learned while fouling).
        """
        self.history_checked = True
        if self.baseline and baseline >= self.baseline * HISTORY_REPLACE_BELOW:
            return False
        self.baseline = baseline
        self.baseline_source = "history"
        if self.recent is None and recent is not None:
            self.recent = recent
        self._update_flue_level()
        return True

    def maintenance_done(self, now: float) -> None:
        """Reset the maintenance counters (button 'Maintenance done').

        The fan reading after a cleaning starts afresh, so a cleaning warning
        clears with the next full-load samples instead of decaying for weeks.
        The learned baseline stays: it describes the clean boiler.
        """
        self.maintenance_since = now
        self.full_load_seconds = 0.0
        self.recent = None
        self.flue_level = 0
        self.ignition_reference = None
        self._ignition_ref_samples = []
        self.ignition_failures = []
        self.flame_dips = []
        self.pressure_shortfalls = []
        self.pressure_stuck = None

    def _track_combustion(self, pe: dict, previous_update: Optional[float], now: float) -> None:
        """Count what the boiler works around before it stops with a fault.

        The rules follow the boiler's own fault logic (Ökofen fault list
        PE781): below 120 °C in full burn it starts a recovery of 12 minutes
        and stops with fault 5037 after the third failure; a negative pressure
        it cannot reach ends in fault 5042. Only judged on responses with
        metadata (bare values are raw tenths) and once a full burn has settled.

        An event is counted once. A flame dip only ends when the chamber was
        seen warm again (150 °C), not when the boiler leaves full burn, a
        reading is missed or Home Assistant restarts in the middle of it. A
        pressure shortfall ends with the pressure back in its band or with the
        end of the burn, if that end was seen: a boiler that falls short in
        every burn is counted once per burn, a restart of Home Assistant during
        one burn is not.

        Readings up to 15 minutes apart are taken as one burn. Stopping,
        igniting and reaching full burn again takes longer than that (the
        run-down alone took 30 minutes on the installation looked at).
        """
        gap = previous_update is None or not 0 < now - previous_update <= COMBUSTION_MAX_GAP_SECONDS
        burning = STATE_FULL_BURN in self.states
        if not burning or gap:
            self._burn_since = now if burning else None
            self._deficit_since = None
            if not burning and not gap:
                self._deficit_counted = False  # the burn ended in sight: the next one counts anew
        elif self._burn_since is None:
            self._burn_since = now
        settled = self._burn_since is not None and now - self._burn_since >= BURN_SETTLE_SECONDS

        chamber = _number(pe.get("L_frt_temp_act")) if _has_metadata(pe.get("L_frt_temp_act")) else None
        if chamber is not None and chamber >= FLAME_REARM_C:
            self._flame_low = False
        elif settled and chamber is not None and 0 < chamber < FLAME_LOW_C and not self._flame_low:
            self._flame_low = True
            self.flame_dips = self._within_window(self.flame_dips + [now], now)

        pressure = _number(pe.get("L_lowpressure")) if _has_metadata(pe.get("L_lowpressure")) else None
        target = _number(pe.get("L_lowpressure_set")) if _has_metadata(pe.get("L_lowpressure_set")) else None
        if settled and pressure is not None and target is not None and target > 0:
            if pressure >= target * (1 - PRESSURE_DEFICIT_SHARE):
                self._deficit_since, self._deficit_counted = None, False
            elif self._deficit_since is None:
                self._deficit_since = now
            elif not self._deficit_counted and now - self._deficit_since >= PRESSURE_DEFICIT_SECONDS:
                self._deficit_counted = True
                self.pressure_shortfalls = self._within_window(self.pressure_shortfalls + [now], now)
        else:
            self._deficit_since = None

        fan = _number(pe.get("L_fluegas"))
        watched = (
            not gap
            and pressure is not None
            and bool(fan)
            and bool(self.states & {STATE_IGNITION, STATE_SOFTSTART, STATE_FULL_BURN})
        )
        if not watched:
            self._pressure_value = self._pressure_since = None
            self._pressure_readings = 0
            return
        if self.pressure_stuck is not None and pressure != self.pressure_stuck:
            self.pressure_stuck = None  # it moves again
        if pressure != self._pressure_value:
            if self._pressure_value is not None:
                self._pressure_changes = min(self._pressure_changes + 1, PRESSURE_VARIES_AFTER)
            self._pressure_value, self._pressure_since, self._pressure_readings = pressure, now, 1
            return
        self._pressure_readings += 1
        if (
            self._pressure_changes >= PRESSURE_VARIES_AFTER
            and self._pressure_readings >= PRESSURE_STUCK_MIN_READINGS
            and now - self._pressure_since >= PRESSURE_STUCK_SECONDS
        ):
            self.pressure_stuck = pressure

    @staticmethod
    def _within_window(times: list[float], now: float) -> list[float]:
        return [t for t in times if 0 <= now - t <= WINDOW_DAYS * DAY]

    @property
    def flame_dip_count(self) -> int:
        return len(self._within_window(self.flame_dips, self._now))

    @property
    def pressure_shortfall_count(self) -> int:
        return len(self._within_window(self.pressure_shortfalls, self._now))

    def _track_ignition(self, previous: set[int], now: float) -> None:
        igniting = STATE_IGNITION in self.states
        if igniting and STATE_IGNITION not in previous:
            self._ignition_start = now
            self._ignition_interrupted = None
            return
        if self._ignition_interrupted is not None and not igniting:
            self._resolve_interrupted_ignition(now)
            return
        if igniting or self._ignition_start is None:
            return
        minutes = (now - self._ignition_start) / 60.0
        self._ignition_start = None
        if not 0 < minutes <= MAX_IGNITION_MINUTES:
            return
        burning = self.states & {STATE_SOFTSTART, STATE_FULL_BURN}
        if STATE_SUCTION in self.states and not burning:
            # The boiler paused the ignition to refill its hopper. That is not
            # a failure: the flame often catches during the suction, or the
            # boiler ignites again afterwards. Decide once the suction is over.
            self._ignition_interrupted = now
            return
        if not burning:
            self._record_ignition_failure(now)
            return
        self.ignition_last = round(minutes, 1)
        self.ignition_avg = round(
            minutes
            if self.ignition_avg is None
            else self.ignition_avg + IGNITION_AVG_ALPHA * (minutes - self.ignition_avg),
            2,
        )
        self.ignition_count += 1
        if self.ignition_reference is None:
            self._ignition_ref_samples.append(minutes)
            if len(self._ignition_ref_samples) >= IGNITION_REFERENCE_COUNT:
                self.ignition_reference = round(
                    sum(self._ignition_ref_samples) / len(self._ignition_ref_samples), 2
                )
                self._ignition_ref_samples = []

    def _resolve_interrupted_ignition(self, now: float) -> None:
        """Judge an ignition that a pellet suction interrupted.

        A flame that caught (softstart or full burn) is a success; refilling
        or preparing a fresh ignition keeps the verdict open (a new ignition
        is judged on its own). Anything else is a failed ignition. No ignition
        time is recorded: it would include the suction.
        """
        since = self._ignition_interrupted
        if since is None:
            return
        if self.states & {STATE_SOFTSTART, STATE_FULL_BURN}:
            self._ignition_interrupted = None
            return
        within = now - since <= MAX_IGNITION_MINUTES * 60
        if within and self.states & {STATE_SUCTION, STATE_START}:
            return
        self._ignition_interrupted = None
        if within:
            self._record_ignition_failure(now)

    def _record_ignition_failure(self, now: float) -> None:
        self.ignition_failures.append(now)
        self.ignition_failures = [
            t for t in self.ignition_failures if now - t <= WINDOW_DAYS * DAY
        ]

    def _track_flue_gas(
        self, fan: Optional[float], modulation: Optional[float], weight: float
    ) -> None:
        if (
            fan is None
            or fan <= 0
            or modulation is None
            or modulation < FULL_LOAD_MODULATION
            or STATE_FULL_BURN not in self.states
            or weight <= 0
        ):
            return
        if self.recent is None:
            self.recent = fan
        else:
            self.recent += (1 - math.exp(-weight / RECENT_TAU_SECONDS)) * (fan - self.recent)

        if not self.baseline:
            self.learn_seconds += weight
            self.learn_sum += fan * weight
            if self.learn_seconds >= BASELINE_LEARN_SECONDS:
                self.baseline = self.learn_sum / self.learn_seconds
                self.baseline_source = "learned"
        elif self.flue_gas_index is not None and self.flue_gas_index < BASELINE_ADAPT_BELOW:
            tau = (
                BASELINE_TAU_DOWN_SECONDS
                if self.flue_gas_index < BASELINE_DOWN_BELOW
                else BASELINE_TAU_SECONDS
            )
            self.baseline += (1 - math.exp(-weight / tau)) * (fan - self.baseline)

        self._update_flue_level()

    def _update_flue_level(self) -> None:
        """Raise at the thresholds, drop only once clearly below (no flapping)."""
        index = self.flue_gas_index
        if index is None:
            return
        if index >= INDEX_DUE or (self.flue_level == 2 and index >= INDEX_DUE - INDEX_HYSTERESIS):
            self.flue_level = 2
        elif index >= INDEX_SOON or (self.flue_level >= 1 and index >= INDEX_SOON - INDEX_HYSTERESIS):
            self.flue_level = 1
        else:
            self.flue_level = 0

    # -- findings ----------------------------------------------------------

    @property
    def learning(self) -> bool:
        return self.has_flue_gas and not self.baseline

    def findings(self, state_text: str = "") -> list[dict]:
        found = []
        if STATE_FAULT in self.states:
            found.append(_finding(FAULT, STATUS_FAULT, state_text or "Störung"))
        if self.states & {STATE_ASH, STATE_PELLETS}:
            found.append(_finding(BOILER_MESSAGE, STATUS_WARNING, state_text))
        if self.flue_level == 2:
            found.append(_finding(CLEANING_DUE, STATUS_CLEANING_DUE, self.flue_gas_index))
        elif self.flue_level == 1:
            found.append(_finding(CLEANING_SOON, STATUS_CLEANING_SOON, self.flue_gas_index))

        due = []
        if self.full_load_hours >= MAINTENANCE_HOURS:
            due.append(f"{self.full_load_hours:.0f} h")
        if (self.maintenance_days or 0) >= MAINTENANCE_DAYS:
            due.append(f"{self.maintenance_days} d")
        if due:
            found.append(_finding(MAINTENANCE_DUE, STATUS_MAINTENANCE_DUE, ", ".join(due)))

        failures = self.failed_ignitions()
        if failures >= IGNITION_FAILURES_WARN:
            found.append(_finding(IGNITION_FAILURES, STATUS_WARNING, failures))
        if (
            self.ignition_reference
            and self.ignition_avg
            and self.ignition_avg >= IGNITION_SLOW_FACTOR * self.ignition_reference
        ):
            found.append(_finding(IGNITION_SLOW, STATUS_NOTICE, round(self.ignition_avg, 1)))

        if self.flame_dip_count >= FLAME_DIPS_NOTICE:
            found.append(
                _finding(FLAME_UNSTABLE, STATUS_NOTICE, self.flame_dip_count, experimental=True)
            )
        if self.pressure_shortfall_count >= PRESSURE_SHORTFALLS_NOTICE:
            found.append(
                _finding(
                    NEGATIVE_PRESSURE_LOW, STATUS_NOTICE, self.pressure_shortfall_count, experimental=True
                )
            )
        if self.pressure_stuck is not None:
            found.append(
                _finding(
                    PRESSURE_SENSOR_STUCK, STATUS_NOTICE, PRESSURE_STUCK_SECONDS // 60, experimental=True
                )
            )

        starts, runtime = self.starts_per_day, self.runtime_per_start
        status = None
        if (starts or 0) > STARTS_INEFFICIENT or (
            runtime is not None and runtime < RUNTIME_INEFFICIENT_MIN
        ):
            status = STATUS_INEFFICIENT
        elif (starts or 0) > STARTS_NOTICE or (runtime is not None and runtime < RUNTIME_NOTICE_MIN):
            status = STATUS_NOTICE
        if status:
            runtime_text = f", {runtime:.0f} min/start" if runtime is not None else ""
            found.append(_finding(SHORT_CYCLING, status, f"{starts:.1f}/d{runtime_text}"))
        return found


class CircuitHealth:
    """Heating circuit (`hk1`, ...): flow temperature that never gets there.

    While the flow is below its set point the temperature of the source is
    averaged along, to tell heat that is lost on the way from heat that is
    not there (see the reference values at the top).
    """

    def __init__(self) -> None:
        self.below_since: Optional[float] = None
        self.deficit: Optional[float] = None
        self._now = 0.0
        # Fading with FLOW_DEFICIT_SECONDS, so the cause follows the last hours (a source
        # that changes for good is named after some eight hours, with no cause in between):
        # time below (samples capped like everywhere), the part of it with a readable
        # source, and over that part the sums of source, flow and set point.
        self._seconds = 0.0
        self._known = 0.0
        self._sums = [0.0, 0.0, 0.0]
        self._source_name: Optional[str] = None

    def update(self, hk: dict, now: float, source: Optional[tuple[str, float]] = None) -> None:
        """`source`: component and temperature of what feeds the circuit, where that is certain."""
        elapsed = max(now - self._now, 0.0)
        step = min(elapsed, MAX_SAMPLE_SECONDS)
        self._now = now
        # Firmware without metadata sends tenths of a degree: 5 K would be 0.5 K there.
        scalable = _has_metadata(hk.get("L_flowtemp_act")) and _has_metadata(hk.get("L_flowtemp_set"))
        actual = _number(hk.get("L_flowtemp_act")) if scalable else None
        target = _number(hk.get("L_flowtemp_set")) if scalable else None
        pump = _is_on(hk.get("L_pump"))  # 1 or "true", depending on the firmware
        if (
            actual is not None
            and target is not None
            and pump
            and target >= FLOW_MIN_SET
            and actual < target - FLOW_DEFICIT_K
        ):
            if self.below_since is None:
                # The time before this reading was not spent below: it starts counting here.
                self.below_since = now
                self._seconds = self._known = 0.0
                self._sums = [0.0, 0.0, 0.0]
                self._source_name = None
            else:
                keep = math.exp(-elapsed / FLOW_DEFICIT_SECONDS)  # by the clock, also across a gap
                self._seconds = self._seconds * keep + step
                self._known *= keep
                self._sums = [value * keep for value in self._sums]
                if source is not None and FLOW_SOURCE_RANGE[0] < source[1] < FLOW_SOURCE_RANGE[1]:
                    self._source_name = source[0]
                    self._known += step
                    for index, value in enumerate((source[1], actual, target)):
                        self._sums[index] += step * value
            self.deficit = round(target - actual, 1)
        else:
            self.below_since = None
            self.deficit = None

    def _cause(self) -> dict:
        """Cause, temperature and component of the source, where the source tells."""
        unknown = {"cause": None, "source": None, "source_component": None}
        if self._known <= 0 or self._known < FLOW_CAUSE_MIN_SHARE * self._seconds:
            return unknown
        source, actual, target = (value / self._known for value in self._sums)
        if source >= target:
            cause = FLOW_CAUSE_ON_THE_WAY
        elif actual - FLOW_CAUSE_BAND_K <= source < (actual + target) / 2 - FLOW_CAUSE_BAND_K:
            cause = FLOW_CAUSE_SOURCE
        else:
            # Between the two both lose their part; and a "source" cooler than the
            # flow is not what feeds this circuit.
            return unknown
        return {"cause": cause, "source": round(source), "source_component": self._source_name}

    def findings(self) -> list[dict]:
        if self.below_since is not None and self._now - self.below_since >= FLOW_DEFICIT_SECONDS:
            return [_finding(FLOW_TEMPERATURE_LOW, STATUS_WARNING, self.deficit, **self._cause())]
        return []


def has_curve_inputs(hk: Any, system: Any) -> bool:
    """Whether a circuit delivers what the curve analysis needs, in scalable form.

    Firmware without metadata sends unscaled values in mixed scales (flow set
    371 next to a heat pump flow of 12.2), so it is left out altogether.
    """
    if not isinstance(hk, dict) or not isinstance(system, dict):
        return False
    return _has_metadata(system.get("L_ambient")) and all(
        _has_metadata(hk.get(key)) for key in ("L_flowtemp_set", "L_flowtemp_act", "L_roomtemp_set")
    )


def _source_readings(data: dict) -> list[tuple[str, Optional[float]]]:
    """Component and reading of everything that can feed the circuits, None where unreadable.

    The API does not say which source feeds which circuit. With buffers the
    circuits draw from a buffer, and the boiler charging it is hotter than what
    reaches them - so only buffers count. Without a buffer the generators feed
    the circuits directly.
    """

    def readings(prefix: str, key: str) -> list[tuple[str, Optional[float]]]:
        return [
            (name, _number(component[key]) if _has_metadata(component.get(key)) else None)
            for name, component in data.items()
            if isinstance(component, dict) and re.fullmatch(rf"{prefix}\d+", name)
        ]

    return readings("pu", "L_tpo_act") or readings("pe", "L_temp_act") + readings("wp", "L_temp_flow_is")


def source_temperature(data: dict) -> Optional[float]:
    """Temperature available to the heating circuits, on the safe (cool) side.

    Of several sources the coolest: if even that one is hot, the real source is too.
    """
    values = [value for _, value in _source_readings(data) if value is not None]
    return min(values) if values else None


def sole_source(data: dict) -> Optional[tuple[str, float]]:
    """Component and temperature of the source, where it is the circuits' for sure.

    That is one buffer, or without a buffer one generator. A heat pump next to a
    buffer can feed the circuits past it (one installation: flow 35.7 °C with
    the buffer at 33.2 °C and the heat pump at 40.5 °C), so that is left open too.
    """
    readings = _source_readings(data)
    if len(readings) != 1 or readings[0][1] is None:
        return None
    name = readings[0][0]
    if name.startswith("pu") and any(
        re.fullmatch(r"wp\d+", key) and isinstance(component, dict) for key, component in data.items()
    ):
        return None
    return name, readings[0][1]


def _line(points: list[tuple[float, float, float]]) -> tuple[float, float]:
    """Weighted least-squares line through (weight, x, y): (slope, offset)."""
    total = sum(w for w, _, _ in points)
    mean_x = sum(w * x for w, x, _ in points) / total
    mean_y = sum(w * y for w, _, y in points) / total
    spread = sum(w * (x - mean_x) ** 2 for w, x, _ in points)
    if spread <= 0:
        return 0.0, mean_y
    slope = sum(w * (x - mean_x) * (y - mean_y) for w, x, y in points) / spread
    return slope, mean_y - slope * mean_x


class CurveHealth:
    """Heating circuit (`hk1`, ...): the heating curve in effect, mixed or not, flow surplus.

    Experimental and figures only. With x = room set - outdoor and
    y = flow set - room set the controller's curve is the line
    y = offset + slope * x; the samples are collected in classes of x and fade
    with the heating time, so a changed curve takes over within weeks. Where a
    room sensor exists, d = room set - room joins as y = ... + influence * d.
    """

    # Per class of x, all time-weighted: seconds, sums of x, y, outdoor, d, and the
    # second moments needed to fit and to judge the scatter of the single readings.
    _W, _X, _Y, _OUT, _D, _XX, _XD, _DD, _XY, _DY, _YY = range(11)
    VERSION = 2  # of the stored state: 2 knows limits and tells a changed curve by its scatter

    def __init__(self, stored: Optional[dict] = None) -> None:
        stored = stored or {}
        self._bins: dict[int, list[float]] = {
            int(k): self._with_moments(list(v)) for k, v in stored.get("bins", {}).items()
        }
        self._surplus: list[float] = list(stored.get("surplus", [0.0, 0.0]))  # seconds, sum
        self._hot: list[float] = list(stored.get("hot", [0.0, 0.0]))  # seconds, sum of surplus
        self._room_set: Optional[float] = stored.get("room_set")
        self._mixer_config: Optional[bool] = stored.get("mixer_config")
        self.configured_slope: Optional[float] = stored.get("configured_slope")
        self.history_checked: bool = stored.get("history_checked", False)
        self._last: Optional[float] = None
        self._fit_cache: Optional[tuple] = None
        self._why: tuple[str, ...] = ()
        # Last influence the readings could separate: used while the room sits too still to tell.
        self._influence_known: Optional[float] = stored.get("influence")
        self._influence_config: Optional[float] = None
        # Last determined slope, offset, influence and scatter of the readings around them.
        reference = stored.get("reference")
        self._reference: Optional[tuple[float, float, float, float]] = tuple(reference) if reference else None
        self._drift: float = stored.get("drift", 0.0)  # recent mean distance of the readings from that reference
        # State of v4.6.0 knows nothing about the room: see update().
        self._legacy = any(len(values) < 11 for values in stored.get("bins", {}).values())
        # Lowest flow set point seen: value, heating time since a reading touched it,
        # lowest and highest x it came with, (fading) time spent there as a limit since
        # the curve last started over, and the same since the value is known.
        floor = stored.get("floor")
        self._floor: Optional[list[float]] = floor and (list(floor) + [floor[4]])[:6]
        # What was learned at that value while it was not yet known to be a limit.
        self._tentative: dict[int, list[float]] = {int(k): list(v) for k, v in stored.get("tentative", {}).items()}
        # A limit that was forgotten: if a higher one shows up, it was raised on the controller.
        self._limit_before: Optional[float] = stored.get("limit_before")
        # State of an older version: see update().
        self._outdated = bool(self._bins) and stored.get("version", 0) < self.VERSION
        self._reseed_outdated = "floor" not in stored  # older than v4.6.2: limits were learned as curve

    @classmethod
    def _with_moments(cls, values: list[float]) -> list[float]:
        """A class as v4.6.0 stored it (sums only): take its readings as all alike."""
        if len(values) >= 11:
            return values[:11]
        w, x, y, outdoor = values[:4]
        d = values[4] if len(values) > 4 else 0.0
        if w <= 0:
            return [0.0] * 11
        return [w, x, y, outdoor, d, x * x / w, x * d / w, d * d / w, x * y / w, d * y / w, y * y / w]

    def as_dict(self) -> dict:
        return {
            "bins": {str(k): [round(v, 3) for v in values] for k, values in self._bins.items()},
            "surplus": [round(v, 3) for v in self._surplus],
            "hot": [round(v, 3) for v in self._hot],
            "room_set": self._room_set,
            "influence": self._influence_known,
            "tentative": {str(k): [round(v, 3) for v in values] for k, values in self._tentative.items()},
            "limit_before": self._limit_before,
            "floor": self._floor and [round(v, 3) for v in self._floor],
            "reference": self._reference and [round(v, 4) for v in self._reference],
            "drift": round(self._drift, 4),
            **({} if self._outdated else {"version": self.VERSION}),
            "mixer_config": self._mixer_config,
            "configured_slope": self.configured_slope,
            "history_checked": self.history_checked,
        }

    def update(self, hk: dict, ambient: Optional[float], source: Optional[float], now: float) -> None:
        seconds = 0.0 if self._last is None else min(max(now - self._last, 0.0), MAX_SAMPLE_SECONDS)
        self._last = now
        self._mixer_config = _is_on(hk.get("L_cfg_mixer"))
        self.configured_slope = _number(hk.get("L_cfg_curve_slope"))
        configured = _number(hk.get("L_cfg_room_influence"))
        self._influence_config = configured if configured is not None and configured >= 0 else None  # -1: off
        room = _number(hk.get("L_roomtemp_act")) if _has_metadata(hk.get("L_roomtemp_act")) else None
        if self._outdated:
            self._outdated = False
            if self._fit()[0] != CURVE_DETERMINED:
                # Learned by a version that took limits for the curve or blended two curves
                # after a change: that may be all that keeps it from being determined.
                # Start over; the history is worth reading again where limits were the reason.
                self._restart()
                if self._reseed_outdated:
                    self.history_checked = False
        if self._legacy:
            self._legacy = False
            if room is not None and room >= ROOM_SENSOR_MIN:
                # Learned without the room term although the room moves the set point here:
                # start over and let the history be read again, this time with the room.
                self._bins.clear()
                self._tentative.clear()
                self._fit_cache = None
                self.history_checked = False
        self.add_sample(
            seconds,
            ambient,
            _number(hk.get("L_roomtemp_set")),
            _number(hk.get("L_flowtemp_set")),
            _number(hk.get("L_flowtemp_act")),
            source,
            hk.get("L_pump"),
            room,
        )

    def add_sample(
        self,
        seconds: float,
        ambient: Optional[float],
        room_set: Optional[float],
        flow_set: Optional[float],
        flow_act: Optional[float],
        source: Optional[float],
        pump: Any = None,
        room: Optional[float] = None,
        flow_set_low: Optional[float] = None,
    ) -> bool:
        """Count `seconds` of operation at these values; False if the circuit is not heating.

        `flow_set_low` is the lowest flow set point within the sample when `flow_set`
        is a mean over it.
        """
        if ambient is None or room_set is None or flow_set is None or flow_act is None:
            return False
        if _is_on(pump) is False:  # an absent pump state leaves it to the set points
            return False
        if flow_set < FLOW_MIN_SET or flow_set <= room_set or room_set < CURVE_MIN_ROOM_SET:
            return False
        if flow_set_low is not None and (flow_set_low < FLOW_MIN_SET or flow_set_low <= room_set):
            return False  # the circuit was off for part of the sample
        self._room_set = room_set
        if seconds <= 0:
            return True
        surplus = flow_act - flow_set
        fade = math.exp(-seconds / CURVE_TAU_SECONDS)
        self._surplus = [self._surplus[0] * fade + seconds, self._surplus[1] * fade + seconds * surplus]
        if source is not None and source >= flow_set + SOURCE_HOT_K:
            self._hot = [self._hot[0] * fade + seconds, self._hot[1] * fade + seconds * surplus]

        x, y = room_set - ambient, flow_set - room_set
        at_floor = self._at_floor(seconds, flow_set if flow_set_low is None else flow_set_low, x, fade)
        if at_floor and self._floor[3] - self._floor[2] >= CURVE_LIMIT_MIN_SPAN_K:
            # The same lowest set point in different weather: the minimum flow temperature,
            # not the curve. Take back what was learned there before that showed.
            for key, values in self._tentative.items():
                entry = self._bins.get(key)
                if entry is not None:
                    entry[:] = [a - b for a, b in zip(entry, values)]
                    if entry[0] < 1.0:
                        del self._bins[key]
            self._tentative.clear()
            if self._limit_before is not None:
                if self._floor[0] > self._limit_before + CURVE_LIMIT_BAND_K:
                    # The limit was raised: until the old one was forgotten, readings at
                    # the new one were learned as curve. They cannot be told apart any more.
                    self._restart()
                self._limit_before = None
            self._floor[4] += seconds
            self._floor[5] += seconds
            self._fit_cache = None
            return True
        d = room_set - room if room is not None and room >= ROOM_SENSOR_MIN else 0.0
        status, slope, offset, scatter, influence = self._fit()
        if status == CURVE_DETERMINED:
            # The smallest scatter seen: readings of a new curve that still pass for the old
            # one widen it, and must not widen what counts as leaving along with it.
            known = scatter if self._reference is None else min(scatter, self._reference[3])
            self._reference = (slope, offset, influence or 0.0, known)
        if self._reference is not None:
            slope, offset, influence, scatter = self._reference
            limit = max(CURVE_DRIFT_SCATTERS * scatter, CURVE_DRIFT_MIN_K)
            distance = abs(y - offset - slope * x - influence * d)
            self._drift += (1 - math.exp(-seconds / CURVE_DRIFT_TAU_SECONDS)) * (min(distance, 3 * limit) - self._drift)
            if self._drift > limit:
                self._restart()
            elif distance > 2 * limit:
                return True  # a stray reading (boost, manual override): heating, but not the curve
        self._fit_cache = None
        for values in (*self._bins.values(), *self._tentative.values()):
            for index in range(len(values)):
                values[index] *= fade
        key = math.floor(x / CURVE_BIN_K)
        for classes in (self._bins, self._tentative) if at_floor else (self._bins,):
            entry = classes.setdefault(key, [0.0] * 11)
            for index, value in enumerate((1.0, x, y, ambient, d, x * x, x * d, d * d, x * y, d * y, y * y)):
                entry[index] += seconds * value
        return True

    # --- heating curve

    def _restart(self) -> None:
        """Forget the curve (not the circuit type): what was learned no longer describes it."""
        self._bins.clear()
        self._tentative.clear()
        self._fit_cache = None
        self._reference = self._influence_known = None
        self._drift = 0.0
        if self._floor is not None:
            self._floor[4] = 0.0

    def _at_floor(self, seconds: float, flow_set: float, x: float, fade: float) -> bool:
        """True if the flow set point is the lowest one seen; keeps track of that value.

        In mild weather the set point stays at the controller's minimum flow
        temperature instead of following the curve. A curve that never reaches
        a limit takes its lowest value in one kind of weather only. The value is
        forgotten after 14 days of heating without touching it, so a limit that
        was raised on the controller is found again.
        """
        floor = self._floor
        if floor is not None:
            floor[4] *= fade
            floor[5] *= fade
        if floor is None or flow_set < floor[0] - CURVE_LIMIT_BAND_K:
            self._floor = [flow_set, 0.0, x, x, 0.0, 0.0]
            self._tentative.clear()
            return True
        if flow_set > floor[0] + CURVE_LIMIT_BAND_K:
            floor[1] += seconds
            if floor[1] > CURVE_TAU_SECONDS:
                if floor[3] - floor[2] >= CURVE_LIMIT_MIN_SPAN_K and floor[5] >= CURVE_MIN_BIN_SECONDS:
                    # A real limit holds the set point for hours; a lowest value that merely
                    # came twice (room influence, setback) is no limit to have been raised.
                    self._limit_before = floor[0]
                self._floor = None
                self._tentative.clear()
            return False
        floor[:4] = [min(floor[0], flow_set), 0.0, min(floor[2], x), max(floor[3], x)]
        return True

    def _moments(self) -> list[float]:
        return [sum(values[i] for values in self._bins.values()) for i in range(11)]

    def _room_term(self) -> tuple[Optional[float], bool]:
        """(influence to subtract, blocked).

        Blocked: a room sensor moves the set point but its part cannot be told
        from the weather's, so neither slope nor offset can be trusted.
        """
        if self._influence_config is not None:
            return self._influence_config, False
        m = self._moments()
        w = m[self._W]
        if w <= 0:
            return self._influence_known, False
        sxx = m[self._XX] - m[self._X] ** 2 / w
        sdd = m[self._DD] - m[self._D] ** 2 / w
        sxd = m[self._XD] - m[self._X] * m[self._D] / w
        sxy = m[self._XY] - m[self._X] * m[self._Y] / w
        sdy = m[self._DY] - m[self._D] * m[self._Y] / w
        syy = m[self._YY] - m[self._Y] ** 2 / w
        if sdd / w < ROOM_MIN_DEVIATION_K**2:
            return self._influence_known, False  # no room sensor, or a room that sits still
        determinant = sxx * sdd - sxd**2
        if sxx > 0 and determinant > 1e-6 * sxx * sdd:
            slope = (sxy * sdd - sdy * sxd) / determinant
            influence = (sdy * sxx - sxy * sxd) / determinant
            variance = max(syy - slope * sxy - influence * sdy, 0.0) / w
            # Standard error of the influence, taking an hour of readings as one observation.
            error = math.sqrt(variance * sxx / determinant / (w / 3600))
            if error <= ROOM_MAX_INFLUENCE_ERROR:
                self._influence_known = influence
                return influence, False
        return self._influence_known, self._influence_known is None

    def fits_one_curve(self) -> bool:
        """False if the readings so far scatter more than those of one curve do, however few."""
        influence = self._room_term()[0] or 0.0
        points = [
            (values[0], values[1] / values[0], (values[2] - influence * values[self._D]) / values[0])
            for values in self._bins.values()
            if values[0] > 0
        ]
        if len(points) < 2:
            return True
        slope, offset = _line(points)
        return self._sample_scatter(slope, offset, influence) <= CURVE_MAX_SAMPLE_SCATTER_K

    def _sample_scatter(self, slope: float, offset: float, influence: float) -> float:
        """Standard deviation of the single readings around the fit."""
        m = self._moments()
        rss = (
            m[self._YY] - 2 * offset * m[self._Y] - 2 * slope * m[self._XY] - 2 * influence * m[self._DY]
            + offset**2 * m[self._W] + 2 * offset * slope * m[self._X] + 2 * offset * influence * m[self._D]
            + slope**2 * m[self._XX] + 2 * slope * influence * m[self._XD] + influence**2 * m[self._DD]
        )
        return math.sqrt(max(rss, 0.0) / m[self._W])

    def _fit(self) -> tuple[str, Optional[float], Optional[float], Optional[float], Optional[float]]:
        """(status, slope, offset, scatter, room influence) from the classes that hold enough time."""
        if self._fit_cache is not None:
            return self._fit_cache
        influence, blocked = self._room_term()
        k = influence or 0.0
        points = sorted(
            (values[1] / values[0], values[0], (values[2] - k * values[self._D]) / values[0])
            for values in self._bins.values()
            if values[0] >= CURVE_MIN_BIN_SECONDS
        )
        points = [(w, x, y) for x, w, y in points]
        result: tuple = (CURVE_LEARNING, None, None, None, None)
        self._why = ()
        learned = sum(values[0] for values in self._bins.values())
        if (
            learned >= CURVE_MIN_SECONDS
            and len(points) >= CURVE_MIN_BINS
            and points[-1][1] - points[0][1] >= CURVE_MIN_SPREAD_K
        ):
            slope, offset = _line(points)
            total = sum(w for w, _, _ in points)
            scatter = math.sqrt(sum(w * (y - offset - slope * x) ** 2 for w, x, y in points) / total)
            middle = len(points) // 2
            lower, upper = _line(points[: middle + 1])[0], _line(points[middle:])[0]
            reasons = [
                reason
                for reason, failed in (
                    (CURVE_WHY_ROOM, blocked),
                    (CURVE_WHY_BENT, abs(lower - upper) > CURVE_MAX_HALF_SLOPE_DIFF),
                    (CURVE_WHY_FLAT, slope < CURVE_MIN_SLOPE),
                    (
                        CURVE_WHY_SCATTER,
                        scatter > CURVE_MAX_SCATTER_K
                        or self._sample_scatter(slope, offset, k) > CURVE_MAX_SAMPLE_SCATTER_K,
                    ),
                )
                if failed
            ]
            if reasons:
                result = (CURVE_UNDETERMINABLE, None, None, None, None)
                self._why = tuple(reasons)
            else:
                result = (CURVE_DETERMINED, slope, offset, self._sample_scatter(slope, offset, k), influence)
        elif self._floor is not None and self._floor[4] >= max(CURVE_MIN_SECONDS, learned):
            # Mostly at the minimum flow temperature, and too little beside it for a curve.
            result = (CURVE_UNDETERMINABLE, None, None, None, None)
            self._why = (CURVE_WHY_MIN_FLOW,)
        self._fit_cache = result
        return result

    @property
    def curve_status(self) -> str:
        return self._fit()[0]

    @property
    def undeterminable_reasons(self) -> tuple[str, ...]:
        """Why the status is undeterminable (empty otherwise), see CURVE_WHY_*."""
        self._fit()
        return self._why

    @property
    def slope(self) -> Optional[float]:
        return self._fit()[1]

    @property
    def offset(self) -> Optional[float]:
        return self._fit()[2]

    @property
    def base_point(self) -> Optional[float]:
        """The curve's base point as the controller shows it."""
        _, slope, offset, _, _ = self._fit()
        if slope is None:
            return None
        return BASE_POINT_ROOM_SET + offset + slope * (BASE_POINT_ROOM_SET - BASE_POINT_OUTDOOR)

    @property
    def scatter(self) -> Optional[float]:
        return self._fit()[3]

    @property
    def room_influence(self) -> Optional[float]:
        """K added to the flow set per K the room is below its set point; None if not separable."""
        return self._fit()[4]

    @property
    def heating_hours(self) -> float:
        """Heating time the curve rests on (fading, so at most ~14 days' worth)."""
        return sum(values[0] for values in self._bins.values()) / 3600

    @property
    def outdoor_range(self) -> Optional[tuple[float, float]]:
        outdoor = [v[3] / v[0] for v in self._bins.values() if v[0] >= CURVE_MIN_BIN_SECONDS]
        return (min(outdoor), max(outdoor)) if outdoor else None

    def _class_means(self) -> list[float]:
        """Mean (room set - outdoor) of each class that holds enough time to count."""
        return sorted(v[1] / v[0] for v in self._bins.values() if v[0] >= CURVE_MIN_BIN_SECONDS)

    @property
    def classes(self) -> int:
        """Classes of (room set - outdoor) with enough heating time; the curve needs CURVE_MIN_BINS."""
        return len(self._class_means())

    @property
    def spread(self) -> float:
        """K of (room set - outdoor) between the outermost classes; the curve needs CURVE_MIN_SPREAD_K."""
        means = self._class_means()
        return means[-1] - means[0] if means else 0.0

    @property
    def min_flow_limit(self) -> Optional[float]:
        """The minimum flow temperature once recognised; readings there are left out."""
        floor = self._floor
        if floor is None or floor[3] - floor[2] < CURVE_LIMIT_MIN_SPAN_K:
            return None
        return floor[0]

    @property
    def learn_progress(self) -> float:
        """Percent towards a curve: the least advanced of heating time, classes and spread."""
        if self.curve_status != CURVE_LEARNING:
            return 100.0
        shares = (
            self.heating_hours * 3600 / CURVE_MIN_SECONDS,
            self.classes / CURVE_MIN_BINS,
            self.spread / CURVE_MIN_SPREAD_K,
        )
        # Rounded down and below 100: a curve still learning never reads as complete.
        return min(99.9, math.floor(1000.0 * min(shares)) / 10)

    def flow_at(self, outdoor: float) -> Optional[float]:
        """Flow set point of the curve at this outdoor temperature, for the current room set.

        The curve itself, i.e. with the room at its set point.
        """
        _, slope, offset, _, _ = self._fit()
        if slope is None or self._room_set is None:
            return None
        return self._room_set + offset + slope * (self._room_set - outdoor)

    # --- mixed or not, flow surplus

    @property
    def hot_source_hours(self) -> float:
        return self._hot[0] / 3600

    @property
    def surplus_with_hot_source(self) -> Optional[float]:
        return self._hot[1] / self._hot[0] if self._hot[0] > 0 else None

    @property
    def circuit_type_source(self) -> Optional[str]:
        if self._mixer_config is not None:
            return "config"
        return "learned" if self.circuit_type != CIRCUIT_UNKNOWN else None

    @property
    def circuit_type(self) -> str:
        if self._mixer_config is not None:
            return CIRCUIT_MIXED if self._mixer_config else CIRCUIT_UNMIXED
        if self._hot[0] < CURVE_MIN_SECONDS:
            return CIRCUIT_UNKNOWN
        surplus = self._hot[1] / self._hot[0]
        if abs(surplus) <= MIXED_MAX_SURPLUS_K:  # far below is a fault or a stopped pump, not a mixer
            return CIRCUIT_MIXED
        if surplus >= UNMIXED_MIN_SURPLUS_K:
            return CIRCUIT_UNMIXED
        return CIRCUIT_UNKNOWN

    @property
    def flow_surplus(self) -> Optional[float]:
        """Mean of flow actual - set while heating."""
        if self._surplus[0] < CURVE_MIN_SECONDS:
            return None
        return self._surplus[1] / self._surplus[0]


def seed_curve_from_history(curve: CurveHealth, rows: dict[str, list[tuple[float, float]]]) -> int:
    """Feed hourly means (`ambient`, `room_set`, `flow_set`, `flow_act`, optional `source`, `room_act`).

    Optional `flow_set_min` holds the lowest flow set point of each hour: an hour
    that touched the minimum flow temperature is not a point of the curve.

    Each list holds (hour start in seconds, mean). An hour only counts between
    two neighbours with the same room set: the mean over a set-point change is
    not a point of the curve. A curve that was changed within the history
    starts over there, as it does live; hours that fit no single curve are not
    kept. Returns the hours that counted as heating.
    """
    series = {key: dict(values) for key, values in rows.items()}
    room_sets = series.get("room_set", {})
    used = 0
    for start in sorted(series.get("flow_set", {})):
        room_set = room_sets.get(start)
        before, after = room_sets.get(start - 3600), room_sets.get(start + 3600)
        if room_set is None or before is None or after is None:
            continue
        if abs(before - room_set) > 0.05 or abs(after - room_set) > 0.05:
            continue
        used += curve.add_sample(
            3600.0,
            series.get("ambient", {}).get(start),
            room_set,
            series["flow_set"][start],
            series.get("flow_act", {}).get(start),
            series.get("source", {}).get(start),
            None,
            series.get("room_act", {}).get(start),
            flow_set_low=series.get("flow_set_min", {}).get(start),
        )
    if not curve.fits_one_curve():
        # The curve was changed within the history and the hours could not tell where:
        # a blend would stay undeterminable for weeks. Live readings find the curve sooner.
        curve._restart()  # noqa: SLF001
        return 0
    return used


class AmbientHealth:
    """Outside sensor (`system.L_ambient`): readings no weather can produce.

    Also keeps the lowest and highest reading of each hour for the last 48 h:
    the dashboard's temperature chart spreads the outside temperature over a
    finer part of its axis and needs that span (issue #244). Stored, so that a
    restart does not empty it; readings this class takes for sun on the sensor
    are left out, one of them would make the span useless for two days.
    """

    def __init__(self, stored: Optional[dict] = None) -> None:
        stored = stored or {}
        self.sun_days: list[int] = stored.get("sun_days", [])
        self.hours: list[list[float]] = [  # [hour since epoch, lowest, highest]
            [int(h[0]), float(h[1]), float(h[2])]
            for h in stored.get("hours", [])
            if isinstance(h, list) and len(h) == 3 and all(_is_number(v) for v in h)
        ] if isinstance(stored.get("hours"), list) else []
        self._samples: list[tuple[float, float]] = []
        # Until the first reading, the end of the newest stored hour: a restart shows the span at once.
        self._now = (max(h[0] for h in self.hours) + 1) * 3600 - 1 if self.hours else 0.0

    def as_dict(self) -> dict:
        return {"sun_days": self.sun_days, "hours": self.hours}

    def _recent_hours(self) -> list[list[float]]:
        current = int(self._now // 3600)
        return [h for h in self.hours if current - AMBIENT_RANGE_HOURS < h[0] <= current]

    @property
    def lowest_48h(self) -> Optional[float]:
        hours = self._recent_hours()
        return round(min(h[1] for h in hours), 1) if hours else None

    @property
    def highest_48h(self) -> Optional[float]:
        hours = self._recent_hours()
        return round(max(h[2] for h in hours), 1) if hours else None

    @property
    def range_48h(self) -> Optional[float]:
        low, high = self.lowest_48h, self.highest_48h
        return round(high - low, 1) if low is not None and high is not None else None

    def _track_hour(self, temp: float) -> None:
        hour = int(self._now // 3600)
        if self.hours and self.hours[-1][0] == hour:
            entry = self.hours[-1]
            entry[1], entry[2] = min(entry[1], temp), max(entry[2], temp)
        else:
            self.hours.append([hour, temp, temp])
        self.hours = self._recent_hours()

    def update(self, system: dict, now: float) -> None:
        self._now = now
        temp = _number(system.get("L_ambient"))
        if temp is None or temp < -60:
            return
        self._samples = [(t, v) for t, v in self._samples if now - t <= 3600] + [(now, temp)]
        lowest = min(v for _, v in self._samples)
        if temp > AMBIENT_MAX_PLAUSIBLE or temp - lowest > AMBIENT_MAX_RISE_PER_HOUR:
            day = int(now // DAY)
            if day not in self.sun_days:
                self.sun_days.append(day)
        else:
            self._track_hour(temp)
        today = int(now // DAY)
        self.sun_days = [d for d in self.sun_days if today - d < AMBIENT_WINDOW_DAYS]

    def findings(self) -> list[dict]:
        if len(self.sun_days) >= AMBIENT_SUN_DAYS:
            return [_finding(OUTSIDE_SENSOR_SUN, STATUS_NOTICE, len(self.sun_days))]
        return []


class HeatPumpHealth:
    """Heat pump (`wp1`, ...): compressor cycling, return too cold. Experimental."""

    def __init__(self, stored: Optional[dict] = None) -> None:
        stored = stored or {}
        self.cycling = CounterRate(stored.get("cycling"))
        self.cycle_avg: Optional[float] = stored.get("cycle_avg")
        # Runs seen from start to end, per day: [day, runs, of those under 10 minutes]
        self.run_days: list[list[int]] = stored.get("run_days", [])
        # Days on which a stretch of a too cold return was counted.
        self.cold_return_days: list[int] = stored.get("cold_return_days", [])
        self._running_since: Optional[float] = None
        self._run_watched = False  # no polling gap since the start of the current run
        self._was_running: Optional[bool] = None
        self._cold_since: Optional[float] = None
        self._last_update: Optional[float] = None  # last reading with a compressor value
        self._now = 0.0

    def as_dict(self) -> dict:
        return {
            "cycling": self.cycling.snapshots,
            "cycle_avg": self.cycle_avg,
            "run_days": self.run_days,
            "cold_return_days": self.cold_return_days,
        }

    @property
    def starts_per_day(self) -> Optional[float]:
        return _rate(self.cycling.deltas(self._now))

    @property
    def starts_per_day_display(self) -> Optional[float]:
        return _rate(self.cycling.deltas(self._now, MIN_DISPLAY_DAYS))

    def _in_window(self, day: int) -> bool:
        return 0 <= int(self._now // DAY) - day < WINDOW_DAYS

    @property
    def run_count(self) -> int:
        """Compressor runs seen from start to end within the last WINDOW_DAYS days."""
        return sum(runs for day, runs, _ in self.run_days if self._in_window(day))

    @property
    def short_run_count(self) -> int:
        """Those of them that lasted less than 10 minutes."""
        return sum(short for day, _, short in self.run_days if self._in_window(day))

    @property
    def short_run_share(self) -> Optional[float]:
        """Share of the short runs in all runs, in %; None before the first run."""
        runs = self.run_count
        return round(100.0 * self.short_run_count / runs, 1) if runs else None

    @property
    def cold_return_day_count(self) -> int:
        return sum(1 for day in self.cold_return_days if self._in_window(day))

    def update(self, wp: dict, now: float) -> None:
        self._now = now
        self.cycling.update(now, _number(wp.get("L_activation_count")))
        self.run_days = [entry for entry in self.run_days if self._in_window(entry[0])]
        self.cold_return_days = [day for day in self.cold_return_days if self._in_window(day)]
        compressor = _number(wp.get("L_compressor_act"))
        if compressor is None:
            self._cold_since = None
            return
        previous, self._last_update = self._last_update, now
        gap = previous is None or not 0 < now - previous <= WP_MAX_GAP_SECONDS
        running = compressor > 0
        if running and self._was_running is False:
            self._running_since = now
            self._run_watched = not gap  # after a gap the start lies somewhere in it
        elif running and gap:
            self._run_watched = False
        elif not running and self._running_since is not None:
            seconds = now - self._running_since
            self._running_since = None
            if 0 < seconds <= MAX_CYCLE_SECONDS:
                minutes = seconds / 60.0
                self.cycle_avg = round(
                    minutes
                    if self.cycle_avg is None
                    else self.cycle_avg + IGNITION_AVG_ALPHA * (minutes - self.cycle_avg),
                    1,
                )
                if self._run_watched and not gap:
                    self._count_run(seconds, now)
        self._was_running = running
        self._track_return(wp, running, gap, now)

    def _count_run(self, seconds: float, now: float) -> None:
        today = int(now // DAY)
        if not self.run_days or self.run_days[-1][0] != today:
            self.run_days.append([today, 0, 0])
        self.run_days[-1][1] += 1
        if seconds < WP_SHORT_RUN_SECONDS:
            self.run_days[-1][2] += 1

    def _track_return(self, wp: dict, running: bool, gap: bool, now: float) -> None:
        """Note the days on which the return stayed below its minimum while heating.

        The GreenFOX data sheet asks for a return of at least 20 °C; below it
        the controller ends up with message 1023. Only judged on responses with
        metadata, with the compressor running and while heating: the flow is
        warmer than the return (it is the other way round while cooling or
        defrosting) and there is no cooling output. A stretch ends with a
        warmer reading, the compressor off, a missing reading or a polling gap.

        A stretch counts once, for the day (UTC) on which it reached two
        hours, wherever midnight falls in it. One that goes on counts again
        each time it has lasted a further 24 hours, so a return that is cold
        for days still adds up to three. The start of a stretch is not stored:
        after a restart of Home Assistant it has to last two hours anew.
        """
        raw, raw_flow = wp.get("L_temp_return_is"), wp.get("L_temp_flow_is")
        temperature = _number(raw) if _has_metadata(raw) else None
        flow = _number(raw_flow) if _has_metadata(raw_flow) else None
        cold = (
            running
            and temperature is not None
            and flow is not None
            and flow > temperature
            and (_number(wp.get("L_temp_cooler")) or 0.0) < WP_COOLING_MIN_W
            and 0 < temperature < WP_RETURN_MIN_C  # 0 and below is no water temperature
        )
        if not cold:
            self._cold_since = None
            return
        if gap or self._cold_since is None:
            self._cold_since = now
            return
        reached = self._cold_since + WP_RETURN_COLD_SECONDS
        if now < reached:
            return
        counted = reached + (now - reached) // DAY * DAY  # the latest full 24 hours after `reached`
        day = int(counted // DAY)
        if day not in self.cold_return_days:
            self.cold_return_days.append(day)

    def findings(self) -> list[dict]:
        return self._cycling_findings() + self._return_findings()

    def _return_findings(self) -> list[dict]:
        days = self.cold_return_day_count
        if days < WP_RETURN_COLD_DAYS:
            return []
        return [_finding(HEAT_PUMP_RETURN_COLD, STATUS_NOTICE, days, experimental=True)]

    def _cycling_findings(self) -> list[dict]:
        starts, runtime = self.starts_per_day, self.cycle_avg
        status = None
        if (starts or 0) > WP_STARTS_INEFFICIENT or (
            runtime is not None and runtime < WP_RUNTIME_INEFFICIENT_MIN
        ):
            status = STATUS_INEFFICIENT
        elif (starts or 0) > WP_STARTS_NOTICE or (
            runtime is not None and runtime < WP_RUNTIME_NOTICE_MIN
        ):
            status = STATUS_NOTICE
        if not status:
            return []
        parts = [f"{starts:.1f}/d"] if starts is not None else []
        if runtime is not None:
            parts.append(f"{runtime:.0f} min/run")
        return [_finding(HEAT_PUMP_SHORT_CYCLING, status, ", ".join(parts), experimental=True)]


class SolarHealth:
    """Solar circuit (`sk1`, ...): a pump that has not run for two weeks. Experimental.

    Counts the time the circuit was watched without its pump running, from
    March to October. Time without readings is not counted (nobody saw whether
    the pump ran), and after more than a day without readings the count starts
    anew. A circuit that is switched off, or has no pump or collector reading,
    is not judged. Time with the collector in stagnation is not counted: a full
    store keeps the pump off. The pump state needs no scaling, so bare values
    will do; a bare collector temperature is in tenths of a degree.
    """

    def __init__(self, stored: Optional[dict] = None) -> None:
        stored = stored or {}
        self.idle_seconds: float = stored.get("idle_seconds", 0.0)
        # Persisted, so the time Home Assistant was down is seen as the gap it is.
        self._last_update: Optional[float] = stored.get("last_update")
        self._stagnated: Optional[float] = None  # last reading with a stagnating collector

    def as_dict(self) -> dict:
        return {"idle_seconds": self.idle_seconds, "last_update": self._last_update}

    @staticmethod
    def in_season(now: float) -> bool:
        """March to October, by the UTC date like every other day count here."""
        return datetime.fromtimestamp(now, timezone.utc).month in SOLAR_SEASON_MONTHS

    @property
    def idle_days(self) -> int:
        return int(self.idle_seconds // DAY)

    @property
    def judged(self) -> bool:
        """The last reading was one the check can work with (switched on, in season)."""
        return self._last_update is not None

    def update(self, sk: dict, now: float) -> None:
        pump = _number(sk.get("L_pump"))
        collector = _number(sk.get("L_koll_temp"))
        if collector is not None and not _has_metadata(sk.get("L_koll_temp")):
            collector *= 0.1  # bare values are raw tenths
        judged = (
            pump is not None
            and collector is not None
            and _is_on(sk.get("mode")) is not False
            and self.in_season(now)
        )
        if not judged:
            self.idle_seconds, self._last_update = 0.0, None
            return
        previous, self._last_update = self._last_update, now
        if pump > 0:
            self.idle_seconds = 0.0
            return
        if collector >= SOLAR_STAGNATION_C:
            self._stagnated = now
        if previous is None or 0 <= now - (self._stagnated or -DAY * 2) < SOLAR_STAGNATION_HOLD_SECONDS:
            return  # stagnation: a full store keeps the pump off, that day is not counted
        gap = now - previous
        if not 0 <= gap <= SOLAR_RESTART_GAP_SECONDS:
            self.idle_seconds = 0.0
        elif gap <= SOLAR_MAX_SAMPLE_SECONDS:
            self.idle_seconds += gap

    def findings(self) -> list[dict]:
        if self.idle_seconds < SOLAR_IDLE_DAYS * DAY:
            return []
        return [_finding(SOLAR_IDLE, STATUS_NOTICE, self.idle_days, experimental=True)]


class MessageLog:
    """Persistent log of boiler messages and fault states, with dedup."""

    def __init__(self, stored: Optional[dict] = None) -> None:
        stored = stored or {}
        self.history: list[dict] = stored.get("history", [])
        self.count: int = stored.get("count", 0)
        self._seen: list[str] = stored.get("seen", [])
        self.active: list[dict] = []
        # Heaters in fault at the last update; persisted so a restart during a
        # fault does not log it a second time.
        self._faulted: set[str] = set(stored.get("faulted", []))

    def as_dict(self) -> dict:
        return {
            "history": self.history,
            "count": self.count,
            "seen": self._seen,
            "faulted": sorted(self._faulted),
        }

    @property
    def last(self) -> Optional[dict]:
        return self.history[0] if self.history else None

    def update(
        self, errors: Any, heaters: dict[str, HeaterHealth], state_texts: dict[str, str], now_iso: str
    ) -> list[dict]:
        """Record new boiler messages and fault transitions; return the new entries."""
        new: list[dict] = []
        self.active = []
        if isinstance(errors, dict):
            for key in sorted(errors):
                message = parse_message(errors[key])
                if not message:
                    continue
                self.active.append(message)
                seen_key = f"{message['time']}|{message['code']}|{message['text']}"
                if seen_key not in self._seen:
                    self._remember(seen_key)
                    new.append({**message, "source": "boiler", "logged": now_iso})

        for name, heater in heaters.items():
            faulted = STATE_FAULT in heater.states
            if faulted and name not in self._faulted:
                new.append(
                    {"time": now_iso, "text": state_texts.get(name) or "Störung", "code": None,
                     "source": name, "logged": now_iso}
                )
            (self._faulted.add if faulted else self._faulted.discard)(name)

        for entry in new:
            self.history.insert(0, entry)
        del self.history[HISTORY_SIZE:]
        self.count += len(new)
        return new

    def findings(self) -> list[dict]:
        return [_finding(BOILER_MESSAGE, STATUS_WARNING, m["text"], message_code=m["code"]) for m in self.active]

    def _remember(self, key: str) -> None:
        self._seen.append(key)
        del self._seen[:-SEEN_KEYS_SIZE]


def overall_status(findings: list[dict], learning: bool) -> str:
    if not findings:
        return STATUS_LEARNING if learning else STATUS_OK
    return max((f["status"] for f in findings), key=STATUS_OPTIONS.index)


def is_problem(status: str) -> bool:
    return STATUS_OPTIONS.index(status) >= STATUS_OPTIONS.index(PROBLEM_FROM)


class Diagnosis:
    """All checks of one installation; plain Python, fed with API responses."""

    def __init__(self, stored: Optional[dict] = None, language: str = "en") -> None:
        stored = stored or {}
        language = (language or "en").split("-")[0]
        self.language = language if language in MESSAGES else "en"
        self.messages = MessageLog(stored.get("messages"))
        self.heaters = {n: HeaterHealth(d) for n, d in stored.get("heaters", {}).items()}
        self.heat_pumps = {n: HeatPumpHealth(d) for n, d in stored.get("heat_pumps", {}).items()}
        self.ambient = AmbientHealth(stored.get("ambient"))
        self.solar = {n: SolarHealth(d) for n, d in stored.get("solar", {}).items()}
        self.circuits: dict[str, CircuitHealth] = {}
        self.curves = {n: CurveHealth(d) for n, d in stored.get("curves", {}).items()}
        self.has_ambient = False
        self._state_texts: dict[str, str] = {}
        self.daily_logs = {n: DailyLogHealth(d) for n, d in stored.get("daily_logs", {}).items()}
        self._announced: set[str] = set(stored.get("announced", []))

    def add_daily_log(self, text: Any, today: Optional[str] = None) -> bool:
        """Take in the boiler's log of a day; False if the text is no such log.

        A log dated after `today` (ISO date) is not taken: the clock of the
        Touch is ahead, and a day from the future would hide every real one.
        """
        parsed = daily_log.parse(text)
        if parsed is None:
            return False
        columns, rows = parsed
        found = False
        for name in daily_log.boilers(columns):
            summary = daily_log.summarize(columns, rows, name)
            if summary is not None and (today is None or summary["date"] <= today):
                self.daily_logs.setdefault(name, DailyLogHealth()).add(summary)
                found = True
        return found

    def as_dict(self) -> dict:
        return {
            "messages": self.messages.as_dict(),
            "heaters": {n: h.as_dict() for n, h in self.heaters.items()},
            "heat_pumps": {n: h.as_dict() for n, h in self.heat_pumps.items()},
            "ambient": self.ambient.as_dict(),
            "curves": {n: c.as_dict() for n, c in self.curves.items()},
            "daily_logs": {n: log.as_dict() for n, log in self.daily_logs.items()},
            "solar": {n: s.as_dict() for n, s in self.solar.items()},
            "announced": sorted(self._announced),
        }

    def heater(self, name: str) -> HeaterHealth:
        return self.heaters.setdefault(name, HeaterHealth())

    def heat_pump(self, name: str) -> HeatPumpHealth:
        return self.heat_pumps.setdefault(name, HeatPumpHealth())

    def curve(self, name: str) -> CurveHealth:
        return self.curves.setdefault(name, CurveHealth())

    def update(self, data: dict, now: float, now_iso: str) -> tuple[list[dict], list[dict]]:
        """Feed one API response; return (new messages, finding changes)."""
        system = data.get("system")
        ambient = _number(system.get("L_ambient")) if isinstance(system, dict) else None
        source = source_temperature(data)
        feeding = sole_source(data)
        for name, values in data.items():
            if not isinstance(values, dict):
                continue
            if re.fullmatch(r"pe\d+", name):
                self.heater(name).update(values, now)
                self._state_texts[name] = " ".join(str(get_api_value(values.get("L_statetext")) or "").split())
            elif re.fullmatch(r"hk\d+", name):
                self.circuits.setdefault(name, CircuitHealth()).update(values, now, feeding)
                if has_curve_inputs(values, system):
                    self.curve(name).update(values, ambient, source, now)
            elif re.fullmatch(r"wp\d+", name):
                self.heat_pump(name).update(values, now)
            elif re.fullmatch(r"sk\d+", name):
                self.solar.setdefault(name, SolarHealth()).update(values, now)
            elif name == "system":
                # Firmware without metadata reports L_ambient in tenths with nothing saying so:
                # a rise of 0.6 K would read as 6 K, so it gets neither check nor range.
                self.has_ambient = _has_metadata(values.get("L_ambient"))
                if self.has_ambient:
                    self.ambient.update(values, now)
        if data:  # a circuit that is gone from the response takes its finding with it
            self.solar = {n: s for n, s in self.solar.items() if isinstance(data.get(n), dict)}

        try:
            today = datetime.fromisoformat(now_iso).date()
        except (TypeError, ValueError):
            today = None
        for log in self.daily_logs.values():
            if today is not None:
                log.set_today(today)

        new_messages = self.messages.update(data.get("error"), self.heaters, self._state_texts, now_iso)
        return new_messages, self._finding_changes()

    def findings(self) -> list[dict]:
        found = [dict(f, component="error") for f in self.messages.findings()]
        for name, heater in self.heaters.items():
            found += [dict(f, component=name) for f in heater.findings(self._state_texts.get(name, ""))]
        for name, circuit in self.circuits.items():
            found += [dict(f, component=name) for f in circuit.findings()]
        for name, pump in self.heat_pumps.items():
            found += [dict(f, component=name) for f in pump.findings()]
        # Only when no circuit of the installation ran: a second store on the
        # same collector can go without heat for weeks while the first takes it all.
        # A circuit that is not judged (switched off) has no say in that.
        if all(solar.findings() for solar in self.solar.values() if solar.judged):
            for name, solar in self.solar.items():
                found += [dict(f, component=name) for f in solar.findings()]
        if self.has_ambient:
            found += [dict(f, component="system") for f in self.ambient.findings()]
        for name, log in self.daily_logs.items():
            found += [dict(f, component=name) for f in log.findings()]
        texts = MESSAGES[self.language]
        for f in found:
            f["message"] = self._flow_message(f) or texts[f["code"]].format(value=f["value"])
            if f["code"] == BOILER_MESSAGE and f["component"] == "error":
                f["advice"] = self.advice(f.get("message_code"), f["value"])
                if f["advice"]:
                    f["message"] = f"{f['message']} - {f['advice']}"
        found.sort(key=lambda f: STATUS_OPTIONS.index(f["status"]), reverse=True)
        return found

    def advice(self, code: Optional[int], text: str = "") -> Optional[str]:
        """What a boiler message with this number means and what to check (`fault_codes`)."""
        return explain(code, self.language, text, heat_pump=bool(self.heat_pumps))

    def _flow_message(self, finding: dict) -> Optional[str]:
        """Text of a flow below its set point that names the cause, where one was found."""
        if finding["code"] != FLOW_TEMPERATURE_LOW or not finding.get("cause"):
            return None
        kind = (finding.get("source_component") or "").rstrip("0123456789")
        origin = SOURCE_NAMES[self.language].get(kind)
        if origin is None:
            return None
        text = FLOW_CAUSE_MESSAGES[self.language][finding["cause"]]
        return text.format(value=finding["value"], source=finding["source"], origin=origin)

    @property
    def status(self) -> str:
        return overall_status(self.findings(), any(h.learning for h in self.heaters.values()))

    def _finding_changes(self) -> list[dict]:
        """Findings that appeared or cleared since the last update."""
        current = {f"{f['component']}|{f['code']}": f for f in self.findings()}
        changes = [dict(f, active=True) for key, f in current.items() if key not in self._announced]
        for key in self._announced - current.keys():
            component, code = key.split("|", 1)
            changes.append({"component": component, "code": code, "active": False})
        self._announced = set(current)
        return changes


def notification_for(
    change: dict, hub_name: str, language: str, entry_id: str
) -> Optional[tuple[str, str, str]]:
    """(notification_id, title, message) for a finding that appeared, else None.

    The id is fixed per component and code, so a finding that clears and comes
    back replaces its notification instead of stacking a second one. Boiler-log
    findings share one key for all messages, so those are notified per message
    by `message_notification` instead.
    """
    if not change.get("active") or change["component"] == "error":
        return None
    titles = NOTIFICATION_TITLES.get(language, NOTIFICATION_TITLES["en"])
    return (
        f"{DOMAIN}_{entry_id}_{change['component']}_{change['code']}",
        f"{hub_name}: {titles.get(change['code'], change['code'])}",
        change["message"],
    )


def message_notification(
    entry: dict, hub_name: str, language: str, entry_id: str
) -> Optional[tuple[str, str, str]]:
    """(notification_id, title, message) for a new boiler-log message, else None.

    Fault entries are skipped: the fault finding already announces them.
    """
    if entry.get("source") != "boiler":
        return None
    title = NOTIFICATION_TITLES.get(language, NOTIFICATION_TITLES["en"])[BOILER_MESSAGE]
    code = entry.get("code")
    advice = entry.get("advice")
    return (
        f"{DOMAIN}_{entry_id}_message_{code if code is not None else 'none'}",
        f"{hub_name}: {title}{f' {code}' if code is not None else ''}",
        f"{entry['text']}\n\n{advice}" if advice else entry["text"],
    )


class DiagnosisMonitor:
    """Feeds hub updates into `Diagnosis`, persists it and fires events."""

    def __init__(self, hass, hub, entry_id: str, hub_name: str, notify: bool = True) -> None:
        from homeassistant.helpers.storage import Store

        self._hass = hass
        self._hub = hub
        self._hub_name = hub_name
        self._notify = notify
        self._entry_id = entry_id
        self._store = Store(hass, STORAGE_VERSION, f"{DOMAIN}.diagnosis.{entry_id}")
        self.diagnosis = Diagnosis(language=hass.config.language)
        self._last_save = 0.0
        self._history_task = None
        self._curve_history_task = None
        self._history_ready = False  # set once the entities exist (async_load_history)
        # Daily log: fetched once a day, only on a started monitor.
        self._log_enabled = False
        self._log_unsupported = False  # this Touch answered with its help page and has no log file either
        self._log_done_day: Optional[str] = None
        self._log_attempt_day: Optional[str] = None
        self._log_attempts = 0
        self._log_last_attempt = 0.0
        self._log_retry_seconds = LOG_RETRY_SECONDS
        self._log_old_days = 0  # answers of today that were an older day
        self._log_task = None

    async def async_start(self) -> None:
        stored = await self._store.async_load()
        self.diagnosis = Diagnosis(stored, self._hass.config.language)
        self._log_enabled = True
        self._hub.async_add_pellematic_sensor(self._handle_update)
        if self._hub.data:
            self._handle_update()  # the hub pre-fetched: no need to wait a poll

    async def async_stop(self) -> None:
        self._hub.async_remove_pellematic_sensor(self._handle_update)
        for task in (self._history_task, self._curve_history_task, self._log_task):
            if task and not task.done():
                task.cancel()
        await self._store.async_save(self.diagnosis.as_dict())

    def maintenance_done(self, heater: str) -> None:
        from homeassistant.util import dt as dt_util

        self.diagnosis.heater(heater).maintenance_done(dt_util.utcnow().timestamp())
        self._save_soon()

    def _save_soon(self) -> None:
        self._last_save = time.monotonic()
        self._store.async_delay_save(self.diagnosis.as_dict, 1)

    def _handle_update(self) -> None:
        from homeassistant.components import persistent_notification
        from homeassistant.util import dt as dt_util

        now = dt_util.utcnow()
        messages, changes = self.diagnosis.update(
            self._hub.data or {}, now.timestamp(), dt_util.as_local(now).isoformat()
        )
        notifications = []
        for entry in messages:
            _LOGGER.warning("Ökofen %s: %s", self._hub_name, entry["text"])
            # A copy: the log keeps the entry as the boiler sent it, the advice
            # follows the language and the table of the running version.
            entry = dict(entry, advice=self.diagnosis.advice(entry.get("code"), entry["text"]))
            self._hass.bus.async_fire(EVENT_MESSAGE, {"hub": self._hub_name, **entry})
            notifications.append(
                message_notification(entry, self._hub_name, self.diagnosis.language, self._entry_id)
            )
        for change in changes:
            self._hass.bus.async_fire(EVENT_FINDING, {"hub": self._hub_name, **change})
            notifications.append(
                notification_for(change, self._hub_name, self.diagnosis.language, self._entry_id)
            )
        if self._notify:
            for notification in filter(None, notifications):
                notification_id, title, message = notification
                persistent_notification.async_create(self._hass, message, title, notification_id)
        if messages or changes or time.monotonic() - self._last_save >= SAVE_INTERVAL_SECONDS:
            self._save_soon()
        self._seed_curves_if_needed()
        self._fetch_log_if_due(dt_util.as_local(now))

    def _fetch_log_if_due(self, local_now: datetime) -> None:
        """Ask the boiler for yesterday's log once a day.

        A log already held for yesterday is not asked for again after a
        restart. A failed request is repeated after a quarter of an hour, three
        times a day at most. A Touch that answers with its help page is asked
        for the file on its web server instead (`_fetch_log_file`); one that
        has neither is left alone until the next start.
        """
        if not self._log_enabled or self._log_unsupported or (self._log_task and not self._log_task.done()):
            return
        today = local_now.date()
        if self._log_attempt_day != today.isoformat():
            self._log_attempt_day, self._log_attempts = today.isoformat(), 0
            self._log_retry_seconds, self._log_old_days = LOG_RETRY_SECONDS, 0
        yesterday = (today - timedelta(days=1)).isoformat()
        have = [
            log.latest["date"]
            for log in self.diagnosis.daily_logs.values()
            if log.latest and log.latest["date"] <= today.isoformat()
        ]
        if (
            self._log_done_day == today.isoformat()
            or (have and max(have) >= yesterday)  # one file holds every boiler
            or local_now.hour * 60 + local_now.minute < LOG_FETCH_AFTER_MINUTES
            or self._log_attempts >= LOG_MAX_ATTEMPTS
            or time.monotonic() - self._log_last_attempt < self._log_retry_seconds and self._log_attempts
        ):
            return
        self._log_attempts += 1
        self._log_last_attempt = time.monotonic()
        self._log_task = self._hass.async_create_background_task(
            self._async_fetch_log(today.isoformat()), f"{DOMAIN} diagnosis daily log"
        )

    async def _fetch_log_file(self, today: str) -> Optional[str]:
        """Yesterday's log from the Touch's web server, for firmware without `log_yesterday`.

        `None` if there is none. A definite answer that there is no such file
        here - a redirect (V4.02b sends the path to my.oekofen.info), an answer
        that is no log, no host in the URL, an answer too large - leaves the
        Touch alone until the next start, like one without any log. Anything
        else (timeout, refused connection, a 404 because the Touch was off
        yesterday) counts as a failed attempt and is retried like one.
        """
        definite = False
        try:
            day = datetime.fromisoformat(today).date() - timedelta(days=1)
            text = await self._hub.fetch_daily_log_file(day)
            if daily_log.parse(text) is not None:
                return text
            reason, definite = "the answer is no log", True
        except urllib.error.HTTPError as err:
            reason, definite = f"HTTP {err.code}", 300 <= err.code < 400
        except ValueError as err:
            reason, definite = str(err), True
        except Exception as err:  # noqa: BLE001 - the log is a bonus, the poll goes on
            reason = type(err).__name__
        if definite:
            _LOGGER.debug("Ökofen %s: this Touch has no daily log (%s)", self._hub_name, reason)
            self._log_unsupported = True
        else:
            _LOGGER.debug("Ökofen %s: log file of yesterday not available (%s)", self._hub_name, reason)
        return None

    async def _async_fetch_log(self, today: str) -> None:
        try:
            text = await self._hub.fetch_daily_log()
        except ValueError:
            # Larger than any day's log: asking again today will not change it.
            _LOGGER.debug("Ökofen %s: daily log too large", self._hub_name)
            self._log_done_day = today
            return
        except Exception:  # noqa: BLE001 - the log is a bonus, the poll goes on
            _LOGGER.debug("Ökofen %s: daily log not available", self._hub_name, exc_info=True)
            return
        if is_api_usage_page(text):
            text = await self._fetch_log_file(today)
            if text is None:
                return
        first = not self.diagnosis.daily_logs
        try:
            understood = self.diagnosis.add_daily_log(text, today)
        except Exception:  # noqa: BLE001 - a log this version cannot digest must not end the task with a traceback
            _LOGGER.debug("Ökofen %s: daily log could not be read", self._hub_name, exc_info=True)
            understood = False
        if not understood:
            # An answer, but no log this version can use: asking again today will not change it.
            _LOGGER.debug("Ökofen %s: daily log not understood", self._hub_name)
            self._log_done_day = today
            return
        yesterday = (datetime.fromisoformat(today).date() - timedelta(days=1)).isoformat()
        newest = max(log.latest["date"] for log in self.diagnosis.daily_logs.values() if log.latest)
        if newest >= yesterday or self._log_old_days:
            self._log_done_day = today
        else:
            # The boiler's clock is behind and it handed out an older day: ask
            # once more in two hours, then leave it for today.
            self._log_old_days += 1
            self._log_retry_seconds = LOG_OLD_DAY_RETRY_SECONDS
        self._save_soon()
        self._hub.async_notify_listeners()
        if first:
            # The entities of the log are created at setup, once a log is there.
            # Not at once: the new hub polls right away, inside the Touch's waiting time.
            self._hass.loop.call_later(
                LOG_RELOAD_DELAY_SECONDS, self._hass.config_entries.async_schedule_reload, self._entry_id
            )

    def _seed_curves_if_needed(self) -> None:
        """Start the curve seeding for circuits that showed up after setup (boiler was unreachable)."""
        if not self._history_ready or (self._curve_history_task and not self._curve_history_task.done()):
            return
        if any(not curve.history_checked for curve in self.diagnosis.curves.values()):
            self._curve_history_task = self._hass.async_create_background_task(
                self._async_seed_curves_from_history(), f"{DOMAIN} diagnosis curve history"
            )


    def async_load_history(self) -> None:
        """Seed the flue-gas baseline and the heating curves from the recorder once the entities exist."""
        self._history_task = self._hass.async_create_background_task(
            self._async_seed_from_history(), f"{DOMAIN} diagnosis history"
        )
        self._history_ready = True
        self._seed_curves_if_needed()

    async def _async_seed_curves_from_history(self) -> None:
        """Give each heating circuit its curve at once, from the hourly statistics.

        Once per circuit: after this the curve lives on what the hub delivers,
        and replaying the same weeks again would count them twice.
        """
        curves = {name: curve for name, curve in self.diagnosis.curves.items() if not curve.history_checked}
        if not curves:
            return
        try:
            await self._async_read_curve_history(curves)
        except Exception:  # noqa: BLE001 - history is a bonus, live learning still works
            _LOGGER.debug("Ökofen %s: no heating-curve history available", self._hub_name, exc_info=True)
        # Not reached when the task is cancelled (unload, restart): the next start tries again.
        for curve in curves.values():
            curve.history_checked = True
        self._save_soon()
        self._hub.async_notify_listeners()

    async def _async_read_curve_history(self, curves: dict) -> None:
        if "recorder" not in self._hass.config.components:
            return
        from datetime import timedelta

        from homeassistant.components.recorder import get_instance
        from homeassistant.components.recorder.statistics import statistics_during_period
        from homeassistant.helpers import entity_registry as er
        from homeassistant.util import dt as dt_util

        registry = er.async_get(self._hass)
        prefix = self._hub_name.lower()
        data = self._hub.data or {}

        def entity_id(component: str, key: str) -> Optional[str]:
            return registry.async_get_entity_id("sensor", DOMAIN, f"{prefix}_{component}_{key}")

        def components(kind: str) -> list[str]:
            return [n for n, v in data.items() if isinstance(v, dict) and re.fullmatch(rf"{kind}\d+", n)]

        # Same choice as source_temperature(): buffers if there are any.
        if components("pu"):
            source_ids = [entity_id(name, "L_tpo_act") for name in components("pu")]
        else:
            source_ids = [entity_id(name, "L_temp_act") for name in components("pe")]
            source_ids += [entity_id(name, "L_temp_flow_is") for name in components("wp")]
        sources_known = all(source_ids)
        ambient_id = entity_id("system", "L_ambient")

        recorder = get_instance(self._hass)
        await recorder.async_db_ready
        now = dt_util.utcnow()
        for name, curve in curves.items():
            ids = {
                "ambient": ambient_id,
                "room_set": entity_id(name, "L_roomtemp_set"),
                "flow_set": entity_id(name, "L_flowtemp_set"),
                "flow_act": entity_id(name, "L_flowtemp_act"),
            }
            if not all(ids.values()):
                continue
            room_id = entity_id(name, "L_roomtemp_act")
            if room_id:
                ids["room_act"] = room_id
            wanted = set(ids.values()) | ({i for i in source_ids} if sources_known else set())
            stats = await recorder.async_add_executor_job(
                statistics_during_period, self._hass, now - timedelta(days=CURVE_HISTORY_DAYS),
                now, wanted, "hour", None, {"mean", "min"},
            )

            def rows(statistic_id: str, kind: str = "mean") -> list[tuple[float, float]]:
                return [
                    (row["start"], row[kind])
                    for row in stats.get(statistic_id, [])
                    if row.get(kind) is not None
                ]

            history = {key: rows(statistic_id) for key, statistic_id in ids.items()}
            history["flow_set_min"] = rows(ids["flow_set"], "min")
            if sources_known and source_ids:
                # The coolest source of each hour, and only hours every source reported.
                per_source = [dict(rows(statistic_id)) for statistic_id in source_ids]
                history["source"] = [
                    (start, min(series[start] for series in per_source))
                    for start in per_source[0]
                    if all(start in series for series in per_source)
                ]
            hours = seed_curve_from_history(curve, history)
            if hours:
                _LOGGER.info(
                    "Ökofen %s %s: heating curve seeded from %d hours of history",
                    self._hub_name, name, hours,
                )

    async def _async_seed_from_history(self) -> None:
        """Take the flue-gas baseline from the recorder's long-term statistics."""
        heaters = {
            name: heater
            for name, heater in self.diagnosis.heaters.items()
            if heater.has_flue_gas and not heater.history_checked
        }
        if not heaters or "recorder" not in self._hass.config.components:
            return
        from datetime import timedelta

        from homeassistant.components.recorder import get_instance
        from homeassistant.components.recorder.statistics import statistics_during_period
        from homeassistant.helpers import entity_registry as er
        from homeassistant.util import dt as dt_util

        registry = er.async_get(self._hass)
        prefix = self._hub_name.lower()

        def entity_id(heater: str, key: str) -> Optional[str]:
            return registry.async_get_entity_id("sensor", DOMAIN, f"{prefix}_{heater}_{key}")

        try:
            recorder = get_instance(self._hass)
            await recorder.async_db_ready
            now = dt_util.utcnow()
            for name, heater in heaters.items():
                fan_id, modulation_id = entity_id(name, "L_fluegas"), entity_id(name, "L_modulation")
                if not fan_id or not modulation_id:
                    continue
                stats = await recorder.async_add_executor_job(
                    statistics_during_period, self._hass, now - timedelta(days=HISTORY_DAYS),
                    now, {fan_id, modulation_id}, "hour", None, {"mean"},
                )

                def rows(statistic_id: str) -> list[tuple[float, float]]:
                    return [
                        (row["start"], row["mean"])
                        for row in stats.get(statistic_id, [])
                        if row.get("mean") is not None
                    ]

                result = baseline_from_history(rows(fan_id), rows(modulation_id), now.timestamp())
                if result is None:
                    continue
                baseline, recent, hours = result
                if heater.seed_from_history(baseline, recent):
                    _LOGGER.info(
                        "Ökofen %s %s: flue-gas baseline %.1f %% from %d full-load hours of history",
                        self._hub_name, name, baseline, hours,
                    )
                self._save_soon()
        except Exception:  # noqa: BLE001 - history is a bonus, live learning still works
            _LOGGER.debug("Ökofen %s: no flue-gas history available", self._hub_name, exc_info=True)
            return
        self._hub.async_notify_listeners()


def utc_iso(timestamp: Optional[float]) -> Optional[str]:
    if timestamp is None:
        return None
    return datetime.fromtimestamp(timestamp, timezone.utc).isoformat()
