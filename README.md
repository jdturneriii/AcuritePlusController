# Acurite Plus

# Acurite Plus for eisy / IoX

*Tracks in the snow.*

Reads your Acurite weather stations from the **myAcuRite cloud** (the account you use in the myAcuRite app) and exposes every available reading as node properties. It extends the MIT-licensed [jamespauly/udi-acurite-poly](https://github.com/jamespauly/udi-acurite-poly) and is installed as a separate plugin, so an existing Acurite plugin keeps working while you compare.

## Settings

* **acurite_user** - your myAcuRite email
* **acurite_password** - your myAcuRite password

If the login is rejected, polling pauses and a notice appears so your account is not locked out. Save corrected values to resume.

## Nodes and properties

Every node: **Device Status** (Green/Yellow/Red), **Battery Level** (Normal/Low), **Minutes Since Last Check-In**.

| Node | Used for model codes | Readings |
|---|---|---|
| Atlas | `Atlas` | temperature, feels like, heat index, wind chill, humidity, dew point, pressure, wind speed, average wind speed, wind direction (degrees and compass), rain today, rain rate, light intensity, UV index, lightning strikes / last / closest distance |
| Lightning Tower | `LightningT` | temperature, feels like, heat index, humidity, dew point, pressure, lightning strikes / last / closest distance |
| Acurite Device | anything else, including the `5in1WS` 5-in-1 station | temperature, feels like, humidity, dew point, heat index, pressure, wind speed, average wind speed, wind direction (degrees and compass), rain today, indoor/remote/soil temperature, indoor/remote humidity |

A reading a device does not report is left unset. Counters the cloud reports as 0 (lightning, rain) are shown as 0.

## Tested hardware

Tested on real hardware: a **5-in-1 station** (`5in1WS`) and a **Lightning Tower** (`LightningT`).

Not tested: the **Atlas** node, and the indoor, remote and soil temperature/humidity readings. Their sensor names come from the original plugin's source and public community posts, not from a device on the author's account.

**Water leak, water temperature and water flow sensors are not supported.** They are not mapped to any property, and no water sensor has been available to test against. If you have one, the first-refresh log lists every sensor code the cloud reports for each device, which is what is needed to add it.

## Property ids and programs

IoX loads programs at boot, before a plugin has started. Properties with a standard id (for example `DISTANC`, `SOILT`, `CLITEMP`) are already known to IoX at that moment, so programs that use them load cleanly. Properties with a plugin-defined id (for example `FEELS_LIKE`, `RAIN_TODAY`, `LTNG_COUNT`, `LTNG_CLOSEST`, `WIND_AVG`) only exist once the plugin has started, so a program that uses one of them can fail to load after a reboot (IoX error -7121) until it is edited again. Last Strike Distance and Soil Temperature use standard ids for this reason. If you build programs on a plugin-defined property, expect to re-save them after a reboot.

## Upgrading from 1.0.0

Last Strike Distance changed id from `LTNG_LAST` to `DISTANC`, and Soil Temperature from `SOIL_TEMP` to `SOILT`. Programs that used the old ids must be opened once and the condition re-selected.

## Units

Units follow the unit the myAcuRite API reports for each reading, so US and metric accounts both work. Each editor offers both unit families.

## Good to know

* Polling every 2 minutes; the cloud itself updates every few minutes.
* **Feels Like:** the cloud omits it when it equals the temperature, so the plugin then shows the temperature.
* **Wind Speed** is the cloud's `Wind Speed` reading (some third-party tools treat it as the gust); **Average Wind Speed** is `WindSpeedAvg`. It is not confirmed whether `Wind Speed` is an instantaneous reading or a gust. Acurite's own documents give the averaging window inconsistently (2 minutes in the 5-in-1 manuals, 5 minutes in the online glossary), so treat the window as unconfirmed.
* **Rain Today** is the cloud's `Rainfall` reading. On the author's `5in1WS` station it resets at midnight, which matches the myAcuRite documentation describing its dashboard "Rain Total" as the rainfall recorded for the current day. **Rain Rate** is the cloud's `Rainrate` reading, which a `5in1WS` station does not send, so it only appears on the Atlas node. There is no calculated rain rate.
* On the first refresh the log lists every sensor code, value and unit per device at INFO level, and flags codes that are not shown on a node. This is how unmapped sensors are found.
* Sensor names are taken from the original plugin's source and public community posts about the myAcuRite API. The API is undocumented and may change.

## Requirements

`requests` (installed automatically).

## License Notice

This plugin's development referenced the following source(s), whose license is not on the standard permissive allowlist. Review their license terms before relying on or redistributing this plugin:

- [udi · GitHub Topics · GitHub](https://github.com/topics/udi) -- license: unknown
- [acurite · GitHub Topics · GitHub](https://github.com/topics/acurite) -- license: unknown
- [WundergroundStationForwarder/code.gs at main · leoherzog/WundergroundStationForwarder · GitHub](https://github.com/leoherzog/WundergroundStationForwarder/blob/main/code.gs) -- license: unknown

See LICENSE.md for full third-party attribution.
