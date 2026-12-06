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

![Dashboard built with this integration](docs/images/dashboard-overview.png)

<sub>A dashboard built only from this integration's entities, see [Dashboard example](#-dashboard-example).</sub>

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

It detects fouling and due cleaning, due maintenance, slow and failed ignitions, short cycling,
a flow that does not reach its set point, an outside sensor in the sun, heat pump cycling and
every boiler message. Each finding comes with a status, the reason and what to check, as
entities, persistent notifications and events for your own automations.

**[Everything about the checks, entities, notifications and automation examples → docs/diagnostics.md](docs/diagnostics.md)**

## 📊 Dashboard example

A ready-made dashboard view that puts the integration's values and diagnostics to work: system
status at a glance, pellet store with its range, the heating curve the integration learned from
your data, a flow check and the history. It only needs button-card and apexcharts-card from HACS.

![Heating circuit analysis and diagnostics](docs/images/dashboard-analysis.png)

![History](docs/images/dashboard-history.png)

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
