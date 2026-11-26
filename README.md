# Acurite Plus

# Acurite Plus for eisy / IoX

Reads your Acurite weather stations from the **myAcuRite cloud** (the account you use in the myAcuRite app) and exposes every available reading as node properties. It extends the MIT-licensed [jamespauly/udi-acurite-poly](https://github.com/jamespauly/udi-acurite-poly) and is installed as a separate plugin, so an existing Acurite plugin keeps working while you compare.

## Settings

* **acurite_user** - your myAcuRite email
* **acurite_password** - your myAcuRite password

If the login is rejected, polling pauses and a notice appears so your account is not locked out. Save corrected values to resume.

## Nodes and properties

Every node: **Device Status** (Green/Yellow/Red), **Battery Level** (Normal/Low), **Minutes Since Last Check-In**.

| Node | Readings |
|---|---|
| Atlas (5-in-1) | temperature, feels like, heat index, wind chill, humidity, dew point, pressure, wind speed, average wind speed, wind direction (degrees and compass), rain today, rain rate, light intensity, UV index, lightning strikes / last / closest distance |
| Lightning Tower | temperature, feels like, heat index, humidity, dew point, pressure, lightning strikes / last / closest distance |
| Acurite Device (anything else) | temperature, humidity, dew point, heat index, pressure, indoor/remote/soil temperature, indoor/remote humidity |

A reading a device does not report is left unset (not shown as 0). Counters the cloud reports as 0 (lightning, rain) are shown as 0.

## Units

Units follow the unit the myAcuRite API reports for each reading, so US and metric accounts both work. Each editor offers both unit families.

## Good to know

* Polling every 2 minutes; the cloud itself updates every few minutes.
* **Feels Like:** the cloud omits it when it equals the temperature, so the plugin then shows the temperature.
* **Wind Speed** is the cloud's `Wind Speed` reading (some third-party tools treat it as the gust); **Average Wind Speed** is `WindSpeedAvg` (a 5 minute average per Acurite's glossary).
* **Rain Today** is the cloud's `Rainfall` reading, which community sources describe as accumulation since midnight. **Rain Rate** is the cloud's `Rainrate` reading; its exact unit semantics are not confirmed.
* Water leak, water temperature and water flow sensors are not mapped yet.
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
