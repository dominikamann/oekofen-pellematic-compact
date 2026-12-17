# Dashboard

A complete Home Assistant dashboard view, built from the entities this integration provides. It
shows the state of the whole system at a glance, the pellet store with its range, the diagnostics
findings, the learned heating curve and a check whether the flow reaches its set point.

You do not copy and adapt it by hand: the integration generates it for **your** installation,
with only the components you have, your entity IDs, and in German, English or French
(v4.8 or newer). See [Install](#install).

> **Experimental: language-independent dashboard generator.** The generator is new in v4.8. It is
> tested against the responses of 26 real installations, but it has seen few of them live. If a
> card looks wrong, a value is missing, a translation is off, or you have an idea for a card:
> please [open an issue](https://github.com/dominikamann/oekofen-pellematic-compact/issues) or [start a discussion](https://github.com/dominikamann/oekofen-pellematic-compact/discussions). An anonymized `/all?` response of
> your installation (see [#150](https://github.com/dominikamann/oekofen-pellematic-compact/discussions/150)) and a screenshot help most.

![Overview](images/dashboard-overview.png)

![Heating circuit analysis and diagnostics](images/dashboard-analysis.png)

![History](images/dashboard-history.png)

<img src="images/dashboard-mobile.png" alt="Phone" width="300">

## What it shows

| Section | Content |
|---|---|
| **Status** | Burner on or off (animated flame while it burns, with modulation), the boiler's own status text, tiles for boiler, buffer, flow, hot water and outside temperature, and one chip per diagnostics finding |
| **System** | Boiler (combustion chamber, flue-gas fan, low pressure, average runtime), heat pump, buffer as a tank with top and middle temperature, heating circuit with status and learned curve, hot water, solar. A spinning icon shows a running pump; heating circuit and hot water also say when their pump is off |
| **Pellets** | Fill level of the store with the warning threshold, an estimate of the days until that threshold, consumption today and yesterday and the hopper. Next to it the **ash box** (v4.7 or newer): the ash the boiler counts, how fast it grows, when the box was last emptied and an estimate of the days until it is due. The capacity defaults to 7 kg: pass `ash_box_kg` when generating, or change `const max` in the card |
| **Heating circuit analysis** | The heating curve as the diagnostics module determined it from your data (solid where it saw real outdoor temperatures, dashed where it extrapolates), the current set point and the actual flow on it, a flow check that puts set point, actual flow and buffer on one scale and adds the reserve of the source, the average surplus, the circuit type, the state of the circuit as the controller reports it and one sentence on what the picture means, and a 48 h chart of the three |
| **Diagnostics** | Overall status, every finding with its advice, the last six boiler messages, and the key figures: flue-gas index, ignition time against normal, starts per day, hours since maintenance, burner hours, messages, and from the boiler's own log of the day before (v4.7 or newer): pellet suctions with their time, minutes of the igniter. These two tiles only show once the first log has arrived |
| **History** | Temperatures over 48 h with the modulation as an area, and pellet consumption per day over three weeks next to the average outside temperature. In the 48 h chart the lower part of the °C axis is finer: it spans the outside temperature of the 48 h in three steps (for example −2, 2, 6, 10 °C in winter), above it each step is 10 K. Labels, tooltip and legend show the real values. In summer, when the outside temperature comes close to the flow, and right after installation every step is 10 K |
| **Controls** | Operating modes, room and hot-water temperatures, one-time hot-water charge, eco mode, and the "maintenance done" button (with a confirmation). Collapsed at first, optionally behind a PIN |

### Pellet store and ash box: where the values come from

The dashboard shows what the boiler reports. Only the ash box capacity and the pellet price are options of the dashboard; nothing else in the pellets section is set in Home Assistant:

| Value | Comes from | To change it |
|---|---|---|
| Store capacity (`L_storage_max`), current fill level (`L_storage_fill`), warning threshold (`L_storage_min`) | The boiler: the integration reads them only, its JSON interface offers no way to set them | On the boiler itself, on the Touch or in the Ökofen app, where your firmware offers the pellet store settings |
| Ash in the ash box (`sensor.<name>_pe1_ash_fill`) | The boiler's own ash count, from its daily log | Press *Asche rücksetzen* on the Touch or in the app after emptying the box. The value updates with the next daily log |
| Ash box capacity | The dashboard itself | Pass `ash_box_kg` when generating the dashboard (default 7 kg), or change `const max` in the ash box card |
| Pellet price | The dashboard itself | Pass `pellet_price` when generating the dashboard |

A fill level of 0 kg or a capacity that does not match your store may mean that the store settings on the boiler were never filled in or are out of date.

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
- Two frontend cards from the Marketplace:
  - [button-card](https://github.com/custom-cards/button-card)
  - [apexcharts-card](https://github.com/RomRider/apexcharts-card), **version 2.5 or newer**: the
    48 h temperature chart reads the integration's values in its own code, which older versions
    cannot (they show a configuration error for that chart). Version 3 works too: the charts keep
    the classic look (`layout: classic`). A dashboard generated before v4.8.7b5 shows the modulation
    of the 48 h chart faded out in version 3: generate it again, or add `layout: classic` to its charts
- A current Home Assistant release (the view uses the sections layout and tile features)

The heating curve, circuit type and flow surplus are marked *experimental*. They appear once the
diagnostics module has seen enough heating hours; until then the curve card shows "lernt" with
the progress in percent. If the set points fit no single curve once learning has ended, the card
says "nicht bestimmbar" ("undeterminable", "indéterminable") and why, for example "geknickt"
(bent) or "streut" (scattered); see `undeterminable_reasons` in [diagnostics](diagnostics.md).

## Install

It takes about five minutes.

### 1. Install the two cards

In the Marketplace (Settings → Marketplace) search for **button-card** and **apexcharts-card**, download both (or update
apexcharts-card to 2.5 or newer) and reload the browser (Ctrl+F5 or ⌘⇧R). Without them the dashboard shows "Custom element doesn't exist".

### 2. Generate the view

1. Open **Developer tools → Actions** (in older Home Assistant versions the tab is called
   *Services*).
2. In the action field type "dashboard" and choose
   **Generate dashboard** (`oekofen_pellematic_compact.generate_dashboard`).
3. Optional: tick the fields you want to set.

   | Field | What it does | Default |
   |---|---|---|
   | Language | `de`, `en` or `fr` | The language of Home Assistant, English if there is no translation for it |
   | Pellet price per kg | Shows what was burned today in money, in the currency of Home Assistant | No cost shown |
   | Ash box capacity | The "full" mark of the ash box card | 7 kg |
   | PIN for the controls | 4 to 8 digits: the controls stay hidden until the PIN is entered, see [Controls](#controls-collapsed-and-optionally-behind-a-pin) | No lock |
   | Remove the PIN | Forgets the PIN and removes the lock | Off |
   | Also save as file | Writes the view to `oekofen_pellematic_dashboard.yaml` in the config folder as well | Off |
   | Installation | Only with more than one Ökofen installation: which one | The only one |

4. Press **Perform action**. The **Response** below is your dashboard view.

The same in YAML mode:

```yaml
action: oekofen_pellematic_compact.generate_dashboard
data:
  language: en
  pellet_price: 0.27
  ash_box_kg: 7
```

### 3. Copy the response

Click into the **Response** field, select everything (Ctrl+A or ⌘A) and copy it. Do not use the
button "Copy to clipboard as template": it wraps the response for use in a template.

If that is awkward (on a phone, for example), run the action again with **Also save as file**
and take the text from `oekofen_pellematic_dashboard.yaml` in the config folder, with the File
editor or Studio Code Server add-on. The file is overwritten by every call.

### 4. Add it as a view

1. Open the dashboard that should get the view and choose **✏️ Edit dashboard** (top right).
2. Press the **+** next to the view tabs.
3. In the dialog choose **⋮ → Edit in YAML**.
4. Delete what is there, paste the copied response and **Save**.

If you prefer the **Raw configuration editor**: the response is one view, so it goes under
`views:` as a list entry. Put `- ` in front of its first line (`- title: …`) and indent all
following lines by two more spaces.

### Controls: collapsed, and optionally behind a PIN

The section **Controls** (operating modes, temperatures, "maintenance done") starts collapsed.
The arrow at the right of its heading expands and collapses it. The state is kept by the switch
**Dashboard: show controls**, which the integration creates for this purpose (v4.8.1 or newer);
it is the same for everyone who looks at the dashboard.

With a **PIN** (the field *PIN for the controls* of the action, 4 to 8 digits) the expanded
section first shows a single tile, "Enter PIN to unlock". Its **Unlock** button opens Home
Assistant's code dialog, a text field. After the right PIN the controls appear, and a green open
lock in the heading closes them again. They also lock by themselves after 10 minutes, when the
section is collapsed and when Home Assistant restarts.

- **To change the PIN**, call the action again with the new one. The dashboard itself does not
  change, so you need not paste it again.
- **To remove the PIN**, call the action with *Remove the PIN* and replace the view with the
  response. Deleting the lock entity by hand does not do it: the lock returns at the next start. A view that was generated with a PIN keeps its controls hidden once the lock is gone.
- A dashboard generated without a PIN has no lock.
- The PIN belongs to a lock entity, **Dashboard: controls**, which exists only once a PIN was
  set. You may rename it; if you do, or if you disable it, generate the dashboard again, because
  the view names the entity.

**This is a child lock for a wall tablet, not a security feature.**

- Whoever may call actions in Home Assistant can change every setting directly, or set a new PIN.
- The integration keeps the PIN as a salted hash and never writes it into the dashboard. But
  what you type into an action travels through Home Assistant like any other action data: the
  recorder database and debug logs can contain it. Do not reuse a PIN that protects something
  else.

### After changes to your installation

The dashboard is a snapshot. Generate it again and replace the view when

- you added a component (first run the `rediscover_components` action),
- the ash box card is missing: it needs the boiler's first daily log, which arrives within a day
  of the first start with v4.7 or newer,
- a new version of the integration brings new cards.

Changes you made by hand are not carried over, so keep them in a separate view or note them.

### If something is off

| What you see | Reason and remedy |
|---|---|
| "Custom element doesn't exist: button-card" (or apexcharts-card) | The card is not installed or the browser still has the old page: step 1, then reload |
| The 48 h temperature chart shows a configuration error | apexcharts-card is older than 2.5: update it in the Marketplace, then reload the browser |
| The action answers "no values of a boiler, heat pump or heating circuit found" | The entities have no values yet, right after installing or restarting. Wait a minute and try again |
| "config_entry_id is needed" | You have more than one Ökofen installation: choose which one in the field **Installation** |
| A card or row you expected is missing | The entity behind it is disabled, or your firmware does not report the value. Enable the entity and generate again |
| The controls stay hidden after expanding, with no PIN tile either | The view names a lock or switch that no longer exists under that ID (renamed, disabled, or the PIN was removed). Generate the dashboard again and replace the view |
| The action answers "The lock for the controls … is disabled" | Enable that entity under **Settings → Devices & services → Entities**, wait half a minute, and call the action again. Or call it without a PIN |
| With apexcharts-card 3 the modulation in the 48 h chart is barely visible and the legend under the charts is gone | The view was generated before v4.8.7b5: generate it again, or add `layout: classic` to its charts |
| A chart stays empty | apexcharts-card reads the recorder: new entities need some hours of history |
| Texts of the boiler are in another language than the dashboard | Status texts come from the Touch in its own language, findings of the diagnostics module in the language of Home Assistant |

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

## Translating

German, English and French are included. The texts live in one file per language in
[`dashboard/translations/`](../custom_components/oekofen_pellematic_compact/dashboard/translations):
`en.json`, `fr.json`. German is the language of the template and needs no file.

Each line is a pair: the German text as it stands in the template, and its translation.

```json
"Kessel": "Chaudière",
"reicht ca. ${days} Tage bis zur Warnung": "suffit env. ${days} jours jusqu’à l’alerte",
```

To improve a translation, change the right-hand side and open a pull request. For a new
language copy `en.json` to `<code>.json` and translate every value; the code is two or three
lowercase letters (`it.json`, not `pt-br.json`). The rules:

- **Leave the left-hand side alone.** It is the key the generator looks up.
- **Keep code as it is.** Anything in `${…}` and every HTML tag (`<b>`) must appear unchanged in
  the translation; you may move it within the sentence.
- **No `'`, `"`, backtick or backslash**, and no `: ` or ` #`. The text lands inside the code of
  the cards, where these characters end a string. Use the typographic apostrophe `’` instead.
- **One line per text**, with the same spaces at the beginning and end as the German text.
- **Keep the file sorted** by the German text, as it is.
- **Keep it short.** Labels sit in narrow tiles and badges; a translation much longer than the
  German wraps or gets cut.
- Use the terms the Ökofen controller uses in your language.

The tests check all of these except the last two, and that the file has a translation for
every text of the template and none that is no longer used.

A new language also needs one line in `LOCALES` in `dashboard/__init__.py` (number and date
format) and an entry in the language list of `services.yaml`.

Not part of these files: status texts come from the boiler in its own language, findings come
from the diagnostics module in the language of Home Assistant.

## Changing the template (contributors)

The view is generated from
[`dashboard/view.yaml`](../custom_components/oekofen_pellematic_compact/dashboard/view.yaml), a
dashboard view written for a reference installation: device name "Pellematic", one of every
component, German texts.

| In the template | Meaning |
|---|---|
| `sensor.pellematic_hk1_l_flowtemp_act` | An entity, written as `<domain>.pellematic_<component>_<API key>` (diagnostics entities: their fixed ID, `sensor.pellematic_diagnosis`). The generator replaces it by the entity ID of the installation |
| `⟦Kessel⟧` | A text to translate |
| `x_each: hk` on a card, section or chart line | Repeat for every heating circuit; `hk1` becomes `hk2` in the copy, `⟪hk⟫` becomes " 2" (nothing with a single circuit) |
| `x_if:` / `x_unless:` with an entity or a family (`pu`), or a list of them | Keep only if all of them exist / none of them exists |
| `⟪each:hk⟫`, `⟪if:…⟫`, `⟪unless:…⟫` at the end of a line of card code | The same for that one line |
| `«pellet_price»`, `«ash_box_kg»` | The options of the action |

A tile or chart line whose `entity` does not exist is left out without any directive, and so is a
chart left without lines and a section left with only its heading. A tile whose entity exists
on another platform (old firmware reports some settings as plain values) follows it there. In
card code the ID of a missing entity becomes `null`, which the helper functions treat as "no
such entity".

After a change:

```bash
# render for any saved response of a boiler
.venv/bin/python tools/generate_dashboard.py tests/fixtures/api_response_base_da.json --language en

# new or changed texts need an entry in every translations/*.json, then:
.venv/bin/python -m pytest tests/unit/test_dashboard.py tests/unit/test_dashboard_service.py

# the documented examples are generated; the tests say so when they are stale
for l in de en fr; do
  .venv/bin/python tools/generate_dashboard.py tests/fixtures/api_response_base_da.json \
    --language $l -o docs/dashboard-view$([ $l = de ] || echo .$l).yaml
done
```

The tests render the view for every installation in `tests/fixtures` in every language, check
that it names no entity the installation does not have, and run the code of every card in
Node.js the way button-card does.

## Ideas for your own setup

- **Protect the controls** from children on a wall tablet: pass a PIN when generating, see
  [Controls](#controls-collapsed-and-optionally-behind-a-pin).
- **Notifications**: the diagnostics module fires events and creates persistent notifications;
  see [Automations](diagnostics.md#automations).
