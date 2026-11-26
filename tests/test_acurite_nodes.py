import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import acurite_nodes as an  # noqa: E402


class FakeNode:
    def __init__(self, cls):
        self.drivers = cls.drivers
        self.set = {}

    def setDriver(self, driver, value, report=True, force=False, uom=None, text=None):
        self.set[driver] = (value, uom)


def sensor(code, value, unit=''):
    return {'sensor_code': code, 'last_reading_value': value, 'chart_unit': unit}


def device(sensors=None, wired=None, **extra):
    d = {'id': 1, 'name': 'Yard', 'model_code': 'Atlas', 'battery_level': 'Normal',
         'status_code': 'green', 'last_check_in_at': '2026-11-26T17:00:00+00:00',
         'sensors': sensors or [], 'wired_sensors': wired or []}
    d.update(extra)
    return d


def test_uom_for_us_and_metric():
    assert an.uom_for('temp', 'F') == 17
    assert an.uom_for('temp', '\u00b0C') == 4
    assert an.uom_for('speed', 'mph') == 48
    assert an.uom_for('speed', 'km/h') == 32
    assert an.uom_for('dist', 'MI') == 116
    assert an.uom_for('rain', 'mm') == 82
    assert an.uom_for('press', 'inHg') == 23
    assert an.uom_for('hum', '%') is None
    assert an.uom_for('temp', 'weird') is None


def test_num():
    assert an._num('5.5') == 5.5
    assert an._num(3) == 3.0
    assert an._num(None) is None
    assert an._num('') is None
    assert an._num('abc') is None
    assert an._num(True) is None
    assert an._num(float('nan')) is None


def test_wind_cardinal():
    assert an.wind_cardinal(0) == 0
    assert an.CARDINALS[an.wind_cardinal(90)] == 'E'
    assert an.CARDINALS[an.wind_cardinal(225)] == 'SW'
    assert an.CARDINALS[an.wind_cardinal(359)] == 'N'
    assert an.CARDINALS[an.wind_cardinal(11.25)] == 'NNE'


def test_minutes_since():
    from datetime import datetime, timezone
    now = datetime(2026, 11, 26, 17, 30, tzinfo=timezone.utc)
    assert an.minutes_since('2026-11-26T17:00:00+00:00', now) == 30
    assert an.minutes_since('2026-11-26T17:00:00Z', now) == 30
    assert an.minutes_since('', now) is None
    assert an.minutes_since('garbage', now) is None
    assert an.minutes_since('2026-11-26T18:00:00+00:00', now) == 0


def test_atlas_full_payload():
    node = FakeNode(an.AcuriteAtlas)
    d = device(sensors=[
        sensor('Temperature', '51.1', 'F'), sensor('Humidity', 46, '%'),
        sensor('Dew Point', 30, 'F'), sensor('Feels Like', 48, 'F'),
        sensor('Barometric Pressure', 29.9, 'inHg'), sensor('Wind Direction', 270, ''),
        sensor('Wind Speed', 12, 'mph'), sensor('WindSpeedAvg', 7, 'mph'),
        sensor('Rainfall', 0.25, 'in'), sensor('LightIntensity', 5000, 'lux'),
        sensor('UVIndex', 3, ''),
    ], wired=[sensor('LightningStrikeCnt', 4, ''), sensor('LightningLastStrikeDist', 6, 'MI'),
              sensor('LightningClosestStrikeDist', 3, 'MI')], battery_level='Low', status_code='yellow')
    an.apply_device(node, d)
    assert node.set['BATLVL'][0] == 1
    assert node.set['ST'][0] == 1
    assert node.set['CLITEMP'] == (51.1, 17)
    assert node.set['FEELS_LIKE'] == (48.0, 17)
    assert node.set['SPEED'] == (12.0, 48)
    assert node.set['WIND_AVG'] == (7.0, 48)
    assert node.set['WINDDIR'][0] == 270.0
    assert an.CARDINALS[node.set['WIND_CARD'][0]] == 'W'
    assert node.set['RAIN_TODAY'] == (0.25, 105)
    assert node.set['LTNG_COUNT'][0] == 4
    assert node.set['LTNG_LAST'] == (6.0, 116)
    assert 'LAST_CHECKIN' in node.set


