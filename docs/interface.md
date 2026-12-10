# The JSON interface: one request every 2.5 seconds, for everyone

The Pelletronic Touch answers one request every **2.5 seconds**, and that limit is shared by
**all** programs that talk to it. A request that comes sooner is refused with HTTP 401 and the
text `Wait at least 2500ms during requests.` The 401 looks like a wrong password, but it is not.

The integration keeps the limit by itself. Trouble starts when a second program queries the same
heater: another Home Assistant, ioBroker, openHAB, a script, a browser tab that reloads the URL.

## How it shows

- Values stand still for a while or entities go `unavailable` now and then, although the
  network is fine.
- The Home Assistant log shows fetch errors with 401 or "Wait at least 2500ms".
- It comes and goes in a pattern. Two programs that both ask every 30 or 60 seconds can collide
  on every request for hours once their timing lines up, and be fine again after a restart.

## What to do

- **One program per heater is the safe setup.** If Home Assistant has the heater, let other
  tools read their values from Home Assistant instead of from the Touch.
- If a second program has to stay, give the two **different intervals** that do not divide into
  each other, for example 30 seconds and 47 seconds. Collisions then stay single events instead
  of lasting.
- Do not set the scan interval of the integration lower than you need. The default is
  30 seconds.
- Opening the URL in a browser while Home Assistant runs can cost one reading. That is harmless.

## What the Touch offers

The Touch explains its interface itself: on firmware V4.02b, `http://<ip>:<port>/<password>/`
followed by something it does not know returns a help page. In short:

| Request | Result |
|---|---|
| `all` / `all?` | Every value of every component, with `?` including metadata (unit, factor, range) |
| `pe1`, `hk1`, `ww1`, `pu1`, ... each also with `?` | One component |
| `hk1.L_roomtemp_act` | One value |
| `hk1.mode_auto=0` | Set a value. Only keys **without** a leading `L_` can be set |
| `error` | Messages that are active right now |
| `log_today`, `log_yesterday` | The CSV log of a day, one line per minute. The integration fetches `log_yesterday` once a day for its diagnostics. The help page also lists `log0` ... `log3`; on the one boiler tried, `log0` only returned the help page. Touch V3.00b does not offer them, but serves the same file at `http://<ip>/logfiles/pelletronic/touch_YYYYMMDD.csv` (port 80, no password), which the integration uses instead |

The interface works in the local network only, and Ökofen gives no support for it. The mode
**"On (compatible)"** returns values as text and is not supported by the integration; use
**"On"**.
