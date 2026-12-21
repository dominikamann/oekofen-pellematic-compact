# 🩺 Diagnostics & Predictive Warnings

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

## What it detects

| Check | How | Status when found |
|---|---|---|
| **Fouling / cleaning needed** | Flue-gas fan speed at full load against the learned normal value of your boiler: +15 % *cleaning soon*, +30 % *cleaning due* | `cleaning_soon`, `cleaning_due` |
| **Maintenance due** | Full-load hours since the last maintenance (Ökofen: 1800 h) or one year | `maintenance_due` |
| **Ignition problems** | 3 or more failed ignitions within 7 days | `warning` |
| **Slow ignition** | Ignition takes 50 % longer than the boiler's own reference (worn igniter, dirty burner plate) | `notice` |
| **Flame nearly lost** *(experimental)* | The combustion chamber falls below 120 °C during full burn, twice within 7 days. At that point the boiler itself starts a recovery of 12 minutes, and after the third failed recovery it stops with a fault. Usually pellets do not reach the burner | `notice` |
| **Negative pressure not held** *(experimental)* | During full burn the negative pressure stays more than 5 % below its set point for 90 seconds, three times within 7 days. A boiler that cannot reach its negative pressure ends in a fault: door not closed, boiler fouled, too little fresh air | `notice` |
| **Pressure sensor stuck** *(experimental)* | The negative pressure reading does not move for 15 minutes while the boiler ignites or burns and the fan runs (Ökofen calls 7 minutes without a change a defective sensor). Only on a sensor that was seen moving before; the finding stays until the reading moves again | `notice` |
| **Pellet suction takes long** *(experimental)* | From the boiler's own log: a suction run of 10 minutes or more that is at least twice as long as this boiler's usual run (known after three days with a suction). Three runs that do not fill the hopper end in a fault | `notice` |
| **Scheduled filling did not run** *(experimental)* | From the boiler's own log: no suction although the boiler burned for two hours or more, after three days in a row on which it sucked at the same time of day (within 20 minutes). A Touch can fill the hopper at a fixed time; if that stops, the hopper runs empty. Boilers that suck on demand show no common time and are not judged | `notice` |
| **Short cycling** | Burner starts per day and minutes per start (7-day average). Reference: 1-3 starts a day, about an hour or more per start. Notice from >10 starts or <60 min, inefficient from >15 starts or <30 min | `notice`, `inefficient` |
| **Flow temperature not reached** | A heating circuit stays more than 5 K below its set point for 4 hours with the pump running. Where exactly one buffer (or, without a buffer, one boiler or heat pump) feeds the circuits (a buffer next to a heat pump does not count: the heat pump can feed the circuits directly), its temperature over the last hours tells where to look: at or above the set point, the heat is lost on the way (mixer, pump, air, or a flow sensor that reads too low); nearer to the flow than to the set point, the source falls short or the heating curve asks for too much. In between, and where the source is not certain, no cause is named | `warning` |
| **Outside sensor in the sun** | Readings above 45 °C or jumps of more than 6 K within an hour, on 3 days within a month | `notice` |
| **Heat pump cycling** *(experimental)* | Compressor starts per day and minutes per run. Reference: Fraunhofer field test, 90 % of systems below ~15 starts a day; runs under 6-10 min cost efficiency | `notice`, `inefficient` |
| **Heat pump return too cold** *(experimental)* | While the compressor runs and the heat pump heats (flow warmer than return, so cooling and defrosting are left out), the return temperature stays below 20 °C for 2 hours without a break, on 3 days within 7. Ökofen gives 20 °C as the minimum return temperature of the GreenFOX in heating. A cold start after a power cut or a system warming up in the morning does not count; a return that stays cold counts once and then once more for every further 24 hours. Needs firmware that sends metadata and readings no more than 15 minutes apart | `notice` |
| **Solar circuit without function** *(experimental)* | No pump of the solar circuits was seen running for 14 days, counted from March to October. With several circuits the finding only comes when all of them stood still: a second store on the same collector can go without heat for weeks. A Swiss field study found 16 % of small solar systems without any function, unnoticed for months. Its rule is an alarm after 14 days without a temperature difference between flow and return of the solar circuit; a simulation for three sites in the Swiss lowlands gave 7 to 9 days as the longest standstill from the weather alone. The check here looks at the pump instead, as the controller reports flow and return only with a heat meter. Only time with readings counts, so a pause of Home Assistant raises nothing; time with the collector at 90 °C or more is not counted either (stagnation: the store is full), which also means a dead pump under a collector that overheats every day is not found. A circuit that is switched off is not judged. Check pump, pressure, air in the circuit, sensors and the controller | `notice` |
| **Boiler messages and faults** | Every message (`error_1` ... `error_5`) and every fault state is logged permanently. A message with a number from Ökofen's fault list comes with a short explanation in English, German or French: what it means and what you can check yourself, for example *ignition*: pellets in the store? ignition tube and burner plate clean? | `warning`, `fault` |

