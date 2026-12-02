"""Acurite Plus: myAcuRite cloud client, table-driven sensor mapping and device nodes.

Based on jamespauly/udi-acurite-poly (MIT License). See LICENSE.md.

The myAcuRite cloud returns, per device, a ``sensors`` list and a ``wired_sensors``
list whose entries carry ``sensor_code``, ``last_reading_value`` and ``chart_unit``.
Each node property below is looked up by sensor code. A sensor the device does not
report simply leaves that property untouched; it never aborts the update.

Property ids: IoX loads programs at boot before a plugin starts, so a program that
uses a plugin-defined property id can fail to load (-7121) after a reboot. Where a
standard id fits (DISTANC, SOILT, ...), it is used instead of a custom one.
"""

import threading
from datetime import datetime, timezone

import requests
import udi_interface
from udi_interface import Node

LOGGER = udi_interface.LOGGER

API = 'https://marapi.myacurite.com'
TIMEOUT = 30
NOTICE_KEY = 'acurite'
CONFIG_NOTICE_KEY = 'acurite_config'

CARDINALS = ['N', 'NNE', 'NE', 'ENE', 'E', 'ESE', 'SE', 'SSE',
             'S', 'SSW', 'SW', 'WSW', 'W', 'WNW', 'NW', 'NNW']
STATUS_CODES = {'green': 0, 'yellow': 1, 'red': 2}
BATTERY_CODES = {'normal': 0, 'low': 1}

# unit string reported by the API (lower case, degree sign/spaces removed) -> UOM id
UNIT_TABLES = {
    'temp': {'f': 17, 'c': 4},
    'speed': {'mph': 48, 'km/h': 32, 'kph': 32, 'kmh': 32, 'm/s': 40, 'mps': 40},
    'dist': {'mi': 116, 'mile': 116, 'miles': 116, 'km': 83},
    'rain': {'in': 105, 'inch': 105, 'inches': 105, 'mm': 82},
    'rate': {'in': 24, 'in/hr': 24, 'in/h': 24, 'inches/hour': 24,
             'mm': 46, 'mm/hr': 46, 'mm/h': 46},
    'press': {'inhg': 23, 'hpa': 118, 'mb': 117, 'mbar': 117, 'kpa': 31, 'mmhg': 127},
}

# driver -> (sensor codes in priority order, kind)
# The API stops sending 'Feels Like' when it equals the temperature, so Feels Like
# falls back to the plain Temperature reading.
SENSORS = {
    'CLITEMP': (['Temperature'], 'temp'),
    'CLIHUM': (['Humidity'], 'hum'),
    'DEWPT': (['Dew Point'], 'temp'),
    'FEELS_LIKE': (['Feels Like', 'Temperature'], 'temp'),
    'HEATIX': (['Heat Index'], 'temp'),
    'WINDCH': (['Wind Chill'], 'temp'),
    'BARPRES': (['Barometric Pressure'], 'press'),
    'WINDDIR': (['Wind Direction'], 'dir'),
    'SPEED': (['Wind Speed'], 'speed'),
    'WIND_AVG': (['WindSpeedAvg'], 'speed'),
    'RAIN_TODAY': (['Rainfall'], 'rain'),
    'RAINRT': (['Rainrate'], 'rate'),
    'LUMIN': (['LightIntensity'], 'lux'),
    'UV': (['UVIndex'], 'uv'),
    'LTNG_COUNT': (['LightningStrikeCnt'], 'count'),
    'DISTANC': (['LightningLastStrikeDist'], 'dist'),
    'LTNG_CLOSEST': (['LightningClosestStrikeDist'], 'dist'),
    'IN_TEMP': (['IndoorTemperature'], 'temp'),
    'IN_HUM': (['IndoorHumidity'], 'hum'),
    'REM_TEMP': (['Remote Temp'], 'temp'),
    'REM_HUM': (['Remote Humid'], 'hum'),
    'SOILT': (['Soil Temp'], 'temp'),
}
KNOWN_CODES = {code for codes, _kind in SENSORS.values() for code in codes}