def test_missing_sensors_do_not_abort():
    node = FakeNode(an.AcuriteAtlas)
    an.apply_device(node, device(sensors=[sensor('Temperature', 50, 'F')]))
    assert node.set['CLITEMP'][0] == 50.0
    assert 'RAIN_TODAY' not in node.set
    assert 'SPEED' not in node.set
    assert node.set['ST'][0] == 0


def test_feels_like_falls_back_to_temperature_and_keeps_negatives():
    node = FakeNode(an.AcuriteAtlas)
    an.apply_device(node, device(sensors=[sensor('Temperature', -5, 'F')]))
    assert node.set['FEELS_LIKE'] == (-5.0, 17)
    node2 = FakeNode(an.AcuriteAtlas)
    an.apply_device(node2, device(sensors=[sensor('Temperature', -5, 'F'), sensor('Feels Like', -18, 'F')]))
    assert node2.set['FEELS_LIKE'][0] == -18.0


def test_zero_lightning_count_is_reported():
    node = FakeNode(an.AcuriteLightningT)
    an.apply_device(node, device(wired=[sensor('LightningStrikeCnt', 0, '')], model_code='LightningT'))
    assert node.set['LTNG_COUNT'][0] == 0.0


def test_metric_units_select_metric_uoms():
    node = FakeNode(an.AcuriteAtlas)
    an.apply_device(node, device(sensors=[sensor('Temperature', 10, 'C'), sensor('Wind Speed', 20, 'km/h'),
                                          sensor('Rainfall', 3, 'mm')],
                                 wired=[sensor('LightningLastStrikeDist', 9, 'km')]))
    assert node.set['CLITEMP'][1] == 4
    assert node.set['SPEED'][1] == 32
    assert node.set['RAIN_TODAY'][1] == 82
    assert node.set['LTNG_LAST'][1] == 83


def test_tower_ignores_wind():
    node = FakeNode(an.AcuriteLightningT)
    an.apply_device(node, device(sensors=[sensor('Wind Speed', 9, 'mph'), sensor('Temperature', 60, 'F')]))
    assert 'SPEED' not in node.set
    assert node.set['CLITEMP'][0] == 60.0


def test_unknown_status_and_battery_are_ignored():
    node = FakeNode(an.AcuriteDevice)
    an.apply_device(node, device(status_code='purple', battery_level='???'))
    assert 'ST' not in node.set
    assert 'BATLVL' not in node.set


def test_sensors_by_code_merges_both_lists():
    found = an.sensors_by_code(device(sensors=[sensor('A', 1)], wired=[sensor('B', 2), {'x': 1}]))
    assert set(found) == {'A', 'B'}


class FakeNotices(dict):
    def delete(self, key):
        self.pop(key, None)


class FakePoly:
    def __init__(self):
        self.Notices = FakeNotices()


def test_configure_notices():
    an._S.update(user='', password='', started=False)
    poly = FakePoly()
    an.configure(poly, 'ctl', {})
    assert an.CONFIG_NOTICE_KEY in poly.Notices
    assert an.configure(poly, 'ctl', {'acurite_user': ' a@b.c ', 'acurite_password': 'x'}) is True
    assert an.CONFIG_NOTICE_KEY not in poly.Notices
    assert an._S['user'] == 'a@b.c'
    assert an.configure(poly, 'ctl', {'acurite_user': 'a@b.c', 'acurite_password': 'x'}) is False


def test_driver_ids_match_sensor_table():
    for cls in (an.AcuriteAtlas, an.AcuriteLightningT, an.AcuriteDevice):
        for d in cls.drivers:
            name = d['driver']
            assert name in ('ST', 'BATLVL', 'LAST_CHECKIN', 'WIND_CARD') or name in an.SENSORS, name
            assert len(name) <= 30