Checks whose values your firmware does not send are skipped silently. The three combustion checks
(flame, negative pressure, pressure sensor) need firmware that sends metadata with its values, and
readings no more than 15 minutes apart: with a longer scan interval they do not run.

## The boiler's own log

Once a day, shortly after midnight, the integration asks the Touch for its log of the day before
(`log_yesterday`): one line per minute with values the regular interface does not report, such as
whether the igniter, the suction turbine and the cleaning motor ran. That is normally one extra request a
day (a failed one is repeated up to twice). From it come the exact length of every ignition, every suction run with its time, and the
calculated ash. The figures are those of the day before; when no log has arrived for more than
two days they show nothing rather than old values. The three entities below appear after the first log has arrived (the integration
reloads itself once for that).

The log of a day starts at about 00:03 and ends with one line of the next day at 00:00; the minutes
in between are in no log. A suction in that line, for example a hopper filled by the clock at
midnight, is counted for the next day once its log has arrived, with the time 00:00. A run that
started before midnight stays with the day it started on.

Older firmware (seen on Touch V3.00b) answers `log_yesterday` with its help page but keeps the
same file on its web server, at `http://<ip>/logfiles/pelletronic/touch_YYYYMMDD.csv` (port 80,
no password). The integration then fetches it from there, from the configured address of the
Touch and without following a redirect: a Touch V4.02b sends that path to my.oekofen.info, and the
integration does not go there. A Touch that clearly offers neither (a redirect, or an answer that
is no log) is asked once per start of Home Assistant and left alone after that; nothing changes
for it. If the file cannot be reached at all, the request is repeated like any failed one, at
most three times a day.

The format is known from five installations (Pellematic Condens on Touch V4.02b and V3.00b set to
German and on V4.04b set to French, Pellematic Compact on V4.02b, Pellematic 32 kW on V4.04b). The Touch writes the column names
in German whatever language it is set to. Where a column is missing or named differently, the figure
that needs it stays empty: V3.00b, for example, has no ash count, so there is no ash entity there.
With the ash measurement switched off on the Touch the count stays at 0, and so does the entity.

## Entities

