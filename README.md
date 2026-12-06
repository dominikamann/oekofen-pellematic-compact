# Ökofen Pellematic Integration for Home Assistant

[![HACS Default](https://img.shields.io/badge/HACS-Default-41BDF5.svg?style=flat-square)](https://github.com/hacs/integration)
[![GitHub release](https://img.shields.io/github/v/release/dominikamann/oekofen-pellematic-compact?style=flat-square)](https://github.com/dominikamann/oekofen-pellematic-compact/releases)
[![Since](https://img.shields.io/badge/since-2022-8A2BE2.svg?style=flat-square)](https://github.com/dominikamann/oekofen-pellematic-compact/commit/0aa1ab7c30a2fa58399ab335612a8fba13ac6f74)
[![Tests](https://img.shields.io/github/actions/workflow/status/dominikamann/oekofen-pellematic-compact/tests.yml?branch=main&label=tests&style=flat-square)](https://github.com/dominikamann/oekofen-pellematic-compact/actions/workflows/tests.yml)
[![hassfest](https://img.shields.io/github/actions/workflow/status/dominikamann/oekofen-pellematic-compact/hassfest%20Action.yml?branch=main&label=hassfest&style=flat-square)](https://github.com/dominikamann/oekofen-pellematic-compact/actions/workflows/hassfest%20Action.yml)
[![Commit activity](https://img.shields.io/github/commit-activity/y/dominikamann/oekofen-pellematic-compact?color=brightgreen&label=commits&style=flat-square)](https://github.com/dominikamann/oekofen-pellematic-compact/commits/main)
[![License](https://img.shields.io/badge/license-Apache%202.0-blue.svg?style=flat-square)](LICENSE)
[![Sponsor](https://img.shields.io/badge/support-me-ff5e5b?style=flat-square&logo=ko-fi)](https://github.com/sponsors/dominikamann)

A community integration that brings your **Ökofen Pellematic** pellet heater (and Ökofen heat
pumps) into **Home Assistant** - through Ökofen's official local JSON interface. No cloud, no extra
hardware.

- 🚀 **Automatic entity discovery** - every value your heater reports becomes an entity: boiler, heating circuits, hot water, buffer, solar, heat pump, Smart PV
- 🎛️ **Control** - operating modes, set points and heating circuits as selects, numbers and climate entities
- 🩺 **Diagnostics & Predictive Warnings** - detects fouling, due maintenance, ignition problems, short cycling and more *before* the heater fails, with entities and events made for automations ([details](#-diagnostics--predictive-warnings))
- 📊 **Dashboard example** - a ready-made view with heating curve, flow check, pellet range and diagnostics ([details](#-dashboard-example))
- 🌍 **Multilingual** - entity names in German, English and French
- ✨ **More values** - about 90 extra values (heating curve, burner settings, ash level) with no firmware change ([details](#more-values-heating-curve-burner-settings-ash-level))

> This is a community project. It uses the JSON interface Ökofen provides, but it is not developed or supported by Ökofen.

![grafik](https://github.com/user-attachments/assets/2800924e-7eef-47db-b73c-383a5b483a47)

![grafik](https://github.com/user-attachments/assets/eba66675-940d-4799-b475-afbf0e70f34d)

## Contents

- [Installation](#installation)
- [Enable the JSON interface](#enable-the-json-interface)
- [Configuration](#configuration)
- [Diagnostics & Predictive Warnings](#-diagnostics--predictive-warnings)
- [Dashboard example](#-dashboard-example)
- [More values: heating curve, burner settings, ash level](#more-values-heating-curve-burner-settings-ash-level)
- [Entity names and language](#entity-names-and-language)
- [Changing the URL or password](#changing-the-url-or-password)
- [Tips: derived sensors](#tips-derived-sensors)
- [Support and contributing](#support-and-contributing)

## Installation

**HACS (recommended)**

[![Open your Home Assistant instance and open a repository inside the Home Assistant Community Store.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=dominikamann&repository=oekofen-pellematic-compact&category=integration)

Open the link above, download the integration and restart Home Assistant.

**Manual**

Copy `custom_components/oekofen_pellematic_compact` into the `custom_components` folder of your
Home Assistant configuration and restart Home Assistant.

## Enable the JSON interface

On the heater's touch display: **General settings → Network settings ("IP Config")**, scroll down
and **activate the JSON interface**. Note the URL it shows - `http://<ip>:<port>/<password>/all`.

> **Important:** do not activate the compatibility mode. It is not supported.

![grafik](https://user-images.githubusercontent.com/29973737/211389542-0800d1cf-6df9-45d4-8607-5f90689a8628.png)

## Configuration

**Settings → Devices & services → Add integration → Ökofen Pellematic Compact**, then enter the
JSON interface URL. Character set, API variant and connected components (heating circuits, hot
water, buffer, solar, heat pump, ...) are detected automatically. Entities appear within about a
minute.

If you add hardware later, for example a new heating circuit, call the action
`oekofen_pellematic_compact.rediscover_components` - no need to re-add the integration.

## 🩺 Diagnostics & Predictive Warnings

Your boiler only reports a fault once it gives up. Long before that it starts working around
problems: it spins the flue-gas fan harder as the heat exchanger fouls, it starts twenty times a
day because the buffer settings are off, it heats with a wrong outside temperature because the
sensor sits in the sun. None of that shows up on the touch display.

The diagnostics module watches the values your heater already sends, compares them with learned
normal values and published reference values, and tells you **what is wrong, how urgent it is
and what to check**. Everything runs locally, needs no configuration and only uses the values your
firmware actually delivers.

> **Tested against reality.** Replayed against three winters of one installation's history, the
> module reported *Cleaning due soon* on 9 January 2025, a month before the boiler stopped with a
> fault on 11 February (it had to be taken apart and cleaned). It caught the next fouling on
> 27 December 2025, days before faults started on New Year's Eve, and raised no false alarm in
> three years.

### What it detects

| Check | How | Status when found |
|---|---|---|
| **Fouling / cleaning needed** | Flue-gas fan speed at full load against the learned normal value of your boiler: +15 % *cleaning soon*, +30 % *cleaning due* | `cleaning_soon`, `cleaning_due` |
| **Maintenance due** | Full-load hours since the last maintenance (Ökofen: 1800 h) or one year | `maintenance_due` |
| **Ignition problems** | 3 or more failed ignitions within 7 days | `warning` |
| **Slow ignition** | Ignition takes 50 % longer than the boiler's own reference (worn igniter, dirty burner plate) | `notice` |
| **Short cycling** | Burner starts per day and minutes per start (7-day average). Reference: 1-3 starts a day, about an hour or more per start. Notice from >10 starts or <60 min, inefficient from >15 starts or <30 min | `notice`, `inefficient` |
| **Flow temperature not reached** | A heating circuit stays more than 5 K below its set point for 4 hours with the pump running. Where exactly one buffer (or, without a buffer, one boiler or heat pump) feeds the circuits - a buffer next to a heat pump does not count, the heat pump can feed them directly -, its temperature over the last hours tells where to look: at or above the set point, the heat is lost on the way (mixer, pump, air, or a flow sensor that reads too low); hardly above the flow, the source falls short or the heating curve asks for too much. In between, and where the source is not certain, no cause is named | `warning` |
| **Outside sensor in the sun** | Readings above 45 °C or jumps of more than 6 K within an hour, on 3 days within a month | `notice` |
| **Heat pump cycling** *(experimental)* | Compressor starts per day and minutes per run. Reference: Fraunhofer field test, 90 % of systems below ~15 starts a day; runs under 6-10 min cost efficiency | `notice`, `inefficient` |
| **Boiler messages and faults** | Every message (`error_1` ... `error_5`) and every fault state is logged permanently | `warning`, `fault` |

Checks whose values your firmware does not send are skipped silently.

### Entities

| Entity | Purpose |
|---|---|
| `sensor.<name>_diagnosis` | **The one to use.** Overall status: `ok`, `learning`, `notice`, `inefficient`, `cleaning_soon`, `maintenance_due`, `cleaning_due`, `warning`, `fault` (translated in the UI). Attributes: `summary` (most important finding as a sentence), `messages`, `findings`, `problem` |
| `binary_sensor.<name>_diagnosis_problem` | `on` when you should act (`cleaning_soon` or worse). Perfect for notifications and dashboard badges |
| `sensor.<name>_last_message` / `_message_count` | Permanent log of boiler messages with time, code and the last 20 entries, survives restarts and the recorder purge |
| `sensor.<name>_pe1_flue_gas_index` | Flue-gas fan at full load in % of normal (100 % = clean) |
| `sensor.<name>_pe1_burner_starts_per_day` / `_burner_runtime_per_start` | Cycling figures, 7-day average |
| `sensor.<name>_pe1_ignition_time` | Last ignition in minutes; average, reference and failed ignitions as attributes |
| `sensor.<name>_pe1_full_load_hours_since_maintenance` | Counts towards the next maintenance |
| `button.<name>_pe1_maintenance_done` | **Press it after a cleaning or service.** Resets the maintenance counter and clears a cleaning warning right away |
| `sensor.<name>_wp1_compressor_starts_per_day` / `_compressor_runtime_per_cycle` | Heat pump cycling (experimental) |
| `sensor.<name>_hk1_heating_curve_slope` | Slope of the heating curve as the controller applies it, read back from the set points (experimental). Attributes: `status`, `base_point`, `offset`, `flow_at_0`, `flow_at_minus_10`, `scatter`, `heating_hours`, `outdoor_min` / `outdoor_max`, `configured_slope` where the firmware reports it, and `room_influence` where an Ökofen room sensor moves the set point and its part could be worked out |
| `sensor.<name>_hk1_circuit_type` | `mixed` or `unmixed`; no value while that is not clear yet (experimental) |
| `sensor.<name>_hk1_flow_surplus` | How far the flow temperature sits above its set point on average while heating, in K (experimental) |

All numeric sensors keep long-term statistics, so you can follow the trend over years.

Each finding in the `findings` attribute looks like this:

```yaml
- code: cleaning_soon          # stable, language-independent
  component: pe1               # pe1, hk1, wp1, system, error
  status: cleaning_soon
  value: 116.2
  message: Flue-gas fan at 116.2 % of normal - plan a cleaning   # in your HA language
```

### Notifications

Every new finding shows up as a Home Assistant notification (the bell in the sidebar), e.g.
*Pelletheizung: Cleaning due soon – Flue-gas fan at 115.0 % of normal - plan a cleaning*. This
covers all levels, from a slow ignition to a fault, and boiler messages such as a full ash box.

- A notification stays until you dismiss it, even if the finding has cleared in the meantime.
- If a finding clears and comes back, it replaces its earlier notification instead of adding a second one.
- It is on by default. To switch it off, open the integration, choose **Reconfigure** and untick
  *Show diagnosis findings as Home Assistant notifications*. If you only change this switch, the
  heater does not need to be reachable.
- The events below are not affected: if you send yourself push notifications with your own
  automation, it keeps working. If that automation also creates a persistent notification, remove
  that step to avoid seeing each finding twice.

### Automations

Get a push notification as soon as the heater needs attention:

```yaml
alias: Heater needs attention
triggers:
  - trigger: state
    entity_id: binary_sensor.pellematic_diagnosis_problem
    to: "on"
actions:
  - action: notify.notify
    data:
      title: Heating
      message: "{{ state_attr('sensor.pellematic_diagnosis', 'summary') }}"
```

React to individual findings, also the mild ones, with the event
`oekofen_pellematic_compact_finding`. It fires once when a finding appears (`active: true`) and once
when it clears (`active: false`), with `hub`, `component`, `code`, `status`, `value` and `message`
(`flow_temperature_low` also carries, while `active: true`, a `cause` - `heat_not_arriving`,
`source_too_cold` or `null` - with the `source` temperature and `source_component` it was judged by,
as they were when the finding appeared; the attributes of the diagnosis sensor keep following):

```yaml
alias: Heater finding
triggers:
  - trigger: event
    event_type: oekofen_pellematic_compact_finding
    event_data:
      active: true
conditions:
  - condition: template
    value_template: "{{ trigger.event.data.code in ['cleaning_due', 'ignition_failures', 'flow_temperature_low'] }}"
actions:
  - action: notify.notify
    data:
      title: Heating
      message: "{{ trigger.event.data.message }}"
```

Every new boiler message fires `oekofen_pellematic_compact_message` (`hub`, `time`, `text`, `code`,
`source`), for example to log it or forward it to your installer:

```yaml
triggers:
  - trigger: event
    event_type: oekofen_pellematic_compact_message
actions:
  - action: notify.notify
    data:
      message: "{{ trigger.event.data.text }}"
```

Show the diagnosis on a dashboard:

```yaml
type: markdown
content: >
  **{{ state_translated('sensor.pellematic_diagnosis') }}**
  {% for m in state_attr('sensor.pellematic_diagnosis', 'messages') or [] %}
  - {{ m }}
  {% endfor %}
```

### Good to know

- **Learning:** the normal flue-gas fan speed at full load comes from your **history** first: at
  start the diagnosis reads up to a year of the recorder's hourly statistics and takes a low
  quantile of all full-load hours. That level stays at the clean value even when the boiler is
  fouling right now, so a new installation on a dirty boiler warns at once. Without enough history
  it learns during the first 5 hours of full-load operation; until then the status is `learning`
  and the flue-gas index shows the progress in its `learning_progress` attribute (`baseline_source`
  says `history` or `learned`). In spring and autumn, when the boiler rarely runs at full load,
  that can take a few weeks; the other checks do not wait for it. Afterwards the value follows
  seasonal drift slowly, a cleaner boiler faster, and never a fouling one.
- **Heating curve (experimental):** per heating circuit the diagnosis reads back the curve your
  controller applies: `flow set = room set + offset + slope × (room set − outdoor)`. The slope
  matches the "heating curve" value on the controller, and the attribute `base_point` its base
  point: the flow set point at 15 °C outdoors for a room set point of 20 °C. Verified on two
  installations, with and without room sensor: 1.00 / 35 °C, 1.49 / 25.0 °C and 1.20 / 25.0 °C
  against 1.0 / 35, 1.5 / 25 and 1.2 / 25 on the controller. These are figures only - there is no finding and no recommendation yet; judging
  whether a curve suits the house needs room data, which is planned as a next step
  ([discussion #202](https://github.com/dominikamann/oekofen-pellematic-compact/discussions/202)).
  - The value appears once there are 24 hours of heating over at least 6 K of outdoor
    temperatures. If the last 90 days of long-term statistics hold that much, it is there right
    after the update; otherwise it takes some days to weeks of heating. Until then `status` says
    `learning`.
  - **Room influence:** with an Ökofen room sensor the controller also shifts the flow set point
    by the room deviation. The diagnosis fits that as a second variable and reports it as the
    attribute `room_influence` (K of flow per K the room is below its set point); slope and offset
    then describe the curve with the room exactly at its set point. Take the influence as an
    approximate figure: it tends to read low when the controller averages the room temperature
    or the room hardly moves, and the slope can then be a few percent off as well. If the room
    only ever follows the weather, the two cannot be told apart and the status is
    `undeterminable`.
  - **Minimum flow temperature:** in mild weather the flow set point often stays at the
    controller's minimum flow temperature instead of following the curve. The diagnosis
    recognises that limit (the same lowest set point in different weather) and leaves those
    readings out. If you raise the limit on the controller, the curve is learned afresh once the
    new limit shows; after a small raise the slope can read a few percent too flat for some days
    before that.
  - `status: undeterminable` means the set points do not follow the curve model: the curve is cut
    off at the maximum flow temperature, the circuit sits at its minimum flow temperature most
    of the time, a room influence cannot be separated, or the single readings scatter too much
    around the curve (attribute `scatter`; more than 0.25 K - controllers follow their curve to
    a few hundredths). A curve that is cut off only in the very
    coldest hours can still read a few percent too flat.
  - **After a change of the curve on the controller** the diagnosis starts over instead of
    showing a blend of old and new, and shows the new curve once it has a day of heating across
    enough different outdoor temperatures again. It notices a change when the set points lie
    about 0.3 K or more off the old curve on average (more where your readings scatter more),
    after ten hours to about a day and a half of heating on the new curve. An evening on boost
    does not count as a change. A change made in the past is found the same way when the
    statistics are read. Two cases still blend in over a few weeks: a change so small, or
    crossing the old curve in the middle of your weather, that the set points hardly move; and a
    change made while the status still is `learning`.
  - **Circuit type:** a circuit without a mixing valve simply gets the buffer temperature, so a
    flow surplus of several K is normal there. A mixed circuit holds the flow near its set point.
    The type is taken from the configuration where the firmware reports it, otherwise learned
    from what the flow does while the buffer is clearly hotter than requested.
  - Not available on firmware that sends values without metadata (v3.10d and older).
- **First hours:** burner runtime per start is shown right away from the boiler's own counters,
  starts per day after 12 hours. Short cycling is only judged after two days of data.
- **Maintenance counter:** counting starts when you install this version. Press
  *Maintenance done* after your next service so it runs from there.
- **Heat pumps:** the heat pump checks are marked experimental. They are built on reference values
  and test data from a few installations; feedback and anonymized `/all?` responses are very welcome.
- The reference values come from Ökofen's operating manual, the Fraunhofer heat pump field test, the
  German heat pump association (BWP) and installer experience from heizungsforum.de and Paradigma.

## 📊 Dashboard example

A ready-made dashboard view that puts the integration's values and diagnostics to work: system
status at a glance, pellet store with its range, the heating curve the integration learned from
your data, a flow check and the history. It only needs button-card and apexcharts-card from HACS.

![Dashboard overview](docs/images/dashboard-overview.png)

![Heating circuit analysis and diagnostics](docs/images/dashboard-analysis.png)

Setup, the full YAML and a phone view: **[docs/dashboard.md](docs/dashboard.md)**

## More values: heating curve, burner settings, ash level

The standard JSON interface leaves a lot out: the heating curve and heating limits, the
burner hysteresis and minimum runtimes, the ash box level, and more. It turns out the
Pelletronic Touch can expose them - a `json.properties` file on a USB stick in the Touch
adds about **90 additional values** to `/all?`, and no firmware change is needed.

Since v4 builds all entities from the API, the extra values appear in Home Assistant after
a reload of the integration - no changes to this integration required.

➡️ **[How to set it up: Discussion #194](https://github.com/dominikamann/oekofen-pellematic-compact/discussions/194)** (thanks to @zakx for working this out
and sharing the file!)

Two things to keep in mind: use **read-only `L_` keys only** - a key without the `L_` prefix
becomes writable over the network, protected only by the short JSON password - and the file
is tested on Touch V4.02b, so check your own `/all?` output afterwards.

## Entity names and language

Entity names combine a **component prefix** (e.g. "Heating Circuit", "Hot Water") with the
field label reported by the boiler's API. The prefix is localized to your Home Assistant UI
language (English, German and French are shipped); the field label comes from the boiler in
its own configured language. If you change the Home Assistant language, reload the
integration entry for the prefixes to update. Entity IDs never change — only display names.

## Changing the URL or password

After a firmware update or a new JSON password, open the integration and choose
**Reconfigure** to enter the new URL:

![401221389-5b7e7316-5a60-4428-93fd-7f5761fa9ed7](https://github.com/user-attachments/assets/7e84f405-fed4-425f-aa96-9504b01bd6ce)

## Tips: derived sensors

The integration exposes the raw sensors needed to derive your own values — for example pellet consumption in kg (`sensor.pellematic_pe1_storage_fill_today`, `sensor.pellematic_pe1_storage_fill_yesterday`, `sensor.pellematic_pe1_l_storage_fill`). Anything that's a fixed-constant calculation on top of those (gas-equivalent volume, CO₂ avoided, cost per day, ...) is best done as a Home Assistant **Template Helper** so you can pick the constants that match your pellet quality and local gas tariff.

### Converting kg of pellets to m³ of natural gas (equivalent energy)

1. Go to **Settings → Devices & services → Helpers → Create helper → Template → Template a sensor**.
2. Use the formula below. Adjust the two constants to match your situation:
   - Pellet heating value: ~4.8 kWh/kg for ENplus A1, ~4.6 kWh/kg for ENplus A2
   - Natural gas heating value (Hi): ~10.0 kWh/m³ in most of Europe (check your local supplier)

```jinja
{% set kg = states('sensor.pellematic_pe1_storage_fill_today') | float(0) %}
{% set pellet_kwh_per_kg = 4.8 %}
{% set gas_kwh_per_m3   = 10.0 %}
{{ (kg * pellet_kwh_per_kg / gas_kwh_per_m3) | round(2) }}
```

Set unit of measurement to `m³` and device class to `Gas` so the result shows up in the HA Energy dashboard.

> Why not ship this as a built-in entity? Pellet energy density varies by grade and natural-gas Wobbe Index varies by country — hard-coding the constants would be wrong for many users. The helper keeps the choice in your hands.

## Support and contributing

- **Questions, ideas and test data:** [Discussions](https://github.com/dominikamann/oekofen-pellematic-compact/discussions) -
  anonymized `/all?` responses from your heater ([#150](https://github.com/dominikamann/oekofen-pellematic-compact/discussions/150))
  make the integration better for everyone, especially for heat pumps and older firmware.
- **Bugs:** [Issues](https://github.com/dominikamann/oekofen-pellematic-compact/issues), ideally with the
  integration's debug log. Remove the password from every URL you share.
- **Development:** see [CONTRIBUTING.md](CONTRIBUTING.md). Security problems: [SECURITY.md](SECURITY.md).
- **License:** [Apache 2.0](LICENSE)

This is an unofficial community project. It is not affiliated with, endorsed by or supported by ÖkoFEN.
ÖkoFEN, Pellematic and Pellematic Compact are trademarks of their respective owners and are used here
only to describe which heaters the integration works with.

---

<p align="center">Proudly provided by <a href="https://amannlabs.eu">amannlabs.eu</a></p>
