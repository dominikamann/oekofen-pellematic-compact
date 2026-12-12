# Ökofen Pellematic & GreenFOX Integration for Home Assistant

[![Marketplace](https://img.shields.io/badge/Marketplace-Default-41BDF5.svg?style=flat-square)](https://www.hacs.xyz/docs/marketplace/)
[![Active installations, as counted by Home Assistant's opt-in analytics](https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Fanalytics.home-assistant.io%2Fcustom_integrations.json&query=%24.oekofen_pellematic_compact.total&label=installs%20%28opt-in%20HA%20analytics%29&suffix=%2B&color=41BDF5&style=flat-square)](https://analytics.home-assistant.io/)
[![GitHub release](https://img.shields.io/github/v/release/dominikamann/oekofen-pellematic-compact?style=flat-square)](https://github.com/dominikamann/oekofen-pellematic-compact/releases)
[![Since](https://img.shields.io/badge/since-2022-8A2BE2.svg?style=flat-square)](https://github.com/dominikamann/oekofen-pellematic-compact/commit/0aa1ab7c30a2fa58399ab335612a8fba13ac6f74)
[![Tests](https://img.shields.io/github/actions/workflow/status/dominikamann/oekofen-pellematic-compact/tests.yml?branch=main&label=tests&style=flat-square)](https://github.com/dominikamann/oekofen-pellematic-compact/actions/workflows/tests.yml)
[![hassfest](https://img.shields.io/github/actions/workflow/status/dominikamann/oekofen-pellematic-compact/hassfest%20Action.yml?branch=main&label=hassfest&style=flat-square)](https://github.com/dominikamann/oekofen-pellematic-compact/actions/workflows/hassfest%20Action.yml)
[![Commit activity](https://img.shields.io/github/commit-activity/y/dominikamann/oekofen-pellematic-compact?color=brightgreen&label=commits&style=flat-square)](https://github.com/dominikamann/oekofen-pellematic-compact/commits/main)
[![License](https://img.shields.io/badge/license-Apache%202.0-blue.svg?style=flat-square)](LICENSE)
[![Sponsor](https://img.shields.io/badge/support-me-ff5e5b?style=flat-square&logo=ko-fi)](https://github.com/sponsors/dominikamann)

A community integration that brings your **Ökofen** heating into **Home Assistant**: the
**Pellematic** pellet boilers, the **GreenFOX** heat pump and hybrid systems of both - through
Ökofen's official local JSON interface. No cloud, no extra hardware.

- 🚀 **Automatic entity discovery** - every value your heater reports becomes an entity: boiler, heating circuits, hot water, buffer, solar, heat pump, Smart PV
- 🎛️ **Control** - operating modes, set points and heating circuits as selects, numbers and climate entities
- 🩺 **Diagnostics & Predictive Warnings** - detects fouling, due maintenance, ignition problems, short cycling and more *before* the heater fails, with entities and events made for automations ([details](#-diagnostics--predictive-warnings))
- 📊 **Dashboard** *(experimental generator)* - generated for your installation and language: heating curve, flow check, pellet range and diagnostics ([details](#-dashboard-example))
- 🌍 **Multilingual** - entity names in German, English and French
- ✨ **More values** - about 90 extra values (heating curve, burner settings, live ash level) with no firmware change ([details](#more-values-heating-curve-burner-settings-ash-level))

> This is a community project. It uses the JSON interface Ökofen provides, but it is not developed or supported by Ökofen.

![Dashboard built with this integration](docs/images/dashboard-overview.png)

<sub>A dashboard built from this integration's entities, see [Dashboard example](#-dashboard-example).</sub>

## Contents

- [Supported systems](#supported-systems)
- [Installation](#installation)
- [Enable the JSON interface](#enable-the-json-interface)
- [Configuration](#configuration)
- [Actions](#actions)
- [Diagnostics & Predictive Warnings](#-diagnostics--predictive-warnings)
- [Dashboard example](#-dashboard-example)
- [More values: heating curve, burner settings, ash level](#more-values-heating-curve-burner-settings-ash-level)
- [Entity names and language](#entity-names-and-language)
- [Changing the URL or password](#changing-the-url-or-password)
- [Other programs on the same heater](#other-programs-on-the-same-heater)
- [Tips: derived sensors](#tips-derived-sensors)
- [Removing the integration](#removing-the-integration)
- [Support and contributing](#support-and-contributing)

## Supported systems

Everything that is run by a **Pelletronic Touch** controller with the JSON interface. The
integration does not know models: it creates entities for whatever your controller reports.

| System | Status |
|---|---|
| **Pellet boilers** - the Pellematic family with the Touch, such as Compact, Condens and Smart XS | Entities, control and diagnostics. Tested against real responses from many installations; the diagnostics also against three winters of one installation's history |
| **GreenFOX heat pump**, alone or as a hybrid with a pellet boiler | All values the controller reports become entities, down to the refrigerant circuit. Tested against real responses from a handful of installations; the heat pump diagnostics are still experimental |
| **Heating circuits, hot water, buffer, circulation** | Entities, control and diagnostics |
| **Solar thermal, Smart PV** | Entities |
| **Firmware** | Current Touch firmware (V4, V5) and older versions that report bare values without metadata, detected automatically |

Your system is missing or looks wrong? An anonymized `/all?` response
([#150](https://github.com/dominikamann/oekofen-pellematic-compact/discussions/150)) is the
fastest way to get it supported, heat pumps most of all.

## Installation

**Marketplace (recommended)**

[![Open your Home Assistant instance and open this repository in the Marketplace.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=dominikamann&repository=oekofen-pellematic-compact&category=integration)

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

**Settings → Devices & services → Add integration → Ökofen Pellematic & GreenFOX**, then enter the
JSON interface URL. Character set, API variant and connected components (heating circuits, hot
water, buffer, solar, heat pump, ...) are detected automatically. Entities appear within about a
minute.

If the heater does not answer when Home Assistant starts, the integration shows **Retrying setup**
with the reason and tries again by itself; nothing else needs to be done.

If you add hardware later, for example a new heating circuit, call the action
**Re-discover components** - no need to re-add the integration (see [Actions](#actions)).

## Actions

Call them under **Developer tools → Actions**, or from automations and scripts.

| Action | What it does | Fields |
|---|---|---|
| **Re-discover components** (`oekofen_pellematic_compact.rediscover_components`) | Asks the heater again which components it has (heating circuits, hot water, buffers, solar, heat pump, ...), stores the numbers and reloads the installation if it found any, so new hardware gets its entities. Reports an error if the installation is not loaded or the heater does not answer. | **Installation** (optional): the installation to update. Without it, every loaded installation. |
| **Generate dashboard** (`oekofen_pellematic_compact.generate_dashboard`) | Returns a ready-made dashboard view for your installation. | Language, pellet price, ash box capacity, PIN for the controls, remove the PIN, save as file, installation - see **[docs/dashboard.md](docs/dashboard.md)** |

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

It detects fouling and due cleaning, due maintenance, slow and failed ignitions, a flame that
nearly goes out, short cycling, a flow that does not reach its set point, an outside sensor in the sun, heat pump cycling and
every boiler message. Each finding comes with a status, the reason and what to check, as
entities, persistent notifications and events for your own automations.

Once a day it also reads the boiler's own log of the day before, which holds what the regular
values leave out: the pellet suction runs, every ignition with its length, the minutes the
igniter was on and the ash the boiler counts in its ash box (if the ash measurement is switched
on at the Touch). Older firmware such as V3.00b, which does not offer that log on the JSON
interface, is read from the Touch's own web server.

**[Everything about the checks, entities, notifications and automation examples → docs/diagnostics.md](docs/diagnostics.md)**

## 📊 Dashboard example

A dashboard view that puts the integration's values and diagnostics to work: system status at a
glance, pellet store with its range, the heating curve the integration learned from your data, a
flow check and the history. The action **Generate dashboard** builds it for your installation:
only the components you have (boiler, heat pump, buffer, several heating circuits, solar), with
your entity IDs, in German, English or French. It only needs button-card and apexcharts-card (2.5 or newer)
from the Marketplace.

![Heating circuit analysis and diagnostics](docs/images/dashboard-analysis.png)

![History](docs/images/dashboard-history.png)

The generator is **experimental** (new in v4.8): errors and ideas are welcome as an
[issue](https://github.com/dominikamann/oekofen-pellematic-compact/issues) or a [discussion](https://github.com/dominikamann/oekofen-pellematic-compact/discussions).

Setup and details: **[docs/dashboard.md](docs/dashboard.md)**

## More values: heating curve, burner settings, ash level

A `json.properties` file on a USB stick in the Pelletronic Touch adds about **90 values** the
standard interface leaves out (heating curve, burner settings, the ash level live instead of once
a day from the daily log), with no firmware change. Use **read-only `L_` keys only**: other keys become writable over the network.
Setup and details: **[docs/more-values.md](docs/more-values.md)**

## Entity names and language

Entity names combine a **component prefix** (e.g. "Heating Circuit", "Hot Water") with the
field label reported by the boiler's API. The prefix is localized to your Home Assistant UI
language (English, German and French are shipped); the field label comes from the boiler in
its own configured language. Older firmware that reports bare values without metadata sends no
labels; there the field part of the name is the raw API key (e.g. `L_temp_act`), which you can
rename in Home Assistant. If you change the Home Assistant language, reload the
integration entry for the prefixes to update. Entity IDs never change — only display names.

## Changing the URL or password

After a firmware update or a new JSON password, open the integration and choose
**Reconfigure** to enter the new URL:

![401221389-5b7e7316-5a60-4428-93fd-7f5761fa9ed7](https://github.com/user-attachments/assets/7e84f405-fed4-425f-aa96-9504b01bd6ce)

## Other programs on the same heater

The Touch answers one request every 2.5 seconds, for all programs together. A second program
that queries the same heater (another Home Assistant, ioBroker, a script) makes values stand
still or entities go `unavailable` now and then. What to look for and what to do: **[docs/interface.md](docs/interface.md)**

## Tips: derived sensors

Gas-equivalent volume, CO₂ avoided or cost per day are best built as Template Helpers on top
of the pellet sensors, with constants that match your pellets and tariff. Example with the
formula for m³ of natural gas: **[docs/derived-sensors.md](docs/derived-sensors.md)**

## Removing the integration

1. **Settings → Devices & services → Ökofen Pellematic & GreenFOX**, open the menu (⋮) of the
   installation and choose **Delete**. Its devices and entities go, and so do the diagnosis
   history and the PIN for the dashboard controls that the integration stored.
2. If you installed it through the Marketplace, remove it there as well (**Settings →
   Marketplace**) and restart Home Assistant. With a manual installation, delete the folder
   `custom_components/oekofen_pellematic_compact` and restart.

Not removed, because you made them yourself: the dashboard view you pasted, the file
`oekofen_pellematic_dashboard.yaml` in the configuration folder if you saved the dashboard as a
file, and automations or helpers that use the entities. If no other program uses it, you can
switch the JSON interface off again on the Touch (see [Enable the JSON interface](#enable-the-json-interface)).

## Support and contributing

- **Questions, ideas and test data:** [Discussions](https://github.com/dominikamann/oekofen-pellematic-compact/discussions) -
  anonymized `/all?` responses from your heater ([#150](https://github.com/dominikamann/oekofen-pellematic-compact/discussions/150))
  make the integration better for everyone, especially for heat pumps and older firmware.
- **Bugs:** [Issues](https://github.com/dominikamann/oekofen-pellematic-compact/issues), ideally with the
  integration's debug log. Remove the password from every URL you share.
- **Development:** see [CONTRIBUTING.md](CONTRIBUTING.md). Security problems: [SECURITY.md](SECURITY.md).
- **License:** [Apache 2.0](LICENSE)

This is an unofficial community project. It is not affiliated with, endorsed by or supported by ÖkoFEN.
ÖkoFEN, Pellematic, Pellematic Compact and GreenFOX are trademarks of their respective owners and are used here
only to describe which heaters the integration works with.

---

<p align="center">Proudly provided by <a href="https://amannlabs.eu">amannlabs.eu</a></p>
