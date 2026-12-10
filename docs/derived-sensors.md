# Tips: derived sensors

The integration exposes the raw sensors needed to derive your own values — for example pellet consumption in kg (`sensor.pellematic_pe1_storage_fill_today`, `sensor.pellematic_pe1_storage_fill_yesterday`, `sensor.pellematic_pe1_l_storage_fill`). Anything that's a fixed-constant calculation on top of those (gas-equivalent volume, CO₂ avoided, cost per day, ...) is best done as a Home Assistant **Template Helper** so you can pick the constants that match your pellet quality and local gas tariff.

> **Entity IDs in the examples.** The examples name entities after their key in Ökofen's
> interface (`sensor.pellematic_<component>_<key>`). Your entity IDs differ: Home Assistant derives
> them from the texts your boiler reports (see [Entity IDs](../MIGRATION_GUIDE.md#entity-ids-of-a-new-installation)). Look them up under **Settings → Devices & services →
> Ökofen Pellematic & GreenFOX → Entities** and replace them.

> **Two names for the pellet figures.** Depending on the firmware, the boiler reports today's and
> yesterday's consumption and the hopper as `storage_fill_today` / `storage_fill_yesterday` /
> `L_storage_popper` or as `L_pellets_today` / `L_pellets_yesterday` / `L_storage_hopper`
> (firmware 4.04b, for example). The examples below use the first names; use the ones your
> installation has.

## Converting kg of pellets to m³ of natural gas (equivalent energy)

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