| Entity | Purpose |
|---|---|
| `sensor.<name>_diagnosis` | **The one to use.** Overall status: `ok`, `learning`, `notice`, `inefficient`, `cleaning_soon`, `maintenance_due`, `cleaning_due`, `warning`, `fault` (translated in the UI). Attributes: `summary` (most important finding as a sentence), `messages`, `findings`, `problem` |
| `binary_sensor.<name>_diagnosis_problem` | `on` when you should act (`cleaning_soon` or worse). Perfect for notifications and dashboard badges |
| `sensor.<name>_pe1_suctions_yesterday` | Pellet suction runs of the day before, from the boiler's own log (experimental). Attributes: `date`, `times`, `longest_minutes`, `total_minutes`, `cleanings` |
| `sensor.<name>_pe1_igniter_minutes_yesterday` | Minutes the igniter was on the day before (experimental). Attributes: `date`, `ignitions`, `failed`, `average_minutes`, `longest_minutes` |
| `sensor.<name>_pe1_suction_counter_yesterday` | The boiler's suction counter (*Saug-Int* in its log) at the end of the day before (experimental). It goes down by one in every minute the stoker auger runs, so it counts pellets burned, not time; a suction sets it back to the suction interval set on the Touch. Attributes: `date`, `reset_to` (the value after the day's last suction, about the interval; none without a suction), `auger_minutes` (minutes the stoker auger ran that day) |
| `sensor.<name>_pe1_ash_fill` | Ash in the ash box as the boiler counts it, in kg (experimental). The boiler starts its count anew when *Asche rücksetzen* is pressed on the Touch or in the app, not when the box is emptied; a drop of half a kilo or more from one day to the next is taken as that. Attributes: `date`, `emptied` (day of the last drop seen, i.e. the count reset), `per_day` (kg a day since then) |
| `sensor.<name>_last_message` / `_message_count` | Permanent log of boiler messages with time, code, the explanation (`advice`) and the last 20 entries, survives restarts and the recorder purge |
| `sensor.<name>_pe1_flue_gas_index` | Flue-gas fan at full load in % of normal (100 % = clean) |
| `sensor.<name>_pe1_burner_starts_per_day` / `_burner_runtime_per_start` | Cycling figures, 7-day average |
| `sensor.<name>_pe1_ignition_time` | Last ignition in minutes; average, reference and failed ignitions as attributes |
| `sensor.<name>_pe1_full_load_hours_since_maintenance` | Counts towards the next maintenance |
| `button.<name>_pe1_maintenance_done` | **Press it after a cleaning or service.** Resets the maintenance counter and clears a cleaning warning right away |
| `sensor.<name>_wp1_compressor_starts_per_day` / `_compressor_runtime_per_cycle` | Heat pump cycling (experimental). Attributes of `_compressor_runtime_per_cycle`: `runs_last_7_days`, `short_runs_last_7_days` (compressor runs under 10 minutes) and `short_run_share` in %, counted from the runs seen from start to end |
| `sensor.<name>_hk1_heating_curve_slope` | Slope of the heating curve as the controller applies it, read back from the set points (experimental). Attributes: `status`, `undeterminable_reasons` while it is `undeterminable`, `learning_progress`, `classes`, `spread`, `min_flow_limit` once recognised, `base_point`, `offset`, `flow_at_0`, `flow_at_minus_10`, `scatter`, `heating_hours`, `outdoor_min` / `outdoor_max`, `configured_slope` where the firmware reports it, and `room_influence` where an Ökofen room sensor moves the set point and its part could be worked out |
| `sensor.<name>_hk1_circuit_type` | `mixed` or `unmixed`; no value while that is not clear yet (experimental) |
| `sensor.<name>_hk1_flow_surplus` | How far the flow temperature sits above its set point on average while heating, in K (experimental) |
| `sensor.<name>_system_outside_range_48h` | Span of the outside temperature over the last 48 h in K (firmware with metadata only). Attributes: `lowest`, `highest` (hourly, kept over a restart). The dashboard's 48 h chart uses them to give the outside temperature a finer part of its °C axis |

All numeric sensors keep long-term statistics, so you can follow the trend over years.

Each finding in the `findings` attribute looks like this:

```yaml
- code: cleaning_soon          # stable, language-independent
  component: pe1               # pe1, hk1, wp1, system, error
  status: cleaning_soon
  value: 116.2
  message: Flue-gas fan at 116.2 % of normal - plan a cleaning   # in your HA language
```

## Notifications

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

## Automations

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
when it clears (`active: false`), always with `hub`, `component` and `code`. While `active: true`
it also carries `status`, `value` and `message`. For `flow_temperature_low` there is in addition
a `cause` (`heat_not_arriving`, `source_too_cold` or `null`) with the `source` temperature and the
`source_component` it was judged by, as they were when the finding appeared; the attributes of the
diagnosis sensor keep following:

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
`source`, and `advice` with the explanation, `null` for a number the list does not know), for
example to log it or forward it to your installer:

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

## State flags of circuits, hot water, buffer and solar

