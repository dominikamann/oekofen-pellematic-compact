# Dashboard

A complete Home Assistant dashboard view, built from the entities this integration provides. It
shows the state of the whole system at a glance, the pellet store with its range, the diagnostics
findings, the learned heating curve and a check whether the flow reaches its set point.

You do not copy and adapt it by hand: the integration generates it for **your** installation,
with only the components you have, your entity IDs, and in German, English or French
(v4.8 or newer). See [Install](#install).

![Overview](images/dashboard-overview.png)

![Heating circuit analysis and diagnostics](images/dashboard-analysis.png)

![History](images/dashboard-history.png)

<img src="images/dashboard-mobile.png" alt="Phone" width="300">

## What it shows

| Section | Content |
|---|---|
| **Status** | Burner on or off (animated flame while it burns, with modulation), the boiler's own status text, tiles for boiler, buffer, flow, hot water and outside temperature, and one chip per diagnostics finding |
| **System** | Boiler (combustion chamber, flue-gas fan, low pressure, average runtime), heat pump, buffer as a tank with top and middle temperature, heating circuit with status and learned curve, hot water, solar. A spinning icon shows a running pump |
| **Pellets** | Fill level of the store with the warning threshold, an estimate of the days until that threshold, consumption today and yesterday and the hopper. Next to it the **ash box** (v4.7 or newer): the ash the boiler counts, how fast it grows, when the box was last emptied and an estimate of the days until it is due. The capacity defaults to 7 kg: pass `ash_box_kg` when generating, or change `const max` in the card |
| **Heating circuit analysis** | The heating curve as the diagnostics module determined it from your data (solid where it saw real outdoor temperatures, dashed where it extrapolates), the current set point and the actual flow on it, a flow check that puts set point, actual flow and buffer on one scale and adds the reserve of the source, the average surplus, the circuit type, the state of the circuit as the controller reports it and one sentence on what the picture means, and a 48 h chart of the three |
| **Diagnostics** | Overall status, every finding with its advice, the last six boiler messages, and the key figures: flue-gas index, ignition time against normal, starts per day, hours since maintenance, burner hours, messages, and from the boiler's own log of the day before (v4.7 or newer): pellet suctions with their time, minutes of the igniter. These two tiles only show once the first log has arrived |
| **History** | Temperatures over 48 h with the modulation as an area, and pellet consumption per day over three weeks next to the average outside temperature |
| **Controls** | Operating modes, room and hot-water temperatures, one-time hot-water charge, eco mode, and the "maintenance done" button (with a confirmation) |

## What adapts to your installation

| Your installation | The dashboard |
|---|---|
| No buffer | No buffer card and tile; the flow check and its chart take the boiler as the source of the heating circuit |
| No hot water circuit | No hot water card, tile, chart line or controls |
| Several heating circuits, buffers or hot water circuits | One card each, numbered, one analysis section per heating circuit, one chart line each |
| Heat pump | A heat pump card, its flow temperature in the overview and the history, compressor starts in the diagnostics. Without a boiler the heat pump leads the overview |
| Solar circuit | A solar card with collector and tank temperature, a chip while the pump runs |
| Boiler and heat pump | The overview names whichever is running |
| A value your firmware does not report | Its row, tile or chart line is left out where the card would otherwise show an empty value. A value that is only missing for a while (the heating curve while it is being learned) shows "–" or stays hidden until it is there |
| A heating circuit that asks for no heat (summer, switched off) | The flow check says so instead of comparing the flow with the frost-protection set point |

The dashboard is a snapshot: after adding a component (and running the
`rediscover_components` action) generate it again.

## Requirements

- This integration, **v4.8 or newer**
- Two frontend cards from HACS:
  - [button-card](https://github.com/custom-cards/button-card)
  - [apexcharts-card](https://github.com/RomRider/apexcharts-card) (archived by its author in
    December 2026; the released version keeps working)
- A current Home Assistant release (the view uses the sections layout and tile features)

The heating curve, circuit type and flow surplus are marked *experimental*. They appear once the
diagnostics module has seen enough heating hours; until then the curve card shows "lernt …".

## Install

1. Install button-card and apexcharts-card through HACS and reload the browser.
2. Open **Developer tools → Actions**, choose **Ökofen Pellematic & GreenFOX: Generate
   dashboard** and press **Perform action**. The response is your dashboard view.

   ```yaml
   action: oekofen_pellematic_compact.generate_dashboard
   data:
     language: en          # de, en or fr; default: the language of Home Assistant
     pellet_price: 0.27    # optional: shows what was burned today in money
     ash_box_kg: 7         # optional: capacity of your ash box, default 7 kg
   ```

3. Click into the **Response** field, select everything (Ctrl+A or ⌘A) and copy it. Do not use
   the button "Copy to clipboard as template": it wraps the response for use in a template.
4. Open your dashboard, choose **Edit dashboard** and add a new view with the **+** next to the
   view tabs. In the dialog choose **⋮ → Edit in YAML**, replace everything there with the copied
   response and save.

If copying from the response field is awkward, add `save_file: true`: the view is then also
written to `oekofen_pellematic_dashboard.yaml` in the Home Assistant config folder (one file,
overwritten by every call).

Right after installing the integration the entities have no values yet; the action then says so
instead of returning an empty view. Try again a minute later.

With more than one Ökofen installation, add `config_entry_id` to say which one.

### Why not simply a file to copy?

Home Assistant names the entities of a new installation after the texts the boiler reports in
its own language, for example `sensor.pellematic_heating_circuit_1_vl_ist`, and installations
that started with version 3 carry yet other IDs. A fixed file would fit almost nobody without
renaming entities. The action asks Home Assistant which entity is which, so the result works as
it is.

For a look at the result without installing anything, the view for a reference installation
(one boiler, buffer, heating circuit and hot water circuit) is in this folder:
[German](dashboard-view.yaml), [English](dashboard-view.en.yaml),
[French](dashboard-view.fr.yaml). Its entity IDs are placeholders.

### Making it yours

The result is ordinary dashboard YAML. Change it in the editor as you like: remove a card, move
a section, add your own entities. Two values you may want to adjust later are plain constants
in the cards: `const price = …` in the pellet store card and `const max = …` (ash box capacity)
in the ash box card.

### Languages

German, English and French are included. The texts live in one file per language,
[`dashboard/translations/`](../custom_components/oekofen_pellematic_compact/dashboard/translations),
as pairs of the German text and its translation. Corrections and further languages are welcome
as a pull request: copy `en.json` to `<language>.json` and translate the values. Texts that come
from the boiler (status texts) and from the diagnostics module follow their own language
settings.

For contributors: the view is generated from
[`dashboard/view.yaml`](../custom_components/oekofen_pellematic_compact/dashboard/view.yaml);
`tools/generate_dashboard.py` renders it for any saved response of a boiler, and the tests
render and run it for every installation in `tests/fixtures`.

## Ideas for your own setup

- **Protect the controls** from children on a wall tablet: hide the controls section behind an
  `input_boolean` and unlock it with a code from an `input_text` and a small automation.
- **Notifications**: the diagnostics module fires events and creates persistent notifications;
  see [Automations](diagnostics.md#automations).
