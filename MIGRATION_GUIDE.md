# Entity IDs and their migration

## In short

- Every entity has a stable **unique ID** built from Ökofen's own names:
  `{hub_name}_{component}_{key}`, for example `pellematic_pe1_L_temp_act`. It is the same in every
  language and on every firmware, and it never changes.
- The **entity ID** you use in automations and dashboards is a different thing. Home Assistant
  derives it from the entity's name when the entity is first created, and keeps it from then on.
- Since version 4.0.8 an automatic one-time migration makes sure that an installation that
  started with an older version **keeps the entity IDs it has**.

## Entity IDs of a new installation

The name of an entity is the name of its component plus the text the boiler reports for the
value, in the language the Touch is set to. A new installation therefore gets entity IDs like
these (device name "Pellematic"):

| Value | German Touch | French Touch | Firmware without texts |
|---|---|---|---|
| Boiler temperature | `sensor.pellematic_pellematic_1_kesseltemperatur` | `sensor.pellematic_pellematic_1_pe_t_chaudiere` | `sensor.pellematic_pellematic_1_l_temp_act` |
| Flow of heating circuit 1 | `sensor.pellematic_heating_circuit_1_vl_ist` | `sensor.pellematic_heating_circuit_1_t_dep_mes` | `sensor.pellematic_heating_circuit_1_l_flowtemp_act` |
| Outside temperature | `sensor.pellematic_aussentemperatur` | `sensor.pellematic_t_exterieure` | `sensor.pellematic_l_ambient` |

Find yours under **Settings → Devices & services → Ökofen Pellematic & GreenFOX → Entities**. You
can rename any of them there; see [Renaming entities](#renaming-entities).

Once created, an entity ID stays as it is: changing the language of the Touch or of Home
Assistant later changes the displayed names, not the IDs.

The diagnostics entities are the exception. The integration creates them itself, with fixed
entity IDs that are the same everywhere, such as `sensor.pellematic_diagnosis`,
`sensor.pellematic_pe1_flue_gas_index` and `button.pellematic_pe1_maintenance_done`.

Because entity IDs differ from installation to installation, the dashboard action
([docs/dashboard.md](docs/dashboard.md)) looks entities up by their unique ID. Examples in the
documentation name entities after their key; replace them with your own IDs.

### Components and keys

The unique ID names the component and the key of the value in Ökofen's interface:

| Prefix | Component | Example |
|--------|-----------|---------|
| `pe1`, `pe2`, ... | Pellet boiler | `pe1_L_temp_act` |
| `hk1`, `hk2`, ... | Heating circuit | `hk1_L_flowtemp_act` |
| `ww1`, `ww2`, ... | Hot water | `ww1_L_ontemp_act` |
| `pu1`, `pu2`, ... | Buffer | `pu1_L_tpo_act` |
| `sk1`, `sk2`, ... | Solar circuit | `sk1_L_koll_temp` |
| `se1`, `se2`, ... | Solar yield | `se1_L_day` |
| `wp1`, `wp2`, ... | Heat pump | `wp1_L_temp_flow_is` |
| `system` | Whole system | `system_L_ambient` |

## What the migration does

Versions before 4.0 named components differently (`heater_1` instead of `pe1`, for example) and
built unique IDs from them. With 4.0 the unique IDs changed to the format above. Without a
migration, Home Assistant would have treated every entity as new and given it a new entity ID.

The migration runs **once**, at the first start after the upgrade:

1. It finds the entities of the old version, for example `sensor.pellematic_heater_1_temperature`.
2. It moves them to their new unique ID and **keeps their entity ID**.
3. It writes what it did to the log.

| Entity IDs of the old version | Kept |
|---|---|
| `sensor.pellematic_heater_1_*` | ✅ |
| `sensor.pellematic_heating_circuit_1_*` | ✅ |
| `sensor.pellematic_hot_water_1_*` | ✅ |
| `sensor.pellematic_buffer_storage_1_*` | ✅ |

Automations and dashboards of an upgraded installation keep working. A new installation needs no
migration.

In the log it looks like this:

```
[oekofen_pellematic_compact] Starting entity ID migration for Pellematic (142 entities found)
[oekofen_pellematic_compact] Preserving entity_id 'sensor.pellematic_heater_1_temperature' for compatibility
[oekofen_pellematic_compact] Entity ID migration completed for Pellematic: 12 entities preserved
```

## Words of the boiler's language in entity IDs

Entity IDs such as `sensor.pellematic_pellematic_1_kesseltemperatur` are the normal case for an
installation whose Touch reports German or French texts, and **nothing has to be done**. They
are specific to your installation: an automation or dashboard copied from someone else needs
your IDs.

Versions up to 4.8.1 showed a notification "Entity ID Warning" about such IDs once per
installation, which read like a problem and also listed English IDs containing "temperature".
Since 4.8.2 there is no such notification. The integration only notes the number of such IDs
in the log, once per installation and at info level.

## Renaming entities

1. Go to **Settings → Devices & services** and open **Ökofen Pellematic & GreenFOX** (called
   **Ökofen Pellematic Compact** before v4.7).
2. Open the device and click the entity you want to rename.
3. Click the **gear icon** (⚙️) at the top right.
4. Change the **Entity ID** and press **Update**.

Automations, scripts and dashboards that use the old ID need the new one afterwards. The unique
ID is not affected, so the integration and the dashboard action keep finding the entity.

## Troubleshooting

### Entity IDs changed after an upgrade

1. Look for the migration in the log: **Settings → System → Logs**, search for
   "Entity ID migration".
2. List the entities of the integration under **Developer tools → Template**:
   ```jinja
   {{ states.sensor | selectattr('entity_id', 'search', 'pellematic') | map(attribute='entity_id') | list }}
   ```
3. Look for duplicates: an old entity may be disabled. **Settings → Devices → your device →
   show disabled entities**.

### Reporting a problem

Enable debug logging,

```yaml
# configuration.yaml
logger:
  default: info
  logs:
    custom_components.oekofen_pellematic_compact: debug
```

restart, and open an issue at
https://github.com/dominikamann/oekofen-pellematic-compact/issues with your Home Assistant
version, the version of the integration before and after the upgrade, the log lines of the
migration and a few entity IDs before and after.

## FAQ

### Will my automations break when I upgrade?

No. The migration keeps the entity IDs your installation has.

### What does a fresh installation get?

Entity IDs derived from the entity names, see
[Entity IDs of a new installation](#entity-ids-of-a-new-installation). No migration is needed.

### Why is the unique ID `pe1_L_temp_act` and not something readable?

It is the name Ökofen's interface uses: `pe1` is the first pellet boiler, `L_temp_act` its
current temperature. These names are the same in every language and firmware, which makes them a
reliable anchor. Readable names are what the entity's display name is for.

### Can I run the migration again?

It runs only once per installation. To start over, remove the integration, delete its entities
from the entity registry and add it again; the entities then get the IDs of a new installation.

## Version history

| Version | Change |
|---------|--------|
| 4.8.2 | No more notification about words of the boiler's language in entity IDs |
| 4.8.0 | The dashboard action finds entities by their unique ID, whatever their entity ID |
| 4.0.8 | Automatic one-time migration that keeps the entity IDs of older versions |
| 4.0.0 | Unique IDs built from Ökofen's component names and keys |
| < 4.0.0 | Unique IDs built from the older component names |