> **Entity IDs in the examples.** The examples in this section name entities after their key in Ökofen's
> interface (`sensor.pellematic_<component>_<key>`). Your entity IDs differ: Home Assistant derives
> them from the texts your boiler reports (see [Entity IDs](../MIGRATION_GUIDE.md#entity-ids-of-a-new-installation)). Look them up under **Settings → Devices & services →
> Ökofen Pellematic & GreenFOX → Entities** and replace them.

Heating circuits (`hk`), hot water (`ww`), buffers (`pu`) and solar circuits (`sk`) report their
state twice: as a text in the language of the Touch (`L_statetext`, for example
`Heizbetrieb aktiv|Außentemp über Heizgrenze`) and as a number (`L_state`, here `1056`). The number
is a bit mask, and the integration decodes it. The state sensor of these components, for example
`sensor.pellematic_hk1_l_state`, carries two attributes:

- `flags`: what is set, as keys that are the same in every language, for example
  `['heating', 'above_heating_limit']`
- `flags_text`: the same as text in the language of Home Assistant (English, German or French)

Entity ID, state and unit of the sensor stay as they are.

Flags worth knowing: `above_heating_limit` and `above_setback_heating_limit` (the circuit is off
because it is warm enough outside), `room_temp_reached`, `source_below_pump_release` (the source is
too cold for the pump to run), `source_below_buffer_temp` and `source_below_dhw_temp`,
`legionella_protection`, `demand_on` / `demand_off`, `mode_off` and `check_alarm`. The full list is
in [`state_bits.py`](../custom_components/oekofen_pellematic_compact/state_bits.py).

Get a notification when a heating circuit has been off for a day because it is warm enough outside:

```yaml
alias: Heating circuit off, warm outside
triggers:
  - trigger: template
    value_template: >
      {{ 'above_heating_limit' in
         (state_attr('sensor.pellematic_hk1_l_state', 'flags') or []) }}
    for: "24:00:00"
actions:
  - action: notify.notify
    data:
      title: Heating
      message: >
        Heating circuit 1:
        {{ (state_attr('sensor.pellematic_hk1_l_state', 'flags_text') or []) | join(', ') }}
```

The bit tables come from Ökofen's "HomeAutomation Interface V2.08" (2016) and were checked against
real responses. Only 21 of the 77 bits have been seen set on a real installation so far (`above_heating_limit` is
one of them); for the others the German and French texts are translations of the English list, not
the wording of the Touch, and bits
Ökofen added later are not decoded: a state can therefore have more parts in `L_statetext` than
there are flags. The boiler, heat pump, circulation and Smart PV are not covered.

## Good to know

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
  - The value appears once there are 24 hours of heating that follow the curve, spread over at
    least four 2 K classes of (room set − outdoor) with at least an hour each, and at least 6 K
    between the outermost classes. Only time counts in which the pump runs, the room set point is
    15 °C or more and the flow set point is above the minimum flow temperature (once that limit was recognised), so mild days that
    keep the circuit at that limit, and a deep night setback, add nothing. If the last 90 days
    of long-term statistics hold that much, it is there right after the update; otherwise it
    takes some days to weeks of heating. Until then `status` says `learning`, and these
    attributes show how far it got:
    - `learning_progress`: percent towards a curve, from whichever of heating time, classes and
      spread is furthest behind (100 once the status is no longer `learning`).
    - `heating_hours`: heating time that counted (it fades over about two weeks of heating, so
      a changed curve takes over).
    - `classes` and `spread`: classes with enough time (4 needed) and K between the outermost
      ones (6 needed); `outdoor_min` / `outdoor_max` give the outdoor temperatures of those classes.
    - `min_flow_limit`: the minimum flow temperature once recognised; readings at it are left out.
  - Changing a curve that was already determined on the controller starts the learning over
    once the readings clearly leave it, usually within a day: a blend of two curves would
    describe neither.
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
    The attribute `undeterminable_reasons` lists which of these applies:
    - `scatter`: the readings lie farther from one curve than a controller's set points do.
    - `bent`: the mild and the cold half of the readings differ in slope, as with a curve cut
      off at a flow limit or one that is not a straight line.
    - `flat`: the set point hardly follows the outdoor temperature.
    - `room_influence`: the room sensor's part cannot be told from the weather's.
    - `min_flow`: the circuit sits at its minimum flow temperature most of the time.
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