_S = {
    'user': '',
    'password': '',
    'token': None,
    'account': None,
    'started': False,
    'auth_failed': False,
    'nodes': {},
    'seen': {},
    'warned': set(),
    'refresh_lock': threading.Lock(),
    'net_fail': 0,
}

# A rejected login / a network or response problem. Built-in exception types are used
# because every class defined in this module must be a device Node.
AuthError = PermissionError
NetError = ConnectionError


# --------------------------------------------------------------------------
# small pure helpers
# --------------------------------------------------------------------------

def _num(value):
    """Return value as a finite float, or None."""
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number != number or number in (float('inf'), float('-inf')):
        return None
    return number


def _norm_unit(unit):
    if unit is None:
        return ''
    text = str(unit).strip().lower()
    for junk in ('\u00b0', 'deg', ' '):
        text = text.replace(junk, '')
    return text


def _warn_once(key, message, *args):
    if key in _S['warned']:
        return
    _S['warned'].add(key)
    LOGGER.warning(message, *args)


def uom_for(kind, unit):
    """UOM id for a reading of this kind in the given API unit, or None (keep default)."""
    table = UNIT_TABLES.get(kind)
    if not table:
        return None
    key = _norm_unit(unit)
    if key in table:
        return table[key]
    if key:
        _warn_once(('unit', kind, key), 'Unknown %s unit %r from Acurite; showing it in US units', kind, unit)
    return None


def wind_cardinal(degrees):
    """0-15 index of the 16-point compass direction for a bearing in degrees."""
    return int((float(degrees) % 360) / 22.5 + 0.5) % 16


