# Dashboard example

A complete Home Assistant dashboard view for the Pellematic, built only from entities this
integration provides. It shows the state of the whole system at a glance, the pellet store with
its range, the diagnostics findings, the learned heating curve and a check whether the flow
reaches its set point.

![Overview](images/dashboard-overview.png)

![Heating circuit analysis and diagnostics](images/dashboard-analysis.png)

![History](images/dashboard-history.png)

<img src="images/dashboard-mobile.png" alt="Phone" width="300">

## What it shows

| Section | Content |
|---|---|
| **Status** | Burner on or off (animated flame while it burns, with modulation), the boiler's own status text, tiles for boiler, buffer, flow, hot water and outside temperature, and one chip per diagnostics finding |
| **System** | Boiler (combustion chamber, flue-gas fan, low pressure, average runtime), buffer as a tank with top and middle temperature, heating circuit with status and learned curve, hot water. A spinning icon shows a running pump |
| **Pellets** | Fill level of the store with the warning threshold, an estimate of the days until that threshold, consumption today and yesterday, hopper, and the last six boiler messages |
| **Heating circuit analysis** | The heating curve as the diagnostics module determined it from your data (solid where it saw real outdoor temperatures, dashed where it extrapolates), the current set point and the actual flow on it, a flow check comparing buffer, flow set point and actual flow, and a 48 h chart of the three |
| **Diagnostics** | Overall status, every finding with its advice, and the key figures: flue-gas index, ignition time against normal, starts per day, hours since maintenance, burner hours, messages |
| **History** | Temperatures over 48 h with the modulation as an area, and pellet consumption per day over three weeks next to the average outside temperature |
| **Controls** | Operating modes, room and hot-water temperatures, one-time hot-water charge, eco mode, and the "maintenance done" button (with a confirmation) |

## Requirements

- This integration, **v4.6 or newer** (diagnostics and the heating curve entities)
- Two frontend cards from HACS:
  - [button-card](https://github.com/custom-cards/button-card)
  - [apexcharts-card](https://github.com/RomRider/apexcharts-card)
- A current Home Assistant release (the view uses the sections layout, heading badges and tile features)

The heating curve, circuit type and flow surplus are marked *experimental*. They appear once the
diagnostics module has seen enough heating hours; until then the curve card shows "lernt …".

## Install

1. Install button-card and apexcharts-card through HACS and reload the browser.
2. Open your dashboard, choose **Edit dashboard → ⋮ → Raw configuration editor**.
3. Paste the content of [`dashboard-view.yaml`](dashboard-view.yaml) as a new entry under `views:`
   (mind the indentation: the view starts with `- title: Pelletheizung`).
4. Save.

### Entity IDs

The view uses the entity IDs of a fresh installation with the default device name
**Pellematic**, for example `sensor.pellematic_pe1_l_temp_act`. If you named the device
differently during setup, replace `pellematic_` with your prefix (search and replace in the
editor). Installations migrated from version 3 may still carry older IDs; you find the current
ones under **Settings → Devices & services → Ökofen Pellematic → Entities**.

The view covers one boiler (`pe1`), one buffer (`pu1`), heating circuit 1 (`hk1`) and hot water
circuit 1 (`ww1`). For a second heating circuit, copy the heating-circuit card and replace `hk1`
with `hk2`.

### Language

The labels are German, as on the screenshots. They sit in plain text inside the cards (for
example `'Kessel'`, `'Puffer'`, `'Vorlauf'`), so search and replace translates them.

## Ideas for your own setup

- **Protect the controls** from children on a wall tablet: hide the controls section behind an
  `input_boolean` and unlock it with a code from an `input_text` and a small automation.
- **Notifications**: the diagnostics module fires events and creates persistent notifications;
  see [Automations](diagnostics.md#automations).
