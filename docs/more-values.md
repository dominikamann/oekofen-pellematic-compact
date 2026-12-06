# More values: heating curve, burner settings, ash level

The standard JSON interface leaves a lot out: the heating curve and heating limits, the
burner hysteresis and minimum runtimes, the ash box level, and more. It turns out the
Pelletronic Touch can expose them - a `json.properties` file on a USB stick in the Touch
adds about **90 additional values** to `/all?`, and no firmware change is needed.

Since v4 builds all entities from the API, the extra values appear in Home Assistant after
a reload of the integration - no changes to this integration required.

➡️ **[How to set it up: Discussion #194](https://github.com/dominikamann/oekofen-pellematic-compact/discussions/194)** (thanks to @zakx for working this out
and sharing the file!)

Three things to keep in mind:

- Use **read-only `L_` keys only**. A key without the `L_` prefix becomes writable over the
  network, protected only by the short JSON password.
- The file is tested on Touch **V4.02b**, so check your own `/all?` output afterwards. Touch
  V2.09 ignores the file.
- **Be careful on other firmware, V4.04b above all.** One owner reported in the discussion that
  the daily scheduled fill and cleaning stopped after the stick had been in, and only a new
  learning run of the hopper brought it back. The file itself only adds read-only values; the
  likely cause discussed there (not proven) is that V4.04b offers to open the stick and shows
  **USB → Laden**, which writes an older settings backup back. So: if the Touch asks whether to
  open the stick or to save settings, answer **No**; never use **Laden** with this stick; and
  check over the next day or two that the scheduled suction still runs at its usual time. The
  Touch also copies a settings backup including passwords onto the stick, so do not pass it on.