def minutes_since(stamp, now=None):
    if not stamp:
        return None
    text = str(stamp).strip()
    if text.endswith('Z'):
        text = text[:-1] + '+00:00'
    try:
        when = datetime.fromisoformat(text)
    except ValueError:
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    now = now or datetime.now(timezone.utc)
    return max(0, int((now - when).total_seconds() // 60))


def sensors_by_code(device):
    """Map sensor_code -> sensor dict across both sensor lists of a device."""
    found = {}
    for key in ('sensors', 'wired_sensors'):
        for sensor in device.get(key) or []:
            if isinstance(sensor, dict) and sensor.get('sensor_code'):
                found[sensor['sensor_code']] = sensor
    return found


def _dv(driver, uom, name):
    return {'driver': driver, 'value': 0, 'uom': uom, 'name': name}


# --------------------------------------------------------------------------
# applying one device's data to its node
# --------------------------------------------------------------------------

def log_summary(device, sensors, shown_codes):
    address = str(device.get('id'))
    codes = tuple(sorted(sensors))
    if _S['seen'].get(address) == codes:
        return
    _S['seen'][address] = codes
    parts = []
    for code in sorted(sensors):
        sensor = sensors[code]
        parts.append('%s=%s %s' % (code, sensor.get('last_reading_value'), sensor.get('chart_unit') or ''))
    LOGGER.info('Acurite device %s "%s" model=%s battery=%s status=%s last_check_in=%s | %s',
                address, device.get('name'), device.get('model_code'), device.get('battery_level'),
                device.get('status_code'), device.get('last_check_in_at'), '; '.join(parts) or 'no sensors')
    for code in sorted(sensors):
        if code not in shown_codes:
            LOGGER.info('Acurite sensor code %r (value %s %s) on model %s is not shown on its node. '
                        'Report it if you want it added.',
                        code, sensors[code].get('last_reading_value'),
                        sensors[code].get('chart_unit') or '', device.get('model_code'))


def apply_device(node, device):
    """Write every reading this node supports. Missing sensors are skipped, never fatal."""
    allowed = {d['driver'] for d in node.drivers}
    sensors = sensors_by_code(device)
    shown = set()
    for driver in allowed:
        if driver in SENSORS:
            shown.update(SENSORS[driver][0])
    log_summary(device, sensors, shown)

    status = STATUS_CODES.get(str(device.get('status_code') or '').strip().lower())
    if status is not None and 'ST' in allowed:
        node.setDriver('ST', status)
    elif device.get('status_code') is not None and status is None:
        _warn_once(('status', device.get('status_code')), 'Unknown Acurite status code %r', device.get('status_code'))

    battery = BATTERY_CODES.get(str(device.get('battery_level') or '').strip().lower())
    if battery is not None and 'BATLVL' in allowed:
        node.setDriver('BATLVL', battery)
    elif device.get('battery_level') is not None and battery is None:
        _warn_once(('battery', device.get('battery_level')), 'Unknown Acurite battery level %r', device.get('battery_level'))

    if 'LAST_CHECKIN' in allowed:
        minutes = minutes_since(device.get('last_check_in_at'))
        if minutes is not None:
            node.setDriver('LAST_CHECKIN', minutes)

    wind_degrees = None
    for driver, (codes, kind) in SENSORS.items():
        if driver not in allowed:
            continue
        sensor = None
        for code in codes:
            candidate = sensors.get(code)
            if candidate is not None and _num(candidate.get('last_reading_value')) is not None:
                sensor = candidate
                break
        if sensor is None:
            continue
        value = round(_num(sensor.get('last_reading_value')), 2)
        uom = uom_for(kind, sensor.get('chart_unit'))
        if uom is None:
            node.setDriver(driver, value)
        else:
            node.setDriver(driver, value, uom=uom)
        if driver == 'WINDDIR':
            wind_degrees = value
    if 'WIND_CARD' in allowed and wind_degrees is not None:
        node.setDriver('WIND_CARD', wind_cardinal(wind_degrees))


# --------------------------------------------------------------------------
# nodes
# --------------------------------------------------------------------------

COMMON = [
    _dv('ST', 25, 'Device Status'),
    _dv('BATLVL', 25, 'Battery Level'),
    _dv('LAST_CHECKIN', 45, 'Minutes Since Last Check-In'),
]


class AcuriteAtlas(Node):
    """Atlas outdoor station (model code 'Atlas'), optionally with the lightning detector."""

    id = 'acuriteatlas'
    drivers = COMMON + [
        _dv('CLITEMP', 17, 'Temperature'),
        _dv('CLIHUM', 22, 'Humidity'),
        _dv('DEWPT', 17, 'Dew Point'),
        _dv('FEELS_LIKE', 17, 'Feels Like'),
        _dv('HEATIX', 17, 'Heat Index'),
        _dv('WINDCH', 17, 'Wind Chill'),
        _dv('BARPRES', 23, 'Barometric Pressure'),
        _dv('WINDDIR', 76, 'Wind Direction'),
        _dv('WIND_CARD', 25, 'Wind Compass Direction'),
        _dv('SPEED', 48, 'Wind Speed'),
        _dv('WIND_AVG', 48, 'Average Wind Speed'),
        _dv('RAIN_TODAY', 105, 'Rain Today'),
        _dv('RAINRT', 24, 'Rain Rate'),
        _dv('LUMIN', 36, 'Light Intensity'),
        _dv('UV', 71, 'UV Index'),
        _dv('LTNG_COUNT', 56, 'Lightning Strikes'),
        _dv('DISTANC', 116, 'Last Strike Distance'),
        _dv('LTNG_CLOSEST', 116, 'Closest Strike Distance'),
    ]

    def update(self, device):
        apply_device(self, device)


class AcuriteLightningT(Node):
    """Lightning Tower: lightning detector with temperature/humidity/pressure."""

    id = 'acuritelightningt'
    drivers = COMMON + [
        _dv('CLITEMP', 17, 'Temperature'),
        _dv('CLIHUM', 22, 'Humidity'),
        _dv('DEWPT', 17, 'Dew Point'),
        _dv('FEELS_LIKE', 17, 'Feels Like'),
        _dv('HEATIX', 17, 'Heat Index'),
        _dv('BARPRES', 23, 'Barometric Pressure'),
        _dv('LTNG_COUNT', 56, 'Lightning Strikes'),
        _dv('DISTANC', 116, 'Last Strike Distance'),
        _dv('LTNG_CLOSEST', 116, 'Closest Strike Distance'),
    ]

    def update(self, device):
        apply_device(self, device)


class AcuriteDevice(Node):
    """Any other Acurite device, including the '5in1WS' 5-in-1 station.

    Carries the wind, rain and feels-like readings a 5in1WS reports (it sends
    Rainfall, Wind Speed, WindSpeedAvg, Wind Direction and Feels Like, but no
    Rainrate/UV/light), plus indoor/remote/soil sensors.
    """

    id = 'acuritedevice'
    drivers = COMMON + [
        _dv('CLITEMP', 17, 'Temperature'),
        _dv('CLIHUM', 22, 'Humidity'),
        _dv('DEWPT', 17, 'Dew Point'),
        _dv('FEELS_LIKE', 17, 'Feels Like'),
        _dv('HEATIX', 17, 'Heat Index'),
        _dv('BARPRES', 23, 'Barometric Pressure'),
        _dv('WINDDIR', 76, 'Wind Direction'),
        _dv('WIND_CARD', 25, 'Wind Compass Direction'),
        _dv('SPEED', 48, 'Wind Speed'),
        _dv('WIND_AVG', 48, 'Average Wind Speed'),
        _dv('RAIN_TODAY', 105, 'Rain Today'),
        _dv('IN_TEMP', 17, 'Indoor Temperature'),
        _dv('IN_HUM', 22, 'Indoor Humidity'),
        _dv('REM_TEMP', 17, 'Remote Temperature'),
        _dv('REM_HUM', 22, 'Remote Humidity'),
        _dv('SOILT', 17, 'Soil Temperature'),
    ]

    def update(self, device):
        apply_device(self, device)


MODEL_CLASSES = {'Atlas': AcuriteAtlas, 'LightningT': AcuriteLightningT}


# --------------------------------------------------------------------------
# myAcuRite cloud client
# --------------------------------------------------------------------------

def _login():
    try:
        resp = requests.post(API + '/users/login',
                             json={'email': _S['user'], 'password': _S['password']},
                             headers={'Content-Type': 'application/json'}, timeout=TIMEOUT)
    except requests.RequestException as ex:
        raise NetError('login request failed: %s' % ex)
    if resp.status_code in (400, 401, 403, 422):
        raise AuthError('login rejected (HTTP %s)' % resp.status_code)
    if resp.status_code != 200:
        raise NetError('login HTTP %s' % resp.status_code)
    try:
        body = resp.json()
        _S['token'] = body['token_id']
        _S['account'] = body['user']['account_users'][0]['account_id']
    except (ValueError, KeyError, IndexError, TypeError) as ex:
        raise NetError('unexpected login response: %s' % ex)


def _get(path, retry=True):
    if not _S['token']:
        _login()
    try:
        resp = requests.get(API + path.replace('{account}', str(_S['account'])),
                            headers={'Content-Type': 'application/json', 'X-ONE-VUE-TOKEN': _S['token']},
                            timeout=TIMEOUT)
    except requests.RequestException as ex:
        raise NetError('request failed: %s' % ex)
    if resp.status_code in (401, 403) and retry:
        _S['token'] = None
        return _get(path, False)
    if resp.status_code != 200:
        raise NetError('HTTP %s for %s' % (resp.status_code, path))
    try:
        return resp.json()
    except ValueError as ex:
        raise NetError('bad JSON: %s' % ex)


def fetch_devices():
    """All devices on every hub of the account."""
    hubs = _get('/accounts/{account}/dashboard/hubs').get('account_hubs') or []
    devices = {}
    for hub in hubs:
        hub_id = hub.get('id')
        if hub_id is None:
            continue
        data = _get('/accounts/{account}/dashboard/hubs/%s' % hub_id)
        for device in data.get('devices') or []:
            if isinstance(device, dict) and device.get('id') is not None:
                devices[str(device['id'])] = device
    return list(devices.values())


# --------------------------------------------------------------------------
# plugin glue
# --------------------------------------------------------------------------

def _notice(poly, key, text=None):
    try:
        if text is None:
            poly.Notices.delete(key)
        else:
            poly.Notices[key] = text
    except Exception as ex:
        LOGGER.debug('Notice %s update ignored: %s', key, ex)


def configure(poly, primary, params):
    """Store the customer's account settings (CUSTOMPARAMS event)."""
    params = params or {}
    user = str(params.get('acurite_user') or '').strip()
    password = str(params.get('acurite_password') or '')
    changed = (user != _S['user']) or (password != _S['password'])
    _S['user'] = user
    _S['password'] = password
    if changed:
        _S['token'] = None
        _S['account'] = None
        _S['auth_failed'] = False
        _S['net_fail'] = 0
        _notice(poly, NOTICE_KEY)
    if user and password:
        _notice(poly, CONFIG_NOTICE_KEY)
    else:
        _notice(poly, CONFIG_NOTICE_KEY, 'Enter your myAcuRite email and password in the plugin configuration.')
    if changed and _S['started'] and user and password:
        threading.Thread(target=refresh, args=(poly, primary, True), daemon=True).start()
    return changed


def start(poly, primary):
    _S['started'] = True
    if _S['user'] and _S['password']:
        threading.Thread(target=refresh, args=(poly, primary, True), daemon=True).start()


def stop():
    _S['started'] = False


def _node_for(poly, primary, device):
    address = poly.getValidAddress(str(device['id']))
    node = _S['nodes'].get(address)
    if node is None:
        cls = MODEL_CLASSES.get(device.get('model_code'), AcuriteDevice)
        name = poly.getValidName(str(device.get('name') or 'Acurite %s' % device['id']))
        node = cls(poly, primary, address, name)
        poly.addNode(node)
        _S['nodes'][address] = node
        LOGGER.info('Added %s node %s (%s)', cls.id, address, name)
    return node


def refresh(poly, primary, force=False):
    """Fetch every device from the cloud and update (creating, if needed) its node."""
    if not _S['started'] or not _S['user'] or not _S['password']:
        return
    if _S['auth_failed'] and not force:
        return
    if not _S['refresh_lock'].acquire(False):
        return
    try:
        _S['auth_failed'] = False
        try:
            devices = fetch_devices()
        except AuthError as ex:
            _S['auth_failed'] = True
            _S['token'] = None
            LOGGER.error('Acurite login failed: %s', ex)
            _notice(poly, NOTICE_KEY, 'myAcuRite rejected the email/password. Correct them in the plugin '
                                      'configuration and save. Polling is paused until then.')
            return
        except NetError as ex:
            _S['net_fail'] += 1
            _S['token'] = None
            LOGGER.warning('Acurite cloud problem (%d): %s', _S['net_fail'], ex)
            if _S['net_fail'] >= 3:
                _notice(poly, NOTICE_KEY, 'Cannot reach the myAcuRite cloud; will keep retrying.')
            return
        _S['net_fail'] = 0
        _notice(poly, NOTICE_KEY)
        if not devices:
            LOGGER.warning('The myAcuRite account returned no devices')
        for device in devices:
            try:
                _node_for(poly, primary, device).update(device)
            except Exception as ex:
                LOGGER.error('Could not update Acurite device %s: %s', device.get('id'), ex, exc_info=True)
    except Exception as ex:
        LOGGER.error('Acurite refresh failed: %s', ex, exc_info=True)
    finally:
        _S['refresh_lock'].release()
