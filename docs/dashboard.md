# Dashboard example

A complete Home Assistant dashboard view for the Pellematic, built from the entities this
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
| **Pellets** | Fill level of the store with the warning threshold, an estimate of the days until that threshold, consumption today and yesterday and the hopper. Next to it the **ash box** (v4.7 or newer): the ash the boiler counts, how fast it grows, when the box was last emptied and an estimate of the days until it is due. The capacity is set to 7 kg in the card (`const max = 7`): change it to the size of your box |
| **Heating circuit analysis** | The heating curve as the diagnostics module determined it from your data (solid where it saw real outdoor temperatures, dashed where it extrapolates), the current set point and the actual flow on it, a flow check that puts set point, actual flow and buffer on one scale and adds the reserve of the source, the average surplus, the circuit type, the state of the circuit as the controller reports it and one sentence on what the picture means, and a 48 h chart of the three |
| **Diagnostics** | Overall status, every finding with its advice, the last six boiler messages, and the key figures: flue-gas index, ignition time against normal, starts per day, hours since maintenance, burner hours, messages, and from the boiler's own log of the day before (v4.7 or newer): pellet suctions with their time, minutes of the igniter. These two tiles only show once the first log has arrived |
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
2. Open your dashboard, choose **Edit dashboard** and add a new view with the **+** next to the
   view tabs.
3. In the dialog choose **⋮ → Edit in YAML** and replace everything there with the content of
   [`dashboard-view.yaml`](dashboard-view.yaml).
4. Save.

If you prefer the **Raw configuration editor**: the file is one view, so it goes under `views:`
as a list entry. Put `- ` in front of its first line (`- title: Pelletheizung`) and indent all
following lines by two more spaces.

### Entity IDs

The view uses the entity IDs of a fresh installation with the default device name
**Pellematic**, for example `sensor.pellematic_pe1_l_temp_act`. If you named the device
differently during setup, replace `pellematic_` with your prefix (search and replace in the
editor). Installations migrated from version 3 may still carry older IDs; you find the current
ones under **Settings → Devices & services → Ökofen Pellematic → Entities**.

The view covers one boiler (`pe1`), one buffer (`pu1`), heating circuit 1 (`hk1`) and hot water
circuit 1 (`ww1`). For a second heating circuit, copy the heating-circuit card and replace `hk1`
with `hk2`.

### Optional extras

Three places show values that do not come from this integration. Without these entities they
simply stay empty, nothing has to be removed:

- `switch.heizstab_pufferspeicher`, `sensor.heizstab_pufferspeicher_power_calc` and
  `sensor.heizstab_pufferspeicher_daily`: an electric heating rod in the buffer, shown as a chip
  while it runs and as a line in the buffer card.
- `sensor.pellet_usage_in_kg_statistic_cost`: the cost of today's pellets next to the
  consumption, for example from a helper as in [derived sensors](derived-sensors.md).

Replace the IDs with your own to use them.

### Language

The labels are German, as on the screenshots. They sit in plain text inside the cards (for
example `'Kessel'`, `'Puffer'`, `'Vorlauf'`), so search and replace translates them.

## Ideas for your own setup

- **Protect the controls** from children on a wall tablet: hide the controls section behind an
  `input_boolean` and unlock it with a code from an `input_text` and a small automation.
- **Notifications**: the diagnostics module fires events and creates persistent notifications;
  see [Automations](diagnostics.md#automations).
